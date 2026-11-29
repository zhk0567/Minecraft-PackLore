# -*- coding: utf-8 -*-
"""Detect modpack display name / version from local instance paths & meta files."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ingest.snbt_util import extract_field_string, strip_mc_format

# Trailing semver-ish suffix: 乌托邦探险之旅-3.5.2 / Pack Name 1.2.3
_VERSION_TAIL = re.compile(
    r"^(?P<name>.+?)[\s_\-]+(?P<ver>v?\d+(?:\.\d+){1,3}(?:[-_][0-9A-Za-z.]+)?)$",
    re.UNICODE,
)


def _instance_dir(pack_root: Path) -> Path:
    """PACK_ROOT is usually …/instances/<name>/.minecraft — prefer instance folder."""
    if pack_root.name.lower() == ".minecraft" and pack_root.parent.name:
        return pack_root.parent
    return pack_root


def _read_instance_cfg_name(instance_dir: Path) -> str | None:
    cfg = instance_dir / "instance.cfg"
    if not cfg.is_file():
        return None
    try:
        text = cfg.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r"^name\s*=\s*(.+)\s*$", text, re.MULTILINE)
    if not m:
        return None
    return strip_mc_format(m.group(1).strip()) or None


def _read_quest_title(pack_root: Path) -> str | None:
    data_path = pack_root / "config" / "ftbquests" / "quests" / "data.snbt"
    if not data_path.is_file():
        # pack_root may already be instance dir
        alt = pack_root / ".minecraft" / "config" / "ftbquests" / "quests" / "data.snbt"
        data_path = alt if alt.is_file() else data_path
    if not data_path.is_file():
        return None
    try:
        text = data_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    title = extract_field_string(text, "title")
    return title or None


def _read_mc_version(instance_dir: Path) -> str | None:
    mmc = instance_dir / "mmc-pack.json"
    if not mmc.is_file():
        return None
    try:
        data = json.loads(mmc.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return None
    for comp in data.get("components") or []:
        if not isinstance(comp, dict):
            continue
        if comp.get("uid") == "net.minecraft" and comp.get("version"):
            return str(comp["version"])
    return None


def _split_name_version(raw: str) -> tuple[str, str | None]:
    raw = strip_mc_format(raw).strip()
    if not raw:
        return "", None
    m = _VERSION_TAIL.match(raw)
    if not m:
        return raw, None
    name = m.group("name").strip(" -_")
    ver = m.group("ver").lstrip("vV")
    return (name or raw), ver


def detect_pack_identity(pack_root: Path | str | None) -> dict[str, Any]:
    """Return pack_name / pack_version / instance_name / mc_version / built_at helpers."""
    out: dict[str, Any] = {
        "pack_name": None,
        "pack_version": None,
        "instance_name": None,
        "mc_version": None,
        "pack_root": None,
    }
    if not pack_root:
        return out
    root = Path(pack_root)
    out["pack_root"] = str(root)
    if not root.exists():
        return out

    # Prefer .minecraft as content root for quests; instance dir for launcher meta
    content_root = root
    if (root / ".minecraft").is_dir() and not (root / "mods").is_dir():
        content_root = root / ".minecraft"
    instance_dir = _instance_dir(content_root if content_root.name.lower() == ".minecraft" else root)

    instance_name = _read_instance_cfg_name(instance_dir) or instance_dir.name
    out["instance_name"] = instance_name or None
    out["mc_version"] = _read_mc_version(instance_dir)

    quest_title = _read_quest_title(content_root)
    folder_name, folder_ver = _split_name_version(instance_dir.name)
    cfg_name, cfg_ver = _split_name_version(instance_name or "")

    pack_name = quest_title or cfg_name or folder_name or instance_name
    pack_version = cfg_ver or folder_ver

    # If quest title lacks version but instance folder has it, keep both
    if pack_name and not pack_version and instance_name:
        _, ver2 = _split_name_version(instance_name)
        pack_version = ver2

    out["pack_name"] = pack_name or None
    out["pack_version"] = pack_version or None
    return out


def identity_for_export(pack_root: Path | str | None, *, built_at: str | None = None) -> dict[str, Any]:
    """Fields written into wiki_meta.json / heybox meta.json."""
    ident = detect_pack_identity(pack_root)
    return {
        "pack_name": ident.get("pack_name"),
        "pack_version": ident.get("pack_version"),
        "instance_name": ident.get("instance_name"),
        "mc_version": ident.get("mc_version"),
        "built_at": built_at or datetime.now(timezone.utc).isoformat(),
    }


def format_pack_label(ident: dict[str, Any] | None) -> str:
    if not ident:
        return "未指定整合包"
    name = ident.get("pack_name") or ident.get("instance_name") or "未指定整合包"
    ver = ident.get("pack_version")
    if ver:
        return f"{name} · {ver}"
    return str(name)
