# -*- coding: utf-8 -*-
"""LLM 提供方配置：Ollama / DeepSeek（可运行时切换，持久化到 data/llm_settings.json）。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import os

import httpx

from config import DATA_DIR

SETTINGS_PATH = DATA_DIR / "llm_settings.json"

DEFAULTS: dict[str, Any] = {
    "provider": "ollama",  # ollama | deepseek
    "ollama": {
        "base_url": "http://127.0.0.1:11434",
        "model": "qwen3:8b",
        "api_key": "ollama",
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
        "api_key": "",
    },
}


def _env_seed() -> dict[str, Any]:
    """可选：用环境变量预填 DeepSeek（兼容旧 .env）；默认提供方仍是 Ollama。"""
    overlay: dict[str, Any] = {}
    key = (
        os.environ.get("PACKLORE_LLM_API_KEY")
        or os.environ.get("UTOPIA_LLM_API_KEY")
        or os.environ.get("DEEPSEEK_API_KEY")
        or ""
    )
    base = os.environ.get("PACKLORE_LLM_BASE_URL")
    model = os.environ.get("PACKLORE_LLM_MODEL")
    ds: dict[str, Any] = {}
    if key:
        ds["api_key"] = key
    if base and "deepseek" in base.lower():
        ds["base_url"] = base
    if model and model.startswith("deepseek"):
        ds["model"] = model
    if ds:
        overlay["deepseek"] = ds
    return overlay


def _merge(base: dict, overlay: dict) -> dict:
    out = dict(base)
    for k, v in overlay.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_settings() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    seeded = _merge(DEFAULTS, _env_seed())
    if SETTINGS_PATH.exists():
        try:
            raw = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            return _merge(seeded, raw)
        except Exception:
            pass
    save_settings(seeded)
    return json.loads(json.dumps(seeded))


def save_settings(settings: dict[str, Any]) -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    merged = _merge(DEFAULTS, settings)
    # 不把空 deepseek key 以外的敏感信息写坏结构
    SETTINGS_PATH.write_text(
        json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return merged


def active_llm(settings: dict[str, Any] | None = None) -> dict[str, str]:
    s = settings or load_settings()
    provider = s.get("provider") or "ollama"
    if provider not in ("ollama", "deepseek"):
        provider = "ollama"
    block = s.get(provider) or DEFAULTS[provider]
    base = str(block.get("base_url") or DEFAULTS[provider]["base_url"]).rstrip("/")
    model = str(block.get("model") or DEFAULTS[provider]["model"])
    key = str(block.get("api_key") or "")
    if provider == "ollama" and not key:
        key = "ollama"
    return {
        "provider": provider,
        "base_url": base,
        "model": model,
        "api_key": key,
        "chat_url": base + "/v1/chat/completions",
    }


def llm_ready(cfg: dict[str, str] | None = None) -> bool:
    c = cfg or active_llm()
    if c["provider"] == "ollama":
        return True  # 本地不必填 key
    return bool(c.get("api_key"))


async def list_ollama_models(base_url: str | None = None) -> list[dict[str, str]]:
    s = load_settings()
    base = (base_url or s["ollama"]["base_url"]).rstrip("/")
    # native tags API
    url = base.replace("/v1", "") + "/api/tags"
    async with httpx.AsyncClient(timeout=5.0) as client:
        r = await client.get(url)
        r.raise_for_status()
        data = r.json()
    out = []
    for m in data.get("models") or []:
        name = m.get("name") or m.get("model") or ""
        caps = m.get("capabilities") or []
        if "embedding" in caps and "completion" not in caps:
            continue
        out.append({"name": name, "size": str(m.get("size", "")), "details": m.get("details") or {}})
    return out
