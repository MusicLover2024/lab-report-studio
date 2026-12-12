"""格式转换：一份报告 → pdf / html / md / txt / png。

设计成「先转 HTML，再转其它」：docx 用 mammoth 读成干净 HTML（标题、表格、图片
都在），再从 HTML 生成 Markdown / 纯文本 / PDF / 图片。好处是全程不需要 Word、
LibreOffice 或 pandoc——机房电脑上这些东西经常没有。

可选依赖，缺了只影响对应的那一格：
- mammoth   docx → html（缺了也能转，只是丢标题层级）
- PyMuPDF   html → pdf → png（缺了就没有 pdf/png，会明确告诉你装什么）
"""

from __future__ import annotations

import base64
import html as html_mod
import re
import shutil
from html.parser import HTMLParser
from pathlib import Path

from .model import SpecError

# 支持的输出格式（顺序即 --list 的显示顺序）
FORMATS = ("html", "md", "txt", "pdf", "png")

_HTML_CSS = """
body { font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
       font-size: 11pt; line-height: 1.7; margin: 24pt; color: #000; }
h1 { font-size: 18pt; text-align: center; margin: 6pt 0 14pt; }
h2 { font-size: 14pt; margin: 14pt 0 6pt; }
h3 { font-size: 12pt; margin: 12pt 0 4pt; }
p  { text-indent: 2em; margin: 4pt 0; text-align: justify; }
table { border-collapse: collapse; margin: 8pt auto; width: 100%; }
td, th { border: 1px solid #555; padding: 3pt 6pt; font-size: 10pt; }
th { background: #e8eef7; }
img { max-width: 100%; display: block; margin: 6pt auto; }
"""


# PDF 用：Story 不支持 flex，长串（000→001→…）不会自动折行，只能 break-all 硬断
_PDF_CSS = """
body { font-family: "Microsoft YaHei", sans-serif; font-size: 10pt; line-height: 1.6; }
h1 { font-size: 16pt; text-align: center; }
h2 { font-size: 13pt; }
h3 { font-size: 11.5pt; }
p  { margin: 3pt 0; word-break: break-all; }
table { border-collapse: collapse; margin: 6pt 0; }
td, th { border: 1pt solid #444; padding: 2pt 4pt; font-size: 9pt; }
th { background: #e8eef7; }
"""

# 正文可用宽度（A4 595pt - 左右各 40pt 边距）
_CONTENT_W = 470


# --------------------------------------------------------------- 小工具
def _have(mod: str) -> bool:
    import importlib.util
    return importlib.util.find_spec(mod) is not None


def backends() -> dict[str, bool]:
    """当前机器上每个格式可用不可用（给 `export --list` 看）。"""
    has_pdf = _have("fitz") or _have("pymupdf")
    return {
        "html": True,                       # 纯标准库就能出
        "md": True,
        "txt": True,
        "pdf": has_pdf,
        "png": has_pdf,
        "docx→html 用 mammoth": _have("mammoth"),
        "pdf/png 用 PyMuPDF": has_pdf,
    }


def _fitz():
    try:
        import pymupdf as fitz          # 新版命名
        return fitz
    except Exception:                    # noqa: BLE001 - 老版只有 fitz
        import fitz                      # type: ignore
        return fitz


# --------------------------------------------------------------- docx → html
def _mammoth_html(path: Path, imgdir: Path | None) -> str:
    """mammoth 读 docx；图片写成文件（PDF 那边要用 Archive 才能嵌进去）。"""
    import mammoth

    if imgdir is not None:
        imgdir.mkdir(parents=True, exist_ok=True)
        counter = {"n": 0}

        def save_image(image):
            counter["n"] += 1
            ext = (image.content_type.split("/")[-1] or "png").replace("x-emf", "emf")
            name = f"img{counter['n']:02d}.{ext}"
            with image.open() as f:
                data = f.read()
            (imgdir / name).write_bytes(data)
            return {"src": name}

        with path.open("rb") as f:
            return mammoth.convert_to_html(
                f, convert_image=mammoth.images.img_element(save_image)).value

    with path.open("rb") as f:                     # 图片走 data URI，单文件 HTML
        return mammoth.convert_to_html(f).value


