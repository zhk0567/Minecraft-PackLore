# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from app.db import cjk_expand
from app.query_norm import expand_query_variants, lookup_terms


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


# ---- V2 retrieval pipeline ----
def search_docs_v2(
    conn: sqlite3.Connection,
    query: str,
    limit: int = 8,
    sources: list[str] | None = None,
) -> list[dict[str, Any]]:
    variants = expand_query_variants(query)
    if not variants:
        return []

    scored: dict[str, dict[str, Any]] = {}

    def _source_clause(prefix: str = "d") -> tuple[str, list[Any]]:
        if not sources:
            return "", []
        placeholders = ",".join("?" for _ in sources)
        return f" AND {prefix}.source IN ({placeholders})", list(sources)

    def _accumulate(rows: list[sqlite3.Row], weight: float, base: float = 0.0) -> None:
        for i, r in enumerate(rows):
            doc_id = r["doc_id"]
            row_score = base + (weight / (1.0 + i))
            rec = scored.get(doc_id)
            if not rec:
                rec = {"row": r, "blend_score": 0.0}
                scored[doc_id] = rec
            rec["blend_score"] += row_score
            if "score" in r.keys():
                old_bm25 = rec.get("bm25")
                if old_bm25 is None or r["score"] < old_bm25:
                    rec["bm25"] = r["score"]

    fts_cap = max(limit * 3, 24)
    for qv in variants[:6]:
        fts_q = _fts_query(qv)
        if not fts_q:
            continue
        sql = """
        SELECT d.doc_id, d.source, d.kind, d.title, d.text, d.refs_json, d.tags,
               bm25(documents_fts) AS score
        FROM documents_fts
        JOIN documents d ON d.doc_id = documents_fts.doc_id
        WHERE documents_fts MATCH ?
        """
        s_clause, s_params = _source_clause("d")
        sql += s_clause + " ORDER BY score LIMIT ?"
        params: list[Any] = [fts_q, *s_params, fts_cap]
        try:
            rows = list(conn.execute(sql, params))
        except sqlite3.OperationalError:
            rows = []
        _accumulate(rows, weight=3.0)

    terms = lookup_terms(query, max_terms=12)
    like_cap = max(limit * 2, 16)
    for term in terms:
        like = f"%{term}%"
        sql = """
        SELECT doc_id, source, kind, title, text, refs_json, tags, 0 AS score
        FROM documents
        WHERE title LIKE ? OR text LIKE ? OR tags LIKE ? OR refs_json LIKE ?
        """
        s_clause, s_params = _source_clause("documents")
        sql += s_clause + " LIMIT ?"
        params = [like, like, like, like, *s_params, like_cap]
        rows = list(conn.execute(sql, params))
        _accumulate(rows, weight=1.5)

    boosted_terms = " ".join(variants[:3])
    boost_filter: list[tuple[str, str, float]] = [
        ("配方 合成 做法", "recipe", 1.2),
        ("标签 tag", "tag", 1.0),
        ("掉落 获取 获得 来源", "loot", 1.0),
        ("任务 主线 章节", "ftbquests", 1.0),
    ]
    for kw, kind_or_source, weight in boost_filter:
        if not any(k in boosted_terms for k in kw.split()):
            continue
        rows = list(
            conn.execute(
                """
                SELECT doc_id, source, kind, title, text, refs_json, tags, 0 AS score
                FROM documents
                WHERE (kind = ? OR source = ?) AND (title LIKE ? OR text LIKE ?)
                LIMIT ?
                """,
                (kind_or_source, kind_or_source, f"%{query.strip()}%", f"%{query.strip()}%", like_cap),
            )
        )
        _accumulate(rows, weight=weight, base=0.2)

    ranked = sorted(
        scored.values(),
        key=lambda x: (-x["blend_score"], x.get("bm25", 1e9), x["row"]["title"]),
    )[:limit]
    out: list[dict[str, Any]] = []
    for rec in ranked:
        r = rec["row"]
        out.append(
            {
                "doc_id": r["doc_id"],
                "source": r["source"],
                "kind": r["kind"],
                "title": r["title"],
                "text": r["text"][:2500],
                "refs": json.loads(r["refs_json"] or "{}"),
                "tags": r["tags"],
                "score": rec["blend_score"],
            }
        )
    return out


def lookup_item_v2(conn: sqlite3.Connection, q: str, limit: int = 20) -> list[dict[str, str]]:
    q = q.strip()
    if not q:
        return []
    terms = lookup_terms(q, max_terms=12)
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


# 覆盖旧实现，保持调用方不变
search_docs = search_docs_v2
lookup_item = lookup_item_v2
