"""离线脚手架：没有大模型 API 时，也要能出一份「能直接往里面填的模板」。

它不写空话，而是**把每一节该写什么摆出来**：该列的表先列好表头，该给的公式位
留出公式块，需要实测的地方写【待补：…】。学生照着填就能交，模型的角色变成
「帮你把占位符扩写成句子」。
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import SectionDef, profiles, sections_for


@dataclass
class Ctx:
    title: str
    goal: str
    course: str = ""
    profile: str = "engineering"
    lab_no: str = ""

    @property
    def name(self) -> str:
        return self.title or self.goal or "本次实验"


def _p(text: str) -> dict:
    return {"t": "p", "text": text}


def _list(items: list[str]) -> dict:
    return {"t": "list", "items": items}


def _formula(text: str) -> dict:
    return {"t": "formula", "text": text}


def _table(caption: str, headers: list[str], rows: list[list[str]]) -> dict:
    return {"t": "table", "caption": caption, "headers": headers, "rows": rows}


def _note(text: str) -> dict:
    return {"t": "note", "text": text}


# ------------------------------------------------------------------ 各章节脚本
def _purpose(c: Ctx, sec: SectionDef) -> list[dict]:
    return [
        _p(f"本次实验围绕「{c.name}」展开，具体目标如下："),
        _list([
            f"掌握【待补：本实验涉及的方法/器件/操作】，理解其适用条件；",
            f"完成【待补：要设计或测量的对象】，并验证其是否满足指标要求；",
            f"能对结果做误差或性能分析，说明偏差来源与改进方向。",
        ]),
        _note("目的写三条即可，每条都以动词开头（掌握/完成/验证/分析），不要写意义和背景。"),
    ]


def _principle(c: Ctx, sec: SectionDef) -> list[dict]:
    return [
        _p(f"【待补：{c.name} 的理论依据一段话】说明所依据的定律或器件特性，"
           f"并给出后文计算要用到的关系式。"),
        _formula("【待补：核心公式，例如  Y = A·B + A'·C 】"),
        _p("式中符号含义：【待补：逐个说明符号与单位】。"),
        _note("原理这一节只写「后面会用到的」，与本实验无关的推导一律不写。"),
    ]


def _apparatus(c: Ctx, sec: SectionDef) -> list[dict]:
    return [
        _p("实验所用仪器与器材如下表，型号与精度直接决定误差分析怎么写，务必写全。"),
        _table(f"{c.name} 仪器清单",
               ["名称", "型号/规格", "量程或精度", "数量"],
               [["【待补】", "【待补】", "【待补】", "1"],
                ["【待补】", "【待补】", "【待补】", "1"]]),
    ]


def _content(c: Ctx, sec: SectionDef) -> list[dict]:
    return [
        _p(f"按下列顺序完成「{c.name}」，每一步都记录关键参数与观察到的现象。"),
        _list([
            "【待补：准备/检查】——开始前的状态确认（零点/基线/初始读数），记录初始读数；",
            "【待补：第一组操作】——设置什么、观察到什么、记录哪几个数；",
            "【待补：第二组操作】——改变哪个量，为什么这样改；",
            "【待补：重复与对照】——重复次数、对照组的设置；",
            "【待补：收尾】——数据保存位置、仪器复位。",
        ]),
        _note("步骤要写到别人照着能复现，含具体数值、档位、时间，不写「适当调节」这种话。"),
    ]


def _data(c: Ctx, sec: SectionDef) -> list[dict]:
    return [
        _p("原始数据按下表记录（保留到仪器最小分度），随后给出计算示例。"),
        _table(f"{c.name} 原始数据",
               ["序号", "自变量", "测量值1", "测量值2", "平均值"],
               [["1", "【待补】", "", "", ""],
                ["2", "【待补】", "", "", ""],
                ["3", "【待补】", "", "", ""]]),
        _p("计算示例：以第 1 组为例，代入公式得【待补：计算过程与结果】，"
           "相对误差【待补】%。"),
        _note("数据表不要只有数字，表头要带单位；异常点单独说明，不要悄悄删掉。"),
    ]


def _problems(c: Ctx, sec: SectionDef) -> list[dict]:
    return [
        _p("实验中遇到的问题及处理过程："),
        _list([
            "现象：【待补：看到什么异常】；定位：【待补：怎么查的】；"
            "原因：【待补】；处理：【待补：改了什么参数/接法】。",
            "现象：【待补】；定位：【待补】；原因：【待补】；处理：【待补】。",
        ]),
        _p("误差来源分析：系统误差主要来自【待补：仪器/方法】，随机误差量级约【待补】，"
           "改进办法是【待补】。"),
        _note("问题写「现象→定位→原因→处理」四段式，一条问题一段，别写「操作不熟练」。"),
    ]


def _summary(c: Ctx, sec: SectionDef) -> list[dict]:
    return [
        _p(f"结论：本次「{c.name}」达到/未达到实验目的是因为【待补：用前面的数据说话】。"),
        _list([
            "关键结果：【待补：测量值/性能指标 + 与理论值的偏差】；",
            "结论：【待补：一句话回答实验目的里的问题】；",
            "收获：【待补：具体到方法或工具，不写「收获很大」】。",
        ]),
        _note("心得分三条以内，每条都要能被正文的数据支撑。"),
    ]


def _method(c: Ctx, sec: SectionDef) -> list[dict]:
    return [
        _p("研究方法：【待补：问卷/访谈/观察/文献，为什么选它】。"),
        _list([
            "抽样方式：【待补：随机/分层/便利，样本框是什么】；",
            "样本量：【待补】份，有效【待补】份，有效率【待补】%；",
            "工具与流程：【待补：问卷结构、访谈提纲、编码方式】。",
        ]),
    ]


def _reagents(c: Ctx, sec: SectionDef) -> list[dict]:
    return [
        _p("仪器与试剂清单（浓度、纯度必须写全，否则后文计量站不住）："),
        _table(f"{c.name} 试剂与仪器",
               ["名称", "规格/浓度", "用量", "备注"],
               [["【待补】", "【待补】", "【待补】", ""],
                ["【待补】", "【待补】", "【待补】", ""]]),
    ]


_SCRIPTS = {
    "purpose": _purpose,
    "principle": _principle,
    "apparatus": _apparatus,
    "reagents": _reagents,
    "content": _content,
    "method": _method,
    "data": _data,
    "problems": _problems,
    "summary": _summary,
}


def scaffold_section(ctx: Ctx, sec: SectionDef) -> list[dict]:
    """给一个章节生成脚手架块；未知章节用「通用三段式」。"""
    fn = _SCRIPTS.get(sec.key)
    if fn:
        return fn(ctx, sec)
    return [
        _p(f"【待补：{sec.cn} 的第一段——先给结论或依据】。"),
        _list(["【待补：要点一】", "【待补：要点二】"]),
        _note(sec.hint or "按「依据 → 过程 → 结果」组织。" ),
    ]


def scaffold_all(ctx: Ctx, sections: list[SectionDef]) -> dict[str, list[dict]]:
    return {sec.key: scaffold_section(ctx, sec) for sec in sections}


def guess_ctx(goal: str, title: str = "", profile: str | None = None,
              course: str = "") -> Ctx:
    from .model import detect_profile
    prof = profile or detect_profile(goal)
    return Ctx(
        title=title or goal.strip().rstrip("。"),
        goal=goal,
        course=course or profiles().get(prof, {}).get("course", ""),
        profile=prof,
    )


def sections_of(profile: str) -> list[SectionDef]:
    return sections_for(profile)
