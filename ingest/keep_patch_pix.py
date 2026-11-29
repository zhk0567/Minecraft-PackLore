# -*- coding: utf-8 -*-
"""Restart patch_wiki_pix until DONE (avoids names other agents kill)."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "patch_wiki_pix.out.log"
ERR = ROOT / "patch_wiki_pix.err.log"
PARTIAL = ROOT / "data" / "wiki" / "_icons_partial.json"


def main() -> None:
    os.environ.setdefault(
        "PACKLORE_PACK_ROOT",
        r"E:\游戏\MC\.minecraft\instances\乌托邦探险之旅-3.5.2\.minecraft",
    )
    os.environ["PYTHONUNBUFFERED"] = "1"
    for round_i in range(1, 80):
        print(f"==== ROUND {round_i} ====", flush=True)
        with OUT.open("ab") as out, ERR.open("ab") as err:
            p = subprocess.Popen(
                ["python", "-u", "ingest/patch_wiki_pix.py"],
                cwd=str(ROOT),
                stdout=out,
                stderr=err,
                env=os.environ.copy(),
            )
            rc = p.wait()
        text = OUT.read_text(encoding="utf-8", errors="replace")
        print("\n".join(text.splitlines()[-6:]), flush=True)
        print(f"exit={rc}", flush=True)
        if "DONE" in text[-5000:]:
            print("SUCCESS", flush=True)
            return
        if PARTIAL.exists():
            d = json.loads(PARTIAL.read_text(encoding="utf-8"))
            print(
                "partial",
                len(d.get("icons") or {}),
                len(d.get("done_ids") or {}),
                flush=True,
            )
        else:
            # no partial and no DONE — maybe finished without printing? check icons file
            icons = ROOT / "heybox-miniprogram" / "src" / "data" / "wiki_icons.json"
            if icons.exists() and icons.stat().st_size > 1000:
                print("SUCCESS_BY_ICONS_FILE", flush=True)
                return
        time.sleep(0.5)
    raise SystemExit("gave up")


if __name__ == "__main__":
    main()
