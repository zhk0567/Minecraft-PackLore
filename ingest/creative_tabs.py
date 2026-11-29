# -*- coding: utf-8 -*-
"""创造模式风格分类：仅用本机物品 ID / 标签启发式，不抓官方 Wiki。"""
from __future__ import annotations

import json
import re
import zipfile
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

# (id, 中文标题, 是否偏方块栏)
CREATIVE_TABS: list[tuple[str, str, bool]] = [
    ("building_blocks", "建筑方块", True),
    ("colored_blocks", "彩色方块", True),
    ("natural", "天然方块", True),
    ("functional", "功能方块", True),
    ("redstone", "红石", True),
    ("tools", "工具与实用", False),
    ("combat", "战斗用品", False),
    ("food", "食物与饮料", False),
    ("ingredients", "原材料", False),
    ("spawn_eggs", "刷怪蛋", False),
    ("misc", "杂项", False),
]

TAB_TITLE: dict[str, str] = {t[0]: t[1] for t in CREATIVE_TABS}
TAB_ORDER: list[str] = [t[0] for t in CREATIVE_TABS]
BLOCK_TABS: set[str] = {t[0] for t in CREATIVE_TABS if t[2]}

_QUESTISH = re.compile(
    r"找到|抵达|也许|群系|需要|可以|击败|获得|按下|释放|恶魔|万有引力|垂钓|旅途|条目\s*\d|"
    r"任务|章节|分组|说明|点击|完成|解锁"
)
_QTY_PREFIX = re.compile(
    r"^(?:\d{1,6}\s*[x×X*]\s*|\d{2,6}(?=[\u4e00-\u9fffA-Za-z]))"
)
_BAD_SHORT = re.compile(r"^[\"“].+[\"”]$|^条目")

