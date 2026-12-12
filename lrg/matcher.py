"""自然语言目标 → 内置实验的匹配器。

学生一般只会说一句「做个同步模五计数器」或者「异步计数器加译码器那个实验」，
这里用「关键词命中 + 同义词扩展 + 字符重合度」打分，命中不了才退回空白模板。
"""

from __future__ import annotations

import re

from .model import Spec

# 同义词归一：把学生口语映射成知识库里的标准关键词
SYNONYMS: dict[str, list[str]] = {
    "exp01": ["门电路", "与非门", "异或门", "74ls00", "74ls86", "逻辑门", "基本门"],
    "exp02": ["投票", "表决", "多数", "少数服从多数", "一票否决", "三人表决", "表决器"],
    "exp03": ["加法器", "半加", "全加", "进位", "7483", "74183", "算术"],
    "exp04": ["译码器", "138", "数据选择器", "151", "152", "组合逻辑", "最小项", "卡诺图"],
    "exp05": ["信号灯", "交通灯", "指示灯", "故障检测", "报警"],
    "exp06": ["同步计数器", "同步", "模5", "模五", "11011", "序列发生器", "序列信号", "74152"],
    "exp07": ["异步计数器", "异步", "模16", "模十六", "纹波", "行波", "4-16", "译码"],
}

STOP = set("的了和与实现设计做用个一我要请帮我们以及基于通过利用在是能")


def _clean(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").lower())


def _bigrams(text: str) -> set[str]:
    t = _clean(text)
    return {t[i:i + 2] for i in range(len(t) - 1)} if len(t) > 1 else {t}


def score(spec: Spec, goal: str) -> float:
    g = _clean(goal)
    if not g:
        return 0.0
    s = 0.0

    for kw in spec.keywords:
        k = _clean(kw)
        if not k:
            continue
        if k in g:
            s += 6 + len(k)          # 长关键词更有说服力
        elif k[:2] in g:             # 「同步」「异步」这种前缀命中
            s += 3

    for kw in SYNONYMS.get(spec.id, []):
        k = _clean(kw)
        if k and k in g:
            s += 5 + len(k)

    # 标题里的 2-gram 覆盖率，兜底
    tb = _bigrams(spec.title)
    gb = _bigrams(goal)
    if tb:
        s += 10 * len(tb & gb) / len(tb)
    return s


def rank(specs: list[Spec], goal: str) -> list[tuple[float, Spec]]:
    scored = [(score(s, goal), s) for s in specs]
    scored.sort(key=lambda x: (-x[0], x[1].id))
    return scored


def match(specs: list[Spec], goal: str, threshold: float = 8.0) -> Spec | None:
    """命中则返回最匹配的实验，否则 None（调用方走空白模板）。"""
    ranked = rank(specs, goal)
    if ranked and ranked[0][0] >= threshold:
        return ranked[0][1]
    return None
