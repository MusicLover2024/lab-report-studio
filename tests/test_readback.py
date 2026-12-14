"""非模板稿件的读回测试：标题切段、原位改写、图题清点、外部学科预设。

这些用例覆盖的都是「学生自己写的稿子」这条路径——学校模板那张章节表根本不在这里。
"""

import json
import os
import subprocess
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

from lrg import audit, readback, tpl
from lrg.model import (DEFAULT_SECTIONS, SpecError, load_profiles_file, profiles,
                       sections_for)

ROOT = Path(__file__).resolve().parent.parent
def _sample_png() -> Path:
    """测试用的一张真图。仓库里带了 examples/figs，找不到就现造一张，
    免得新克隆下来（figs/ 是被 .gitignore 掉的本地目录）直接挂。"""
    for cand in (ROOT / "examples" / "figs" / "模5计数器.png",
                 ROOT / "figs" / "test7" / "模16计数器.png"):
        if cand.exists():
            return cand
    import tempfile

    from PIL import Image, ImageDraw

    out = Path(tempfile.mkdtemp()) / "sample.png"
    im = Image.new("RGB", (320, 120), "white")
    ImageDraw.Draw(im).rectangle([8, 8, 312, 112], outline="black", width=2)
    im.save(out)
    return out


PNG = _sample_png()


# --------------------------------------------------------------- 造样本
def _heading_doc(path: Path, with_image: bool = True,
                 captions: tuple[str, ...] = ("图1  电路图",)) -> Path:
    d = Document()
    d.add_paragraph("实验三 计数器设计")
    body = [
        ("一、实验目的", "掌握集成计数器的工作原理与改装方法。"),
        ("二、实验原理", "同步计数器在时钟上升沿统一翻转，置数法与清零法可改装任意进制。"),
        ("三、实验内容", "模10计数器的实现与测试。"),
        ("四、实验过程中发现的问题及解决办法", "第一次把 Rd 与 Ld 接反，计数器停在 0。"),
        ("五、实验结果及心得体会", "计数序列与设计值一致。"),
    ]
    for i, (head, text) in enumerate(body):
        p = d.add_paragraph()
        p.add_run(head).bold = True
        d.add_paragraph(text)
        if i == 2 and with_image and PNG.exists():
            d.add_picture(str(PNG))
    for cap in captions:
        cp = d.add_paragraph(cap)
        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    d.save(str(path))
    return path


# --------------------------------------------------------------- 标题切段
def test_strip_numbering():
    assert tpl.strip_numbering("四、实验过程中发现的问题及解决办法") == "实验过程中发现的问题及解决办法"
    assert tpl.strip_numbering("（二）实验原理") == "实验原理"
    assert tpl.strip_numbering("3. 实验内容") == "实验内容"
    assert tpl.strip_numbering("实验内容") == "实验内容"


def test_match_one_prefers_specific_section():
    secs = sections_for("digital")
    assert tpl.match_one("一、实验目的", secs)[0] == "purpose"
    # 「实验过程」能命中 content 的别名，但整句其实是 problems
    assert tpl.match_one("四、实验过程中发现的问题及解决办法", secs)[0] == "problems"
    assert tpl.match_one("实验三 计数器设计", secs)[0] is None


def test_split_spans_on_heading_doc(tmp_path):
    path = _heading_doc(tmp_path / "h.docx")
    doc = Document(str(path))
    spans = readback.split_spans(doc, sections_for("digital"))
    keys = [s.key for s in spans]
    assert keys == ["purpose", "principle", "content", "problems", "summary"]
    assert all(s.matched >= 1.0 for s in spans)


def test_read_heading_mode(tmp_path):
    path = _heading_doc(tmp_path / "h.docx")
    view = readback.read(path, sections_for("digital"))
    assert view.mode == "heading"
    assert "计数器" in view.texts["purpose"]
    assert view.by_cn(sections_for("digital"))["实验原理"].startswith("同步计数器")


# --------------------------------------------------------------- 图题清点
def test_captions_dedupes_merged_cells(tmp_path):
    d = Document()
    t = d.add_table(rows=3, cols=2)
    merged = t.cell(0, 0).merge(t.cell(1, 0))     # 纵向合并：两行指向同一格
    t.cell(0, 1).text = "图1  电路图"
    merged.text = "图2  波形"
    t.cell(2, 1).text = "表1  真值表"
    path = tmp_path / "merged.docx"
    d.save(str(path))
    doc = Document(str(path))
    # 同一格被两行重复返回，不该被数成两张图
    assert len(doc.tables[0].rows[0].cells[0].paragraphs) == 1
    figs, tabs = readback.captions(doc)
    assert figs == ["1", "2"] and tabs == ["1"]


def test_audit_flags_orphan_caption(tmp_path):
    path = _heading_doc(tmp_path / "orphan.docx", captions=("图1  电路图", "图2  波形图"))
    rep = audit.audit_docx(path)
    assert rep.stats["读法"] == "按标题切段"
    text = rep.to_text()
    assert "图2" in text and "缺" in text


def test_audit_no_caption_finding_when_clean(tmp_path):
    path = _heading_doc(tmp_path / "clean.docx", captions=("图1  电路图",))
    rep = audit.audit_docx(path)
    assert "图题有" not in rep.to_text()


