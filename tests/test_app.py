"""桌面应用的「表单 → 命令行」与作业层。

界面本身不测（开窗口的测试在 CI 上只会更脆），但**填的是什么、跑的是什么**必须咬死：
学生看到「生成报告」按下去，实际执行的命令就是这两个函数拼出来的。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lrg import jobs as J  # noqa: E402

HAS_TK = importlib.util.find_spec("tkinter") is not None


def test_gen_minimal_argv():
    if not HAS_TK:
        pytest.skip("没有 tkinter")
    from lrg import gui

    out = Path("/tmp/out")
    argv = gui.build_argv("gen", {"goal": "同步模5计数器"}, out)
    assert argv[0] == "gen"
    assert argv[argv.index("--goal") + 1] == "同步模5计数器"
    assert argv[-2] == "-o" and argv[-1].endswith("报告.docx")


def test_gen_full_argv_carries_every_option():
    if not HAS_TK:
        pytest.skip("没有 tkinter")
    from lrg import gui

    argv = gui.build_argv("gen", {
        "goal": "测放大倍数", "profile": "science", "circ": "a.circ",
        "template": "t.docx", "formats": ["pdf", "md", "png"], "audit": True,
        "offline": True, "filename": "放大倍数.docx", "name": "张三", "sid": "2026",
    }, Path("/o"))
    joined = " ".join(argv)
    assert "--profile science" in joined
    assert "--circ a.circ" in joined
    assert "--template t.docx" in joined
    assert "--to pdf,md,png" in joined          # 顺序按界面里的固定顺序
    assert "--audit" in argv and "--offline" in argv
    assert "--name 张三" in joined and "--sid 2026" in joined
    assert argv[-1].endswith("放大倍数.docx")


def test_gen_requires_a_goal():
    if not HAS_TK:
        pytest.skip("没有 tkinter")
    from lrg import gui

    with pytest.raises(ValueError, match="目标"):
        gui.build_argv("gen", {"goal": "", "template": ""}, Path("/o"))


def test_other_tasks_require_a_docx():
    if not HAS_TK:
        pytest.skip("没有 tkinter")
    from lrg import gui

    for task in ("audit", "polish", "template", "convert"):
        with pytest.raises(ValueError, match="选文件"):
            gui.build_argv(task, {"docx": ""}, Path("/o"))


def test_audit_and_convert_argv():
    if not HAS_TK:
        pytest.skip("没有 tkinter")
    from lrg import gui

    out = Path("/out")
    audit = gui.build_argv("audit", {"docx": "a.docx", "profile": "digital"}, out)
    assert audit[:2] == ["audit", "a.docx"]
    assert out / "体检报告.md" == Path(audit[audit.index("--md") + 1])

    conv = gui.build_argv("convert", {"docx": "a.docx", "formats": []}, out)
    assert conv[0] == "convert" and "--to pdf" in " ".join(conv)   # 不选就默认 PDF


def test_polish_names_output_after_input():
    if not HAS_TK:
        pytest.skip("没有 tkinter")
    from lrg import gui

    argv = gui.build_argv("polish", {"docx": "/x/实验一.docx", "offline": True}, Path("/o"))
    assert argv[-1].endswith("实验一_润色.docx")
    assert "--offline" in argv


def test_files_of_hides_converter_intermediates(tmp_path):
    (tmp_path / "报告.docx").write_bytes(b"x")
    (tmp_path / "报告.pdf").write_bytes(b"x")
    (tmp_path / "img01.png").write_bytes(b"x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "img02.png").write_bytes(b"x")   # 转 PDF 时可能落在子目录里
    (tmp_path / ".hidden.md").write_text("x", encoding="utf-8")
    job = J.Job(id="t", task="gen", argv=[], outdir=tmp_path)
    names = [f["name"] for f in J.files_of(job)]
    assert names == ["报告.docx", "报告.pdf"]
    assert J.path_of(job, J.files_of(job)[0]).exists()


def test_job_runner_captures_stdout_and_exit_code(tmp_path):
    job = J.start_job("list", ["list"], tmp_path)
    J.wait_job(job, timeout=120)
    assert job.status == "done", job.lines[-3:]
    assert job.exit_code == 0
    assert any("实验" in line for line in job.lines)
    assert job.cmd_text.startswith("lrg list")


def test_job_runner_reports_failure(tmp_path):
    job = J.start_job("list", ["definitely-not-a-command"], tmp_path)
    J.wait_job(job, timeout=120)
    assert job.status == "error"
    assert job.exit_code not in (0, None)
