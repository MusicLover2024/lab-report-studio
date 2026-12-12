"""实验报告体检：给分点、扣分点、以及一条条能落地改的「优化方案」。

两种用法
--------
* ``audit --docx 我的报告.docx``            体检已有报告（同学发来的版本 / 自己写完的）
* ``audit --docx x.docx --circ x.circ``     连电路一起看（元件规模、子电路、图形可读性）

打分口径参考了模板上那句「只有电路图不给分」：
内容完整性、设计推导链（真值表→卡诺图→表达式→电路→验证）、图表规范、语言表达。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.shared import Pt

from . import readback, tpl
from .model import DEFAULT_SECTIONS, SectionDef, profiles, sections_for

# 章节最低字数：默认取数电五段式，运行时按模板识别出的 profile 覆盖
MIN_CHARS = {sec.cn: sec.min_chars for sec in DEFAULT_SECTIONS}

# 设计链必备要素：模板明确要求「设计原理、相关表格、波形图、推导过程」
# 每项 = (名称, 关键词, 结构证据)  结构证据为 "table"/"figure"/None
# 出现这些词才认作数电报告（否则像「电桥测电阻」这种会被误判成缺真值表）
DIGITAL_HINTS = ("触发器", "计数器", "逻辑门", "卡诺图", "真值表", "寄存器",
                 "译码器", "时序逻辑", "组合逻辑", "与非门", "触发器", "编码器",
                 "加法器", "计数器", "状态图", "激励方程")

CHAIN = [
    ("真值表/状态表", ["真值表", "状态表", "状态转换", "转换表", "计数序列", "最小项"], "table"),
    ("化简过程", ["卡诺图", "化简", "最简", "代数法", "驱动方程", "次态方程",
                  "反馈", "清零", "置数", "译码"], None),
    ("逻辑表达式", ["表达式", "方程", "逻辑函数", "次态", "驱动"], None),
    ("电路实现", ["电路图", "逻辑图", "搭建", "连接", "接线"], "figure"),
    ("仿真验证", ["仿真", "波形", "验证", "测试", "运行结果", "计数序列"], None),
]

CASUAL = ["我觉得", "我感觉", "反正", "说白了", "其实吧", "然后呢", "特别特别",
          "超级", "贼", "搞定", "弄好", "差不多吧", "大概吧", "啥", "挺"]

FILLER = ["综上所述", "总而言之", "众所周知", "显而易见", "非常简单", "十分的", "一定的"]


@dataclass
class Issue:
    level: str          # blocker / major / minor
    where: str
    problem: str
    fix: str


@dataclass
class Report:
    path: Path
    sections: dict[str, str] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)
    score: int = 100
    stats: dict[str, object] = field(default_factory=dict)

    @property
    def total_chars(self) -> int:
        return sum(len(v) for v in self.sections.values())

    def add(self, level, where, problem, fix, cost):
        self.issues.append(Issue(level, where, problem, fix))
        self.score -= cost

    def to_text(self) -> str:
        lines = []
        lines.append(f"报告体检：{self.path.name}")
        lines.append("=" * 60)
        lines.append(f"总字数 {self.total_chars} 字 | 参考得分 {max(0, self.score)} / 100")
        lines.append("")
        lines.append("【章节字数】")
        for name, text in self.sections.items():
            need = MIN_CHARS.get(name, 0)
            flag = "OK " if len(text) >= need else "偏薄"
            lines.append(f"  {flag}  {name:<18} {len(text):>5} 字（建议 ≥{need}）")
        if self.stats:
            lines.append("")
            lines.append("【结构统计】")
            for k, v in self.stats.items():
                lines.append(f"  {k}: {v}")
        lines.append("")
        if not self.issues:
            lines.append("【结论】没有发现明显问题。")
        else:
            order = {"blocker": 0, "major": 1, "minor": 2}
            issues = sorted(self.issues, key=lambda i: order.get(i.level, 3))
            lines.append(f"【优化方案】共 {len(issues)} 条，按重要性排序：")
            for n, it in enumerate(issues, 1):
                tag = {"blocker": "必改", "major": "建议改", "minor": "可选"}[it.level]
                lines.append(f"  {n}. [{tag}] {it.where}")
                lines.append(f"     问题：{it.problem}")
                lines.append(f"     改法：{it.fix}")
        return "\n".join(lines)


# ------------------------------------------------------------------ 取内容
def _cell_text(cell) -> str:
    """单元格正文 + 内嵌表格里的字，一起算进去（否则字数会被低估）。"""
    parts = [p.text for p in cell.paragraphs]
    for tbl in cell.tables:
        for row in tbl.rows:
            for c in row.cells:
                parts.extend(p.text for p in c.paragraphs)
    return "\n".join(x for x in parts if x is not None).strip()


def _best_profile(doc, path: Path, table_index: int | None = None
                  ) -> tuple[str, tpl.TemplateInfo | None, tpl.Mapping]:
    """先按模板行标签试，认不出再按标题切段试；认领节数最多的学科胜出。

    学生自己写的稿子通常没有那张「章节/内容」表，只有「一、实验目的」这种小标题，
    所以表格一条都认不出时，要退到 readback 的标题切段去投票。
    """
    try:
        info = tpl.analyze(path, table_index)
    except Exception:                                  # noqa: BLE001 - 没有表格很正常
        info = None

    best_name, best_n, best_map = "digital", -1, tpl.Mapping()
    for name in profiles():
        secs = sections_for(name)
        if info is not None and info.rows:
            mapping = tpl.map_sections(info, secs)
            n = len(mapping.matched)
        else:
            mapping = tpl.Mapping()
            n = sum(1 for sp in readback.split_spans(doc, secs) if sp.key)
        if n > best_n:
            best_name, best_n, best_map = name, n, mapping
    return best_name, info, best_map


def _extract(doc, path: Path | str, profile: str | None = None,
             table_index: int | None = None
             ) -> tuple[dict[str, str], dict, str, readback.DocView]:
    """取出每节正文，返回 (章节名→正文, 统计, profile, 读回结果)。

    章节表模板和纯标题稿都走同一条路：``readback.read`` 自己判断用哪种，认不出表就切标题。
    """
    path = Path(path)
    used = profile or _best_profile(doc, path, table_index)[0]
    secs = sections_for(used)
    view = readback.read(path, secs, table_index)
    sections = view.by_cn(secs)
    figs, tabs = readback.captions(doc)

    if view.mode == "table":
        info = tpl.analyze(path, table_index)
        table, _, _ = tpl._pick_table(doc, info.table_index)
        rows = [r for r in tpl.map_sections(info, secs).matched.values()]
        inner = sum(len(tpl._distinct_cells(table.rows[r])[1].tables)
                    for r in rows if len(tpl._distinct_cells(table.rows[r])) > 1)
        paras = sum(len(tpl._distinct_cells(table.rows[r])[1].paragraphs)
                    for r in rows if len(tpl._distinct_cells(table.rows[r])) > 1)
        table_rows = len(table.rows)
        inner_tables = inner
        all_rows = table_rows
    else:
        inner_tables = len(doc.tables)
        paras = len(doc.paragraphs)
        all_rows = sum(len(t.rows) for t in doc.tables)

    stats = {
        "识别学科": profiles().get(used, {}).get("name", used),
        "读法": "按章节表" if view.mode == "table" else "按标题切段",
        "章节行": len(view.texts),
        "图片数": len(doc.inline_shapes),
        "内嵌表格数": inner_tables,
        "总段落数": paras,
        "表格行数": all_rows,
        "图题数": len(figs),
        "表题数": len(tabs),
    }
    return sections, stats, used, view


def _missing_caption(figs: list[str], n_img: int) -> list[str]:
    """图题比图多时，猜哪些编号是空题号：连号里最小的、超出图片张数的那些。"""
    try:
        nums = sorted({int(x) for x in figs if x.isdigit()})
    except ValueError:
        return []
    if not nums:
        return []
    have = set(nums[:n_img])
    return [str(n) for n in nums if n not in have][:4]


def _run_fonts(doc, paragraphs=None) -> dict:
    """看正文有没有混进奇怪的字体/字号；``paragraphs`` 为 None 时按章节表取正文单元格。"""
    fonts: dict[str, int] = {}
    sizes: dict[float, int] = {}
    if paragraphs is None:
        paragraphs = []
        table = doc.tables[0]
        for row in table.rows[1:]:
            cells = tpl._distinct_cells(row)
            if len(cells) < 2:
                continue
            paragraphs.extend(cells[1].paragraphs)
    for p in paragraphs:
        for r in p.runs:
            if not r.text.strip():
                continue
            fonts[r.font.name or "(继承)"] = fonts.get(r.font.name or "(继承)", 0) + 1
            if r.font.size:
                pt = round(r.font.size.pt, 1)
                sizes[pt] = sizes.get(pt, 0) + 1
    return {"fonts": fonts, "sizes": sizes}


# ------------------------------------------------------------------ 电路体检
def audit_circ(circ: str | Path) -> dict:
    import xml.etree.ElementTree as ET

    p = Path(circ)
    root = ET.parse(p).getroot()
    circuits = root.findall("circuit")
    names = [c.get("name") for c in circuits]
    main = root.find("main")
    main_name = main.get("name") if main is not None else (names[0] if names else "")

    detail = []
    total_comp = 0
    for c in circuits:
        comps = c.findall("comp")
        wires = c.findall("wire")
        total_comp += len(comps)
        detail.append({
            "name": c.get("name"),
            "components": len(comps),
            "wires": len(wires),
        })
    return {
        "file": p.name,
        "main": main_name,
        "circuits": names,
        "detail": detail,
        "total_components": total_comp,
    }


# ------------------------------------------------------------------ 主流程
def audit_docx(path: str | Path, circ: str | Path | None = None,
               profile: str | None = None, table_index: int | None = None) -> Report:
    path = Path(path)
    doc = Document(str(path))
    sections, stats, profile, view = _extract(doc, path, profile, table_index)
    rep = Report(path=path, sections=sections, stats=stats)

    # 1) 章节完整性
    for name, text in sections.items():
        need = MIN_CHARS.get(name, 0)
        if not text:
            rep.add("blocker", name, "整段空白，模板要求的五段缺一不可。",
                    "补写本节；可先用 `lrg new` 生成同类实验的参考版本再按自己电路改写。", 12)
        elif len(text) < need:
            rep.add("major", name, f"只有 {len(text)} 字，低于建议的 {need} 字。",
                    "按「做了什么→怎么算的→结果是什么」补 2~3 句，把推导链补全。", 5)

    # 2) 设计链要素（数电专属；有表格/图片也算满足，不只看字面词）
    content = "\n".join(sections.values())
    # 只在「确实是数电报告」时查设计链：模板行名长得像五段，不代表内容是电路设计
    digital_like = profile == "digital" and any(k in content for k in DIGITAL_HINTS)
    for label, keys, evidence in (CHAIN if digital_like else []):
        if any(k in content for k in keys):
            continue
        if evidence == "table" and stats["内嵌表格数"] > 0:
            continue
        if evidence == "figure" and stats["图片数"] > 0:
            continue
        if label == "仿真验证" and stats["图片数"] >= 2:
            continue
        rep.add("major", "实验内容/实验原理", f"缺少「{label}」。模板注明「只有电路图不给分」。",
                f"补上 {label} 部分（{keys[0]} 起手，写清每一步的依据）。", 6)

    # 3) 图表
    if stats["图片数"] == 0:
        rep.add("blocker", "实验内容", "整份报告没有一张图。",
                "至少插电路图 + 仿真波形图；用 lrg 的 --circ 可以直接把 .circ 渲染成图。", 10)
    elif stats["图片数"] < 2:
        rep.add("major", "实验内容", "只有一张图，通常需要「电路图 + 波形/仿真结果」两张以上。",
                "补仿真波形或真值表截图。", 4)

    # 3b) 图题、表题：先按题号清点，再和真实张数对账
    figs, tabs = readback.captions(doc)
    n_img = stats["图片数"]
    if n_img and not figs:
        rep.add("minor", "实验内容", f"有 {n_img} 张图但没有任何图题（图1、图2…），评阅时对不上号。",
                "每张图下方加居中图题：图N 电路名称，正文里再用「如图N所示」引一次。", 3)
    elif len(figs) > n_img:
        missing = _missing_caption(figs, n_img)
        rep.add("major", "实验内容",
                f"图题有 {len(figs)} 条、实际只有 {n_img} 张图："
                f"缺 {'、'.join('图' + m for m in missing) if missing else '部分图'}。",
                "要么补图（仿真波形最容易被漏），要么删掉对应的图题——留着空题号最容易被扣分。", 5)
    if stats["内嵌表格数"] and not tabs:
        rep.add("minor", "实验内容", "表格没有表题（表1、表2…），正文里也没法引用。",
                "表格上方加一行居中表题：表N 真值表/状态表，表格跨页时重复表头。", 2)

    # 4) 语言
    body = "\n".join(sections.values())
    hits = [w for w in CASUAL if w in body]
    if hits:
        rep.add("minor", "全文", f"出现口语化表达：{'、'.join(hits[:6])}。",
                "换成「实验中发现…」「由此可知…」这类书面表述。", min(6, 2 * len(hits)))
    fills = [w for w in FILLER if body.count(w) >= 2]
    if fills:
        rep.add("minor", "全文", f"空话套话重复较多：{'、'.join(fills)}。",
                "删掉修饰，直接写现象和原因。", 2)

    # 5) 段落过长
    long_paras = []
    for text in sections.values():
        for line in (text or "").split("\n"):
            if len(line) > 380:
                long_paras.append(line[:24])
    if long_paras:
        rep.add("minor", "实验内容", f"有 {len(long_paras)} 段超过 380 字，阅读吃力。",
                "按「一步一段」拆开，每段只说一个动作或一个结论。", min(4, len(long_paras)))

    # 6) 字体字号
    if view.mode == "table":
        f = _run_fonts(doc)
    else:
        f = _run_fonts(doc, [p for p in doc.paragraphs if (p.text or "").strip()])
    weird = {k: v for k, v in f["fonts"].items() if k not in ("宋体", "黑体", "Times New Roman", "(继承)")}
    if weird:
        rep.add("minor", "排版", f"混入其它字体：{'、'.join(weird)}。",
                "正文统一宋体五号（10.5pt），标题黑体。", 2)
    if len(f["sizes"]) > 3:
        rep.add("minor", "排版", f"字号有 {len(f['sizes'])} 种：{sorted(f['sizes'])}。",
                "正文 10.5pt，表格 9pt，图题 9pt，保持三种以内。", 2)

    # 7) 电路
    if circ:
        info = audit_circ(circ)
        rep.stats["电路文件"] = info["file"]
        rep.stats["主电路"] = info["main"]
        rep.stats["电路个数"] = len(info["circuits"])
        rep.stats["元件总数"] = info["total_components"]
        if info["total_components"] > 90:
            rep.add("minor", "电路图", f"元件共 {info['total_components']} 个，整张截图会糊。",
                    "按功能分块截图（计数器/译码器/门电路各一张），每张配一句说明。", 3)
        subs = [d["name"] for d in info["detail"] if d["components"] < 3]
        if subs:
            rep.add("minor", "电路图", f"这些电路几乎是空的：{'、'.join(subs)}。",
                    "交版前删掉空电路，避免老师以为是没做完。", 1)

    rep.score = max(0, rep.score)
    return rep


def main(argv=None) -> int:
    import sys
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        print("用法: python -m lrg.audit <报告.docx> [电路.circ]")
        return 2
    profile = None
    rest = []
    it = iter(argv)
    for a in it:
        if a in ("--profile", "-p"):
            profile = next(it, None)
        elif a.startswith("--profile="):
            profile = a.split("=", 1)[1]
        else:
            rest.append(a)
    rep = audit_docx(rest[0], rest[1] if len(rest) > 1 else None, profile=profile)
    print(rep.to_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
