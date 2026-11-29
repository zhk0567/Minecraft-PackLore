# -*- coding: utf-8 -*-
"""检索增强问答：强制基于引用作答。"""
from __future__ import annotations

import json
from typing import Any

import httpx
import sqlite3

from app.search import lookup_item, search_docs
from config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL


SYSTEM_PROMPT = """你是 Minecraft PackLore：Minecraft 整合包本地知识助手（当前索引来自用户本机整合包数据）。
规则：
1. 只能根据用户问题和提供的【知识库检索结果】作答；不要编造模组机制、配方或任务。
2. 若检索结果不足以回答，明确说「知识库未收录」并说明缺什么。
3. 回答用简体中文，条理清晰；涉及物品尽量同时给出中文名与物品ID。
4. 文末必须列出「引用」列表：用检索结果的 title / path / recipe_id / quest 等字段。
5. 不要声称你玩过游戏或有实时世界状态。"""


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
) -> dict[str, Any]:
    hits = search_docs(conn, question, limit=limit, sources=sources)
    # 若问题像物品名，附加物品表命中
    items = lookup_item(conn, question, limit=8)
    item_note = ""
    if items:
        item_note = "物品名表命中：\n" + "\n".join(
            f"- {it['display_name']} (`{it['item_id']}`)" for it in items
        )

    if not hits and not items:
        return {
            "answer": "知识库未收录与该问题直接相关的内容。可换个关键词（任务名、物品ID、机制名），或先确认已运行索引构建。",
            "hits": [],
            "items": [],
            "model": None,
        }

    context = _format_context(hits)
    if item_note:
        context = item_note + "\n\n" + context

    if not LLM_API_KEY:
        # 无 API Key：返回检索摘要（仍可用）
        bullets = []
        for h in hits[:5]:
            bullets.append(f"- **{h['title']}**\n\n{h['text'][:500]}")
        answer = (
            "未配置 `UTOPIA_LLM_API_KEY`，以下为检索原文摘要（非模型生成）：\n\n"
            + "\n\n".join(bullets)
            + "\n\n引用：\n"
            + "\n".join(f"- {h['title']}" for h in hits)
        )
        return {"answer": answer, "hits": hits, "items": items, "model": None}

    user_msg = f"用户问题：{question}\n\n【知识库检索结果】\n{context}"
    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        "temperature": 0.2,
    }
    url = LLM_BASE_URL.rstrip("/") + "/v1/chat/completions"
    async with httpx.AsyncClient(timeout=90.0) as client:
        r = await client.post(
            url,
            headers={"Authorization": f"Bearer {LLM_API_KEY}"},
            json=payload,
        )
        r.raise_for_status()
        data = r.json()
    answer = data["choices"][0]["message"]["content"]
    return {"answer": answer, "hits": hits, "items": items, "model": LLM_MODEL}
