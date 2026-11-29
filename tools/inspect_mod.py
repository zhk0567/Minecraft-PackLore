# -*- coding: utf-8 -*-
"""按需深挖单个模组 jar：列出资源、抽取说明类文件，可选写入知识库。"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import connect, insert_documents
from config import DB_PATH, require_pack_root


def find_jars(mods_dir: Path, query: str) -> list[Path]:
    q = query.lower()
    return [p for p in mods_dir.glob("*.jar") if q in p.name.lower()]


def extract_info(jar: Path) -> dict:
    info = {
        "jar": jar.name,
        "size_mb": round(jar.stat().st_size / 1024 / 1024, 2),
        "fabric_mod_json": None,
        "readme_like": [],
        "lang_files": [],
        "recipe_count": 0,
        "sample_entries": [],
    }
    with zipfile.ZipFile(jar, "r") as zf:
        names = zf.namelist()
        info["sample_entries"] = names[:40]
        for n in names:
            ln = n.lower()
            if n.endswith("fabric.mod.json"):
                try:
                    info["fabric_mod_json"] = json.loads(zf.read(n).decode("utf-8", errors="replace"))
                except Exception:
                    info["fabric_mod_json"] = {"_error": "parse failed", "path": n}
            if any(x in ln for x in ("readme", "license", "changelog")) and n.endswith(
                (".txt", ".md", ".HTML", ".html")
            ):
                info["readme_like"].append(n)
            if "/lang/zh_cn.json" in ln or "/lang/en_us.json" in ln:
                info["lang_files"].append(n)
            if "/recipes/" in n.replace("\\", "/") and n.endswith(".json"):
                info["recipe_count"] += 1
    return info


def docs_from_jar(jar: Path) -> list[dict]:
    docs = []
    with zipfile.ZipFile(jar, "r") as zf:
        # fabric.mod.json
        for n in zf.namelist():
            if n.endswith("fabric.mod.json"):
                try:
                    meta = json.loads(zf.read(n).decode("utf-8", errors="replace"))
                except Exception:
                    continue
                text = json.dumps(meta, ensure_ascii=False, indent=2)
                docs.append(
                    {
                        "doc_id": f"modmeta:{jar.stem}",
                        "source": "mod_ondemand",
                        "kind": "mod_meta",
                        "title": f"模组元数据 · {jar.name}",
                        "text": text,
                        "refs": {"jar": jar.name},
                        "tags": "mod,ondemand",
                    }
                )
            ln = n.lower()
            if any(x in ln for x in ("readme", "changelog")) and n.endswith((".txt", ".md")):
                try:
                    body = zf.read(n).decode("utf-8", errors="replace")[:8000]
                except Exception:
                    continue
                docs.append(
                    {
                        "doc_id": f"moddoc:{jar.stem}:{n}",
                        "source": "mod_ondemand",
                        "kind": "mod_readme",
                        "title": f"模组文档 · {jar.name} · {Path(n).name}",
                        "text": f"jar内路径：{n}\n\n{body}",
                        "refs": {"jar": jar.name, "path": n},
                        "tags": "mod,ondemand,readme",
                    }
                )
    return docs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("query", help="模组 jar 名关键字，如 create / meadow")
    ap.add_argument("--index", action="store_true", help="将元数据/readme 写入知识库")
    ap.add_argument("--pack", type=Path, default=None)
    args = ap.parse_args()
    pack = args.pack if args.pack else require_pack_root()
    mods = pack / "mods"
    jars = find_jars(mods, args.query)
    if not jars:
        raise SystemExit(f"未找到匹配 jar: {args.query}")
    for jar in jars[:10]:
        info = extract_info(jar)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        if args.index:
            docs = docs_from_jar(jar)
            conn = connect(DB_PATH)
            n = insert_documents(conn, docs)
            conn.close()
            print(f"indexed {n} docs from {jar.name}")


if __name__ == "__main__":
    main()
