# -*- coding: utf-8 -*-
from __future__ import annotations

import re
from typing import Iterable

from app.db import query_terms

_WS = re.compile(r"\s+")
_PUNC = re.compile(r"[，。！？；：、,.!?;:()\[\]{}<>\"'`~@#$%^&*+=|\\/]+")
_STOP = re.compile(r"(有什么|是什么|怎么|如何|哪里|吗|呢|呀|啊|一下|一下子)")

# 常见口语/别名 -> 规范词
_ALIASES: dict[str, list[str]] = {
    "耐久": ["耐久度", "耐久值", "耐久上限", "能用几次", "能撑多久", "会不会坏"],
    "获取": ["获得", "怎么拿", "哪里有", "怎么出", "怎么得", "咋获得", "如何获得"],
    "掉落": ["爆出", "掉啥", "掉什么", "会掉什么"],
    "配方": ["合成", "怎么做", "制作方法", "做法"],
    "结构": ["遗迹", "建筑", "地点", "地牢"],
    "生物": ["怪", "怪物", "mob"],
    "进度": ["主线", "流程", "开荒", "推进", "发展"],
    "任务": ["章节", "quest", "ftb任务"],
}


def normalize_query(q: str) -> str:
    text = (q or "").strip().lower()
    if not text:
        return ""
    text = text.replace("（", "(").replace("）", ")")
    text = text.replace("＋", "+").replace("－", "-").replace("：", ":")
    text = _PUNC.sub(" ", text)
    text = _WS.sub(" ", text).strip()
    return text


def _iter_alias_expansion(tokens: Iterable[str]) -> Iterable[str]:
    for token in tokens:
        yield token
        for canon, aliases in _ALIASES.items():
            if token == canon or token in aliases:
                yield canon
                for a in aliases:
                    yield a


def expand_query_variants(q: str, max_variants: int = 12) -> list[str]:
    base = normalize_query(q)
    if not base:
        return []
    raw_terms = query_terms(base)
    expanded_terms = list(dict.fromkeys(_iter_alias_expansion(raw_terms)))

    variants: list[str] = []
    seen: set[str] = set()

    def _push(v: str) -> None:
        v = normalize_query(v)
        if not v or v in seen:
            return
        seen.add(v)
        variants.append(v)

    _push(q)
    _push(base)
    compact = _STOP.sub(" ", base)
    compact = _WS.sub(" ", compact).strip()
    if compact and compact != base:
        _push(compact)
    if expanded_terms:
        _push(" ".join(expanded_terms[:8]))
        for t in expanded_terms[:8]:
            _push(t)
    if len(base) > 2:
        _push(base.replace("怎么", "").replace("如何", "").replace("吗", "").strip())
    return variants[:max_variants]


def lookup_terms(q: str, max_terms: int = 12) -> list[str]:
    variants = expand_query_variants(q, max_variants=8)
    terms: list[str] = []
    seen: set[str] = set()
    for v in variants:
        for t in query_terms(v):
            if t and t not in seen:
                seen.add(t)
                terms.append(t)
                if len(terms) >= max_terms:
                    return terms
    # 补充单字中文，覆盖“弩耐久度”这类短问法
    for ch in normalize_query(q):
        if not ("\u4e00" <= ch <= "\u9fff"):
            continue
        if ch not in seen:
            seen.add(ch)
            terms.append(ch)
            if len(terms) >= max_terms:
                return terms
    return terms
