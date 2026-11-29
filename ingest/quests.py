# -*- coding: utf-8 -*-
"""解析 FTB Quests SNBT → 文档块。"""
from __future__ import annotations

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
        # id 有时不带引号
        if not gid:
            import re

            m = re.search(r'id\s*:\s*"?([0-9A-Fa-f]+)"?', obj)
            if m and title:
                mapping[m.group(1)] = title
    return mapping


def _extract_hex_id(block: str) -> str | None:
    """只认 FTB 风格十六进制 id，避免误抓 item id（含冒号）。"""
    import re

    m = re.search(r'(?:^|\n)\s*id\s*:\s*"?([0-9A-Fa-f]{8,})"?', block)
    return m.group(1) if m else None


def _chapter_meta(text: str, groups: dict[str, str], file_stem: str) -> dict[str, str]:
    import re

    # 只用 quests 数组之前的头部，避免误匹配任务/物品字段
    head = text.split("quests:", 1)[0]
    # 章节稳定 id：永远用文件名（SNBT 里的 id 字段常被其它对象污染）
    cid = file_stem
    filename = extract_field_string(head, "filename") or file_stem
    title = extract_field_string(head, "title") or filename
    group_id = extract_field_string(head, "group") or ""
    if not group_id:
        m = re.search(r'group\s*:\s*"?([0-9A-Fa-f]+)"?', head)
        group_id = m.group(1) if m else ""
    group_title = groups.get(group_id, group_id or "未分组")
    return {
        "chapter_id": cid,
        "filename": filename,
        "chapter_title": title,
        "group_id": group_id,
        "group_title": group_title,
    }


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
            "text": f"整合包名称：{pack_title}\n任务进度模式等信息见 data.snbt。",
            "refs": {"path": str(data_path)},
            "tags": "quest,meta",
        }
    )

    for path in sorted(chapters_dir.glob("*.snbt")):
        text = path.read_text(encoding="utf-8", errors="replace")
        meta = _chapter_meta(text, groups, path.stem)
        chapter_title = meta["chapter_title"]
        group_title = meta["group_title"]

        # 章节级文档
        # 章节描述只取头部，避免把整个 quests 数组里的 description 吸进来
        head = text.split("quests:", 1)[0]
        chapter_desc = extract_description_lines(head)
        chapter_text_parts = [
            f"任务分组：{group_title}",
            f"章节：{chapter_title}",
            f"文件：{path.name}",
        ]
        if chapter_desc:
            chapter_text_parts.append("章节描述：\n" + "\n".join(chapter_desc))
        docs.append(
            {
                "doc_id": f"quest:chapter:{meta['chapter_id']}",
                "source": "ftbquests",
                "kind": "quest_chapter",
                "title": f"[{group_title}] {chapter_title}",
                "text": "\n".join(chapter_text_parts),
                "refs": {
                    "path": str(path),
                    "group": group_title,
                    "chapter": chapter_title,
                },
                "tags": f"quest,chapter,{group_title}",
            }
        )

        body = extract_array_body(text, "quests") or ""
        for qi, qobj in enumerate(split_top_level_objects(body)):
            qid = _extract_hex_id(qobj) or f"{path.stem}_{qi}"
            qtitle = extract_field_string(qobj, "title") or ""
            desc_lines = extract_description_lines(qobj)
            items = extract_item_ids(qobj)
            if not qtitle and not desc_lines and not items:
                continue
            if not qtitle:
                qtitle = (desc_lines[0][:40] if desc_lines else f"任务 {qid}")

            parts = [
                f"任务分组：{group_title}",
                f"章节：{chapter_title}",
                f"任务：{qtitle}",
                f"任务ID：{qid}",
            ]
            if desc_lines:
                parts.append("说明：\n" + "\n".join(desc_lines))
            if items:
                parts.append("涉及物品ID：\n" + "\n".join(items))

            # 依赖
            import re

            deps = re.findall(r'dependencies\s*:\s*\[([^\]]*)\]', qobj)
            if deps:
                parts.append("依赖：" + deps[0].strip())

            docs.append(
                {
                    "doc_id": f"quest:{qid}",
                    "source": "ftbquests",
                    "kind": "quest",
                    "title": f"[{group_title}/{chapter_title}] {qtitle}",
                    "text": "\n".join(parts),
                    "refs": {
                        "path": str(path),
                        "group": group_title,
                        "chapter": chapter_title,
                        "quest_id": qid,
                        "items": items,
                    },
                    "tags": f"quest,{group_title}",
                }
            )
    return docs
