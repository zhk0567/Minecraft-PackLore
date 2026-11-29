# -*- coding: utf-8 -*-
"""本机 Wiki 词条检索与读取（V2）。"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import quote

from app.db import cjk_expand
from app.icons import icon_url
from app.query_norm import expand_query_variants, lookup_terms
from config import PACK_ROOT

_QTY_TITLE = re.compile(r"^(?:\d{1,6}\s*[x×X*]\s*|\d{2,6}(?=[\u4e00-\u9fff]))")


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
    return [_entry_payload(x["row"]["entry_id"], x["row"]["kind"], x["row"]["title"]) for x in ranked]


def wiki_get(conn: sqlite3.Connection, entry_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT entry_id, kind, title, data_json FROM wiki_entries WHERE entry_id = ?",
        (entry_id,),
    ).fetchone()
    if not row:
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
