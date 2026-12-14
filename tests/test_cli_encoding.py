"""CLI 在非 UTF-8 控制台下不能因为打印中文而崩。

CI 的 windows runner 区域设置是 en-US，管道输出的默认编码是 cp1252，
`print("中文")` 直接抛 UnicodeEncodeError——Release 工作流就是挂在这一步。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run_cp1252(*args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "cp1252"
    env["PYTHONUTF8"] = "0"
    env["PYTHONPATH"] = str(ROOT)
    return subprocess.run([sys.executable, "-m", "lrg", *args],
                          cwd=ROOT, env=env, capture_output=True)


def test_cli_prints_chinese_under_cp1252():
    r = _run_cp1252("list")
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-500:]
    assert "实验" in r.stdout.decode("utf-8", "replace")


def test_cli_version_under_cp1252():
    r = _run_cp1252("--version")
    assert r.returncode == 0
    assert r.stdout.decode("utf-8", "replace").startswith("lrg ")


def test_cli_error_message_under_cp1252(tmp_path):
    """出错路径同样会打印中文（「找不到文件」），不能二次崩。"""
    r = _run_cp1252("audit", str(tmp_path / "没有这个文件.docx"))
    assert r.returncode == 2, r.stderr.decode("utf-8", "replace")[-300:]
    err = r.stderr.decode("utf-8", "replace")
    assert "Traceback" not in err and "UnicodeEncodeError" not in err
