# -*- coding: utf-8 -*-
"""本机 Wiki 词条检索与读取。"""
from __future__ import annotations

import json
import re
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

from app.db import cjk_expand
from app.icons import icon_url
from app.query_norm import expand_query_variants, lookup_terms
from config import DATA_DIR, DB_PATH, PACK_ROOT
from ingest.creative_tabs import (
    BLOCK_TABS,
    TAB_ORDER,
    TAB_TITLE,
    classify_item,
    clean_display_title,
    group_items,
    prefer_display_title,
    pretty_item_path,
    vanilla_name_map,
)


def clean_wiki_title(title: str, fallback: str = "") -> str:
    return clean_display_title(title, fallback=fallback)


@lru_cache(maxsize=1)
def _name_helpers() -> dict[str, str]:
    root = str(PACK_ROOT) if PACK_ROOT else ""
    return vanilla_name_map(root) if root else {}


def _resolve_item_title(
    conn: sqlite3.Connection | None,
    entry_id: str,
    stored: str,
    data: dict[str, Any] | None = None,
) -> str:
    candidates: list[str] = []
    if data and isinstance(data.get("display_name"), str):
        candidates.append(data["display_name"])
    if conn is not None:
        row = conn.execute(
            "SELECT display_name FROM items WHERE item_id = ?", (entry_id,)
        ).fetchone()
        if row and row[0]:
            candidates.append(row[0])
    van = _name_helpers()
    if entry_id in van:
        candidates.append(van[entry_id])
    candidates.append(stored)
    return prefer_display_title(entry_id, *candidates, name_map=van or None)