# path token → tab (checked in order; first match wins after spawn_egg / dyed specials)
_PATH_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "spawn_eggs",
        re.compile(r"(^|_)spawn_egg$|_spawn_egg_"),
    ),
    (
        "colored_blocks",
        re.compile(
            r"(^|_)(white|orange|magenta|light_blue|yellow|lime|pink|gray|light_gray|"
            r"cyan|purple|blue|brown|green|red|black)_|"
            r"(wool|carpet|concrete|terracotta|stained_glass|banner|bed|candle|"
            r"glazed_terracotta|shulker_box)($|_)"
        ),
    ),
    (
        "redstone",
        re.compile(
            r"(^|_)(redstone|piston|sticky_piston|observer|hopper|dropper|dispenser|"
            r"comparator|repeater|daylight_detector|target|lever|tripwire|"
            r"calibrated_sculk_sensor|sculk_sensor|note_block|trapped_chest|"
            r"lightning_rod|copper_bulb)($|_)"
        ),
    ),
    (
        "combat",
        re.compile(
            r"(^|_)(sword|bow|crossbow|trident|shield|arrow|spear|mace|"
            r"helmet|chestplate|leggings|boots|horse_armor|tnt)($|_)"
        ),
    ),
    (
        "tools",
        re.compile(
            r"(^|_)(pickaxe|axe|shovel|hoe|shears|fishing_rod|flint_and_steel|brush|"
            r"compass|recovery_compass|clock|spyglass|bundle|name_tag|lead|"
            r"bucket|water_bucket|lava_bucket|powder_snow_bucket|milk_bucket|"
            r"elytra|totem|goat_horn|writable_book|written_book|map|filled_map|"
            r"saddle|carrot_on_a_stick|warped_fungus_on_a_stick|firework_rocket)($|_)"
        ),
    ),
    (
        "food",
        re.compile(
            r"(^|_)(apple|bread|beef|porkchop|mutton|chicken|rabbit|cod|salmon|tropical_fish|"
            r"pufferfish|cookie|melon_slice|dried_kelp|carrot|potato|beetroot|pumpkin_pie|"
            r"mushroom_stew|rabbit_stew|beetroot_soup|suspicious_stew|honey_bottle|"
            r"milk|chorus_fruit|golden_apple|enchanted_golden_apple|cooked_|raw_|"
            r"stew|soup|juice|wine|beer|meal|food|drink|pie|cake|candy|cheese)($|_)"
        ),
    ),
    (
        "functional",
        re.compile(
            r"(^|_)(chest|barrel|ender_chest|shulker|furnace|blast_furnace|smoker|"
            r"crafting_table|smithing_table|fletching_table|cartography_table|"
            r"loom|grindstone|stonecutter|anvil|enchanting_table|brewing_stand|"
            r"cauldron|composter|jukebox|beacon|conduit|lodestone|respawn_anchor|"
            r"lectern|bookshelf|chiseled_bookshelf|ladder|scaffolding|door|trapdoor|"
            r"fence_gate|button|pressure_plate|bed|bell|lantern|torch|campfire|"
            r"soul_torch|soul_lantern|soul_campfire|sign|hanging_sign|frame|"
            r"flower_pot|decorated_pot|vault|trial|crafter|copper_door)($|_)"
        ),
    ),
    (
        "natural",
        re.compile(
            r"(^|_)(dirt|grass|podzol|mycelium|farmland|mud|clay|sand|gravel|soul_sand|"
            r"soul_soil|netherrack|end_stone|obsidian|crying_obsidian|stone|deepslate|"
            r"granite|diorite|andesite|tuff|calcite|dripstone|basalt|blackstone|"
            r"ore|raw_|log|wood|stem|hyphae|leaves|sapling|propagule|mushroom|"
            r"fungus|roots|vine|moss|azalea|flower|tulip|orchid|lilac|peony|rose|"
            r"sunflower|dandelion|cornflower|lily|seagrass|kelp|coral|sponge|"
            r"ice|snow|packed_ice|blue_ice|amethyst|sculk|bone_block|honeycomb_block|"
            r"hay_block|dried_kelp_block|nether_wart|chorus|cactus|sugar_cane|"
            r"bamboo|cocoa|sweet_berries|glow_berries|egg|turtle_egg|frogspawn|"
            r"seed|crop|plant|bush|grass_block|rooted_dirt)($|_)"
        ),
    ),
    (
        "building_blocks",
        re.compile(
            r"(^|_)(planks|stairs|slab|wall|fence|bricks|brick|tiles|tile|copper|"
            r"cut_|chiseled_|polished_|smooth_|cracked_|mossy_|glass|pane|"
            r"iron_bars|chain|block_of_|_block$|concrete_powder|froglight|"
            r"prismarine|purpur|quartz|nether_bricks|red_nether|mud_bricks|"
            r"bamboo_mosaic|stripped_)($|_)"
        ),
    ),
    (
        "ingredients",
        re.compile(
            r"(^|_)(ingot|nugget|dust|gem|shard|crystal|dye|scrap|stick|string|"
            r"leather|paper|book|gunpowder|blaze|ender_pearl|ender_eye|nether_star|"
            r"diamond|emerald|coal|charcoal|lapis|quartz|amethyst_shard|prismarine|"
            r"nautilus|heart_of_the_sea|phantom_membrane|membrane|feather|flint|"
            r"bone|bone_meal|slime|magma_cream|honeycomb|honey|wax|resin|plate|"
            r"rod|powder|essence|fragment|template|smithing|pottery|sherd|"
            r"echo_shard|disc_fragment|bowl|brick$|nether_brick$|clay_ball)($|_)"
        ),
    ),
]

# tags that force a tab when present on the item (local datapack / jar tags)
_TAG_TAB: list[tuple[str, str]] = [
    ("spawn_egg", "spawn_eggs"),
    ("fishes", "food"),
    ("meat", "food"),
    ("foods", "food"),
    ("tools", "tools"),
    ("weapons", "combat"),
    ("swords", "combat"),
    ("arrows", "combat"),
    ("armors", "combat"),
    ("coals", "ingredients"),
    ("ingots", "ingredients"),
    ("gems", "ingredients"),
    ("dyes", "ingredients"),
    ("logs", "natural"),
    ("planks", "building_blocks"),
    ("stairs", "building_blocks"),
    ("slabs", "building_blocks"),
    ("wool", "colored_blocks"),
    ("terracotta", "colored_blocks"),
    ("concrete", "colored_blocks"),
    ("flowers", "natural"),
    ("saplings", "natural"),
    ("leaves", "natural"),
    ("ores", "natural"),
    ("redstone", "redstone"),
]


def clean_display_title(title: str, fallback: str = "") -> str:
    raw = (title or "").strip()
    cleaned = _QTY_PREFIX.sub("", raw).strip()
    cleaned = cleaned.strip("\"“”' ")
    return cleaned or fallback or raw


