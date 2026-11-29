# -*- coding: utf-8 -*-
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import connect
from app.rag import answer_question
from app.search import lookup_item, search_docs, stats
from config import DB_PATH, HOST, PORT
from ingest.crash import analyze_crash_text

app = FastAPI(title="Minecraft PackLore", version="0.1.0")
STATIC = ROOT / "static"
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


def _conn():
    if not DB_PATH.exists():
        raise HTTPException(
            503,
            detail=f"知识库未构建：请先运行 python ingest/build_index.py （期望库文件 {DB_PATH}）",
        )
    return connect(DB_PATH)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    ok = DB_PATH.exists()
    info: dict[str, Any] = {"db_exists": ok, "db_path": str(DB_PATH)}
    if ok:
        conn = connect(DB_PATH)
        info["stats"] = stats(conn)
        conn.close()
    return info


@app.get("/api/stats")
def api_stats():
    conn = _conn()
    try:
        return stats(conn)
    finally:
        conn.close()


@app.get("/api/search")
def api_search(q: str, limit: int = 10, source: str | None = None):
    conn = _conn()
    try:
        sources = [s.strip() for s in source.split(",")] if source else None
        return {"query": q, "hits": search_docs(conn, q, limit=limit, sources=sources)}
    finally:
        conn.close()


@app.get("/api/items")
def api_items(q: str, limit: int = 20):
    conn = _conn()
    try:
        return {"query": q, "items": lookup_item(conn, q, limit=limit)}
    finally:
        conn.close()


class AskBody(BaseModel):
    question: str = Field(min_length=1)
    sources: list[str] | None = None
    limit: int = 8


@app.post("/api/ask")
async def api_ask(body: AskBody):
    conn = _conn()
    try:
        return await answer_question(conn, body.question, sources=body.sources, limit=body.limit)
    finally:
        conn.close()


class CrashBody(BaseModel):
    text: str = Field(min_length=20)


@app.post("/api/crash/analyze")
async def api_crash(body: CrashBody):
    analysis = analyze_crash_text(body.text)
    # 用异常/描述再检索知识库
    conn = _conn()
    try:
        q = " ".join(
            x
            for x in [
                analysis.get("description") or "",
                analysis.get("exception") or "",
                " ".join(analysis.get("mixin_hints") or []),
            ]
            if x
        )
        hits = search_docs(conn, q or "crash", limit=6, sources=["crash", "config", "kubejs", "quest"])
        advice = await answer_question(
            conn,
            f"请根据崩溃信息协助排查：\n{analysis.get('exception')}\n{analysis.get('description')}\n"
            f"相关提示：{analysis.get('mixin_hints')}\n堆栈模组线索：{analysis.get('stack_mod_hints')}",
            sources=["crash", "config", "kubejs", "ftbquests", "quest"],
            limit=6,
        )
    finally:
        conn.close()
    return {"analysis": analysis, "related": hits, "advice": advice}


def run() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=False)


if __name__ == "__main__":
    run()