def _docx_fallback_html(path: Path) -> str:
    """没有 mammoth 时的兜底：按段落/表格顺序拼 HTML。"""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = Document(str(path))
    out: list[str] = []
    for child in d.element.body.iterchildren():
        if child.tag.endswith("}p"):
            p = Paragraph(child, d)
            text = (p.text or "").strip()
            if not text:
                continue
            style = (p.style.name or "").lower()
            tag = "h2" if ("heading" in style or "标题" in style) else "p"
            out.append(f"<{tag}>{html_mod.escape(text)}</{tag}>")
        elif child.tag.endswith("}tbl"):
            t = Table(child, d)
            rows = []
            for r in t.rows:
                cells = "".join(f"<td>{html_mod.escape(c.text.strip())}</td>" for c in r.cells)
                rows.append(f"<tr>{cells}</tr>")
            out.append("<table>" + "".join(rows) + "</table>")
    return "\n".join(out) or "<p>（空文档）</p>"


def docx_to_html(path: Path, imgdir: Path | None = None) -> str:
    """docx → 完整 HTML 文档（带打印友好的内联样式）。"""
    path = Path(path)
    if _have("mammoth"):
        try:
            body = _mammoth_html(path, imgdir)
        except Exception:                          # noqa: BLE001 - 坏图/坏结构
            body = _docx_fallback_html(path)
    else:
        body = _docx_fallback_html(path)
    return (f'<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n'
            f'<meta charset="utf-8">\n<title>{html_mod.escape(path.stem)}</title>\n'
            f'<style>{_HTML_CSS}</style>\n</head>\n<body>\n{body}\n</body>\n</html>\n')


def docx_to_body_html(path: Path, imgdir: Path | None = None) -> str:
    """只要 body 部分（嵌套进 PDF 的 Story 时用）。"""
    full = docx_to_html(path, imgdir)
    m = re.search(r"<body>(.*)</body>", full, re.S)
    return m.group(1) if m else full


# --------------------------------------------------------------- html → md
def html_to_md(body_html: str) -> tuple[str, dict[str, str]]:
    """HTML 片段 → Markdown；返回 (markdown, 需要落盘的 data-URI 图片)。"""

    parts: list[str] = []
    images: dict[str, str] = {}
    state = {"bold": 0, "ital": 0, "list": [], "ol": [], "in_table": False,
             "row": [], "cell": [], "rows": []}

    def emit(text: str) -> None:
        if not text:
            return
        if state["in_table"]:
            state["cell"].append(text)
        else:
            parts.append(text)

    class Walker(HTMLParser):
        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                parts.append("\n\n" + "#" * int(tag[1]) + " ")
            elif tag in ("p", "div", "blockquote"):
                parts.append("\n\n")
            elif tag in ("strong", "b"):
                state["bold"] += 1
                emit("**")
            elif tag in ("em", "i"):
                state["ital"] += 1
                emit("*")
            elif tag == "ul":
                state["list"].append("ul")
                parts.append("\n")
            elif tag == "ol":
                state["list"].append("ol")
                state["ol"].append(0)
                parts.append("\n")
            elif tag == "li":
                indent = "  " * max(0, len(state["list"]) - 1)
                if state["list"] and state["list"][-1] == "ol":
                    state["ol"][-1] += 1
                    parts.append(f"\n{indent}{state['ol'][-1]}. ")
                else:
                    parts.append(f"\n{indent}- ")
            elif tag == "table":
                state.update(in_table=True, rows=[], row=[], cell=[])
            elif tag == "tr":
                state["row"] = []
            elif tag in ("td", "th"):
                state["cell"] = []
            elif tag == "br":
                emit("  \n")
            elif tag == "img":
                src = a.get("src", "")
                alt = a.get("alt", "") or ""
                if src.startswith("data:"):
                    m = re.match(r"data:([^;]+);base64,(.*)", src, re.S)
                    ext = (m.group(1).split("/")[-1] if m else "png")
                    name = f"img{len(images) + 1:02d}.{ext}"
                    images[name] = src
                    src = name
                parts.append(f"\n\n![{alt}]({src})\n\n")

        def handle_endtag(self, tag):
            if tag in ("strong", "b") and state["bold"]:
                state["bold"] -= 1
                emit("**")
            elif tag in ("em", "i") and state["ital"]:
                state["ital"] -= 1
                emit("*")
            elif tag in ("ul", "ol"):
                if tag == "ol" and state["ol"]:
                    state["ol"].pop()
                if state["list"]:
                    state["list"].pop()
                parts.append("\n")
            elif tag in ("td", "th"):
                state["row"].append("".join(state["cell"]).strip())
                state["cell"] = []
            elif tag == "tr":
                state["rows"].append(state["row"])
                state["row"] = []
            elif tag == "table":
                state["in_table"] = False
                _render_table(state["rows"], parts)
            elif tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "blockquote"):
                parts.append("\n")

        def handle_data(self, data):
            text = re.sub(r"\s+", " ", data)
            if not text.strip() and not state["in_table"]:
                return
            emit(text)

    w = Walker()
    w.feed(body_html)
    w.close()

    text = "".join(parts)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n", images


