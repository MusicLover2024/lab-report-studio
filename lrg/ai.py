"""大模型任务层：把「一句话目标」变成「可填进模板的章节内容」。

分工
----
* ``llm.py``  只负责 HTTP（谁家的 API、怎么发、怎么收）。
* 本模块     负责**任务**：大纲生成、章节正文生成、体检、改写、模板标签对齐。
* ``writers.py`` 负责**没有 API 时**的离线脚手架，保证任何情况下都能出稿。

所有函数都接受 ``cfg=None``（自动解析配置），失败抛 ``llm.LLMError``，
调用方（cli）负责降级到 ``writers``——这样「有没有 Key」不影响能不能出报告。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from . import llm
from .model import SectionDef, _sec_from_raw, detect_profile, profiles, sections_for

SYSTEM = (
    "你是一位熟悉高校实验报告规范的助教。你只输出 JSON，不加解释、不加 Markdown 围栏。"
    "铁律：不得编造实验数据、测量值、器件型号或文献；凡是需要学生实测/查证的内容，"
    "统一写成【待补：一句话说明要补什么】占位符。不写「众所周知」「综上所述」这类空话。"
    "语言用简体中文，术语准确，句子短。"
)

BLOCK_SPEC = """内容块格式（数组，元素为下列之一）：
{"t":"p","text":"段落"}
{"t":"h","text":"小标题"}
{"t":"list","items":["条目1","条目2"]}
{"t":"formula","text":"单行公式，如 D0 = Q2' · Q0'"}
{"t":"table","caption":"表1 真值表","headers":["A","B","Y"],"rows":[["0","0","0"]]}
{"t":"note","text":"说明或结论性提示"}
"""


@dataclass
class Outline:
    title: str
    course: str
    profile: str
    sections: list[SectionDef] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> dict:
        return {"title": self.title, "course": self.course, "profile": self.profile,
                "notes": self.notes,
                "sections": [{"key": s.key, "cn": s.cn, "hint": s.hint,
                              "min_chars": s.min_chars} for s in self.sections]}


# ------------------------------------------------------------------ 大纲
def outline(goal: str, cfg: llm.LLMConfig | None = None, *,
            profile: str | None = None, course: str | None = None,
            sections: int = 0) -> Outline:
    """根据目标定标题、课程、章节集。章节名尽量贴用户模板的习惯叫法。"""
    prof = profile or detect_profile(goal)
    base = sections_for(prof)
    names = "、".join(s.cn for s in base)
    prompt = f"""实验目标：{goal}

请设计这份实验报告的章节结构。参考该学科的常见章节：{names}
要求：
1. 章节 5~8 个，顺序符合{profiles().get(prof, {}).get('name', prof)}的实验报告习惯；
2. 章节名用中文短语，尽量与「{names}」保持同一套叫法（方便套模板）；
3. 每个章节给一句 20 字以内的写作提示 hint，以及建议最少字数 min_chars（60~400）。

只输出 JSON：
{{"title":"实验名称（不含“实验报告”四字）","course":"课程名称",
  "profile":"{prof}","notes":"一句话说明这份报告要交什么",
  "sections":[{{"key":"英文短键","cn":"章节中文名","hint":"写作提示","min_chars":150}}]}}"""
    data = llm.chat_json([{"role": "user", "content": prompt}], cfg, system=SYSTEM)
    secs = [_sec_from_raw(x) for x in (data.get("sections") or [])]
    if not secs:
        secs = base
    return Outline(
        title=(data.get("title") or goal)[:60],
        course=course or data.get("course") or profiles().get(prof, {}).get("course", ""),
        profile=data.get("profile") or prof,
        sections=secs,
        notes=data.get("notes", ""),
    )


# ------------------------------------------------------------------ 章节正文
def write_section(title: str, sec: SectionDef, goal: str, cfg: llm.LLMConfig | None = None,
                  *, course: str = "", context: str = "", strict: bool = True) -> list[dict]:
    """生成一个章节的内容块。``context`` 可传其它章节的摘要，保证前后一致。"""
    prompt = f"""报告标题：{title}
课程：{course or '（未指定）'}
本实验目标：{goal}
{f'已写好的其它章节摘要（保持一致，不要重复）：{context}' if context else ''}

现在只写「{sec.cn}」这一节。写作要求：
1. 不少于 {sec.min_chars} 字；提示：{sec.hint or '按实验报告惯例写'}；
2. 先给结论/依据，再给过程，一段只说一件事；
3. 需要学生实测、查表、抄仪器型号的地方，写【待补：具体要补什么】；
4. 涉及公式用 formula 块，涉及对比/真值表用 table 块；
5. 返回 JSON：{{"blocks":[...]}}

{BLOCK_SPEC}"""
    data = llm.chat_json([{"role": "user", "content": prompt}], cfg, system=SYSTEM,
                         max_tokens=2400)
    blocks = data.get("blocks") if isinstance(data, dict) else data
    blocks = clean_blocks(blocks)
    if strict and not blocks:
        raise llm.LLMError(f"模型没有给出「{sec.cn}」的内容块")
    return blocks


# ------------------------------------------------------------------ 体检 / 改写
def diagnose(text: str, sec_cn: str, cfg: llm.LLMConfig | None = None
             ) -> list[dict]:
    """让模型挑这一节的毛病，返回 [{level,where,problem,fix}]。"""
    prompt = f"""下面是实验报告的「{sec_cn}」一节，请你做助教式批改。

