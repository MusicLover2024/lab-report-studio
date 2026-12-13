"""PyInstaller 入口：打包成 exe 时从这里进来（不是把 gui.py 当脚本，否则相对导入会散）。

    python packaging/entry.py            等价于 lrg app
    python packaging/entry.py --cli ...  等价于 lrg ...
"""

from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    # 冻结后 sys.frozen 为 True；日志与产物默认落在 exe 旁边的 out/，用户找得到
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).parent
        sys.path.insert(0, str(base))

    # 输出被重定向（管道/文件）时统一按 UTF-8 写，脚本里好抓；直接开控制台则保持系统编码
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass

    args = sys.argv[1:]
    from lrg.cli import main as cli_main

    if args and args[0] == "--cli":
        return cli_main(args[1:])
    return cli_main(["app"] + ([] if args else []))


if __name__ == "__main__":
    sys.exit(main())
