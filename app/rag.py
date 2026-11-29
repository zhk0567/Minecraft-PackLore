# -*- coding: utf-8 -*-
"""检索增强问答：强制基于引用作答。"""
from __future__ import annotations

import json
from typing import Any

import httpx
import sqlite3

from app.llm_settings import active_llm, llm_ready
from app.search import lookup_item, search_docs
from app.wiki import wiki_get, wiki_search


SYSTEM_PROMPT = """你是 Minecraft PackLore：Minecraft 整合包本地知识助手（当前索引来自用户本机整合包数据）。
规则：
1. 只能根据用户问题和提供的【知识库检索结果】作答；不要编造模组机制、配方或任务。
2. 若检索结果不足以回答，明确说「知识库未收录」并说明缺什么。
3. 回答用简体中文，条理清晰；涉及物品尽量同时给出中文名与物品ID。
4. 文末必须列出「引用」列表：用检索结果的 title / path / recipe_id / quest 等字段。
5. 不要声称你玩过游戏或有实时世界状态。"""


def _slim_wiki(e: dict[str, Any]) -> dict[str, Any]:
    slim: dict[str, Any] = {
        "id": e.get("id"),
        "kind": e.get("kind"),
        "title": e.get("title"),
    }
    for k in ("durability", "notes", "spawn_egg"):
        if e.get(k) not in (None, ""):
            slim[k] = e[k]
    text = e.get("text")
    if text:
        slim["text"] = str(text)[:800]
    if e.get("mobs"):
        slim["mobs"] = e["mobs"][:12]
    if e.get("loot_items"):
        slim["loot_items"] = e["loot_items"][:16]
    if e.get("loot_tables"):
        slim["loot_tables"] = e["loot_tables"][:8]
    if e.get("crafted_by"):
        slim["crafted_by"] = e["crafted_by"][:2]
    if e.get("used_in"):
        slim["used_in"] = e["used_in"][:2]
    return slim


def _wiki_bundle(conn: sqlite3.Connection, question: str, entry_context: dict[str, Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    if entry_context and entry_context.get("id"):
        out.append(_slim_wiki(entry_context))
        seen.add(str(entry_context["id"]))
    for h in wiki_search(conn, question, limit=6):
        eid = h.get("id")
        if not eid or eid in seen:
            continue
        full = wiki_get(conn, eid)
        if not full:
            continue
        out.append(_slim_wiki(full))
        seen.add(eid)
        if len(out) >= 5:
            break
    return out


def _format_context(hits: list[dict[str, Any]]) -> str:
    parts = []
    for i, h in enumerate(hits, 1):
        refs = h.get("refs") or {}
        parts.append(
            f"### 片段{i}\n"
            f"title: {h.get('title')}\n"
            f"source: {h.get('source')} / {h.get('kind')}\n"
            f"refs: {json.dumps(refs, ensure_ascii=False)}\n"
            f"content:\n{h.get('text')}\n"
        )
    return "\n".join(parts)


async def answer_question(
    conn: sqlite3.Connection,
    question: str,
    sources: list[str] | None = None,
    limit: int = 8,
    entry_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    hits = search_docs(conn, question, limit=limit, sources=sources)
    items = lookup_item(conn, question, limit=8)
    wiki_entries = _wiki_bundle(conn, question, entry_context)
    for w in wiki_entries:
        if w.get("kind") != "item" or not w.get("id"):
            continue
        if any(it["item_id"] == w["id"] for it in items):
            continue
        items.append({"item_id": w["id"], "display_name": w.get("title") or w["id"]})

    item_note = ""
    if items:
        item_note = "物品名表命中：\n" + "\n".join(
            f"- {it['display_name']} (`{it['item_id']}`)" for it in items
        )
    if wiki_entries:
        item_note = (
            "Wiki词条：\n"
            + json.dumps(wiki_entries, ensure_ascii=False)[:4000]
            + ("\n\n" + item_note if item_note else "")
        )

    if not hits and not items and not wiki_entries:
        return {
            "answer": "知识库未收录与该问题直接相关的内容。可换个关键词（任务名、物品ID、机制名），或先确认已运行索引构建。",
            "hits": [],
            "items": [],
            "model": None,
            "provider": None,
        }

    context = _format_context(hits)
    if item_note:
        context = item_note + "\n\n" + context

    cfg = active_llm()
    if not llm_ready(cfg):
        bullets = []
        for h in hits[:5]:
            bullets.append(f"- **{h['title']}**\n\n{h['text'][:500]}")
        if not bullets and wiki_entries:
            bullets.append("**Wiki**\n\n" + json.dumps(wiki_entries, ensure_ascii=False)[:1500])
        preface = (
            "当前提供方为 DeepSeek，但尚未填写 API Key。"
            "请在「AI 设置」中填入 Key，或切换到 Ollama。\n\n"
            "以下为检索原文摘要（非模型生成）：\n\n"
            if cfg["provider"] == "deepseek"
            else "模型未就绪。以下为检索原文摘要（非模型生成）：\n\n"
        )
        answer = (
            preface
            + "\n\n".join(bullets)
            + "\n\n引用：\n"
            + "\n".join(f"- {h['title']}" for h in hits)
        )
        return {
            "answer": answer,
            "hits": hits,
            "items": items,
            "model": None,
            "provider": cfg["provider"],
        }

    user_msg = f"用户问题：{question}\n\n【知识库检索结果】\n{context}"
    payload = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        "temperature": 0.2,
    }
    timeout = 180.0 if cfg["provider"] == "ollama" else 90.0
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.post(
            cfg["chat_url"],
            headers={"Authorization": f"Bearer {cfg['api_key']}"},
            json=payload,
        )
        r.raise_for_status()
        data = r.json()
    answer = data["choices"][0]["message"]["content"]
    return {
        "answer": answer,
        "hits": hits,
        "items": items,
        "model": cfg["model"],
        "provider": cfg["provider"],
    }
