# -*- coding: utf-8 -*-
"""从 jar / kubejs data / datapacks 抽取配方与标签（流式产出）。"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any, Iterator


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

    if "pattern" in data and "key" in data:
        lines.append("图案：")
        for row in data["pattern"]:
            lines.append("  " + str(row))
        lines.append("键位：")
        for k, v in list(data["key"].items())[:24]:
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


def _recipe_id_from_path(path: str) -> str:
    parts = path.replace("\\", "/").split("/")
    try:
        di = parts.index("data")
        ns = parts[di + 1]
        sub = parts[di + 3 :]
        if not sub:
            return path
        name = "/".join(sub)
        if name.endswith(".json"):
            name = name[:-5]
        return f"{ns}:{name}"
    except Exception:
        return path


def _tag_id_from_path(path: str) -> tuple[str, str]:
    parts = path.replace("\\", "/").split("/")
    try:
        di = parts.index("data")
        ns = parts[di + 1]
        kind_i = parts.index("tags")
        tag_kind = parts[kind_i + 1] if kind_i + 1 < len(parts) else "unknown"
        tag_path = "/".join(parts[kind_i + 2 :])
        if tag_path.endswith(".json"):
            tag_path = tag_path[:-5]
        return f"#{ns}:{tag_path}", tag_kind
    except Exception:
        return path, "tag"


def _iter_jar_json_paths(zf: zipfile.ZipFile) -> Iterator[tuple[str, str]]:
    """Yield (kind, path) where kind is recipe|tag."""
    for name in zf.namelist():
        if not name.endswith(".json"):
            continue
        norm = name.replace("\\", "/")
        if not norm.startswith("data/"):
            continue
        if "/recipes/" in norm:
            yield "recipe", norm
        elif "/tags/" in norm:
            yield "tag", norm


def parse_recipes_and_tags(
    pack_root: Path,
    max_recipes: int = 20000,
    max_tags: int = 6000,
) -> Iterator[dict[str, Any]]:
    recipe_count = 0
    tag_count = 0
    seen_recipes: set[str] = set()
    seen_tags: set[str] = set()

    mods = pack_root / "mods"
    jars = sorted(mods.glob("*.jar")) if mods.exists() else []
    for ji, jar in enumerate(jars, 1):
        if recipe_count >= max_recipes and tag_count >= max_tags:
            break
        try:
            zf = zipfile.ZipFile(jar, "r")
        except Exception:
            continue
        with zf:
            for kind, norm in _iter_jar_json_paths(zf):
                if kind == "recipe" and recipe_count >= max_recipes:
                    continue
                if kind == "tag" and tag_count >= max_tags:
                    continue
                try:
                    data = json.loads(zf.read(norm).decode("utf-8", errors="replace"))
                except Exception:
                    continue
                if not isinstance(data, dict):
                    continue
                if kind == "recipe":
                    rid = _recipe_id_from_path(norm)
                    if rid in seen_recipes:
                        continue
                    seen_recipes.add(rid)
                    yield {
                        "doc_id": f"recipe:{rid}",
                        "source": "recipe",
                        "kind": "recipe",
                        "title": f"配方 · {rid}",
                        "text": f"来源jar：{jar.name}\n{_summarize_recipe(rid, data)}",
                        "refs": {"jar": jar.name, "path": norm, "recipe_id": rid},
                        "tags": "recipe",
                    }
                    recipe_count += 1
                else:
                    values = data.get("values") or []
                    if not isinstance(values, list) or not values:
                        continue
                    tid, tag_kind = _tag_id_from_path(norm)
                    if tid in seen_tags:
                        continue
                    seen_tags.add(tid)
                    sample = []
                    for v in values[:40]:
                        if isinstance(v, dict):
                            sample.append(str(v.get("id") or v))
                        else:
                            sample.append(str(v))
                    yield {
                        "doc_id": f"tag:{tid}",
                        "source": "tag",
                        "kind": "tag",
                        "title": f"标签 · {tid}",
                        "text": (
                            f"来源jar：{jar.name}\n标签：{tid}\n类型：{tag_kind}\n条目：\n"
                            + "\n".join(sample)
                        ),
                        "refs": {"jar": jar.name, "path": norm, "tag": tid},
                        "tags": "tag",
                    }
                    tag_count += 1
        if ji % 50 == 0:
            print(f"  ... jars {ji}/{len(jars)} recipes={recipe_count} tags={tag_count}")

    for extra_root in (pack_root / "kubejs" / "data", pack_root / "datapacks"):
        if not extra_root.exists() or recipe_count >= max_recipes:
            continue
        for path in extra_root.rglob("*.json"):
            if recipe_count >= max_recipes:
                break
            norm = path.as_posix()
            if "/recipes/" not in norm:
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            rel = path.relative_to(extra_root)
            rid = _recipe_id_from_path("data/" + "/".join(rel.parts))
            if rid in seen_recipes:
                continue
            seen_recipes.add(rid)
            yield {
                "doc_id": f"recipe:{rid}",
                "source": "recipe",
                "kind": "recipe",
                "title": f"配方 · {rid}",
                "text": f"来源：{path}\n{_summarize_recipe(rid, data)}",
                "refs": {"path": str(path), "recipe_id": rid},
                "tags": "recipe,kubejs",
            }
            recipe_count += 1

    yield {
        "doc_id": "recipe:index_meta",
        "source": "recipe",
        "kind": "meta",
        "title": "配方索引统计",
        "text": f"已索引配方约 {recipe_count} 条，标签约 {tag_count} 条。可用物品ID或配方ID检索。",
        "refs": {"recipes": recipe_count, "tags": tag_count},
        "tags": "recipe,meta",
    }
