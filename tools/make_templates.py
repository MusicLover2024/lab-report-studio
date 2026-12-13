"""生成内置模板集（lrg/assets/templates/*.docx）并写登记表 lrg/data/templates.json。

为什么内置：多数人并不先有模板，开场就是一句「我要做 XX 实验」。内置几份常见版式，
选一个就开跑；学校下发自己的模板时，`--template 路径` 优先。

用法：
    python tools/make_templates.py           # 重建全部
    python tools/make_templates.py --list     # 只打印登记表
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lrg import model, template  # noqa: E402

OUT_DIR = ROOT / "lrg" / "assets" / "templates"
REG = ROOT / "lrg" / "data" / "templates.json"

# id, 名字, 预设, 纸张, 抬头, 课程默认, 一句话说明
SPECS = [
    ("general", "理工通用", "engineering", "a3",
     "×××大学  实验报告", "实验报告",
     "最通用的一份：目的/原理/器材/步骤/数据/误差/结论七段，工科实验基本都能套"),
    ("physics", "大学物理", "engineering", "a3",
     "×××大学  大学物理实验报告", "大学物理实验",
     "按物理实验习惯排列：仪器与器材、数据记录与处理、误差分析占大头"),
    ("chem", "化学实验", "science", "a3",
     "×××大学  化学实验报告", "无机化学实验",
     "仪器与试剂、步骤、数据记录与处理、误差分析与讨论，适合滴定/合成类实验"),
    ("bio", "生物实验", "science", "a3",
     "×××大学  生物实验报告", "生物化学实验",
     "试剂与步骤之外留了现象记录的位置，适合显微观察、培养、酶活测定"),
    ("cs", "程序设计", "engineering", "a4",
     "×××大学  程序设计实验报告", "程序设计基础",
     "A4 竖版、按代码实验写：原理、环境与器材、内容与步骤、测试与数据、问题与讨论"),
    ("humanities", "人文社科", "humanities", "a4",
     "×××大学  调研报告", "社会调查方法",
     "A4 竖版、不是表格体：问题、文献综述、方法与对象、过程、结果与分析、局限、建议"),
]


def build(list_only: bool = False) -> list[dict]:
    reg = json.loads(REG.read_text(encoding="utf-8")) if REG.exists() else {"templates": []}
    if list_only:
        return reg["templates"]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    entries = []
    for tid, name, profile, paper, school, course, desc in SPECS:
        names = [sec.cn for sec in model.sections_for(profile)]
        path = OUT_DIR / f"{tid}.docx"
        template.build_template(path, school=school, section_names=names,
                                course=course, paper=paper)
        entries.append({
            "id": tid, "name": name, "profile": profile, "paper": paper,
            "course": course, "file": f"{tid}.docx",
            "sections": names, "desc": desc,
        })
        print(f"  {tid:11s} {name:6s} {paper.upper()}  {len(names)} 段  -> {path.relative_to(ROOT)}")

    REG.write_text(json.dumps({
        "_comment": "内置模板登记表。改这份文件即可让 `--template 名字` 生效；docx 由 tools/make_templates.py 生成。",
        "templates": entries,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return entries


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    rows = build(list_only=a.list)
    if a.list:
        for r in rows:
            print(f"{r['id']:11s} {r['name']:8s} {r['paper']:3s} {r['profile']:12s} {r['desc']}")
    else:
        print(f"登记表: {REG.relative_to(ROOT)}（{len(rows)} 份）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
