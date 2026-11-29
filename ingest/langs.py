# -*- coding: utf-8 -*-
"""从 mods/*.jar 抽取 lang（优先 zh_cn，回退 en_us）。"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any


LANG_KEYS_PREFIX = (
    "item.",
    "block.",
    "entity.",
    "biome.",
    "enchantment.",
    "effect.",
    "fluid.",
    "gui.",
    "container.",
    "advancements.",
)


def _pick_lang_entries(zf: zipfile.ZipFile) -> dict[str, str]:
    names = zf.namelist()
    zh = [n for n in names if n.startswith("assets/") and n.endswith("/lang/zh_cn.json")]
    en = [n for n in names if n.startswith("assets/") and n.endswith("/lang/en_us.json")]
    merged: dict[str, str] = {}

    def load_one(path: str) -> None:
        try:
            raw = zf.read(path)
            data = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            return
        if not isinstance(data, dict):
            return
        for k, v in data.items():
            if isinstance(v, str) and v.strip():
                merged[k] = v

    for p in en:
        load_one(p)
    for p in zh:
        load_one(p)  # zh 覆盖 en
    return merged


def _interesting(key: str) -> bool:
    return key.startswith(LANG_KEYS_PREFIX) or key.startswith("ftbquests.")


def parse_langs(pack_root: Path, max_docs: int = 80000) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """返回 (检索文档, item_id->显示名 映射)。"""
    from ingest.creative_tabs import (
        discover_vanilla_jar,
        load_lang_map_from_jar,
        prefer_lang_name,
        vanilla_name_map,
    )

    mods = pack_root / "mods"
    docs: list[dict[str, Any]] = []
    name_map: dict[str, str] = {}

    # 原版 client jar（多为 en_us）；后面再用 assets zh_cn 覆盖
    van_jar = discover_vanilla_jar(pack_root)
    if van_jar:
        for iid, val in load_lang_map_from_jar(van_jar).items():
            name_map[iid] = prefer_lang_name(name_map.get(iid), val)

    if mods.exists():
        for jar in sorted(mods.glob("*.jar")):
            try:
                with zipfile.ZipFile(jar, "r") as zf:
                    entries = _pick_lang_entries(zf)
            except Exception:
                continue
            if not entries:
                continue
            mod_hint = jar.stem
            # 批量切片：每 40 条一个文档，便于 FTS
            batch: list[str] = []
            batch_n = 0
            for key, val in entries.items():
                if not _interesting(key):
                    continue
                # item.minecraft.apple -> minecraft:apple
                item_id = None
                for pref, kind in (("item.", "item"), ("block.", "block")):
                    if key.startswith(pref):
                        rest = key[len(pref) :]
                        if "." in rest:
                            ns, path = rest.split(".", 1)
                            item_id = f"{ns}:{path}"
                            name_map[item_id] = prefer_lang_name(name_map.get(item_id), val)
                        break
                line = f"{key} = {val}"
                if item_id:
                    line += f"  ({item_id})"
                batch.append(line)
                if len(batch) >= 40:
                    docs.append(
                        {
                            "doc_id": f"lang:{mod_hint}:{batch_n}",
                            "source": "lang",
                            "kind": "lang",
                            "title": f"语言包 · {mod_hint}#{batch_n + 1}",
                            "text": f"模组文件：{jar.name}\n" + "\n".join(batch),
                            "refs": {"jar": jar.name, "chunk": batch_n},
                            "tags": f"lang,{mod_hint}",
                        }
                    )
                    batch = []
                    batch_n += 1
                    if len(docs) >= max_docs:
                        break
            if len(docs) >= max_docs:
                break
            if batch:
                docs.append(
                    {
                        "doc_id": f"lang:{mod_hint}:{batch_n}",
                        "source": "lang",
                        "kind": "lang",
                        "title": f"语言包 · {mod_hint}#{batch_n + 1}",
                        "text": f"模组文件：{jar.name}\n" + "\n".join(batch),
                        "refs": {"jar": jar.name, "chunk": batch_n},
                        "tags": f"lang,{mod_hint}",
                    }
                )
                if len(docs) >= max_docs:
                    break

    # launcher assets 中的 zh_cn（1.20+ jar 内通常没有）盖过英文
    for iid, zh_name in vanilla_name_map(str(pack_root)).items():
        name_map[iid] = prefer_lang_name(name_map.get(iid), zh_name)
    return docs, name_map
