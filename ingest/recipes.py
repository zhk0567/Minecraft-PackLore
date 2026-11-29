# -*- coding: utf-8 -*-
"""从 jar / kubejs data / datapacks 抽取配方与标签。"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any


def _summarize_recipe(recipe_id: str, data: dict[str, Any]) -> str:
    rtype = data.get("type", "unknown")
    lines = [f"配方ID：{recipe_id}", f"类型：{rtype}"]
    result = data.get("result") or data.get("output") or data.get("results")
    if isinstance(result, dict):
        item = result.get("item") or result.get("id")
        count = result.get("count", 1)
        if item:
            lines.append(f"产出：{item} x{count}")
    elif isinstance(result, str):
        lines.append(f"产出：{result}")
    elif isinstance(result, list):
        for r in result[:8]:
            if isinstance(r, dict):
                lines.append(f"产出：{r.get('item') or r.get('id')} x{r.get('count', 1)}")
            else:
                lines.append(f"产出：{r}")

    # shaped / shapeless
    if "pattern" in data and "key" in data:
        lines.append("图案：")
        for row in data["pattern"]:
            lines.append("  " + str(row))
        lines.append("键位：")
        for k, v in data["key"].items():
            if isinstance(v, dict):
                lines.append(f"  {k} -> {v.get('item') or v.get('tag')}")
            else:
                lines.append(f"  {k} -> {v}")
    if "ingredients" in data:
        lines.append("材料：")
        for ing in data["ingredients"][:16]:
            if isinstance(ing, dict):
                lines.append(f"  - {ing.get('item') or ing.get('tag') or ing}")
            else:
                lines.append(f"  - {ing}")
    if "ingredient" in data:
        ing = data["ingredient"]
        if isinstance(ing, dict):
            lines.append(f"输入：{ing.get('item') or ing.get('tag')}")
        else:
            lines.append(f"输入：{ing}")
    return "\n".join(lines)


def _iter_json_from_jar(zf: zipfile.ZipFile, prefixes: tuple[str, ...]):
    for name in zf.namelist():
        if not name.endswith(".json"):
            continue
        if not any(p in name.replace("\\", "/") for p in prefixes):
            continue
        # data/<ns>/recipes/... 或 tags
        parts = name.replace("\\", "/").split("/")
        if "data" not in parts:
            continue
        try:
            raw = zf.read(name)
            data = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            continue
        yield name, data


def _recipe_id_from_path(path: str) -> str:
    # data/minecraft/recipes/stick.json -> minecraft:stick
    parts = path.replace("\\", "/").split("/")
    try:
        di = parts.index("data")
        ns = parts[di + 1]
        # recipes/foo/bar.json
        sub = parts[di + 3 :]
        if not sub:
            return path
        name = "/".join(sub)[:-5] if sub[-1].endswith(".json") else "/".join(sub)
        if name.endswith(".json"):
            name = name[:-5]
        return f"{ns}:{name}"
    except Exception:
        return path


def parse_recipes_and_tags(
    pack_root: Path,
    max_recipes: int = 25000,
    max_tags: int = 8000,
) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    recipe_count = 0
    tag_count = 0

    # 1) jar 内 data
    mods = pack_root / "mods"
    if mods.exists():
        for jar in sorted(mods.glob("*.jar")):
            try:
                zf = zipfile.ZipFile(jar, "r")
            except Exception:
                continue
            with zf:
                for name, data in _iter_json_from_jar(
                    zf,
                    ("/recipes/", "/tags/items/", "/tags/blocks/", "/tags/"),
                ):
                    norm = name.replace("\\", "/")
                    if not isinstance(data, dict):
                        continue
                    if "/recipes/" in norm:
                        if recipe_count >= max_recipes:
                            continue
                        rid = _recipe_id_from_path(norm)
                        text = _summarize_recipe(rid, data)
                        docs.append(
                            {
                                "doc_id": f"recipe:{rid}",
                                "source": "recipe",
                                "kind": "recipe",
                                "title": f"配方 · {rid}",
                                "text": f"来源jar：{jar.name}\n{text}",
                                "refs": {"jar": jar.name, "path": norm, "recipe_id": rid},
                                "tags": "recipe",
                            }
                        )
                        recipe_count += 1
                    elif "/tags/" in norm:
                        if tag_count >= max_tags:
                            continue
                        values = data.get("values") or []
                        if not isinstance(values, list) or not values:
                            continue
                        tid = _recipe_id_from_path(norm.replace("/tags/", "/"))
                        # better tag id
                        parts = norm.split("/")
                        try:
                            di = parts.index("data")
                            ns = parts[di + 1]
                            # data/ns/tags/items/foo.json
                            kind_i = parts.index("tags")
                            tag_path = "/".join(parts[kind_i + 2 :])
                            if tag_path.endswith(".json"):
                                tag_path = tag_path[:-5]
                            tag_kind = parts[kind_i + 1] if kind_i + 1 < len(parts) else "unknown"
                            tid = f"#{ns}:{tag_path}"
                        except Exception:
                            tag_kind = "tag"
                        sample = []
                        for v in values[:40]:
                            if isinstance(v, dict):
                                sample.append(str(v.get("id") or v))
                            else:
                                sample.append(str(v))
                        docs.append(
                            {
                                "doc_id": f"tag:{tid}:{tag_count}",
                                "source": "tag",
                                "kind": "tag",
                                "title": f"标签 · {tid}",
                                "text": f"来源jar：{jar.name}\n标签：{tid}\n类型：{tag_kind}\n条目：\n"
                                + "\n".join(sample),
                                "refs": {"jar": jar.name, "path": norm, "tag": tid},
                                "tags": "tag",
                            }
                        )
                        tag_count += 1

    # 2) kubejs/data 与 datapacks
    for extra_root in (pack_root / "kubejs" / "data", pack_root / "datapacks"):
        if not extra_root.exists():
            continue
        for path in extra_root.rglob("*.json"):
            norm = str(path.as_posix())
            try:
                data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            if "/recipes/" in norm and recipe_count < max_recipes:
                # fake jar-like path for id
                rel = path.relative_to(extra_root)
                parts = list(rel.parts)
                fake = "data/" + "/".join(parts)
                rid = _recipe_id_from_path(fake)
                docs.append(
                    {
                        "doc_id": f"recipe:{rid}",
                        "source": "recipe",
                        "kind": "recipe",
                        "title": f"配方 · {rid}",
                        "text": f"来源：{path}\n{_summarize_recipe(rid, data)}",
                        "refs": {"path": str(path), "recipe_id": rid},
                        "tags": "recipe,kubejs",
                    }
                )
                recipe_count += 1

    # 汇总文档
    docs.append(
        {
            "doc_id": "recipe:index_meta",
            "source": "recipe",
            "kind": "meta",
            "title": "配方索引统计",
            "text": f"已索引配方约 {recipe_count} 条，标签约 {tag_count} 条。可用物品ID或配方ID检索。",
            "refs": {"recipes": recipe_count, "tags": tag_count},
            "tags": "recipe,meta",
        }
    )
    return docs
