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


def extract_recipe_edges(data: dict[str, Any], recipe_id: str) -> dict[str, Any] | None:
    results = _collect_results(data)
    ings = _collect_ingredients(data)
    if not results and not ings:
        return None
    pattern = data.get("pattern") if isinstance(data.get("pattern"), list) else None
    key = _extract_key_map(data)
    slots = _collect_slot_ingredients(data)
    edge: dict[str, Any] = {
        "recipe_id": recipe_id,
        "type": str(data.get("type") or "unknown"),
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

    return recipes, loots


def invert_recipe_graph(recipes: list[dict[str, Any]]) -> tuple[dict[str, list], dict[str, list]]:
    """item -> recipes that output it; item -> recipes that consume it."""
    as_output: dict[str, list] = defaultdict(list)
    as_input: dict[str, list] = defaultdict(list)
    for r in recipes:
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
        for res in r["results"]:
            as_output[res["item"]].append(slim)
        for ing in r["ingredients"]:
            if ing.startswith("#"):
                continue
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
