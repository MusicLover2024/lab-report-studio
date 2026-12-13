# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 规格文件：`pyinstaller packaging/lrg.spec` 产出 dist/LabReportStudio/。

要点
----
* 数据文件按「包内相对路径」塞进 `lrg/` 下，`lrg/data/*.json`、`lrg/assets/templates/*.docx`
  这些运行时要读的东西才找得到。
* PyMuPDF / mammoth 是惰性导入（只有导出 PDF 时才 import），PyInstaller 静态扫描看不到，
  必须用 collect_all 主动收；收了才敢在界面上写「一键导出 PDF」。
* 产物是 onedir（不是 onefile）：启动快、杀软误报少，也方便 Install.ps1 直接覆盖升级。
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).parent

datas = []
for pattern in (
    "lrg/data/*.json",
    "lrg/assets/templates/*.docx",
    "lrg/java/*.java",
    "lrg/web/static/*",
):
    for f in ROOT.glob(pattern):
        datas.append((str(f), str(f.parent.relative_to(ROOT))))

# 内置兜底模板（A3 表格版）
for f in ROOT.glob("assets/*.docx"):
    if "模版" in f.name:      # 学校下发的那份不进仓库，也不进 exe
        continue
    datas.append((str(f), "assets"))

binaries = []
hiddenimports = [
    "tkinter", "tkinter.ttk", "tkinter.filedialog", "tkinter.messagebox", "tkinter.font",
    "email.mime.text", "http.cookiejar",
]
# 只收真正用到的那部分：PyMuPDF 新版本会把 OCR 模型（layout/ 约 50MB）、开发头文件
# （mupdf-devel/ 约 7MB）和 onnxruntime（38MB）一起带进来，出报告根本用不到。
# PyInstaller 自带的 hook 会无条件全收，所以这里不用 collect_all，显式列最小集合。
from importlib.util import find_spec

for mod in ("mammoth",):
    try:
        d, b, h = collect_all(mod)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h

_pm = find_spec("pymupdf")
if _pm is not None and _pm.origin:
    pm_dir = Path(_pm.origin).parent
    datas += [(str(x), "pymupdf") for x in pm_dir.glob("*.py")]
    for dll in ("mupdfcpp64.dll", "_mupdf.pyd"):
        f = pm_dir / dll
        if f.exists():
            binaries.append((str(f), "pymupdf"))
    hiddenimports += ["pymupdf", "pymupdf.utils", "pymupdf.mupdf", "pymupdf.mupdf_fitz"]

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[str(ROOT / "packaging" / "hooks")],
    runtime_hooks=[],
    excludes=["pytest", "numpy", "pandas", "matplotlib", "PyQt5", "PySide6",
              "onnxruntime", "pymupdf.layout", "pymupdf.ocr", "scipy", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LabReportStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,               # 双击不弹黑框
    icon=str(ROOT / "packaging" / "app.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="LabReportStudio",
)