def _entry_payload(
    entry_id: str,
    kind: str,
    title: str,
    *,
    conn: sqlite3.Connection | None = None,
    tab: str | None = None,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if kind == "item":
        resolved = _resolve_item_title(conn, entry_id, title, data)
        return {
            "id": entry_id,
            "kind": kind,
            "title": resolved,
            "icon": icon_url(entry_id),
            "tab": tab
            or (data or {}).get("tab")
            or classify_item(entry_id, (data or {}).get("tags")),
        }
    return {
        "id": entry_id,
        "kind": kind,
        "title": clean_wiki_title(title, fallback=pretty_item_path(entry_id)),
        "icon": None,
    }


def _slim_recipe(recipe: Any) -> dict[str, Any]:
    if not isinstance(recipe, dict):
        return {}
    slim: dict[str, Any] = {
        "recipe_id": recipe.get("recipe_id"),
        "type": recipe.get("type") or "",
        "results": (recipe.get("results") or [])[:8],
        "ingredients": (recipe.get("ingredients") or [])[:16],
    }
    pattern = recipe.get("pattern")
    if isinstance(pattern, list) and pattern:
        slim["pattern"] = [str(row) for row in pattern[:3]]
    key = recipe.get("key")
    if isinstance(key, dict) and key:
        slim["key"] = {str(k): str(v) for k, v in list(key.items())[:16]}
    slots = recipe.get("slots")
    if isinstance(slots, list) and slots:
        slim["slots"] = [str(x) for x in slots[:9]]
    if isinstance(recipe.get("input"), str) and recipe["input"]:
        slim["input"] = recipe["input"]
    for field in ("template", "base", "addition"):
        val = recipe.get(field)
        if isinstance(val, str) and val:
            slim[field] = val
    tm = recipe.get("tag_members")
    if isinstance(tm, dict) and tm:
        slim["tag_members"] = {
            str(k): [str(x) for x in (v or [])[:24]]
            for k, v in list(tm.items())[:16]
            if isinstance(v, list)
        }
    return slim


_WIKI_BUNDLE_CACHE: dict[str, Any] = {"mtime": None, "by_id": None}


def _wiki_bundle_by_id() -> dict[str, Any]:
    path = DATA_DIR / "wiki" / "wiki_entries.json"
    try:
        mtime = path.stat().st_mtime_ns
    except Exception:
        return {}
    if _WIKI_BUNDLE_CACHE.get("mtime") == mtime and isinstance(_WIKI_BUNDLE_CACHE.get("by_id"), dict):
        return _WIKI_BUNDLE_CACHE["by_id"]  # type: ignore[return-value]
    try:
        by_id = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        by_id = {}
    if not isinstance(by_id, dict):
        by_id = {}
    _WIKI_BUNDLE_CACHE["mtime"] = mtime
    _WIKI_BUNDLE_CACHE["by_id"] = by_id
    return by_id


def _entry_from_bundle(entry_id: str) -> tuple[str, str, str, dict[str, Any]] | None:
    """Fallback row-like tuple when wiki_entries table is empty / rebuilding."""
    by_id = _wiki_bundle_by_id()
    e = by_id.get(entry_id)
    if not isinstance(e, dict) and not entry_id.startswith("lore:"):
        e = by_id.get(f"lore:{entry_id}")
    if not isinstance(e, dict):
        return None
    eid = str(e.get("id") or entry_id)
    kind = str(e.get("kind") or "item")
    title = str(e.get("title") or eid)
    return eid, kind, title, e


def _fts_token(q: str) -> str:
    words = re.findall(r"[\u4e00-\u9fff]{2,}", q)
    if words:
        longest = max(words, key=len)
        chars = list(longest)[:4]
        return " AND ".join(chars)
    chars = re.findall(r"[\u4e00-\u9fff]", q)
    if chars:
        return chars[0]
    expanded = cjk_expand(q)
    return expanded.split()[0] if expanded else q


def wiki_search(conn: sqlite3.Connection, q: str, limit: int = 40, kind: str | None = None) -> list[dict[str, Any]]:
    q = (q or "").strip()
    if not q:
        return []

    scored: dict[str, dict[str, Any]] = {}

    def _add(rows: list[sqlite3.Row], weight: float) -> None:
        for i, r in enumerate(rows):
            eid = r["entry_id"]
            if eid not in scored:
                scored[eid] = {"row": r, "score": 0.0}
            scored[eid]["score"] += weight / (1.0 + i)

    variants = expand_query_variants(q, max_variants=10)
    terms = lookup_terms(q, max_terms=12)
    cap = max(limit * 2, 24)

    for v in variants[:6]:
        like = f"%{v}%"
        if kind:
            rows = conn.execute(
                """
                SELECT entry_id, kind, title, data_json FROM wiki_entries
                WHERE kind = ? AND (title = ? OR title LIKE ? OR entry_id LIKE ? OR data_json LIKE ?)
                LIMIT ?
                """,
                (kind, v, like, like, like, cap),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT entry_id, kind, title, data_json FROM wiki_entries
                WHERE title = ? OR title LIKE ? OR entry_id LIKE ? OR data_json LIKE ?
                LIMIT ?
                """,
                (v, like, like, like, cap),
            ).fetchall()
        _add(rows, weight=2.0)

    for term in terms:
        token = _fts_token(term)
        if not token:
            continue
        try:
            if kind:
                rows = conn.execute(
                    """
                    SELECT e.entry_id, e.kind, e.title, e.data_json
                    FROM wiki_fts f
                    JOIN wiki_entries e ON e.entry_id = f.entry_id
                    WHERE wiki_fts MATCH ? AND e.kind = ?
                    LIMIT ?
                    """,
                    (token, kind, cap),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT e.entry_id, e.kind, e.title, e.data_json
                    FROM wiki_fts f
                    JOIN wiki_entries e ON e.entry_id = f.entry_id
                    WHERE wiki_fts MATCH ?
                    LIMIT ?
                    """,
                    (token, cap),
                ).fetchall()
        except Exception:
            rows = []
        _add(rows, weight=2.5)

    ranked = sorted(scored.values(), key=lambda x: (-x["score"], x["row"]["title"]))[:limit]
    return [
        _entry_payload(x["row"]["entry_id"], x["row"]["kind"], x["row"]["title"], conn=conn)
        for x in ranked
    ]


def wiki_get(conn: sqlite3.Connection, entry_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT entry_id, kind, title, data_json FROM wiki_entries WHERE entry_id = ?",
        (entry_id,),
    ).fetchone()
    if not row:
        # try lore: prefix
        row = conn.execute(
            "SELECT entry_id, kind, title, data_json FROM wiki_entries WHERE entry_id = ? OR entry_id = ?",
            (entry_id, f"lore:{entry_id}"),
        ).fetchone()
    if row:
        data = json.loads(row["data_json"])
        eid = row["entry_id"]
        kind = row["kind"]
        stored_title = row["title"]
    else:
        # DB empty / rebuild race — same bundle fallback as browse
        bundled = _entry_from_bundle(entry_id)
        if not bundled:
            return None
        eid, kind, stored_title, data = bundled
        data = dict(data)
    data["id"] = eid
    data["kind"] = kind or data.get("kind") or "item"
    if data.get("kind") == "item":
        data["title"] = _resolve_item_title(conn, eid, stored_title, data)
        data["tab"] = data.get("tab") or classify_item(eid, data.get("tags"))
        data["icon"] = icon_url(eid)
    else:
        data["title"] = clean_wiki_title(stored_title, fallback=eid.split(":")[-1])
    if data.get("spawn_egg"):
        data["icon"] = icon_url(data["spawn_egg"])
    crafted_by = data.get("crafted_by") or []
    used_in = data.get("used_in") or []
    data["crafted_by_total"] = len(crafted_by)
    data["used_in_total"] = len(used_in)
    if crafted_by:
        data["crafted_by"] = [_slim_recipe(r) for r in crafted_by[:20]]
    if used_in:
        data["used_in"] = [_slim_recipe(r) for r in used_in[:20]]
    if data.get("lore"):
        data["lore"] = data["lore"][:4]
    # entry-level schematic pattern is unrelated to recipe grids; drop if present
    data.pop("pattern", None)

    def _resolve_image(ref: Any) -> dict[str, Any] | None:
        if not isinstance(ref, dict):
            return None
        kind = str(ref.get("kind") or "").strip()
        if kind == "item_icon":
            iid = str(ref.get("id") or "").strip()
            if not iid:
                return None
            return {
                "url": icon_url(iid),
                "label": str(ref.get("label") or iid.split(":")[-1]),
                "type": "icon",
                "width": 128,
                "height": 128,
            }
        if kind == "local_file":
            rel = str(ref.get("path") or "").strip().replace("\\", "/")
            if not rel:
                return None
            return {
                "url": f"/api/wiki/image?path={quote(rel, safe='/._-')}",
                "label": str(ref.get("label") or Path(rel).stem),
                "type": "screenshot",
                "width": 480,
                "height": 270,
            }
        return None

    def enrich_ids(ids: list[str]) -> list[dict[str, str]]:
        out = []
        for iid in ids[:24]:
            r = conn.execute("SELECT title, kind FROM wiki_entries WHERE entry_id = ?", (iid,)).fetchone()
            title = r["title"] if r else iid.split(":")[-1]
            out.append(
                {
                    "id": iid,
                    "title": clean_wiki_title(title, fallback=iid.split(":")[-1]),
                    "kind": r["kind"] if r else ("item" if ":" in iid else "unknown"),
                    "icon": icon_url(iid) if (r and r["kind"] == "item") or ":" in iid else None,
                }
            )
        return out

    if data.get("mobs"):
        data["mob_links"] = enrich_ids(data["mobs"])
    if data.get("loot_items"):
        data["loot_item_links"] = enrich_ids(data["loot_items"])
    if data.get("image_refs"):
        images = []
        for ref in data["image_refs"]:
            img = _resolve_image(ref)
            if img:
                images.append(img)
        data["images"] = images[:10]
    else:
        data["images"] = []
    if data.get("kind") == "mob" and not data["images"] and data.get("spawn_egg"):
        data["images"] = [
            {
                "url": icon_url(data["spawn_egg"]),
                "label": "生成蛋图标",
                "type": "icon",
                "width": 128,
                "height": 128,
            }
        ]
    return data


def resolve_wiki_image_path(rel_path: str) -> Path | None:
    root = Path(str(PACK_ROOT)) if str(PACK_ROOT) else None
    if not root or not root.exists():
        return None
    safe_rel = (rel_path or "").strip().replace("\\", "/").lstrip("/")
    if not safe_rel:
        return None
    cand = (root / safe_rel).resolve()
    try:
        cand.relative_to(root.resolve())
    except Exception:
        return None
    if not cand.exists() or not cand.is_file():
        return None
    if cand.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        return None
    return cand


_ITEM_BROWSE_CACHE: dict[str, Any] = {"key": "", "items": None}


def _load_item_rows(conn: sqlite3.Connection) -> list[tuple[str, str, dict[str, Any]]]:
    """(entry_id, title, data) — DB 优先；重建中清空时回退 data/wiki/wiki_entries.json。"""
    rows = conn.execute(
        "SELECT entry_id, title, data_json FROM wiki_entries WHERE kind = 'item'",
    ).fetchall()
    out: list[tuple[str, str, dict[str, Any]]] = []
    for r in rows:
        data: dict[str, Any] = {}
        try:
            data = json.loads(r["data_json"] or "{}")
        except Exception:
            data = {}
        out.append((r["entry_id"], r["title"], data))
    if out:
        return out

    # Fallback while another process rebuilds / reset_db wiped wiki_entries
    bundle_path = DATA_DIR / "wiki" / "wiki_entries.json"
    if not bundle_path.exists():
        return []
    try:
        by_id = json.loads(bundle_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(by_id, dict):
        return []
    for eid, e in by_id.items():
        if not isinstance(e, dict) or e.get("kind") not in (None, "item"):
            continue
        if e.get("kind") is None and ":" not in str(eid):
            continue
        out.append((str(e.get("id") or eid), str(e.get("title") or eid), e))
    return out


def _prepared_items(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """全量物品浏览缓存（标题已清洗 + 创造栏 tab）。"""
    meta = conn.execute("SELECT value FROM meta WHERE key = 'built_at'").fetchone()
    try:
        mtime = DB_PATH.stat().st_mtime_ns
    except Exception:
        mtime = 0
    try:
        json_mtime = (DATA_DIR / "wiki" / "wiki_entries.json").stat().st_mtime_ns
    except Exception:
        json_mtime = 0
    cache_key = f"{meta[0] if meta else ''}|{mtime}|{json_mtime}"
    cached = _ITEM_BROWSE_CACHE.get("items")
    if _ITEM_BROWSE_CACHE.get("key") == cache_key and cached is not None:
        return cached  # type: ignore[return-value]

    item_names = {
        r[0]: r[1]
        for r in conn.execute("SELECT item_id, display_name FROM items").fetchall()
    }
    van = _name_helpers()
    prepared: list[dict[str, Any]] = []
    for eid, stored_title, data in _load_item_rows(conn):
        tab_id = data.get("tab") or classify_item(eid, data.get("tags"))
        title = prefer_display_title(
            eid,
            data.get("display_name") if isinstance(data.get("display_name"), str) else None,
            item_names.get(eid),
            van.get(eid),
            stored_title,
            name_map=van or None,
        )
        prepared.append(
            {
                "id": eid,
                "kind": "item",
                "title": title,
                "icon": icon_url(eid),
                "tab": tab_id,
            }
        )
    prepared.sort(key=lambda e: (e.get("title") or "", e.get("id") or ""))
    _ITEM_BROWSE_CACHE["key"] = cache_key
    _ITEM_BROWSE_CACHE["items"] = prepared
    return prepared


def wiki_browse(
    conn: sqlite3.Connection,
    kind: str,
    limit: int = 40,
    offset: int = 0,
    tab: str | None = None,
    scope: str | None = None,
) -> dict[str, Any]:
    """物品/方块浏览：按创造栏分组多列；其它 kind 仍为扁平分页。"""
    if kind != "item":
        total = conn.execute(
            "SELECT COUNT(*) FROM wiki_entries WHERE kind = ?",
            (kind,),
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT entry_id, kind, title FROM wiki_entries WHERE kind = ? ORDER BY title LIMIT ? OFFSET ?",
            (kind, limit, offset),
        ).fetchall()
        entries = [
            _entry_payload(r["entry_id"], r["kind"], r["title"], conn=conn) for r in rows
        ]
        return {
            "mode": "flat",
            "entries": entries,
            "total": int(total),
            "offset": offset,
            "limit": limit,
            "has_more": offset + len(entries) < int(total),
        }

    prepared_all = _prepared_items(conn)
    prepared = prepared_all
    if scope == "blocks":
        prepared = [e for e in prepared if e.get("tab") in BLOCK_TABS]
    if tab:
        prepared = [e for e in prepared if e.get("tab") == tab]
        total = len(prepared)
        page = prepared[offset : offset + limit]
        return {
            "mode": "tab",
            "tab": tab,
            "title": TAB_TITLE.get(tab, tab),
            "entries": page,
            "total": total,
            "offset": offset,
            "limit": limit,
            "has_more": offset + len(page) < total,
        }

    preview = max(12, min(limit, 72))
    groups = group_items(prepared, scope=scope, preview=preview)
    return {
        "mode": "grouped",
        "scope": scope or "",
        "groups": groups,
        "total": len(prepared),
        "tabs": [{"id": t, "title": TAB_TITLE[t]} for t in TAB_ORDER],
    }
