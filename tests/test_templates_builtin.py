"""内置模板登记表 + resolve_template 的测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from lrg import template as T
from lrg import tpl as ANALYZER


def test_registry_lists_six_builtins():
    rows = T.builtin_templates()
    ids = [r["id"] for r in rows]
    assert len(rows) >= 6
    assert {"general", "physics", "chem", "bio", "cs", "humanities"} <= set(ids)
    for r in rows:
        assert r["name"] and r["profile"] and r["paper"] in ("a3", "a4")


def test_registry_files_actually_exist():
    for r in T.builtin_templates():
        p = T.template_path(r)
        assert p.is_file(), f"登记了但文件不在：{r['id']} -> {p}"
        assert p.stat().st_size > 4000, f"{r['id']} 的 docx 太小，像空文件"


def test_find_builtin_by_id_name_and_fuzzy():
    assert T.find_builtin("chem")["id"] == "chem"
    assert T.find_builtin("化学")["id"] == "chem"           # 中文名精确
    assert T.find_builtin("化学实验")["id"] in ("chem", "science")  # 模糊
    assert T.find_builtin("不存在的模板") is None
    assert T.find_builtin("") is None


def test_resolve_template_prefers_paths(tmp_path):
    f = tmp_path / "老师发的.docx"
    f.write_bytes(b"not a real docx")
    path, profile = T.resolve_template(str(f))
    assert path == f and profile == ""          # 是路径就直接用，不猜学科


def test_resolve_template_by_builtin_name():
    path, profile = T.resolve_template("化学")
    assert path is not None and path.is_file()
    assert profile == "science"


def test_resolve_template_unknown_and_none():
    assert T.resolve_template("压根没有这份") == (None, "")
    assert T.resolve_template(None) == (None, "")
    assert T.resolve_template("") == (None, "")


def test_builtin_docx_is_a_readable_template(tmp_path):
    """挑一份真的当模板用：能分析出章节行，说明 docx 结构没坏。"""
    path, _ = T.resolve_template("理工通用")
    info = ANALYZER.analyze(path)
    # A3（29.7 × 42.0）：哪个方向都行，只要明显比 A4 大
    assert min(info.page_w_cm, info.page_h_cm) > 29
    assert max(info.page_w_cm, info.page_h_cm) > 41
    labels = [r.label for r in info.rows if r.label]
    assert any("目的" in x for x in labels)
    assert any("原理" in x for x in labels)
