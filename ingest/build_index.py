# -*- coding: utf-8 -*-
"""全量构建知识库索引。"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import connect, insert_documents, reset_db, set_meta, upsert_items, upsert_wiki_entries
from config import DB_PATH, DATA_DIR, require_pack_root
from ingest.configs import parse_configs
from ingest.crash import parse_crash_reports
from ingest.kubejs import parse_kubejs
from ingest.langs import parse_langs
from ingest.quests import parse_quests
from ingest.recipes import parse_recipes_and_tags
from ingest.wiki_entities import build_wiki_entities, write_wiki_bundle


def build(
    pack_root: Path,
    db_path: Path,
    phases: set[str],
) -> None:
    pack_root = pack_root or require_pack_root()
    print(f"PACK_ROOT = {pack_root}")
    print(f"DB_PATH   = {db_path}")
    if not pack_root.exists():
        raise SystemExit(f"整合包路径不存在: {pack_root}")

    conn = connect(db_path)
    reset_db(conn)
    total = 0
    t0 = time.time()

    if "0" in phases or "quests" in phases:
        print("[Phase0] FTB Quests ...")
        docs = parse_quests(pack_root)
        n = insert_documents(conn, docs)
        total += n
        print(f"  +{n} quest docs")

        print("[Phase0] KubeJS ...")
        docs = parse_kubejs(pack_root)
        n = insert_documents(conn, docs)
        total += n
        print(f"  +{n} kubejs docs")

    if "1" in phases or "lang" in phases or "config" in phases:
        print("[Phase1] Lang from jars ...")
        docs, name_map = parse_langs(pack_root)
        n = insert_documents(conn, docs)
        total += n
        ni = upsert_items(conn, name_map)
        print(f"  +{n} lang docs, {ni} item names")

        print("[Phase1] Configs ...")
        docs = parse_configs(pack_root)
        n = insert_documents(conn, docs)
        total += n
        print(f"  +{n} config docs")

    if "2" in phases or "recipe" in phases:
        print("[Phase2] Recipes & tags ...")
        batch = []
        n = 0
        for doc in parse_recipes_and_tags(pack_root):
            batch.append(doc)
            if len(batch) >= 500:
                n += insert_documents(conn, batch)
                batch.clear()
                if n % 2500 == 0:
                    print(f"  ... inserted {n}")
        if batch:
            n += insert_documents(conn, batch)
        total += n
        print(f"  +{n} recipe/tag docs")

    if "3" in phases or "crash" in phases:
        print("[Phase3] Crash reports / logs ...")
        docs = parse_crash_reports(pack_root)
        n = insert_documents(conn, docs)
        total += n
        print(f"  +{n} crash/log docs")

    print("[Wiki] Building local data wiki entities ...")
    # ensure name_map available
    try:
        _, name_map = parse_langs(pack_root)
    except Exception:
        name_map = {}
        rows = conn.execute("SELECT item_id, display_name FROM items").fetchall()
        name_map = {r[0]: r[1] for r in rows}
    from ingest.pack_identity import identity_for_export

    bundle = build_wiki_entities(pack_root, name_map)
    pack_meta = identity_for_export(pack_root)
    bundle.update(pack_meta)
    nw = upsert_wiki_entries(conn, bundle)
    write_wiki_bundle(bundle, DATA_DIR / "wiki")
    print(f"  +{nw} wiki entries → data/wiki/")

    set_meta(conn, "built_at", pack_meta["built_at"])
    set_meta(conn, "pack_root", str(pack_root))
    set_meta(conn, "pack_name", pack_meta.get("pack_name") or "")
    set_meta(conn, "pack_version", pack_meta.get("pack_version") or "")
    set_meta(conn, "instance_name", pack_meta.get("instance_name") or "")
    set_meta(conn, "mc_version", pack_meta.get("mc_version") or "")
    set_meta(conn, "phases", ",".join(sorted(phases)))
    set_meta(conn, "wiki_stats", str(bundle.get("stats")))
    conn.close()
    print(f"DONE total_docs={total} wiki={nw} elapsed={time.time() - t0:.1f}s")


def main() -> None:
    ap = argparse.ArgumentParser(description="构建乌托邦整合包知识库")
    ap.add_argument(
        "--pack",
        type=Path,
        default=None,
        help="整合包 .minecraft 目录",
    )
    ap.add_argument("--db", type=Path, default=DB_PATH)
    ap.add_argument(
        "--phases",
        default="0,1,2,3",
        help="逗号分隔：0/1/2/3 或 quests,lang,config,recipe,crash",
    )
    args = ap.parse_args()
    phases = {p.strip() for p in args.phases.split(",") if p.strip()}
    pack = args.pack if args.pack else require_pack_root()
    build(pack, args.db, phases)


if __name__ == "__main__":
    main()
