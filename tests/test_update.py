"""update.py 的纯逻辑测试：不联网，测版本比较、资产挑选、错误包装。"""

from __future__ import annotations

import urllib.error

import pytest

from lrg import update as U


# ---------------------------------------------------------------- 版本比较
def test_version_tuple_basic():
    assert U.version_tuple("v2.0.0") == (2, 0, 0)
    assert U.version_tuple("1.7.10") == (1, 7, 10)
    assert U.version_tuple("v2.1.0-beta.3") == (2, 1, 0)   # 预发布后缀截掉
    assert U.version_tuple("v2.1.0+build9") == (2, 1, 0)   # 构建号截掉


def test_version_tuple_short_and_empty():
    assert U.version_tuple("2.1") == (2, 1)                # 不补零，元组按位比照样对
    assert U.version_tuple("") == (0,)
    assert U.version_tuple("nightly") == (0,)


def test_version_order_is_numeric_not_lexical():
    assert U.version_tuple("v1.7.0") < U.version_tuple("v1.10.0")
    assert U.version_tuple("v2.0.0") < U.version_tuple("v2.1.0")


# ---------------------------------------------------------------- 挑安装包
def _asset(name: str, url: str = "u", size: int = 1) -> dict:
    return {"name": name, "browser_download_url": url, "size": size}


def test_pick_asset_prefers_exe():
    got = U._pick_asset([
        _asset("lab_report_studio-2.0.0-py3-none-any.whl"),
        _asset("LabReportStudio-2.0.0-win64.zip", "z"),
        _asset("LabReportStudio-Setup-2.0.0.exe", "e"),
    ])
    assert got["browser_download_url"] == "e"


def test_pick_asset_msi_before_zip_and_empty_when_none():
    assert U._pick_asset([_asset("a.zip", "z"), _asset("a.msi", "m")])["browser_download_url"] == "m"
    assert U._pick_asset([_asset("only.whl")]) == {}       # 只有 wheel 不当安装包
    assert U._pick_asset([]) == {}


# ---------------------------------------------------------------- check
def _payload(tag: str, body: str = "", assets: list | None = None) -> dict:
    return {"tag_name": tag, "html_url": f"https://example.invalid/{tag}",
            "body": body, "assets": assets or []}


def test_check_returns_none_when_already_latest(monkeypatch):
    monkeypatch.setattr(U, "_get_json", lambda *a, **k: _payload(f"v{U.__dict__['__version__']}"))
    assert U.check("someone/repo") is None


def test_check_newer_release_carries_asset_and_notes(monkeypatch):
    monkeypatch.setattr(U, "_get_json", lambda *a, **k: _payload(
        "v99.0.0", "修了几个毛病",
        [_asset("LabReportStudio-Setup-99.0.0.exe", "https://example.invalid/s.exe", 60 << 20)]))
    rel = U.check("someone/repo")
    assert rel is not None and rel.version == "99.0.0" and rel.newer
    assert rel.asset_name.endswith(".exe") and rel.asset_size == 60 << 20
    assert "修了几个毛病" in rel.notes and "99.0.0" in U.describe(rel)


def test_check_maps_404_to_friendly_message(monkeypatch):
    def boom(*a, **k):
        raise urllib.error.HTTPError("u", 404, "Not Found", {}, None)
    monkeypatch.setattr(U, "_get_json", boom)
    with pytest.raises(U.UpdateError, match="404"):
        U.check("someone/repo")


def test_check_maps_network_failures(monkeypatch):
    def boom(*a, **k):
        raise OSError("no route to host")
    monkeypatch.setattr(U, "_get_json", boom)
    with pytest.raises(U.UpdateError, match="更新信息读不出来"):
        U.check("someone/repo")

    def boom2(*a, **k):
        raise urllib.error.URLError("dns fail")
    monkeypatch.setattr(U, "_get_json", boom2)
    with pytest.raises(U.UpdateError, match="连不上 GitHub"):
        U.check("someone/repo")


def test_check_empty_repo_falls_back_to_default(monkeypatch):
    seen = {}

    def fake(url, timeout=0):
        seen["url"] = url
        return _payload("v0.0.1")
    monkeypatch.setattr(U, "_get_json", fake)
    assert U.check("") is None
    assert U.DEFAULT_REPO in seen["url"]


def test_describe_without_update():
    assert "已是最新" in U.describe(None)
