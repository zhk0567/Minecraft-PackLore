# -*- coding: utf-8 -*-
"""从 jar/数据包抽取结构化配方边与战利品表。"""
from __future__ import annotations

import json
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterator


def _recipe_id_from_path(path: str) -> str:
    parts = path.replace("\\", "/").split("/")
    try:
        di = parts.index("data")
        ns = parts[di + 1]
        sub = parts[di + 3 :]
        if not sub:
            return path
        name = "/".join(sub)
        if name.endswith(".json"):
            name = name[:-5]
        return f"{ns}:{name}"
    except Exception:
        return path


def _loot_id_from_path(path: str) -> str:
    parts = path.replace("\\", "/").split("/")
    try:
        di = parts.index("data")
        ns = parts[di + 1]
        # data/ns/loot_tables/...
        li = parts.index("loot_tables")
        name = "/".join(parts[li + 1 :])
        if name.endswith(".json"):
            name = name[:-5]
        return f"{ns}:{name}"
    except Exception:
        return path


def _as_item(obj: Any) -> str | None:
    if isinstance(obj, str) and ":" in obj:
        return obj
    if isinstance(obj, dict):
        for k in ("item", "id", "result"):
            v = obj.get(k)
            if isinstance(v, str) and ":" in v:
                return v
            if isinstance(v, dict):
                got = _as_item(v)
                if got:
                    return got
    return None


def _ingredient_ref(obj: Any) -> str | None:
    """Normalize ingredient / key value to item id or #tag (first alternative)."""
    if isinstance(obj, list):
        for x in obj:
            got = _ingredient_ref(x)
            if got:
                return got
        return None
    if isinstance(obj, str):
        s = obj.strip()
        if not s:
            return None
        if s.startswith("#"):
            return s
        if ":" in s:
            return s
        return None
    if isinstance(obj, dict):
        tag = obj.get("tag")
        if isinstance(tag, str) and tag.strip():
            tag = tag.strip()
            return tag if tag.startswith("#") else f"#{tag}"
        return _as_item(obj)
    return None


def _extract_key_map(data: dict[str, Any]) -> dict[str, str] | None:
    raw = data.get("key")
    if not isinstance(raw, dict) or not raw:
        return None
    out: dict[str, str] = {}
    for k, v in raw.items():
        ref = _ingredient_ref(v)
        if ref:
            out[str(k)] = ref
    return out or None


