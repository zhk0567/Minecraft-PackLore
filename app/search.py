# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from app.db import cjk_expand, query_terms


def _fts_query(q: str) -> str:
    """中文按字分词后不宜全部 AND；前几字 AND，其余 OR，再与英文/ID token AND。"""
    q = q.strip()
    if not q:
        return ""
    expanded = cjk_expand(q)
    tokens = [t for t in re.split(r"\s+", expanded) if t]
    cjk: list[str] = []
    other: list[str] = []
    for t in tokens:
        t2 = re.sub(r"[^\w\u4e00-\u9fff:\.\-#/]", "", t, flags=re.U)
        if not t2:
            continue
        if re.fullmatch(r"[\u4e00-\u9fff]", t2):
            cjk.append(t2)
        else:
            other.append(f'"{t2}"' if any(ch in t2 for ch in ":/#") else t2)

    parts: list[str] = []
    if other:
        parts.append(" AND ".join(other[:6]))
    if cjk:
        head = cjk[:2]
        tail = cjk[2:12]
        cjk_part = " AND ".join(head)
        if tail:
            cjk_part = f"({cjk_part}) OR ({' OR '.join(tail)})"
        parts.append(cjk_part)
    if not parts:
        return ""
    return " AND ".join(parts)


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
    terms = query_terms(q)
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for term in terms:
        rows = conn.execute(
            """
            SELECT item_id, display_name FROM items
            WHERE item_id LIKE ? OR display_name LIKE ?
            LIMIT ?
            """,
            (f"%{term}%", f"%{term}%", limit),
        ).fetchall()
        for r in rows:
            if r["item_id"] in seen:
                continue
            seen.add(r["item_id"])
            out.append({"item_id": r["item_id"], "display_name": r["display_name"]})
            if len(out) >= limit:
                return out
    return out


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
