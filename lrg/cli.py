"""命令行入口：``python -m lrg <子命令>``。"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from . import __version__
from . import ai as ai_mod
from . import audit as audit_mod
from . import build as build_mod
from . import config as cfg_mod
from . import convert as convert_mod
from . import matcher, readback as readback_mod, render, writers
from . import llm as llm_mod
from . import template as tplib
from . import tpl as tpl_mod
from .model import (Meta, Spec, SpecError, detect_profile, load_library,
                    load_profiles_file, profiles, save_spec, sections_for,
                    use_profile_file)

if getattr(sys, "frozen", False):            # PyInstaller 打的 exe：产物放 exe 旁边
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parent.parent
FIG_ROOT = ROOT / "figs"
OUT_ROOT = ROOT / "out"


# ------------------------------------------------------------------ 工具
def _resolve_figure(png_index: dict[str, Path], name: str) -> Path | None:
    """电路名 → 图片。优先精确匹配，其次「名字里包含」，取最短的候选。"""
    if not name:
        return None
    if name in png_index:
        return png_index[name]
    key = name.strip().lower()
    for k, v in png_index.items():
        if k.strip().lower() == key:
            return v
    contain = [k for k in png_index if key in k.lower()]
    if contain:
        return png_index[min(contain, key=len)]
    reverse = [k for k in png_index if k.lower() in key]
    if reverse:
        return png_index[max(reverse, key=len)]
    return None


def _render_all(circ: Path, outdir: Path, scale: int, names: list[str] | None,
                jar: str | None = None) -> dict[str, Path]:
    if jar:
        render.set_logisim(jar)
    results = render.render_circ(circ, outdir, scale=scale, names=names)
    index: dict[str, Path] = {}
    for r in results:
        index[r["name"]] = r["path"]
        print(f"  [图] {r['name']:<16} {r['path'].name}  ({r['path'].stat().st_size // 1024} KB)")
    return index


def _meta_from_args(a) -> Meta:
    """命令行 > .lrg.json > 内置缺省。"""
    saved = cfg_mod.load()

    def pick(attr):
        v = getattr(a, attr, "") or ""
        if isinstance(v, str) and v.strip():
            return v.strip()
        return saved.get(attr, "")

    return Meta(
        name=pick("name"), sid=pick("sid"), grade=pick("grade"), klass=pick("klass"),
        teacher=pick("teacher"), date=pick("date"),
        course=pick("course") or "电子技术基础",
        school_title=pick("school_title"),
    )


def _print_spec_summary(spec: Spec, b: build_mod.ReportBuilder, out: Path):
    print()
    print(f"已生成: {out}")
    print(f"实验名称: {spec.title}")
    print("-" * 58)
    for name, n in b.stats.items():
        print(f"  {name:<20}{n:>6} 字")
    print(f"  {'合计':<20}{sum(b.stats.values()):>6} 字")
    print(f"  插图 {b.fig_no} 张，表格 {b.tab_no} 个")
    if b.missing_figs:
        print(f"  [待补图] {', '.join(b.missing_figs)}")


# ------------------------------------------------------------------ 子命令
def cmd_init(a) -> int:
    data = {k: getattr(a, k, "") or "" for k in cfg_mod.FIELDS}
    # 已有配置做底，避免只改一项就把其余清空
    base = cfg_mod.load() or {}
    base.update({k: v for k, v in data.items() if v})
    target = cfg_mod.global_path() if a.globally else Path.cwd() / cfg_mod.LOCAL_NAME
    p = cfg_mod.save(base, target)
    print(f"已写入配置: {p}")
    for k in cfg_mod.FIELDS:
        if base.get(k):
            print(f"  {k:<14}{base[k]}")
    print("\n之后生成的报告会自动使用这些信息；命令行参数优先。")
    return 0


def cmd_list(a) -> int:
    specs = load_library()
    print(f"内置实验 {len(specs)} 个（知识库: {ROOT / 'lrg' / 'data' / 'experiments.json'}）")
    print("-" * 78)
    for s in specs:
        print(f"  {s.id:<22} {s.title}")
        kws = "、".join(s.keywords[:6])
        if kws:
            print(f"  {'':<22} 关键词: {kws}")
    print()
    print("用法: python -m lrg new --goal \"同步模五计数器与11011序列发生器\" --circ 你的.circ")
    return 0


def _figs_for(a, spec_id: str) -> dict[str, Path]:
    """渲染 --circ 指定的电路，返回 电路名 → PNG。没有就给空表。"""
    png_index: dict[str, Path] = {}
    if not getattr(a, "circ", None) or getattr(a, "no_figs", False):
        return png_index
    circ_path = Path(a.circ)
    if not circ_path.is_absolute() and not circ_path.exists():
        alt = ROOT.parent / a.circ
        if alt.exists():
            circ_path = alt
    if not circ_path.exists():
        print(f"电路文件不存在: {a.circ}")
        return png_index
    names = [s.strip() for s in a.fig_names.split(",")] if getattr(a, "fig_names", None) else None
    print(f"渲染电路: {circ_path.name}")
    try:
        return _render_all(circ_path, FIG_ROOT / spec_id, getattr(a, "scale", 4), names,
                           getattr(a, "jar", None))
    except Exception as e:                          # noqa: BLE001
        print(f"渲染失败（报告照常生成，图位会留占位提示）: {e}")
        return {}


def _llm_cfg(a):
    return llm_mod.LLMConfig.resolve(
        provider=getattr(a, "provider", None),
        model=getattr(a, "model", None),
        base_url=getattr(a, "base_url", None),
        api_key=getattr(a, "api_key", None),
    )


def cmd_new(a) -> int:
    specs = load_library()
    goal = " ".join(a.goal or []).strip()
    spec: Spec | None = None
    picked_by = ""

    if a.spec:
        p_spec = Path(a.spec)
        if p_spec.suffix.lower() == ".json" and p_spec.exists():
            spec = Spec.from_dict(json.loads(p_spec.read_text(encoding="utf-8")))
            picked_by = f"自定义规格 {p_spec.name}"
        else:
            hit = next((s for s in specs if s.id == a.spec), None)
            if hit is None:
                print(f"没有这个规格: {a.spec}（既不是 .json 文件，也不是内置 id）")
                print(f"可用: {', '.join(s.id for s in specs)}")
                return 2
            spec = hit
            picked_by = f"--spec {a.spec}"
    elif a.exp:
        hit = next((s for s in specs if s.id == a.exp), None)
        if hit is None:
            print(f"没有这个实验 id: {a.exp}；可用: {', '.join(s.id for s in specs)}")
            return 2
        spec = hit
        picked_by = f"--exp {a.exp}"
    elif goal:
        ranked = matcher.rank(specs, goal)
        top = ranked[0] if ranked else None
        spec = matcher.match(specs, goal)
        if spec is None:
            spec = Spec.from_dict(next(s for s in specs if s.id == "blank").to_dict())
            print(f"目标「{goal}」没有匹配到内置实验，改用空白模板。")
            if top:
                print(f"（最接近的是 {top[1].id}，可用 --exp {top[1].id} 直接取用）")
        else:
            picked_by = f"目标匹配「{goal}」→ {spec.id}"
    else:
        spec = next((s for s in specs if s.id == "blank"), None)
        if spec is None:
            print("请给 --goal 或 --exp。")
            return 2
        picked_by = "空白模板"

    assert spec is not None
    issues = spec.validate()
    if issues:
        print("规格提示:")
        for i in issues:
            print("  -", i)

    meta = _meta_from_args(a)
    if not a.course:
        meta.course = spec.course
    if not meta.name or not meta.sid:
        print("[提示] 还没填姓名/学号，封面会留空；先运行：python -m lrg init --name 你的名字 --sid 你的学号")

    # 电路 → 图片
    png_index = _figs_for(a, spec.id)

    out = Path(a.out) if a.out else OUT_ROOT / f"{spec.id}_{meta.date}.docx"
    resolver = (lambda name: _resolve_figure(png_index, name)) if png_index else None

    path, builder = build_mod.build_report(
        spec, meta, out,
        template=a.template,
        fig_resolver=resolver,
    )
    print(f"来源: {picked_by}")
    _print_spec_summary(spec, builder, path)

    _export_formats(path, a)

    if a.audit:
        print()
        print(audit_mod.audit_docx(path, a.circ if a.circ else None).to_text())
    return 0


def cmd_render(a) -> int:
    circ = Path(a.circ)
    if not circ.exists():
        print(f"电路文件不存在: {circ}")
        return 2
    names = [s.strip() for s in a.names.split(",")] if a.names else None
    outdir = Path(a.out) if a.out else FIG_ROOT / circ.stem
    try:
        if a.jar:
            render.set_logisim(a.jar)
        results = render.render_circ(circ, outdir, a.scale, names)
    except Exception as e:                          # noqa: BLE001
        print(f"渲染失败: {e}")
        return 1
    print(f"输出目录: {outdir}")
    for r in results:
        print(f"  {r['name']:<18} {r['path'].stat().st_size // 1024:>5} KB  {r['path'].name}")
    return 0


def cmd_audit(a) -> int:
    src = getattr(a, "docx", None) or getattr(a, "docx_pos", None)
    if not src:
        print("用法: lrg audit 报告.docx   或   lrg audit --docx 报告.docx")
        return 2
    rep = audit_mod.audit_docx(src, a.circ, profile=getattr(a, 'profile', None))
    print(rep.to_text())
    if a.md:
        Path(a.md).write_text(rep.to_text(), encoding="utf-8")
        print(f"\n已写入 {a.md}")
    return 0


def cmd_export_spec(a) -> int:
    specs = load_library()
    hit = next((s for s in specs if s.id == a.exp), None)
    if hit is None:
        print(f"没有这个实验 id: {a.exp}")
        return 2
    out = Path(a.out) if a.out else ROOT / "specs" / f"{hit.id}.json"
    save_spec(hit, out)
    print(f"已导出可编辑规格: {out}")
    print("改完用: python -m lrg new --spec " + str(out))
    return 0


def cmd_check(a) -> int:
    data = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    spec = Spec.from_dict(data)
    issues = spec.validate()
    print(f"规格 {spec.id}: {spec.title}")
    print(f"总字数 {spec.char_count()}")
    if not issues:
        print("结构完整，可以生成。")
        return 0
    for i in issues:
        print("  -", i)
    return 1


# ------------------------------------------------------------------ 新流程
def cmd_template(a) -> int:
    """template list | new | analyze —— 模板三件事。"""
    if a.action == "list":
        rows = tplib.builtin_templates()
        if not rows:
            print("没有内置模板登记表（lrg/data/templates.json 缺失）。")
            return 1
        print(f"内置模板 {len(rows)} 份（`lrg gen --template <名字或 id> --goal \"...\"` 直接用）：")
        print("-" * 96)
        print(f"{'id':11s} {'名字':10s} {'纸张':4s} {'学科':12s} 说明")
        for t in rows:
            print(f"{t.get('id',''):11s} {t.get('name',''):10s} "
                  f"{str(t.get('paper','')).upper():4s} {t.get('profile',''):12s} {t.get('desc','')}")
        print("-" * 96)
        print("用自己的模板：`--template D:\\\\我的模板.docx`（自动识别章节行，认不出来会告诉你）")
        return 0
    if a.action == "new":
        from .template import build_template
        prof = a.profile or "digital"
        names = [x.cn for x in sections_for(prof)]
        out = Path(a.out) if a.out else ROOT / "assets" / f"template_{prof}.docx"
        path = build_template(out, school=a.school or "", section_names=names,
                              course=profiles().get(prof, {}).get("course", ""))
        print(f"已生成模板: {path}")
        print(f"页面 A3 29.7×42cm，{len(names)} 行章节表（{prof}）：")
        for n in names:
            print(f"  - {n}")
        print("可直接改字，或把自己的学校模板拿来当 --template。")
        return 0

    src = getattr(a, "template", None) or getattr(a, "docx", None)
    tpl_path = Path(src) if src else None
    if a.action == "list":
        from .template import default_template
        p = tpl_path or default_template()
        print(f"当前模板: {p}")
        rows = profiles()
        print("\n可用学科预设:")
        for k, v in rows.items():
            print(f"  {k:<12} {v.get('name', ''):<24} {len(v.get('sections', []))} 个章节")
        return 0

    if not tpl_path:
        print("用法: lrg template analyze 模板.docx   或   lrg template analyze --template 模板.docx")
        return 2
    info = tpl_mod.analyze(tpl_path)
    profile = a.profile or "auto"
    if profile == "auto":
        best, best_n = "digital", -1
        for name in profiles():
            n = len(tpl_mod.map_sections(info, sections_for(name)).matched)
            if n > best_n:
                best, best_n = name, n
        profile = best
    m = tpl_mod.map_sections(info, sections_for(profile))
    print(tpl_mod.describe(info, m))
    print(f"\n判定学科: {profile}（{profiles().get(profile, {}).get('name', '')}）")
    return 0


def _print_sections(sections) -> None:
    for sec in sections:
        print(f"  - {sec.cn:<16} ≥{sec.min_chars} 字   {sec.hint}")


def _print_template_gap(template: str, sections) -> None:
    """把「模板缺哪几节」讲清楚，免得生成完才发现少了两段。"""
    try:
        info = tpl_mod.analyze(template)
    except Exception as e:                      # noqa: BLE001 - 用户文件千奇百怪
        print(f"模板读取失败: {e}")
        return
    mapping = tpl_mod.map_sections(info, sections)
    print(f"\n模板对照: {Path(template).name}  {info.page_w_cm:.1f}×{info.page_h_cm:.2f}cm"
          f"｜{len(info.rows)} 行")
    for sec in sections:
        row = mapping.matched.get(sec.key)
        if row is None:
            print(f"  [缺] {sec.cn} —— 这一节不会写进去")
        else:
            raw = next((r.raw_label for r in info.rows if r.index == row), "")
            label = tpl_mod.norm_label(raw)
            print(f"  [行{row}] {label or sec.cn} → {sec.cn}")

    # 模板里同一节常被拆成两行（「实验内容」占两行）；只写第一行，另一行说明白
    used = set(mapping.matched.values())
    labels = {r.index: r.label for r in info.rows}
    for row, label in labels.items():
        if row in used or not label:
            continue
        twin = next((r for r in used if labels.get(r) == label), None)
        if twin is not None:
            print(f"  [注] 第 {row} 行与第 {twin} 行同名「{label}」，"
                  f"只写第 {twin} 行（不重复写入）")


def cmd_plan(a) -> int:
    """plan --goal "..." —— 先看章节结构，再决定要不要生成。"""
    goal = " ".join(a.goal or []).strip()
    if not goal:
        print('用法: python -m lrg plan --goal "测定 xx 的 xx 并分析误差"')
        return 2
    tpl_path, tpl_prof = tplib.resolve_template(getattr(a, "template", None))
    if getattr(a, "template", None) and tpl_path is None:
        names = "、".join(t.get("name", "") for t in tplib.builtin_templates())
        print(f"没找到模板「{a.template}」。内置模板: {names}；也可以直接给 .docx 路径。")
        return 2
    cfg = _llm_cfg(a)
    prof = a.profile or tpl_prof or detect_profile(goal)
    if getattr(a, "offline", False) or not cfg.available():
        print(f"[离线] 学科预设 {prof}（{profiles().get(prof, {}).get('name', '')}）")
        _print_sections(sections_for(prof))
        if tpl_path:
            _print_template_gap(str(tpl_path), sections_for(prof))
        print(f"\n模型配置: {cfg.describe()}")
        print("填好 Key 后可用大模型自动改写大纲：python -m lrg init --provider deepseek --api-key sk-xxx")
        return 0
    try:
        ol = ai_mod.outline(goal, cfg, profile=a.profile, course=a.course)
    except llm_mod.LLMError as e:
        print(f"调用模型失败: {e}")
        return 1
    print(f"标题: {ol.title}\n课程: {ol.course}\n学科: {ol.profile}（{profiles().get(ol.profile, {}).get('name', '')}）")
    if ol.notes:
        print(f"说明: {ol.notes}")
    print("章节:")
    for sec in ol.sections:
        print(f"  - {sec.cn:<16} ≥{sec.min_chars} 字   {sec.hint}")
    if a.json:
        Path(a.json).write_text(json.dumps(ol.to_dict(), ensure_ascii=False, indent=2),
                                encoding="utf-8")
        print(f"\n已写入 {a.json}")
    return 0


def cmd_gen(a) -> int:
    """gen --goal "..." —— 通用实验报告：大模型写作 / 离线脚手架，二选一。"""
    goal = " ".join(a.goal or []).strip()
    if not goal:
        print('用法: python -m lrg gen --goal "做一个 xx 实验报告" [--template 化学|你的.docx]')
        return 2
    tpl_path, tpl_prof = tplib.resolve_template(getattr(a, "template", None))
    if getattr(a, "template", None) and tpl_path is None:
        names = "、".join(t.get("name", "") for t in tplib.builtin_templates())
        print(f"没找到模板「{a.template}」。内置模板: {names}；也可以直接给 .docx 路径。")
        return 2
    cfg = _llm_cfg(a)
    prof = a.profile or tpl_prof or detect_profile(goal)
    use_llm = (not getattr(a, "offline", False)) and cfg.available()
    ctx = writers.guess_ctx(goal, title=a.title or "", profile=prof, course=a.course or "")

    if use_llm:
        print(f"模型: {cfg.describe()}")
        try:
            ol = ai_mod.outline(goal, cfg, profile=prof, course=ctx.course)
            ctx.title, ctx.course, prof = ol.title, ol.course or ctx.course, ol.profile
            sections = ol.sections
        except llm_mod.LLMError as e:
            print(f"大纲生成失败，退回预设章节: {e}")
            sections = sections_for(prof)
    else:
        print(f"未配置 API（{cfg.describe()}），使用离线脚手架模板；每个【待补】处照填即可。")
        sections = sections_for(prof)

    data: dict[str, list[dict]] = {}
    for i, sec in enumerate(sections, 1):
        print(f"  [{i}/{len(sections)}] {sec.cn}", end="", flush=True)
        blocks: list[dict] = []
        if use_llm:
            prior = "；".join(f"{s.cn}：已写" for s in sections[:i - 1])
            try:
                blocks = ai_mod.write_section(ctx.title, sec, goal, cfg,
                                              course=ctx.course, context=prior)
            except llm_mod.LLMError as e:
                print(f" 模型失败({e})，用脚手架")
        if not blocks:
            blocks = writers.scaffold_section(ctx, sec)
        data[sec.key] = blocks
        n = len("".join(str(b.get("text", "")) for b in blocks))
        print(f"  {n} 字")

    spec = Spec(
        id=a.id or "gen_" + str(abs(hash(goal)) % 100000),
        label=goal[:40],
        title=ctx.title,
        course=ctx.course,
        profile=prof,
        sections=sections,
        data=data,
    )
    if a.spec_json:
        save_spec(spec, Path(a.spec_json))
        print(f"规格已保存: {a.spec_json}")

    png_index = _figs_for(a, spec.id)
    # gen 是通用路径，没有预置图位：把渲染出来的电路塞进「实验内容」那一节，
    # 否则一份带图的 .circ 会渲染 4 张图却一张都进不了正文。
    if png_index and not getattr(a, "no_figs", False):
        host = next((s.key for s in sections if ("内容" in s.cn or "过程" in s.cn)), None)
        if host is None:
            host = sections[2].key if len(sections) > 2 else sections[0].key
        data[host] = list(data.get(host) or [])
        for name in png_index:
            cap = name[:-2] if name.endswith("电路") else name
            data[host].append({"t": "fig", "circuit": name, "caption": cap, "width_cm": 16.0})
        print(f"  已把 {len(png_index)} 张电路图插入「{next(s.cn for s in sections if s.key == host)}」")
    meta = _meta_from_args(a)
    if not meta.course:
        meta.course = spec.course
    out = Path(a.out) if a.out else OUT_ROOT / f"{spec.id}_{meta.date}.docx"
    resolver = (lambda name: _resolve_figure(png_index, name)) if png_index else None
    path, builder = build_mod.build_report(spec, meta, out, template=str(tpl_path) if tpl_path else None,
                                           fig_resolver=resolver)
    if builder.mapping:
        if builder.mapping.missing:
            print(f"模板缺少章节: {', '.join(builder.mapping.missing)}（已跳过）")
        if builder.mapping.unknown:
            print(f"未识别模板行: {builder.mapping.unknown}（保持原样）")
    _print_spec_summary(spec, builder, path)

    _export_formats(path, a)
    if a.audit:
        print()
        print(audit_mod.audit_docx(path).to_text())
    return 0


def _block_lines(blocks: list[dict]) -> list[str]:
    """块 → 纯文字行。标题式稿子没有表格可用，只保留能落到段落里的内容。"""
    lines: list[str] = []
    for b in blocks or []:
        t = str(b.get("type", "p"))
        if t in ("p", "note"):
            txt = str(b.get("text", "")).strip()
            if txt:
                lines.append(txt)
        elif t in ("eq", "eqn", "formula"):
            txt = str(b.get("text") or b.get("latex") or "").strip()
            if txt:
                lines.append(txt)
        elif t == "list":
            items = b.get("items") or []
            for i, it in enumerate(items, 1):
                it = str(it).strip()
                if it:
                    lines.append(f"{i}. {it}")
        elif t == "kv":
            rows = b.get("rows") or []
            for row in rows:
                if isinstance(row, (list, tuple)) and len(row) >= 2:
                    lines.append(f"{row[0]}：{row[1]}")
        elif t == "table":
            head = b.get("head") or []
            for row in b.get("rows") or []:
                cells = [str(x) for x in row]
                lines.append("  ".join(cells) if not head else "  ".join(cells))
        # figure / 未知类型：标题式稿子不插新图，跳过
    return lines


def _parse_formats(text: str, pdf_flag: bool = False) -> list[str]:
    """把 "pdf,md" 这类写法拆成有序、去重的格式列表。"""
    fmts: list[str] = []
    for raw in re.split(r"[,;\s]+", text or ""):
        f = raw.strip().lower().lstrip(".")
        if not f:
            continue
        if f not in convert_mod.FORMATS:
            raise SpecError(f"不支持的导出格式: {f}（可用: {', '.join(convert_mod.FORMATS)}）")
        if f not in fmts:
            fmts.append(f)
    if pdf_flag and "pdf" not in fmts:
        fmts.insert(0, "pdf")
    return fmts


def _export_formats(docx: Path, a) -> None:
    """--to/--pdf 的公共出口：转完打印一句话，失败只提示不中断。"""
    try:
        fmts = _parse_formats(getattr(a, "to", "") or "", getattr(a, "pdf", False))
    except SpecError as e:
        print(f"[导出] {e}")
        return
    if not fmts:
        return
    dpi = getattr(a, "dpi", 150) or 150
    for fmt in fmts:
        try:
            out = convert_mod.convert(docx, fmt, dpi=dpi)
            where = f"{out}{os.sep}" if Path(out).is_dir() else str(out)
            print(f"已导出 {fmt.upper()}: {where}")
        except Exception as e:                     # noqa: BLE001 - 转换失败不影响 docx
            print(f"[导出] {fmt.upper()} 失败: {e}")


def cmd_export(a) -> int:
    """export 报告.docx --to pdf,md —— 一份 docx 转成多种格式。"""
    if a.list or not a.src:
        print("格式可用性:")
        for k, v in convert_mod.backends().items():
            mark = "✓" if v else "✗"
            print(f"  {mark} {k}")
        if not a.src:
            print("\n用法: python -m lrg export 报告.docx --to pdf,md,html,png -o out/")
        return 0
    try:
        fmts = _parse_formats(a.to)
    except SpecError as e:
        print(e)
        return 1
    if not fmts:
        print("没有指定格式，试试 --to pdf")
        return 1
    failed = 0
    for raw in a.src:
        src = Path(raw)
        if not src.exists():
            print(f"找不到: {src}")
            failed += 1
            continue
        for fmt in fmts:
            try:
                out = convert_mod.convert(src, fmt, out=(
                    Path(a.out_dir) / (f"{src.stem}_png" if fmt == "png" else f"{src.stem}.{fmt}")
                    if a.out_dir else None), dpi=a.dpi)
                target = f"{out}{os.sep}" if Path(out).is_dir() else str(out)
                size = ("%d 个文件" % len(list(Path(out).glob('*.png')))) if Path(out).is_dir() \
                    else f"{Path(out).stat().st_size / 1024:.0f} KB"
                print(f"  {src.name} → {fmt:<4} {target}  ({size})")
            except Exception as e:                 # noqa: BLE001 - 单个失败继续
                print(f"  {src.name} → {fmt:<4} 失败: {e}")
                failed += 1
    return 1 if failed else 0


def _ask(prompt: str, default: str = "") -> str:
    """一行问答。带默认值时直接回车就是默认值。"""
    tail = f" [{default}]" if default else ""
    try:
        s = input(f"  {prompt}{tail}: ")
    except EOFError:
        return default
    return s.strip() or default


def cmd_web(a) -> int:
    """起一个本地网页工作台。服务端在 lrg/web/server.py，前端在 lrg/web/static/。"""
    from .web.server import serve

    return serve(host=a.host, port=a.port, open_browser=a.open_browser)


def cmd_app(a) -> int:
    """打开桌面应用（Tkinter 窗口，不需要浏览器）。"""
    try:
        from .gui import run
    except ImportError as e:                      # 精简版 Python 可能没带 tkinter
        print(f"这台机器的 Python 没带 tkinter（{e}）。改用网页版：lrg web")
        return 1
    try:
        return run(task=a.task)
    except Exception as e:                        # noqa: BLE001
        if "display" in str(e).lower() or "tcl" in str(e).lower():
            print(f"没有图形界面（{e}）。改用网页版：lrg web")
            return 1
        raise


def cmd_wizard(a) -> int:
    """零参数向导：问几句，拼出等价命令再跑一遍。"""
    print("=" * 66)
    print("  实验报告生成向导（直接回车＝用括号里的默认值）")
    print("=" * 66)
    saved = cfg_mod.load() or {}
    print("\n[1/4] 报告抬头信息（写进 .lrg.json，下次不用再填）")
    got = {}
    for key, cn in (("name", "姓名"), ("sid", "学号"), ("grade", "年级"),
                    ("klass", "班号"), ("teacher", "指导教师"), ("course", "课程名")):
        got[key] = _ask(cn, saved.get(key, ""))
    base = dict(saved)
    base.update({k: v for k, v in got.items() if v})
    if base:
        cfg_mod.save(base)
        print("      抬头信息已保存，之后生成会自动带上。")

    print("\n[2/4] 这次要做什么")
    goal = _ask("一句话实验目标（例：同步模5计数器与11011序列发生器）")
    if not goal:
        print("\n  没填目标，先不生成。想好再来一次即可。")
        return 2
    tpl = _ask("老师的模板 .docx（有就填路径，没有直接回车）")
    circ = _ask("电路文件 .circ（有就填路径，没有直接回车）")

    print("\n[3/4] 输出")
    fmt = _ask("格式 pdf/html/md/txt/png，逗号分隔，留空只出 docx", "pdf")
    do_audit = _ask("生成后顺便体检打分？(y/n)", "y")

    argv = ["gen", "--goal", goal]
    if tpl:
        argv += ["--template", tpl]
    if circ:
        argv += ["--circ", circ]
    if fmt:
        argv += ["--to", fmt]
    if do_audit.lower().startswith("y"):
        argv += ["--audit"]
    if getattr(a, "profile_file", None):
        argv += ["--profile-file", a.profile_file]

    print("\n[4/4] 等价命令（下次可以直接复制这一行跑）")
    print("  lrg " + " ".join(f'"{x}"' if " " in x else x for x in argv))
    print("-" * 66)
    return main(argv)


def cmd_polish(a) -> int:
    """polish --docx 报告.docx —— 体检 + 逐节改写，产出 *_润色.docx。

    两种稿子都认：
    * 学校模板那种「章节表」——原位改写对应单元格；
    * 学生自己按「一、实验目的」写的——按标题切段，原位替换段落。
    """
    from docx import Document

    src = Path(a.docx)
    if not src.exists():
        print(f"文件不存在: {src}")
        return 2
    cfg = _llm_cfg(a)
    prof = a.profile or "auto"
    if prof == "auto":
        doc = Document(str(src))
        prof = audit_mod._best_profile(doc, src)[0]
    sections = sections_for(prof)

    rep = audit_mod.audit_docx(src, a.circ, profile=prof)
    print(rep.to_text())

    if not cfg.available() or getattr(a, "offline", False):
        print("\n未配置大模型，只给体检意见（上面的【优化方案】可直接照改）。")
        if a.md:
            Path(a.md).write_text(rep.to_text(), encoding="utf-8")
        _export_formats(src, a)          # --to 仍按原稿导出，方便直接交 PDF
        print("配上 Key 后重跑即可自动改写：python -m lrg init --provider deepseek --api-key sk-xxx")
        return 0

    view = readback_mod.read(src, sections)
    out = Path(a.out) if a.out else src.with_name(src.stem + "_润色.docx")

    if view.mode == "table":
        b = build_mod.ReportBuilder(template=src, table_index=None)
        mapping = tpl_mod.map_sections(b.tinfo, sections)
        changed = 0
        for sec in sections:
            row_idx = mapping.matched.get(sec.key)
            if row_idx is None:
                continue
            cells = tpl_mod._distinct_cells(b.table.rows[row_idx])
            if len(cells) < 2:
                continue
            text = tpl_mod._cell_text(cells[1])
            keep = not readback_mod.cell_is_safe(cells[1])
            blocks, why = _rewrite_one(sec, text, cfg, a.force)
            if why:
                print(why)
            if not blocks:
                continue
            b._render_blocks(cells[1], blocks, inplace=True)
            changed += 1
            tail = "，图表原地保留" if keep else ""
            print(f"  [改写] {sec.cn}（原文 {len(text)} 字 → {len(blocks)} 段{tail}）")
        b.save(out)
    else:
        doc = Document(str(src))
        spans = {sp.key: sp for sp in view.spans if sp.key}
        changed = 0
        # 从下往上改：前面的段落数变化不会挪到后面 span 的坐标
        for sec in sorted(sections, key=lambda s: -spans[s.key].start if s.key in spans else 0):
            span = spans.get(sec.key)
            if span is None:
                continue
            text = view.texts.get(sec.key, "")
            if len(text) < 20:
                continue
            if not readback_mod.span_is_safe(doc, span):
                print(f"  [跳过] {sec.cn}：这一节里有图片/表格，交给人工改")
                continue
            blocks, why = _rewrite_one(sec, text, cfg, a.force)
            if why:
                print(why)
            if not blocks:
                continue
            lines = _block_lines(blocks)
            if not lines:
                continue
            written, removed = readback_mod.write_span(doc, span, lines)
            changed += 1
            print(f"  [改写] {sec.cn}（原文 {len(text)} 字 → {written} 段，删空段 {removed}）")
        doc.save(str(out))

    print(f"\n已改写 {changed} 节 → {out}")
    _export_formats(out, a)
    if a.md:
        Path(a.md).write_text(rep.to_text(), encoding="utf-8")
    print()
    print(audit_mod.audit_docx(out, profile=prof).to_text())
    return 0


def _rewrite_one(sec, text: str, cfg, force: bool) -> tuple[list[dict], str]:
    """单节：先诊断再改写，返回 (块列表, 想打印的说明)。"""
    if len(text) < 20:
        return [], ""
    try:
        issues = ai_mod.diagnose(text, sec.cn, cfg)
        if not issues and not force:
            return [], f"  [跳过] {sec.cn}：没有明显问题"
        blocks = ai_mod.rewrite_section(sec.cn, text, issues, cfg,
                                        min_chars=sec.min_chars)
    except llm_mod.LLMError as e:
        return [], f"  [失败] {sec.cn}：模型失败: {e}"
    return blocks or [], ""


def cmd_update(a) -> int:
    """update-check —— 问 GitHub Releases 有没有新版本。"""
    from . import update as update_mod
    repo = a.repo or cfg_mod.load().get("update_repo", "") or ""
    try:
        rel = update_mod.check(str(repo))
    except update_mod.UpdateError as e:
        print(f"检查失败：{e}")
        return 1
    if a.json:
        import json as _json
        print(_json.dumps({
            "current": __version__,
            "latest": (rel.version if rel else __version__),
            "newer": bool(rel),
            "page": (rel.page_url if rel else ""),
            "asset": (rel.asset_name if rel else ""),
        }, ensure_ascii=False))
        return 0
    print(update_mod.describe(rel))
    if rel:
        print(f"  下载页: {rel.page_url}")
        if rel.asset_name:
            print(f"  安装包: {rel.asset_name}（{rel.asset_size / 1048576:.1f} MB）")
        if rel.notes:
            print("\n更新说明：\n" + "\n".join("  " + x for x in rel.notes.splitlines()[:15]))
    return 0


def cmd_llm(a) -> int:
    """llm --test / llm --show —— 看配置与连通性。"""
    cfg = _llm_cfg(a)
    print(f"配置: {cfg.describe()}")
    print(f"类型: {cfg.kind}  超时: {cfg.timeout}s  max_tokens: {cfg.max_tokens}")
    if a.test:
        ok, msg = llm_mod.ping(cfg)
        print(("✓ " if ok else "✗ ") + msg)
        return 0 if ok else 1
    print("\n自检: python -m lrg llm --test")
    print("配置: python -m lrg init --provider deepseek --model deepseek-chat --api-key sk-xxx")
    return 0


# ------------------------------------------------------------------ 解析
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="lrg",
        description="实验报告生成器（数电 Logisim 出图 + 通用学科 + 内置大模型）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""常用示例:
  # 通用：一句话目标 → 报告（配了大模型就自动写，没配就给可填模板）
  python -m lrg gen --goal "用分光计测三棱镜折射率并分析误差" --profile engineering
  python -m lrg gen --goal "测定未知盐酸浓度" --template 我们学校的模板.docx --audit

  # 数电：内置实验库 + .circ 自动出图
  python -m lrg new --goal "同步模五计数器并构成11011序列发生器" --circ 实验6.circ
  python -m lrg new --exp exp07_asynccounter --circ 实验7.circ --pdf

  # 不想敲命令：开网页工作台
  python -m lrg web                    # 浏览器里拖文件、点按钮
  python -m lrg wizard                 # 或者在命令行里被问几句

  # 模板 / 体检 / 润色
  python -m lrg template analyze --template 模板.docx
  python -m lrg audit --docx 我的报告.docx --md out/体检.md
  python -m lrg polish --docx 我的报告.docx --force

  # 模型配置
  python -m lrg init --provider deepseek --api-key sk-xxx
  python -m lrg llm --test
""")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="填写本机信息（姓名/学号/班级/教师）")
    p.add_argument("--name", default="")
    p.add_argument("--sid", default="")
    p.add_argument("--grade", default="")
    p.add_argument("--klass", default="")
    p.add_argument("--teacher", default="")
    p.add_argument("--date", default="")
    p.add_argument("--course", default="")
    p.add_argument("--school-title", default="")
    p.add_argument("--global", dest="globally", action="store_true",
                   help="写到用户目录（所有项目共用），默认写到当前目录 .lrg.json")
    p.add_argument("--provider", default="", help="大模型服务商: openai/deepseek/dashscope/..."
                                                  " 填了就同时写进配置")
    p.add_argument("--model", default="")
    p.add_argument("--base-url", dest="base_url", default="")
    p.add_argument("--api-key", dest="api_key", default="",
                   help="也可改用环境变量 LRG_API_KEY，避免 Key 落盘")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("list", help="列出内置实验")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("new", help="生成报告")
    p.add_argument("--goal", nargs="*", help="一句话实验目标（自动匹配内置实验）")
    p.add_argument("--exp", help="直接指定内置实验 id")
    p.add_argument("--spec", help="使用自定义规格 JSON")
    p.add_argument("--circ", help="Logisim .circ，自动渲染成图插入")
    p.add_argument("--fig-names", help="只渲染指定电路，逗号分隔")
    p.add_argument("--scale", type=int, default=4, help="渲染倍率，默认 4")
    p.add_argument("--no-figs", action="store_true", help="不渲染电路")
    p.add_argument("-o","--out", help="输出 docx 路径")
    p.add_argument("--to", dest="to", default="", help="额外导出格式，逗号分隔: pdf,html,md,txt,png")
    p.add_argument("--pdf", action="store_true", help="同时导出 PDF（等价于 --to pdf）")
    p.add_argument("--dpi", type=int, default=150, help="PNG 分辨率")
    p.add_argument("--template", help="自定义模板 docx")
    p.add_argument("--jar", help="logisim.jar 路径")
    p.add_argument("--audit", action="store_true", help="生成后立即体检")
    p.add_argument("--name", default="")
    p.add_argument("--sid", default="")
    p.add_argument("--grade", default="")
    p.add_argument("--klass", default="")
    p.add_argument("--teacher", default="")
    p.add_argument("--date", default="")
    p.add_argument("--course", default="")
    p.add_argument("--school-title", default="")
    p.set_defaults(func=cmd_new)

    p = sub.add_parser("render", help="把 .circ 渲染成 PNG")
    p.add_argument("--circ", required=True)
    p.add_argument("--jar", help="logisim.jar 路径（缺库时指一下就能出图）")
    p.add_argument("--names", help="指定电路名，逗号分隔")
    p.add_argument("--scale", type=int, default=4)
    p.add_argument("--out", help="输出目录")
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("audit", help="体检报告并给出优化方案")
    p.add_argument("docx_pos", nargs="?", metavar="DOCX", help="要体检的 docx（也可用 --docx）")
    p.add_argument("--docx")
    p.add_argument("--circ")
    p.add_argument("--profile", help="学科预设，默认按模板行名自动判定")
    p.add_argument("--md", help="把体检结果写到 markdown 文件")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("export-spec", help="导出可编辑的规格 JSON")
    p.add_argument("--exp", required=True)
    p.add_argument("--out")
    p.set_defaults(func=cmd_export_spec)

    p = sub.add_parser("check", help="校验规格 JSON")
    p.add_argument("--spec", required=True)
    p.set_defaults(func=cmd_check)

    # -- 通用流程 --------------------------------------------------
    p = sub.add_parser("gen", help="一句话目标 → 通用实验报告（可接大模型）")
    p.add_argument("--goal", nargs="*", help="实验目标，一句话说清做什么")
    p.add_argument("--title", default="", help="直接指定实验名称")
    p.add_argument("--profile", help="学科预设: " +
                   ", ".join(profiles().keys()))
    p.add_argument("--course", default="", help="课程名，默认按学科取")
    p.add_argument("--template", help="你自己的 .docx 模板（自动识别章节行）")
    p.add_argument("--offline", action="store_true", help="不用大模型，只出可填模板")
    p.add_argument("--provider", default=None, help="临时指定服务商（openai/deepseek/...）")
    p.add_argument("--model", default=None)
    p.add_argument("--base-url", dest="base_url", default=None)
    p.add_argument("--api-key", dest="api_key", default=None)
    p.add_argument("--spec-json", help="把生成的规格另存为 JSON，便于手改")
    p.add_argument("--id", default="", help="输出文件名前缀")
    p.add_argument("--circ", help="Logisim .circ（数电实验才需要）")
    p.add_argument("--fig-names", help="只渲染指定电路，逗号分隔")
    p.add_argument("--scale", type=int, default=4)
    p.add_argument("--no-figs", action="store_true")
    p.add_argument("--jar", help="logisim.jar 路径")
    p.add_argument("-o","--out", help="输出 docx 路径")
    p.add_argument("--pdf", action="store_true", help="同时导出 PDF（等价于 --to pdf）")
    p.add_argument("--to", dest="to", default="", help="额外导出格式，逗号分隔: pdf,html,md,txt,png")
    p.add_argument("--audit", action="store_true", help="生成后立即体检")
    for f in ("name", "sid", "grade", "klass", "teacher", "date", "course",
              "school_title"):
        if f == "course":
            continue
        p.add_argument(f"--{f.replace('_', '-')}", default="")
    p.set_defaults(func=cmd_gen)

    p = sub.add_parser("plan", help="只看章节结构（不生成 docx）")
    p.add_argument("--goal", nargs="*")
    p.add_argument("--template", help="顺手对照：你的模板缺哪几节")
    p.add_argument("--profile")
    p.add_argument("--course", default="")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--provider", default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--base-url", dest="base_url", default=None)
    p.add_argument("--api-key", dest="api_key", default=None)
    p.add_argument("--json", help="把大纲写到 JSON")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("template", help="模板：列预设 / 生成通用模板 / 分析你的模板")
    p.add_argument("action", nargs="?", default="analyze",
                   choices=["list", "new", "analyze"])
    p.add_argument("docx", nargs="?", help="要分析的 .docx（也可用 --template）")
    p.add_argument("--template", help="要分析的 .docx")
    p.add_argument("--profile", help="按哪个学科预设去匹配章节")
    p.add_argument("--out", help="template new 的输出路径")
    p.add_argument("--school", default="", help="template new 的抬头文字")
    p.set_defaults(func=cmd_template)

    p = sub.add_parser("wizard", help="零参数向导：问几句就出报告")
    p.add_argument("--profile-file", help="自定义学科 JSON")
    p.set_defaults(func=cmd_wizard)

    p = sub.add_parser("app", help="打开桌面应用（推荐：一个窗口搞定，不用浏览器）")
    p.add_argument("--task", default="gen",
                   choices=["gen", "audit", "polish", "template", "convert", "settings"],
                   help="打开时停在哪个页签")
    p.set_defaults(func=cmd_app)

    p = sub.add_parser("web", help="启动本地网页工作台（拖文件、点按钮）")
    p.add_argument("--host", default="127.0.0.1", help="默认只听本机")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--open", dest="open_browser", action="store_true", default=True)
    p.add_argument("--no-open", dest="open_browser", action="store_false", help="别自动开浏览器")
    p.set_defaults(func=cmd_web)

    p = sub.add_parser("polish", help="体检并逐节改写已有报告")
    p.add_argument("--docx", required=True)
    p.add_argument("--circ")
    p.add_argument("--profile", help="学科预设，默认自动判定")
    p.add_argument("--offline", action="store_true", help="只体检不改写")
    p.add_argument("--force", action="store_true", help="即使没挑出问题也重写")
    p.add_argument("-o","--out", help="输出路径，默认 xxx_润色.docx")
    p.add_argument("--md", help="体检结果写到 markdown")
    p.add_argument("--to", dest="to", default="",
                   help="润色后额外导出格式，逗号分隔: pdf,html,md,txt,png")
    p.add_argument("--provider", default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--base-url", dest="base_url", default=None)
    p.add_argument("--api-key", dest="api_key", default=None)
    p.set_defaults(func=cmd_polish)

    p = sub.add_parser("export", aliases=["convert"],
                       help="转格式：docx → pdf / html / md / txt / png")
    p.add_argument("src", nargs="*", metavar="FILE", help="要转换的 docx（可多个）")
    p.add_argument("--to", dest="to", default="pdf",
                   help="目标格式，逗号分隔，默认 pdf（可用: pdf,html,md,txt,png）")
    p.add_argument("-o", "--out-dir", dest="out_dir", help="输出目录，默认与源文件同目录")
    p.add_argument("--dpi", type=int, default=150, help="PNG 分辨率，默认 150")
    p.add_argument("--list", action="store_true", help="看这台机器上哪些格式可用")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("update-check", help="看看有没有新版本")
    p.add_argument("--repo", default="", help="覆盖仓库（owner/name）")
    p.add_argument("--json", action="store_true", help="机器可读输出")
    p.set_defaults(func=cmd_update)

    p = sub.add_parser("llm", help="看模型配置与连通性")
    p.add_argument("--test", action="store_true", help="发一条测试请求")
    p.add_argument("--provider", default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--base-url", dest="base_url", default=None)
    p.add_argument("--api-key", dest="api_key", default=None)
    p.set_defaults(func=cmd_llm)

    # 统一挂 --profile-file：老师课程有自己的章节，内置四套不够时用外部 JSON 覆盖/扩充
    for name, sp in sub.choices.items():
        if name in ("llm", "init", "export", "convert", "wizard"):
            continue
        sp.add_argument("--profile-file", metavar="FILE", default=None,
                        help="外部学科预设 JSON（与内置预设合并，同名整段覆盖）")
    return ap


def _utf8_stdio() -> None:
    """非中文区域设置的 Windows 上，重定向输出是 cp1252/cp437，打印中文会
    UnicodeEncodeError（GitHub 的 windows runner 就是这样，CI 的 Release 因此挂过）。
    装得下中文的编码（gbk、utf-8）原样不动；装不下的切到 UTF-8，切不了时
    至少退化成替换字符——绝不能因为一句中文提示把命令崩掉。"""
    switched = False
    for stream in (sys.stdout, sys.stderr):
        enc = (getattr(stream, "encoding", "") or "").lower()
        if not enc or enc.replace("_", "-").startswith("utf"):
            continue
        try:
            "中文".encode(enc)
            continue                       # gbk 之类装得下中文，保持不变
        except (UnicodeEncodeError, LookupError):
            pass
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
            switched = True
        except (AttributeError, ValueError, OSError):
            try:
                stream.reconfigure(errors="replace")
            except Exception:              # noqa: BLE001 - pytest 的捕获流等
                pass
    if switched and sys.platform == "win32" and sys.stdout.isatty():
        try:                               # 控制台也切到 65001，免得输出乱码
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except Exception:                  # noqa: BLE001
            pass


def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    # `lrg --version` 是最常用的一行（提 issue 第一句就是它）；sub-parser 装不下全局参数，这里先接
    probe = list(sys.argv[1:] if argv is None else argv)
    if probe and probe[0] in ("-V", "--version", "-v"):
        print(f"lrg {__version__}")
        return 0
    ap = build_parser()
    a = ap.parse_args(argv)
    pf = getattr(a, "profile_file", None) or os.environ.get("LRG_PROFILE_FILE")
    if pf:
        try:
            n = len(load_profiles_file(pf))
        except SpecError as e:
            print(f"预设文件有问题: {e}")
            return 2
        use_profile_file(pf)
        print(f"[预设] 已载入 {pf}：{n} 个学科定义（与内置预设合并）")
    try:
        return a.func(a)
    except SpecError as e:
        print(f"规格错误: {e}")
        return 1
    except FileNotFoundError as e:
        print(f"找不到文件: {e.filename or e}")
        return 2
    except Exception as e:                       # noqa: BLE001 - docx 是外部输入
        if "PackageNotFound" in type(e).__name__ or "not a Word file" in str(e):
            print(f"打不开这个 docx: {e}\n提示：它可能是 .doc / 加密文档 / 下载不完整。")
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main())
