"""模板识别：读用户上传的 .docx，认出每个章节行该填到哪里。

学校的模板千奇百怪——两栏、四栏、章节名写成「实验步骤」、有的还带「备注」列。
所以填充不能靠「第 3 行就是实验内容」这种位置约定，而是：

1. ``analyze()`` 把表格拆成一行行的 ``RowInfo``（行号、行标签、该行的填写格）；
2. ``map_sections()`` 用章节定义的 ``aliases`` 去认标签：完全相等 → 包含 →
   相似度（difflib）→ 可选的大模型兜底；
3. ``build`` 按映射填，认不出的行保持原样并在报告末尾提示。

这样同一份代码既能填学校的 A3 六行表，也能填别人自己画的两栏表。
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from .model import SectionDef

_PUNCT = " \t\r\n\u3000:：.。、·・-_—()（）[]【】"


def norm_label(text: str) -> str:
    """行标签归一：去掉换行（竖排单字标签）、空白、标点。"""
    return re.sub(rf"[{re.escape(_PUNCT)}]", "", text or "")


# 标题前的编号：一、 （二） 3. 第四节
NUM_PREFIX = (r"^\s*(?:[一二三四五六七八九十]{1,3}\s*[、.．]"
              r"|[（(]\s*[一二三四五六七八九十]{1,3}\s*[)）]"
              r"|\d{1,2}\s*[、.．](?!\d)"
              r"|第\s*[一二三四五六七八九十\d]{1,3}\s*(?:部分|节|章))")


def strip_numbering(label: str) -> str:
    """去掉「一、」「（三）」「3.」这类序号，只留标题本体。"""
    return re.sub(NUM_PREFIX, "", label or "", count=1).strip()


@dataclass
class RowInfo:
    index: int                 # 表格行号
    label: str                 # 归一后的行标签
    raw_label: str             # 原样（含换行），用于给人看
    fill_index: int            # 该行从第几列开始是填写区；-1 表示没有填写区
    n_cells: int               # 该行实际的（去重后）单元格数
    filled: bool = False       # 原本已经有内容

    def to_dict(self) -> dict:
        return {"row": self.index, "label": self.label,
                "fill_col": self.fill_index, "cells": self.n_cells,
                "filled": self.filled}


@dataclass
class TemplateInfo:
    path: Path
    table_index: int
    n_tables: int
    rows: list[RowInfo] = field(default_factory=list)
    page_w_cm: float = 0.0
    page_h_cm: float = 0.0
    header: list[str] = field(default_factory=list)   # 表格外的段落（标题、姓名行）

    @property
    def section_rows(self) -> list[RowInfo]:
        return [r for r in self.rows if r.fill_index > 0]

    def to_dict(self) -> dict:
        return {
            "path": str(self.path),
            "page": [round(self.page_w_cm, 2), round(self.page_h_cm, 2)],
            "table_index": self.table_index,
            "tables": self.n_tables,
            "header": self.header,
            "rows": [r.to_dict() for r in self.rows],
        }


def _distinct_cells(row) -> list:
    """合并单元格在 row.cells 里会重复出现，这里按底层 <w:tc> 去重。"""
    seen, out = set(), []
    for c in row.cells:
        key = id(c._tc)
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def _cell_text(cell) -> str:
    parts = []
    for p in cell.paragraphs:
        parts.append(p.text)
    for t in cell.tables:                     # 嵌套表里的文字也算，避免误判为空
        for r in t.rows:
            for c in r.cells:
                parts.append(c.text)
    return "\n".join(parts)


def _pick_table(doc, table_index: int | None) -> tuple[Table, int, int]:
    """默认挑「行数最多」的表——章节表通常就是它。"""
    tables = list(doc.tables)
    if not tables:
        raise ValueError("这个 .docx 里没有表格，无法按行列填充（可以用 --plain 生成为纯段落版）")
    if table_index is None:
        idx = max(range(len(tables)), key=lambda i: len(tables[i].rows))
    else:
        if not 0 <= table_index < len(tables):
            raise ValueError(f"table_index={table_index} 越界，文档共 {len(tables)} 个表")
        idx = table_index
    return tables[idx], idx, len(tables)


def analyze(path: str | Path, table_index: int | None = None) -> TemplateInfo:
    path = Path(path)
    doc = Document(str(path))
    sec = doc.sections[0]
    info = TemplateInfo(
        path=path,
        table_index=table_index or 0,
        n_tables=len(doc.tables),
        page_w_cm=round(sec.page_width.cm, 2),
        page_h_cm=round(sec.page_height.cm, 2),
    )
    table, idx, n = _pick_table(doc, table_index)
    info.table_index, info.n_tables = idx, n

    body_table_ids = {id(t._tbl) for t in doc.tables}
    info.header = [p.text.strip() for p in doc.paragraphs if p.text.strip()]

    for i, row in enumerate(table.rows):
        cells = _distinct_cells(row)
        if not cells:
            continue
        raw = _cell_text(cells[0])
        label = norm_label(raw)
        fill_index = 1 if len(cells) >= 2 else -1
        filled = bool(fill_index > 0 and _cell_text(cells[1]).strip())
        # 标签格自己占满整行（单格表）时，说明这行不是「标签|内容」结构
        if len(cells) == 1:
            fill_index = -1
        info.rows.append(RowInfo(i, label, raw, fill_index, len(cells), filled))
    _ = body_table_ids
    return info


# ---------------------------------------------------------------- 章节映射
@dataclass
class Mapping:
    rows: dict[int, str] = field(default_factory=dict)     # 行号 → 章节 key
    matched: dict[str, int] = field(default_factory=dict)  # key → 行号
    missing: list[str] = field(default_factory=list)       # 模板里没找到的章节显示名
    unknown: list[int] = field(default_factory=list)       # 没认出来的行号

    def to_dict(self) -> dict:
        return {"rows": self.matched, "missing": self.missing, "unknown": self.unknown}


def _score(label: str, sec: SectionDef) -> float:
    best = 0.0
    for name in sec.names():
        cand = norm_label(name)
        if not cand or not label:
            continue
        if label == cand:
            return 3.0
        if cand in label or label in cand:
            # 覆盖得越多的候选越可信：「实验过程」和「实验过程中发现的问题及解决办法」
            # 都能命中同一行时要选长的那个，否则「问题」那节会被「内容」抢走。
            best = max(best, 2.0 + min(len(cand), 60) / 100.0)
        best = max(best, difflib.SequenceMatcher(None, label, cand).ratio())
    return best


def match_one(label: str, sections: list[SectionDef],
              threshold: float = 0.55) -> tuple[str | None, float]:
    """单个标题（不是表格行）→ 章节 key；对不上返回 (None, 分数)。"""
    text = norm_label(strip_numbering(label))
    best, best_score = None, 0.0
    for sec in sections:
        sc = _score(text, sec)
        if sc > best_score:
            best, best_score = sec.key, sc
    if best_score < threshold:
        return None, best_score
    return best, best_score


def map_sections(info: TemplateInfo, sections: list[SectionDef],
                 threshold: float = 0.62) -> Mapping:
    """把模板行和章节定义对上号。一行最多认领一个章节，一个章节也只占一行。"""
    m = Mapping()
    used_rows: set[int] = set()
    for sec in sections:
        best_row, best_score = None, 0.0
        for row in info.section_rows:
            if row.index in used_rows:
                continue
            sc = _score(row.label, sec)
            if sc > best_score:
                best_row, best_score = row.index, sc
        if best_row is not None and best_score >= threshold:
            m.rows[best_row] = sec.key
            m.matched[sec.key] = best_row
            used_rows.add(best_row)
        else:
            m.missing.append(sec.cn)
    m.unknown = [r.index for r in info.section_rows if r.index not in used_rows]
    return m


def describe(info: TemplateInfo, mapping: Mapping | None = None) -> str:
    """人看的模板体检报告。"""
    lines = [
        f"模板: {info.path}",
        f"页面: {info.page_w_cm} × {info.page_h_cm} cm"
        f"（{'A3' if abs(info.page_w_cm - 29.7) < 1 and abs(info.page_h_cm - 42.01) < 1 else '非 A3'}）",
        f"表格: 共 {info.n_tables} 个，采用第 {info.table_index} 个",
        f"表头段落: {len(info.header)} 段 → {info.header[:3]}",
        "",
        "  行  ≤  标签                        填写列  已有内容",
        "  " + "-" * 58,
    ]
    for r in info.rows:
        show = r.raw_label.replace("\n", "⏎")
        show = show if len(show) <= 24 else show[:23] + "…"
        lines.append(f"  {r.index:<2}  |  {show:<26}  "
                     f"{('第%d列' % (r.fill_index + 1)) if r.fill_index > 0 else '——':<7}  "
                     f"{'有' if r.filled else ''}")
    if mapping:
        lines += ["", "章节映射:"]
        for key, row in mapping.matched.items():
            lines.append(f"  ✓ 第 {row} 行 → {key}")
        if mapping.missing:
            lines.append(f"  ! 模板未提供: {', '.join(mapping.missing)}（这些章节会被跳过）")
        if mapping.unknown:
            lines.append(f"  ? 未识别的行: {mapping.unknown}（保持原样）")
    return "\n".join(lines)
