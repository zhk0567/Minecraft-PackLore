# -*- coding: utf-8 -*-
"""本机 Wiki 词条检索与读取。"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.db import cjk_expand
from app.icons import icon_url


def wiki_search(conn: sqlite3.Connection, q: str, limit: int = 40, kind: str | None = None) -> list[dict[str, Any]]:
    q = (q or "").strip()
    if not q:
        return []
    token = cjk_expand(q)
    # FTS OR fallback LIKE
    rows = []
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
                (token, kind, limit),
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
                (token, limit),
            ).fetchall()
    except Exception:
        rows = []
    if not rows:
        like = f"%{q}%"
        if kind:
            rows = conn.execute(
                """
                SELECT entry_id, kind, title, data_json FROM wiki_entries
                WHERE kind = ? AND (title LIKE ? OR entry_id LIKE ?)
                LIMIT ?
                """,
                (kind, like, like, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT entry_id, kind, title, data_json FROM wiki_entries
                WHERE title LIKE ? OR entry_id LIKE ?
                LIMIT ?
                """,
                (like, like, limit),
            ).fetchall()
    out = []
    for r in rows:
        out.append(
            {
                "id": r["entry_id"],
                "kind": r["kind"],
                "title": r["title"],
                "icon": icon_url(r["entry_id"]) if r["kind"] == "item" else None,
            }
        )
    return out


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
    data["title"] = row["title"]
    if data.get("kind") == "item":
        data["icon"] = icon_url(row["entry_id"])
    if data.get("spawn_egg"):
        data["icon"] = icon_url(data["spawn_egg"])
    # enrich linked titles
    def enrich_ids(ids: list[str]) -> list[dict[str, str]]:
        out = []
        for iid in ids[:40]:
            r = conn.execute("SELECT title, kind FROM wiki_entries WHERE entry_id = ?", (iid,)).fetchone()
            out.append(
                {
                    "id": iid,
                    "title": r["title"] if r else iid.split(":")[-1],
                    "kind": r["kind"] if r else ("item" if ":" in iid else "unknown"),
                    "icon": icon_url(iid) if (r and r["kind"] == "item") or ":" in iid else None,
                }
            )
        return out

    if data.get("mobs"):
        data["mob_links"] = enrich_ids(data["mobs"])
    if data.get("loot_items"):
        data["loot_item_links"] = enrich_ids(data["loot_items"])
    return data


def wiki_browse(conn: sqlite3.Connection, kind: str, limit: int = 200) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT entry_id, kind, title FROM wiki_entries WHERE kind = ? ORDER BY title LIMIT ?",
        (kind, limit),
    ).fetchall()
    return [
        {
            "id": r["entry_id"],
            "kind": r["kind"],
            "title": r["title"],
            "icon": icon_url(r["entry_id"]) if r["kind"] == "item" else None,
        }
        for r in rows
    ]
