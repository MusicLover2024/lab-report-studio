# 发布到 GitHub

这份文档假设你已经在 GitHub 上注册好了账号，本地装好了 Git。整个过程十分钟左右。

## 0. 仓库地址里的用户名（已填好，通常不用动）

**这份仓库已经填好了 `MusicLover2024`，你自己用就不用改。** 换别人接手、或者你改了 GitHub 用户名，再按下式把 `MusicLover2024` 换成新用户名（涉及 README 的 CI 徽章与 clone 地址、`pyproject.toml` 的仓库地址、`CHANGELOG.md` 的 compare 链接、`CONTRIBUTING.md` 的 clone 地址，共 18 处）。

Git Bash / macOS / Linux：

```bash
grep -rl "MusicLover2024" --exclude-dir=.git --exclude-dir=out . \
  | xargs sed -i 's/MusicLover2024/新用户名/g'
```

PowerShell：

```powershell
Get-ChildItem -Recurse -File -Include *.md,*.toml |
  Where-Object { $_.FullName -notmatch '\\\.git\\|\\out\\' } |
  ForEach-Object { (Get-Content $_ -Raw) -replace 'MusicLover2024','新用户名' |
    Set-Content $_ -NoNewline }
```

顺手把 `LICENSE` 里的 `Copyright (c) 2026 lab-report-studio contributors` 改成你的名字（或保留集体的写法，看你）。

## 1. 确认没有把私货带进去

```bash
cd lab-report-studio
git status --short            # 应该只有你要公开的文件
git check-ignore -v .lrg.json assets/实验报告模版.docx out/
```

这三样必须被忽略：

| 路径 | 为什么 |
| --- | --- |
| `.lrg.json` | 姓名、学号，可能还有 API Key |
| `assets/实验报告模版.docx` | 学校下发的原件，版权在学校 |
| `out/`、`dist/`、`build/` | 生成物与编译产物 |

再扫一遍有没有真 Key：

```bash
grep -rn "sk-[A-Za-z0-9]\{20,\}" --exclude-dir=.git --exclude-dir=out .
```

（`sk-xxx` 这种占位符出现在文档里是正常的。）

## 2. 本地提交

```bash
git add -A
git add --renormalize .      # 让 .gitattributes 的换行规则生效
git commit -m "feat: 实验报告工作台 2.0.0（安装包 + 自动更新 + 内置模板）"
git branch -M main
```

## 3. 在 GitHub 建空仓库

网页操作：右上角 **+** → **New repository**

- Repository name：`lab-report-studio`
- Description：`实验报告生成器：一句话出 docx、按评分点体检、docx→PDF/MD/HTML，数电实验自动渲染 .circ`
- 选 **Public**
- **不要**勾 Add a README / .gitignore / license（本地已经有，勾了会冲突）

## 4. 推上去

```bash
git remote add origin https://github.com/你的用户名/lab-report-studio.git
git push -u origin main
```

第一次推会要求认证。HTTPS 方式要用 **Personal Access Token** 当密码（GitHub 早就不收账号密码了）：头像 → Settings → Developer settings → Personal access tokens → Tokens (classic) → 勾 `repo` → 生成后复制，粘到密码位置。或者在 GitHub CLI 里 `gh auth login` 走浏览器授权，更省事。

## 5. 仓库设置（建议都开）

| 位置 | 设置 | 理由 |
| --- | --- | --- |
| Settings → General → Topics | `lab-report` `docx` `logisim` `education` `python` `tkinter` | 别人搜索时能找到 |
| Settings → Pages | **要开**：Source 选 `Deploy from a branch`，分支 `main`、目录 `/docs` | `docs/index.html` 就是下载页，开完地址是 `https://musiclover2024.github.io/lab-report-studio/` |
| Settings → Actions → General | Workflow permissions 选 **Read and write** | `release.yml` 要往 Releases 传附件 |
| Settings → Branches | 给 `main` 加保护：要求 CI 通过 | 保险，别把红的合进去 |

