# 覆盖 pyinstaller-hooks-contrib 里的同名 hook。
# 默认那份会把 pymupdf 整包 collect_all：OCR 模型 layout/（约 50MB）、开发头文件
# mupdf-devel/（约 7MB）、以及 onnxruntime（38MB）全被打进包，出报告根本用不到。
# 这里只留运行时真要的：*.py + _mupdf.pyd + mupdfcpp64.dll。

from pathlib import Path

import pymupdf

_pm = Path(pymupdf.__file__).parent

datas = [(str(x), "pymupdf") for x in _pm.glob("*.py")]
binaries = [(str(_pm / d), "pymupdf") for d in ("mupdfcpp64.dll", "_mupdf.pyd")
            if (_pm / d).exists()]
hiddenimports = []
excludedimports = ["pymupdf.layout", "pymupdf.ocr", "onnxruntime"]
