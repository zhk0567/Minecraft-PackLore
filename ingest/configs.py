# -*- coding: utf-8 -*-
"""索引 config / defaultconfigs 文本配置。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

TEXT_EXT = {".json", ".json5", ".toml", ".properties", ".cfg", ".txt", ".snbt", ".yml", ".yaml"}


def _chunk(text: str, max_chars: int = 1500) -> list[str]:
    lines = text.splitlines()
    out: list[str] = []
    buf: list[str] = []
    size = 0
    for line in lines:
        if size + len(line) + 1 > max_chars and buf:
            out.append("\n".join(buf))
            buf, size = [], 0
        buf.append(line)
        size += len(line) + 1
    if buf:
        out.append("\n".join(buf))
    return out


def parse_configs(pack_root: Path, max_files: int = 900) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    roots = [pack_root / "config", pack_root / "defaultconfigs"]
    files: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            if p.suffix.lower() not in TEXT_EXT:
                continue
            # 跳过已由 quests 管线处理的任务正文（避免重复巨大）
            if "ftbquests" in p.parts and p.suffix.lower() == ".snbt" and "chapters" in p.parts:
                continue
            files.append(p)

    files = sorted(files)[:max_files]
    for path in files:
        try:
            if path.stat().st_size > 2_000_000:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        rel = str(path.relative_to(pack_root))
        for i, chunk in enumerate(_chunk(text)):
            docs.append(
                {
                    "doc_id": f"config:{rel}:{i}",
                    "source": "config",
                    "kind": "config",
                    "title": f"配置 · {path.name}#{i + 1}",
                    "text": f"路径：{rel}\n\n{chunk}",
                    "refs": {"path": str(path), "chunk": i},
                    "tags": f"config,{path.suffix}",
                }
            )
    return docs