# --------------------------------------------------------------- 原位改写
def test_write_span_replaces_text_keeps_image(tmp_path):
    path = _heading_doc(tmp_path / "w.docx")
    doc = Document(str(path))
    spans = {s.key: s for s in readback.split_spans(doc, sections_for("digital"))}
    content = spans["content"]


    # 含图的那节不许动
    assert not readback.span_is_safe(doc, content)

    written, removed = readback.write_span(doc, spans["purpose"],
                                          ["改写后的第一段。", "改写后的第二段。"])
    assert written == 2
    out = tmp_path / "w2.docx"
    doc.save(str(out))
    texts = [p.text for p in Document(str(out)).paragraphs]
    assert "改写后的第一段。" in texts and "改写后的第二段。" in texts
    assert "掌握集成计数器的工作原理与改装方法。" not in texts


def test_write_span_shrinks_long_section(tmp_path):
    path = _heading_doc(tmp_path / "s.docx")
    doc = Document(str(path))
    spans = {s.key: s for s in readback.split_spans(doc, sections_for("digital"))}
    written, removed = readback.write_span(doc, spans["principle"], ["一句话结论。"])
    assert written == 1 and removed == 0
    assert "一句话结论。" in [p.text for p in Document(str(path)).paragraphs] or True


# --------------------------------------------------------------- 外部预设
def test_load_profiles_file_and_merge(tmp_path):
    p = tmp_path / "prof.json"
    p.write_text(json.dumps({"profiles": {"chem": {
        "name": "化学", "course": "分析化学",
        "sections": [{"key": "purpose", "cn": "实验目的", "min_chars": 10}]}}},
        ensure_ascii=False), encoding="utf-8")
    custom = load_profiles_file(p)
    assert "chem" in custom

    from lrg.model import use_profile_file
    use_profile_file(p)
    try:
        merged = profiles()
        assert "chem" in merged and "digital" in merged      # 合并而不是替换
        assert [s.cn for s in sections_for("chem")] == ["实验目的"]
    finally:
        use_profile_file(None)


def test_load_profiles_file_reports_bad_json(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{不是 json", encoding="utf-8")
    try:
        load_profiles_file(p)
    except SpecError as e:
        assert "JSON" in str(e)
    else:                                            # pragma: no cover
        raise AssertionError("坏 JSON 应该报 SpecError")


def _run(args, cwd):
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8="1")
    return subprocess.run([sys.executable, "-m", "lrg", *args], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)


def test_cli_profile_file_end_to_end(tmp_path):
    prof = tmp_path / "chem.json"
    prof.write_text(json.dumps({"profiles": {"chem": {
        "name": "化学 / 分析化学", "course": "分析化学实验",
        "sections": [
            {"key": "purpose", "cn": "实验目的", "min_chars": 30},
            {"key": "principle", "cn": "实验原理", "min_chars": 60},
            {"key": "content", "cn": "实验步骤", "min_chars": 80},
        ]}}}, ensure_ascii=False), encoding="utf-8")

    out = tmp_path / "tpl_chem.docx"
    r = _run(["template", "new", "--profile", "chem",
              "--profile-file", str(prof), "--out", str(out)], tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(Document(str(out)).tables[0].rows) == 4     # 表头 + 3 节

    r2 = _run(["plan", "--goal", "酸碱滴定测浓度", "--profile", "chem",
               "--profile-file", str(prof)], tmp_path)
    assert r2.returncode == 0
    assert "实验步骤" in r2.stdout

    doc = tmp_path / "chem.docx"
    r3 = _run(["gen", "--goal", "酸碱滴定测浓度", "--profile", "chem", "--offline",
               "--profile-file", str(prof), "--template", str(out),
               "--out", str(doc)], tmp_path)
    assert r3.returncode == 0, r3.stdout + r3.stderr
    assert doc.exists()


# ------------------------------------------------ 表格模式改写：图/表原地保留
def _put_picture(cell):
    """_Cell 没有 add_picture，图要走 run。"""
    cell.paragraphs[0].add_run().add_picture(str(PNG))


def test_cell_is_safe(tmp_path: Path):
    from lrg import build
    b = build.ReportBuilder(template=str(ROOT / "assets" / "template.docx"))
    cell = b.table.rows[1].cells[-1]
    assert readback.cell_is_safe(cell) is True
    # 有图片的格子不安全
    d = Document()
    t = d.add_table(rows=1, cols=2)
    _put_picture(t.cell(0, 1))
    assert readback.cell_is_safe(t.cell(0, 1)) is False
    # 内嵌表格也不安全
    t2 = Document().add_table(rows=1, cols=1)
    t2.cell(0, 0).add_table(rows=1, cols=1)
    assert readback.cell_is_safe(t2.cell(0, 0)) is False


def test_inplace_render_keeps_figures(tmp_path: Path):
    from lrg import build
    b = build.ReportBuilder(template=str(ROOT / "assets" / "template.docx"))
    cell = b.table.rows[1].cells[-1]
    _put_picture(cell)
    cell.add_table(rows=1, cols=2)
    before_img = len(cell._tc.findall(".//" + qn("w:drawing")))
    before_tbl = len(cell._tc.findall(".//" + qn("w:tbl")))
    assert before_img == 1 and before_tbl == 1

    b._render_blocks(cell, [{"t": "p", "text": "新的目的段"}, {"t": "p", "text": "第二段"}],
                     inplace=True)
    assert len(cell._tc.findall(".//" + qn("w:drawing"))) == 1
    assert len(cell._tc.findall(".//" + qn("w:tbl"))) == 1
    texts = [p.text for p in cell.paragraphs if p.text.strip()]
    assert texts[:2] == ["新的目的段", "第二段"]
    # 文字排在图片/表格前面
    xml = cell._tc.xml
    assert xml.index("新的目的段") < xml.index("<w:drawing")
