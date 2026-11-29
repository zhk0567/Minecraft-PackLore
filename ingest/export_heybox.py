# -*- coding: utf-8 -*-
"""Export local-data wiki JSON for Heybox offline mini-program.

Heybox CSP sets connect-src 'none'，数据必须内联：写入 src/data/。
"""
from __future__ import annotations

import argparse
import base64
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import DATA_DIR, require_pack_root
from ingest.langs import parse_langs
from ingest.wiki_entities import build_wiki_entities, write_wiki_bundle


def _try_icon_b64(pack_root: Path, item_id: str) -> str | None:
    try:
        from app.icons import resolve_icon
        import os

        os.environ.setdefault("PACKLORE_PACK_ROOT", str(pack_root))
        # resolve_icon uses config.PACK_ROOT — may already be set
        hit = resolve_icon(item_id)
        if not hit:
            return None
        raw, _mime = hit
        return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
    except Exception:
        return None


def export(pack_root: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    print("Parsing langs…")
    _, name_map = parse_langs(pack_root)
    print("Building wiki entities…")
    bundle = build_wiki_entities(pack_root, name_map)
    write_wiki_bundle(bundle, DATA_DIR / "wiki")

    # copy core wiki files into heybox data
    for name in ("wiki_meta.json", "wiki_search.json", "wiki_entries.json", "wiki_browse.json"):
        src = DATA_DIR / "wiki" / name
        if src.exists():
            shutil.copy2(src, out_dir / name)

    # icons for home categories + browse/search rich coverage
    icons: dict[str, str] = {}
    def add_icon(item_id: str | None) -> None:
        if not item_id or ":" not in item_id or item_id in icons:
            return
        b64 = _try_icon_b64(pack_root, item_id)
        if b64:
            icons[item_id] = b64

    # guaranteed category seeds
    for seed in (
        "minecraft:diamond",
        "minecraft:oak_planks",
        "minecraft:creeper_spawn_egg",
        "minecraft:chest",
        "minecraft:writable_book",
        "minecraft:crafting_table",
        "minecraft:furnace",
        "minecraft:enchanting_table",
    ):
        add_icon(seed)

    priority: list[tuple[int, str]] = []
    for e in bundle["items"]:
        score = 0
        if e.get("lore"):
            score += 4
        if e.get("crafted_by"):
            score += 3
        if e.get("used_in"):
            score += 2
        if e.get("durability") is not None:
            score += 2
        if e["id"].startswith("minecraft:"):
            score += 1
        priority.append((score, e["id"]))
    priority.sort(reverse=True)
    for score, iid in priority[:4500]:
        if score <= 0 and len(icons) > 1200:
            break
        add_icon(iid)
        if len(icons) >= 2400:
            break

    # include icon refs from mobs/structures/lore pages
    for m in bundle["mobs"]:
        add_icon(m.get("spawn_egg"))
        for ref in m.get("image_refs") or []:
            if isinstance(ref, dict) and ref.get("kind") == "item_icon":
                add_icon(ref.get("id"))
    for s in bundle["structures"]:
        for ref in s.get("image_refs") or []:
            if isinstance(ref, dict) and ref.get("kind") == "item_icon":
                add_icon(ref.get("id"))
    for l in bundle["lore"]:
        for iid in l.get("items") or []:
            if isinstance(iid, str):
                add_icon(iid)

    (out_dir / "wiki_icons.json").write_text(
        json.dumps(icons, ensure_ascii=False), encoding="utf-8"
    )

    meta = {
        "version": 2,
        "mode": "local-data-wiki",
        "stats": bundle["stats"],
        "icons": len(icons),
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Export done:", meta)
    print("Output:", out_dir)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", type=Path, default=None)
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "heybox-miniprogram" / "src" / "data",
    )
    ap.add_argument("--also-public", action="store_true", default=False)
    args = ap.parse_args()
    pack = args.pack if args.pack else require_pack_root()
    export(pack, args.out)
    if args.also_public:
        public = ROOT / "heybox-miniprogram" / "public" / "data"
        if public.resolve() != args.out.resolve():
            if public.exists():
                shutil.rmtree(public)
            shutil.copytree(args.out, public)
            print("Mirrored to:", public)


if __name__ == "__main__":
    main()
