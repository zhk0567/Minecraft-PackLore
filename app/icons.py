# -*- coding: utf-8 -*-
"""从本机整合包 mods/*.jar 与原版 client jar 解析物品/方块贴图。"""
from __future__ import annotations

import os
import zipfile
from functools import lru_cache
from pathlib import Path

from config import PACK_ROOT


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

    # Fabric remapped client
    fabric = root / ".fabric" / "remappedJars"
    if fabric.exists():
        jars.extend(fabric.rglob("client*.jar"))

    # Walk up looking for versions/1.20.1/1.20.1.jar (common launcher layout)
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
def _jar_index() -> dict[str, str]:
    """texture_path_lower -> jar absolute path OR filesystem png path."""
    root = Path(str(PACK_ROOT)) if str(PACK_ROOT) else None
    index: dict[str, str] = {}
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
                        index.setdefault(norm.lower(), str(jar))
        except Exception:
            continue

    kube = root / "kubejs" / "assets"
    if kube.exists():
        for png in kube.rglob("*.png"):
            try:
                rel = png.relative_to(root / "kubejs")
            except Exception:
                continue
            key = str(rel).replace("\\", "/").lower()
            if not key.startswith("assets/"):
                key = "assets/" + key
            index.setdefault(key, str(png))
    return index


def resolve_icon(item_id: str) -> tuple[bytes, str] | None:
    idx = _jar_index()
    if not idx:
        return None
    for cand in _candidates(item_id):
        key = cand.lower()
        hit = idx.get(key)
        if not hit:
            continue
        p = Path(hit)
        if p.suffix.lower() == ".png" and p.is_file():
            return p.read_bytes(), "image/png"
        if p.suffix.lower() == ".jar":
            try:
                with zipfile.ZipFile(p, "r") as zf:
                    for name in zf.namelist():
                        if name.replace("\\", "/").lower() == key:
                            return zf.read(name), "image/png"
            except Exception:
                continue
    return None


def icon_url(item_id: str) -> str:
    from urllib.parse import quote

    return f"/api/icon?id={quote(item_id, safe=':')}"


def clear_icon_cache() -> None:
    _jar_index.cache_clear()
