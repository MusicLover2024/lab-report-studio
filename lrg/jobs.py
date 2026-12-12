"""跑 lrg 子进程的一层薄封装：Web 工作台和桌面应用共用。

为什么是子进程，而不是在进程里直接调 `cli.main()`：

* 一份报告要渲染电路图、调模型，几十秒很正常；宿主（HTTP 请求线程 / Tk 主线程）
  不能陪着一起卡住。
* 子进程可以被干脆地 terminate 掉，「停止」按钮才有真实效果。
* 命令行里打出来的那些 `[1/5] 实验目的 197 字`，本来就是最好的进度条——
  直接读它的 stdout 比自己再编一套进度事件省事，也不会两边不一致。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
OUTROOT = ROOT / "out" / "_jobs"

# 产物里要展示的扩展名；其余（.tmp/.log）不进列表
SHOW_EXT = {".docx", ".pdf", ".html", ".htm", ".md", ".txt", ".png", ".jpg", ".jpeg", ".json"}
# 转 HTML/PDF 时会把 docx 里的图片抽成 img01.png 之类的陪跑文件，别让它们占产物列表
_INTERMEDIATE = re.compile(r"^img\d+\.(png|jpe?g)$", re.I)


def job_env() -> dict:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env["LRG_IN_JOB"] = "1"
    return env


@dataclass
class Job:
    id: str
    task: str
    argv: list[str]
    outdir: Path
    status: str = "queued"            # queued / running / done / error / cancelled
    exit_code: int | None = None
    lines: list[str] = field(default_factory=list)
    created: float = field(default_factory=time.time)
    error: str = ""
    proc: subprocess.Popen | None = None
    finished: threading.Event = field(default_factory=threading.Event)

    @property
    def cmd_text(self) -> str:
        return " ".join(["lrg", *self.argv])

    @property
    def running(self) -> bool:
        return self.status in ("queued", "running")

    def tail(self, n: int = 6) -> str:
        return "\n".join(self.lines[-n:])


def files_of(job: Job) -> list[dict]:
    """作业目录里给用户看的产物。"""
    if not job.outdir or not job.outdir.exists():
        return []
    out = []
    for p in sorted(job.outdir.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in SHOW_EXT:
            continue
        rel = p.relative_to(job.outdir).as_posix()
        if _INTERMEDIATE.search(p.name) or rel.startswith("."):
            continue
        out.append({"name": p.name, "rel": rel,
                    "size": p.stat().st_size,
                    "kind": p.suffix.lower().lstrip(".")})
    return out


def path_of(job: Job, item: dict) -> Path:
    """产物条目的绝对路径（files_of() 只给相对名，方便 JSON 化）。"""
    return job.outdir / item["rel"]


def start_job(task: str, argv: list[str], outdir: Path,
              on_line: Callable[[str], None] | None = None,
              on_done: Callable[[Job], None] | None = None,
              jid: str | None = None) -> Job:
    outdir.mkdir(parents=True, exist_ok=True)
    job = Job(id=jid or uuid.uuid4().hex[:10], task=task, argv=argv, outdir=outdir)

    def worker() -> None:
        job.status = "running"
        try:
            job.proc = subprocess.Popen(
                [sys.executable, "-m", "lrg", *argv],
                cwd=str(ROOT), env=job_env(),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
            )
            assert job.proc.stdout is not None
            for line in job.proc.stdout:
                text = line.rstrip("\n")
                job.lines.append(text)
                if len(job.lines) > 4000:          # 日志不无限涨
                    del job.lines[:1000]
                if on_line:
                    try:
                        on_line(text)
                    except Exception:              # noqa: BLE001 - 回调坏了也别拖死作业
                        pass
            job.proc.wait()
            job.exit_code = job.proc.returncode
            job.status = "done" if job.exit_code == 0 else "error"
        except Exception as e:                     # noqa: BLE001
            job.status = "error"
            job.error = f"{type(e).__name__}: {e}"
            job.lines.append(job.error)
        finally:
            job.finished.set()
            if on_done:
                try:
                    on_done(job)
                except Exception:                  # noqa: BLE001
                    pass

    threading.Thread(target=worker, daemon=True).start()
    return job


def cancel_job(job: Job) -> bool:
    """停掉一个在跑的作业。子进程整棵杀掉，状态标成 cancelled。"""
    if not job.running or not job.proc:
        return False
    try:
        job.proc.terminate()
        job.proc.wait(timeout=5)
    except Exception:                              # noqa: BLE001
        try:
            job.proc.kill()
        except Exception:                          # noqa: BLE001
            return False
    job.status = "cancelled"
    job.finished.set()
    return True


def wait_job(job: Job, timeout: float = 300) -> Job:
    job.finished.wait(timeout)
    return job
