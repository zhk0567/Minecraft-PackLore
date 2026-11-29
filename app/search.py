# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from app.db import cjk_expand


def _fts_query(q: str) -> str:
    # 拆成 token，FTS AND
    q = q.strip()
    if not q:
        return ""
    expanded = cjk_expand(q)
    tokens = [t for t in re.split(r"\s+", expanded) if t]
    # 去掉 FTS 特殊字符
    clean = []
    for t in tokens:
        t2 = re.sub(r'[^\w\u4e00-\u9fff:\.\-#/]', "", t, flags=re.U)
        if t2:
            clean.append(f'"{t2}"' if ":" in t2 or "/" in t2 or "#" in t2 else t2)
    if not clean:
        return ""
    return " AND ".join(clean[:12])


def search_docs(
    conn: sqlite3.Connection,
    query: str,
    limit: int = 8,
    sources: list[str] | None = None,
) -> list[dict[str, Any]]:
    fts_q = _fts_query(query)
    rows: list[sqlite3.Row] = []
    if fts_q:
        sql = """
        SELECT d.doc_id, d.source, d.kind, d.title, d.text, d.refs_json, d.tags,
               bm25(documents_fts) AS score
        FROM documents_fts
        JOIN documents d ON d.doc_id = documents_fts.doc_id
        WHERE documents_fts MATCH ?
        """
        params: list[Any] = [fts_q]
        if sources:
            placeholders = ",".join("?" for _ in sources)
            sql += f" AND d.source IN ({placeholders})"
            params.extend(sources)
        sql += " ORDER BY score LIMIT ?"
        params.append(limit)
        try:
            rows = list(conn.execute(sql, params))
        except sqlite3.OperationalError:
            rows = []

    # 回退：LIKE
    if not rows:
        like = f"%{query.strip()}%"
        sql = """
        SELECT doc_id, source, kind, title, text, refs_json, tags, 0 AS score
        FROM documents
        WHERE title LIKE ? OR text LIKE ?
        """
        params = [like, like]
        if sources:
            placeholders = ",".join("?" for _ in sources)
            sql += f" AND source IN ({placeholders})"
            params.extend(sources)
        sql += " LIMIT ?"
        params.append(limit)
        rows = list(conn.execute(sql, params))

    out = []
    for r in rows:
        out.append(
            {
                "doc_id": r["doc_id"],
                "source": r["source"],
                "kind": r["kind"],
                "title": r["title"],
                "text": r["text"][:2500],
                "refs": json.loads(r["refs_json"] or "{}"),
                "tags": r["tags"],
                "score": r["score"],
            }
        )
    return out


def lookup_item(conn: sqlite3.Connection, q: str, limit: int = 20) -> list[dict[str, str]]:
    q = q.strip()
    if not q:
        return []
    rows = conn.execute(
        """
        SELECT item_id, display_name FROM items
        WHERE item_id LIKE ? OR display_name LIKE ?
        LIMIT ?
        """,
        (f"%{q}%", f"%{q}%", limit),
    ).fetchall()
    return [{"item_id": r["item_id"], "display_name": r["display_name"]} for r in rows]


def stats(conn: sqlite3.Connection) -> dict[str, Any]:
    by_source = {
        r["source"]: r["c"]
        for r in conn.execute(
            "SELECT source, COUNT(*) AS c FROM documents GROUP BY source"
        )
    }
    items = conn.execute("SELECT COUNT(*) AS c FROM items").fetchone()["c"]
    total = conn.execute("SELECT COUNT(*) AS c FROM documents").fetchone()["c"]
    meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM meta")}
    return {"total_docs": total, "by_source": by_source, "items": items, "meta": meta}
