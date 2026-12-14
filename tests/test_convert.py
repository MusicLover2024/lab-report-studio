"""格式转换测试：docx → html / md / txt / pdf / png。

PDF/PNG 依赖 PyMuPDF，机器上没有就跳过那两条，其余照跑。
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from docx import Document

from lrg import convert
from lrg.model import SpecError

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
HAS_PDF = convert.backends()["pdf"]


def _sample(path: Path) -> Path:
    """一份小报告：标题、两段、一张表、一张图、图题。"""
    d = Document()
    d.add_paragraph("实验四 译码器与显示")
    p = d.add_paragraph()
    p.add_run("一、实验目的").bold = True
    d.add_paragraph("掌握 3-8 译码器的工作原理，会用它驱动七段数码管。")
    p = d.add_paragraph()
    p.add_run("二、实验原理").bold = True
    d.add_paragraph("译码器把 n 位二进制输入映射成 2^n 个互斥输出，低电平有效。")

    t = d.add_table(rows=3, cols=3)
    for i, row in enumerate([("输入 A2A1A0", "输出 Y", "段码"),
                             ("000", "Y0 有效", "0x3F"),
                             ("001", "Y1 有效", "0x06")]):
        for j, v in enumerate(row):
            t.cell(i, j).text = v

    d.add_picture(str(PNG))
    d.add_paragraph("图1 译码器测试电路")
    d.save(str(path))
    return path


def test_backends_shape():
    b = convert.backends()
    for fmt in convert.FORMATS:
        assert fmt in b
    assert b["html"] and b["md"] and b["txt"]


def test_docx_to_html_md_txt(tmp_path: Path):
    src = _sample(tmp_path / "s.docx")
    html_p = convert.convert(src, "html", out=tmp_path / "s.html")
    html = html_p.read_text(encoding="utf-8")
    assert "<table" in html and "译码器" in html
    assert "base64" in html                       # 图片内嵌，单文件能直接看

    md_p = convert.convert(src, "md", out=tmp_path / "s.md")
    md = md_p.read_text(encoding="utf-8")
    assert "| 输入 A2A1A0 |" in md                  # 表格转成了 Markdown 表
    assert "![](s_files/" in md                    # 图片走同目录 _files
    assert (tmp_path / "s_files").is_dir()
    assert list((tmp_path / "s_files").glob("img*"))

    txt_p = convert.convert(src, "txt", out=tmp_path / "s.txt")
    txt = txt_p.read_text(encoding="utf-8")
    assert "掌握 3-8 译码器的工作原理" in txt
    assert "Y0 有效" in txt                        # 表格内容没丢
    assert "<" not in txt                          # 标签都去掉了


@pytest.mark.skipif(not HAS_PDF, reason="没有 PyMuPDF，转不了 PDF")
def test_pdf_and_png(tmp_path: Path):
    fitz = __import__("pymupdf")
    src = _sample(tmp_path / "s.docx")
    pdf = convert.convert(src, "pdf", out=tmp_path / "s.pdf")
    assert pdf.exists() and pdf.stat().st_size > 10_000
    with fitz.open(str(pdf)) as d:
        assert d.page_count >= 1
        assert "译码器" in d[0].get_text()
        # 字体子集化后不该再是十几 MB
        assert pdf.stat().st_size < 3_000_000

    outdir = convert.convert(src, "png", out=tmp_path / "pngdir", dpi=100)
    pages = sorted(Path(outdir).glob("*.png"))
    assert len(pages) >= 1
    assert pages[0].stat().st_size > 5_000


def test_errors(tmp_path: Path):
    src = _sample(tmp_path / "s.docx")
    with pytest.raises(SpecError):
        convert.convert(src, "epub")
    with pytest.raises(FileNotFoundError):
        convert.convert(tmp_path / "nope.docx", "md")
    txt = tmp_path / "a.txt"
    txt.write_text("纯文本", encoding="utf-8")
    with pytest.raises(SpecError):
        convert.convert(txt, "pdf")


def test_cli_export(tmp_path: Path):
    src = _sample(tmp_path / "cli.docx")
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, "-m", "lrg", "export", str(src),
                        "--to", "md,txt", "-o", str(tmp_path / "out")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=str(ROOT))
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "out" / "cli.md").exists()
    assert (tmp_path / "out" / "cli.txt").exists()

    r2 = subprocess.run([sys.executable, "-m", "lrg", "export", "--list"],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=str(ROOT))
    assert r2.returncode == 0 and "html" in r2.stdout
