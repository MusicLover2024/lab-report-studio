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


def build_template(out: str | Path, school: str = "×××大学  数字电子技术基础实验报告",
                   section_names: list[str] | None = None,
                   course: str = "电子技术基础") -> Path:
    """生成一个通用模板。section_names 给定时按它排章节行（配合学科预设）。"""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = Document()
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.PORTRAIT
    sec.page_width = Cm(29.7)
    sec.page_height = Cm(42.01)
    sec.left_margin = sec.right_margin = Cm(3.17)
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
        for i, w in enumerate(COL_CM):
            row.cells[i].width = Cm(w)

    # tblGrid 决定列宽，必须一起改，否则 Word 会按等分渲染
    for i, w in enumerate(COL_CM):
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
