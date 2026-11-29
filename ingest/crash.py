# -*- coding: utf-8 -*-
"""崩溃报告 / 最新日志助手：抽取关键段落入库并可即时解析。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any


def _tail_text(path: Path, max_chars: int = 12000) -> str:
    data = path.read_bytes()
    if len(data) > max_chars:
        data = data[-max_chars:]
    return data.decode("utf-8", errors="replace")


def parse_crash_reports(pack_root: Path, limit: int = 20) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    crash_dir = pack_root / "crash-reports"
    if crash_dir.exists():
        files = sorted(crash_dir.glob("crash-*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)[
            :limit
        ]
        for path in files:
            text = _tail_text(path, 20000)
            title_m = re.search(r"^-- Head --|^Description: (.+)$", text, re.M)
            desc = ""
            dm = re.search(r"^Description:\s*(.+)$", text, re.M)
            if dm:
                desc = dm.group(1).strip()
            # 常见 culprits
            mods = sorted(set(re.findall(r"\b([a-z0-9_\-]{3,40})\.", text, re.I)))[:30]
            summary = [
                f"崩溃文件：{path.name}",
                f"描述：{desc or '(见正文)'}",
                "摘要片段：",
                text[:4000],
            ]
            docs.append(
                {
                    "doc_id": f"crash:{path.name}",
                    "source": "crash",
                    "kind": "crash_report",
                    "title": f"崩溃 · {path.name}",
                    "text": "\n".join(summary),
                    "refs": {"path": str(path), "description": desc, "hints": mods[:10]},
                    "tags": "crash,log",
                }
            )

    log_path = pack_root / "logs" / "latest.log"
    if log_path.exists():
        text = _tail_text(log_path, 15000)
        errors = re.findall(r"(?i).*(error|exception|caused by|fatal).*", text)
        err_lines = errors[-40:] if errors else []
        docs.append(
            {
                "doc_id": "crash:latest_log",
                "source": "crash",
                "kind": "latest_log",
                "title": "最新日志 latest.log（尾部）",
                "text": "路径：logs/latest.log\n错误相关行：\n"
                + ("\n".join(err_lines) if err_lines else text[-3000:]),
                "refs": {"path": str(log_path)},
                "tags": "crash,log",
            }
        )
    return docs


def analyze_crash_text(text: str) -> dict[str, Any]:
    """即时分析粘贴/上传的崩溃文本。"""
    desc = ""
    m = re.search(r"^Description:\s*(.+)$", text, re.M)
    if m:
        desc = m.group(1).strip()
    exception = ""
    em = re.search(r"^([a-zA-Z0-9_$.]+(?:Error|Exception)): (.+)$", text, re.M)
    if em:
        exception = f"{em.group(1)}: {em.group(2)}"
    # Mixin / mod loading hints
    mixins = re.findall(r"[Mm]ixin[^ \n]{0,40}", text)
    mod_ids = sorted(set(re.findall(r"at ([a-z0-9_]+)\.", text)))[:25]
    return {
        "description": desc,
        "exception": exception,
        "mixin_hints": mixins[:15],
        "stack_mod_hints": mod_ids,
        "excerpt": text[:5000],
    }
