"""本机配置：姓名 / 学号 / 班级 / 任课教师 / 课程名 / 学校抬头。

公开仓库里不能写死个人信息，所以这些值默认留空，用 `python -m lrg init` 写到
当前目录的 `.lrg.json`（或 `--global` 写到用户目录）里，生成时自动读取。
命令行参数优先级最高。
"""

from __future__ import annotations

import json
from pathlib import Path

LOCAL_NAME = ".lrg.json"
GLOBAL_NAME = ".lrg.json"

FIELDS = ["name", "sid", "grade", "klass", "teacher", "date", "course", "school_title"]
# 除封面信息外，配置文件还放 llm 段（provider/model/base_url/api_key/api_key_env）
EXTRA_KEYS = ["llm", "profile", "template", "update_check", "update_repo"]


def global_path() -> Path:
    return Path.home() / GLOBAL_NAME


def find(start: Path | None = None) -> Path | None:
    """先找当前目录，再找用户目录。"""
    cur = Path(start or Path.cwd())
    local = cur / LOCAL_NAME
    if local.exists():
        return local
    g = global_path()
    return g if g.exists() else None


def load(start: Path | None = None, raw: bool = False) -> dict:
    """读配置。默认返回「封面信息 + 附加段（llm 等）」；raw=True 原样返回。"""
    p = find(start)
    if p is None:
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if raw:
        return data
    out = {k: v for k, v in data.items() if k in FIELDS and isinstance(v, str)}
    for k in EXTRA_KEYS:
        if k in data:
            out[k] = data[k]
    return out


def load_meta(start: Path | None = None) -> dict:
    """只要封面信息（不含 llm 段）。"""
    return {k: v for k, v in load(start).items() if k in FIELDS}


def save(data: dict, path: str | Path | None = None) -> Path:
    """保存。封面字段之外的 llm/profile/template 段会一起写回去。"""
    p = Path(path) if path else Path.cwd() / LOCAL_NAME
    merged = {k: data.get(k, "") for k in FIELDS}
    for k in EXTRA_KEYS:
        if data.get(k):
            merged[k] = data[k]
    p.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def set_llm(cfg: dict, path: str | Path | None = None) -> Path:
    """把 llm 段合并进配置文件（`lrg init --provider ...` 用）。"""
    p = Path(path) if path else (find() or Path.cwd() / LOCAL_NAME)
    data = load(p, raw=True) if p.exists() else {}
    data["llm"] = {**(data.get("llm") or {}), **{k: v for k, v in cfg.items() if v not in (None, "")}}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return p
