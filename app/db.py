# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterable


SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY,
  source TEXT NOT NULL,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  text TEXT NOT NULL,
  refs_json TEXT NOT NULL,
  tags TEXT
);

CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
  doc_id UNINDEXED,
  source UNINDEXED,
  kind UNINDEXED,
  title,
  body,
  tags,
  tokenize = 'unicode61'
);

CREATE TABLE IF NOT EXISTS items (
  item_id TEXT PRIMARY KEY,
  display_name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wiki_entries (
  entry_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  data_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS wiki_entries_kind_title ON wiki_entries(kind, title);

CREATE VIRTUAL TABLE IF NOT EXISTS wiki_fts USING fts5(
  entry_id UNINDEXED,
  kind UNINDEXED,
  title,
  keywords,
  tokenize = 'unicode61'
);
"""


_CJK_RE = re.compile(r"([\u4e00-\u9fff])")
_CJK_WORD = re.compile(r"[\u4e00-\u9fff]{2,}")
_ASCII_TOKEN = re.compile(r"[a-zA-Z][a-zA-Z0-9_:\.\-]{1,}")


def query_terms(q: str) -> list[str]:
    """从问句里抽出可检索词，避免整句 LIKE 匹配失败。"""
    q = (q or "").strip()
    if not q:
        return []
    terms: list[str] = []
    seen: set[str] = set()
    for t in _CJK_WORD.findall(q) + _ASCII_TOKEN.findall(q):
        if t not in seen:
            seen.add(t)
            terms.append(t)
    if q not in seen and len(q) <= 32:
        terms.insert(0, q)
    return terms or [q]


def cjk_expand(text: str) -> str:
    """在汉字间插入空格，便于 FTS5 unicode61 检索。"""
    if not text:
        return ""
    # 配方等长文本只索引前 1200 字，避免构建过慢
    if len(text) > 1200:
        text = text[:1200]
    return re.sub(r"\s+", " ", _CJK_RE.sub(r" \1 ", text)).strip()


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    # Index wiki_entries_kind_title is created in SCHEMA after wiki_entries exists
    # (via init_db / reset_db). Do not CREATE INDEX here — fresh DBs have no table yet.
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def reset_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        DROP TABLE IF EXISTS documents_fts;
        DROP TABLE IF EXISTS documents;
        DROP TABLE IF EXISTS items;
        DROP TABLE IF EXISTS meta;
        DROP TABLE IF EXISTS wiki_fts;
        DROP TABLE IF EXISTS wiki_entries;
        """
    )
    init_db(conn)


def upsert_wiki_entries(conn: sqlite3.Connection, bundle: dict[str, Any]) -> int:
    conn.execute("DELETE FROM wiki_fts")
    conn.execute("DELETE FROM wiki_entries")
    n = 0
    by_id: dict[str, dict[str, Any]] = {}
    for key in ("items", "mobs", "structures", "lore"):
        for e in bundle.get(key) or []:
            by_id[e["id"]] = e
    search_kw = {s["id"]: s.get("keywords") or s.get("title") or "" for s in bundle.get("search") or []}
    for eid, e in by_id.items():
        title = e.get("title") or eid
        kind = e.get("kind") or "item"
        conn.execute(
            "INSERT OR REPLACE INTO wiki_entries(entry_id, kind, title, data_json) VALUES (?,?,?,?)",
            (eid, kind, title, json.dumps(e, ensure_ascii=False)),
        )
        aliases = e.get("aliases") if isinstance(e, dict) else None
        notes = e.get("notes") if isinstance(e, dict) else None
        kw = " ".join(
            x
            for x in [
                str(search_kw.get(eid) or title),
                " ".join(aliases) if isinstance(aliases, list) else "",
                str(notes or ""),
            ]
            if x
        )
        conn.execute(
            "INSERT INTO wiki_fts(entry_id, kind, title, keywords) VALUES (?,?,?,?)",
            (eid, kind, cjk_expand(title), cjk_expand(kw)),
        )
        n += 1
        if n % 2000 == 0:
            conn.commit()
    conn.commit()
    return n


def insert_documents(conn: sqlite3.Connection, docs: Iterable[dict[str, Any]]) -> int:
    n = 0
    for d in docs:
        refs = d.get("refs") or {}
        title = d.get("title", "")
        text = d.get("text", "")
        tags = d.get("tags", "")
        conn.execute(
            """
            INSERT OR REPLACE INTO documents(doc_id, source, kind, title, text, refs_json, tags)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                d["doc_id"],
                d.get("source", ""),
                d.get("kind", ""),
                title,
                text,
                json.dumps(refs, ensure_ascii=False),
                tags,
            ),
        )
        conn.execute("DELETE FROM documents_fts WHERE doc_id = ?", (d["doc_id"],))
        conn.execute(
            """
            INSERT INTO documents_fts(doc_id, source, kind, title, body, tags)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                d["doc_id"],
                d.get("source", ""),
                d.get("kind", ""),
                cjk_expand(title),
                cjk_expand(text),
                cjk_expand(tags),
            ),
        )
        n += 1
        if n % 2000 == 0:
            conn.commit()
    conn.commit()
    return n


def upsert_items(conn: sqlite3.Connection, name_map: dict[str, str]) -> int:
    for iid, name in name_map.items():
        conn.execute(
            "INSERT OR REPLACE INTO items(item_id, display_name) VALUES (?, ?)",
            (iid, name),
        )
    conn.commit()
    return len(name_map)


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
        (key, value),
    )
    conn.commit()