def looks_like_bad_title(title: str) -> bool:
    t = (title or "").strip()
    if not t:
        return True
    if _QTY_PREFIX.match(t):
        return True
    if _BAD_SHORT.search(t):
        return True
    if _QUESTISH.search(t):
        return True
    if len(t) > 14 and re.search(r"[\u4e00-\u9fff]", t):
        # 过长中文多半是任务句，不是物品名
        return True
    return False


def pretty_item_path(item_id: str) -> str:
    path = item_id.split(":", 1)[-1] if item_id else ""
    return path.replace("_", " ").replace("/", " ").strip() or (item_id or "")


def has_cjk(text: str) -> bool:
    return any("\u4e00" <= c <= "\u9fff" for c in (text or ""))


def prefer_lang_name(existing: str | None, incoming: str | None) -> str:
    """合并语言名：已有中文且新值无中文时保留旧值；否则采用新值。"""
    old = (existing or "").strip()
    new = (incoming or "").strip()
    if not old:
        return new
    if not new:
        return old
    if has_cjk(old) and not has_cjk(new):
        return old
    return new


def prefer_display_title(
    item_id: str,
    *candidates: str | None,
    name_map: dict[str, str] | None = None,
) -> str:
    """优先正经显示名：name_map / 候选里像物品名的；否则回退 path。"""
    ordered: list[str] = []
    if name_map and item_id in name_map:
        ordered.append(name_map[item_id])
    for c in candidates:
        if c:
            ordered.append(c)
    # 有中文候选时，把中文放到更前，避免英文 path/en_us 抢先
    zh_first = [x for x in ordered if has_cjk(x)]
    if zh_first:
        rest = [x for x in ordered if x not in zh_first]
        ordered = zh_first + rest
    for raw in ordered:
        cleaned = clean_display_title(raw)
        if cleaned and not looks_like_bad_title(cleaned):
            return cleaned
    # 英文 path 也比任务句好
    for raw in ordered:
        cleaned = clean_display_title(raw, fallback="")
        if cleaned and not _QUESTISH.search(cleaned) and not _QTY_PREFIX.match(raw or ""):
            if not re.search(r"[\u4e00-\u9fff]", cleaned) or len(cleaned) <= 12:
                return cleaned
    return pretty_item_path(item_id)


def classify_item(item_id: str, tags: Iterable[str] | None = None) -> str:
    if not item_id or ":" not in item_id:
        return "misc"
    path = item_id.split(":", 1)[1].lower()

    if path.endswith("_spawn_egg") or "spawn_egg" in path:
        return "spawn_eggs"

    tag_blob = " ".join(str(t).lower() for t in (tags or []))
    if tag_blob:
        for needle, tab in _TAG_TAB:
            if needle in tag_blob:
                return tab

    for tab, rx in _PATH_RULES:
        if rx.search(path):
            return tab

    # 粗略：带 block / 常见方块后缀的进建筑
    if path.endswith("_block") or path.endswith("_bricks") or path.endswith("_planks"):
        return "building_blocks"
    return "misc"


def tab_meta(tab_id: str) -> dict[str, str]:
    return {"id": tab_id, "title": TAB_TITLE.get(tab_id, tab_id)}


def group_items(
    items: list[dict[str, Any]],
    *,
    scope: str | None = None,
    preview: int | None = None,
) -> list[dict[str, Any]]:
    """把带 id/title 的条目按创造栏分组。scope=blocks 时只保留方块相关栏。"""
    buckets: dict[str, list[dict[str, Any]]] = {t: [] for t in TAB_ORDER}
    for it in items:
        iid = it.get("id") or it.get("entry_id") or ""
        tab = it.get("tab") or classify_item(iid, it.get("tags"))
        if tab not in buckets:
            tab = "misc"
        buckets[tab].append(it)

    allow = BLOCK_TABS if scope == "blocks" else set(TAB_ORDER)
    out: list[dict[str, Any]] = []
    for tab in TAB_ORDER:
        if tab not in allow:
            continue
        entries = buckets.get(tab) or []
        if not entries:
            continue
        total = len(entries)
        shown = entries if preview is None else entries[:preview]
        out.append(
            {
                "id": tab,
                "title": TAB_TITLE[tab],
                "total": total,
                "entries": shown,
                "has_more": preview is not None and total > len(shown),
            }
        )
    return out


