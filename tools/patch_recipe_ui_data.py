# -*- coding: utf-8 -*-
"""Patch wiki_entries recipe fields for workstation UI + tag members (no icon rebuild)."""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRIES = ROOT / "data" / "wiki" / "wiki_entries.json"
HEYBOX_ENTRIES = ROOT / "heybox-miniprogram" / "src" / "data" / "wiki_entries.json"
DB = ROOT / "data" / "knowledge.db"

_TAG_ITEM_RE = re.compile(r"(?m)^([#a-z0-9_.-]+:[a-z0-9_./-]+)\s*$", re.I)


def load_tags_from_db() -> dict[str, list[str]]:
    tags: dict[str, list[str]] = {}
    if not DB.exists():
        return tags
    con = sqlite3.connect(DB)
    try:
        rows = con.execute(
            "SELECT doc_id, text FROM documents WHERE doc_id LIKE 'tag:%'"
        ).fetchall()
    finally:
        con.close()
    for doc_id, text in rows:
        tid = str(doc_id or "")
        if tid.startswith("tag:"):
            tid = tid[4:]
        if not tid.startswith("#"):
            continue
        body = str(text or "")
        # Prefer lines after 条目：
        if "条目：" in body:
            body = body.split("条目：", 1)[1]
        members: list[str] = []
        for line in body.splitlines():
            s = line.strip()
            if not s or s.startswith("来源") or s.startswith("标签") or s.startswith("类型"):
                continue
            if s.startswith("#") or (":" in s and " " not in s):
                if s != tid and s not in members:
                    members.append(s)
            if len(members) >= 80:
                break
        if members:
            tags[tid] = members
    return tags


def flatten_tag(
    tag_id: str,
    tags: dict[str, list[str]],
    *,
    limit: int = 24,
    depth: int = 0,
    seen: set[str] | None = None,
) -> list[str]:
    if seen is None:
        seen = set()
    if tag_id in seen or depth > 4:
        return []
    seen.add(tag_id)
    out: list[str] = []
    for mem in tags.get(tag_id) or []:
        if len(out) >= limit:
            break
        if mem.startswith("#"):
            for nested in flatten_tag(mem, tags, limit=limit - len(out), depth=depth + 1, seen=seen):
                if nested not in out:
                    out.append(nested)
        elif ":" in mem and mem not in out:
            out.append(mem)
    return out


def patch_recipe(r: dict, tags: dict[str, list[str]]) -> bool:
    changed = False
    rtype = str(r.get("type") or "")
    ings = list(r.get("ingredients") or [])

    if "smithing" in rtype.lower():
        template = r.get("template")
        base = r.get("base")
        addition = r.get("addition")
        if not (template or base or addition) and len(ings) >= 2:
            # legacy order from old extractor: base, addition, template
            if len(ings) >= 3 and ("template" in str(ings[2]) or "upgrade" in str(ings[2])):
                base, addition, template = ings[0], ings[1], ings[2]
            elif len(ings) >= 3 and ("template" in str(ings[0]) or "upgrade" in str(ings[0])):
                template, base, addition = ings[0], ings[1], ings[2]
            else:
                base = ings[0]
                addition = ings[1] if len(ings) > 1 else None
                template = ings[2] if len(ings) > 2 else None
        ordered = [x for x in (template, base, addition) if x]
        if template and r.get("template") != template:
            r["template"] = template
            changed = True
        if base and r.get("base") != base:
            r["base"] = base
            changed = True
        if addition and r.get("addition") != addition:
            r["addition"] = addition
            changed = True
        if ordered and ings != ordered:
            r["ingredients"] = ordered
            changed = True
        if r.get("slots"):
            r.pop("slots", None)
            changed = True

    needed: list[str] = []
    for ing in r.get("ingredients") or []:
        if isinstance(ing, str) and ing.startswith("#"):
            needed.append(ing)
    for slot in r.get("slots") or []:
        if isinstance(slot, str) and slot.startswith("#") and slot not in needed:
            needed.append(slot)
    for field in ("input", "template", "base", "addition"):
        v = r.get(field)
        if isinstance(v, str) and v.startswith("#") and v not in needed:
            needed.append(v)

    if needed:
        members: dict[str, list[str]] = {}
        for tid in needed:
            flat = flatten_tag(tid, tags)
            if flat:
                members[tid] = flat
        if members and r.get("tag_members") != members:
            r["tag_members"] = members
            changed = True

    return changed


def main() -> None:
    tags = load_tags_from_db()
    print(f"loaded tags: {len(tags)}")
    sample = tags.get("#minecraft:nether_crystals")
    print("nether_crystals:", sample)

    data = json.loads(ENTRIES.read_text(encoding="utf-8"))
    recipes_touched = 0
    entries_touched = 0
    for eid, entry in data.items():
        if not isinstance(entry, dict):
            continue
        entry_changed = False
        for key in ("crafted_by", "used_in"):
            lst = entry.get(key)
            if not isinstance(lst, list):
                continue
            for r in lst:
                if isinstance(r, dict) and patch_recipe(r, tags):
                    recipes_touched += 1
                    entry_changed = True
        if entry_changed:
            entries_touched += 1

    ENTRIES.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if HEYBOX_ENTRIES.parent.exists():
        HEYBOX_ENTRIES.write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        print(f"wrote heybox copy: {HEYBOX_ENTRIES}")

    # sanity checks
    fr = data.get("betternether:flaming_ruby_leggings", {})
    cb = (fr.get("crafted_by") or [None])[0]
    shard = data.get("magic_vibe_decorations:nether_crystal_shard", {})
    sc = (shard.get("crafted_by") or [None])[0]
    print("entries_touched", entries_touched, "recipes_touched", recipes_touched)
    print("flaming_ruby_leggings crafted_by:", json.dumps(cb, ensure_ascii=False)[:500])
    print("nether_crystal_shard crafted_by:", json.dumps(sc, ensure_ascii=False)[:500])


if __name__ == "__main__":
    main()
