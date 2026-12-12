"""报告数据模型与内容块规范化。

设计要点
--------
1. 一份「实验规格」(Spec) 就是一个字典/JSON，学生可以直接改 JSON 来改内容；
2. 五个章节各自是一串「内容块」(block)，块类型很少，方便手写；
3. 任何字符串都会被自动规范化成 {"t": "p"} 段落块，写起来最省事。
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

# ---------------------------------------------------------------- 内容块类型
BLOCK_TYPES = {
    "p",        # 正文段落
    "h",        # 小标题（加粗，不编号）
    "list",     # 编号条目，items 里每条自动加 "1." / "（1）" 前缀
    "table",    # 表格，headers + rows + widths(cm) + caption
    "img",      # 插入指定图片文件，path + caption + width_cm
    "fig",      # 插入由 .circ 渲染出来的电路图，circuit(名字) + caption + width_cm
    "formula",  # 居中单行公式/表达式（等宽，浅底）
    "note",     # 待补占位提示（灰色斜体）
    "spacer",   # 空行
}

@dataclass
class SectionDef:
    """一个章节的定义：键名、显示名、模板里可能的叫法、最低字数、写作提示。

    模板识别的依据就是 ``aliases``：用户上传的模板里这一行写「实验步骤」还是
    「实验内容」，都能落到同一个 key 上。
    """

    key: str
    cn: str
    aliases: list[str] = field(default_factory=list)
    min_chars: int = 100
    hint: str = ""

    def names(self) -> list[str]:
        return [self.cn, *self.aliases]


def _sec(key, cn, aliases, min_chars, hint=""):
    return SectionDef(key, cn, list(aliases), min_chars, hint)


# 数字电路（数电/模电）五段式，也是老版 experiments.json 的默认结构
DEFAULT_SECTIONS = [
    _sec("purpose", "实验目的", ["目的", "实验要求", "任务"], 40,
         "说清要验证什么、要设计出什么，两到三条即可。"),
    _sec("principle", "实验原理", ["原理", "基本原理", "理论基础"], 150,
         "器件功能 + 设计依据的定理，写到能复现推导为止。"),
    _sec("content", "实验内容", ["内容", "实验步骤", "设计过程", "实验过程"], 300,
         "设计要求 → 真值表/状态表 → 化简 → 逻辑图 → 波形验证，环环相扣。"),
    _sec("problems", "实验过程中发现的问题及解决办法",
         ["问题", "问题及解决", "误差分析", "故障与排除"], 100,
         "写现象 → 定位 → 原因 → 处理，一条问题一段，别写空话。"),
    _sec("summary", "实验结果及心得体会", ["结果", "结论", "心得体会", "结果与讨论"], 80,
         "结论要能被前面的数据支撑，心得写具体收获而不是感想。"),
]

SECTIONS = [(s.key, s.cn) for s in DEFAULT_SECTIONS]


class SpecError(ValueError):
    pass


# ---------------------------------------------------------------- 规范化
def norm_blocks(blocks: Iterable[Any] | None) -> list[dict]:
    """把 str / dict / None 混合的列表统一成块字典列表。"""
    out: list[dict] = []
    if blocks is None:
        return out
    for b in blocks:
        if b is None:
            continue
        if isinstance(b, str):
            out.append({"t": "p", "text": b})
            continue
        if not isinstance(b, dict):
            raise SpecError(f"内容块类型无法识别: {b!r}")
        t = (b.get("t") or "p").strip()
        if t not in BLOCK_TYPES:
            raise SpecError(f"未知块类型 {t!r}，可选: {sorted(BLOCK_TYPES)}")
        d = dict(b)
        d["t"] = t
        if t == "list" and isinstance(d.get("items"), str):
            d["items"] = [s for s in d["items"].split("|") if s.strip()]
        out.append(d)
    return out


def merge_soft_wraps(text: str) -> str:
    """把 「…，\\n…」 这类硬换行合成一段（手工敲 JSON 时常犯）。"""
    return " ".join(line.strip() for line in text.splitlines() if line.strip())


# ---------------------------------------------------------------- 元信息
@dataclass
class Meta:
    """封面/页眉信息。默认全部留空，由 `python -m lrg init` 写进 .lrg.json。"""

    name: str = ""
    sid: str = ""
    grade: str = ""          # 年级，如 2026
    klass: str = ""          # 班号，如 9
    teacher: str = ""
    date: str = ""           # YYYY-MM-DD，留空取当天
    course: str = "电子技术基础"
    school_title: str = ""   # 留空则保留模板原标题

    def __post_init__(self):
        if not self.date:
            import datetime
            self.date = datetime.date.today().isoformat()

    @property
    def year(self) -> str:
        return self.date.split("-")[0] if self.date else ""

    @property
    def month(self) -> str:
        parts = self.date.split("-")
        return parts[1].lstrip("0") if len(parts) > 1 else ""

    @property
    def day(self) -> str:
        parts = self.date.split("-")
        return parts[2].lstrip("0") if len(parts) > 2 else ""

    @property
    def class_line(self) -> str:
        return f"{self.grade}级{self.klass}班"


# ---------------------------------------------------------------- 实验规格
@dataclass
class Spec:
    """一份「报告要写什么」的完整描述。

    与旧版的区别：章节不再写死成五个字段，而是 ``sections``（顺序 + 名称 + 别名 +
    最低字数）加 ``data``（key → 内容块）。数电的五段式只是 DEFAULT_SECTIONS
    这一个预设，其它学科换一份 sections 即可。
    """

    id: str
    label: str                      # 一句话说明，用于 list 展示与匹配
    title: str                      # 填进「实验名称」格子
    keywords: list[str] = field(default_factory=list)
    course: str = "电子技术基础"
    profile: str = "digital"        # 章节预设名（data/profiles.json）
    sections: list[SectionDef] = field(default_factory=lambda: list(DEFAULT_SECTIONS))
    data: dict[str, list[dict]] = field(default_factory=dict)
    figs: list[dict] = field(default_factory=list)   # 旧字段，兼容用
    labels: dict[str, str] = field(default_factory=dict)  # 模板行标签覆盖 key→label

    # -- 构造 -------------------------------------------------------
    @classmethod
    def from_dict(cls, d: dict, profile: str | None = None) -> "Spec":
        if "id" not in d or "title" not in d:
            raise SpecError("规格缺少必填字段 id / title")
        kw = d.get("keywords") or []
        if isinstance(kw, str):
            kw = [s.strip() for s in kw.split(",") if s.strip()]

        prof = profile or d.get("profile") or "digital"
        raw_sections = d.get("sections")
        if raw_sections:
            sections = [_sec_from_raw(x) for x in raw_sections]
        else:
            sections = [SectionDef(**{**asdict(s0)}) for s0 in sections_for(prof)]

        data: dict[str, list[dict]] = {}
        raw_blocks = d.get("blocks")
        if isinstance(raw_blocks, dict):
            for k, v in raw_blocks.items():
                data[k] = norm_blocks(v)
        for sec in sections:                      # 兼容旧格式的同名字段
            if sec.key not in data and sec.key in d:
                data[sec.key] = norm_blocks(d.get(sec.key))
        for k, v in d.items():                    # 允许规格里带任意新章节
            if k not in data and k not in _RESERVED_KEYS and isinstance(v, (list, tuple)):
                data[k] = norm_blocks(v)

        return cls(
            id=d["id"],
            label=d.get("label") or d["title"],
            title=d["title"],
            keywords=list(kw),
            course=d.get("course") or "电子技术基础",
            profile=prof,
            sections=sections,
            data=data,
            figs=list(d.get("figs") or []),
            labels=dict(d.get("labels") or {}),
        )

    # -- 章节读写 ---------------------------------------------------
    def blocks(self, key: str) -> list[dict]:
        return self.data.get(key) or []

    def section(self, key: str) -> SectionDef | None:
        for s_ in self.sections:
            if s_.key == key:
                return s_
        return None

    def set_blocks(self, key: str, blocks) -> None:
        self.data[key] = norm_blocks(blocks)

    def section_keys(self) -> list[str]:
        return [s_.key for s_ in self.sections]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "title": self.title,
            "keywords": self.keywords,
            "course": self.course,
            "profile": self.profile,
            "sections": [
                {"key": s_.key, "cn": s_.cn, "aliases": s_.aliases,
                 "min_chars": s_.min_chars, "hint": s_.hint}
                for s_ in self.sections
            ],
            "blocks": {k: v for k, v in self.data.items() if v},
            "labels": self.labels,
        }

    # -- 校验 -------------------------------------------------------
    def validate(self, strict: bool = True) -> list[str]:
        """返回问题清单，空列表表示可用。"""
        issues = []
        for sec in self.sections:
            blks = self.blocks(sec.key)
            if not blks:
                issues.append(f"章节「{sec.cn}」为空")
                continue
            text = blocks_plain_text(blks)
            if len(text) < sec.min_chars:
                issues.append(f"章节「{sec.cn}」内容偏少（{len(text)} 字 < {sec.min_chars}）")
        if not self.course:
            issues.append("课程名称为空")
        return issues

    def char_count(self) -> int:
        return sum(len(blocks_plain_text(self.blocks(k))) for k in self.section_keys())


_RESERVED_KEYS = {"id", "label", "title", "keywords", "course", "profile",
                  "sections", "blocks", "figs", "labels"}


def _sec_from_raw(x: dict | str) -> SectionDef:
    if isinstance(x, str):
        return SectionDef(key=_slug(x), cn=x, aliases=[], min_chars=100)
    d = dict(x)
    cn = d.get("cn") or d.get("name") or d.get("title") or ""
    key = d.get("key") or _slug(cn)
    return SectionDef(
        key=key,
        cn=cn,
        aliases=[str(a) for a in (d.get("aliases") or [])],
        min_chars=int(d.get("min_chars") or 100),
        hint=d.get("hint") or "",
    )


def _slug(text: str) -> str:
    """中文节名 → 稳定的英文 key（不用哈希，便于人读 spec.json）。"""
    table = {
        "实验目的": "purpose", "目的": "purpose",
        "实验原理": "principle", "原理": "principle",
        "实验内容": "content", "内容": "content", "实验步骤": "content",
        "问题": "problems", "问题及解决": "problems",
        "结果": "summary", "心得": "summary",
    }
    if text in table:
        return table[text]
    ascii_key = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return ascii_key or f"sec{abs(hash(text)) % 10000}"


def blocks_plain_text(blocks: list[dict]) -> str:
    buf = []
    for b in blocks:
        t = b.get("t")
        if t in ("p", "h", "note", "formula"):
            buf.append(str(b.get("text", "")))
        elif t == "list":
            buf.extend(str(x) for x in b.get("items", []))
        elif t == "table":
            buf.append(str(b.get("caption", "")))
            buf.extend(str(h) for h in b.get("headers", []))
            for row in b.get("rows", []):
                buf.extend(str(c) for c in row)
        elif t in ("img", "fig"):
            buf.append(str(b.get("caption", "")))
    return "".join(buf)


# ---------------------------------------------------------------- 知识库
def data_dir() -> Path:
    return Path(__file__).resolve().parent / "data"


def bank_files() -> list[Path]:
    """知识库文件：data/experiments.json + data/banks/*.json（后者便于按学科扩展）。"""
    out = []
    legacy = data_dir() / "experiments.json"
    if legacy.exists():
        out.append(legacy)
    out.extend(sorted((data_dir() / "banks").glob("*.json")))
    return out


def load_library(path: Path | None = None, profile: str | None = None) -> list[Spec]:
    """读实验知识库。给了 path 只读那一个文件，否则把内置库全读进来。"""
    files = [path] if path else bank_files()
    if not files:
        raise SpecError(f"找不到实验知识库: {data_dir()}")
    out: list[Spec] = []
    for p in files:
        if not p.exists():
            raise SpecError(f"找不到实验知识库: {p}")
        raw = json.loads(p.read_text(encoding="utf-8"))
        default_profile = raw.get("profile", "digital") if isinstance(raw, dict) else "digital"
        items = raw.get("experiments", []) if isinstance(raw, dict) else raw
        for d in items:
            spec = Spec.from_dict(d, profile=d.get("profile") or default_profile)
            if profile is None or spec.profile == profile:
                out.append(spec)
    return out


def save_spec(spec: Spec, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(spec.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


# ---------------------------------------------------------------- 学科预设
PROFILE_KEYWORDS: dict[str, list[str]] = {
    "digital": ["数电", "数字电路", "数电实验", "logisim", "逻辑门", "计数器", "触发器",
                "组合逻辑", "时序逻辑", "卡诺图", "编码器", "译码器", "寄存器",
                "加法器", "模电", "模拟电路", "运放", "multisim", "proteus"],
    "engineering": ["物理实验", "电路实验", "力学", "电磁", "热学", "光学", "材料",
                    "机械", "单片机", "信号", "控制", "通信", "电子", "自动化",
                    "土木", "化工", "建环", "热工", "传感器", "测绘"],
    "science": ["化学", "生物", "有机", "无机", "分析化学", "物化", "滴定", "色谱",
                "微生物", "细胞", "遗传", "解剖", "生理", "病理", "药理", "环境监测"],
    "humanities": ["社会调查", "问卷", "访谈", "文学", "历史", "哲学", "经济", "管理",
                   "法学", "教育", "心理", "新闻", "传播", "统计调查", "田野"],
}


# 外部学科文件（--profile-file）：设了它就在内置预设之上覆盖，同名的整段替换
_PROFILE_SOURCE: Path | None = None


def load_profiles_file(path: Path | str) -> dict:
    """读一份自定义学科定义，顺手把格式问题报清楚（学生手写 json 容易漏字段）。"""
    p = Path(path)
    if not p.exists():
        raise SpecError(f"找不到学科文件: {p}")
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise SpecError(f"学科文件不是合法 JSON: {p}（第 {e.lineno} 行 {e.msg}）") from None
    items = raw.get("profiles", raw) if isinstance(raw, dict) else {}
    if not isinstance(items, dict) or not items:
        raise SpecError(f"学科文件里没有 profiles 段: {p}")
    for name, item in items.items():
        if not isinstance(item, dict):
            raise SpecError(f"学科 {name} 的配置必须是对象")
        secs = item.get("sections")
        if not isinstance(secs, list) or not secs:
            raise SpecError(f"学科 {name} 缺少 sections 列表")
        for i, sec in enumerate(secs):
            if isinstance(sec, str):
                continue
            if not isinstance(sec, dict) or not (sec.get("key") or sec.get("cn")):
                raise SpecError(f"学科 {name} 第 {i + 1} 节缺少 key/cn: {sec!r}")
    return items


def use_profile_file(path: Path | str | None) -> None:
    """设定/清除外部学科文件（进程级），之后的 profiles() 都会带上它。"""
    global _PROFILE_SOURCE
    _PROFILE_SOURCE = Path(path) if path else None


def profiles() -> dict:
    """内置预设 + 外部学科文件（同名覆盖）；文件缺失时退回最小集合。"""
    p = data_dir() / "profiles.json"
    base = {"digital": {"name": "数字电路/电子类",
                        "sections": [asdict(x) for x in DEFAULT_SECTIONS]}}
    if p.exists():
        raw = json.loads(p.read_text(encoding="utf-8"))
        base = raw.get("profiles", raw)
    if _PROFILE_SOURCE is not None:
        base = {**base, **load_profiles_file(_PROFILE_SOURCE)}
    return base


def sections_for(profile: str) -> list[SectionDef]:
    """取某学科预设的章节定义；未知 profile 退回数电五段式。"""
    all_profiles = profiles()
    item = all_profiles.get(profile) or all_profiles.get("digital") or {}
    raw = item.get("sections") or [asdict(x) for x in DEFAULT_SECTIONS]
    return [_sec_from_raw(x) for x in raw]


def detect_profile(goal: str, fallback: str = "engineering") -> str:
    """按关键词猜学科：命中数最多的优先，数电优先于泛理工。"""
    text = (goal or "").lower()
    best, best_hits = "", 0
    for name, words in PROFILE_KEYWORDS.items():
        hits = sum(1 for w in words if w.lower() in text)
        if hits > best_hits:
            best, best_hits = name, hits
    return best or fallback