def _lang_key_to_id(key: str) -> str | None:
    for pref in ("item.", "block."):
        if key.startswith(pref):
            rest = key[len(pref) :]
            if "." in rest:
                ns, path = rest.split(".", 1)
                return f"{ns}:{path}"
    return None


def load_lang_map_from_jar(jar: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        with zipfile.ZipFile(jar, "r") as zf:
            names = zf.namelist()
            zh = [n for n in names if n.endswith("/lang/zh_cn.json") and n.startswith("assets/")]
            en = [n for n in names if n.endswith("/lang/en_us.json") and n.startswith("assets/")]

            def load_paths(paths: list[str]) -> None:
                for p in paths:
                    try:
                        data = json.loads(zf.read(p).decode("utf-8", errors="replace"))
                    except Exception:
                        continue
                    if not isinstance(data, dict):
                        continue
                    for k, v in data.items():
                        if not isinstance(v, str) or not v.strip():
                            continue
                        iid = _lang_key_to_id(k)
                        if iid:
                            out[iid] = v

            load_paths(en)
            load_paths(zh)
    except Exception:
        return out
    return out


def discover_vanilla_jar(pack_root: Path | None) -> Path | None:
    if not pack_root:
        return None
    import os

    env_jar = os.environ.get("PACKLORE_VANILLA_JAR", "").strip()
    if env_jar:
        p = Path(env_jar)
        if p.exists():
            return p

    # 优先官方 versions 下的 client jar（含 zh_cn）；.fabric remapped 往往只有 en_us
    cur = pack_root
    for _ in range(6):
        versions = cur / "versions"
        if versions.exists():
            for cand in versions.glob("*/1.20.1.jar"):
                if cand.exists() and cand.stat().st_size > 10_000_000:
                    return cand
            big = sorted(
                (
                    c
                    for c in versions.glob("*/*.jar")
                    if c.stat().st_size > 10_000_000
                    and "forge" not in c.name.lower()
                    and "optifine" not in c.name.lower()
                ),
                key=lambda p: p.stat().st_size,
                reverse=True,
            )
            if big:
                return big[0]
        if cur.parent == cur:
            break
        cur = cur.parent

    fabric = pack_root / ".fabric" / "remappedJars"
    if fabric.exists():
        for cand in fabric.rglob("client*.jar"):
            if cand.stat().st_size > 5_000_000:
                return cand
    return None


def _load_asset_lang(pack_root: Path, rel: str = "minecraft/lang/zh_cn.json") -> dict[str, str]:
    """从 launcher assets/objects 读语言包（1.20+ jar 内通常只有 en_us）。"""
    out: dict[str, str] = {}
    cur = pack_root
    for _ in range(6):
        indexes = cur / "assets" / "indexes"
        objects_root = cur / "assets" / "objects"
        if indexes.exists() and objects_root.exists():
            # 优先较大的 index（更可能是新版本）
            for idx in sorted(indexes.glob("*.json"), key=lambda p: p.stat().st_size, reverse=True):
                try:
                    objects = json.loads(idx.read_text(encoding="utf-8")).get("objects") or {}
                except Exception:
                    continue
                meta = objects.get(rel)
                if not isinstance(meta, dict):
                    continue
                h = str(meta.get("hash") or "")
                if len(h) < 4:
                    continue
                obj = objects_root / h[:2] / h
                if not obj.exists():
                    continue
                try:
                    data = json.loads(obj.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if not isinstance(data, dict):
                    continue
                for k, v in data.items():
                    if isinstance(v, str) and v.strip():
                        iid = _lang_key_to_id(k)
                        if iid:
                            out[iid] = v
                if out:
                    return out
        if cur.parent == cur:
            break
        cur = cur.parent
    return out


@lru_cache(maxsize=1)
def vanilla_name_map(pack_root_str: str) -> dict[str, str]:
    root = Path(pack_root_str) if pack_root_str else None
    if not root:
        return {}
    out: dict[str, str] = {}
    jar = discover_vanilla_jar(root)
    if jar:
        out.update(load_lang_map_from_jar(jar))  # en_us 底
    # zh_cn 覆盖（assets）
    zh = _load_asset_lang(root, "minecraft/lang/zh_cn.json")
    if zh:
        out.update(zh)
    return out
