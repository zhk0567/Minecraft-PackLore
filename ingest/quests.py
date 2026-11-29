# -*- coding: utf-8 -*-
"""解析 FTB Quests SNBT → 文档块。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ingest.snbt_util import (
    extract_array_body,
    extract_description_lines,
    extract_field_string,
    extract_item_ids,
    split_top_level_objects,
    strip_mc_format,
)


_HEX_RE = re.compile(r"^[0-9A-Fa-f]{8,}$")


def _is_hex_id(s: str) -> bool:
    return bool(_HEX_RE.match((s or "").strip()))


def _load_chapter_groups(quests_dir: Path) -> dict[str, str]:
    path = quests_dir / "chapter_groups.snbt"
    mapping: dict[str, str] = {}
    if not path.exists():
        return mapping
    text = path.read_text(encoding="utf-8", errors="replace")
    body = extract_array_body(text, "chapter_groups") or ""
    for obj in split_top_level_objects(body):
        gid = extract_field_string(obj, "id")
        title = extract_field_string(obj, "title")
        if gid and title:
            mapping[gid] = title
        if not gid:
            m = re.search(r'id\s*:\s*"?([0-9A-Fa-f]+)"?', obj)
            if m and title:
                mapping[m.group(1)] = title
    return mapping


def _extract_hex_id(block: str) -> str | None:
    """只认 FTB 风格十六进制 id，避免误抓 item id（含冒号）。"""
    m = re.search(r'(?:^|\n)\s*id\s*:\s*"?([0-9A-Fa-f]{8,})"?', block)
    return m.group(1) if m else None


def _readable_title(raw: str | None, filename: str, desc_lines: list[str], fallback: str) -> str:
    t = strip_mc_format(raw or "").strip()
    if t and not _is_hex_id(t) and t != filename and not t.endswith(".snbt"):
        return t
    for line in desc_lines:
        line = line.strip()
        if line and not _is_hex_id(line):
            return line[:80]
    if t and not _is_hex_id(t):
        return t
    return fallback


def _chapter_meta(text: str, groups: dict[str, str], file_stem: str) -> dict[str, str]:
    head = text.split("quests:", 1)[0]
    cid = file_stem
    filename = extract_field_string(head, "filename") or file_stem
    raw_title = extract_field_string(head, "title")
    desc = extract_description_lines(head)
    title = _readable_title(raw_title, filename, desc, "未命名章节")
    group_id = extract_field_string(head, "group") or ""
    if not group_id:
        m = re.search(r'group\s*:\s*"?([0-9A-Fa-f]+)"?', head)
        group_id = m.group(1) if m else ""
    group_title = groups.get(group_id, group_id or "未分组")
    if _is_hex_id(group_title):
        group_title = "未分组"
    return {
        "chapter_id": cid,
        "filename": filename,
        "chapter_title": title,
        "group_id": group_id,
        "group_title": group_title,
    }


def parse_kv_lore(desc_lines: list[str]) -> dict[str, str]:
    """从任务说明中抽「稀有度：」「栖息地：」等可读键值，供词条展示。"""
    out: dict[str, str] = {}
    for line in desc_lines:
        if "：" in line:
            k, v = line.split("：", 1)
        elif ":" in line and not line.strip().startswith("http"):
            k, v = line.split(":", 1)
        else:
            continue
        k, v = k.strip(), v.strip()
        if not k or not v or _is_hex_id(v) or len(k) > 20:
            continue
        if k.lower() in ("id", "uuid", "path", "file"):
            continue
        out[k] = v
    return out


def parse_quests(pack_root: Path) -> list[dict[str, Any]]:
    quests_dir = pack_root / "config" / "ftbquests" / "quests"
    chapters_dir = quests_dir / "chapters"
    docs: list[dict[str, Any]] = []
    if not chapters_dir.exists():
        return docs

    groups = _load_chapter_groups(quests_dir)
    data_path = quests_dir / "data.snbt"
    pack_title = "乌托邦探险之旅"
    if data_path.exists():
        pack_title = extract_field_string(data_path.read_text(encoding="utf-8", errors="replace"), "title") or pack_title

    docs.append(
        {
            "doc_id": "quest:pack_meta",
            "source": "ftbquests",
            "kind": "pack_meta",
            "title": pack_title,
            "text": f"整合包名称：{pack_title}",
            "refs": {"path": str(data_path)},
            "tags": "quest,meta",
        }
    )

    for path in sorted(chapters_dir.glob("*.snbt")):
        text = path.read_text(encoding="utf-8", errors="replace")
        meta = _chapter_meta(text, groups, path.stem)
        chapter_title = meta["chapter_title"]
        group_title = meta["group_title"]

        head = text.split("quests:", 1)[0]
        chapter_desc = extract_description_lines(head)
        chapter_text_parts = [f"分组：{group_title}", f"章节：{chapter_title}"]
        if chapter_desc:
            chapter_text_parts.append("\n".join(chapter_desc))
        docs.append(
            {
                "doc_id": f"quest:chapter:{meta['chapter_id']}",
                "source": "ftbquests",
                "kind": "quest_chapter",
                "title": f"{group_title} · {chapter_title}",
                "text": "\n".join(chapter_text_parts),
                "refs": {
                    "group": group_title,
                    "chapter": chapter_title,
                    "chapter_id": meta["chapter_id"],
                },
                "tags": f"quest,chapter,{group_title}",
            }
        )

        body = extract_array_body(text, "quests") or ""
        for qi, qobj in enumerate(split_top_level_objects(body)):
            qid = _extract_hex_id(qobj) or f"{path.stem}_{qi}"
            raw_qtitle = extract_field_string(qobj, "title") or ""
            desc_lines = extract_description_lines(qobj)
            items = extract_item_ids(qobj)
            if not raw_qtitle and not desc_lines and not items:
                continue
            qtitle = _readable_title(raw_qtitle, "", desc_lines, f"条目 {qi + 1}")

            parts = [f"分组：{group_title}", f"章节：{chapter_title}", f"标题：{qtitle}"]
            if desc_lines:
                parts.append("\n".join(desc_lines))

            lore_kv = parse_kv_lore(desc_lines)
            docs.append(
                {
                    "doc_id": f"quest:{qid}",
                    "source": "ftbquests",
                    "kind": "quest",
                    "title": f"{group_title} · {qtitle}",
                    "text": "\n".join(parts),
                    "refs": {
                        "group": group_title,
                        "chapter": chapter_title,
                        "chapter_id": meta["chapter_id"],
                        "quest_id": qid,
                        "items": items,
                        "lore_kv": lore_kv,
                    },
                    "tags": f"quest,{group_title}",
                }
            )
    return docs
