# -*- coding: utf-8 -*-
"""Export local-data wiki JSON for Heybox offline mini-program.

Heybox CSP sets connect-src 'none'，数据必须内联：写入 src/data/。

图标策略（browse / search / home）：
- 尽量从 jar 贴图、模型 particle/layer0、父材料 id 解析真实图标；
- 立方体类建筑方块优先等距 3D（与桌面 /api/icon 一致）；普通物品保持平面；
- 仍无法解析的条目：从用户可见列表剔除，但保留 wiki_entries 深链；
- 剔除清单写入 data/wiki/missing_icons.json 与 docs/MISSING_ICONS.md。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import DATA_DIR, require_pack_root
from ingest.langs import parse_langs
from ingest.pack_identity import identity_for_export
from ingest.wiki_entities import build_wiki_entities, write_wiki_bundle

MISSING_REASON = "no_resolvable_texture_or_parent_fallback"
POLICY_NOTE = (
    "无真实图标的物品/生物会从首页分类预览、浏览列表与普通搜索结果中隐藏；"
    "结构建筑始终保留在浏览/搜索列表（可用回退图标或字母徽章）；"
    "wiki_entries 仍保留完整词条，可通过 #/e/<kind>/<id> 深链打开。"
    "若搜索关键词与条目 id 完全一致（忽略大小写），仍会显示该条以便按 id 直达。"
)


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

_LOCAL_INLINE_MAX = 400
_LOCAL_INLINE_MAX_BYTES = 64 * 1024


def _ensure_pack_root(pack_root: Path) -> None:
    """Make app.icons see the pack even if config was imported earlier."""
    os.environ["PACKLORE_PACK_ROOT"] = str(pack_root)
    import config as cfg
    from app import icons as icons_mod

    root = Path(str(pack_root))
    # config.PACK_ROOT is imported by-value into app.icons — update both.
    cfg.PACK_ROOT = root
    icons_mod.PACK_ROOT = root
    icons_mod.clear_icon_cache()


def _try_icon_b64(item_id: str, *, allow_iso: bool = True) -> str | None:
    try:
        from app.icons import resolve_icon

        # Cube-like blocks → isometric 3D; flat items stay 2D (resolve_icon decides).
        hit = resolve_icon(item_id, allow_iso=allow_iso)
        if not hit:
            return None
        raw, _mime = hit
        if not raw or len(raw) < 32:
            return None
        # Skip 1x1 transparent placeholder PNG
        if raw == (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
            b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        ):
            return None
        return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
    except Exception:
        return None


def _mime_for_path(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if ext == ".webp":
        return "image/webp"
    if ext == ".gif":
        return "image/gif"
    return "image/png"


def _inline_local_file_refs(
    pack_root: Path,
    bundle: dict[str, Any],
    icons: dict[str, str],
) -> int:
    """Promote small safe local_file refs to inlined item_icon keys (local:relpath)."""
    inlined = 0
    for group in ("mobs", "structures"):
        for entry in bundle.get(group) or []:
            refs = entry.get("image_refs")
            if not isinstance(refs, list) or not refs:
                continue
            new_refs: list[dict[str, str]] = []
            for ref in refs:
                if not isinstance(ref, dict):
                    continue
                if ref.get("kind") != "local_file":
                    new_refs.append(ref)
                    continue
                rel = str(ref.get("path") or "").replace("\\", "/").lstrip("/")
                if not rel or ".." in rel.split("/"):
                    continue
                path = pack_root / rel
                if not path.is_file():
                    continue
                try:
                    size = path.stat().st_size
                except OSError:
                    continue
                if size <= 0 or size > _LOCAL_INLINE_MAX_BYTES:
                    continue
                key = f"local:{rel}"
                if key not in icons:
                    if inlined >= _LOCAL_INLINE_MAX:
                        continue
                    try:
                        raw = path.read_bytes()
                    except OSError:
                        continue
                    icons[key] = (
                        f"data:{_mime_for_path(path)};base64,"
                        + base64.b64encode(raw).decode("ascii")
                    )
                    inlined += 1
                new_refs.append({"kind": "item_icon", "id": key})
            # Keep original item_icon refs first, then any promoted locals.
            item_first = [r for r in new_refs if r.get("kind") == "item_icon"]
            rest = [r for r in new_refs if r.get("kind") != "item_icon"]
            entry["image_refs"] = (item_first + rest)[:10]
    return inlined


def _entry_icon_candidates(entry: dict[str, Any]) -> list[str]:
    """Ordered icon ids to try for list visibility / rendering."""
    out: list[str] = []
    seen: set[str] = set()

    def add(value: Any) -> None:
        if not isinstance(value, str) or ":" not in value or value in seen:
            return
        seen.add(value)
        out.append(value)

    kind = entry.get("kind")
    if kind == "item":
        add(entry.get("id"))
    if kind == "mob":
        add(entry.get("spawn_egg"))
    refs = entry.get("image_refs") or []
    if isinstance(refs, list):
        for ref in refs:
            if isinstance(ref, dict) and ref.get("kind") == "item_icon":
                add(ref.get("id"))
    if kind == "structure":
        for fb in _STRUCTURE_FALLBACK_ICONS:
            add(fb)
    return out


def _entry_icon_id(entry: dict[str, Any]) -> str:
    cands = _entry_icon_candidates(entry)
    return cands[0] if cands else ""


def _write_missing_docs(
    missing: list[dict[str, Any]],
    *,
    resolved: int,
    removed: int,
    timestamp: str,
) -> None:
    wiki_dir = DATA_DIR / "wiki"
    wiki_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "timestamp": timestamp,
        "policy": POLICY_NOTE,
        "counts": {
            "resolved_icons": resolved,
            "removed_from_lists": removed,
            "recorded": len(missing),
        },
        "entries": missing,
    }
    (wiki_dir / "missing_icons.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    docs = ROOT / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    lines = [
        "# 缺失图标条目（已从列表隐藏）",
        "",
        f"- 生成时间：`{timestamp}`",
        f"- 成功解析图标：`{resolved}`",
        f"- 从浏览/搜索/首页列表移除：`{removed}`",
        f"- 本文件记录条数：`{len(missing)}`",
        "",
        "## 策略",
        "",
        POLICY_NOTE,
        "",
        "## 条目",
        "",
        "| id | title | kind | reason |",
        "|----|-------|------|--------|",
    ]
    for row in missing[:5000]:
        title = str(row.get("title") or "").replace("|", "\\|")
        lines.append(
            f"| `{row.get('id')}` | {title} | {row.get('kind')} | {row.get('reason')} |"
        )
    if len(missing) > 5000:
        lines.append("")
        lines.append(f"> 另有 {len(missing) - 5000} 条，见 `data/wiki/missing_icons.json`。")
    lines.append("")
    (docs / "MISSING_ICONS.md").write_text("\n".join(lines), encoding="utf-8")


def _filter_group_entries(
    groups: list[dict[str, Any]] | None,
    keep_ids: set[str],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for g in groups or []:
        entries = [e for e in (g.get("entries") or []) if e.get("id") in keep_ids]
        if not entries:
            continue
        ng = dict(g)
        ng["entries"] = entries
        out.append(ng)
    return out


def export(pack_root: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    _ensure_pack_root(pack_root)

    print("Parsing langs…")
    _, name_map = parse_langs(pack_root)
    print("Building wiki entities…")
    bundle = build_wiki_entities(pack_root, name_map)
    pack_meta = identity_for_export(pack_root)
    bundle.update(pack_meta)
    write_wiki_bundle(bundle, DATA_DIR / "wiki")

    # Full entry map (kept even when icon missing — deep links)
    by_id: dict[str, dict[str, Any]] = {}
    for key in ("items", "mobs", "structures", "lore"):
        for e in bundle[key]:
            by_id[e["id"]] = e

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    icons: dict[str, str] = {}
    missing: list[dict[str, Any]] = []
    keep_list_ids: set[str] = set()

    # Lore pages never need item icons in browse rows (letter badge OK)
    for e in bundle["lore"]:
        keep_list_ids.add(e["id"])
    # Structures must stay visible for modpack coverage even without unique icons.
    for e in bundle["structures"]:
        keep_list_ids.add(e["id"])

    def resolve_for_entry(entry: dict[str, Any]) -> bool:
        """Return True if entry may appear in user-facing lists."""
        kind = entry.get("kind")
        eid = entry["id"]
        if kind == "lore":
            return True
        if kind == "structure":
            # Always keep; still try to attach a usable icon (incl. fallbacks).
            candidates = _entry_icon_candidates(entry)
            for icon_id in candidates:
                if icon_id.startswith("local:"):
                    if icon_id in icons:
                        break
                    continue
                if icon_id not in icons:
                    b64 = _try_icon_b64(icon_id)
                    if b64:
                        icons[icon_id] = b64
                if icon_id in icons:
                    refs = entry.get("image_refs")
                    if isinstance(refs, list):
                        entry["image_refs"] = [
                            {"kind": "item_icon", "id": icon_id},
                            *[
                                r
                                for r in refs
                                if not (
                                    isinstance(r, dict)
                                    and r.get("kind") == "item_icon"
                                    and r.get("id") == icon_id
                                )
                            ],
                        ][:10]
                    break
            keep_list_ids.add(eid)
            return True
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
            # Prefer the working icon first so miniapp list/detail hit immediately.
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
            return True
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
        return False

    print("Inlining small local_file images…")
    inlined = _inline_local_file_refs(pack_root, bundle, icons)
    print(f"Inlined local images: {inlined}")

    work = list(bundle["items"]) + list(bundle["mobs"]) + list(bundle["structures"])
    total = len(work)
    print(f"Resolving icons for {total} wiki entries…", flush=True)
    for i, e in enumerate(work, 1):
        resolve_for_entry(e)
        if i % 500 == 0 or i == total:
            print(f"  icons {i}/{total} resolved={len(icons)} missing={len(missing)}", flush=True)

    # Category seed icons (home grid)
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

    # Re-write entries after image_refs were normalized to resolved icons.
    write_wiki_bundle(bundle, DATA_DIR / "wiki")

    # Rewrite browse / search with icon filter (entries JSON stays complete)
    browse_src = DATA_DIR / "wiki" / "wiki_browse.json"
    browse = json.loads(browse_src.read_text(encoding="utf-8"))
    browse["items"] = [e for e in browse.get("items") or [] if e.get("id") in keep_list_ids]
    browse["item_groups"] = _filter_group_entries(browse.get("item_groups"), keep_list_ids)
    browse["block_groups"] = _filter_group_entries(browse.get("block_groups"), keep_list_ids)
    browse["mobs"] = [e for e in browse.get("mobs") or [] if e.get("id") in keep_list_ids]
    browse["structures"] = [
        e for e in browse.get("structures") or [] if e.get("id") in keep_list_ids
    ]
    # lore unchanged
    browse_src.write_text(json.dumps(browse, ensure_ascii=False), encoding="utf-8")

    search_src = DATA_DIR / "wiki" / "wiki_search.json"
    search = json.loads(search_src.read_text(encoding="utf-8"))
    filtered_search = []
    for e in search.get("entries") or []:
        kind = e.get("kind")
        eid = e.get("id")
        if kind == "lore" or eid in keep_list_ids:
            filtered_search.append(e)
    search["entries"] = filtered_search
    search_src.write_text(json.dumps(search, ensure_ascii=False), encoding="utf-8")

    removed = len(missing)
    _write_missing_docs(missing, resolved=len(icons), removed=removed, timestamp=timestamp)

    # copy core wiki files into heybox data
    for name in (
        "wiki_meta.json",
        "wiki_search.json",
        "wiki_entries.json",
        "wiki_browse.json",
        "missing_icons.json",
    ):
        src = DATA_DIR / "wiki" / name
        if src.exists():
            shutil.copy2(src, out_dir / name)

    (out_dir / "wiki_icons.json").write_text(
        json.dumps(icons, ensure_ascii=False), encoding="utf-8"
    )

    meta = {
        "version": 2,
        "mode": "local-data-wiki",
        "stats": bundle["stats"],
        "icons": len(icons),
        "icons_missing_hidden": removed,
        "icon_list_policy": "hide_unresolved_from_browse_search_home",
        "pack_name": pack_meta.get("pack_name"),
        "pack_version": pack_meta.get("pack_version"),
        "instance_name": pack_meta.get("instance_name"),
        "mc_version": pack_meta.get("mc_version"),
        "built_at": pack_meta.get("built_at"),
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Export done:", meta)
    print("Missing icons recorded:", removed)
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