def _render_table(rows: list[list[str]], parts: list[str]) -> None:
    rows = [r for r in rows if any(c for c in r)]
    if not rows:
        return
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    lines = ["\n\n| " + " | ".join(rows[0]) + " |",
             "|" + "|".join([" --- "] * ncol) + "|"]
    for r in rows[1:]:
        lines.append("| " + " | ".join(c.replace("|", "\\|") for c in r) + " |")
    parts.append("\n".join(lines) + "\n\n")


# --------------------------------------------------------------- html → txt
def html_to_txt(body_html: str) -> str:
    """HTML 片段 → 纯文本；表格用两空格对齐成一行。"""
    parts: list[str] = []
    st = {"skip": 0, "row": [], "cell": [], "in_table": False}

    class Walker(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag in ("style", "script", "head"):
                st["skip"] += 1
            elif tag == "table":
                st.update(in_table=True, row=[], cell=[])
            elif tag == "tr":
                st["row"] = []
            elif tag in ("td", "th"):
                st["cell"] = []
            elif tag in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "br"):
                parts.append("\n")

        def handle_endtag(self, tag):
            if tag in ("style", "script", "head"):
                st["skip"] = max(0, st["skip"] - 1)
            elif tag in ("td", "th"):
                st["row"].append("".join(st["cell"]).strip())
                st["cell"] = []
            elif tag == "tr":
                cells = [c for c in st["row"] if c]
                if cells:
                    parts.append("  ".join(cells) + "\n")
                st["row"] = []
            elif tag == "table":
                st["in_table"] = False
                parts.append("\n")
            elif tag in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li"):
                parts.append("\n")

        def handle_data(self, data):
            if st["skip"]:
                return
            text = re.sub(r"[ \t]+", " ", data)
            if not text.strip():
                return
            if st["in_table"]:
                st["cell"].append(text.strip())
            else:
                parts.append(text.strip() + " ")

    w = Walker()
    w.feed(body_html)
    w.close()

    text = "".join(parts)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


# --------------------------------------------------------------- 写入器
def write_html(src: Path, out: Path) -> Path:
    """docx → 单文件 HTML（图片内嵌 base64，发出去直接能看）。"""
    out.write_text(docx_to_html(Path(src)), encoding="utf-8")
    return out


def write_md(src: Path, out: Path) -> Path:
    """docx → Markdown；图片落到 <stem>_files/，正文用相对路径引用。"""
    imgdir = out.with_name(out.stem + "_files")
    md, inline = html_to_md(docx_to_body_html(Path(src), imgdir=imgdir))
    if inline:                                  # 没走 mammoth 时会拿到 data URI
        imgdir.mkdir(parents=True, exist_ok=True)
        for name, uri in inline.items():
            _, b64 = uri.split(",", 1)
            (imgdir / name).write_bytes(base64.b64decode(b64))
    if imgdir.exists():
        for f in sorted(imgdir.iterdir()):
            md = md.replace(f"]({f.name})", f"]({imgdir.name}/{f.name})")
    out.write_text(md, encoding="utf-8")
    return out


def write_txt(src: Path, out: Path) -> Path:
    out.write_text(html_to_txt(docx_to_body_html(Path(src))), encoding="utf-8")
    return out


def _sized_img_tags(body: str, imgdir: Path, max_disp: int = _CONTENT_W) -> str:
    """给 <img> 补上 width/height：Story 不认 max-width，只能写死尺寸。"""
    from PIL import Image

    def repl(m):
        name = m.group(1)
        f = imgdir / name
        try:
            with Image.open(f) as im:
                w, h = im.size
        except Exception:                        # noqa: BLE001 - emf 之类
            return f'<img src="{name}" width="{max_disp // 2}">'
        disp = min(max_disp, w / 2 if w > max_disp * 2 else w)
        return f'<img src="{name}" width="{int(disp)}" height="{max(int(h * disp / w), 1)}">'

    return re.sub(r'<img[^>]*?src="([^"]+)"[^>]*>', repl, body)


def _shrink_images(imgdir: Path, max_w: int = 900) -> None:
    """按版面宽度降采样：4408px 的原图直接嵌进去会做出十几 MB 的 PDF。"""
    try:
        from PIL import Image
    except Exception:                            # noqa: BLE001 - 没装 Pillow 就不降
        return
    for f in imgdir.iterdir():
        if f.suffix.lower() not in (".png", ".jpg", ".jpeg", ".bmp", ".gif"):
            continue
        try:
            with Image.open(f) as im:
                w, h = im.size
                if w <= max_w:
                    continue
                im = im.convert("RGB" if f.suffix.lower() != ".png" else "RGBA")
                im = im.resize((max_w, int(h * max_w / w)), Image.LANCZOS)
                im.save(f)
        except Exception:                        # noqa: BLE001 - 坏图就原样留着
            continue


