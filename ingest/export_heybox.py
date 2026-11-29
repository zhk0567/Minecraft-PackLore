# -*- coding: utf-8 -*-
"""Export pack knowledge to chunked JSON for Heybox offline mini-program.

Heybox CSP sets connect-src 'none' (fetch 会 Failed to fetch)，因此数据必须
以 JSON 模块打进包：写入 src/data/（供 Vite import），并同步 public/data/。
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import require_pack_root
from ingest.kubejs import parse_kubejs
from ingest.langs import parse_langs
from ingest.quests import parse_quests
from ingest.snbt_util import strip_mc_format


def _slug(s: str) -> str:
    s = re.sub(r"[^\w\u4e00-\u9fff\-]+", "_", s, flags=re.U)
    return s.strip("_")[:80] or "x"


def export(pack_root: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    chapters_dir = out_dir / "chapters"
    chapters_dir.mkdir(exist_ok=True)

    print("Parsing quests…")
    quest_docs = parse_quests(pack_root)
    print("Parsing kubejs…")
    kube_docs = parse_kubejs(pack_root)
    print("Parsing langs (for item names)…")
    _, name_map = parse_langs(pack_root)

    groups: dict[str, dict] = {}
    chapters: dict[str, dict] = {}
    quests: list[dict] = []
    item_ids: set[str] = set()
    search_entries: list[dict] = []

    for d in quest_docs:
        kind = d.get("kind")
        refs = d.get("refs") or {}
        if kind == "quest_chapter":
            cid = d["doc_id"].split(":")[-1]
            group = refs.get("group") or "未分组"
            title = refs.get("chapter") or d.get("title")
            chapters[cid] = {
                "id": cid,
                "title": title,
                "group": group,
                "text": d.get("text", ""),
                "quests": [],
            }
            groups.setdefault(
                group,
                {"id": _slug(group), "title": group, "chapters": []},
            )
            if cid not in groups[group]["chapters"]:
                groups[group]["chapters"].append(cid)
            search_entries.append(
                {
                    "id": f"chapter:{cid}",
                    "kind": "chapter",
                    "title": f"[{group}] {title}",
                    "group": group,
                    "keywords": f"{group} {title} {d.get('text','')[:200]}",
                }
            )
        elif kind == "quest":
            qid = refs.get("quest_id") or d["doc_id"].split(":")[-1]
            items = refs.get("items") or []
            for it in items:
                item_ids.add(it)
            chapter_title = refs.get("chapter") or ""
            group = refs.get("group") or "未分组"
            # attach to chapter by matching chapter title later
            quest = {
                "id": qid,
                "title": strip_mc_format(str(d.get("title", "")).split("] ")[-1]),
                "group": group,
                "chapter": chapter_title,
                "text": d.get("text", ""),
                "items": items,
                "path": refs.get("path"),
            }
            quests.append(quest)
            search_entries.append(
                {
                    "id": f"quest:{qid}",
                    "kind": "quest",
                    "title": quest["title"],
                    "group": group,
                    "chapter": chapter_title,
                    "keywords": f"{quest['title']} {group} {chapter_title} {' '.join(items)} {quest['text'][:300]}",
                }
            )

    # attach quests to chapters by chapter title
    by_chapter_title = defaultdict(list)
    for q in quests:
        by_chapter_title[q["chapter"]].append(q["id"])
    chapter_by_title = {c["title"]: c for c in chapters.values()}
    for title, qids in by_chapter_title.items():
        ch = chapter_by_title.get(title)
        if ch:
            ch["quests"] = qids

    # write chapter files (include full quest bodies for that chapter)
    quest_by_id = {q["id"]: q for q in quests}
    for cid, ch in chapters.items():
        payload = {
            **ch,
            "quest_details": [quest_by_id[qid] for qid in ch["quests"] if qid in quest_by_id],
        }
        (chapters_dir / f"{cid}.json").write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )

    # catalog
    catalog = {
        "pack_hint": "Local export — do not redistribute copyrighted pack text publicly without permission.",
        "groups": list(groups.values()),
        "home_categories": [
            {"id": "必看机制", "match": ["机制", "必看", "快捷键", "修改"]},
            {"id": "整合包Wiki", "match": ["Wiki", "wiki", "说明"]},
            {"id": "旅途进度", "match": ["旅途"]},
            {"id": "商店交易", "match": ["商店", "以物易物"]},
            {"id": "维度与BOSS", "match": ["维度", "BOSS", "Boss", "boss"]},
            {"id": "饮食酿造", "match": ["饮食", "酿造", "饮品"]},
            {"id": "装备职业", "match": ["装备", "职业"]},
            {"id": "载具运输", "match": ["载具", "运输"]},
            {"id": "建筑装饰", "match": ["建筑", "装饰", "饰品"]},
            {"id": "成就鸣谢", "match": ["成就", "鸣谢"]},
        ],
        "chapter_count": len(chapters),
        "quest_count": len(quests),
    }
    (out_dir / "catalog.json").write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # items referenced by quests
    items_out = {
        iid: name_map.get(iid, iid.split(":")[-1])
        for iid in sorted(item_ids)
    }
    (out_dir / "items.json").write_text(
        json.dumps(items_out, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    # kubejs summary
    kube_out = [
        {"id": d["doc_id"], "title": d["title"], "text": d["text"]} for d in kube_docs
    ]
    (out_dir / "kubejs.json").write_text(
        json.dumps(kube_out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    for d in kube_docs:
        search_entries.append(
            {
                "id": d["doc_id"],
                "kind": "kubejs",
                "title": d["title"],
                "group": "KubeJS魔改",
                "keywords": d["text"][:500],
            }
        )

    (out_dir / "search.json").write_text(
        json.dumps({"entries": search_entries}, ensure_ascii=False),
        encoding="utf-8",
    )

    # quest index (lightweight list)
    (out_dir / "quests_index.json").write_text(
        json.dumps(
            [
                {
                    "id": q["id"],
                    "title": q["title"],
                    "group": q["group"],
                    "chapter": q["chapter"],
                    "items": q["items"],
                }
                for q in quests
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    meta = {
        "version": 1,
        "chapter_files": len(chapters),
        "quests": len(quests),
        "items": len(items_out),
        "kubejs_chunks": len(kube_out),
        "search_entries": len(search_entries),
    }
    (out_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Export done:", meta)
    print("Output:", out_dir)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", type=Path, default=None)
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "heybox-miniprogram" / "src" / "data",
        help="Primary output for Vite JSON imports (CSP-safe)",
    )
    ap.add_argument(
        "--also-public",
        action="store_true",
        default=False,
        help="Also mirror to heybox-miniprogram/public/data (通常不需要；运行时靠 HTML 内联)",
    )
    args = ap.parse_args()
    pack = args.pack if args.pack else require_pack_root()
    export(pack, args.out)
    if args.also_public:
        public = ROOT / "heybox-miniprogram" / "public" / "data"
        if public.resolve() != args.out.resolve():
            if public.exists():
                shutil.rmtree(public)
            shutil.copytree(args.out, public)
            print("Mirrored to:", public)


if __name__ == "__main__":
    main()
