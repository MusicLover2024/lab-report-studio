"""桌面应用：一个 Tkinter 窗口，把命令行那套原样包起来。

为什么是 Tkinter 而不是 Electron / pywebview：

* **零依赖**。项目对外的承诺是「只依赖 python-docx」，Tkinter 是 CPython 自带的，
  机房里没网、没管理员权限、装不了 WebView2 也能双击就跑。
* **它就是「应用」**。有自己的窗口、菜单、任务栏图标；不需要起服务、不需要记端口、
  不会在浏览器里开一堆页签。命令行和 `lrg web` 仍然在，只是不再是首选入口。

界面分三块：左边选做什么，中间填这张表，下面看日志和产物。
"""

from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import uuid
import webbrowser
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from . import __version__
from . import update as update_mod
from .config import FIELDS, load, save
from .jobs import OUTROOT, cancel_job, files_of, path_of, start_job

APP_TITLE = "实验报告工作台"

# 调色板：偏冷的浅灰底 + 一个主色，避免默认 Tk 的 3D 灰
BG = "#f4f6fb"
CARD = "#ffffff"
SOFT = "#f7f9fd"
INK = "#111827"
MUTED = "#6b7a90"
LINE = "#e2e8f3"
ACCENT = "#2f6fed"
ACCENT_DARK = "#1f52c9"
ACCENT_SOFT = "#e8efff"
ACCENT_SOFT2 = "#dbe6ff"
OK = "#15803d"
OK_LT = "#4ade80"
WARN = "#b45309"
WARN_LT = "#fbbf24"
ERR = "#b91c1c"
HEAD = "#0b1220"

TASKS = [
    ("gen", "出报告", "一句话目标 → 整份报告"),
    ("audit", "体检", "给自己的稿子打分"),
    ("polish", "润色", "逐节改写，格式不动"),
    ("template", "模板分析", "看懂老师的表格"),
    ("convert", "转格式", "docx ↔ PDF/MD/HTML/TXT/PNG"),
    ("settings", "设置", "封面信息与模型"),
]

FORMATS = [("pdf", "PDF"), ("md", "Markdown"), ("html", "HTML"), ("txt", "纯文本"), ("png", "PNG")]

TASK_KEYS = {k for k, _l, _h in TASKS}

COVER = [
    ("name", "姓名"), ("sid", "学号"), ("grade", "年级"), ("klass", "班级"),
    ("teacher", "指导教师"), ("course", "课程名"), ("date", "日期"), ("school_title", "抬头"),
]


# ---------------------------------------------------------------- 表单 → 命令行
#
# 这一层故意不碰 Tk 控件：传进来的是普通 dict，出去的是 argv。
# 于是「界面填的东西到底会跑成哪条命令」可以单独测，不用建窗口。


def _clean(v: dict) -> dict:
    return {k: (str(x).strip() if isinstance(x, str) else x) for k, x in (v or {}).items()}


def argv_gen(v: dict, outdir: Path) -> list[str]:
    v = _clean(v)
    a = ["gen"]
    if v.get("goal"):
        a += ["--goal", v["goal"]]
    if v.get("title"):
        a += ["--title", v["title"]]
    if v.get("profile"):
        a += ["--profile", v["profile"]]
    if v.get("profile_file"):
        a += ["--profile-file", v["profile_file"]]
    if v.get("template"):
        a += ["--template", v["template"]]
    if v.get("circ"):
        a += ["--circ", v["circ"]]
    fmts = [f for f, _ in FORMATS if f in (v.get("formats") or [])]
    if fmts:
        a += ["--to", ",".join(fmts)]
    if v.get("audit"):
        a.append("--audit")
    if v.get("offline"):
        a.append("--offline")
    for k, _label in COVER:
        if v.get(k):
            a += [f"--{k.replace('_', '-')}", str(v[k])]
    a += ["-o", str(outdir / (v.get("filename") or "报告.docx"))]
    return a


def argv_audit(v: dict, outdir: Path) -> list[str]:
    v = _clean(v)
    a = ["audit", v["docx"]]
    if v.get("profile"):
        a += ["--profile", v["profile"]]
    if v.get("profile_file"):
        a += ["--profile-file", v["profile_file"]]
    if v.get("circ"):
        a += ["--circ", v["circ"]]
    a += ["--md", str(outdir / "体检报告.md")]
    return a


def argv_polish(v: dict, outdir: Path) -> list[str]:
    v = _clean(v)
    a = ["polish", "--docx", v["docx"]]
    if v.get("profile"):
        a += ["--profile", v["profile"]]
    if v.get("offline"):
        a.append("--offline")
    if v.get("force"):
        a.append("--force")
    fmts = [f for f, _ in FORMATS if f in (v.get("formats") or [])]
    if fmts:
        a += ["--to", ",".join(fmts)]
    stem = Path(v["docx"]).stem
    a += ["-o", str(outdir / f"{stem}_润色.docx")]
    return a


def argv_template(v: dict, outdir: Path) -> list[str]:
    v = _clean(v)
    a = ["template", "analyze", v["docx"]]
    if v.get("profile"):
        a += ["--profile", v["profile"]]
    if v.get("profile_file"):
        a += ["--profile-file", v["profile_file"]]
    return a


def argv_convert(v: dict, outdir: Path) -> list[str]:
    v = _clean(v)
    fmts = [f for f, _ in FORMATS if f in (v.get("formats") or [])] or ["pdf"]
    return ["convert", v["docx"], "--to", ",".join(fmts), "-o", str(outdir)]


BUILDERS = {
    "gen": argv_gen,
    "audit": argv_audit,
    "polish": argv_polish,
    "template": argv_template,
    "convert": argv_convert,
}


def build_argv(task: str, values: dict, outdir: Path) -> list[str]:
    if task not in BUILDERS:
        raise ValueError(f"没有这个任务: {task}")
    if task != "gen" and not values.get("docx"):
        raise ValueError("还没选文件")
    if task == "gen" and not (values.get("goal") or values.get("template")
                              or values.get("title")):
        raise ValueError("先写一句实验目标，或选一个模板")
    return BUILDERS[task](values, path_or(outdir))


def path_or(p) -> Path:
    return p if isinstance(p, Path) else Path(p)


SCORE_RE = re.compile(r"参考得分\s*(\d+)\s*/\s*100")
COUNT_RE = re.compile(r"总字数\s*(\d+)")
IMG_RE = re.compile(r"图片\s*(\d+)")


# ---------------------------------------------------------------- 控件


