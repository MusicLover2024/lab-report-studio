"""本地 Web 工作台的服务端：一个 stdlib 的 http.server，管作业 + 供静态页。

设计取舍（都不是随手写的）：

* **不引框架**。项目对外的承诺是「只依赖 python-docx」，装个 Flask 就违约了。
  `ThreadingHTTPServer` + 手写路由，一共几百行，够用。
* **作业跑子进程，不进程内调用**。生成一份报告要几十秒（渲染电路、调模型），
  放在请求线程里会把浏览器拖到超时；子进程还能被 Ctrl+C 干净地收掉，日志天然带行缓冲，
  前端拿到的进度就是命令行里看到的那份。
* **上传走 base64 JSON，不走 multipart**。multipart 边界解析是纯手写 bug 温床，
  而 .docx/.circ 也就几百 KB，base64 的 33% 开销换来的是「没有解析器 = 没有解析器 bug」。
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import sys
import threading
import uuid
import webbrowser
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from ..jobs import Job, files_of, start_job

ROOT = Path(__file__).resolve().parent.parent.parent
STATIC = Path(__file__).resolve().parent / "static"
JOBS_ROOT = ROOT / "out" / "_web"

_SAFE_NAME = re.compile(r"[^\w\u4e00-\u9fff.\-()+]+")
_FILE_MAGIC = b"PK\x03\x04"


# ---------------------------------------------------------------- 作业
#
# 起子进程、逐行收 stdout、能中途掐掉——这套东西桌面应用也要用，所以放在
# lrg/jobs.py 里共用；这里只补 Web 特有的两件事：对外 JSON 的形状、下载 URL。


def files_public(job: Job) -> list[dict]:
    return [{**f, "url": f"/api/file/{job.id}/{quote(f['rel'])}"} for f in files_of(job)]


def job_public(job: Job) -> dict:
    return {
        "id": job.id,
        "task": job.task,
        "status": job.status,
        "exit": job.exit_code,
        "cmd": job.cmd_text,
        "created": job.created,
        "error": job.error,
        "files": files_public(job),
    }


class JobStore:
    """内存里的作业表。服务退出即清空——产物还在磁盘上，够用。"""

    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def add(self, job: Job) -> None:
        with self._lock:
            self._jobs[job.id] = job

    def get(self, jid: str) -> Job | None:
        with self._lock:
            return self._jobs.get(jid)

    def recent(self, n: int = 8) -> list[dict]:
        with self._lock:
            items = sorted(self._jobs.values(), key=lambda j: j.created, reverse=True)[:n]
        return [job_public(j) for j in items]


JOBS = JobStore()


def submit(task: str, argv: list[str], outdir: Path, jid: str) -> Job:
    job = start_job(task, argv, outdir, jid=jid)
    JOBS.add(job)
    return job


# ---------------------------------------------------------------- 请求 → argv


def _clean(name: str) -> str:
    base = _SAFE_NAME.sub("_", Path(name).name)
    return base[-120:] or "upload.bin"


def _save_upload(jobdir: Path, item: dict, allowed: set[str]) -> Path:
    name = _clean(item.get("name") or "upload.bin")
    if Path(name).suffix.lower() not in allowed:
        raise ValueError(f"不接受的扩展名: {name}")
    raw = item.get("data") or ""
    if "," in raw and raw.lstrip().startswith("data:"):
        raw = raw.split(",", 1)[1]
    blob = base64.b64decode(raw, validate=False)
    if len(blob) > 60 * 1024 * 1024:
        raise ValueError("文件太大（>60MB）")
    p = jobdir / "in" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(blob)
    return p


def build_job(req: dict) -> tuple[str, list[str], Path]:
    """把前端那份 JSON 翻译成一条 CLI 命令 + 产物目录。"""
    task = (req.get("task") or "gen").strip()
    jid = uuid.uuid4().hex[:10]
    jobdir = JOBS_ROOT / jid
    outdir = jobdir / "out"
    outdir.mkdir(parents=True, exist_ok=True)

    uploads = req.get("files") or []
    saved: dict[str, Path] = {}
    for item in uploads:
        field_name = item.get("field") or "file"
        allowed = {".circ", ".xml"} if field_name == "circ" else {".docx", ".doc"}
        saved[field_name] = _save_upload(jobdir, item, allowed)

    fmt = [f for f in (req.get("formats") or []) if f in {"pdf", "html", "md", "txt", "png"}]
    to = ",".join(fmt)
    profile = (req.get("profile") or "").strip()
    goal = (req.get("goal") or "").strip()

    if task == "gen":
        if not goal:
            raise ValueError("实验目标不能为空")
        argv = ["gen", "--goal", goal]
        if profile:
            argv += ["--profile", profile]
        if "circ" in saved:
            argv += ["--circ", str(saved["circ"])]
        if "template" in saved:
            argv += ["--template", str(saved["template"])]
        if to:
            argv += ["--to", to]
        if req.get("audit"):
            argv += ["--audit"]
        if req.get("offline"):
            argv += ["--offline"]
        argv += ["-o", str(outdir / (req.get("out_name") or "报告.docx"))]

    elif task == "audit":
        if "docx" not in saved:
            raise ValueError("请上传要体检的 .docx")
        argv = ["audit", str(saved["docx"])]
        if profile:
            argv += ["--profile", profile]
        argv += ["--md", str(outdir / "体检报告.md")]

    elif task == "polish":
        if "docx" not in saved:
            raise ValueError("请上传要润色的 .docx")
        if req.get("offline"):
            # 离线没有模型可改写，那就诚实一点：只体检，并留一份 md 体检单。
            argv = ["audit", str(saved["docx"]), "--md", str(outdir / "体检报告.md")]
            if profile:
                argv += ["--profile", profile]
        else:
            argv = ["polish", "--docx", str(saved["docx"]),
                    "-o", str(outdir / (saved["docx"].stem + "_润色.docx"))]
            if profile:
                argv += ["--profile", profile]
            if to:
                argv += ["--to", to]
            if req.get("force"):
                argv += ["--force"]

    elif task == "template":
        if "template" not in saved:
            raise ValueError("请上传模板 .docx")
        argv = ["template", "analyze", str(saved["template"])]
        if profile:
            argv += ["--profile", profile]

    elif task == "convert":
        if "docx" not in saved:
            raise ValueError("请上传要转格式的 .docx")
        if not to:
            raise ValueError("至少选一种格式")
        argv = ["export", str(saved["docx"]), "--to", to, "-o", str(outdir)]

    elif task == "llm":
        argv = ["llm", "--test"]

    elif task == "plan":
        if not goal:
            raise ValueError("实验目标不能为空")
        argv = ["plan", "--goal", goal, "--offline"]
        if profile:
            argv += ["--profile", profile]

    else:
        raise ValueError(f"不认识的任务: {task}")

    return jid, argv, outdir


# ---------------------------------------------------------------- 环境状态


def state() -> dict:
    from .. import __version__
    from .. import config as cfg_mod
    from .. import convert as convert_mod
    from .. import llm as llm_mod
    from .. import model as model_mod
    from .. import render as render_mod

    cfg = cfg_mod.load() or {}
    lcfg = llm_mod.LLMConfig.resolve()
    try:
        java_ok, java_msg = render_mod._java_ok()
    except Exception:                               # noqa: BLE001
        java_ok, java_msg = False, "未检测"
    try:
        specs = [{"id": s.id, "title": s.title, "keywords": s.keywords[:6]}
                 for s in model_mod.load_library()]
    except Exception:                               # noqa: BLE001
        specs = []
    return {
        "version": __version__,
        "python": sys.version.split()[0],
        "root": str(ROOT),
        "java": {"ok": bool(java_ok), "msg": java_msg},
        "formats": {k: v for k, v in convert_mod.backends().items() if k in
                    ("html", "md", "txt", "pdf", "png")},
        "llm": {"ok": bool(lcfg.available()), "desc": lcfg.describe()},
        "meta": {k: cfg.get(k, "") for k in ("name", "sid", "grade", "klass", "teacher", "course")},
        "profiles": model_mod.profiles(),
        "specs": specs,
    }


# ---------------------------------------------------------------- HTTP


class Handler(BaseHTTPRequestHandler):
    server_version = "lrg-web/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a) -> None:              # 静音，别刷屏
        pass

    # -- helpers
    def _json(self, obj, code: int = 200) -> None:
        blob = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(blob)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(blob)

    def _bytes(self, blob: bytes, ctype: str, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(blob)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(blob)

    def _file(self, path: Path, download: bool) -> None:
        if not path.exists() or not path.is_file():
            return self._json({"error": "文件不存在"}, 404)
        ctype = {
            ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8", ".json": "application/json",
            ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
            ".md": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        }.get(path.suffix.lower(), "application/octet-stream")
        disp = "attachment" if download else "inline"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition",
                         f"{disp}; filename*=UTF-8''{quote(path.name)}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    # -- routes
    def do_GET(self) -> None:                       # noqa: N802
        url = urlparse(self.path)
        path, qs = unquote(url.path), parse_qs(url.query)
        try:
            if path in ("/", "/index.html"):
                return self._file(STATIC / "index.html", False)
            if path.startswith("/static/"):
                rel = path[len("/static/"):]
                if ".." in rel:
                    return self._json({"error": "非法路径"}, 400)
                return self._file(STATIC / rel, False)
            if path == "/api/state":
                return self._json(state())
            if path == "/api/jobs":
                return self._json({"jobs": JOBS.recent()})
            if path.startswith("/api/job/"):
                job = JOBS.get(path.split("/")[3])
                if not job:
                    return self._json({"error": "作业不存在"}, 404)
                after = int((qs.get("after") or ["0"])[0])
                payload = job_public(job)
                payload["lines"] = job.lines[after:]
                payload["cursor"] = len(job.lines)
                return self._json(payload)
            if path.startswith("/api/file/"):
                parts = path.split("/")
                job = JOBS.get(parts[3]) if len(parts) > 4 else None
                if not job or not job.outdir:
                    return self._json({"error": "作业不存在"}, 404)
                rel = "/".join(parts[4:])
                target = (job.outdir / rel).resolve()
                if not str(target).startswith(str(job.outdir.resolve())):
                    return self._json({"error": "非法路径"}, 400)
                return self._file(target, bool(qs.get("dl")))
            if path == "/favicon.ico":
                return self._bytes(b"", "image/x-icon")
            return self._json({"error": "没有这个接口"}, 404)
        except Exception as e:                      # noqa: BLE001
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    def do_POST(self) -> None:                      # noqa: N802
        url = urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b"{}"
            req = json.loads(raw.decode("utf-8") or "{}")
        except Exception as e:                      # noqa: BLE001
            return self._json({"error": f"请求体不是合法 JSON: {e}"}, 400)

        try:
            if url.path == "/api/run":
                jid, argv, outdir = build_job(req)
                job = submit(req.get("task") or "gen", argv, outdir, jid)
                return self._json({"job": job_public(job)})
            if url.path == "/api/meta":
                from .. import config as cfg_mod
                base = cfg_mod.load(raw=True) or {}
                base.update({k: v for k, v in (req.get("meta") or {}).items() if v})
                p = cfg_mod.save(base, ROOT / cfg_mod.LOCAL_NAME)
                return self._json({"ok": True, "path": str(p)})
            return self._json({"error": "没有这个接口"}, 404)
        except ValueError as e:
            return self._json({"error": str(e)}, 400)
        except Exception as e:                      # noqa: BLE001
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> int:
    JOBS_ROOT.mkdir(parents=True, exist_ok=True)
    if not (STATIC / "index.html").exists():
        print(f"静态页面缺失: {STATIC}")
        return 2
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}/"
    print(f"实验报告工作台已启动: {url}")
    print("  Ctrl+C 停止。产物都在 out/_web/<作业id>/out/ 里。")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        httpd.server_close()
    return 0