CI 在 `.github/workflows/ci.yml`：`test` 这一格（Python 3.12 / Ubuntu）是**必过项**，`compat` 那一组（3.10–3.12 × Ubuntu/Windows）是参考项，红了不挡合并。
发版走 `.github/workflows/release.yml`：推 `v*` 的 tag 就自动出三样东西。

## 6. 发版：推一个 tag 就够

```bash
git tag -a v2.0.0 -m "2.0.0：安装包 + 自动更新 + 内置 6 套模板"
git push origin v2.0.0
```

推上去之后，GitHub Actions 会自动：

1. 跑一遍 `pytest`（不过就不发）；
2. 用 PyInstaller 打出 `dist\LabReportStudio\`，再用 Inno Setup 出安装包；
3. 打绿色版 zip、打 wheel；
4. 建一个 Release，把这三样挂上去：

| 资产 | 给谁 |
| --- | --- |
| `LabReportStudio-Setup-2.0.0.exe` | 普通用户，双击安装 |
| `LabReportStudio-2.0.0-win64.zip` | 不想装 / 放 U 盘的人 |
| `lab_report_studio-2.0.0-py3-none-any.whl` | 已经装了 Python 的人 |

**本地先试一遍**（不想等 CI）：

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1      # 出 exe + zip
# 装了 Inno Setup 再出安装包：
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\installer.iss /DMyVersion=2.0.0
```

## 6.5 发布检查清单（照着打勾）

- [ ] `lrg --version` 是 `2.0.0`，`pyproject.toml` 与 `lrg/__init__.py` 一致
- [ ] `pytest` 全绿
- [ ] `CHANGELOG.md` 有 `[2.0.0]` 一节
- [ ] `docs/index.html` 里的版本号、下载链接指向 `releases/latest`
- [ ] 仓库 Settings → Pages 已开，页面能打开
- [ ] `git tag -a v2.0.0 && git push origin v2.0.0`，等 Actions 绿
- [ ] Release 里三个资产都在；下载安装包在新机器上装一遍
- [ ] 装好的程序启动后，「设置 → 检查更新」提示「已是最新版本」

发布后别人就能：

```bash
pip install https://github.com/<用户名>/lab-report-studio/releases/download/v2.0.0/lab_report_studio-2.0.0-py3-none-any.whl
lrg app
```

## 7. 开源之后要注意的三件事

1. **别把学校的模板和你的报告正文推到公开仓库。** 现在的 `.gitignore` 已经挡住了原件，但如果以后加了别的学科模板，同样要挡。真想让别人看结构，用 `lrg template show` 输出文字版。
2. **API Key 只在本地。** 配置读 `~/.lrg/config.json` 或环境变量 `LRG_API_KEY`，永远不进仓库；`.lrg.example.json` 只是字段示例。
3. **改 LICENSE 前的心理准备。** 现在是 MIT（最宽松）：别人可以拿去商用、不用开源他们的修改。如果你想要求「改了的也要开源」，换成 GPL-3.0；想保留署名但允许商用，Apache-2.0。三条路都比「不写 LICENSE」好——不写等于默认保留所有权利，别人不敢用。

## 附：常见卡点

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `push` 报 `remote contains work that you do not have locally` | 建仓库时勾了 README | `git pull --rebase origin main` 再推 |
| `fatal: not a git repository` | 在上一级目录执行 | `cd lab-report-studio` |
| 中文文件名在 GitHub 显示成乱码 | 浏览器端正常，`git config core.quotepath false` 只是本地显示 | 忽略即可 |
| CI 在 Ubuntu 上失败 | 中文字体缺失导致 PDF 断言差异 | 相关测试应标 `skipif`；提 issue 我来补 |
| 推送被拒 `Authentication failed` | 用了账号密码 | 换 Personal Access Token，见第 4 步 |