{text[:6000]}

只输出 JSON：{{"issues":[{{"level":"blocker|major|minor","where":"具体位置（引原句前 12 字）",
"problem":"问题是什么","fix":"怎么改，给可直接替换的句子或动作"}}]}}
判据：是否有空话/重复/结论无依据/缺关键步骤/口语化/与实验目标无关。
最多 6 条，按严重程度排序；没有明显问题就返回空数组。"""
    data = llm.chat_json([{"role": "user", "content": prompt}], cfg, system=SYSTEM,
                         max_tokens=1600)
    issues = data.get("issues", data if isinstance(data, list) else [])
    out = []
    for it in issues or []:
        if not isinstance(it, dict):
            continue
        out.append({
            "level": it.get("level", "minor"),
            "where": it.get("where", sec_cn),
            "problem": it.get("problem", ""),
            "fix": it.get("fix", ""),
        })
    return out


def rewrite_section(sec_cn: str, text: str, issues: list[dict],
                    cfg: llm.LLMConfig | None = None, *,
                    min_chars: int = 150) -> list[dict]:
    """按体检意见重写这一节，保留学生自己写的实测数据。"""
    fixes = "\n".join(f"- [{i['level']}] {i['problem']} → {i['fix']}" for i in issues[:8])
    prompt = f"""这是实验报告「{sec_cn}」的原文和批改意见，请改写。

原文：
{text[:6000]}

批改意见：
{fixes or '- 语言更像人写的实验记录，去掉空话'}

要求：
1. 保留原文里所有具体数据、【待补：…】占位符与结论，不得改动数值；
2. 按意见逐条修改，段序按「依据 → 过程 → 结果」；不少于 {min_chars} 字；
3. 返回 JSON：{{"blocks":[...]}}

{BLOCK_SPEC}"""
    data = llm.chat_json([{"role": "user", "content": prompt}], cfg, system=SYSTEM,
                         max_tokens=2400)
    blocks = data.get("blocks") if isinstance(data, dict) else data
    return clean_blocks(blocks)


# ------------------------------------------------------------------ 模板对齐
def map_labels(labels: list[str], sections: list[SectionDef],
               cfg: llm.LLMConfig | None = None) -> dict[str, str]:
    """模板行名 → 章节 key。规则匹配失败时的兜底（比如模板写「设计思路」）。"""
    prompt = f"""把一个实验报告模板的表格行名，对应到我给的章节上。

模板行名：{json.dumps(labels, ensure_ascii=False)}
可选章节：{json.dumps([{'key': s.key, 'cn': s.cn} for s in sections], ensure_ascii=False)}

规则：一行只对应一个章节；对不上的行 key 写 null；一个章节最多用一次。
只输出 JSON：{{"map":{{"行名":"key 或 null"}}}}"""
    data = llm.chat_json([{"role": "user", "content": prompt}], cfg, system=SYSTEM,
                         max_tokens=800)
    m = data.get("map", data if isinstance(data, dict) else {})
    valid = {s.key for s in sections}
    return {str(k): v for k, v in (m or {}).items() if isinstance(v, str) and v in valid}


# ------------------------------------------------------------------ 清洗
_ALLOWED = {"p", "h", "list", "formula", "table", "note", "img", "fig"}


def clean_blocks(raw) -> list[dict]:
    """把模型给的内容块洗成 build 能吃的格式（越界字段丢掉，缺字段补齐）。"""
    out: list[dict] = []
    if isinstance(raw, str):
        return [{"t": "p", "text": raw.strip()}] if raw.strip() else []
    for b in raw or []:
        if isinstance(b, str):
            txt = b.strip()
            if txt:
                out.append({"t": "p", "text": txt})
            continue
        if not isinstance(b, dict):
            continue
        raw_t = b.get("t") or b.get("type")
        t = str(raw_t or "p").strip().lower()
        if t not in _ALLOWED:
            # 模型偶尔自造块类型（如 "script"、"code"），宁可丢掉也不要当正文渲染
            if raw_t:
                continue
            t = "p"
        if t in ("p", "h", "note", "formula"):
            text = str(b.get("text") or b.get("content") or "").strip()
            if text:
                out.append({"t": t, "text": text})
        elif t == "list":
            items = b.get("items") or b.get("list") or []
            if isinstance(items, str):
                items = [x for x in items.split("\n") if x.strip()]
            items = [str(x).strip() for x in items if str(x).strip()]
            if items:
                out.append({"t": "list", "items": items})
        elif t == "table":
            headers = [str(x) for x in (b.get("headers") or [])]
            rows = [[str(c) for c in r] for r in (b.get("rows") or []) if isinstance(r, (list, tuple))]
            if headers and rows:
                out.append({"t": "table", "caption": str(b.get("caption") or ""),
                            "headers": headers, "rows": rows})
    return out
