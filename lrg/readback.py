"""把自己排版的报告读回结构化：没有章节表也能认。

`tpl.py` 走的是「学校模板 = 一张表，每行是一个章节」。但学生手上的稿子经常不是这样：
老师发的参考稿、Word 手写的、Markdown 粘进 Word 的，都没有那张表，只有
「一、实验目的」这种小标题。

这里按三种信号切段，再拿章节名去对号：

1. Word 的标题样式（`标题 1` / `Heading 1` / `标题 2`）
2. 中文编号（`一、` `二、` `（三）`）+ 行首短句
3. 加粗且很短的一行（Word 里手敲的伪标题，最常见）

切完还能把改写结果原位写回去——只动纯文字段，段落里的图片、表格一律不碰。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from . import tpl
from .model import SectionDef

# ---------------------------------------------------------------- 标题识别
NUM_HEAD = re.compile(r"^\s*(?:[一二三四五六七八九十]{1,3}\s*[、.．]|"
                      r"[（(]\s*[一二三四五六七八九十]{1,3}\s*[)）]|"
                      r"\d{1,2}\s*[、.．](?!\d)\s*\S|"
                      r"第\s*[一二三四五六七八九十\d]{1,3}\s*(?:部分|节|章))")
END_PUNCT = "。！？；，、：:,.;!?"
MAX_HEAD_LEN = 30

CAPTION_FIG = re.compile(r"^\s*(?:图|Fig\.?|Figure|FIGURE)\s*(\d+(?:\s*[-.．–]\s*\d+)?)"
                         r"\s*(.*)$")
CAPTION_TAB = re.compile(r"^\s*(?:表|Tab\.?|Table|TABLE)\s*(\d+(?:\s*[-.．–]\s*\d+)?)"
                         r"\s*(.*)$")


@dataclass
class Span:
    """一个章节在文档里的位置：标题之后到下一个标题之前。"""

    key: str | None          # 匹配到的章节 key，None 表示没认出来
    label: str               # 原标题原文
    start: int               # 正文起始段落下标（含）
    end: int                 # 结束段落下标（不含）
    matched: float = 0.0

    @property
    def size(self) -> int:
        return max(0, self.end - self.start)


@dataclass
class DocView:
    """一份报告的读回结果。"""

    mode: str                                  # "table" | "heading"
    texts: dict[str, str] = field(default_factory=dict)   # 章节 key → 正文
    spans: list[Span] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)  # 章节 key → 原文标题
    unknown: list[str] = field(default_factory=list)      # 没认出来的标题

    def by_cn(self, sections: list[SectionDef]) -> dict[str, str]:
        """按章节中文名返回正文，方便和 audit 的 sections 对齐。"""
        cn = {s.key: s.cn for s in sections}
        return {cn[k]: v for k, v in self.texts.items() if k in cn}


# ---------------------------------------------------------------- 段落工具
def _style_name(p) -> str:
    try:
        return (p.style.name or "").strip()
    except Exception:                                  # noqa: BLE001 - 损坏样式表
        return ""


def _is_bold(p) -> bool:
    runs = [r for r in p.runs if r.text.strip()]
    if not runs:
        return False
    return all(bool(r.bold) for r in runs)


def _is_styled_heading(p) -> bool:
    name = _style_name(p).lower()
    return name.startswith("heading") or name.startswith("标题") or name in {
        "toc heading", "subtitle"}


def has_drawing(p) -> bool:
    """段落里有没有图片/图形（这种段落不能被覆盖）。"""
    el = p._p
    return bool(el.findall(".//" + qn("w:drawing")) or el.findall(".//" + qn("w:pict")))


def is_heading(p) -> bool:
    text = (p.text or "").strip()
    if not text or len(text) > MAX_HEAD_LEN:
        return False
    if has_drawing(p):
        return False
    if text[-1] in END_PUNCT:
        return False
    if _is_styled_heading(p):
        return True
    if NUM_HEAD.match(text):
        return True
    # 手敲的伪标题：加粗 + 短 + 不像整句（不含句号/逗号堆叠）
    if _is_bold(p) and len(text) <= 20 and "，" not in text:
        return True
    return False


def split_spans(doc, sections: list[SectionDef]) -> list[Span]:
    """按标题切段，并给每段对上章节 key。"""
    paras = doc.paragraphs
    heads: list[tuple[int, str]] = []
    for i, p in enumerate(paras):
        if is_heading(p):
            heads.append((i, (p.text or "").strip()))
    spans: list[Span] = []
    for n, (i, label) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(paras)
        key, score = tpl.match_one(label, sections) if sections else (None, 0.0)
        spans.append(Span(key=key, label=label, start=i + 1, end=end, matched=score))
    return spans


def _span_texts(doc, span: Span) -> str:
    out = [p.text.strip() for p in doc.paragraphs[span.start:span.end]]
    return "\n".join(x for x in out if x)


# ---------------------------------------------------------------- 读回
def read(path: str | Path, sections: list[SectionDef],
         table_index: int | None = None) -> DocView:
    """先试表格模板，认出来的章节不足 2 个就退回标题切段。"""
    path = Path(path)
    doc = Document(str(path))
    view = DocView(mode="heading")

    try:
        info = tpl.analyze(path, table_index)
    except Exception:                                  # noqa: BLE001 - 没有表也算正常
        info = None

    if info is not None and info.rows:
        mapping = tpl.map_sections(info, sections)
        if len(mapping.matched) >= 2:
            table, _, _ = tpl._pick_table(doc, info.table_index)
            view.mode = "table"
            for sec in sections:
                row = mapping.matched.get(sec.key)
                if row is None:
                    continue
                cells = tpl._distinct_cells(table.rows[row])
                if len(cells) < 2:
                    continue
                view.texts[sec.key] = tpl._cell_text(cells[1])
                raw = next((r.raw_label for r in info.rows if r.index == row), "")
                view.labels[sec.key] = tpl.norm_label(raw) or sec.cn
            return view

    spans = split_spans(doc, sections)
    view.spans = spans
    for span in spans:
        if span.key and span.key not in view.texts:
            view.texts[span.key] = _span_texts(doc, span)
            view.labels[span.key] = span.label
        elif not span.key:
            view.unknown.append(span.label)
    return view


# ---------------------------------------------------------------- 原位改写
def cell_is_safe(cell) -> bool:
    """单元格里没有图片、没有内嵌表格时才算安全。

    `_render_blocks` 会先清空整个单元格，图片/内嵌表格会跟着没；所以这类格子
    只给建议、不动原文。
    """
    tc = cell._tc
    if tc.findall(".//" + qn("w:drawing")) or tc.findall(".//" + qn("w:pict")):
        return False
    if tc.findall(".//" + qn("w:tbl")):
        return False
    return True


def span_is_safe(doc, span: Span) -> bool:
    """段落里有图片/表格就不动它，避免把学生的图改没了。"""
    for p in doc.paragraphs[span.start:span.end]:
        if has_drawing(p):
            return False
    return True


def write_span(doc, span: Span, lines: list[str]) -> tuple[int, int]:
    """把若干段落文字写回 span 内，返回 (改了/新增的段落数, 删掉的段落数)。

    * 段落样式沿用 span 第一段的（一般都是正文样式）
    * 超出原段落数的部分，复制现有段落再插到后面
    * 原文多出来的空段落直接删掉，不留一地空行
    """
    paras = doc.paragraphs
    window = paras[span.start:span.end]
    lines = [x for x in (l.rstrip() for l in lines)]
    if not window:
        return 0, 0

    donor = window[0]
    written = 0
    for i, line in enumerate(lines):
        if i < len(window):
            p = window[i]
            if p.runs:
                p.runs[0].text = line
                for r in p.runs[1:]:
                    r.text = ""
            else:
                p.add_run(line)
        else:
            new_p = _clone_paragraph(donor, line)
            window[-1]._p.addnext(new_p._p)
        written += 1

    removed = 0
    for p in window[len(lines):]:
        p._p.getparent().remove(p._p)
        removed += 1
    return written, removed


def _clone_paragraph(src, text: str):
    """复制一段（保留样式与段落格式），换成给定文字。"""
    import copy

    from docx.text.paragraph import Paragraph

    el = copy.deepcopy(src._p)
    for child in list(el):
        if child.tag != qn("w:pPr"):
            el.remove(child)
    p = Paragraph(el, src._parent)
    p.add_run(text)
    return p


# ---------------------------------------------------------------- 图表题
def captions(doc) -> tuple[list[str], list[str]]:
    """收集全文（含表格单元格）的图题、表题编号，用于查「有题无图」。"""
    figs: list[str] = []
    tabs: list[str] = []
    # 合并单元格会让同一个段落被重复返回；按元素本体去重（id() 会因对象回收而重用，
    # 用 is 比较才稳）。
    kept: list = []

    def scan(paragraphs):
        for p in paragraphs:
            if any(p._p is q for q in kept):
                continue
            kept.append(p._p)
            text = (p.text or "").strip()
            if not text:
                continue
            m = CAPTION_FIG.match(text)
            if m:
                figs.append(m.group(1).replace(" ", ""))
                continue
            m = CAPTION_TAB.match(text)
            if m:
                tabs.append(m.group(1).replace(" ", ""))

    scan(doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                scan(cell.paragraphs)
    return sorted(figs, key=_num_key), sorted(tabs, key=_num_key)


def _num_key(text: str):
    """「1」「2」「3-1」按数值排，混着字母的排到后面。"""
    parts = []
    for chunk in text.replace("．", "-").replace(".", "-").split("-"):
        parts.append((0, int(chunk), "") if chunk.isdigit() else (1, 0, chunk))
    return parts