def _collect_ingredients(data: dict[str, Any]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()

    def add(x: Any) -> None:
        if isinstance(x, list):
            for i in x:
                add(i)
            return
        ref = _ingredient_ref(x)
        if ref and ref not in seen:
            seen.add(ref)
            out.append(ref)

    rtype = str(data.get("type") or "")
    # Smithing table order: template → base → addition
    if "smithing" in rtype.lower():
        for field in ("template", "base", "addition"):
            if field in data:
                add(data[field])
        if "ingredients" in data:
            add(data["ingredients"])
        if "ingredient" in data:
            add(data["ingredient"])
        return out

    if "key" in data and isinstance(data["key"], dict):
        for v in data["key"].values():
            add(v)
    if "ingredients" in data:
        add(data["ingredients"])
    if "ingredient" in data:
        add(data["ingredient"])
    if "base" in data:
        add(data["base"])
    if "addition" in data:
        add(data["addition"])
    if "template" in data:
        add(data["template"])
    return out


def _collect_slot_ingredients(data: dict[str, Any]) -> list[str] | None:
    """Preserve shapeless ingredient order (incl. empties skipped) for grid fill."""
    raw = data.get("ingredients")
    if not isinstance(raw, list) or not raw:
        return None
    slots: list[str] = []
    for x in raw[:9]:
        ref = _ingredient_ref(x)
        if ref:
            slots.append(ref)
    return slots or None


def _collect_results(data: dict[str, Any]) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []
    result = data.get("result") or data.get("output") or data.get("results")
    if isinstance(result, list):
        for r in result:
            it = _as_item(r)
            if it:
                cnt = 1
                if isinstance(r, dict):
                    cnt = int(r.get("count") or 1)
                out.append((it, cnt))
    else:
        it = _as_item(result)
        if it:
            cnt = 1
            if isinstance(result, dict):
                cnt = int(result.get("count") or 1)
            out.append((it, cnt))
    return out


def _smithing_fields(data: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for field in ("template", "base", "addition"):
        ref = _ingredient_ref(data.get(field))
        if ref:
            out[field] = ref
    return out


def _tag_id_from_path(path: str) -> str | None:
    parts = path.replace("\\", "/").split("/")
    try:
        di = parts.index("data")
        ns = parts[di + 1]
        ti = parts.index("tags")
        # data/ns/tags/items/foo.json  or tags/blocks/...
        rest = parts[ti + 2 :]
        if not rest:
            return None
        name = "/".join(rest)
        if name.endswith(".json"):
            name = name[:-5]
        if not name:
            return None
        return f"#{ns}:{name}"
    except Exception:
        return None


def _parse_tag_values(data: dict[str, Any]) -> list[str]:
    raw = data.get("values")
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for v in raw[:80]:
        if isinstance(v, str) and v.strip():
            s = v.strip()
            if s.startswith("#") or ":" in s:
                out.append(s)
        elif isinstance(v, dict):
            vid = v.get("id")
            if isinstance(vid, str) and vid.strip():
                s = vid.strip()
                if s.startswith("#") or ":" in s:
                    out.append(s)
    return out


def extract_recipe_edges(data: dict[str, Any], recipe_id: str) -> dict[str, Any] | None:
    results = _collect_results(data)
    ings = _collect_ingredients(data)
    if not results and not ings:
        return None
    rtype = str(data.get("type") or "unknown")
    pattern = data.get("pattern") if isinstance(data.get("pattern"), list) else None
    key = _extract_key_map(data)
    # Only shapeless-style ingredient arrays become craft-grid slots — never smithing/cooking.
    slots = None
    low = rtype.lower()
    if "smithing" not in low and not any(
        x in low for x in ("smelting", "blasting", "smoking", "campfire", "stonecutting")
    ):
        slots = _collect_slot_ingredients(data)
    edge: dict[str, Any] = {
        "recipe_id": recipe_id,
        "type": rtype,
        "results": [{"item": i, "count": c} for i, c in results],
        "ingredients": ings,
        "pattern": pattern,
        "key": key,
    }
    if slots and not pattern:
        edge["slots"] = slots
    # Common single-input cooking / cutting fields for simple visuals
    single = _ingredient_ref(data.get("ingredient"))
    if single:
        edge["input"] = single
    smith = _smithing_fields(data)
    if smith:
        edge.update(smith)
        # Prefer explicit smithing order even if ingredients were empty
        ordered = [smith[k] for k in ("template", "base", "addition") if k in smith]
        if ordered:
            edge["ingredients"] = ordered
    return edge


def _walk_loot_entries(node: Any, acc: list[str], depth: int = 0) -> None:
    if depth > 12 or node is None:
        return
    if isinstance(node, list):
        for x in node[:80]:
            _walk_loot_entries(x, acc, depth + 1)
        return
    if not isinstance(node, dict):
        return
    name = node.get("name")
    if isinstance(name, str) and ":" in name and name not in acc:
        acc.append(name)
    for key in ("entries", "children", "pools", "functions"):
        if key in node:
            _walk_loot_entries(node[key], acc, depth + 1)


def extract_loot_summary(data: dict[str, Any], loot_id: str) -> dict[str, Any]:
    items: list[str] = []
    _walk_loot_entries(data, items)
    return {"loot_id": loot_id, "items": items[:60], "type": str(data.get("type") or "")}


def _iter_pack_jars(pack_root: Path) -> Iterator[Path]:
    mods = pack_root / "mods"
    if mods.exists():
        yield from sorted(mods.glob("*.jar"))


def _structure_id_from_path(path: str) -> str:
    parts = path.replace("\\", "/").split("/")
    try:
        di = parts.index("data")
        ns = parts[di + 1]
        wi = parts.index("worldgen")
        if parts[wi + 1] != "structure":
            return ""
        name = "/".join(parts[wi + 2 :])
        if name.endswith(".json"):
            name = name[:-5]
        if not name:
            return ""
        return f"{ns}:{name}"
    except Exception:
        return ""


def collect_structure_ids(pack_root: Path, max_structures: int = 20000) -> set[str]:
    """Collect structure ids from local pack jars/datapacks/kubejs data."""
    found: set[str] = set()

    def add_from_norm(norm: str) -> None:
        if len(found) >= max_structures:
            return
        if "/worldgen/structure/" not in norm:
            return
        sid = _structure_id_from_path(norm)
        if sid:
            found.add(sid)

    for jar in _iter_pack_jars(pack_root):
        if len(found) >= max_structures:
            break
        try:
            zf = zipfile.ZipFile(jar, "r")
        except Exception:
            continue
        with zf:
            for name in zf.namelist():
                if not name.endswith(".json") or not name.replace("\\", "/").startswith("data/"):
                    continue
                add_from_norm(name.replace("\\", "/"))
                if len(found) >= max_structures:
                    break

    for extra in (pack_root / "kubejs" / "data", pack_root / "datapacks"):
        if not extra.exists():
            continue
        for path in extra.rglob("*.json"):
            if len(found) >= max_structures:
                break
            norm = path.as_posix()
            if "/worldgen/structure/" not in norm:
                continue
            try:
                rel = path.relative_to(extra).as_posix()
            except Exception:
                continue
            add_from_norm("data/" + rel)
        if len(found) >= max_structures:
            break

    return found


def collect_item_tags(
    pack_root: Path,
    max_tags: int = 20000,
) -> dict[str, list[str]]:
    """Collect #namespace:path → member item/tag ids from jars and datapacks."""
    tags: dict[str, list[str]] = {}

    def handle_tag(norm: str, data: dict[str, Any]) -> None:
        if len(tags) >= max_tags:
            return
        if "/tags/" not in norm:
            return
        # Prefer item tags; still accept blocks/other for recipe refs
        tid = _tag_id_from_path(norm)
        if not tid or tid in tags:
            return
        values = _parse_tag_values(data)
        if values:
            tags[tid] = values

    for jar in _iter_pack_jars(pack_root):
        if len(tags) >= max_tags:
            break
        try:
            zf = zipfile.ZipFile(jar, "r")
        except Exception:
            continue
        with zf:
            for name in zf.namelist():
                if not name.endswith(".json") or not name.replace("\\", "/").startswith("data/"):
                    continue
                norm = name.replace("\\", "/")
                if "/tags/" not in norm:
                    continue
                try:
                    data = json.loads(zf.read(name).decode("utf-8", errors="replace"))
                except Exception:
                    continue
                if isinstance(data, dict):
                    handle_tag(norm, data)

    for extra in (pack_root / "kubejs" / "data", pack_root / "datapacks"):
        if not extra.exists() or len(tags) >= max_tags:
            continue
        for path in extra.rglob("*.json"):
            if len(tags) >= max_tags:
                break
            norm = path.as_posix()
            if "/tags/" not in norm:
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            if isinstance(data, dict):
                handle_tag("data/" + path.relative_to(extra).as_posix(), data)

    return tags


def _flatten_tag_members(
    tag_id: str,
    tags: dict[str, list[str]],
    *,
    limit: int = 24,
    depth: int = 0,
    seen: set[str] | None = None,
) -> list[str]:
    """Resolve tag → concrete item ids (follow nested #tags lightly)."""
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
            for nested in _flatten_tag_members(mem, tags, limit=limit - len(out), depth=depth + 1, seen=seen):
                if nested not in out:
                    out.append(nested)
                if len(out) >= limit:
                    break
        elif ":" in mem and mem not in out:
            out.append(mem)
    return out


def attach_tag_members(
    recipes: list[dict[str, Any]],
    tags: dict[str, list[str]],
) -> None:
    """Annotate recipes in-place with tag_members for UI (icon + optional list)."""
    for r in recipes:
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
        if not needed:
            continue
        members: dict[str, list[str]] = {}
        for tid in needed:
            flat = _flatten_tag_members(tid, tags)
            if flat:
                members[tid] = flat
        if members:
            r["tag_members"] = members


def collect_recipe_and_loot(
    pack_root: Path,
    max_recipes: int = 25000,
    max_loots: int = 8000,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    recipes: list[dict[str, Any]] = []
    loots: list[dict[str, Any]] = []
    seen_r: set[str] = set()
    seen_l: set[str] = set()

    def handle_recipe(norm: str, data: dict[str, Any]) -> None:
        if len(recipes) >= max_recipes:
            return
        rid = _recipe_id_from_path(norm)
        if rid in seen_r:
            return
        edge = extract_recipe_edges(data, rid)
        if not edge:
            return
        seen_r.add(rid)
        recipes.append(edge)

    def handle_loot(norm: str, data: dict[str, Any]) -> None:
        if len(loots) >= max_loots:
            return
        lid = _loot_id_from_path(norm)
        if lid in seen_l:
            return
        seen_l.add(lid)
        loots.append(extract_loot_summary(data, lid))

    for jar in _iter_pack_jars(pack_root):
        if len(recipes) >= max_recipes and len(loots) >= max_loots:
            break
        try:
            zf = zipfile.ZipFile(jar, "r")
        except Exception:
            continue
        with zf:
            for name in zf.namelist():
                if not name.endswith(".json") or not name.replace("\\", "/").startswith("data/"):
                    continue
                norm = name.replace("\\", "/")
                try:
                    data = json.loads(zf.read(name).decode("utf-8", errors="replace"))
                except Exception:
                    continue
                if not isinstance(data, dict):
                    continue
                if "/recipes/" in norm:
                    handle_recipe(norm, data)
                elif "/loot_tables/" in norm:
                    handle_loot(norm, data)

    for extra in (pack_root / "kubejs" / "data", pack_root / "datapacks"):
        if not extra.exists():
            continue
        for path in extra.rglob("*.json"):
            norm = path.as_posix()
            try:
                data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            if "/recipes/" in norm:
                handle_recipe("data/" + path.relative_to(extra).as_posix(), data)
            elif "/loot_tables/" in norm:
                handle_loot("data/" + path.relative_to(extra).as_posix(), data)

    # Attach tag members for recipe UI (icon + optional member links)
    try:
        tags = collect_item_tags(pack_root)
        attach_tag_members(recipes, tags)
    except Exception:
        pass

    return recipes, loots


def _slim_recipe_edge(r: dict[str, Any]) -> dict[str, Any]:
    slim: dict[str, Any] = {
        "recipe_id": r["recipe_id"],
        "type": r["type"],
        "results": r["results"],
        "ingredients": r["ingredients"][:24],
        "pattern": r.get("pattern"),
        "key": r.get("key"),
    }
    if r.get("slots"):
        slim["slots"] = r["slots"][:9]
    if r.get("input"):
        slim["input"] = r["input"]
    for field in ("template", "base", "addition"):
        if r.get(field):
            slim[field] = r[field]
    tm = r.get("tag_members")
    if isinstance(tm, dict) and tm:
        slim["tag_members"] = {
            str(k): [str(x) for x in (v or [])[:24]]
            for k, v in list(tm.items())[:16]
            if isinstance(v, list)
        }
    return slim


def invert_recipe_graph(recipes: list[dict[str, Any]]) -> tuple[dict[str, list], dict[str, list]]:
    """item -> recipes that output it; item -> recipes that consume it."""
    as_output: dict[str, list] = defaultdict(list)
    as_input: dict[str, list] = defaultdict(list)
    for r in recipes:
        slim = _slim_recipe_edge(r)
        for res in r["results"]:
            as_output[res["item"]].append(slim)
        linked: set[str] = set()
        for ing in r["ingredients"]:
            if ing.startswith("#"):
                for mem in (r.get("tag_members") or {}).get(ing) or []:
                    if not mem.startswith("#") and mem not in linked:
                        linked.add(mem)
                        as_input[mem].append(slim)
                continue
            if ing not in linked:
                linked.add(ing)
                as_input[ing].append(slim)
    return as_output, as_input


# 常见原版结构 ↔ 相关战利品 / 生物（本机缺映射时的兜底，不编造掉落明细）
KNOWN_STRUCTURES: dict[str, dict[str, Any]] = {
    "minecraft:fortress": {
        "names": ["下界要塞", "地狱要塞", "nether fortress"],
        "loot": ["minecraft:chests/nether_bridge"],
        "mobs": ["minecraft:blaze", "minecraft:wither_skeleton", "minecraft:zombified_piglin", "minecraft:magma_cube"],
        "notes": "生成于下界，含烈焰人刷怪笼与堡垒走廊。",
    },
    "minecraft:bastion_remnant": {
        "names": ["猪灵堡垒", "堡垒遗迹"],
        "loot": [
            "minecraft:chests/bastion_treasure",
            "minecraft:chests/bastion_other",
            "minecraft:chests/bastion_bridge",
            "minecraft:chests/bastion_hoglin_stable",
        ],
        "mobs": ["minecraft:piglin", "minecraft:piglin_brute", "minecraft:hoglin"],
        "notes": "下界堡垒遗迹。",
    },
    "minecraft:village": {
        "names": ["村庄"],
        "loot": ["minecraft:chests/village/village_weaponsmith"],
        "mobs": ["minecraft:villager", "minecraft:iron_golem"],
        "notes": "主世界村庄。",
    },
    "minecraft:stronghold": {
        "names": ["要塞", "末地传送门房间"],
        "loot": ["minecraft:chests/stronghold_corridor", "minecraft:chests/stronghold_crossing", "minecraft:chests/stronghold_library"],
        "mobs": ["minecraft:silverfish"],
        "notes": "主世界地下要塞。",
    },
    "minecraft:monument": {
        "names": ["海底神殿", "海底寺庙"],
        "loot": [],
        "mobs": ["minecraft:guardian", "minecraft:elder_guardian"],
        "notes": "深海神殿。",
    },
    "minecraft:mansion": {
        "names": ["林地府邸"],
        "loot": ["minecraft:chests/woodland_mansion"],
        "mobs": ["minecraft:evoker", "minecraft:vindicator"],
        "notes": "黑森林府邸。",
    },
    "minecraft:ancient_city": {
        "names": ["远古城市"],
        "loot": ["minecraft:chests/ancient_city", "minecraft:chests/ancient_city_ice_box"],
        "mobs": ["minecraft:warden"],
        "notes": "深暗之域远古城市。",
    },
}


# 常见物品耐久（原版工具/装备；模组以本机组件为准，缺省不填）
VANILLA_DURABILITY: dict[str, int] = {
    "minecraft:elytra": 432,
    "minecraft:bow": 384,
    "minecraft:crossbow": 465,
    "minecraft:shield": 336,
    "minecraft:trident": 250,
    "minecraft:fishing_rod": 64,
    "minecraft:shears": 238,
    "minecraft:flint_and_steel": 64,
    "minecraft:carrot_on_a_stick": 25,
    "minecraft:warped_fungus_on_a_stick": 100,
    "minecraft:diamond_sword": 1561,
    "minecraft:diamond_pickaxe": 1561,
    "minecraft:diamond_axe": 1561,
    "minecraft:diamond_shovel": 1561,
    "minecraft:diamond_hoe": 1561,
    "minecraft:diamond_helmet": 363,
    "minecraft:diamond_chestplate": 528,
    "minecraft:diamond_leggings": 495,
    "minecraft:diamond_boots": 429,
    "minecraft:netherite_sword": 2031,
    "minecraft:netherite_pickaxe": 2031,
    "minecraft:netherite_axe": 2031,
    "minecraft:netherite_shovel": 2031,
    "minecraft:netherite_hoe": 2031,
    "minecraft:netherite_helmet": 407,
    "minecraft:netherite_chestplate": 592,
    "minecraft:netherite_leggings": 555,
    "minecraft:netherite_boots": 481,
    "minecraft:iron_sword": 250,
    "minecraft:iron_pickaxe": 250,
    "minecraft:iron_axe": 250,
    "minecraft:iron_shovel": 250,
    "minecraft:iron_hoe": 250,
    "minecraft:iron_helmet": 165,
    "minecraft:iron_chestplate": 240,
    "minecraft:iron_leggings": 225,
    "minecraft:iron_boots": 195,
}
