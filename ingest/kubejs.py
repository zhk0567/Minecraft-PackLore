# -*- coding: utf-8 -*-
"""索引 KubeJS 魔改脚本。"""
from __future__ import annotations

from pathlib import Path
from typing import Any


def _chunk_script(text: str, max_chars: int = 1200) -> list[str]:
    lines = text.splitlines()
    chunks: list[str] = []
    buf: list[str] = []
    size = 0
    for line in lines:
        if size + len(line) + 1 > max_chars and buf:
            chunks.append("\n".join(buf))
            buf = []
            size = 0
        buf.append(line)
        size += len(line) + 1
    if buf:
        chunks.append("\n".join(buf))
    return chunks


def parse_kubejs(pack_root: Path) -> list[dict[str, Any]]:
    root = pack_root / "kubejs"
    docs: list[dict[str, Any]] = []
    if not root.exists():
        return docs

    patterns = [
        "server_scripts/**/*.js",
        "startup_scripts/**/*.js",
        "client_scripts/**/*.js",
    ]
    files: list[Path] = []
    for pat in patterns:
        files.extend(root.glob(pat))

    for path in sorted(set(files)):
        if path.name.lower().startswith("example") and path.stat().st_size < 200:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        rel = str(path.relative_to(pack_root))
        for i, chunk in enumerate(_chunk_script(text)):
            docs.append(
                {
                    "doc_id": f"kubejs:{rel}:{i}",
                    "source": "kubejs",
                    "kind": "kubejs_script",
                    "title": f"KubeJS · {path.name}#{i + 1}",
                    "text": f"文件：{rel}\n\n{chunk}",
                    "refs": {"path": str(path), "chunk": i},
                    "tags": "kubejs,recipe,modpack",
                }
            )
    return docs
