# 变更记录

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [2.0.1] — 2026-12-14

修掉 2.0.0 发布后暴露的三个问题，其中第一个是 Release 工作流一直红的原因。

### 修复

- **非中文区域的 Windows 上 CLI 打印中文会崩**：区域设置是 en-US 时，重定向输出的默认编码是 cp1252，`print("实验…")` 直接抛 `UnicodeEncodeError`，命令以 1 退出——GitHub 的 windows runner 正是如此，`Release` 工作流的「先跑测试」就挂在这里。现在 `cli.main()` 开场调 `_utf8_stdio()`：装得下中文的编码（gbk、utf-8）原样不动；装不下的切到 UTF-8（`errors="replace"`），控制台再顺手切到代码页 65001。
- 更新检查撞上 GitHub 限流（403/429，共享出口常见）时，退回读 `releases/latest` 网页跳转拿版本号，不再直接报「限流」。补 4 条测试。
- `pyproject.toml` 里的版本号改为从 `lrg/__init__.py` 动态读取（之前写死 `2.0.0`，2.0.1 的 wheel 因此叫成 `lab_report_studio-2.0.0-py3-none-any.whl`）。
- 测试里读子进程输出一律显式指定 UTF-8，不再依赖父进程的 locale（否则在另一套区域设置的机器上会解码失败）。

### 其他

- 测试从 82 条增到 89 条（+4 更新兜底、+3 非 UTF-8 控制台）。

## [2.0.0] — 2026-12-13

从「一个脚本」变成「一个能装的软件」：出安装包、软件内自动检查更新、内置模板、面向所有学科。

### 新增

- **安装包**：`packaging/create_installer.ps1`（PyInstaller onedir）+ `packaging/installer.iss`（Inno Setup）+ `packaging/Install.ps1`（免管理员、开快捷方式、登记卸载）。推 `v*` tag 由 `.github/workflows/release.yml` 自动出 setup.exe、绿色版 zip、wheel。
- **软件内自动检查更新**：`lrg/update.py` 读 GitHub Releases（`api.github.com/repos/.../releases/latest`），比较版本、挑安装包资产；启动 2.5 秒后静默问一次，有新版本弹窗，「设置」页也可手动「检查更新」。全程不阻塞界面。
- **`lrg update-check`**：命令行版检查，`--json` 给机器读。
- **六份内置模板**：理工通用 / 大学物理 / 化学 / 生物 / 程序设计 / 人文社科（`tools/make_templates.py` 生成，登记在 `lrg/data/templates.json`）；`gen --template 化学` 直接按名取用，`lrg template list` 列出来。
- **下载页**：`docs/index.html`（GitHub Pages 可直接开），含下载方式、三步上手、功能与常见问题。
- **命令行参考独立成页**：`docs/命令行.md`，由 `lrg <cmd> --help` 自动抽取，跟代码同步。

### 变更

- 项目改名 **Lab Report Studio / 实验报告工作台**（包名仍为 `lrg`），定位从「数电实验报告」扩到所有学科的实验报告。
- README 重写：先讲「装哪个、怎么用三步」，再讲功能和学科；深水区的命令细节挪进 `docs/命令行.md`。
- 打包体积 193 MB → 97 MB：`packaging/hooks/hook-pymupdf.py` 覆盖上游 hook，不再把 `pymupdf/layout`（OCR，49 MB）、`mupdf-devel`、`onnxruntime` 打进来；并排除 pytest/numpy/pandas/matplotlib/PyQt 等。
- PyInstaller 冻结后 `ROOT` 指向 exe 所在目录（产物不再落在 `_internal\out\`）。
- `lrg/__init__.py` 版本 1.7.0 → 2.0.0。

### 修复

- `lrg --version` 之前不存在（argparse 子命令装不下全局参数），现在 `main()` 先探一次 `-V/--version`。
- 冻结后 `installer`/`generator` 取模板目录走 `_MEIPASS`，内置模板在 exe 里也能读。
- 更新检查在共享出口撞上 GitHub 限额（403/429）时，退回读 `releases/latest` 的网页跳转拿版本号，不再直接报「限流」。

## [1.7.0] — 2026-12-12

桌面应用（`lrg app`）第一版做完并重做了一遍界面。

### 新增

- `lrg app`：Tkinter 单窗口应用，六个页签（出报告 / 体检 / 润色 / 模板分析 / 转格式 / 设置），作业跑子进程，可真停止。
- 窗口下方常驻「等价命令」：每次点按钮同步更新，可一键复制到终端。
- 得分环（0–100）、产物列表（类型/大小/双击打开）、`Ctrl+Enter` 开始、`Ctrl+L` 清日志。
- `打开应用.bat`：双击即用，不弹控制台（走 `pythonw`，崩溃写 `out/_app_error.log`）。

### 变更

- 界面结构：表单按「做什么实验 / 素材 · 输出」分卡并带步骤号；导出格式与开关改为药丸按钮；空状态有明确提示；窗口按屏幕算尺寸，表单区高度按当前页签自适应（装得下就不出现滚动条）。
- 设置页左右两栏：封面信息 / 大模型配置一屏放下。

### 修复

- 转格式抽出的 `img01.png` 等中间文件混进产物列表。
- 空状态提示的按钮名不随页签变化。
- `lrg --version` 之前不可用（sub-parser 结构装不下全局参数），现已在 `main()` 前置处理。
- CI：安装改为 `pip install -e ".[dev,export]"`，矩阵收敛到 3.10–3.12，冒烟步骤 `continue-on-error`，并新增「环境快照 / 导入自检」两步，失败日志能直接指出卡在哪一层。

## [1.6.0] — 2026-12-12

### 新增

- 浏览器工作台（`lrg web`）：本地起服务，`http://127.0.0.1:8765/`，六个页签与桌面版等价；上传文件用 base64，只监听 127.0.0.1。
- `打开工作台.bat`、`examples/工作台.png`。

