# -*- coding: utf-8 -*-
"""轻量 SNBT 文本工具：不追求完整 AST，够用即可抽取标题/描述/物品。"""
from __future__ import annotations

import re
from typing import Iterator


COLOR_RE = re.compile(r"&[0-9a-fk-or]", re.I)
STR_RE = re.compile(r'"((?:\\.|[^"\\])*)"')


def strip_mc_format(text: str) -> str:
    return COLOR_RE.sub("", text).replace("\\n", "\n").strip()


def unescape(s: str) -> str:
    return (
        s.replace(r"\\\"", '"')
        .replace(r"\\n", "\n")
        .replace(r"\\t", "\t")
        .replace(r"\\\\", "\\")
    )


def iter_quoted_strings(text: str) -> Iterator[str]:
    for m in STR_RE.finditer(text):
        yield unescape(m.group(1))


def extract_field_string(block: str, field: str) -> str | None:
    m = re.search(rf'{field}\s*:\s*"((?:\\.|[^"\\])*)"', block)
    if not m:
        return None
    return strip_mc_format(unescape(m.group(1)))


def extract_description_lines(block: str) -> list[str]:
    """抽取 description: [ "a", "b", ... ] 中的字符串行。"""
    m = re.search(r"description\s*:\s*\[", block)
    if not m:
        return []
    i = m.end()
    depth = 1
    buf: list[str] = []
    n = len(block)
    while i < n and depth > 0:
        ch = block[i]
        if ch == '"':
            j = i + 1
            esc = False
            while j < n:
                c = block[j]
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    break
                j += 1
            raw = block[i + 1 : j]
            line = strip_mc_format(unescape(raw))
            if line:
                buf.append(line)
            i = j + 1
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        i += 1
    return buf


def split_top_level_objects(array_body: str) -> list[str]:
    """把 quests: [ {..}, {..} ] 的 body 按顶层对象切开。"""
    objs: list[str] = []
    depth = 0
    start = None
    in_str = False
    esc = False
    for i, ch in enumerate(array_body):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            continue
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                objs.append(array_body[start : i + 1])
                start = None
    return objs


def extract_array_body(text: str, key: str) -> str | None:
    m = re.search(rf"{re.escape(key)}\s*:\s*\[", text)
    if not m:
        return None
    i = m.end()
    depth = 1
    start = i
    in_str = False
    esc = False
    n = len(text)
    while i < n and depth > 0:
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return text[start:i]
        i += 1
    return None


ITEM_ID_RE = re.compile(
    r'id\s*:\s*"(?P<id>[a-z0-9_.\-]+:[a-z0-9_./\-]+)"',
    re.I,
)


def extract_item_ids(block: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for m in ITEM_ID_RE.finditer(block):
        iid = m.group("id")
        if iid not in seen:
            seen.add(iid)
            out.append(iid)
    return out