class FileField(ttk.Frame):
    """一行「路径 + 选择 + 清除」。"""

    def __init__(self, master: tk.Misc, hint: str, patterns: list[tuple[str, str]]):
        super().__init__(master, style="Card.TFrame")
        self.patterns = patterns
        self.var = tk.StringVar()
        top = ttk.Frame(self, style="Card.TFrame")
        top.pack(fill="x")
        self.entry = ttk.Entry(top, textvariable=self.var)
        self.entry.pack(side="left", fill="x", expand=True)
        ttk.Button(top, text="选择…", style="Ghost.TButton", width=7,
                   command=self.pick).pack(side="left", padx=(6, 0))
        ttk.Button(top, text="清除", style="Ghost.TButton", width=5,
                   command=lambda: self.var.set("")).pack(side="left", padx=(4, 0))
        ttk.Label(self, text=hint, style="Hint.TLabel").pack(anchor="w", pady=(2, 0))

    def pick(self) -> None:
        path = filedialog.askopenfilename(title="选文件", filetypes=self.patterns)
        if path:
            self.var.set(path)

    def get(self) -> str:
        return self.var.get().strip()


class Scroller(ttk.Frame):
    """纵向可滚的区域：表单高度不固定，窗口一小就必须能滚，否则控件被裁掉。"""

    def __init__(self, master: tk.Misc):
        super().__init__(master, style="Card.TFrame")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, bg=CARD, highlightthickness=0, height=424)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.bar.grid(row=0, column=1, sticky="ns")
        self._bar_on = True
        self.inner = ttk.Frame(self.canvas, style="Card.TFrame")
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._sync)
        self.canvas.bind("<Configure>", self._wide)
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _sync(self, _e=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        need = self.inner.winfo_reqheight()
        have = self.canvas.winfo_height()
        want = need > have + 2 if have > 1 else False
        if want != self._bar_on:
            self._bar_on = want
            if want:
                self.bar.grid(row=0, column=1, sticky="ns")
            else:
                self.bar.grid_remove()

    def _wide(self, e) -> None:
        self.canvas.itemconfigure(self._win, width=e.width)
        self._sync()

    def _wheel(self, e) -> None:
        self.canvas.yview_scroll(int(-e.delta / 120), "units")


class ScoreCard(ttk.Frame):
    """右上角那个环形分：没结果时是灰的，出分才上色。"""

    def __init__(self, master: tk.Misc):
        super().__init__(master, style="Card.TFrame")
        ui = tkfont.nametofont("TkDefaultFont").actual("family")
        self.canvas = tk.Canvas(self, width=92, height=92, bg=CARD,
                                highlightthickness=0)
        self.canvas.pack()
        self.value = self.canvas.create_text(46, 40, text="—", fill=MUTED,
                                             font=(ui, 20, "bold"))
        self.sub = self.canvas.create_text(46, 62, text="未体检", fill=MUTED,
                                           font=(ui, 8))
        self.detail = ttk.Label(self, text="", style="Hint.TLabel", wraplength=200,
                                justify="left")
        self.detail.pack(pady=(6, 0))
        self.ring = None
        self.set(None, "生成时会自动体检，得分出现在这里")

    def set(self, score: int | None, detail: str = "") -> None:
        self.canvas.delete("ring")
        if score is None:
            self.canvas.itemconfigure(self.value, text="—", fill=MUTED)
            self.canvas.itemconfigure(self.sub, text="未体检", fill=MUTED)
            self.canvas.create_oval(8, 8, 84, 84, outline=LINE, width=3,
                                    dash=(2, 5), tags="ring")
            self.detail.configure(text=detail or "生成时会自动体检，得分出现在这里")
            return
        color = OK if score >= 85 else (WARN if score >= 70 else ERR)
        self.canvas.create_oval(8, 8, 84, 84, outline=LINE, width=9, tags="ring")
        self.canvas.create_arc(8, 8, 84, 84, start=90, extent=-3.6 * score,
                               style="arc", outline=color, width=9, tags="ring")
        self.canvas.itemconfigure(self.value, text=str(score), fill=color)
        self.canvas.itemconfigure(self.sub, text="/ 100", fill=MUTED)
        self.detail.configure(text=detail)


class App(tk.Tk):
    def __init__(self, task: str = "gen", meta: dict | None = None):
        super().__init__()
        self.title(f"{APP_TITLE} · LRG {__version__}")
        self.configure(bg=BG)
        self.minsize(1040, 700)
        self.geometry("1240x900")
        self.after(40, self._center)
        _enable_dpi(self)

        self.task = task if task in TASK_KEYS else "gen"
        self.job = None
        self.files: list[dict] = []
        self.queue: queue.Queue = queue.Queue()
        self.active: dict[str, tk.Widget] = {}
        self.forms: dict[str, dict] = {}          # 页签 → 控件表
        self.form_frames: dict[str, ttk.Frame] = {}   # 页签 → 容器
        self.cfg = load()
        if meta:
            self.cfg.update({k: v for k, v in meta.items() if v})

        self._fonts()
        self._styles()
        self._build()
        self._select_task(self.task)
        self._load_settings()
        self.bind("<Control-Return>", lambda e: self._run_or_save())
        self.bind("<Control-l>", lambda e: self._clear_log())
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(80, self._pump)
        self.after(2500, self._check_updates_silent)   # 问一次 Releases，不打扰

    def _center(self) -> None:
        """按屏幕可用面积定尺寸：1080p 上给足高度，小屏自动缩，绝不让窗口跑到屏幕外。"""
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(1240, sw - 80)
        h = min(950, sh - 120)
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 3)
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.after(120, self._fit_forms)

    # ------------------------------------------------------------ 外观
    def _fonts(self) -> None:
        families = set(tkfont.families(self))
        ui = next((f for f in ("Microsoft YaHei UI", "Microsoft YaHei",
                               "PingFang SC", "Noto Sans CJK SC", "Segoe UI")
                   if f in families), "TkDefaultFont")
        mono = next((f for f in ("Cascadia Mono", "Consolas", "Menlo",
                                 "DejaVu Sans Mono") if f in families), "TkFixedFont")
        self.f_ui = (ui, 11)
        self.f_small = (ui, 9)
        self.f_tiny = (ui, 8)
        self.f_h1 = (ui, 17, "bold")
        self.f_h2 = (ui, 12, "bold")
        self.f_h3 = (ui, 10, "bold")
        self.f_mono = (mono, 9)

    def _styles(self) -> None:
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure(".", background=BG, foreground=INK, font=self.f_ui)
        st.configure("TFrame", background=BG)
        st.configure("Card.TFrame", background=CARD)
        st.configure("Strip.TFrame", background=SOFT)
        st.configure("Header.TFrame", background=HEAD)
        st.configure("TLabel", background=CARD, foreground=INK, font=self.f_ui)
        st.configure("Card.TLabel", background=CARD, foreground=INK)
        st.configure("Field.TLabel", background=CARD, foreground=MUTED, font=self.f_small)
        st.configure("Hint.TLabel", background=CARD, foreground=MUTED, font=self.f_small)
        st.configure("Tiny.TLabel", background=CARD, foreground=MUTED, font=self.f_tiny)
        st.configure("Head.TLabel", background=CARD, foreground=INK, font=self.f_h1)
        st.configure("Sub.TLabel", background=CARD, foreground=MUTED, font=self.f_small)
        st.configure("Card.Head.TLabel", background=CARD, foreground=INK, font=self.f_h2)
        st.configure("Header.TLabel", background=HEAD, foreground="#eef3ff",
                     font=(self.f_ui[0], 13, "bold"))
        st.configure("HeaderHint.TLabel", background=HEAD, foreground="#8fa4c6",
                     font=self.f_tiny)
        st.configure("Status.TLabel", background=BG, foreground=MUTED, font=self.f_tiny)

        st.configure("TEntry", fieldbackground="#ffffff", foreground=INK,
                     bordercolor=LINE, lightcolor=LINE, darkcolor=LINE,
                     insertcolor=ACCENT_DARK, padding=7)
        st.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)],
               darkcolor=[("focus", ACCENT)])
        st.configure("TCombobox", fieldbackground="#ffffff", foreground=INK,
                     bordercolor=LINE, arrowcolor=MUTED, padding=6)
        st.map("TCombobox", bordercolor=[("focus", ACCENT)], fieldbackground=[("readonly", "#ffffff")])
        st.configure("TCheckbutton", background=CARD, foreground=INK, font=self.f_small)
        st.map("TCheckbutton", background=[("active", CARD)])

        st.configure("Accent.TButton", background=ACCENT, foreground="white",
                     font=(self.f_ui[0], 11, "bold"), borderwidth=0, padding=(20, 10))
        st.map("Accent.TButton",
               background=[("pressed", ACCENT_DARK), ("active", ACCENT_DARK),
                           ("disabled", "#aec2ee")],
               foreground=[("disabled", "#f2f5fb")])
        st.configure("Ghost.TButton", background="#f4f7fc", foreground=INK,
                     borderwidth=0, padding=(10, 6), font=self.f_small)
        st.map("Ghost.TButton", background=[("active", "#e6ecf9"), ("pressed", "#d8e2f5")])
        st.configure("Chip.TButton", background="#eef2fa", foreground="#4a5a72",
                     borderwidth=0, padding=(12, 7), font=self.f_small)
        st.map("Chip.TButton", background=[("active", "#e7edf9")])
        st.configure("ChipOn.TButton", background=ACCENT_SOFT, foreground=ACCENT_DARK,
                     borderwidth=0, padding=(12, 7), font=self.f_small)
        st.map("ChipOn.TButton", background=[("active", ACCENT_SOFT2)])

        st.configure("Nav.TButton", background=BG, foreground=INK, borderwidth=0,
                     anchor="w", padding=(12, 9), font=self.f_ui)
        st.map("Nav.TButton", background=[("active", "#e9eefb")])
        st.configure("NavOn.TButton", background="#e6edfd", foreground=ACCENT_DARK,
                     borderwidth=0, anchor="w", padding=(12, 9),
                     font=(self.f_ui[0], 11, "bold"))
        st.map("NavOn.TButton", background=[("active", "#dfe8fd")])
        st.configure("TNotebook", background=CARD, borderwidth=0, tabmargins=(2, 6, 0, 0))
        st.configure("TNotebook.Tab", background="#eef2fa", foreground=MUTED,
                     padding=(14, 7), font=self.f_small, borderwidth=0)
        st.map("TNotebook.Tab", background=[("selected", CARD)],
               foreground=[("selected", ACCENT_DARK)])
        st.configure("Treeview", background=CARD, fieldbackground=CARD,
                     rowheight=28, borderwidth=0, font=self.f_small)
        st.configure("Treeview.Heading", background="#f7f9fd", foreground=MUTED,
                     font=self.f_tiny, borderwidth=0, padding=(6, 6))
        st.configure("TProgressbar", background=ACCENT, troughcolor="#e6ecf8",
                     borderwidth=0, thickness=3)

    # ------------------------------------------------------------ 骨架
    def _build(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        head = ttk.Frame(self, style="Header.TFrame", padding=(18, 10))
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(1, weight=1)
        badge = tk.Label(head, text="LRG", bg=ACCENT, fg="white",
                         font=(self.f_ui[0], 11, "bold"), padx=10, pady=4)
        badge.grid(row=0, column=0, rowspan=2, sticky="w")
        ttk.Label(head, text=APP_TITLE, style="Header.TLabel").grid(
            row=0, column=1, sticky="w", padx=(12, 0))
        ttk.Label(head, text="本地运行 · 文件不出这台电脑 · 与命令行 lrg 完全等价",
                  style="HeaderHint.TLabel").grid(row=1, column=1, sticky="w", padx=(12, 0))
        self.chips = ttk.Frame(head, style="Header.TFrame")
        self.chips.grid(row=0, column=2, rowspan=2, sticky="e")
        self._build_chips()

        body = ttk.Frame(self, padding=(14, 12, 14, 4))
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        nav = ttk.Frame(body, width=184)
        nav.grid(row=0, column=0, sticky="nsw")
        nav.grid_propagate(False)
        self.nav_buttons: dict[str, ttk.Button] = {}
        self.nav_marks: dict[str, tk.Frame] = {}
        ttk.Label(nav, text="工作流", style="Hint.TLabel").pack(anchor="w", padx=(12, 0), pady=(2, 6))
        for key, label, _hint in TASKS:
            if key == "settings":
                ttk.Separator(nav).pack(fill="x", pady=(12, 8), padx=10)
                ttk.Label(nav, text="其它", style="Hint.TLabel").pack(
                    anchor="w", padx=(12, 0), pady=(0, 6))
            row = tk.Frame(nav, bg=BG)
            row.pack(fill="x", pady=1)
            mark = tk.Frame(row, bg=BG, width=3)
            mark.pack(side="left", fill="y")
            self.nav_marks[key] = mark
            btn = ttk.Button(row, text=label, style="Nav.TButton",
                             command=lambda k=key: self._select_task(k))
            btn.pack(side="left", fill="x", expand=True)
            self.nav_buttons[key] = btn

        split = ttk.Panedwindow(body, orient="vertical")
        split.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        top = ttk.Frame(split, style="Card.TFrame", padding=(20, 16))
        bottom = ttk.Frame(split, style="Card.TFrame", padding=(16, 8, 12, 10))
        split.add(top, weight=6)
        split.add(bottom, weight=3)
        self.split = split
        self._build_forms(top)
        self._build_results(bottom)

        status = ttk.Frame(self, padding=(18, 2, 18, 8))
        status.grid(row=2, column=0, sticky="ew")
        status.columnconfigure(1, weight=1)
        self.status_left = ttk.Label(status, text="", style="Status.TLabel")
        self.status_left.grid(row=0, column=0, sticky="w")
        self.status_right = ttk.Label(status, text="", style="Status.TLabel")
        self.status_right.grid(row=0, column=1, sticky="e")
        self._refresh_status()

    def _build_chips(self) -> None:
        for w in self.chips.winfo_children():
            w.destroy()
        items = [
            ("Java", _java_ok(), ".circ 渲染"),
            ("格式", True, "PDF/MD/HTML/TXT/PNG"),
            ("模型", _llm_ok(self.cfg), "离线可用"),
        ]
        for i, (name, ok, hint) in enumerate(items):
            box = tk.Frame(self.chips, bg="#1b2436")
            box.grid(row=0, column=i, padx=(10, 0))
            inner = tk.Frame(box, bg="#1b2436")
            inner.pack(padx=10, pady=5)
            dot = tk.Canvas(inner, width=7, height=7, bg="#1b2436", highlightthickness=0)
            dot.create_oval(0, 0, 7, 7, fill=(OK_LT if ok else WARN_LT), outline="")
            dot.pack(side="left", padx=(0, 6))
            text = f"{name} · {hint}" if name != "格式" else "格式 · PDF/MD/HTML/TXT/PNG"
            tk.Label(inner, text=text, bg="#1b2436",
                     fg="#c3d0e6" if ok else "#f0c99a",
                     font=self.f_small).pack(side="left")

    # ------------------------------------------------------------ 表单
    def _build_forms(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        head = ttk.Frame(parent, style="Card.TFrame")
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(0, weight=1)
        self.title_lbl = ttk.Label(head, text="", style="Head.TLabel")
        self.title_lbl.grid(row=0, column=0, sticky="w")
        self.hint_lbl = ttk.Label(head, text="", style="Sub.TLabel")
        self.hint_lbl.grid(row=0, column=1, sticky="w", padx=(14, 0), pady=(6, 0))
        head.columnconfigure(1, weight=1)

        scroller = Scroller(parent)
        self.scroller = scroller
        scroller.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        parent.rowconfigure(1, weight=1)
        holder = scroller.inner
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)

        for key in ("gen", "audit", "polish", "template", "convert", "settings"):
            frame = ttk.Frame(holder, style="Card.TFrame")
            frame.grid(row=0, column=0, sticky="nsew")
            self.form_frames[key] = frame
            self.forms[key] = self._make_form(key, frame)

        strip = ttk.Frame(parent, style="Strip.TFrame", padding=(10, 6))
        strip.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        strip.columnconfigure(0, weight=1)
        self.cmd_entry = tk.Entry(strip, font=self.f_mono, bg=SOFT, fg=MUTED,
                                  relief="flat", readonlybackground=SOFT,
                                  highlightthickness=0)
        self.cmd_entry.grid(row=0, column=0, sticky="ew", padx=(2, 8))
        self.cmd_entry.insert(0, "填好上面的表，等价命令会出现在这里")
        self.cmd_entry.configure(state="readonly")
        ttk.Button(strip, text="复制", style="Ghost.TButton",
                   command=self._copy_cmd).grid(row=0, column=1, padx=(0, 8))
        self.run_btn = ttk.Button(strip, text="生成报告", style="Accent.TButton",
                                  command=self._start)
        self.run_btn.grid(row=0, column=2)
        self.stop_btn = ttk.Button(strip, text="停止", style="Ghost.TButton",
                                   command=self._stop, state="disabled")
        self.stop_btn.grid(row=0, column=3, padx=(8, 0))
        self.progress = ttk.Progressbar(parent, mode="indeterminate")
        self.progress.grid(row=3, column=0, sticky="ew", pady=(6, 0))
        self.progress.grid_remove()

    def _fit_forms(self) -> None:
        """让滚动区刚好包住当前页签的内容：内容矮时不留黑边，窗口小时才出滚动条。"""
        frame = self.form_frames.get(self.task)
        if frame is None:
            return
        need = frame.winfo_reqheight() + 8
        self.scroller.canvas.configure(height=max(200, min(720, need)))
        self.scroller._sync()
        # 再把分栏线放到「上栏正好够用」的位置，剩下的高度全给日志区
        self.update_idletasks()
        try:
            top = self.split.nametowidget(self.split.panes()[0])
            avail = self.split.winfo_height()
            want = top.winfo_reqheight() + 6
            if avail > 300 and 180 < want < avail - 220:
                self.split.sashpos(0, want)
                self.update_idletasks()
                self.scroller._sync()
        except (tk.TclError, IndexError):
            pass

    def _card(self, parent, row: int, step: str, title: str,
              hint: str = "", column: int = 0, padx=(0, 0)) -> tk.Frame:
        """一张白卡：1px 描边 + 标题行，返回可以往里放控件的 body。"""
        outer = tk.Frame(parent, bg=LINE)
        outer.grid(row=row, column=column, sticky="nsew", pady=(0, 8), padx=padx)
        inner = tk.Frame(outer, bg=CARD)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        top = tk.Frame(inner, bg=CARD)
        top.pack(fill="x", padx=14, pady=(9, 0))
        if step:
            tk.Label(top, text=step, bg=ACCENT_SOFT, fg=ACCENT_DARK,
                     font=self.f_tiny, padx=6, pady=1).pack(side="left", padx=(0, 8))
        tk.Label(top, text=title, bg=CARD, fg=INK,
                 font=self.f_h3).pack(side="left")
        if hint:
            tk.Label(top, text=hint, bg=CARD, fg=MUTED,
                     font=self.f_tiny).pack(side="right")
        body = tk.Frame(inner, bg=CARD)
        body.pack(fill="x", padx=14, pady=(6, 8))
        body.columnconfigure(0, weight=1)
        return body

    def _field(self, parent: ttk.Frame, text: str, row: int) -> None:
        ttk.Label(parent, text=text, style="Field.TLabel").grid(
            row=row, column=0, sticky="w", pady=(0, 3))

    def _make_form(self, key: str, parent: ttk.Frame) -> dict:
        parent.columnconfigure(0, weight=1)
        w: dict = {}
        row = 0

        if key == "gen":
            card = self._card(parent, row, "1", "做什么实验", "一句话就够")
            row += 1
            ttk.Label(card, text="实验目标", style="Field.TLabel").grid(
                row=0, column=0, sticky="w", pady=(0, 4))
            w["goal"] = ttk.Entry(card)
            w["goal"].grid(row=1, column=0, sticky="ew")

            card = self._card(parent, row, "2", "素材 · 输出",
                              "都可以跳过；留空就用内置版式")
            row += 1
            two = tk.Frame(card, bg=CARD)
            two.grid(row=0, column=0, sticky="ew")
            two.columnconfigure(0, weight=1)
            two.columnconfigure(1, weight=1)
            b1 = tk.Frame(two, bg=CARD)
            b1.grid(row=0, column=0, sticky="ew", padx=(0, 12))
            ttk.Label(b1, text="学科口径", style="Field.TLabel").pack(anchor="w", pady=(0, 3))
            w["profile"] = ttk.Combobox(b1, values=_profile_names(), state="readonly")
            w["profile"].set("自动判断")
            w["profile"].pack(fill="x")
            b2 = tk.Frame(two, bg=CARD)
            b2.grid(row=0, column=1, sticky="ew")
            ttk.Label(b2, text="文件名", style="Field.TLabel").pack(anchor="w", pady=(0, 3))
            w["filename"] = ttk.Entry(b2)
            w["filename"].insert(0, "报告.docx")
            w["filename"].pack(fill="x")

            pair = tk.Frame(card, bg=CARD)
            pair.grid(row=1, column=0, sticky="ew", pady=(10, 0))
            pair.columnconfigure(0, weight=1)
            pair.columnconfigure(1, weight=1)
            left = tk.Frame(pair, bg=CARD)
            left.grid(row=0, column=0, sticky="ew", padx=(0, 12))
            ttk.Label(left, text="电路文件 .circ", style="Field.TLabel").pack(
                anchor="w", pady=(0, 3))
            w["circ"] = FileField(left, "数电实验用，自动配图",
                                  [("Logisim", "*.circ"), ("全部", "*.*")])
            w["circ"].pack(fill="x")
            right = tk.Frame(pair, bg=CARD)
            right.grid(row=0, column=1, sticky="ew")
            ttk.Label(right, text="老师的模板 .docx", style="Field.TLabel").pack(
                anchor="w", pady=(0, 3))
            w["template"] = FileField(right, "留空就用内置版式",
                                      [("Word", "*.docx"), ("全部", "*.*")])
            w["template"].pack(fill="x")

            ttk.Separator(card, orient="horizontal").grid(
                row=2, column=0, sticky="ew", pady=(12, 10))
            line = tk.Frame(card, bg=CARD)
            line.grid(row=3, column=0, sticky="ew")
            ttk.Label(line, text="顺带导出", style="Field.TLabel").pack(side="left",
                                                                      padx=(0, 10))
            chips = tk.Frame(line, bg=CARD)
            chips.pack(side="left")
            w["formats"] = self._chips(chips, 0, {"pdf"})
            opts = tk.Frame(card, bg=CARD)
            opts.grid(row=4, column=0, sticky="w", pady=(10, 0))
            w["audit"] = tk.BooleanVar(value=True)
            w["offline"] = tk.BooleanVar(value=not _llm_ok(self.cfg))
            self._toggle(opts, "生成后自动体检", w["audit"])
            self._toggle(opts, "离线模式（不调用模型）", w["offline"])

        elif key in ("audit", "polish", "template", "convert"):
            titles = {
                "audit": ("选稿子", "按评分点逐条挑问题，并给出怎么改"),
                "polish": ("选稿子", "只改文字：模板行、图片、图题原地保留"),
                "template": ("选模板", "逐行告诉你它认成哪一节、哪儿没对上"),
                "convert": ("选文件", "同一份文件可以一次出多种格式"),
            }
            title, hint = titles[key]
            card = self._card(parent, row, "", title, hint)
            row += 1
            ttk.Label(card, text={

                "audit": "要体检的 .docx",
                "polish": "要润色的 .docx",
                "template": "老师的模板 .docx",
                "convert": "要转换的 .docx",
            }[key], style="Field.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 4))
            w["docx"] = FileField(card, "直接拖进路径框也可以",
                                  [("Word", "*.docx"), ("全部", "*.*")])
            w["docx"].grid(row=1, column=0, sticky="ew")
            r = 2
            if key in ("audit", "polish", "template"):
                box = tk.Frame(card, bg=CARD)
                box.grid(row=r, column=0, sticky="ew", pady=(12, 0))
                ttk.Label(box, text="学科口径", style="Field.TLabel").pack(
                    anchor="w", pady=(0, 3))
                w["profile"] = ttk.Combobox(box, values=_profile_names(), state="readonly",
                                            width=24)
                w["profile"].set("自动判断")
                w["profile"].pack(anchor="w")
                r += 1
            if key == "audit":
                box = tk.Frame(card, bg=CARD)
                box.grid(row=r, column=0, sticky="ew", pady=(12, 0))
                ttk.Label(box, text="电路 .circ（用来核对设计链证据）",
                          style="Field.TLabel").pack(anchor="w", pady=(0, 4))
                w["circ"] = FileField(box, "留空就只查文字与图表",
                                      [("Logisim", "*.circ"), ("全部", "*.*")])
                w["circ"].pack(fill="x")
                r += 1
            if key == "polish":
                box = tk.Frame(card, bg=CARD)
                box.grid(row=r, column=0, sticky="ew", pady=(12, 0))
                w["offline"] = tk.BooleanVar(value=not _llm_ok(self.cfg))
                w["force"] = tk.BooleanVar(value=False)
                self._toggle(box, "只体检不改写（离线）", w["offline"])
                self._toggle(box, "没问题也重写", w["force"])
                r += 1
            if key in ("polish", "convert"):
                # 注意：card 内部统一用 grid，_chips 也是 grid，别在这里混 pack
                ttk.Label(card, text="导出格式", style="Field.TLabel").grid(
                    row=r, column=0, sticky="w", pady=(12, 6))
                w["formats"] = self._chips(
                    card, r + 1, {"pdf"} if key == "convert" else set())

        else:  # settings
            wrap = tk.Frame(parent, bg=CARD)
            wrap.grid(row=row, column=0, sticky="ew")
            wrap.columnconfigure(0, weight=3)
            wrap.columnconfigure(1, weight=2)
            row += 1

            card = self._card(wrap, 0, "", "封面信息", "存进 .lrg.json", padx=(0, 8))
            grid = tk.Frame(card, bg=CARD)
            grid.grid(row=0, column=0, sticky="ew")
            grid.columnconfigure(1, weight=1)
            grid.columnconfigure(3, weight=1)
            for i, (k, lab) in enumerate(COVER):
                ttk.Label(grid, text=lab, style="Field.TLabel").grid(
                    row=i // 2, column=(i % 2) * 2, sticky="w", padx=(0, 8), pady=5)
                e = ttk.Entry(grid)
                e.grid(row=i // 2, column=(i % 2) * 2 + 1, sticky="ew", pady=5,
                       padx=(0, 14 if i % 2 == 0 else 0))
                w[k] = e

            card = self._card(wrap, 0, "", "大模型", "留空则完全离线", column=1)
            llm = tk.Frame(card, bg=CARD)
            llm.grid(row=0, column=0, sticky="ew")
            llm.columnconfigure(1, weight=1)
            for i, (k, lab) in enumerate([("base_url", "接口地址"), ("model", "模型名"),
                                          ("api_key", "API Key")]):
                ttk.Label(llm, text=lab, style="Field.TLabel").grid(
                    row=i, column=0, sticky="w", padx=(0, 8), pady=4)
                e = ttk.Entry(llm, show="*" if k == "api_key" else "")
                e.grid(row=i, column=1, sticky="ew", pady=4)
                w[f"llm_{k}"] = e
            ttk.Label(card, text="例：https://api.deepseek.com/v1 + deepseek-chat",
                      style="Tiny.TLabel").grid(row=1, column=0, sticky="w", pady=(6, 0))
            upd = tk.Frame(card, bg=CARD)
            upd.grid(row=1, column=0, sticky="ew", pady=(10, 0))
            ttk.Label(upd, text=f"当前版本 v{__version__}",
                      style="Hint.TLabel").pack(side="left")
            ttk.Button(upd, text="检查更新", style="Ghost.TButton", width=9,
                       command=self._check_updates_manual).pack(side="left", padx=(10, 0))

            self.settings_msg = ttk.Label(card, text="", style="Hint.TLabel")
            self.settings_msg.grid(row=2, column=0, sticky="w", pady=(6, 0))

        self.btn_key = key
        return w

    def _toggle(self, parent, text: str, var: tk.BooleanVar) -> ttk.Button:
        btn = ttk.Button(parent, text=text, style="Chip.TButton")

        def flip() -> None:
            var.set(not var.get())
            btn.configure(text=("✓ " + text) if var.get() else text,
                          style="ChipOn.TButton" if var.get() else "Chip.TButton")

        btn.configure(command=flip)
        if var.get():
            btn.configure(text="✓ " + text, style="ChipOn.TButton")
        btn.pack(side="left", padx=(0, 8))
        return btn

    def _chips(self, parent, row: int, on: set[str]) -> dict:
        box = tk.Frame(parent, bg=CARD)
        box.grid(row=row, column=0, sticky="w")
        out: dict[str, tk.BooleanVar] = {}
        for i, (k, lab) in enumerate(FORMATS):
            var = tk.BooleanVar(value=k in on)
            btn = ttk.Button(box, text=lab, style="Chip.TButton")
            btn.grid(row=0, column=i, sticky="w", padx=(0, 8))

            def flip(v=var, b=btn) -> None:
                v.set(not v.get())
                b.configure(text=("✓ " + b.cget("text").lstrip("✓ ")) if v.get()
                            else b.cget("text").replace("✓ ", ""),
                            style="ChipOn.TButton" if v.get() else "Chip.TButton")

            btn.configure(command=flip)
            if var.get():
                btn.configure(text="✓ " + lab, style="ChipOn.TButton")
            out[k] = var
        return out

    # ------------------------------------------------------------ 结果区
    def _build_results(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        nb = ttk.Notebook(parent)
        nb.grid(row=0, column=0, sticky="nsew")
        self.nb = nb

        log_wrap = ttk.Frame(nb, style="Card.TFrame")
        log_wrap.columnconfigure(0, weight=1)
        log_wrap.rowconfigure(0, weight=1)
        self.log = tk.Text(log_wrap, bg="#0d1520", fg="#d6e2f4", insertbackground="#d6e2f4",
                           font=self.f_mono, relief="flat", padx=14, pady=12, wrap="word",
                           state="disabled", height=7, spacing1=2, spacing3=2)
        self.log.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(log_wrap, command=self.log.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=sb.set)
        self.log.tag_configure("dim", foreground="#77879f")
        self.log.tag_configure("ok", foreground="#4ade80")
        self.log.tag_configure("warn", foreground="#fbbf24")
        self.log.tag_configure("err", foreground="#f87171")
        self.log.tag_configure("head", foreground="#8ab4ff")
        nb.add(log_wrap, text="运行日志")

        file_wrap = ttk.Frame(nb, style="Card.TFrame")
        file_wrap.columnconfigure(0, weight=1)
        file_wrap.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(file_wrap, columns=("size",), show="tree headings",
                                 selectmode="browse")
        self.tree.heading("#0", text="文件")
        self.tree.heading("size", text="大小")
        self.tree.column("#0", width=320, anchor="w")
        self.tree.column("size", width=90, anchor="e")
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.tag_configure("empty", foreground=MUTED)
        self.tree.bind("<Double-1>", lambda e: self._open_file())
        nb.add(file_wrap, text="产物")

        side = ttk.Frame(parent, style="Card.TFrame", padding=(14, 0, 0, 0))
        side.grid(row=0, column=1, sticky="ns")
        self.score_card = ScoreCard(side)
        self.score_card.pack()
        btns = ttk.Frame(side, style="Card.TFrame")
        btns.pack(fill="x", pady=(10, 0))
        btns.columnconfigure(0, weight=1)
        btns.columnconfigure(1, weight=1)
        for i, (text, cmd) in enumerate([("打开", self._open_file),
                                         ("另存为", self._save_as),
                                         ("文件夹", self._open_folder),
                                         ("预览", self._preview)]):
            ttk.Button(btns, text=text, style="Ghost.TButton", command=cmd).grid(
                row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        self._clear_log()

    # ------------------------------------------------------------ 行为
    def _select_task(self, key: str) -> None:
        self.task = key
        title, hint = {
            "gen": ("出报告", "写一句目标就能出一份；有 .circ 会自动配图，有模板就按模板的章节走。"),
            "audit": ("体检", "给自己的稿子打分：字数、图表、设计链、格式，逐条给改法。"),
            "polish": ("润色", "读原有段落再重写，模板行和图片原地不动——不用重新排版。"),
            "template": ("模板分析", "看老师的表格每一行被认成哪一节；没对上的会单独列出。"),
            "convert": ("转格式", "docx → PDF / Markdown / HTML / 纯文本 / PNG，纯 Python 转换。"),
            "settings": ("设置", "封面信息存到 .lrg.json；模型留空就完全离线。"),
        }[key]
        self.title_lbl.configure(text=title)
        self.hint_lbl.configure(text=hint)
        for k, btn in self.nav_buttons.items():
            on = k == key
            btn.configure(style="NavOn.TButton" if on else "Nav.TButton")
            self.nav_marks[k].configure(bg=ACCENT if on else BG)
        for k, frame in self.form_frames.items():
            frame.grid_remove()
        self.form_frames[key].grid(row=0, column=0, sticky="nsew")
        self.after_idle(self._fit_forms)
        self.run_btn.configure(text={
            "gen": "生成报告", "audit": "开始体检", "polish": "开始润色",
            "template": "分析模板", "convert": "开始转换", "settings": "保存设置",
        }[key], command=self._run_or_save)
        if not (self.job and getattr(self.job, "running", False)):
            self._clear_log()          # 按钮文案变了，空态提示跟着变
            self._fill_files()
        self.after_idle(self._fit_forms)

    def _run_or_save(self) -> None:
        if self.task == "settings":
            self._save_settings()
        else:
            self._start()

    def _values(self) -> dict:
        w = self.forms[self.task]
        out: dict = {}
        for k, widget in w.items():
            if isinstance(widget, tk.BooleanVar):
                out[k] = widget.get()
            elif isinstance(widget, dict):
                out[k] = [name for name, var in widget.items() if var.get()]
            elif isinstance(widget, FileField):
                out[k] = widget.get()
            else:
                val = widget.get()
                if k == "profile" and val == "自动判断":
                    val = ""
                out[k] = val
        out["formats"] = out.get("formats") or []
        if self.task == "gen" and not out.get("offline") and not _llm_ok(self.cfg):
            out["offline"] = True
        return out

    def _start(self) -> None:
        try:
            jid = uuid.uuid4().hex[:10]
            outdir = OUTROOT / jid
            values = self._values()
            argv = build_argv(self.task, values, outdir)
        except ValueError as e:
            messagebox.showinfo("还差一点", str(e), parent=self)
            return
        self._cmd(f"lrg {' '.join(argv)}")
        self._clear_log()
        self.files = []
        self._fill_files()
        self.score_card.set(None, "正在跑，稍等…")
        self.job = start_job(self.task, argv, outdir,
                             on_line=lambda t: self.queue.put(("line", t)),
                             on_done=lambda j: self.queue.put(("done", j)),
                             jid=jid)
        self._set_busy(True)
        self.nb.select(0)
        self._refresh_status()

    def _stop(self) -> None:
        if self.job and cancel_job(self.job):
            self._log("· 已停止\n", "warn")
            self._set_busy(False)

    def _set_busy(self, busy: bool) -> None:
        self.run_btn.configure(state="disabled" if busy else "normal")
        self.stop_btn.configure(state="normal" if busy else "disabled")
        if busy:
            self.progress.grid()
            self.progress.start(12)
        else:
            self.progress.stop()
            self.progress.grid_remove()

    def _pump(self) -> None:
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "line":
                    self._log(payload + "\n", _tag(payload))
                else:
                    self._finish(payload)
        except queue.Empty:
            pass
        self.after(80, self._pump)

    def _finish(self, job) -> None:
        self._set_busy(False)
        self.files = files_of(job)
        self._fill_files()
        self._read_score()
        if job.status == "error":
            self._log(f"· 退出码 {job.exit_code}，看上面的报错\n", "err")
        elif job.status == "cancelled":
            self._log("· 已取消\n", "warn")
        elif self.files:
            self._log(f"· 完成，{len(self.files)} 个产物\n", "ok")
            self.nb.select(1)
        else:
            self._log("· 完成，这次没有产物文件\n", "warn")
        self._refresh_status()

    def _read_score(self) -> None:
        text = self.log.get("1.0", "end")
        m = SCORE_RE.search(text)
        if not m:
            self.score_card.set(None)
            return
        bits = []
        cm = COUNT_RE.search(text)
        im = IMG_RE.search(text)
        if cm:
            bits.append(f"{cm.group(1)} 字")
        if im:
            bits.append(f"{im.group(1)} 张图")
        self.score_card.set(int(m.group(1)), " · ".join(bits))

    def _log(self, text: str, tag: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text, tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clear_log(self, placeholder: bool = True) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        if placeholder:
            action = self.run_btn.cget("text") if hasattr(self, "run_btn") else "开始"
            self.log.insert("end", f"就绪。填好上面的表，点右下角「{action}」。\n", "dim")
            self.log.insert("end", "每次运行的等价命令会显示在按钮左边，可以复制到终端。\n", "dim")
        self.log.configure(state="disabled")

    def _fill_files(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        if not self.files:
            self.tree.insert("", "end", text="（还没有产物）", values=("",), tags=("empty",))
        for f in self.files:
            self.tree.insert("", "end", text=f["name"],
                             values=(_size(f["size"]),), iid=f["rel"])
        self.nb.tab(1, text=f"产物 ({len(self.files)})" if self.files else "产物")

    def _selected(self) -> Path | None:
        sel = self.tree.selection()
        if not sel or not self.job:
            return None
        item = next((f for f in self.files if f["rel"] == sel[0]), None)
        return path_of(self.job, item) if item else None

    def _open_file(self) -> None:
        p = self._selected()
        if p and p.exists():
            _open(p)

    def _open_folder(self) -> None:
        if self.job:
            _open(self.job.outdir)

    def _save_as(self) -> None:
        p = self._selected()
        if not p or not p.exists():
            return
        target = filedialog.asksaveasfilename(defaultextension=p.suffix,
                                              initialfile=p.name)
        if target:
            Path(target).write_bytes(p.read_bytes())
            self._log(f"· 已另存为 {target}\n", "ok")

    def _preview(self) -> None:
        p = self._selected()
        if p and p.suffix.lower() in (".pdf", ".html", ".htm", ".png", ".jpg"):
            webbrowser.open(p.as_uri())
        elif p:
            self._open_file()

    def _copy_cmd(self) -> None:
        cmd = self.cmd_entry.get()
        if cmd:
            self.clipboard_clear()
            self.clipboard_append(cmd)

    def _cmd(self, text: str) -> None:
        self.cmd_entry.configure(state="normal")
        self.cmd_entry.delete(0, "end")
        self.cmd_entry.insert(0, text)
        self.cmd_entry.configure(state="readonly")

    # ------------------------------------------------------------ 设置页
    def _load_settings(self) -> None:
        w = self.forms["settings"]
        for k, _ in COVER:
            e = w.get(k)
            if e is not None:
                e.delete(0, "end")
                e.insert(0, self.cfg.get(k, ""))
        llm = self.cfg.get("llm") or {}
        for k in ("base_url", "model", "api_key"):
            e = w.get(f"llm_{k}")
            if e is not None:
                e.delete(0, "end")
                e.insert(0, str(llm.get(k, "") or ""))

    # ------------------------------------------------------------ 更新
    def _check_updates_silent(self) -> None:
        """启动后问一次；断网、限流、没发布过版本，全都安静放过。"""
        if not self.cfg.get("update_check", True):
            return
        threading.Thread(target=self._run_update_check, args=(False,), daemon=True).start()

    def _check_updates_manual(self) -> None:
        self.settings_msg.configure(text="正在检查…")
        threading.Thread(target=self._run_update_check, args=(True,), daemon=True).start()

    def _run_update_check(self, manual: bool) -> None:
        try:
            rel = update_mod.check(str(self.cfg.get("update_repo", "") or ""))
        except update_mod.UpdateError as e:
            if manual:
                self.after(0, lambda m=str(e): self.settings_msg.configure(text=f"检查失败：{m}"))
            return
        if rel is None:
            if manual:
                self.after(0, lambda: self.settings_msg.configure(
                    text=f"已是最新版本（v{__version__}）"))
            return
        self.after(0, lambda r=rel: self._offer_update(r))

    def _offer_update(self, rel) -> None:
        self.settings_msg.configure(text=f"发现新版本 v{rel.version}")
        notes = (rel.notes or "").strip()
        if len(notes) > 500:
            notes = notes[:500] + "…"
        size = f"\n安装包 {rel.asset_size / 1048576:.1f} MB" if rel.asset_size else ""
        msg = (f"当前 v{__version__} → 最新 v{rel.version}{size}\n\n"
               f"{notes}\n\n现在打开下载页？")
        if messagebox.askyesno("发现新版本", msg, parent=self):
            webbrowser.open(rel.page_url)

    def _save_settings(self) -> None:
        w = self.forms["settings"]
        data = {k: w[k].get().strip() for k, _ in COVER if k in w}
        llm = {k: w[f"llm_{k}"].get().strip() for k in ("base_url", "model", "api_key")}
        data["llm"] = {k: v for k, v in llm.items() if v}
        data["profile"] = self.cfg.get("profile") or {}
        path = save(data)
        self.cfg.update(load())
        self._load_settings()
        self.settings_msg.configure(text=f"已保存到 {path.name}")
        self._log(f"· 已保存 {path}\n", "ok")
        self.nb.select(0)
        self._build_chips()
        self._refresh_status()

    def _refresh_status(self) -> None:
        java = "可用" if _java_ok() else "不可用"
        llm = "已配置" if _llm_ok(self.cfg) else "未配置（离线可用）"
        self.status_left.configure(
            text=f"lrg {__version__} · Python {sys.version.split()[0]} · "
                 f"Java {java} · 模型 {llm}")
        self.status_right.configure(text=f"产物目录：{OUTROOT}")

    def _on_close(self) -> None:
        if self.job and self.job.running:
            if not messagebox.askokcancel("还在跑", "有一个作业正在运行，确定退出？", parent=self):
                return
            cancel_job(self.job)
        self.destroy()


# ---------------------------------------------------------------- 小工具


def _enable_dpi(win: tk.Misc) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)   # type: ignore[attr-defined]
    except Exception:                                   # noqa: BLE001
        pass


def _java_ok() -> bool:
    try:
        from .render import _java_ok as probe               # 同一个探测，不重复写
        return probe()[0]
    except Exception:                                   # noqa: BLE001
        return False


def _llm_ok(cfg: dict) -> bool:
    from .llm import LLMConfig
    try:
        return LLMConfig.resolve().available()
    except Exception:                                   # noqa: BLE001
        return False


def _profile_names() -> list[str]:
    from .model import profiles
    return ["自动判断"] + list(profiles())


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def _tag(line: str) -> str:
    low = line.lower()
    if "error" in low or "失败" in line or "traceback" in low:
        return "err"
    if line.startswith("[") or line.startswith("===") or "得分" in line:
        return "head"
    if "建议" in line or "注意" in line or "跳过" in line:
        return "warn"
    if "完成" in line or "已生成" in line or "✓" in line:
        return "ok"
    return ""


def _open(path: Path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(str(path))                     # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception:                                   # noqa: BLE001
        pass


def run(task: str = "gen", meta: dict | None = None) -> int:
    """开窗。双击 bat 用的是 pythonw（无控制台），所以崩了要把原因写进文件。"""
    try:
        app = App(task=task, meta=meta)
    except Exception as e:                          # noqa: BLE001
        msg = f"{type(e).__name__}: {e}"
        try:
            from .jobs import ROOT
            log = ROOT / "out" / "_app_error.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            import traceback
            log.write_text(traceback.format_exc(), encoding="utf-8")
            msg += f"\n\n详细堆栈：{log}"
        except Exception:                           # noqa: BLE001
            pass
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(APP_TITLE, msg)
            root.destroy()
        except Exception:                           # noqa: BLE001
            print(msg)
        return 1
    app.mainloop()
    return 0
