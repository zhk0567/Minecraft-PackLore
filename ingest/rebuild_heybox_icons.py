# -*- coding: utf-8 -*-
"""Fast path: rebuild heybox wiki_icons from existing wiki_entries (resumable).

可断点续跑：每 N 条写入 data/wiki/_icons_partial.json，被杀后可接着跑。
无真实图标条目从 browse/search 隐藏，并写入 missing_icons 记录。
"""
from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import DATA_DIR, require_pack_root
from ingest.export_heybox import (
    MISSING_REASON,
    _ensure_pack_root,
    _entry_icon_candidates,
    _filter_group_entries,
    _inline_local_file_refs,
    _try_icon_b64,
    _write_missing_docs,
)

CHECKPOINT_EVERY = 200
PARTIAL_NAME = "_icons_partial.json"


def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def main() -> None:
    pack = require_pack_root()
    _ensure_pack_root(pack)
    out_dir = ROOT / "heybox-miniprogram" / "src" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    wiki_dir = DATA_DIR / "wiki"
    wiki_dir.mkdir(parents=True, exist_ok=True)

    entries_path = out_dir / "wiki_entries.json"
    if not entries_path.exists():
        entries_path = wiki_dir / "wiki_entries.json"
    by_id = json.loads(entries_path.read_text(encoding="utf-8"))

    bundle = {
        "items": [e for e in by_id.values() if e.get("kind") == "item"],
        "mobs": [e for e in by_id.values() if e.get("kind") == "mob"],
        "structures": [e for e in by_id.values() if e.get("kind") == "structure"],
        "lore": [e for e in by_id.values() if e.get("kind") == "lore"],
    }
    print(
        f"Loaded entries items={len(bundle['items'])} mobs={len(bundle['mobs'])} "
        f"structures={len(bundle['structures'])} lore={len(bundle['lore'])}",
        flush=True,
    )

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    partial_path = wiki_dir / PARTIAL_NAME
    partial = _load_json(
        partial_path,
        {"icons": {}, "done_ids": [], "missing": []},
    )
    icons: dict[str, str] = dict(partial.get("icons") or {})
    done_ids: set[str] = set(partial.get("done_ids") or [])
    missing: list[dict] = list(partial.get("missing") or [])
    keep_list_ids: set[str] = {e["id"] for e in bundle["lore"]}

    print("Inlining small local_file images…", flush=True)
    inlined = _inline_local_file_refs(pack, bundle, icons)
    print(f"Inlined local images: {inlined}", flush=True)

    def checkpoint() -> None:
        partial_path.write_text(
            json.dumps(
                {
                    "icons": icons,
                    "done_ids": sorted(done_ids),
                    "missing": missing,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def resolve_for_entry(entry: dict) -> None:
        kind = entry.get("kind")
        eid = entry["id"]
        if eid in done_ids:
            # restore keep set for previously resolved
            if not any(m.get("id") == eid for m in missing):
                keep_list_ids.add(eid)
            return
        if kind == "lore":
            keep_list_ids.add(eid)
            done_ids.add(eid)
            return
        candidates = _entry_icon_candidates(entry)
        resolved_id = ""
        for icon_id in candidates:
            if icon_id.startswith("local:"):
                if icon_id in icons:
                    resolved_id = icon_id
                    break
                continue
            if icon_id not in icons:
                b64 = _try_icon_b64(icon_id)
                if b64:
                    icons[icon_id] = b64
            if icon_id in icons:
                resolved_id = icon_id
                break
        if resolved_id:
            refs = entry.get("image_refs")
            if isinstance(refs, list):
                entry["image_refs"] = [
                    {"kind": "item_icon", "id": resolved_id},
                    *[
                        r
                        for r in refs
                        if not (
                            isinstance(r, dict)
                            and r.get("kind") == "item_icon"
                            and r.get("id") == resolved_id
                        )
                    ],
                ][:10]
            keep_list_ids.add(eid)
        else:
            missing.append(
                {
                    "id": eid,
                    "title": entry.get("title") or eid,
                    "kind": kind,
                    "icon_id": candidates[0] if candidates else None,
                    "reason": MISSING_REASON,
                    "timestamp": timestamp,
                }
            )
        done_ids.add(eid)

    all_work = bundle["items"] + bundle["mobs"] + bundle["structures"]
    work = [e for e in all_work if e["id"] not in done_ids]
    total = len(work)
    print(
        f"Resolving remaining {total} (already done={len(done_ids)} icons={len(icons)})…",
        flush=True,
    )
    for i, e in enumerate(work, 1):
        resolve_for_entry(e)
        if i % 50 == 0 or i == total:
            checkpoint()
            print(
                f"  new {i}/{total} icons={len(icons)} missing={len(missing)} done={len(done_ids)}",
                flush=True,
            )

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
        if seed not in icons:
            b64 = _try_icon_b64(seed)
            if b64:
                icons[seed] = b64

    # Recompute keep from missing (authoritative after full pass)
    missing_ids = {m["id"] for m in missing}
    keep_list_ids = {e["id"] for e in bundle["lore"]}
    for group in ("items", "mobs", "structures"):
        for e in bundle[group]:
            if e["id"] not in missing_ids:
                keep_list_ids.add(e["id"])

    by_id_out = {e["id"]: e for group in bundle.values() for e in group}
    entries_text = json.dumps(by_id_out, ensure_ascii=False)
    (wiki_dir / "wiki_entries.json").write_text(entries_text, encoding="utf-8")
    (out_dir / "wiki_entries.json").write_text(entries_text, encoding="utf-8")

    for base in (wiki_dir, out_dir):
        browse_src = base / "wiki_browse.json"
        if browse_src.exists():
            browse = json.loads(browse_src.read_text(encoding="utf-8"))
            browse["items"] = [e for e in browse.get("items") or [] if e.get("id") in keep_list_ids]
            browse["item_groups"] = _filter_group_entries(browse.get("item_groups"), keep_list_ids)
            browse["block_groups"] = _filter_group_entries(browse.get("block_groups"), keep_list_ids)
            browse["mobs"] = [e for e in browse.get("mobs") or [] if e.get("id") in keep_list_ids]
            browse["structures"] = [
                e for e in browse.get("structures") or [] if e.get("id") in keep_list_ids
            ]
            browse_src.write_text(json.dumps(browse, ensure_ascii=False), encoding="utf-8")
        search_src = base / "wiki_search.json"
        if search_src.exists():
            search = json.loads(search_src.read_text(encoding="utf-8"))
            search["entries"] = [
                e
                for e in search.get("entries") or []
                if e.get("kind") == "lore" or e.get("id") in keep_list_ids
            ]
            search_src.write_text(json.dumps(search, ensure_ascii=False), encoding="utf-8")

    _write_missing_docs(missing, resolved=len(icons), removed=len(missing), timestamp=timestamp)
    missing_src = wiki_dir / "missing_icons.json"
    if missing_src.exists():
        shutil.copy2(missing_src, out_dir / "missing_icons.json")

    (out_dir / "wiki_icons.json").write_text(json.dumps(icons, ensure_ascii=False), encoding="utf-8")
    (wiki_dir / "wiki_icons.json").write_text(json.dumps(icons, ensure_ascii=False), encoding="utf-8")

    meta_path = out_dir / "meta.json"
    meta = _load_json(meta_path, {})
    stats = meta.get("stats") or {
        "items": len(bundle["items"]),
        "mobs": len(bundle["mobs"]),
        "structures": len(bundle["structures"]),
        "lore": len(bundle["lore"]),
    }
    meta.update(
        {
            "version": 2,
            "mode": "local-data-wiki",
            "stats": stats,
            "icons": len(icons),
            "icons_missing_hidden": len(missing),
            "icon_list_policy": "hide_unresolved_from_browse_search_home",
        }
    )
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    if partial_path.exists():
        partial_path.unlink()

    print(
        "DONE",
        {
            "icons": len(icons),
            "missing": len(missing),
            "kept_list": len(keep_list_ids),
            "attic": "mcwroofs:acacia_planks_attic_roof" in icons,
        },
        flush=True,
    )


if __name__ == "__main__":
    main()
