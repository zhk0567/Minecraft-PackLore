# -*- coding: utf-8 -*-
"""将 wiki_icons 中仍为平面贴图的立方体方块补渲为等距 3D（可断点续跑）。

只替换「能成功合成 isometric」且与现有 bytes 不同的条目，不重跑缺失解析，
也不清空已有图标。完成后同步 data/wiki 与 heybox-miniprogram/src/data。
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import DATA_DIR, require_pack_root
from ingest.export_heybox import _ensure_pack_root, _try_icon_b64

CHECKPOINT_EVERY = 100
PARTIAL_NAME = "_iso_upgrade_partial.json"


def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _decode_data_url(url: str) -> bytes | None:
    if not isinstance(url, str) or "," not in url:
        return None
    try:
        return base64.b64decode(url.split(",", 1)[1], validate=False)
    except Exception:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Upgrade flat cube icons to isometric")
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        help="Only upgrade these item ids (repeatable); skips checkpoint resume list",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-check ids already marked done in the partial checkpoint",
    )
    args = parser.parse_args()

    pack = require_pack_root()
    _ensure_pack_root(pack)

    out_dir = ROOT / "heybox-miniprogram" / "src" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    wiki_dir = DATA_DIR / "wiki"
    wiki_dir.mkdir(parents=True, exist_ok=True)

    icons_path = out_dir / "wiki_icons.json"
    if not icons_path.exists():
        icons_path = wiki_dir / "wiki_icons.json"
    if not icons_path.exists():
        raise SystemExit(f"missing wiki_icons.json under {out_dir} or {wiki_dir}")

    icons: dict[str, str] = json.loads(icons_path.read_text(encoding="utf-8"))
    print(f"Loaded icons={len(icons)} from {icons_path}", flush=True)

    partial_path = wiki_dir / PARTIAL_NAME
    partial = _load_json(partial_path, {"done_ids": [], "upgraded": [], "checked": 0})
    done_ids: set[str] = set(partial.get("done_ids") or [])
    upgraded_ids: list[str] = list(partial.get("upgraded") or [])
    if args.force:
        done_ids.clear()

    if args.only:
        work = [iid for iid in args.only if iid in icons and not iid.startswith("local:")]
        missing = [iid for iid in args.only if iid not in icons]
        if missing:
            print(f"WARN not in wiki_icons: {missing}", flush=True)
    else:
        work = [
            iid
            for iid in icons
            if ":" in iid and not iid.startswith("local:") and iid not in done_ids
        ]

    total = len(work)
    print(
        f"Checking {total} (already done={len(done_ids)} prior_upgraded={len(upgraded_ids)})…",
        flush=True,
    )

    from app.icons import _try_isometric, warmup_icon_index

    warmup_icon_index()
    # Force index build on main thread before workers/loop.
    from app.icons import _jar_index

    print(f"Jar index size={len(_jar_index())}", flush=True)

    changed = 0

    def checkpoint() -> None:
        partial_path.write_text(
            json.dumps(
                {
                    "done_ids": sorted(done_ids),
                    "upgraded": upgraded_ids,
                    "checked": len(done_ids),
                    "changed": changed,
                    "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def write_icons() -> None:
        text = json.dumps(icons, ensure_ascii=False)
        (wiki_dir / "wiki_icons.json").write_text(text, encoding="utf-8")
        (out_dir / "wiki_icons.json").write_text(text, encoding="utf-8")

    for i, iid in enumerate(work, 1):
        iso = _try_isometric(iid)
        if iso:
            raw, _mime = iso
            cur = _decode_data_url(icons.get(iid) or "")
            if cur != raw:
                icons[iid] = "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
                upgraded_ids.append(iid)
                changed += 1
        done_ids.add(iid)
        if i % CHECKPOINT_EVERY == 0 or i == total:
            checkpoint()
            if changed and (i % (CHECKPOINT_EVERY * 5) == 0 or i == total):
                write_icons()
            print(
                f"  {i}/{total} upgraded_this_run={changed} total_upgraded={len(upgraded_ids)}",
                flush=True,
            )

    # Seed a few known cubes even if absent from wiki_icons keys list path
    for seed in (
        "betternether:nether_ruby_block",
        "minecraft:diamond_block",
        "minecraft:oak_planks",
        "minecraft:crafting_table",
        "minecraft:stone",
    ):
        if seed.startswith("local:"):
            continue
        b64 = _try_icon_b64(seed, allow_iso=True)
        if not b64:
            continue
        prev = icons.get(seed)
        if prev != b64:
            icons[seed] = b64
            if seed not in upgraded_ids:
                upgraded_ids.append(seed)
            changed += 1

    write_icons()
    checkpoint()

    meta_path = out_dir / "meta.json"
    meta = _load_json(meta_path, {})
    meta["icons"] = len(icons)
    meta["icons_iso_upgraded"] = len(upgraded_ids)
    meta["icons_iso_upgraded_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    if partial_path.exists() and not args.only:
        # Keep partial until explicit success cleanup only when full pass finished
        partial_path.unlink()

    print(
        "DONE",
        {
            "icons": len(icons),
            "checked": total,
            "upgraded": len(upgraded_ids),
            "changed_this_run": changed,
            "ruby": "betternether:nether_ruby_block" in upgraded_ids
            or (
                _decode_data_url(icons.get("betternether:nether_ruby_block", "")) or b""
            ).__len__()
            > 1000,
        },
        flush=True,
    )


if __name__ == "__main__":
    main()
