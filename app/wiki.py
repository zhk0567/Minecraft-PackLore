# -*- coding: utf-8 -*-
"""本机 Wiki 词条检索与读取。"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import quote

from app.db import cjk_expand, query_terms
from app.icons import icon_url
from config import PACK_ROOT

_QTY_TITLE = re.compile(
    r"^(?:\d{1,6}\s*[x×X*]\s*|\d{2,6}(?=[\u4e00-\u9fff]))"
)


def clean_wiki_title(title: str, fallback: str = "") -> str:
    raw = (title or "").strip()
    cleaned = _QTY_TITLE.sub("", raw).strip()
    return cleaned or fallback or raw


def _entry_payload(entry_id: str, kind: str, title: str) -> dict[str, Any]:
    return {
        "id": entry_id,
        "kind": kind,
        "title": clean_wiki_title(title, fallback=entry_id.split(":")[-1]),
        "icon": icon_url(entry_id) if kind == "item" else None,
    }


def _slim_recipe(recipe: Any) -> dict[str, Any]:
    if not isinstance(recipe, dict):
        return {}
    return {
        "recipe_id": recipe.get("recipe_id"),
        "type": recipe.get("type") or "",
        "results": (recipe.get("results") or [])[:8],
        "ingredients": (recipe.get("ingredients") or [])[:16],
    }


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
    seen_ids: set[str] = set()
    acc: list[sqlite3.Row] = []

    def _add(chunk: list[sqlite3.Row]) -> None:
        for r in chunk:
            if r["entry_id"] in seen_ids:
                continue
            seen_ids.add(r["entry_id"])
            acc.append(r)
            if len(acc) >= limit:
                return

    terms = sorted(query_terms(q), key=lambda t: (-len(t), t))
    for term in terms:
        like = f"%{term}%"
        if kind:
            chunk = conn.execute(
                """
                SELECT entry_id, kind, title, data_json FROM wiki_entries
                WHERE kind = ? AND (title = ? OR title LIKE ? OR entry_id LIKE ?)
                ORDER BY CASE WHEN title = ? THEN 0 WHEN title LIKE ? THEN 1 ELSE 2 END
                LIMIT ?
                """,
                (kind, term, like, like, term, like, limit),
            ).fetchall()
        else:
            chunk = conn.execute(
                """
                SELECT entry_id, kind, title, data_json FROM wiki_entries
                WHERE title = ? OR title LIKE ? OR entry_id LIKE ?
                ORDER BY CASE WHEN title = ? THEN 0 WHEN title LIKE ? THEN 1 ELSE 2 END
                LIMIT ?
                """,
                (term, like, like, term, like, limit),
            ).fetchall()
        _add(chunk)
        if len(acc) >= limit:
            break

    if len(acc) < limit:
        token = _fts_token(q)
        try:
            if kind:
                chunk = conn.execute(
                    """
                    SELECT e.entry_id, e.kind, e.title, e.data_json
                    FROM wiki_fts f
                    JOIN wiki_entries e ON e.entry_id = f.entry_id
                    WHERE wiki_fts MATCH ? AND e.kind = ?
                    LIMIT ?
                    """,
                    (token, kind, limit),
                ).fetchall()
            else:
                chunk = conn.execute(
                    """
                    SELECT e.entry_id, e.kind, e.title, e.data_json
                    FROM wiki_fts f
                    JOIN wiki_entries e ON e.entry_id = f.entry_id
                    WHERE wiki_fts MATCH ?
                    LIMIT ?
                    """,
                    (token, limit),
                ).fetchall()
            _add(chunk)
        except Exception:
            pass
    return [_entry_payload(r["entry_id"], r["kind"], r["title"]) for r in acc]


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
    if not row:
        return None
    data = json.loads(row["data_json"])
    data["id"] = row["entry_id"]
    data["kind"] = row["kind"]
    data["title"] = clean_wiki_title(row["title"], fallback=row["entry_id"].split(":")[-1])
    if data.get("kind") == "item":
        data["icon"] = icon_url(row["entry_id"])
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


def wiki_browse(
    conn: sqlite3.Connection, kind: str, limit: int = 40, offset: int = 0
) -> dict[str, Any]:
    total = conn.execute(
        "SELECT COUNT(*) FROM wiki_entries WHERE kind = ?",
        (kind,),
    ).fetchone()[0]
    rows = conn.execute(
        "SELECT entry_id, kind, title FROM wiki_entries WHERE kind = ? ORDER BY title LIMIT ? OFFSET ?",
        (kind, limit, offset),
    ).fetchall()
    entries = [_entry_payload(r["entry_id"], r["kind"], r["title"]) for r in rows]
    return {
        "entries": entries,
        "total": int(total),
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(entries) < int(total),
    }
