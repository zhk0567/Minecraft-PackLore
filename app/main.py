# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import connect
from app.icons import TRANSPARENT_PNG, icon_url, resolve_icon, warmup_icon_index
from app.llm_settings import (
    active_llm,
    list_ollama_models,
    load_settings,
    llm_ready,
    save_settings,
)
from app.rag import answer_question
from app.search import lookup_item, search_docs, stats
from app.wiki import resolve_wiki_image_path, wiki_browse, wiki_get, wiki_search
from config import DATA_DIR, DB_PATH, HOST, PACK_ROOT, PORT
from ingest.crash import analyze_crash_text
from ingest.pack_identity import detect_pack_identity, format_pack_label

@asynccontextmanager
async def lifespan(_app: FastAPI):
    warmup_icon_index()
    yield


app = FastAPI(title="Minecraft PackLore", version="0.2.0", lifespan=lifespan)
STATIC = ROOT / "static"
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


def _conn():
    if not DB_PATH.exists():
        raise HTTPException(
            503,
            detail=f"知识库未构建：请先运行 python ingest/build_index.py （期望库文件 {DB_PATH}）",
        )
    return connect(DB_PATH)


def _enrich_items(items: list[dict[str, str]]) -> list[dict[str, Any]]:
    out = []
    for it in items:
        row = dict(it)
        row["icon"] = icon_url(it["item_id"])
        out.append(row)
    return out


