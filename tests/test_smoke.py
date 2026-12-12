"""冒烟测试：不联网、不开 Word，验证模板 / 生成 / 体检 / 匹配四条主链路。"""

from docx import Document
from docx.shared import Cm

from lrg import audit, build, matcher, template
from lrg.model import Meta, load_library

CM = 360000
FAKE_META = dict(name="张三", sid="202600000000", grade="2026", klass="1",
                 teacher="王老师", date="2026-01-01")


def test_template_geometry(tmp_path):
    path = template.build_template(tmp_path / "tpl.docx")
    doc = Document(str(path))
    sec = doc.sections[0]
    assert round(sec.page_width / CM, 1) == 29.7           # A3 纵向
    assert round(sec.page_height / CM, 2) == 42.01
    table = doc.tables[0]
    assert len(table.rows) == 6 and len(table.columns) == 4
    widths = [round(c.width / CM, 2) for c in table.columns]
    assert widths == [3.19, 6.38, 4.6, 9.56]
    # 正文区 1~5 行是合并单元格
    assert table.cell(1, 1)._tc is table.cell(1, 3)._tc


def test_library_has_seven_experiments():
    specs = load_library()
    assert len(specs) >= 7
    assert "exp06_sync" in {s.id for s in specs}


def test_build_blank_report(tmp_path):
    spec = next(s for s in load_library() if s.id == "blank")
    out = tmp_path / "blank.docx"
    path, builder = build.build_report(spec, Meta(**FAKE_META), out)
    assert path.exists()
    doc = Document(str(path))
    table = doc.tables[0]
    for row in table.rows:
        assert row.height is None                    # 行高改成 auto
    assert "张三" in "".join(p.text for p in doc.paragraphs)
    assert builder.stats["实验内容"] > 100


def test_audit_produces_scores(tmp_path):
    spec = next(s for s in load_library() if s.id == "exp06_sync")
    path, _ = build.build_report(spec, Meta(**FAKE_META), tmp_path / "e6.docx")
    rep = audit.audit_docx(path)
    assert rep.total_chars > 500
    assert 0 <= rep.score <= 100


def test_matcher_hits_sync_counter():
    specs = load_library()
    hit = matcher.match(specs, "同步模五计数器并构成11011序列发生器")
    assert hit is not None and hit.id == "exp06_sync"


def test_render_degrades_without_java():
    """缺 javac / logisim 本体时，出图接口给出可读提示而不是崩溃。"""
    from lrg import render
    ok, msg = render._java_ok()
    assert isinstance(ok, bool) and isinstance(msg, str)
