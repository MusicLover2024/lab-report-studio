"""结构化校验：不依赖 Word，也能看出报告会不会排版炸掉。"""

import sys
from pathlib import Path

from docx import Document
from docx.shared import Emu

EMU_CM = 360000


def cm(v):
    return None if v is None else round(v / EMU_CM, 2)


p = Path(sys.argv[1] if len(sys.argv) > 1 else "out/test_exp7.docx")
d = Document(str(p))

sec = d.sections[0]
print(f"页面 {cm(sec.page_width)} x {cm(sec.page_height)} cm; 边距 左右 {cm(sec.left_margin)}/{cm(sec.right_margin)} 上下 {cm(sec.top_margin)}/{cm(sec.bottom_margin)}")
avail_w = (sec.page_width - sec.left_margin - sec.right_margin) / EMU_CM
avail_h = (sec.page_height - sec.top_margin - sec.bottom_margin) / EMU_CM
print(f"可用正文区 {avail_w:.2f} x {avail_h:.2f} cm")

t = d.tables[0]
print(f"\n外表格 {len(t.rows)} 行")
for i, row in enumerate(t.rows):
    trpr = row._tr.trPr
    h = row.height
    visible = row.cells[0].text.strip()[:10].replace("\n", "")
    cant = "cantSplit" if trpr is not None and trpr.find(
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}cantSplit") is not None else "-"
    ntab = len(row.cells[-1].tables)
    print(f"  R{i} h={cm(h) if h else 'auto':<6} {cant:<9} 内嵌表 {ntab}  标签={visible!r}")

print("\n图片：")
for i, sh in enumerate(d.inline_shapes, 1):
    print(f"  图{i} {cm(sh.width)} x {cm(sh.height)} cm  宽度占正文 {100*sh.width/Emu(int(avail_w*EMU_CM)):.0f}%")

# 文字量估算：A3 正文区宽 20.4cm，五号字每行约 38~40 个汉字
total_chars = 0
for i in range(1, 6):
    cell = t.rows[i].cells[1]
    txt = "".join(x.text for x in cell.paragraphs)
    for nt in cell.tables:
        for r in nt.rows:
            for c in r.cells:
                txt += "".join(x.text for x in c.paragraphs)
    total_chars += len(txt)
    est_lines = max(1, len(txt) // 37 + 1)
    print(f"  段{i}: {len(txt):>5} 字 ≈ {est_lines} 行")
print(f"\n合计 {total_chars} 字")
