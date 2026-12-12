# 参与贡献

先看 [README](README.md)，里面有完整的用法与设计取舍。下面是改代码前需要知道的几件事。

## 跑起来

```bash
git clone https://github.com/MusicLover2024/logisim-report-gen.git
cd logisim-report-gen
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev,export]"
pytest -q
```

`export` 是可选的（PDF/PNG 导出要 PyMuPDF），不装也能跑全部生成与体检功能，相关测试会自动跳过。

## 提 PR 前

1. `pytest -q` 全绿（现在是 64 条）。
2. 新行为要有测试。这个仓库的测试都是「跑真的」——真的生成 docx 再用 `python-docx` 读回来断言，不 mock。
3. 用户体验上的改动，请顺带更新 README 对应段落；版本号与 `CHANGELOG.md` 一起动。
4. 提交信息写清楚「改了什么 + 为什么」，中英文都行。

## 代码地图

| 文件 | 职责 |
| --- | --- |
| `lrg/cli.py` | 所有子命令与参数，唯一的入口 |
| `lrg/model.py` | 数据结构：`Spec`、`SectionDef`、内置实验库、学科预设 |
| `lrg/tpl.py` | 读老师模板：表格里哪行是哪一节 |
| `lrg/build.py` | 往模板里填字、插图、加表格 |
| `lrg/writers.py` / `ai.py` | 离线骨架 / 大模型改写（共用同一套块结构） |
| `lrg/audit.py` | 体检打分 |
| `lrg/readback.py` | 把 docx 读回来、定位章节、原地写回 |
| `lrg/convert.py` | docx → PDF/MD/HTML/TXT/PNG |
| `lrg/gui.py` / `lrg/jobs.py` | 桌面应用与子进程作业 |
| `lrg/web/` | 浏览器工作台（标准库 http.server） |
| `lrg/java/` | `.circ` 渲染器源码，首次使用时自动编译 |

## 别提交这些东西

- `assets/实验报告模版.docx`：学校下发的原件，版权不在我们这边，`.gitignore` 已挡住。
- `.lrg.json`：里面有姓名学号，可能还有 API Key。
- `out/`、`dist/`、`build/`：生成物。

如果不小心加进了暂存区，`git restore --staged <file>` 撤掉即可；已经进了历史就要改写历史，不如趁早。

## 想加一门学科？

不用改代码：写一个 JSON（照 [examples/profiles_chem.json](examples/profiles_chem.json) 抄），然后

```bash
lrg gen --goal "……" --profile chem --profile-file 我的学科.json
```

章节名、字数下限、关键词都在这个文件里。真觉得通用，欢迎提 PR 进 `lrg/data/profiles.json`。

## 报告 bug

附上三样：`lrg --version`、能复现的最小命令、`out/_app_error.log` 或终端输出。有 `.circ`/模板能脱敏后一起给最好——大多数问题出在模板结构上。
