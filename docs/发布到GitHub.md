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

顺手把 `LICENSE` 里的 `Copyright (c) 2026 logisim-report-gen contributors` 改成你的名字（或保留集体的写法，看你）。

## 1. 确认没有把私货带进去

```bash
cd logisim-report-gen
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
git commit -m "feat: 实验报告生成器 1.7.0（含桌面应用与转格式）"
git branch -M main
```

## 3. 在 GitHub 建空仓库

网页操作：右上角 **+** → **New repository**

- Repository name：`logisim-report-gen`
- Description：`实验报告生成器：一句话出 docx、按评分点体检、docx→PDF/MD/HTML，数电实验自动渲染 .circ`
- 选 **Public**
- **不要**勾 Add a README / .gitignore / license（本地已经有，勾了会冲突）

## 4. 推上去

```bash
git remote add origin https://github.com/你的用户名/logisim-report-gen.git
git push -u origin main
```

第一次推会要求认证。HTTPS 方式要用 **Personal Access Token** 当密码（GitHub 早就不收账号密码了）：头像 → Settings → Developer settings → Personal access tokens → Tokens (classic) → 勾 `repo` → 生成后复制，粘到密码位置。或者在 GitHub CLI 里 `gh auth login` 走浏览器授权，更省事。

## 5. 仓库设置（建议都开）

| 位置 | 设置 | 理由 |
| --- | --- | --- |
| Settings → General → Topics | `lab-report` `docx` `logisim` `education` `python` | 别人搜索时能找到 |
| Settings → Pages | 不用开 | 这项目不需要站点 |
| Settings → Actions → General | Workflow permissions 选 Read and write | 以后发 Release 要传附件 |
| Settings → Branches | 给 `main` 加保护：要求 CI 通过 | 保险 |

CI 配置在 `.github/workflows/ci.yml`，推上去就会跑：Ubuntu + Windows × Python 3.9/3.11/3.12，跑完再冒烟执行一次「生成 + 体检」。第一次跑大概率全绿；如果 Windows 那格红了，多半是 `.circ` 渲染找不到 Java，那一步不影响结论。

## 6. 打标签、发 Release

```bash
git tag -a v1.7.0 -m "1.7.0：桌面应用 + 转格式"
git push origin v1.7.0
```

网页：**Releases** → **Draft a new release** → 选 `v1.7.0` → 标题写 `1.7.0` → 说明直接从 `CHANGELOG.md` 粘 1.7.0 那一节 → 把 `dist/logisim_report_gen-1.7.0-py3-none-any.whl` 拖进附件 → Publish。

别人就能：

```bash
pip install https://github.com/你的用户名/logisim-report-gen/releases/download/v1.7.0/logisim_report_gen-1.7.0-py3-none-any.whl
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
| `fatal: not a git repository` | 在上一级目录执行 | `cd logisim-report-gen` |
| 中文文件名在 GitHub 显示成乱码 | 浏览器端正常，`git config core.quotepath false` 只是本地显示 | 忽略即可 |
| CI 在 Ubuntu 上失败 | 中文字体缺失导致 PDF 断言差异 | 相关测试应标 `skipif`；提 issue 我来补 |
| 推送被拒 `Authentication failed` | 用了账号密码 | 换 Personal Access Token，见第 4 步 |
