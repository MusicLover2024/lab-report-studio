"""把 Logisim 的 .circ 自动渲染成可直接插进报告的 PNG。

三层结构
--------
1. Java 端 ``java/RenderCircuit.java``：调用 Logisim 本体的绘制代码，逐个电路出图；
2. Java 端 ``java/MemPrefsFactory.java``：Logisim 静态初始化要写 Windows 注册表，
   沙箱/受限账户下会抛 SecurityException，这里用内存版 Preferences 顶掉；
3. Python 端：编译、调用、白边/空白带裁剪、限宽 —— 让公式图干净地进 Word。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent      # logisim-report-gen/
JAVA_SRC = Path(__file__).resolve().parent / "java"   # 随包分发，pip 装上也能出图
JAVA_CLASSES = JAVA_SRC / "classes"
_REPO_CLASSES = ROOT.parent / "logisim_classes"     # 解压出来的 Logisim 本体
_CACHE_CLASSES = Path.home() / ".lrg" / "logisim_classes"

JAVA_SRC_FILES = ["RenderCircuit.java", "MemPrefsFactory.java"]

_LOGISIM_DIR: Path | None = None


def set_logisim(path: str | Path) -> Path:
    """指定 logisim.jar 或已解压目录；jar 会解压到用户缓存目录（只做一次）。"""
    global _LOGISIM_DIR
    p = Path(path).expanduser()
    if p.is_dir():
        _LOGISIM_DIR = p
        return p
    if not p.exists():
        raise FileNotFoundError(f"找不到 Logisim: {p}")
    stamp = _CACHE_CLASSES / ".jar-stamp"
    try:
        fresh = stamp.read_text(encoding="utf-8").strip() == f"{p.resolve()}|{p.stat().st_mtime_ns}"
    except OSError:
        fresh = False
    if not fresh:
        shutil.rmtree(_CACHE_CLASSES, ignore_errors=True)
        _CACHE_CLASSES.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(p) as zf:
            zf.extractall(_CACHE_CLASSES)
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(f"{p.resolve()}|{p.stat().st_mtime_ns}", encoding="utf-8")
    _LOGISIM_DIR = _CACHE_CLASSES
    return _LOGISIM_DIR


def logisim_classes() -> Path:
    """查找顺序：set_logisim() → $LRG_LOGISIM_CLASSES → $LRG_LOGISIM_JAR → 仓库同级目录。"""
    if _LOGISIM_DIR is not None:
        return _LOGISIM_DIR
    env_dir = os.environ.get("LRG_LOGISIM_CLASSES")
    if env_dir:
        return Path(env_dir).expanduser()
    env_jar = os.environ.get("LRG_LOGISIM_JAR")
    if env_jar:
        return set_logisim(env_jar)
    return _REPO_CLASSES


# ------------------------------------------------------------------ 编译
def _java_ok() -> tuple[bool, str]:
    for exe in ("java", "javac"):
        if shutil.which(exe) is None:
            return False, f"PATH 里找不到 {exe}"
    try:
        out = subprocess.run(
            ["java", "-version"], capture_output=True, text=True, timeout=30
        )
        return True, (out.stderr or out.stdout).strip().splitlines()[0]
    except Exception as e:      # noqa: BLE001
        return False, str(e)


def ensure_classes(verbose: bool = True) -> Path:
    """有源码改动或未编译时编译 Java 工具类，返回 class 目录。"""
    classes_dir = logisim_classes()
    if not classes_dir.exists():
        raise RuntimeError(
            f"找不到 Logisim 类目录: {classes_dir}\n"
            "请把 logisim.jar 解压（或把 jar 重命名为 logisim_classes 目录）后重试。"
        )
    ok, info = _java_ok()
    if not ok:
        raise RuntimeError(f"Java 环境不可用: {info}")

    JAVA_CLASSES.mkdir(parents=True, exist_ok=True)
    targets = [JAVA_SRC / f for f in JAVA_SRC_FILES]
    stale = [
        t for t in targets
        if not (JAVA_CLASSES / (t.stem + ".class")).exists()
        or (JAVA_CLASSES / (t.stem + ".class")).stat().st_mtime < t.stat().st_mtime
    ]
    if stale:
        if verbose:
            print(f"[render] 编译 {', '.join(t.name for t in stale)} ...")
        cmd = [
            "javac", "-encoding", "UTF-8",
            "-cp", str(classes_dir),
            "-d", str(JAVA_CLASSES),
            *[str(t) for t in targets],
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        if r.returncode != 0:
            raise RuntimeError("Java 编译失败:\n" + (r.stderr or r.stdout))
    return JAVA_CLASSES


# ------------------------------------------------------------------ 渲染
def _sanitize(circ: Path) -> Path:
    """去掉 <appear>…</appear>（Logisim-Evolution 的 SVG 图标定义）。

    经典 Logisim 2.7.x 不认识 <path>/<circ-port>/<circ-anchor>，读到就在命令行里
    弹窗卡死（已由 QuietLoader 转成异常）。而 <appear> 只影响「子电路当元件时的
    图标」，不影响电路本身的绘制，所以直接剥掉是安全的。
    """
    import re

    text = circ.read_text(encoding="utf-8", errors="replace")
    cleaned = re.sub(r"[ \t]*<appear>.*?</appear>\s*", "", text, flags=re.S)
    if cleaned == text:
        return circ
    tmp = Path(tempfile.mkdtemp(prefix="lrg-")) / circ.name
    tmp.write_text(cleaned, encoding="utf-8")
    # 同目录下被引用的外部库（file#xxx.circ）要一起带过去
    for lib in set(re.findall(r'desc="file#([^"]+)"', text)):
        src = circ.parent / lib
        if src.exists():
            shutil.copy2(src, tmp.parent / lib)
    return tmp


def render_circ(
    circ: str | Path,
    outdir: str | Path,
    scale: int = 4,
    names: list[str] | None = None,
    verbose: bool = True,
) -> list[dict]:
    """渲染 .circ 中的电路，返回 [{'name','path','bytes'}]。

    names 为空则渲染主电路 + 所有非子电路的主图形。
    """
    circ = Path(circ).resolve()
    if not circ.exists():
        raise FileNotFoundError(f"电路文件不存在: {circ}")
    outdir = Path(outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    classes = ensure_classes(verbose=verbose)

    cp = os.pathsep.join([str(classes), str(logisim_classes())])

    def run(target: Path):
        cmd = [
            "java",
            "-Dfile.encoding=UTF-8",
            "-Djava.util.prefs.PreferencesFactory=MemPrefsFactory",
            "-cp", cp,
            "RenderCircuit",
            str(target), str(outdir), str(scale),
            ",".join(names) if names else "",
        ]
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=300)

    if verbose:
        print(f"[render] {circ.name} -> {outdir}")
    r = run(circ)

    # 老版 Logisim 读不了 Evolution 的 <appear>：剥掉再试一次
    if "LOAD_ERROR" in (r.stdout or "") and "Appearance" in (r.stdout or ""):
        if verbose:
            print("[render] 检测到 Logisim-Evolution 的 SVG 图标定义，剥掉 <appear> 重试")
        r = run(_sanitize(circ))

    results: list[dict] = []
    for line in (r.stdout or "").splitlines():
        parts = line.split("\t")
        if parts[0] == "OK" and len(parts) >= 3:
            results.append({
                "name": parts[1],
                "path": Path(parts[2]),
                "bytes": int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0,
            })
        elif parts[0] in ("FAIL", "MISS", "ERROR"):
            print(f"[render] {line}")
    if not results:
        tail = (r.stderr or r.stdout or "")[-1500:]
        raise RuntimeError(f"渲染没有产出图片。引擎输出:\n{tail}")

    for item in results:
        clean_png(item["path"])
    return results


# ------------------------------------------------------------------ 图像清洁
def _pil():
    try:
        from PIL import Image        # noqa: PLC0415
        return Image
    except ImportError as e:         # pragma: no cover
        raise RuntimeError("需要 Pillow：pip install pillow") from e


def _ink_runs(profile, thresh: int = 254) -> list[tuple[int, int]]:
    """把「每行/每列的平均亮度」序列切成有墨区间 [(start, end), ...]。"""
    runs: list[tuple[int, int]] = []
    start = None
    for i, v in enumerate(profile):
        ink = v < thresh
        if ink and start is None:
            start = i
        elif not ink and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(profile)))
    return runs


def clean_png(
    path: str | Path,
    pad: int = 12,
    gap: int = 18,
    max_width: int = 3600,
) -> Path:
    """裁白边 → 压掉整行空白带 → 补边 → 超宽等比缩小。

    Logisim 画布上元件常常摆得很散，直接截屏会留下大片空白。
    这里用「整行全白则整行压缩」的方式，在不切割任何导线的前提下把图压紧：
    一个像素都没有的带，本来就不可能包含电路内容。
    """
    Image = _pil()
    path = Path(path)
    im = Image.open(path).convert("RGB")
    w, h = im.size
    gray = im.convert("L")

    # 行/列的平均亮度（PIL 的 BOX 重采样在 C 里跑，比逐像素快两个数量级）
    row_prof = list(gray.resize((1, h), Image.BOX).getdata())
    col_prof = list(gray.resize((w, 1), Image.BOX).getdata())

    x_runs = _ink_runs(col_prof)
    y_runs = _ink_runs(row_prof)
    if not x_runs or not y_runs:
        return path                                   # 全白，原样返回

    x0 = max(0, x_runs[0][0])
    x1 = min(w, x_runs[-1][1])
    base = im.crop((x0, 0, x1, h))

    bands = [base.crop((0, a, x1 - x0, b)) for a, b in y_runs]
    inner = gap
    total_h = sum(b.height for b in bands) + inner * (len(bands) - 1)
    new = Image.new("RGB", (x1 - x0, total_h), (255, 255, 255))
    y = 0
    for b in bands:
        new.paste(b, (0, y))
        y += b.height + inner

    nw, nh = new.size
    canvas = Image.new("RGB", (nw + 2 * pad, nh + 2 * pad), (255, 255, 255))
    canvas.paste(new, (pad, pad))

    if canvas.width > max_width:
        ratio = max_width / canvas.width
        canvas = canvas.resize(
            (max_width, max(1, int(canvas.height * ratio))), Image.LANCZOS
        )

    canvas.save(path, "PNG", optimize=True)
    return path


def list_circuits(circ: str | Path) -> list[str]:
    """只读地列出 .circ 里所有电路名（用于报错提示与 audit）。"""
    import re
    text = Path(circ).read_text(encoding="utf-8", errors="replace")
    return re.findall(r'<circuit\s+name="([^"]+)"', text)


def main(argv: list[str] | None = None) -> int:
    """调试用入口：python -m lrg.render FILE.circ OUTDIR"""
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        print("用法: python -m lrg.render <file.circ> <outdir> [scale] [名字1,名字2]")
        return 2
    circ, outdir = argv[0], argv[1]
    scale = int(argv[2]) if len(argv) > 2 else 4
    names = argv[3].split(",") if len(argv) > 3 else None
    for item in render_circ(circ, outdir, scale, names):
        print(f"  {item['name']}  ->  {item['path']}  ({item['bytes'] // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
