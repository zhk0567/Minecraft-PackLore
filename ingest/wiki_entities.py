# -*- coding: utf-8 -*-
"""构建本机数据 Wiki 词条（物品 / 生物 / 结构 / 机制说明）。"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from ingest.creative_tabs import (
    classify_item,
    group_items,
    prefer_display_title,
    prefer_lang_name,
    vanilla_name_map,
)
from ingest.quests import parse_quests
from ingest.wiki_graph import (
    KNOWN_STRUCTURES,
    VANILLA_DURABILITY,
    collect_structure_ids,
    collect_recipe_and_loot,
    invert_recipe_graph,
)

_HEX = re.compile(r"^[0-9A-Fa-f]{8,}$")
_SPAWN_EGG = re.compile(r"^(.+)_spawn_egg$")
_IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")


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


def _safe_rel(path: Path, root: Path) -> str:
    rel = path.relative_to(root)
    return str(rel).replace("\\", "/")


def _index_local_images(pack_root: Path) -> dict[str, list[str]]:
    """filename token -> relative image paths under pack root."""
    idx: dict[str, list[str]] = defaultdict(list)
    scan_roots = [
        pack_root / "screenshots",
        pack_root / "kubejs" / "assets",
        pack_root / "kubejs" / "client_scripts",
    ]
    for base in scan_roots:
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if not p.is_file():
                continue
            if p.suffix.lower() not in _IMG_EXTS:
                continue
            try:
                rel = _safe_rel(p, pack_root)
            except Exception:
                continue
            stem = p.stem.lower()
            for token in re.split(r"[^a-z0-9]+", stem):
                if len(token) < 3:
                    continue
                bucket = idx[token]
                if len(bucket) < 6 and rel not in bucket:
                    bucket.append(rel)
    return idx


def _pick_local_images(
    image_index: dict[str, list[str]],
    tokens: list[str],
    cap: int = 3,
    *,
    min_token_len: int = 3,
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in tokens:
        for token in re.split(r"[^a-z0-9]+", (raw or "").lower()):
            if len(token) < min_token_len:
                continue
            for rel in image_index.get(token, []):
                if rel in seen:
                    continue
                seen.add(rel)
                out.append({"kind": "local_file", "path": rel})
                if len(out) >= cap:
                    return out
    return out


def _structure_title_from_id(structure_id: str) -> str:
    tail = structure_id.split(":", 1)[-1]
    last = tail.split("/")[-1]
    return last.replace("_", " ").strip() or tail


_STRUCTURE_FALLBACK_ICONS = (
    "minecraft:chest",
    "minecraft:barrel",
    "minecraft:chiseled_stone_bricks",
    "minecraft:mossy_cobblestone",
    "minecraft:stone_bricks",
    "minecraft:map",
    "minecraft:compass",
    "minecraft:oak_door",
    "minecraft:spawner",
    "minecraft:crafting_table",
)


def _spawn_egg_guesses(entity_id: str) -> list[str]:
    if ":" not in entity_id:
        return []
    ns, path = entity_id.split(":", 1)
    tail = path.split("/")[-1]
    return [f"{ns}:{tail}_spawn_egg", f"minecraft:{tail}_spawn_egg"]


def _structure_icon_candidates(
    structure_id: str,
    meta: dict[str, Any],
    uniq_items: list[str],
    mob_egg_by_entity: dict[str, Any],
) -> list[str]:
    """Prefer spawn/loot/item icons; local_file alone is not usable in miniapp."""
    out: list[str] = []
    seen: set[str] = set()

    def add(value: Any) -> None:
        if not isinstance(value, str) or ":" not in value or value in seen:
            return
        seen.add(value)
        out.append(value)

    for iid in uniq_items[:8]:
        add(iid)
    for mob_id in (meta.get("mobs") or [])[:5]:
        add(mob_egg_by_entity.get(mob_id))
        for egg in _spawn_egg_guesses(str(mob_id)):
            add(egg)
    if ":" in structure_id:
        ns, path = structure_id.split(":", 1)
        tail = path.split("/")[-1]
        add(structure_id)
        add(f"{ns}:{tail}")
        add(f"minecraft:{tail}")
    for fb in _STRUCTURE_FALLBACK_ICONS:
        add(fb)
    return out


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
    local_images = _index_local_images(pack_root)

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

    van = vanilla_name_map(str(pack_root))
    # 原版 jar 常只有 en_us；assets zh_cn 必须盖过英文，避免「Elytra」盖掉「鞘翅」
    merged_names = dict(name_map)
    for iid, zh_name in van.items():
        merged_names[iid] = prefer_lang_name(merged_names.get(iid), zh_name)

    items_out: list[dict[str, Any]] = []
    for iid in sorted(item_ids):
        crafted = as_output.get(iid, [])[:10]
        used_in = as_input.get(iid, [])[:10]
        drops_from = loot_by_item.get(iid, [])[:12]
        lore = lore_by_item.get(iid, [])[:8]
        durability = VANILLA_DURABILITY.get(iid)
        lore_candidates = []
        for sn in lore:
            t = str(sn.get("title") or "").strip()
            if t:
                lore_candidates.append(t)
        title = prefer_display_title(
            iid,
            merged_names.get(iid),
            _display(name_map, iid),
            *lore_candidates[:3],
            name_map=merged_names,
        )
        tab = classify_item(iid)
        entry = {
            "id": iid,
            "kind": "item",
            "title": title,
            "display_name": merged_names.get(iid) or title,
            "tab": tab,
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
        image_refs: list[dict[str, str]] = []
        image_refs.extend(
            _pick_local_images(
                local_images,
                [eid, eid.split(":")[-1], title, title.replace(" ", "_")],
                cap=3,
            )
        )
        if egg:
            image_refs.append({"kind": "item_icon", "id": egg})
        for iid in (loot_by_id[loot_ids[0]]["items"] if loot_ids else [])[:3]:
            if isinstance(iid, str) and ":" in iid:
                image_refs.append({"kind": "item_icon", "id": iid})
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
                "image_refs": image_refs[:8],
            }
        )

    mob_egg_by_entity = {m["id"]: m.get("spawn_egg") for m in mobs_out if m.get("spawn_egg")}
    structure_ids = set(KNOWN_STRUCTURES.keys())
    structure_ids.update(collect_structure_ids(pack_root))

    structures_out: list[dict[str, Any]] = []
    for sid in sorted(structure_ids):
        meta = KNOWN_STRUCTURES.get(sid) or {}
        aliases = [x for x in (meta.get("names") or []) if isinstance(x, str) and x.strip()]
        if not aliases:
            aliases = [_structure_title_from_id(sid), sid]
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
        # item_icon first — miniapp can only render inlined item/local icons, not raw paths
        icon_ids = _structure_icon_candidates(sid, meta, uniq_items, mob_egg_by_entity)
        image_refs: list[dict[str, str]] = [
            {"kind": "item_icon", "id": iid} for iid in icon_ids[:8]
        ]
        image_refs.extend(
            _pick_local_images(
                local_images,
                [sid, sid.split(":")[-1].split("/")[-1], *aliases],
                cap=2,
                min_token_len=5,
            )
        )
        structures_out.append(
            {
                "id": sid,
                "kind": "structure",
                "title": aliases[0],
                "aliases": aliases,
                "notes": meta.get("notes") or "",
                "mobs": meta.get("mobs") or [],
                "loot_tables": loot_resolved,
                "loot_items": uniq_items[:40],
                "image_refs": image_refs[:10],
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
    meta_doc: dict[str, Any] = {"version": bundle["version"], "stats": bundle["stats"]}
    for key in ("pack_name", "pack_version", "instance_name", "mc_version", "built_at"):
        if bundle.get(key) is not None:
            meta_doc[key] = bundle[key]
    (out_dir / "wiki_meta.json").write_text(
        json.dumps(meta_doc, ensure_ascii=False, indent=2),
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
    # browse lists (lightweight) — items include creative-tab groups
    item_rows = [
        {"id": e["id"], "title": e["title"], "tab": e.get("tab")}
        for e in bundle["items"]
    ]
    (out_dir / "wiki_browse.json").write_text(
        json.dumps(
            {
                "items": item_rows[:4000],
                "item_groups": group_items(item_rows, preview=None),
                "block_groups": group_items(item_rows, scope="blocks", preview=None),
                "mobs": [{"id": e["id"], "title": e["title"]} for e in bundle["mobs"]],
                "structures": [{"id": e["id"], "title": e["title"]} for e in bundle["structures"]],
                "lore": [{"id": e["id"], "title": e["title"], "group": e.get("group")} for e in bundle["lore"]],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
