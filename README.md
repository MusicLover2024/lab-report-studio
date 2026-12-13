<div align="center">

# 实验报告工作台

**写一句话，出一份能交的实验报告。**

不用再对 Word 的三线表发愁：章节、小标题、推导顺序、插图、图题、页码一次排好，
顺手导出 PDF / Markdown；交之前还会给自己打个分。

[![Release](https://img.shields.io/github/v/release/MusicLover2024/lab-report-studio?color=4b86f5)](https://github.com/MusicLover2024/lab-report-studio/releases/latest)
[![CI](https://github.com/MusicLover2024/lab-report-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/MusicLover2024/lab-report-studio/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776ab.svg)](pyproject.toml)

**[⬇ 下载 Windows 安装包](https://github.com/MusicLover2024/lab-report-studio/releases/latest)** · [下载页](https://musiclover2024.github.io/lab-report-studio/) · [功能](#它替你做的六件事) · [能用在哪些课](#能用在哪些课) · [命令行参考](docs/命令行.md)

<img src="docs/img/app.png" alt="主界面" width="880">

</div>

---

## 三句话说完

1. 你写一句「做了什么实验」，它把**结构、排版、编号、图题**都排好，出一份能直接交的 `.docx`。
2. 有 Logisim 电路图（`.circ`）就拖进去，**自动渲染成插图**贴进「实验内容」，图题自动编号。
3. 交之前它给**自己打分**：字数、图表、推导链、格式逐条挑问题，并告诉你每处该怎么改。

它不替你编实验数据。数据和结论永远是你自己的事。

## 下载

到 [Releases](https://github.com/MusicLover2024/lab-report-studio/releases/latest) 选一个：

| 你的情况 | 下这个 | 怎么用 |
| --- | --- | --- |
| Windows 10/11，想装了就用 | `LabReportStudio-Setup-2.0.0.exe` | 双击，下一步到底，开始菜单里打开 |
| 不想安装 / 放 U 盘带着 | `LabReportStudio-2.0.0-win64.zip` | 解压，双击 `LabReportStudio.exe` |
| 已经装了 Python | `lab_report_studio-2.0.0-py3-none-any.whl` | `pip install` 之后敲 `lrg app` |

不需要管理员权限，不写系统目录。装好后**每次启动会自己问一次有没有新版本**，也可以在「设置」页点「检查更新」。

## 三步上手

| ① 装 | ② 写一句话 | ③ 点「生成报告」 |
| --- | --- | --- |
| 双击安装包 | 例：「用 0.1mol/L 的 NaOH 滴定未知浓度盐酸并求浓度」 | 右边出日志、得分、产物；双击就打开 |

<img src="docs/img/result.png" alt="生成完成后的日志、得分与产物" width="880">

左下是运行日志（每一步在干什么），右下是体检分和产物列表。
按钮左边那行灰字是**等价命令**——熟练之后可以复制到终端，跑一模一样的东西。

## 它替你做的六件事

| | 做什么 | 说明 |
| --- | --- | --- |
| 📝 | **一句话出全文** | 目的 / 原理 / 内容 / 问题 / 心得按学科习惯铺开，公式与推导链跟着走 |
| ⚡ | **电路图自动配图** | `.circ` 拖进去 → 渲染 PNG → 插进正文 → 图题「图 1 …」自动编号 |
| 🔁 | **格式互转** | docx → PDF / Markdown / HTML / 纯文本 / PNG，一次可以全出，纯 Python、不装 Office |
| 🎯 | **交前体检** | 字数、图表编号、推导链（状态表→卡诺图→驱动方程→逻辑图）、字体行高，逐条给问题 + 改法 |
| 📚 | **六份内置模板** | 理工 / 物理 / 化学 / 生物 / 程序设计 / 人文，A4 与 A3 都有；也能直接用老师发的模板 |
| 🧠 | **接任意大模型** | 填自己的 API 地址和 Key 就自动写；不填就出「骨架」，章节术语都在，句子你自己补 |

## 能用在哪些课

| 学科 | 它会写什么 | 内置模板 |
| --- | --- | --- |
| 数字电路 / 电路实验 | 状态转换表、卡诺图化简、驱动方程、时序波形，`--circ` 直接配图 | 理工通用 |
| 大学物理 | 原理公式、装置说明、数据表、误差分析、作图 | 大学物理 |
| 化学 | 试剂与仪器、反应式、操作步骤、数据记录、结果计算 | 化学实验 |
| 生物 | 材料与方法、观察记录、显微照片位、结果与讨论 | 生物实验 |
| 程序设计 | 需求、系统设计、关键代码、测试用例、复杂度 | 程序设计 |
| 人文社科 | 问题意识、文献梳理、论证结构、材料分析、结论 | 人文社科 |
| 你自己的专业课 | 上传老师那份 `.docx`，按它的章节行来填 | 用你的模板 |

一句话看结构（不生成文件、不花 token）：

```bash
lrg plan --goal "用分光计测三棱镜折射率并分析误差" --profile engineering
```

## 三个真实例子

<details>
<summary><b>① 化学：滴定求浓度</b></summary>

```bash
lrg gen --goal "用 0.1mol/L 的 NaOH 滴定未知浓度盐酸，求盐酸浓度" --template 化学 --audit
```
出来的是 7 节：实验目的 / 原理（含 C₁V₁=C₂V₂ 推导）/ 仪器与试剂 / 步骤 / 数据记录表 / 结果计算 / 讨论。
`--audit` 顺手把体检结果打到终端。
</details>

<details>
<summary><b>② 数电：模 5 计数器 + 11011 序列发生器</b></summary>

```bash
lrg new --goal "同步模5计数器并构成11011序列发生器" --circ 实验6.circ --pdf
```
它会先算需要几个触发器、列状态转换表、化简驱动方程、写自启动校验，
再把 `实验6.circ` 里的电路渲染成插图放进「实验内容」，最后一起出 PDF。
</details>

<details>
<summary><b>③ 老师发了模板，必须按它的格式</b></summary>

```bash
lrg template analyze --template 我们学校的模板.docx   # 先看它认成哪一节
lrg gen --goal "..." --template 我们学校的模板.docx --audit
```
字号、行高、表格、页边距都跟着老师的模板走，只往里面填内容。
</details>

## 没装客户端？用 pip

```bash
pip install lab_report_studio-2.0.0-py3-none-any.whl
lrg init --name 张三 --sid 202600000000 --klass 9      # 填一次，后面不用再填
lrg gen --goal "测定未知盐酸浓度" --out 报告.docx --pdf
lrg audit --docx 报告.docx --md 体检.md                 # 改完再体检一次
```

全部命令、每个参数：[docs/命令行.md](docs/命令行.md)。

## 关于「会不会被看出是 AI 写的」

说清楚，免得误会：

- **默认是离线模式**。它给的是骨架——章节、小标题、术语、推导顺序都对，**句子要你自己写**。这条路交上去就是你自己写的。
- **接了模型**才会自动成文。建议当草稿用：内容按你的话过一遍，数据换成你量的。这门课交的是理解，不是排版。
- 程序不联网也能用：体检、转格式、渲染电路图、模板分析全部本地完成。只有你填了 API 才会往外发请求。

## 常见问题

<details><summary>没配大模型能用吗？</summary>
能，而且默认就是这个模式。骨架 + 体检 + 转格式 + 配图，全都不要 Key。</details>

<details><summary>第一次打开被 Windows 拦了？</summary>
「更多信息 → 仍要运行」。程序没做代码签名（个人项目，签名要钱），不是病毒。</details>

<details><summary>生成的 PDF 有点走样？</summary>
内置转换是纯 Python 的，复杂表格偶尔会偏。要精确就用 Word 打开 docx 另存为 PDF。</details>

<details><summary>支持 macOS / Linux 吗？</summary>
命令行部分（`pip install` 之后）都能跑；图形界面和安装包目前只做了 Windows。</details>

<details><summary>它会不会把我的报告传到网上？</summary>
不会。只有你主动填了模型接口地址时，才会把「这一节的文字请求」发给那个地址。体检、转格式全在本地。</details>

## 开发与目录

<details>
<summary>想改代码 / 自己打包（点开）</summary>

```bash
git clone https://github.com/MusicLover2024/lab-report-studio
cd lab-report-studio
python -m venv .venv && .venv\Scripts\activate     # Windows
pip install -e ".[dev,export]"
pytest -ra                                          # 82 个测试
lrg app                                             # 直接跑界面
```

| 目录 | 干什么 |
| --- | --- |
| `lrg/model.py` | 学科档案（profile）与章节定义 |
| `lrg/tpl.py` | 读你的 docx 模板，判断「这一行是哪一节」 |
| `lrg/build.py` | 往模板里填内容（保留字号、行高、表格） |
| `lrg/ai.py` | 大模型调用、JSON 约束、失败降级 |
| `lrg/audit.py` `lrg/readback.py` | 体检：抽正文、量格式、查图表与推导链 |
| `lrg/convert.py` | docx → pdf / md / html / txt / png |
| `lrg/gui.py` `lrg/jobs.py` | 桌面应用（Tk）与后台作业 |
| `lrg/java/` | Logisim `.circ` 渲染器（Java + Logisim 类库） |
| `packaging/` | PyInstaller / Inno Setup / 安装脚本 |

打包出安装包：`powershell -ExecutionPolicy Bypass -File packaging\build.ps1`；
要出 `setup.exe` 再装 [Inno Setup](https://jrsoftware.org/isdl.php) 跑 `packaging\installer.iss`。
推一个 `v*` 的 tag，[.github/workflows/release.yml](.github/workflows/release.yml) 会自动出安装包 + 绿色版 + wheel 并挂到 Release。
</details>

## 许可与边界

- MIT，随便用、随便改，保留版权声明即可。
- 请把它当**排版与草稿工具**：实验数据、结论、引用由你负责；别拿它伪造数据或代写他人作业。
- 有 bug / 想要新学科模板 → [开个 issue](https://github.com/MusicLover2024/lab-report-studio/issues)，附上系统版本、程序版本（设置页能看）和那次运行的日志。
