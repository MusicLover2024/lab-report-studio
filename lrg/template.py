"""生成一份「通用版」实验报告模板。

为什么要自己造模板：学校下发的那份 A3 表格属于学校资产，不适合直接放进公开仓库。
这里按同样的版面参数（A3、6 行 4 列表格、竖排五段标题）重建一份中性模板，
生成器对结构的要求就写在代码里，谁都能改自己的版本。

版面实测参数（对照原模板）
--------------------------
* 页面 A3 纵向 29.7 × 42.01 cm，页边距 左右 3.17 / 上下 2.54 cm
* 表格 4 列：3.19 / 6.38 / 4.60 / 9.56 cm
* 第 0 行 4 格不合并；第 1~5 行第 2~4 列合并成一个正文区
* 左列是竖排标题（一个字一行）
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

SECTIONS = ["实验目的", "实验原理", "实验内容",
            "实验过程中发现的问题及解决办法", "实验结果及心得体会"]

COL_CM = [3.19, 6.38, 4.60, 9.56]
GUIDE = {
    "实验原理": "简述所用器件的逻辑功能与本次设计依据的基本定理，写到能复现推导为止。",
    "实验内容": ("按顺序写：设计要求 → 真值表/状态表 → 化简过程 → 逻辑图 → 波形验证。"
                 "只贴电路图不计分，推导链条要完整。"),
}


def _font(run, size=12, bold=False, name="宋体"):
    run.font.size = Pt(size)
    run.bold = bold
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:eastAsia", "w:ascii", "w:hAnsi"):
        rfonts.set(qn(attr), name)


def _blank_line(doc, segments):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(6)
    for text, underline in segments:
        r = p.add_run(text)
        _font(r, 12)
        r.underline = underline
    return p


def build_template(out: str | Path, school: str = "×××大学  实验报告",
                   section_names: list[str] | None = None,
                   course: str = "实验报告", paper: str = "a3") -> Path:
    """生成一个通用模板。

    section_names 给定时按它排章节行（配合学科预设）。
    paper: a3（29.7×42.01cm，理工科常见的表格版式）/ a4（21×29.7cm，通用）。
    """
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = Document()
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.PORTRAIT
    if str(paper).lower() == "a4":
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.left_margin = sec.right_margin = Cm(2.54)
        col_cm = [w * 0.707 for w in COL_CM]
    else:
        sec.page_width = Cm(29.7)
        sec.page_height = Cm(42.01)
        sec.left_margin = sec.right_margin = Cm(3.17)
        col_cm = list(COL_CM)
    sec.top_margin = sec.bottom_margin = Cm(2.54)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_after = Pt(18)
    _font(title.add_run(school), 22, bold=True, name="黑体")

    _blank_line(doc, [("            ", True), ("级", False),
                      ("      ", True), ("班        指导教师 ", False),
                      ("              ", True)])
    _blank_line(doc, [("报告人姓名 ", False), ("            ", True),
                      ("学号 ", False), ("              ", True),
                      ("    ", True), ("年", False), ("  ", True), ("月", False),
                      ("  ", True), ("日    成绩：", False), ("      ", True)])

    names = list(section_names or SECTIONS)
    table = doc.add_table(rows=1 + len(names), cols=4)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False

    head = ["课程名称", "", "实验名称", ""]
    for i, text in enumerate(head):
        cell = table.cell(0, i)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _font(p.add_run(text), 10.5, bold=(i in (0, 2)))

    for r, name in enumerate(names, start=1):
        cell = table.cell(r, 1).merge(table.cell(r, 3))
        cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
        p = cell.paragraphs[0]
        p.paragraph_format.first_line_indent = Pt(21)
        _font(p.add_run(GUIDE.get(name, "")), 10.5)

        label = table.cell(r, 0)
        label.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        lp = label.paragraphs[0]
        lp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for ch in name:
            r0 = lp.add_run(ch)
            _font(r0, 10.5, bold=True)
            r0.add_break()

    for row in table.rows:
        for i, w in enumerate(col_cm):
            row.cells[i].width = Cm(w)

    # tblGrid 决定列宽，必须一起改，否则 Word 会按等分渲染
    for i, w in enumerate(col_cm):
        table.columns[i].width = Cm(w)
    tbl_pr = table._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tbl_pr.append(layout)

    doc.save(str(out))
    return out


def ensure_template(path: str | Path) -> Path:
    """模板不存在就生成一份，保证 `pip install` 之后开箱能用。"""
    path = Path(path)
    if not path.exists():
        build_template(path)
    return path


def default_template() -> Path:
    """模板查找顺序：环境变量 → 仓库 assets/ → 包内 assets/ → 用户目录下现造一份。"""
    import os

    env = os.environ.get("LRG_TEMPLATE")
    if env and Path(env).exists():
        return Path(env)

    repo = Path(__file__).resolve().parent.parent / "assets" / "template.docx"
    if repo.exists():
        return repo

    user = Path.home() / ".lrg" / "template.docx"
    return ensure_template(user)


if __name__ == "__main__":
    import sys
    target = sys.argv[1] if len(sys.argv) > 1 else "assets/template.docx"
    print(build_template(target))


# ---------------------------------------------------------------- 内置模板登记表

def _registry_file() -> Path:
    return Path(__file__).resolve().parent / "data" / "templates.json"


def builtin_templates() -> list[dict]:
    """内置模板清单（lrg/data/templates.json）。文件缺了就当没有，不影响自造模板。"""
    f = _registry_file()
    if not f.exists():
        return []
    try:
        import json
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return list(data.get("templates") or [])


def builtin_dir() -> Path:
    """模板 docx 所在目录：包内优先，其次仓库 assets/。"""
    pkg = Path(__file__).resolve().parent / "assets" / "templates"
    if pkg.exists():
        return pkg
    return Path(__file__).resolve().parent.parent / "assets" / "templates"


def template_path(entry: dict) -> Path:
    """登记表里的一条 → 实际 docx 路径（只取文件名，兼容旧的 templates/ 前缀）。"""
    return builtin_dir() / Path(str(entry.get("file", ""))).name


def find_builtin(key: str) -> dict | None:
    """按 id / 中文名 / 英文名模糊找一份内置模板。"""
    k = (key or "").strip().lower()
    if not k:
        return None
    for t in builtin_templates():
        if k in (str(t.get("id", "")).lower(), str(t.get("name", "")).lower()):
            return t
    for t in builtin_templates():
        hay = " ".join(str(t.get(x, "")) for x in ("id", "name", "desc")).lower()
        if k in hay:
            return t
    return None


def resolve_template(arg: str | None) -> tuple[Path | None, str]:
    """`--template` 的值 → (docx 路径, 建议学科)。

    先当路径看（用户自己的模板优先）；不是路径就查内置清单。
    查不到返回 (None, "")，由调用方报错。
    """
    if not arg:
        return None, ""
    p = Path(arg).expanduser()
    if p.exists():
        return p, ""
    t = find_builtin(arg)
    if not t:
        return None, ""
    f = template_path(t)
    return (f if f.exists() else None), str(t.get("profile", ""))
