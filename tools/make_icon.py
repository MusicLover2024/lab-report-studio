"""生成 packaging/app.ico（多尺寸）。图标风格：深蓝底 + 白字 LRG + 一条强调色。"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "packaging" / "app.ico"
BG = (17, 24, 39)
FG = (255, 255, 255)
ACCENT = (96, 165, 250)


def one(size: int) -> Image.Image:
    s = 4
    n = size * s
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = int(n * 0.22)
    d.rounded_rectangle([0, 0, n - 1, n - 1], radius=r, fill=BG)
    d.rounded_rectangle([int(n * 0.18), int(n * 0.70), int(n * 0.82), int(n * 0.78)],
                        radius=int(n * 0.04), fill=ACCENT)
    text = "LRG"
    fp = Path("C:/Windows/Fonts/arialbd.ttf")
    font = None
    if fp.exists():
        try:
            font = ImageFont.truetype(str(fp), int(n * 0.34))
        except OSError:
            font = None
    if font is None:
        font = ImageFont.load_default()
    box = d.textbbox((0, 0), text, font=font)
    d.text(((n - (box[2] - box[0])) / 2 - box[0],
            (n * 0.46) - (box[3] - box[1]) / 2 - box[1]), text, font=font, fill=FG)
    return im.resize((size, size), Image.LANCZOS)


def main() -> int:
    sizes = [256, 128, 64, 48, 32, 16]
    imgs = [one(s) for s in sizes]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    imgs[0].save(OUT, format="ICO", sizes=[(s, s) for s in sizes])
    imgs[0].save(OUT.with_suffix(".png"))
    print(f"icon -> {OUT}  ({OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
