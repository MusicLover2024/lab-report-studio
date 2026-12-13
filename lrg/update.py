"""软件内更新检查。

只用标准库（urllib），不上第三方依赖，也不做常驻进程：
启动后问一次 GitHub Releases 的「latest」，比本地版本高就在界面上提示，
用户点「去下载」打开 Releases 页面。断网、被墙、API 限额，一律静默放过——
更新提示失败绝不该影响出报告。

约定（发布时照做即可被识别）
----------------------------
* tag 形如 `v2.1.0`，也可以写成 `2.1.0`
* 资源里放 `LabReportStudio-Setup-<version>.exe`（安装版）
  或 `LabReportStudio-<version>-win64.zip`（绿色版），优先取 .exe
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import __version__

DEFAULT_REPO = "MusicLover2024/lab-report-studio"
API = "https://api.github.com/repos/{repo}/releases/latest"
TIMEOUT = 6.0
UA = f"LabReportStudio/{__version__} (+https://github.com/{DEFAULT_REPO})"


class UpdateError(RuntimeError):
    """查不到/下载失败。文案面向用户，直接可以弹出来。"""


@dataclass
class Release:
    version: str
    tag: str
    page_url: str
    notes: str = ""
    asset_name: str = ""
    asset_url: str = ""
    asset_size: int = 0
    assets: list[tuple[str, str]] = field(default_factory=list)

    @property
    def newer(self) -> bool:
        return version_tuple(self.version) > version_tuple(__version__)


def version_tuple(v: str) -> tuple[int, ...]:
    """`2.1.0` / `v2.1.0` / `2.1` / `2.1.0rc1` 都能比大小，缺的位按 0 补。"""
    nums = re.findall(r"\d+", str(v).split("-")[0].split("+")[0])
    return tuple(int(n) for n in nums[:3]) or (0,)


def _get_json(url: str, timeout: float = TIMEOUT) -> dict:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _pick_asset(assets: list[dict]) -> dict:
    """安装包优先，其次绿色版 zip，最后随便挑一个下载类资源。"""
    def score(a: dict) -> int:
        name = (a.get("name") or "").lower()
        if name.endswith(".exe"):
            return 0
        if name.endswith(".msi"):
            return 1
        if name.endswith(".zip"):
            return 2
        return 9
    usable = [a for a in assets if (a.get("name") or "").lower().endswith((".exe", ".msi", ".zip"))]
    return sorted(usable, key=score)[0] if usable else {}


def check(repo: str = "", timeout: float = TIMEOUT) -> Release | None:
    """返回比本地新的版本；已经最新返回 None；出错抛 UpdateError。"""
    repo = (repo or DEFAULT_REPO).strip()
    try:
        data = _get_json(API.format(repo=repo), timeout)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            # 404 有两种可能：仓库名不对，或者还没发过 Release。别只说一半
            raise UpdateError(
                f"取不到 {repo} 的版本信息（404）：确认仓库名没写错、并且已经发过 Release"
            ) from e
        if e.code in (403, 429):
            raise UpdateError("GitHub 限流了，过一会儿再试") from e
        raise UpdateError(f"GitHub 返回 {e.code}") from e
    except urllib.error.URLError as e:
        raise UpdateError(f"连不上 GitHub：{e.reason}") from e
    except (TimeoutError, OSError, json.JSONDecodeError, ValueError) as e:
        # 断网时常见的是裸 OSError（ConnectionReset / WSAETIMEDOUT），不是 URLError
        raise UpdateError(f"更新信息读不出来：{e}") from e

    tag = str(data.get("tag_name") or "").strip()
    rel = Release(
        version=tag.lstrip("vV"),
        tag=tag,
        page_url=str(data.get("html_url") or f"https://github.com/{repo}/releases"),
        notes=str(data.get("body") or "").strip(),
        assets=[(a.get("name", ""), a.get("browser_download_url", ""))
                for a in data.get("assets") or []],
    )
    best = _pick_asset(data.get("assets") or [])
    if best:
        rel.asset_name = best.get("name", "")
        rel.asset_url = best.get("browser_download_url", "")
        rel.asset_size = int(best.get("size") or 0)
    return rel if rel.newer else None


def download(rel: Release, dest_dir: str | Path,
             on_progress: Callable[[int, int], None] | None = None,
             timeout: float = 60.0) -> Path:
    """把安装包下到 dest_dir，返回落盘路径。on_progress(已下载, 总字节)。"""
    if not rel.asset_url:
        raise UpdateError("这个版本没有可下载的安装包，去 Releases 页面手动下")
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / (rel.asset_name or "LabReportStudio-Setup.exe")
    req = urllib.request.Request(rel.asset_url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r, open(out, "wb") as f:
            total = int(r.headers.get("Content-Length") or rel.asset_size or 0)
            got = 0
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                if on_progress:
                    on_progress(got, total)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise UpdateError(f"下载失败：{e}") from e
    return out


def describe(rel: Release | None) -> str:
    if rel is None:
        return f"已是最新版本（v{__version__}）"
    size = f"，{rel.asset_size / 1048576:.1f} MB" if rel.asset_size else ""
    return f"发现新版本 v{rel.version}（当前 v{__version__}）{size}"
