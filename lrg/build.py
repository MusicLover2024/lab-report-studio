"""把一份 Spec 填进学校那份 .docx 模板，产出可直接交的报告。

模板的真实结构（已实测）
------------------------
* A3 纵向，共 8 个段落 + 1 个 6 行 4 列表格；
* 段落 3 是「____级____班  指导教师 ____」，段落 5 是「报告人姓名/学号/日期/成绩」，
  填空处靠下划线实现，所以这里按 run 重写并保留 underline，不整段覆盖；
* 表格行：0 课程名称|实验名称（4 格），1 实验目的，2 实验原理，3 实验内容，
  4 实验过程中发现的问题及解决办法，5 实验结果及心得体会；
  1~5 行的第 2~4 列是合并单元格，直接填 cells[1] 即可，不需要克隆行；
* 第 2、3、4 行原本带固定行高，内容一多就会溢出页面 —— 必须改成 AUTO 并去掉
  cantSplit，让 Word 自己分页。
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from . import tpl
from .model import Meta, Spec, blocks_plain_text
from .template import default_template

ROOT = Path(__file__).resolve().parent.parent

BODY_FONT = "宋体"
BODY_SIZE = 10.5
TABLE_SIZE = 9
CAPTION_SIZE = 9
LINE_SPACING = 1.15
MAX_IMG_CM = 19.0


# ------------------------------------------------------------------ 低层工具
def _font(run, size=BODY_SIZE, bold=False, font=BODY_FONT, color=None, italic=False):
    run.font.name = font
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), font)
    rfonts.set(qn("w:ascii"), font)
    rfonts.set(qn("w:hAnsi"), font)


def _fmt_par(p, align=None, indent_chars=0.0, space_before=0, space_after=2, line=LINE_SPACING):
    pf = p.paragraph_format
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    pf.line_spacing = line
    if align is not None:
        p.alignment = align
    if indent_chars:
        pf.first_line_indent = Pt(BODY_SIZE * indent_chars)
    return p


def _clear_cell(cell):
    """清空单元格内所有段落/表格，返回一个可复用的空段落。"""
    tc = cell._tc
    for child in list(tc):
        if child.tag in (qn("w:p"), qn("w:tbl")):
            tc.remove(child)
    return cell.add_paragraph()


def _clear_cell_text(cell):
    """清掉文字段落，保留图片段落、图题/表题和内嵌表格，返回第一个保留节点（插入锚点）。

    图题是普通文字段落，必须一起留下，否则改写完就是「有图无题」——体检会直接扣分。
    """
    from .readback import CAPTION_FIG, CAPTION_TAB

    tc = cell._tc
    anchor = None
    for child in list(tc):
        if child.tag == qn("w:p"):
            text = "".join(n.text or "" for n in child.findall(".//" + qn("w:t")))
            is_media = bool(child.findall(".//" + qn("w:drawing"))
                            or child.findall(".//" + qn("w:pict")))
            is_caption = bool(CAPTION_FIG.match(text) or CAPTION_TAB.match(text))
            if is_media or is_caption:
                if anchor is None:
                    anchor = child
                continue
            tc.remove(child)
        elif child.tag == qn("w:tbl"):
            if anchor is None:
                anchor = child
    return anchor


def _shade(cell, fill="DEEAF6"):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcpr.append(shd)


def _row_auto(row):
    """去掉固定行高与「禁止跨页断行」，让长内容自己分页。"""
    trpr = row._tr.get_or_add_trPr()
    for tag in ("w:trHeight", "w:cantSplit"):
        for el in trpr.findall(qn(tag)):
            trpr.remove(el)
    row.height_rule = WD_ROW_HEIGHT_RULE.AUTO


def _find_par(pars, keys):
    """按正文关键词定位页眉行，避免模板段落顺序一变就填错位置。"""
    for p in pars:
        text = p.text or ""
        if all(k in text for k in keys):
            return p
    return None


def _set_runs(par, segments, size=12, bold=True):
    """按 [(文本, 是否下划线)] 重写段落，保留模板的填空下划线风格。"""
    for r in list(par.runs):
        r._element.getparent().remove(r._element)
    for text, underline in segments:
        run = par.add_run(text)
        _font(run, size=size, bold=bold)
        run.underline = underline


# ------------------------------------------------------------------ 构建器
class ReportBuilder:
    def __init__(
        self,
        template: str | Path | None = None,
        fig_resolver: Callable[[str], Path | None] | None = None,
        table_index: int | None = None,
    ):
        self.template = Path(template) if template else default_template()
        if not self.template.exists():
            raise FileNotFoundError(f"模板不存在: {self.template}")
        self.doc = Document(str(self.template))
        self.fig_resolver = fig_resolver
        self.fig_no = 0
        self.tab_no = 0
        self.stats: dict[str, int] = {}
        self.missing_figs: list[str] = []
        self.mapping: tpl.Mapping | None = None
        self.table_index = table_index

        if len(self.doc.tables) < 1:
            raise RuntimeError("模板里没有表格，结构与预期不符")
        self.table, idx, n = tpl._pick_table(self.doc, table_index)
        self.table_index = idx
        self.tinfo = tpl.analyze(self.template, idx)
        self.tinfo.n_tables = n

    # -- 封面/页眉 --------------------------------------------------
    def fill_meta(self, meta: Meta):
        ps = self.doc.paragraphs
        if meta.school_title and ps:
            par = ps[0]
            if par.runs:
                par.runs[0].text = meta.school_title
            else:
                _font(par.add_run(meta.school_title), size=22, bold=True, font="黑体")

        par = _find_par(ps, ("指导教师",))
        if par is None and len(ps) > 3:
            par = ps[3]
        if par is not None:
            _set_runs(par, [
                (f"{meta.grade:^9}", True),
                ("级", False),
                (f"{meta.klass:^6}", True),
                ("班        指导教师 ", False),
                (f"{meta.teacher:^13}", True),
            ])
            par.paragraph_format.first_line_indent = Pt(0)

        par = _find_par(ps, ("报告人姓名", "学号"))
        if par is None and len(ps) > 5:
            par = ps[5]
        if par is not None:
            _set_runs(par, [
                ("报告人姓名 ", False),
                (f"{meta.name:<11}", True),
                ("学号 ", False),
                (f"{meta.sid:<12}", True),
                ("  ", False),
                (f"{meta.year:^5}", True),
                ("年", False),
                (f"{meta.month:^3}", True),
                ("月", False),
                (f"{meta.day:^3}", True),
                ("日    成绩：", False),
                ("        ", True),
            ])

    # -- 表头两行 ---------------------------------------------------
    def fill_table_header(self, spec: Spec, meta: Meta):
        """写「课程名称 | 课程 | 实验名称 | 标题」这一行。

        通用模板可能是 2 格（实验名称|标题）、4 格，或者干脆没有这一行，
        这里按实际格数适配，认不出就跳过。
        """
        row0 = self.table.rows[0]
        cells = tpl._distinct_cells(row0)
        label0 = tpl.norm_label(tpl._cell_text(cells[0])) if cells else ""
        if "课程" not in label0 and "实验名称" not in label0:
            return
        _row_auto(row0)
        if len(cells) >= 4:
            vals = [("课程名称", True), (spec.course or "实验课", False),
                    ("实验名称", True), (spec.title, False)]
        elif len(cells) == 3:
            vals = [("实验名称", True), (spec.title, False)]
        else:
            vals = [("实验名称", True), (spec.title, False)]
        for cell, (text, is_label) in zip(cells, vals):
            p = _clear_cell(cell)
            _fmt_par(p, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=0)
            _font(p.add_run(text), size=BODY_SIZE, bold=is_label)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

    # -- 五个正文段 -------------------------------------------------
    def fill_sections(self, spec: Spec):
        """按「模板行 ↔ 章节」映射填充，而不是「第 1 行填实验目的」。"""
        self.mapping = tpl.map_sections(self.tinfo, spec.sections)
        for sec in spec.sections:
            row_idx = self.mapping.matched.get(sec.key)
            if row_idx is None:
                continue
            row = self.table.rows[row_idx]
            _row_auto(row)
            cells = tpl._distinct_cells(row)
            if len(cells) < 2:
                continue
            cell = cells[1]
            self._render_blocks(cell, spec.blocks(sec.key))
            text = blocks_plain_text(spec.blocks(sec.key))
            self.stats[sec.cn] = len(text)

    def _render_blocks(self, cell, blocks, inplace: bool = False):
        """把 blocks 写进单元格。

        inplace=True 用于「改写别人的稿子」：只换文字段落，单元格里的图片和
        内嵌表格原地保留，新文字插在它们前面。
        """
        anchor = _clear_cell_text(cell) if inplace else None
        first = None if inplace else _clear_cell(cell)
        used_first = False

        def _next_par():
            nonlocal first
            if first is not None:
                p, first = first, None
                return p
            p = cell.add_paragraph()
            if anchor is not None:
                anchor.addprevious(p._p)
            return p
        for blk in blocks:
            t = blk["t"]
            if t == "p":
                p = _next_par()
                _fmt_par(p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, indent_chars=2)
                _font(p.add_run(str(blk.get("text", ""))), size=BODY_SIZE, bold=bool(blk.get("bold")))
                used_first = True
            elif t == "h":
                p = _next_par()
                _fmt_par(p, space_before=4, space_after=2)
                _font(p.add_run(str(blk.get("text", ""))), size=BODY_SIZE, bold=True)
                used_first = True
            elif t == "list":
                items = blk.get("items") or []
                style = blk.get("style", "paren")     # paren / dot / none
                for i, it in enumerate(items, start=1):
                    p = _next_par()
                    _fmt_par(p, indent_chars=2, space_after=1)
                    if style == "dot":
                        prefix = f"{i}. "
                    elif style == "none":
                        prefix = ""
                    else:
                        prefix = f"（{i}）"
                    if prefix:
                        _font(p.add_run(prefix), size=BODY_SIZE)
                    _font(p.add_run(str(it)), size=BODY_SIZE)
                    used_first = True
            elif t == "formula":
                p = _next_par()
                _fmt_par(p, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=3)
                _font(p.add_run(str(blk.get("text", ""))), size=BODY_SIZE, font="Times New Roman")
                used_first = True
            elif t == "note":
                p = _next_par()
                _fmt_par(p, indent_chars=2, space_after=2)
                _font(p.add_run(str(blk.get("text", ""))), size=BODY_SIZE,
                      italic=True, color=RGBColor(0x80, 0x80, 0x80))
                used_first = True
            elif t == "spacer":
                p = _next_par()
                _fmt_par(p, space_after=int(blk.get("size", 4)))
                used_first = True
            elif t == "table":
                used_first = self._render_table(cell, blk) or used_first
            elif t in ("img", "fig"):
                used_first = self._render_figure(cell, blk) or used_first
        if not used_first:
            p = _next_par()
            _fmt_par(p, space_after=0)
            _font(p.add_run(""), size=BODY_SIZE)

    def _render_table(self, cell, blk) -> bool:
        headers = blk.get("headers") or []
        rows = blk.get("rows") or []
        if not headers and not rows:
            return False
        ncol = len(headers) if headers else len(rows[0])
        widths = blk.get("widths") or [max(1.4, 17.9 / ncol)] * ncol
        tbl = cell.add_table(rows=0, cols=ncol)
        tbl.style = "Table Grid"
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False

        def fill(row_cells, values, bold=False, header=False):
            for c, v in zip(row_cells, values):
                p = _clear_cell(c)
                _fmt_par(p, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=0, line=1.0)
                _font(p.add_run(str(v)), size=TABLE_SIZE, bold=bold)
                c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                if header:
                    _shade(c)

        if headers:
            fill(tbl.add_row().cells, headers, bold=True, header=True)
        for r in rows:
            fill(tbl.add_row().cells, r)
        for row in tbl.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)

        if blk.get("caption"):
            self.tab_no += 1
            cap = cell.add_paragraph()
            _fmt_par(cap, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=2, space_after=4)
            _font(cap.add_run(f"表{self.tab_no}  {blk['caption']}"), size=CAPTION_SIZE, bold=True)
        else:
            _fmt_par(cell.add_paragraph(), space_after=2)
        return True

    def _render_figure(self, cell, blk) -> bool:
        path: Path | None = None
        if blk["t"] == "fig":
            name = blk.get("circuit") or blk.get("name") or ""
            if self.fig_resolver:
                path = self.fig_resolver(name)
            if path is None:
                self.missing_figs.append(name)
                p = cell.add_paragraph()
                _fmt_par(p, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
                _font(p.add_run(f"【此处插入图：{name}（在 Logisim 里截图后替换本行）】"),
                      size=BODY_SIZE, italic=True, color=RGBColor(0x90, 0x90, 0x90))
                return True
        else:
            raw = blk.get("path") or ""
            path = Path(raw)
            if not path.is_absolute():
                path = ROOT / raw
            if not path.exists():
                self.missing_figs.append(raw)
                p = cell.add_paragraph()
                _fmt_par(p, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
                _font(p.add_run(f"【图片缺失：{raw}】"), size=BODY_SIZE, italic=True,
                      color=RGBColor(0x90, 0x90, 0x90))
                return True

        width_cm = float(blk.get("width_cm") or 17.4)
        width_cm = min(width_cm, MAX_IMG_CM)
        # 太高的图限制一下，避免一张图吃掉一整页
        try:
            from PIL import Image  # noqa: PLC0415
            with Image.open(path) as im:
                ratio = im.height / max(1, im.width)
            max_h = float(blk.get("max_h_cm") or 12.5)
            if width_cm * ratio > max_h:
                width_cm = max_h / ratio
        except Exception:      # noqa: BLE001  —— 没有 Pillow 也照样能插
            pass

        p = cell.add_paragraph()
        _fmt_par(p, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=3, space_after=1)
        p.add_run().add_picture(str(path), width=Cm(width_cm))

        self.fig_no += 1
        caption = blk.get("caption") or path.stem
        cap = cell.add_paragraph()
        _fmt_par(cap, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
        _font(cap.add_run(f"图{self.fig_no}  {caption}"), size=CAPTION_SIZE, bold=True)
        return True

    # -- 收尾 -------------------------------------------------------
    def save(self, out: str | Path) -> Path:
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(str(out))
        return out


def build_report(
    spec: Spec,
    meta: Meta,
    out: str | Path,
    template: str | Path | None = None,
    fig_resolver: Callable[[str], Path | None] | None = None,
) -> tuple[Path, ReportBuilder]:
    b = ReportBuilder(template=template, fig_resolver=fig_resolver)
    b.fill_meta(meta)
    b.fill_table_header(spec, meta)
    b.fill_sections(spec)
    path = b.save(out)
    return path, b
