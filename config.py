# -*- coding: utf-8 -*-
"""PackLore paths and optional LLM settings. No personal absolute paths as defaults."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "knowledge.db"

PACK_ROOT = Path(
    os.environ.get("PACKLORE_PACK_ROOT")
    or os.environ.get("UTOPIA_PACK_ROOT")
    or ""
)

# Legacy env fallbacks (preferred: UI / data/llm_settings.json via app.llm_settings)
LLM_BASE_URL = os.environ.get("PACKLORE_LLM_BASE_URL", "http://127.0.0.1:11434")
LLM_API_KEY = os.environ.get(
    "PACKLORE_LLM_API_KEY",
    os.environ.get("UTOPIA_LLM_API_KEY", os.environ.get("DEEPSEEK_API_KEY", "")),
)
LLM_MODEL = os.environ.get("PACKLORE_LLM_MODEL", "qwen3:8b")

HOST = os.environ.get("PACKLORE_HOST", "127.0.0.1")
PORT = int(os.environ.get("PACKLORE_PORT", "8787"))


def require_pack_root() -> Path:
    if not str(PACK_ROOT):
        raise SystemExit(
            "Set PACKLORE_PACK_ROOT to your modpack/.minecraft directory "
            "(contains mods/, config/, …). See .env.example."
        )
    if not PACK_ROOT.exists():
        raise SystemExit(f"PACKLORE_PACK_ROOT does not exist: {PACK_ROOT}")
    return PACK_ROOT
