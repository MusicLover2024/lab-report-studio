import sys

from docx import Document
from docx.shared import Pt


def emu(v):
    return None if v is None else round(v / 12700, 1)  # -> pt


p = sys.argv[1] if len(sys.argv) > 1 else "assets/template.docx"
d = Document(str(p))
for i in (0, 1, 3, 5):
    par = d.paragraphs[i]
    print(f"== P{i} text={par.text!r}")
    print(f"   style={par.style.name} align={par.alignment} indent={par.paragraph_format.first_line_indent} space_after={emu(par.paragraph_format.space_after)}")
    for j, r in enumerate(par.runs):
        print(f"   run{j} {r.text!r} font={r.font.name} eastasia={r._element.rPr.rFonts.get('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia') if r._element.rPr is not None and r._element.rPr.rFonts is not None else None} size={emu(r.font.size)} bold={r.bold} underline={r.underline}")

t = d.tables[0]
print("== TABLE")
print("autofit", t.autofit, "style", t.style.name if t.style else None)
tblPr = t._tbl.tblPr
print("tblW", tblPr.tblW.val if tblPr.tblW is not None else None, tblPr.tblW.type if tblPr.tblW is not None else None)
for i, row in enumerate(t.rows):
    trPr = row._tr.trPr
    print(f"ROW{i} h={row.height} rule={row.height_rule} cantSplit={'w:cantSplit' in row._tr.xml}")
    seen = []
    for c in row.cells:
        if c._tc in seen:
            continue
        seen.append(c._tc)
    print("   distinct cells:", len(seen))
    for c in seen:
        ps = c.paragraphs
        print(f"   cell w={emu(c.width)} paras={len(ps)}", [pp.text for pp in ps])
        for pp in ps:
            for r in pp.runs:
                print(f"      run {r.text!r} font={r.font.name} size={emu(r.font.size)} bold={r.bold}")
            break
