"""通用化能力测试：学科预设 / 模板对齐 / 章节规格 / 离线脚手架 / 模型链路工具。

全部离线，不联网、不开 Word。
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from docx import Document

from lrg import ai, audit, llm, template, tpl, writers
from lrg.model import (DEFAULT_SECTIONS, Spec, detect_profile, load_library,
                       profiles, sections_for)

ROOT = Path(__file__).resolve().parent.parent
CM = 360000


# --------------------------------------------------------------- 学科与章节
def test_profiles_present():
    profs = profiles()
    assert {"digital", "engineering", "science", "humanities"} <= set(profs)
    for meta in profs.values():
        assert meta["sections"] and meta["course"]


def test_sections_per_profile():
    assert len(sections_for("digital")) == 5
    assert len(sections_for("engineering")) == 7
    assert len(sections_for("science")) == 7
    fallback = [x.key for x in sections_for("不存在的学科")]
    assert fallback == [x.key for x in DEFAULT_SECTIONS]     # 未知回落默认


def test_detect_profile_by_keywords():
    assert detect_profile("做一个数字电路计数器实验") == "digital"
    assert detect_profile("用分光计测量三棱镜顶角") == "engineering"
    assert detect_profile("酸碱滴定测定未知浓度") == "science"
    assert detect_profile("大学生消费行为问卷调查") == "humanities"


# --------------------------------------------------------------- 规格序列化
def test_spec_legacy_and_roundtrip():
    legacy = {"id": "x", "label": "X", "title": "实验X",
              "purpose": [{"t": "p", "text": "目的"}],
              "content": [{"t": "p", "text": "内容"}]}
    spec = Spec.from_dict(legacy)
    assert spec.blocks("purpose")[0]["text"] == "目的"
    assert spec.course and spec.profile

    data = spec.to_dict()
    again = Spec.from_dict(data)
    assert again.section_keys() == spec.section_keys()
    assert again.blocks("content") == spec.blocks("content")


def test_spec_custom_sections():
    spec = Spec(id="y", label="Y", title="自定义", profile="engineering",
                sections=sections_for("engineering"), data={"data": []})
    assert "误差分析与问题讨论" in {s.cn for s in spec.sections}
    assert spec.section("data").cn == "数据记录与处理"
    assert spec.char_count() == 0


def test_library_still_loads_digital_bank():
    specs = load_library(profile="digital")
    assert len(specs) >= 7
    assert all(s.profile == "digital" for s in specs)


# --------------------------------------------------------------- 模板对齐
def test_custom_template_row_count(tmp_path):
    names = [s.cn for s in sections_for("engineering")]
    path = template.build_template(tmp_path / "t7.docx", section_names=names,
                                   course="大学物理实验")
    table = Document(str(path)).tables[0]
    assert len(table.rows) == 1 + len(names)


def test_analyze_and_map(tmp_path):
    names = [s.cn for s in sections_for("science")]
    path = template.build_template(tmp_path / "t7.docx", section_names=names)
    info = tpl.analyze(path)
    assert info.n_tables == 1 and len(info.rows) == 1 + len(names)
    assert round(info.page_w_cm, 1) == 29.7

    mapping = tpl.map_sections(info, sections_for("science"))
    assert not mapping.missing, f"映射缺失: {mapping.missing}"
    assert mapping.matched["reagents"] is not None


def test_map_tolerates_renamed_rows(tmp_path):
    """学校模板常把「实验目的」写成「实验目的与要求」，靠别名+相似度兜住。"""
    path = template.build_template(
        tmp_path / "t.docx",
        section_names=["实验目的与要求", "实验原理", "仪器与试剂", "实验步骤",
                       "数据处理", "误差分析", "心得与建议"])
    mapping = tpl.map_sections(tpl.analyze(path), sections_for("science"))
    assert len(mapping.matched) >= 6


# --------------------------------------------------------------- 离线脚手架
def test_scaffold_every_section():
    ctx = writers.Ctx(title="测三棱镜顶角", goal="用分光计测顶角", course="大学物理实验",
                      profile="engineering")
    for sec in sections_for("engineering"):
        blocks = writers.scaffold_section(ctx, sec)
        assert blocks, f"{sec.cn} 没生成内容"
        assert any(b["t"] in ("p", "list", "table", "note", "formula") for b in blocks)


def test_clean_blocks_filters_unknown():
    raw = [{"t": "p", "text": "ok"}, {"t": "script", "text": "x"},
           {"t": "list", "items": ["a"]}, {"t": "p"}]
    out = ai.clean_blocks(raw)
    assert [b["t"] for b in out] == ["p", "list"]


# --------------------------------------------------------------- 模型链路工具
@pytest.mark.parametrize("payload", [
    '{"blocks": []}',
    '```json\n{"blocks": []}\n```',
    '前言 {"blocks": [{"t": "p"}]} 后记',
])
def test_extract_json(payload):
    data = llm._extract_json(payload)
    assert isinstance(data, dict) and "blocks" in data


def test_llm_config_priority(monkeypatch):
    monkeypatch.setenv("LRG_API_KEY", "env-key")
    cfg = llm.LLMConfig.resolve(api_key="cli-key", provider="deepseek")
    assert cfg.api_key == "cli-key"
    cfg2 = llm.LLMConfig.resolve(provider="deepseek")
    assert cfg2.api_key == "env-key"
    assert "deepseek.com" in cfg2.base_url and cfg2.kind == "openai"


# --------------------------------------------------------------- 端到端
def _run(args, cwd):
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8="1")
    return subprocess.run([sys.executable, "-m", "lrg", *args], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)


def test_cli_gen_offline_then_audit(tmp_path):
    out = tmp_path / "物理.docx"
    r = _run(["gen", "--goal", "用分光计测三棱镜顶角", "--offline",
              "--out", str(out), "--name", "张三"], tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert out.exists()

    doc = Document(str(out))
    text = "\n".join(p.text for p in doc.paragraphs)
    for row in doc.tables[0].rows:              # 正文在表格单元格里
        text += "\n".join(p.text for c in row.cells for p in c.paragraphs)
    assert len(text) > 300

    rep = audit.audit_docx(out, profile="engineering")
    assert rep.score >= 60
    assert "理工" in rep.to_text() or "识别学科" in rep.to_text()


def test_cli_plan_offline(tmp_path):
    r = _run(["plan", "--goal", "电桥测电阻", "--offline"], tmp_path)
    assert r.returncode == 0
    assert "实验原理" in r.stdout


def test_cli_template_new(tmp_path):
    out = tmp_path / "tpl_h.docx"
    r = _run(["template", "new", "--profile", "humanities", "--out", str(out)], tmp_path)
    assert r.returncode == 0 and out.exists()
    assert len(Document(str(out)).tables[0].rows) == 8   # 表头 + 7 节


def test_wizard_prompts_to_report(tmp_path, monkeypatch):
    """向导：喂一串回答，应自己拼出 gen 命令并出报告（离线）。"""
    from lrg import cli

    answers = iter([
        "", "", "", "", "", "",                       # 抬头信息：全用默认
        "用分光计测三棱镜顶角",                        # 目标
        "", "",                                       # 模板 / 电路
        "md", "n",                                    # 格式 / 不体检
    ])
    monkeypatch.setattr("builtins.input", lambda *a, **k: next(answers))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "OUT_ROOT", tmp_path / "out")
    monkeypatch.setenv("LRG_CONFIG", str(tmp_path / "cfg.json"))

    code = cli.main(["wizard"])
    assert code == 0
    made = list((tmp_path / "out").glob("*.docx"))
    assert made, "向导没产出 docx"
    assert list((tmp_path / "out").glob("*.md"))


def test_wizard_blank_goal_exits(tmp_path, monkeypatch):
    from lrg import cli

    answers = iter([""] * 12)
    monkeypatch.setattr("builtins.input", lambda *a, **k: next(answers))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LRG_CONFIG", str(tmp_path / "cfg.json"))
    assert cli.main(["wizard"]) == 2
