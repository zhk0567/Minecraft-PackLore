# -*- coding: utf-8 -*-
"""构建本机数据 Wiki 词条（物品 / 生物 / 结构 / 机制说明）。"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from ingest.quests import parse_quests
from ingest.wiki_graph import (
    KNOWN_STRUCTURES,
    VANILLA_DURABILITY,
    collect_recipe_and_loot,
    invert_recipe_graph,
)

_HEX = re.compile(r"^[0-9A-Fa-f]{8,}$")
_SPAWN_EGG = re.compile(r"^(.+)_spawn_egg$")


def _display(name_map: dict[str, str], item_id: str) -> str:
    return name_map.get(item_id) or item_id.split(":")[-1].replace("_", " ")


def _entity_id_from_egg(item_id: str) -> str | None:
    if ":" not in item_id:
        return None
    ns, path = item_id.split(":", 1)
    m = _SPAWN_EGG.match(path)
    if not m:
        return None
    return f"{ns}:{m.group(1)}"


def build_wiki_entities(
    pack_root: Path,
    name_map: dict[str, str],
    max_recipes: int = 20000,
) -> dict[str, Any]:
    recipes, loots = collect_recipe_and_loot(pack_root, max_recipes=max_recipes)
    as_output, as_input = invert_recipe_graph(recipes)
    loot_by_id = {l["loot_id"]: l for l in loots}
    loot_by_item: dict[str, list[str]] = defaultdict(list)
    for l in loots:
        for it in l["items"]:
            loot_by_item[it].append(l["loot_id"])

    quest_docs = parse_quests(pack_root)
    lore_by_item: dict[str, list[dict[str, Any]]] = defaultdict(list)
    lore_pages: list[dict[str, Any]] = []
    mob_hints: dict[str, dict[str, Any]] = {}

    for d in quest_docs:
        kind = d.get("kind")
        refs = d.get("refs") or {}
        if kind == "quest_chapter":
            lore_pages.append(
                {
                    "id": f"lore:{(refs.get('chapter_id') or d['doc_id'])}",
                    "kind": "lore",
                    "title": d.get("title") or "机制说明",
                    "group": refs.get("group") or "",
                    "text": d.get("text") or "",
                    "items": [],
                }
            )
        if kind != "quest":
            continue
        items = refs.get("items") or []
        lore_kv = refs.get("lore_kv") or {}
        snippet = {
            "title": (d.get("title") or "").split(" · ")[-1],
            "group": refs.get("group") or "",
            "chapter": refs.get("chapter") or "",
            "text": (d.get("text") or "")[:800],
            "lore_kv": lore_kv,
        }
        for iid in items:
            if isinstance(iid, str):
                lore_by_item[iid].append(snippet)
                egg_ent = _entity_id_from_egg(iid)
                if egg_ent:
                    mob_hints.setdefault(egg_ent, {"lore_kv": {}, "spawn_egg": iid, "snippets": []})
                    mob_hints[egg_ent]["spawn_egg"] = iid
                    mob_hints[egg_ent]["snippets"].append(snippet)
                    for k, v in lore_kv.items():
                        mob_hints[egg_ent]["lore_kv"].setdefault(k, v)

    # candidate item ids
    item_ids: set[str] = set(name_map.keys())
    item_ids.update(as_output.keys())
    item_ids.update(as_input.keys())
    item_ids.update(lore_by_item.keys())
    item_ids = {i for i in item_ids if isinstance(i, str) and ":" in i and not i.startswith("#")}

    items_out: list[dict[str, Any]] = []
    for iid in sorted(item_ids):
        crafted = as_output.get(iid, [])[:10]
        used_in = as_input.get(iid, [])[:10]
        drops_from = loot_by_item.get(iid, [])[:12]
        lore = lore_by_item.get(iid, [])[:8]
        durability = VANILLA_DURABILITY.get(iid)
        title = _display(name_map, iid)
        # Prefer a short Chinese lore title when lang name is English-only
        if not re.search(r"[\u4e00-\u9fff]", title):
            for sn in lore:
                t = str(sn.get("title") or "").strip()
                if (
                    re.search(r"[\u4e00-\u9fff]", t)
                    and 1 < len(t) <= 8
                    and "：" not in t
                    and not re.search(r"找到|抵达|也许|群系|需要|可以|击败|获得|按下", t)
                ):
                    title = t
                    break
        entry = {
            "id": iid,
            "kind": "item",
            "title": title,
            "durability": durability,
            "crafted_by": crafted,
            "used_in": used_in,
            "loot_tables": drops_from,
            "lore": lore,
            "tags": [],
        }
        # prioritize items that have graph or lore
        if crafted or used_in or lore or drops_from or iid in VANILLA_DURABILITY:
            items_out.append(entry)
        elif iid.startswith("minecraft:") and len(items_out) < 4000:
            items_out.append(entry)

    # Prefer durability / lore / recipe-linked items when capping size
    items_out.sort(
        key=lambda e: (
            0 if e.get("durability") is not None else 1,
            0 if e.get("lore") else 1,
            0 if e.get("crafted_by") or e.get("used_in") else 1,
            e["title"],
        )
    )
    if len(items_out) > 10000:
        items_out = items_out[:10000]

    mobs_out: list[dict[str, Any]] = []
    for eid, hint in sorted(mob_hints.items()):
        egg = hint.get("spawn_egg")
        title = _display(name_map, egg) if egg else _display(name_map, eid)
        if title.endswith("刷怪蛋") or title.endswith(" Spawn Egg"):
            title = title.replace("刷怪蛋", "").replace(" Spawn Egg", "").strip() or eid
        loot_ids = []
        # entity loot table convention
        for cand in (f"{eid.split(':')[0]}:entities/{eid.split(':')[1]}", f"minecraft:entities/{eid.split(':')[-1]}"):
            if cand in loot_by_id:
                loot_ids.append(cand)
        mobs_out.append(
            {
                "id": eid,
                "kind": "mob",
                "title": title,
                "spawn_egg": egg,
                "lore_kv": hint.get("lore_kv") or {},
                "lore": hint.get("snippets") or [],
                "loot_tables": loot_ids,
                "loot_items": (loot_by_id[loot_ids[0]]["items"] if loot_ids else [])[:30],
            }
        )

    structures_out: list[dict[str, Any]] = []
    for sid, meta in KNOWN_STRUCTURES.items():
        loot_resolved = []
        loot_items: list[str] = []
        for lid in meta.get("loot") or []:
            if lid in loot_by_id:
                loot_resolved.append(lid)
                loot_items.extend(loot_by_id[lid]["items"])
            else:
                loot_resolved.append(lid)
        # dedupe loot items
        seen = set()
        uniq_items = []
        for it in loot_items:
            if it not in seen:
                seen.add(it)
                uniq_items.append(it)
        structures_out.append(
            {
                "id": sid,
                "kind": "structure",
                "title": meta["names"][0],
                "aliases": meta["names"],
                "notes": meta.get("notes") or "",
                "mobs": meta.get("mobs") or [],
                "loot_tables": loot_resolved,
                "loot_items": uniq_items[:40],
            }
        )

    # search index
    search: list[dict[str, Any]] = []
    for e in items_out:
        lore_bits = []
        for sn in e.get("lore") or []:
            lore_bits.append(str(sn.get("title") or ""))
            lore_bits.append(str(sn.get("text") or "")[:120])
            for k, v in (sn.get("lore_kv") or {}).items():
                lore_bits.append(f"{k} {v}")
        search.append(
            {
                "id": e["id"],
                "kind": "item",
                "title": e["title"],
                "keywords": f"{e['title']} {e['id']} {' '.join(lore_bits)}",
            }
        )
    for e in mobs_out:
        search.append(
            {
                "id": e["id"],
                "kind": "mob",
                "title": e["title"],
                "keywords": f"{e['title']} {e['id']} {e.get('spawn_egg') or ''}",
            }
        )
    for e in structures_out:
        search.append(
            {
                "id": e["id"],
                "kind": "structure",
                "title": e["title"],
                "keywords": " ".join(e.get("aliases") or [e["title"]]) + " " + e["id"],
            }
        )
    for e in lore_pages:
        search.append(
            {
                "id": e["id"],
                "kind": "lore",
                "title": e["title"],
                "keywords": f"{e['title']} {e.get('group') or ''} {(e.get('text') or '')[:200]}",
            }
        )

    return {
        "version": 2,
        "items": items_out,
        "mobs": mobs_out,
        "structures": structures_out,
        "lore": lore_pages,
        "search": search,
        "stats": {
            "items": len(items_out),
            "mobs": len(mobs_out),
            "structures": len(structures_out),
            "lore": len(lore_pages),
            "recipes": len(recipes),
            "loots": len(loots),
        },
    }


def write_wiki_bundle(bundle: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "wiki_meta.json").write_text(
        json.dumps({"version": bundle["version"], "stats": bundle["stats"]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (out_dir / "wiki_search.json").write_text(
        json.dumps({"entries": bundle["search"]}, ensure_ascii=False),
        encoding="utf-8",
    )
    by_id = {}
    for e in bundle["items"]:
        by_id[e["id"]] = e
    for e in bundle["mobs"]:
        by_id[e["id"]] = e
    for e in bundle["structures"]:
        by_id[e["id"]] = e
    for e in bundle["lore"]:
        by_id[e["id"]] = e
    (out_dir / "wiki_entries.json").write_text(
        json.dumps(by_id, ensure_ascii=False),
        encoding="utf-8",
    )
    # browse lists (lightweight)
    (out_dir / "wiki_browse.json").write_text(
        json.dumps(
            {
                "items": [{"id": e["id"], "title": e["title"]} for e in bundle["items"][:2000]],
                "mobs": [{"id": e["id"], "title": e["title"]} for e in bundle["mobs"]],
                "structures": [{"id": e["id"], "title": e["title"]} for e in bundle["structures"]],
                "lore": [{"id": e["id"], "title": e["title"], "group": e.get("group")} for e in bundle["lore"]],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
