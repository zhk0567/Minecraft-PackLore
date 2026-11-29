# -*- coding: utf-8 -*-
from __future__ import annotations

import sqlite3
import unittest

from app.db import init_db, insert_documents, upsert_items, upsert_wiki_entries
from app.search import lookup_item, search_docs
from app.wiki_v2 import wiki_search


class RetrievalRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        init_db(self.conn)
        insert_documents(
            self.conn,
            [
                {
                    "doc_id": "quest-1",
                    "source": "ftbquests",
                    "kind": "quest",
                    "title": "饮食与酿造：与加入原材料的物资交互可以进行酿造",
                    "text": "每次酿制均有概率损耗1耐久值。充能弩可初始含2油，通过互动转移油脂。",
                    "refs": {"quest": "饮食与酿造", "items": ["minecraft:crossbow"]},
                    "tags": "耐久 酿造 充能弩",
                },
                {
                    "doc_id": "loot-1",
                    "source": "recipe",
                    "kind": "loot",
                    "title": "远古城市战利品",
                    "text": "minecraft:chests/ancient_city 可获得回响碎片与附魔书。",
                    "refs": {"structure": "minecraft:ancient_city"},
                    "tags": "结构 掉落 获取",
                },
            ],
        )
        upsert_items(
            self.conn,
            {
                "minecraft:crossbow": "弩",
                "minecraft:echo_shard": "回响碎片",
            },
        )
        upsert_wiki_entries(
            self.conn,
            {
                "items": [
                    {"id": "minecraft:crossbow", "kind": "item", "title": "弩", "durability": 465},
                ],
                "mobs": [{"id": "minecraft:blaze", "kind": "mob", "title": "烈焰人"}],
                "structures": [
                    {
                        "id": "minecraft:ancient_city",
                        "kind": "structure",
                        "title": "远古城市",
                        "aliases": ["远古城", "古城"],
                        "notes": "深暗之域大型结构",
                    }
                ],
                "lore": [],
                "search": [
                    {"id": "minecraft:crossbow", "kind": "item", "title": "弩", "keywords": "弩 耐久 充能弩"},
                    {"id": "minecraft:ancient_city", "kind": "structure", "title": "远古城市", "keywords": "远古城市 远古城 古城"},
                ],
            },
        )

    def tearDown(self) -> None:
        self.conn.close()

    def test_colloquial_durability_query_hits(self) -> None:
        hits = search_docs(self.conn, "充能弩油能撑多久", limit=5)
        self.assertTrue(hits)
        self.assertIn("饮食与酿造", hits[0]["title"])

    def test_obtain_synonym_query_hits_loot(self) -> None:
        hits = search_docs(self.conn, "回响碎片怎么拿", limit=5)
        self.assertTrue(any("远古城市" in h["title"] for h in hits))

    def test_structure_alias_wiki_search(self) -> None:
        hits = wiki_search(self.conn, "古城有什么掉落", limit=8, kind="structure")
        self.assertTrue(any(h["id"] == "minecraft:ancient_city" for h in hits))

    def test_item_lookup_with_variant(self) -> None:
        items = lookup_item(self.conn, "弩耐久度", limit=8)
        self.assertTrue(any(it["item_id"] == "minecraft:crossbow" for it in items))


if __name__ == "__main__":
    unittest.main()