def write_pdf(src: Path, out: Path) -> Path:
    """docx → PDF，用 PyMuPDF 的 Story 排版（不依赖 Word / LibreOffice / pandoc）。"""
    fitz = _fitz()
    workdir = out.with_name(out.stem + "_pdfwork")
    imgdir = workdir / "img"
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        body = docx_to_body_html(Path(src), imgdir=imgdir)
        archive = None
        if imgdir.exists() and any(imgdir.iterdir()):
            _shrink_images(imgdir)
            body = _sized_img_tags(body, imgdir)
            archive = fitz.Archive(str(imgdir))
        html = f"<style>{_PDF_CSS}</style>{body}"
        story = fitz.Story(html=html, archive=archive) if archive else fitz.Story(html=html)
        raw = out.with_name(out.name + ".raw")   # 先写 raw，压缩后再改名（Windows 会锁住正写的文件）
        writer = fitz.DocumentWriter(str(raw))
        page = fitz.paper_rect("a4")
        margin = 40
        where = page + (margin, margin, -margin, -margin)
        more = 1
        while more:
            dev = writer.begin_page(page)
            more, _ = story.place(where)
            story.draw(dev)
            writer.end_page()
        writer.close()
        del writer
        _compact_pdf(fitz, raw, out)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    return out


def _compact_pdf(fitz, raw: Path, out: Path) -> None:
    """raw → out，顺便压缩：MuPDF 会把整套 CJK 回退字体嵌进去，子集化后 7MB 降到几百 KB。"""
    try:
        with fitz.open(str(raw)) as doc:
            try:
                doc.subset_fonts()
            except Exception:                    # noqa: BLE001 - 老版本没有这个方法
                pass
            doc.save(str(out), garbage=4, deflate=True, clean=True)
        raw.unlink(missing_ok=True)
    except Exception:                            # noqa: BLE001 - 压不动就原样搬过去
        shutil.move(str(raw), str(out))


def write_png(src: Path, outdir: Path, dpi: int = 150) -> Path:
    """docx → 逐页 PNG（outdir 当目录用），文件名 <stem>_p1.png …"""
    fitz = _fitz()
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    pdf = outdir / f".{outdir.name}_tmp.pdf"
    write_pdf(Path(src), pdf)
    written: list[Path] = []
    try:
        with fitz.open(str(pdf)) as doc:
            zoom = dpi / 72.0
            for i, page in enumerate(doc, start=1):
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
                p = outdir / f"{outdir.name}_p{i}.png"
                pix.save(str(p))
                written.append(p)
    finally:
        pdf.unlink(missing_ok=True)
    if not written:
        raise SpecError(f"{src} 转 PNG 失败：PDF 里没有页面")
    return outdir


# --------------------------------------------------------------- 分发
def convert(src: str | Path, fmt: str, out: str | Path | None = None,
            dpi: int = 150) -> Path:
    """把一个文件转成 fmt。返回实际写出的路径（png 返回目录）。"""
    src = Path(src)
    if not src.exists():
        raise FileNotFoundError(src)
    fmt = fmt.lower().strip().lstrip(".")
    if fmt not in FORMATS:
        raise SpecError(f"不支持的格式: {fmt}（可用: {', '.join(FORMATS)}）")
    if src.suffix.lower() != ".docx" and fmt in ("pdf", "png"):
        raise SpecError(f"{src.suffix} 只能转 html / md / txt，转 {fmt} 请先有 docx")

    if out is None:
        out = src.with_name(src.stem + "_png") if fmt == "png" else src.with_suffix("." + fmt)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    if fmt == "png":
        return write_png(src, out, dpi=dpi)
    if fmt == "pdf":
        return write_pdf(src, out)
    if fmt == "html":
        return write_html(src, out)
    if fmt == "md":
        return write_md(src, out)
    return write_txt(src, out)


def convert_many(src: Path, fmts: list[str], outdir: Path | None = None,
                 dpi: int = 150) -> list[Path]:
    """一次转多种格式，按顺序返回写出的路径。"""
    results: list[Path] = []
    for fmt in fmts:
        target = None
        if outdir is not None:
            outdir = Path(outdir)
            target = (outdir / f"{src.stem}_png") if fmt == "png" else (outdir / f"{src.stem}.{fmt}")
        results.append(convert(src, fmt, out=target, dpi=dpi))
    return results
