"""Web 工作台的回归测试：真起一个 HTTP 服务、真跑一条 `lrg gen --offline`。

只测「线接对了没有」：静态页面能不能出来、作业能不能跑完、产物能不能下载、
坏请求会不会被挡住、路径穿越会不会被拦。前端 JS 的交互留给浏览器，不在这里测。
"""

from __future__ import annotations

import base64
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from lrg.web import server as web


@pytest.fixture()
def live(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "JOBS_ROOT", tmp_path / "jobs")
    (tmp_path / "jobs").mkdir(parents=True, exist_ok=True)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def get(url: str, timeout: float = 20) -> tuple[int, bytes, str]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers.get("Content-Type", "")


def post(url: str, body: dict, timeout: float = 30) -> tuple[int, dict]:
    req = urllib.request.Request(url, json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def wait_job(base: str, jid: str, timeout: float = 240) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, blob, _ = get(f"{base}/api/job/{jid}?after=0")
        job = json.loads(blob)
        if job["status"] in ("done", "error"):
            return job
        time.sleep(0.4)
    raise AssertionError("作业超时未结束")


def test_index_and_state(live):
    code, blob, ctype = get(live + "/")
    assert code == 200 and b"<title>" in blob
    assert ctype.startswith("text/html")

    code, blob, _ = get(live + "/api/state")
    st = json.loads(blob)
    assert code == 200
    assert st["version"]
    assert "digital" in st["profiles"]
    assert {"html", "md", "txt"} <= set(st["formats"])


def test_static_files_served(live):
    for name, needle in (("style.css", b"--accent"), ("app.js", b"/api/run")):
        code, blob, _ = get(f"{live}/static/{name}")
        assert code == 200 and needle in blob


def test_path_traversal_blocked(live):
    code, body, _ = get(live + "/static/../../pyproject.toml")
    assert code == 400                       # 请求里带 .. 直接拒，不落盘也不报文件不存在
    assert "error" in json.loads(body)


def test_missing_api_is_404(live):
    code, blob, _ = get(live + "/api/nope")
    assert code == 404
    assert "error" in json.loads(blob)


def test_blank_goal_rejected(live):
    code, body = post(live + "/api/run", {"task": "gen", "goal": "   "})
    assert code == 400
    assert "实验目标" in body["error"]


def test_bad_upload_extension_rejected(live):
    code, body = post(live + "/api/run", {
        "task": "audit",
        "files": [{"field": "docx", "name": "evil.exe",
                   "data": base64.b64encode(b"MZ").decode()}],
    })
    assert code == 400
    assert "扩展名" in body["error"]


def test_unknown_task_rejected(live):
    code, body = post(live + "/api/run", {"task": "rm -rf /"})
    assert code == 400
    assert "不认识的任务" in body["error"]


def test_gen_offline_end_to_end(live):
    code, body = post(live + "/api/run", {
        "task": "gen", "goal": "同步模 5 计数器与 11011 序列发生器",
        "profile": "digital", "formats": ["md", "txt"], "audit": True,
        "offline": True, "out_name": "web 测试.docx",
    })
    assert code == 200, body
    job = wait_job(live, body["job"]["id"])
    assert job["status"] == "done", job["lines"][-8:]
    names = [f["name"] for f in job["files"]]
    assert "web 测试.docx" in names
    assert any(n.endswith(".md") for n in names)
    assert any(n.endswith(".txt") for n in names)

    docx = next(f for f in job["files"] if f["kind"] == "docx")
    code, blob, ctype = get(live + docx["url"])
    assert code == 200
    assert blob[:2] == b"PK"                    # 真 docx（zip），不是错误页
    assert "wordprocessingml" in ctype
    assert any("已生成" in line or "参考得分" in line for line in job["lines"])


def test_convert_job_reports_formats(live, tmp_path):
    from docx import Document

    src = tmp_path / "简易.docx"
    d = Document()
    d.add_paragraph("只有一段字的测试文档。")
    d.save(src)

    code, body = post(live + "/api/run", {
        "task": "convert", "formats": ["md", "txt"],
        "files": [{"field": "docx", "name": src.name,
                   "data": base64.b64encode(src.read_bytes()).decode()}],
    })
    assert code == 200, body
    job = wait_job(live, body["job"]["id"])
    assert job["status"] == "done", job["lines"][-8:]
    kinds = {f["kind"] for f in job["files"]}
    assert {"md", "txt"} <= kinds
    assert "png" not in kinds                   # 抽出来的图片不该占结果位


def test_job_404(live):
    code, blob, _ = get(live + "/api/job/deadbeef?after=0")
    assert code == 404
    assert "error" in json.loads(blob)
