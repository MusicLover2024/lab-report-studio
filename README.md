# 实验报告生成器 · lrg

> 给一句"我要做什么实验"，出一份能交的 A3 实验报告：结构套你学校的模板、图号表号自动编、内容按评分点写。
> 数电/电路实验额外支持直接读 Logisim `.circ` 出图。**报告不是替你编数据**——实测值一律留【待补：…】，你照着填。

[![CI](https://github.com/MusicLover2024/logisim-report-gen/actions/workflows/ci.yml/badge.svg)](https://github.com/MusicLover2024/logisim-report-gen/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Format](https://img.shields.io/badge/format-docx%20A3-orange)

```bash
# 有窗口，不用记命令：双击「打开应用.bat」，或者
lrg app

# 数电：一句话 + 电路文件
lrg new --goal "同步模五计数器并构成11011序列发生器" --circ 实验6.circ

# 任意学科：一句话 → 报告（用自己的模板更合身）
lrg gen --goal "用分光计测三棱镜顶角并分析误差" --template 物理实验报告模板.docx

# 已经有稿子了：体检 + 按意见改写
lrg polish --docx 我的报告.docx
```

---

## 它到底解决什么问题

写实验报告的痛不在"不会做实验"，在**把做过的事翻译成老师愿意给分的样子**：目的要三条、原理要公式、步骤要能复现、数据要表格、误差要数值、心得不能只剩"收获很大"。

这个工具做四件事：

| 你要的 | 命令 | 出来的东西 |
| --- | --- | --- |
| 只有实验目标 | `lrg gen --goal "…"` | 一份完整报告 docx，缺实测数据的地方标【待补】 |
| 有学校模板 | `--template 学校模板.docx` | 按你模板的行/列自动灌内容，不破坏版式 |
| 已有稿子 | `lrg polish --docx 报告.docx` | 体检报告 + 逐节改写版 |
| 只有电路文件 | `lrg new --circ a.circ` | 自动渲染电路图插进图位（数电专属） |

---

## 安装

```bash
git clone https://github.com/MusicLover2024/logisim-report-gen.git && cd logisim-report-gen
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev,export]"
```

运行时只依赖 `python-docx` + `Pillow`；`[export]` 额外装 `mammoth` 和 `PyMuPDF`（转 pdf/html/md/txt/png 用，都是 wheel）。
渲染 `.circ` 需要 JDK 11+（把 Logisim 的 `logisim.jar` 放 `~/.lrg/logisim.jar`，或 `--jar` 指定）；不装 JDK 也能用，只是不能自动出图。

---

## 五分钟上手

### 完全不想碰命令行：双击

拿到这个文件夹后，里面有六个 `.bat`，用法就是字面意思：

| 双击 | 干什么 |
| --- | --- |
| `打开应用.bat` | **开桌面应用**：一个独立窗口，左边选任务、右边看日志和产物（推荐先试这个） |
| `打开工作台.bat` | 网页版：浏览器里拖文件、点按钮，同样的功能 |
| `出报告-双击我就行.bat` | 问答式向导：问名称/目标/模板/电路/格式，问完自动出报告 |
| `体检-把docx拖到本文件上.bat` | 把你的 docx 拖到这个文件图标上松手，打印分数和改法 |
| `转PDF-把docx拖到本文件上.bat` | 拖上去→同目录出现同名 `.pdf` `.html` `.md` |
| `打开命令行.bat` | 开一个已经在项目目录里的 cmd，想敲命令时用 |

向导等价于下面这一行（它会把这行打印出来，下次可以直接抄）：

```bash
lrg wizard
```

### 桌面应用：`lrg app`

双击 `打开应用.bat`，或者：

```bash
lrg app                 # 打开窗口
lrg app --task audit    # 直接停在「体检」页
lrg app --task convert  # 直接停在「转格式」页
```

![桌面应用](examples/应用.png)

一个窗口，左边选做什么，中间填表，下面看日志和产物：

| 左边 | 你做什么 | 它做什么 |
| --- | --- | --- |
| 出报告 | 写一句目标；可选 `.circ`、老师的模板、要导出的格式 | 跑 `lrg gen`，出 docx 与 PDF/MD/HTML/TXT/PNG，可顺手体检 |
| 体检 | 选 docx（可选 `.circ`） | 打印分数、逐条问题与改法 |
| 润色 | 选 docx | 逐节改写，模板行和图片原地不动 |
| 模板分析 | 选老师的模板 | 逐行说清它被认成哪一节、哪儿没对上 |
| 转格式 | 选 docx、勾格式 | 纯 Python 转换，不需要 Word/LibreOffice |
| 设置 | 姓名学号 + 模型地址 | 写进 `.lrg.json`，下次自动带出 |

为什么是 Tkinter，不是 Electron 也不是"浏览器套个壳"：

- **零依赖**。Tkinter 是 CPython 自带的。机房没网、装不了 WebView2、没有管理员权限，双击就能跑。
- **它就是个应用**。有自己的窗口和任务栏图标，不用记端口，不用在浏览器里开一堆页签。
- **底下还是命令行**。每次点「生成报告」，窗口下方那行「等价命令」同步更新，可以复制走。
- **作业跑子进程**。所以「停止」是真把进程掐掉；日志逐行回显，和终端里看到的一模一样。
- 出了异常不静默：堆栈写到 `out/_app_error.log`，同时弹对话框。

界面这几处是刻意做的，不是随手堆控件：

- 表单按「做什么实验 / 素材 · 输出」分两张卡，带步骤号，一眼知道哪些能跳过。
- 格式和开关都是药丸按钮（`✓ PDF`、`✓ 生成后自动体检`），点一下切换，不用去找那个小方框。
- 空状态有话说：日志会告诉你点哪个按钮，产物列表写「（还没有产物）」，得分环是虚线 + 一句说明。
- 窗口按屏幕算尺寸（1080p 给到 1240×950，小屏自动缩）；表单区高度按当前页签自适应——装得下就不出现滚动条。
- 快捷键：`Ctrl+Enter` 开始当前任务，`Ctrl+L` 清日志。

### 还有网页版：`lrg web`

想在平板、手机上点，或者更喜欢浏览器，就双击 `打开工作台.bat`（等价于 `lrg web`），浏览器会打开 `http://127.0.0.1:8765/`：

![工作台](examples/工作台.png)

左边六个页签，右边是命令回显 + 体检得分 + 产物卡片 + 实时日志：

| 页签 | 你做什么 | 它做什么 |
| --- | --- | --- |
| 出报告 | 写一句实验目标，拖入 `.circ` / 老师的模板，勾要导出的格式 | 生成 docx，顺带 PDF/MD/HTML/TXT/PNG，可自动体检 |
| 体检 | 拖入自己的 docx | 打印章节齐全度、字数、图与图题、设计链、参考得分 |
| 润色 | 拖入自己的 docx | 逐节改写（要接模型），模板行与图片原地保留 |
| 模板分析 | 拖入老师的模板 | 逐行告诉你哪行是「实验原理」、有没有对上 |
| 转格式 | 拖入 docx，勾格式 | 纯 Python 转换，不需要 Word/LibreOffice |
| 设置 | 填姓名学号、看内置题库、测模型连通 | 抬头写进工作区 `.lrg.json`，下次自动带出 |

三个要点：

- **只监听 `127.0.0.1`**，文件不出这台电脑；`--host 0.0.0.0` 才会开放给局域网。
- 每个作业一个目录：`out/_web/<作业id>/out/`，日志也留在那儿，随时回看。
- 任务跑在**子进程**里，所以长任务不会卡住页面，`Ctrl+C` 也能干脆地停掉。

```bash
lrg web                 # 起服务并自动打开浏览器
lrg web --no-open       # 只起服务
lrg web --port 9000     # 换端口
```

### 或者用命令行

```bash
# 1. 填一次个人信息，写进 ~/.lrg/config.json，后面不用再填
lrg init --name 张三 --sid 202600000000 --grade 2026 --klass 9 --teacher 王老师

# 2. 不知道模板该长什么样？先看大纲（不花 token）
lrg plan --goal "用分光计测三棱镜顶角" --offline

# 3. 出报告
lrg gen --goal "用分光计测三棱镜顶角并分析误差" --out out/物理.docx

# 4. 自己再改，改完体检
lrg audit out/物理.docx
```

`lrg plan` 的输出长这样（它会先告诉你**这份模板缺哪几节**，再列每节要写什么）：

```
[离线] 学科预设 engineering（理工实验）
  - 实验目的        ≥40 字   掌握的操作、验证的定律、测定的物理量。
  - 实验原理        ≥150 字  定律表述 + 公式推导 + 符号含义。
  - 实验仪器与器材   ≥40 字   型号、量程、精度（后面算误差要用）。
  ...

模板对照: 实验报告模版.docx  29.7×42.01cm｜6 行
  [行1] 实验目的 → 实验目的
  [行2] 实验原理 → 实验原理
  [缺] 实验仪器与器材 —— 这一节不会写进去
  [行3] 实验内容 → 实验内容与步骤
  [缺] 数据记录与处理 —— 这一节不会写进去
  [行4] 实验过程中发现的问题及解决办法 → 误差分析与问题讨论
  [行5] 实验结果及心得体会 → 结论与心得体会
```

`[缺]` 这几行就是你要做的判断：要么换一份模板，要么把两节并进相邻行（改 `--spec-json`）。

---

## 两条主线：先定结构，再填内容

```
goal ──► ① 大纲(章节/字数/写作要点) ──► ② 逐节写内容 ──► ③ 灌进模板 ──► ④ 体检打分
          plan / ai.outline              ai.write_section      build.ReportBuilder   audit
```

**结构从哪来**，三选一，优先级从高到低：

1. `--spec-json my.json`：自己写死章节（最可控）
2. `--template 学校模板.docx`：读模板表格的行名，自动对齐章节（最省事，见下节）
3. 内置学科预设：`digital` / `engineering` / `science` / `humanities`

```bash
lrg template list                 # 看四个预设各自的章节
lrg template new --profile science --out 化学模板.docx
```

预设定义在 `lrg/data/profiles.json`，直接改就行——加一节、改字数下限、加别名（"数据处理"↔"数据记录与处理"）都在里面。

---

## 用自己的模板（重点）

学校模板千奇百怪：A4/A3、五段/七段、标题竖排、单元格合并、还带"指导教师/成绩"页眉。**不要改模板，改对齐**。

```bash
lrg template analyze 学校模板.docx
```

```
模板: 实验报告模版.docx
页面: 29.7 × 42.01 cm（A3）
表格: 共 1 个，采用第 0 个
表头段落: 3 段 → ['×××大学计算机学院实验报告', '级  班  指导教师', …]

  行  ≤  标签                     填写列  已有内容
  -------------------------------------------------------
  0   |  课程名称                  第2列
  1   |  实⏎验⏎目⏎的              第2列
  2   |  实⏎验⏎原⏎理⏎             第2列
  3   |  ⏎实⏎⏎验⏎⏎内⏎⏎容⏎…      第2列  有
  ...

章节映射:
  ✓ 第 1 行 → purpose
  ✓ 第 2 行 → principle
  ✓ 第 3 行 → content
  ✓ 第 4 行 → problems
  ✓ 第 5 行 → summary
```

（`⏎` 是竖排单字标题里的换行，`analyze` 会先归一化再匹配。）

对齐规则：行名去空白去标点后做**精确 → 包含 → 相似度**三级匹配（阈值 0.62），再加每节自己的 `aliases`。所以"实验目的与要求""数据处理""心得与建议"这类变体都能兜住；实在认不出的行**保持原样不填**，并在输出里列出来：

```
未识别模板行: [0]（保持原样）
```

要精确控制就写 `--spec-json`：

```json
{
  "title": "用分光计测三棱镜顶角",
  "course": "大学物理实验",
  "profile": "engineering",
  "sections": [
    {"key": "purpose",   "cn": "实验目的",   "min_chars": 80},
    {"key": "principle", "cn": "实验原理",   "min_chars": 200},
    {"key": "data",      "cn": "数据记录与处理", "min_chars": 150}
  ]
}
```

---

## 学生自己的稿子（没有那张章节表）

同学的稿子、老师发的参考稿、Markdown 粘进 Word 的，通常没有"章节/内容"两列表，只有 `一、实验目的` 这种小标题。这类稿子 `audit` 和 `polish` 一样能处理，靠三种信号切段：

1. Word 标题样式（`标题 1` / `Heading 1`）
2. 中文编号（`一、` `（二）` `3.` `第四节`）
3. 加粗 + 短行 + 不含句号（手敲的伪标题，最常见）

```bash
lrg audit  学生稿.docx          # 结构统计里会写 读法: 按标题切段
lrg polish 学生稿.docx --force  # 逐节原位改写，段数变了也不会错位
```

写回规则：

- 从最后一节往前改，前面的段落变长/变短不会挪乱后面节的坐标；
- 用原段落的样式改 `run` 文字，字体字号不变；
- **图片和表格不会被冲掉**：改写只替换文字段落，图题下面的图、单元格里的真值表原地保留，新文字排在它们前面（打印 `图表原地保留`）。标题式稿件里跨章节的图仍会整节跳过并提示 `[跳过]`。

顺带一个只有读回才能做的检查：**有图题没图**。

```
8. [建议改] 实验内容
   问题：图题有 2 条、实际只有 1 张图：缺 图2。
   改法：要么补图（仿真波形最容易被漏），要么删掉对应的图题——留着空题号最容易被扣分。
```

题号按 `图1 / Fig.1 / 图 1-2` 都认，统计时对合并单元格去重（python-docx 会把合并格按行重复返回，同一段落只算一次）。

---

## 自己定学科：`--profile-file`

内置四套（`digital` 数电、`engineering` 理工、`science` 生物/医学、`humanities` 文科）覆盖不到你老师的口径时，不用改代码——写一份 JSON，所有命令都认 `--profile-file`：

```bash
lrg template new --profile chem --profile-file examples/profiles_chem.json --out 模板_化学.docx
lrg gen --goal "酸碱滴定测盐酸浓度" --profile chem --profile-file examples/profiles_chem.json --offline
lrg audit 化学报告.docx --profile-file examples/profiles_chem.json
```

```json
{"profiles": {"chem": {
  "name": "化学 / 分析化学", "course": "分析化学实验",
  "keywords": ["滴定", "溶液", "浓度", "pH"],
  "sections": [
    {"key": "purpose",   "cn": "实验目的",       "aliases": ["目的"], "min_chars": 60},
    {"key": "reagents",  "cn": "仪器与试剂",     "aliases": ["试剂"], "min_chars": 100},
    {"key": "data",      "cn": "数据记录与处理", "aliases": ["数据"], "min_chars": 260}
  ]}}}
```

- 与内置预设**合并**，同名整段覆盖，所以只想改 `digital` 的五段口径也可以只写 `digital`；
- `aliases` 决定学校模板那行"实验步骤"能不能对上 `content`；
- `min_chars` 是体检字数线，`hint` 会出现在离线脚手架和大纲里；
- 也可以用环境变量 `LRG_PROFILE_FILE=xxx.json`，适合在 CI 或脚本里统一钉死。

完整示例见 [examples/profiles_chem.json](examples/profiles_chem.json)。

---

## 接大模型（可选，不接也能用）

不配 Key 时走**离线脚手架**：每节生成"标题 + 写作要点 + 表格骨架 + 【待补】占位"，你照着填。配了 Key 才是真写。

```bash
lrg init --provider deepseek --api-key sk-xxx     # 写进 ~/.lrg/config.json
lrg llm --test                                     # 先验证连通
```

| provider | 默认 model | 备注 |
| --- | --- | --- |
| `deepseek` | `deepseek-chat` | 便宜，中文实验报告够用 |
| `openai` | `gpt-4o-mini` | 通用 |
| `dashscope` | `qwen-plus` | 阿里云百炼 |
| `moonshot` / `zhipu` | `moonshot-v1-8k` / `glm-4-flash` | |
| `ollama` | `qwen2.5:7b` | 本地，`base_url` 默认 `http://localhost:11434/v1`，Key 填 `ollama` 即可 |

配置优先级：**命令行 > 环境变量（`LRG_API_KEY` / `LRG_BASE_URL` / `LRG_MODEL`）> 配置文件**。CI 里注入 Key 就用环境变量。

一份 5 节报告大约 2~4 次调用（大纲 1 次 + 每节 1 次），deepseek 上约 1~2 分钱。

几个刻意的设计：

- **不编数据**：`SYSTEM` 里明确要求实测值写`【待补：读数】`，模型给不出具体数字时宁可留空。
- **块格式收口**：模型返回的内容先过 `ai.clean_blocks` 白名单（`p/h/list/formula/table/note/img/fig`），自造块类型直接丢弃，不让它把 docx 写坏。
- **JSON 容错**：会剥 ```` ```json ```` 围栏、按括号配平截取，模型多说两句废话也能解析。
- **失败可降级**：单节调用失败只跳过那一节，不整份报废；`--offline` 强制走脚手架。

---

## 数电/电路实验：直接吃 `.circ`

`--circ` 指向 Logisim 文件，工具会解析电路名，按关键词把每个电路渲染成 PNG 插进对应图位：

```bash
lrg new --spec exp06_sync --circ 实验6.cir
```

```
  [图] 模5计数器             模5计数器.png   (49 KB)
  [图] 11011序列发生器       11011序列发生器.png
  [待补图] 同步计数器波形                        ← 还没画，报告里留图位和图题
```

- 支持 `.circ`（Logisim 2.x / 3.x / Logisim-Evolution，Evolution 的 SVG 外套会自动剥掉）
- 渲染用 `lrg/java/CircuitShot.java`，`-cp logisim.jar:lrg/java` 直接调 Logisim 自己的绘制代码，和截图一个样
- 图号、表号、图题由 `build.py` 统一编，正文里的"图 1"引用跟着走

---

## 报告结构

A3 纵向，六行章节表；正文按块描述，`build` 负责渲染：

| 块 | 写法 | 渲染成 |
| --- | --- | --- |
| `p` | `{"t":"p","text":"…"}` | 正文段（首行缩进 2 字） |
| `h` | `{"t":"h","text":"一、…"}` | 小标题 |
| `list` | `{"t":"list","items":["…"]}` | 编号列表 |
| `formula` | `{"t":"formula","text":"D2 = Q2'·Q1·Q0"}` | 居中公式行 |
| `table` | `{"t":"table","caption":"表1 …","headers":[…],"rows":[[…]]}` | 三线表 + 表题 |
| `fig` | `{"t":"fig","name":"图1 …","path":"x.png"}` | 居中插图 + 图题 |
| `note` | `{"t":"note","text":"…"}` | 小字提示 |

样式跟着模板走：字体用模板 Normal 样式、表格用 `Table Grid`、列宽直接改 `tblGrid`（不然 Word 会按等分渲染）。行高设为自动且去掉 `cantSplit`——长内容才不会把整行顶到下一页。

---

## 体检怎么打分

```bash
lrg audit 我的报告.docx --circ 实验6.circ
```

```
总字数 2118 字 | 参考得分 100 / 100
【章节字数】 OK 实验目的 197 字（建议 ≥40）…
【结构统计】 识别学科: 数字电路 / 电子类 | 章节行 5 | 图片 2 | 内嵌表格 1
【优化方案】共 0 条
```

扣分项：章节字数低于下限、缺图、缺表、正文里没有引号、`（1）`式编号、公式行没居中、段落超过 400 字、字体不是宋体/黑体。数电报告额外查**设计链**：设计要求 → 真值表 → 化简 → 逻辑图 → 仿真 / 波形，缺一环扣一档。

每条问题都给"问题 + 改法"，`polish` 直接照着改：

```
1. [必改] 实验内容   问题：整份报告没有一张图。
   改法：至少插电路图 + 仿真波形图；用 --circ 可以直接把 .circ 渲染成图。
```

`polish` 的规矩：**只改文字与段落结构，不动模板行、不动图片、不动你自己填的数值**——原文里的数字和【待补】占位符在提示词里被要求逐字保留。

---

## 命令速查

| 命令 | 用途 |
| --- | --- |
| `lrg app` | **开桌面应用**（推荐）；`--task gen/audit/polish/template/convert/settings` 直接停在某页 |
| `lrg web` | 开网页工作台，浏览器里点选；`--port 9000` 换端口、`--no-open` 不弹浏览器 |
| `lrg wizard` | 问答式向导，零参数，问几句就出报告 |
| `lrg init` | 填个人信息 / 配模型，写 `~/.lrg/config.json` |
| `lrg list` | 看内置报告规格（关键词、章节） |
| `lrg export-spec --exp <id>` / `lrg check --spec x.json` | 导出可编辑规格 / 校验自己改的规格 |
| `lrg plan --goal "…"` | 只出大纲和模板对照，不写正文 |
| `lrg gen --goal "…"` | 一句话出报告；`--template` `--spec-json` `--circ` `--to pdf,md` `--audit` |
| `lrg new --spec <id> --circ a.circ` | 用内置规格 + 电路图出报告；也支持 `--to` |
| `lrg template list/new/analyze` | 看预设、生成模板、分析自己的模板 |
| `lrg audit <docx>` | 体检打分；`--profile` 指定学科、`--circ` 查设计链 |
| `lrg polish <docx>` | 体检 + 逐节改写，产出 `*_润色.docx`；章节表稿和标题稿都支持 |
| `lrg export <docx> --to pdf,md` | 转格式，见下一节；`--list` 看本机支持哪些格式 |
| `lrg llm --test` | 验证模型连通性 |
| `lrg render a.circ` | 只渲染电路图，不生成报告 |
| `lrg edit <docx> --fill k=v` | 批量替换占位符 |

> 除 `init` / `llm` / `export` 外，所有命令都接受 `--profile-file 自定义学科.json`（或环境变量 `LRG_PROFILE_FILE`），把老师的章节口径加进来。

---

## 输出格式（docx → 别的格式）

老师要 PDF、要 Markdown 交课程网站、要贴进博客——不用另装 Office。`export` 走纯 Python：
`mammoth` 把 docx 读成 HTML，再由我们自己转成 md / txt / pdf / png，**不依赖 Word、LibreOffice、pandoc**。

| 格式 | 命令 | 说明 |
| --- | --- | --- |
| `docx` | （默认） | 就是生成的那份，可继续编辑 |
| `pdf` | `--to pdf` | A4、自动分页、字体子集化（3 页报告约 200KB） |
| `html` | `--to html` | 单文件，图片 base64 内嵌，双击就能看、能直接发人 |
| `md` | `--to md` | 表格转 Markdown 表；图片落同名 `_files/` 目录 |
| `txt` | `--to txt` | 纯文本，喂给任何模型/检索都行 |
| `png` | `--to png` | 按页出图，`--dpi` 调清晰度，适合贴群/贴 PPT |

不想先跑一遍？仓库里 `examples/exp06_同步计数器示例.pdf` 就是同一条命令产出的成品。

```bash
# 出报告的同时甩出多种格式
python -m lrg gen --goal "做一个 4 人表决器实验报告" --to pdf,md

# 已有的 docx 直接转（可一次多个文件、多种格式）
python -m lrg export 实验报告.docx --to pdf,html,txt -o out/
python -m lrg export 报告.docx --to png --dpi 200
python -m lrg export --list          # 看本机哪种格式可用
```

装转换依赖：`pip install -e ".[export]"`（`mammoth` + `PyMuPDF`，都是 wheel，不用编译器）。
缺某个后端时那一种格式会被跳过并提示，其余照出，不影响 docx。

---

## 目录

```
lrg/
  cli.py        命令行入口（gen/plan/new/audit/polish/template/render/llm/app/web）
  model.py      Spec / SectionDef / 学科预设（含 --profile-file）/ 题库加载
  tpl.py        模板解析、行名对齐（analyze / map_sections / strip_numbering）
  readback.py   非模板稿读回：标题切段、原位改写、图题清点
  convert.py    格式转换：docx → html / md / txt / pdf / png（纯 Python）
  build.py      docx 渲染（块 → 段落/表格/图）
  ai.py         大纲、逐节写作、批改、改写、块清洗
  writers.py    离线脚手架（没有 Key 时的可填模板）
  llm.py        OpenAI/Anthropic/Ollama 兼容层，零第三方依赖
  audit.py      体检与评分（章节表稿 / 标题稿都认）
  matcher.py    关键词匹配内置规格
  template.py   生成空白 A3 模板
  gui.py        桌面应用（Tkinter 单窗口；表单 → argv 的函数单独可测）
  jobs.py       作业层：起子进程、逐行收 stdout、可中断（桌面版与网页版共用）
  web/          网页工作台：server.py（stdlib http.server）+ static/（零依赖单页）
  data/         profiles.json + experiments.json
  java/         RenderCircuit / MemPrefsFactory / Probe（Logisim 渲染与探针）
examples/       截图、示例 PDF、自定义学科预设（profiles_chem.json）
tests/          64 个测试，全离线（test_web.py 真起服务、test_app.py 真跑子进程）
```

开发：

```bash
pytest -q                              # 全离线，不联网不开 Word
python tools/stub_llm.py &             # 假模型服务，验证大模型链路
lrg gen --goal "…" --base-url http://127.0.0.1:18765/v1 --api-key test
```

---

## 常见问题

**Q：生成的内容老师一眼看出是 AI 写的？**
A：会。`gen` 的定位是"把骨架和话术搭好"，实测数据、误差分析里的具体数值、你自己的踩坑必须自己补——`【待补】`标记就是留给你的。想更像人写：`polish` 之后把每节的连接词改成你自己的口语习惯（"这里一开始接错了""读数抖得厉害，重测了三次"）。

**Q：模板里的图片/页眉会被破坏吗？**
A：不会。只往"识别出的章节行"的合并单元格里写，其他单元格、页眉页脚、图片一律不动。

**Q：一定要装 JDK 吗？**
A：只有 `--circ` 自动出图需要。不装就自己截图贴进去，`fig` 块照样排版。

**Q：报告能直接交吗？**
A：结构、版式、话术可以直接用；**数据、结论、心得必须自己写**。这是工具，不是代写。

---

MIT License

## 一起改

- 想加一门学科：写个 JSON 就行，不用碰代码，见 [CONTRIBUTING.md](CONTRIBUTING.md#想加一门学科)。
- 改了代码：`pytest -q` 要全绿，提 PR 前请把 `CHANGELOG.md` 一起更新。
- 要发到自己的 GitHub：逐步命令在 [docs/发布到GitHub.md](docs/发布到GitHub.md)，含占位符替换、Token 认证、Release 打包。

## 协议与边界

代码 MIT。有两样东西刻意**不在**仓库里：学校下发的模板原件（版权在学校）、以及填了姓名学号的 `.lrg.json`。工具只负责排版与体检，正文的判断留给你自己——生成出来的东西请自己读一遍再交。

变更历史见 [CHANGELOG.md](CHANGELOG.md)。