## [1.5.0] — 2026-12-12

### 新增

- 向导：`lrg wizard`，两三个问题出一份报告（`出报告-双击我就行.bat`）。
- `lrg gen --circ` 自动把 `.circ` 渲染成图并插进「实验内容」。

### 修复

- `.bat` 里 `set /p` 在管道输入下读不到内容 → 交互逻辑收回 Python。

## [1.4.0] — 2026-12-12

### 新增

- `lrg export` / `--to`：docx → PDF / Markdown / HTML / TXT / PNG，纯 Python（mammoth + PyMuPDF），不依赖 Word 与 LibreOffice。
- PDF 输出为流式排版（A4），自动把过宽的长串（`000→001→…`）折行。

### 变更

- 移除早期的 `office.py`（依赖 Word COM 转换），统一走 `convert.py`。

## [1.3.0] — 2026-12-12

### 新增

- 学生稿子的「回读」能力（`readback.py`）：按标题样式/编号识别章节，段内取标题下方的正文，写回时原地替换。
- `lrg polish`：只改文字，模板行、图片、图题原地保留。
- 图表编号检查（图 1、表 1 是否连着、有没有图无题）。

## [1.2.0] — 2026-12-12

### 新增

- 学科预设（`lrg/data/profiles.json`）与 `--profile-file`：数字电路 / 理工 / 理科 / 文科 / 化学，章节名不再是写死的。
- `lrg template`：生成可上传的自定义模板（任意章节名）。
- `lrg plan`：只出大纲，不写全文。

### 修复

- 表格模式下润色会把单元格里的图片一起清掉（现在先判定「这一格只有文字」才原地改写）。

## [1.1.0] — 2026-12-12

### 新增

- 通用化：不再只服务数电实验，任何学科的实验报告都能生成。
- 大模型接入（`llm.py` / `ai.py`）：任意 OpenAI 兼容接口，`lrg init` 写配置，`LRG_API_KEY` 环境变量兜底；不配模型则走离线骨架。
- 模板映射（`tpl.py`）：把老师模板的每一行自动认成「目的/原理/内容/问题/结果」，认不出的列出候选。

## [1.0.0] — 2026-12-12

### 新增

- 首个可用版本：读学校下发的 `.docx` 模板，按单元格填内容，生成 A3 横向实验报告。
- 内置 7 个数电实验的完整正文（目的/原理/内容/问题/心得），`lrg new --exp exp06_sync`。
- `.circ` 渲染：内嵌精简 Java 渲染器，把 Logisim 电路导出成 PNG 插入正文。
- `lrg audit`：按评分点打分（字数、图表、设计链、格式），逐条给改法。

[2.0.0]: https://github.com/MusicLover2024/lab-report-studio/compare/v1.7.0...v2.0.0
[1.7.0]: https://github.com/MusicLover2024/lab-report-studio/compare/v1.6.0...v1.7.0
[1.6.0]: https://github.com/MusicLover2024/lab-report-studio/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/MusicLover2024/lab-report-studio/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/MusicLover2024/lab-report-studio/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/MusicLover2024/lab-report-studio/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/MusicLover2024/lab-report-studio/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/MusicLover2024/lab-report-studio/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/MusicLover2024/lab-report-studio/releases/tag/v1.0.0