def _enrich_hits(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for h in hits:
        refs = h.get("refs") or {}
        items = refs.get("items") or []
        if isinstance(items, list) and items:
            h["item_chips"] = [
                {"item_id": iid, "icon": icon_url(iid)} for iid in items[:12] if isinstance(iid, str)
            ]
        else:
            # try pull item ids from text
            import re

            found = re.findall(r"\b([a-z0-9_.\-]+:[a-z0-9_./\-]+)\b", h.get("text") or "")
            uniq = []
            for x in found:
                if x not in uniq:
                    uniq.append(x)
            h["item_chips"] = [{"item_id": iid, "icon": icon_url(iid)} for iid in uniq[:8]]
    return hits


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


def _wiki_file_meta() -> dict[str, Any]:
    path = DATA_DIR / "wiki" / "wiki_meta.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


@app.get("/api/health")
def health():
    ok = DB_PATH.exists()
    cfg = active_llm()
    pack = detect_pack_identity(PACK_ROOT if str(PACK_ROOT) else None)
    wiki_meta = _wiki_file_meta()
    # Prefer live pack detection; fall back to exported wiki_meta fields
    for key in ("pack_name", "pack_version", "instance_name", "mc_version"):
        if not pack.get(key) and wiki_meta.get(key):
            pack[key] = wiki_meta.get(key)
    info: dict[str, Any] = {
        "db_exists": ok,
        "db_path": str(DB_PATH),
        "pack_root": str(PACK_ROOT) if str(PACK_ROOT) else None,
        "icons_ready": bool(str(PACK_ROOT)),
        "pack": pack,
        "pack_label": format_pack_label(pack),
        "wiki_stats": wiki_meta.get("stats") if isinstance(wiki_meta.get("stats"), dict) else None,
        "wiki_built_at": wiki_meta.get("built_at"),
        "llm": {
            "provider": cfg["provider"],
            "model": cfg["model"],
            "ready": llm_ready(cfg),
            "base_url": cfg["base_url"],
        },
    }
    if ok:
        conn = connect(DB_PATH)
        info["stats"] = stats(conn)
        conn.close()
        meta = (info.get("stats") or {}).get("meta") or {}
        for key in ("pack_name", "pack_version", "instance_name", "mc_version"):
            if not pack.get(key) and meta.get(key):
                pack[key] = meta.get(key)
        info["pack"] = pack
        info["pack_label"] = format_pack_label(pack)
    return info


@app.get("/api/llm/settings")
def api_llm_settings():
    s = load_settings()
    # 脱敏：只回传是否已配置 key
    deepseek = dict(s.get("deepseek") or {})
    has_key = bool(deepseek.get("api_key"))
    deepseek["api_key"] = "" if not has_key else "********"
    deepseek["has_api_key"] = has_key
    return {
        "provider": s.get("provider"),
        "ollama": s.get("ollama"),
        "deepseek": deepseek,
        "active": active_llm(s),
        "ready": llm_ready(active_llm(s)),
    }


class LlmSettingsBody(BaseModel):
    provider: str | None = None
    ollama: dict[str, Any] | None = None
    deepseek: dict[str, Any] | None = None


@app.post("/api/llm/settings")
def api_llm_settings_save(body: LlmSettingsBody):
    cur = load_settings()
    out = dict(cur)
    if body.provider:
        if body.provider not in ("ollama", "deepseek"):
            raise HTTPException(400, detail="provider 只能是 ollama 或 deepseek")
        out["provider"] = body.provider
    if body.ollama:
        block = dict(out.get("ollama") or {})
        block.update(body.ollama)
        out["ollama"] = block
    if body.deepseek:
        block = dict(out.get("deepseek") or {})
        for k, v in body.deepseek.items():
            if k == "api_key" and v == "********":
                continue
            block[k] = v
        out["deepseek"] = block
    save_settings(out)
    return {"ok": True, "settings": api_llm_settings()}


@app.get("/api/llm/ollama/models")
async def api_ollama_models():
    try:
        models = await list_ollama_models()
        return {"ok": True, "models": models}
    except Exception as e:
        return {"ok": False, "models": [], "error": str(e)}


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
        hits = search_docs(conn, q, limit=limit, sources=sources)
        return {"query": q, "hits": _enrich_hits(hits)}
    finally:
        conn.close()


@app.get("/api/items")
def api_items(q: str, limit: int = 20):
    conn = _conn()
    try:
        return {"query": q, "items": _enrich_items(lookup_item(conn, q, limit=limit))}
    finally:
        conn.close()


_ICON_HIT_CACHE = "public, max-age=604800, immutable"
_ICON_MISS_CACHE = "public, max-age=86400"


@app.get("/api/icon")
def api_icon(id: str = Query(..., min_length=3)):
    data = resolve_icon(id)
    if not data:
        return Response(
            TRANSPARENT_PNG,
            media_type="image/png",
            headers={"Cache-Control": _ICON_MISS_CACHE},
        )
    body, ctype = data
    return Response(body, media_type=ctype, headers={"Cache-Control": _ICON_HIT_CACHE})


@app.get("/api/quests/overview")
def api_quests_overview():
    """从已索引的任务章节文档汇总分组卡片。"""
    conn = _conn()
    try:
        rows = conn.execute(
            """
            SELECT doc_id, title, text, refs_json FROM documents
            WHERE source='ftbquests' AND kind='quest_chapter'
            ORDER BY title
            """
        ).fetchall()
        groups: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            refs = json.loads(r["refs_json"] or "{}")
            g = refs.get("group") or "未分组"
            groups.setdefault(g, []).append(
                {
                    "doc_id": r["doc_id"],
                    "title": refs.get("chapter") or r["title"],
                    "preview": (r["text"] or "")[:180],
                }
            )
        cards = [
            {
                "group": g,
                "count": len(chs),
                "chapters": chs[:12],
                "icon": _group_emoji(g),
            }
            for g, chs in groups.items()
        ]
        cards.sort(key=lambda x: (-x["count"], x["group"]))
        return {"groups": cards}
    finally:
        conn.close()


def _group_emoji(g: str) -> str:
    mapping = [
        ("机制", "⚙️"),
        ("快捷键", "⌨️"),
        ("Wiki", "📖"),
        ("旅途", "🗺️"),
        ("商店", "🏪"),
        ("以物易物", "🏪"),
        ("载具", "🚚"),
        ("饮食", "🍲"),
        ("酿造", "🧪"),
        ("建筑", "🏡"),
        ("装饰", "🎨"),
        ("装备", "⚔️"),
        ("职业", "🛡️"),
        ("BOSS", "🐉"),
        ("维度", "🌌"),
        ("成就", "🏆"),
        ("鸣谢", "🙏"),
    ]
    for k, e in mapping:
        if k in g:
            return e
    return "📌"


class AskBody(BaseModel):
    question: str = Field(min_length=1)
    sources: list[str] | None = None
    limit: int = 8
    entry_id: str | None = None


@app.get("/api/wiki/search")
def api_wiki_search(
    q: str = Query(..., min_length=1),
    limit: int = Query(24, ge=1, le=60),
    kind: str | None = None,
):
    conn = _conn()
    try:
        return {"hits": wiki_search(conn, q, limit=limit, kind=kind)}
    finally:
        conn.close()


@app.get("/api/wiki/entry")
def api_wiki_entry(id: str = Query(..., min_length=1)):
    conn = _conn()
    try:
        data = wiki_get(conn, id)
        if not data:
            raise HTTPException(404, detail="词条未找到")
        return data
    finally:
        conn.close()


@app.get("/api/wiki/image")
def api_wiki_image(path: str = Query(..., min_length=1)):
    image_path = resolve_wiki_image_path(path)
    if not image_path:
        raise HTTPException(404, detail="图片未找到")
    return FileResponse(image_path)


@app.get("/api/wiki/browse")
def api_wiki_browse(
    kind: str = Query("item"),
    limit: int = Query(48, ge=1, le=200),
    offset: int = Query(0, ge=0),
    tab: str | None = None,
    scope: str | None = None,
):
    conn = _conn()
    try:
        kind = (kind or "item").strip() or "item"
        scope_norm = (scope or "").strip() or None
        tab_norm = (tab or "").strip() or None
        return wiki_browse(
            conn,
            kind,
            limit=limit,
            offset=offset,
            tab=tab_norm,
            scope=scope_norm,
        )
    finally:
        conn.close()


@app.post("/api/ask")
async def api_ask(body: AskBody):
    conn = _conn()
    try:
        entry_ctx = None
        if body.entry_id:
            entry_ctx = wiki_get(conn, body.entry_id)
        data = await answer_question(
            conn,
            body.question,
            sources=body.sources,
            limit=body.limit,
            entry_context=entry_ctx,
        )
        data["hits"] = _enrich_hits(data.get("hits") or [])
        data["items"] = _enrich_items(data.get("items") or [])
        data["entry_id"] = body.entry_id
        return data
    finally:
        conn.close()


class CrashBody(BaseModel):
    text: str = Field(min_length=20)


@app.post("/api/crash/analyze")
async def api_crash(body: CrashBody):
    analysis = analyze_crash_text(body.text)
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
        hits = _enrich_hits(
            search_docs(conn, q or "crash", limit=6, sources=["crash", "config", "kubejs", "ftbquests"])
        )
        advice = await answer_question(
            conn,
            f"请根据崩溃信息协助排查：\n{analysis.get('exception')}\n{analysis.get('description')}\n"
            f"相关提示：{analysis.get('mixin_hints')}\n堆栈模组线索：{analysis.get('stack_mod_hints')}",
            sources=["crash", "config", "kubejs", "ftbquests"],
            limit=6,
        )
        advice["hits"] = _enrich_hits(advice.get("hits") or [])
    finally:
        conn.close()
    return {"analysis": analysis, "related": hits, "advice": advice}


def run() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=False)


if __name__ == "__main__":
    run()
