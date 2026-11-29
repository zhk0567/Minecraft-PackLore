# -*- coding: utf-8 -*-
"""从本机整合包 mods/*.jar 与原版 client jar 解析物品/方块贴图。"""
from __future__ import annotations

import os
import threading
import zipfile
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

from config import PACK_ROOT

_bytes_lock = threading.Lock()
_bytes_cache: OrderedDict[str, tuple[bytes, str] | None] = OrderedDict()
_jar_locks_guard = threading.Lock()
_jar_locks: dict[str, threading.Lock] = {}
_BYTES_CACHE_MAX = 4096

# 1x1 transparent PNG used for misses (also cached per id)
TRANSPARENT_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _candidates(item_id: str) -> list[str]:
    if ":" not in item_id:
        return []
    ns, path = item_id.split(":", 1)
    path = path.replace(".", "/")
    base = path.split("/")[-1]
    return [
        f"assets/{ns}/textures/item/{path}.png",
        f"assets/{ns}/textures/block/{path}.png",
        f"assets/{ns}/textures/item/{base}.png",
        f"assets/{ns}/textures/block/{base}.png",
        f"assets/{ns}/textures/block/{base}_side.png",
        f"assets/{ns}/textures/block/{base}_top.png",
        f"assets/{ns}/textures/block/{base}_front.png",
        f"assets/{ns}/textures/items/{base}.png",
        f"assets/{ns}/textures/blocks/{base}.png",
    ]


def _discover_extra_jars(root: Path) -> list[Path]:
    jars: list[Path] = []
    env_jar = os.environ.get("PACKLORE_VANILLA_JAR", "").strip()
    if env_jar:
        p = Path(env_jar)
        if p.exists():
            jars.append(p)

    fabric = root / ".fabric" / "remappedJars"
    if fabric.exists():
        jars.extend(fabric.rglob("client*.jar"))

    cur = root
    for _ in range(5):
        versions = cur / "versions"
        if versions.exists():
            for cand in versions.glob("*/1.20.1.jar"):
                jars.append(cand)
            for cand in versions.glob("*/*.jar"):
                if cand.stat().st_size > 10_000_000 and "forge" not in cand.name.lower():
                    jars.append(cand)
        if cur.parent == cur:
            break
        cur = cur.parent
    return jars


@lru_cache(maxsize=1)
def _jar_index() -> dict[str, tuple[str, str | None]]:
    """texture_path_lower -> (jar_or_png_path, zip_member_or_None)."""
    root = Path(str(PACK_ROOT)) if str(PACK_ROOT) else None
    index: dict[str, tuple[str, str | None]] = {}
    if not root or not root.exists():
        return index

    jar_paths: list[Path] = []
    mods = root / "mods"
    if mods.exists():
        jar_paths.extend(mods.glob("*.jar"))
    jar_paths.extend(_discover_extra_jars(root))

    seen: set[str] = set()
    for jar in jar_paths:
        key = str(jar.resolve())
        if key in seen:
            continue
        seen.add(key)
        try:
            with zipfile.ZipFile(jar, "r") as zf:
                for name in zf.namelist():
                    norm = name.replace("\\", "/")
                    if "/textures/" in norm and norm.endswith(".png"):
                        index.setdefault(norm.lower(), (key, name))
        except Exception:
            continue

    kube = root / "kubejs" / "assets"
    if kube.exists():
        for png in kube.rglob("*.png"):
            try:
                rel = png.relative_to(root / "kubejs")
            except Exception:
                continue
            tex = str(rel).replace("\\", "/").lower()
            if not tex.startswith("assets/"):
                tex = "assets/" + tex
            index.setdefault(tex, (str(png), None))
    return index


def _lock_for(path: str) -> threading.Lock:
    with _jar_locks_guard:
        lock = _jar_locks.get(path)
        if lock is None:
            lock = threading.Lock()
            _jar_locks[path] = lock
        return lock


def _read_hit(hit: tuple[str, str | None]) -> tuple[bytes, str] | None:
    path, member = hit
    p = Path(path)
    if member is None:
        if p.suffix.lower() == ".png" and p.is_file():
            return p.read_bytes(), "image/png"
        return None
    lock = _lock_for(path)
    with lock:
        try:
            with zipfile.ZipFile(path, "r") as zf:
                return zf.read(member), "image/png"
        except Exception:
            return None


def _resolve_uncached(item_id: str) -> tuple[bytes, str] | None:
    idx = _jar_index()
    if not idx:
        return None
    for cand in _candidates(item_id):
        hit = idx.get(cand.lower())
        if not hit:
            continue
        data = _read_hit(hit)
        if data:
            return data
    return None


def resolve_icon(item_id: str) -> tuple[bytes, str] | None:
    key = (item_id or "").strip()
    if not key:
        return None
    with _bytes_lock:
        cached = _bytes_cache.get(key)
        if key in _bytes_cache:
            _bytes_cache.move_to_end(key)
            return cached
    data = _resolve_uncached(key)
    with _bytes_lock:
        if key in _bytes_cache:
            _bytes_cache.move_to_end(key)
            _bytes_cache[key] = data
            return data
        _bytes_cache[key] = data
        _bytes_cache.move_to_end(key)
        while len(_bytes_cache) > _BYTES_CACHE_MAX:
            _bytes_cache.popitem(last=False)
    return data


def icon_url(item_id: str) -> str:
    from urllib.parse import quote

    return f"/api/icon?id={quote(item_id, safe=':')}"


def warmup_icon_index() -> None:
    threading.Thread(target=_jar_index, name="packlore-icon-index", daemon=True).start()


def clear_icon_cache() -> None:
    _jar_index.cache_clear()
    with _bytes_lock:
        _bytes_cache.clear()
