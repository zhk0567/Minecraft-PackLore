# Minecraft PackLore

**Local knowledge base for Minecraft modpacks** — extract FTB Quests / KubeJS / lang / configs / recipes into a searchable SQLite index, with an optional desktop RAG chat UI and a Heybox (小黑盒) offline wiki mini-program.

Repo: [zhk0567/Minecraft-PackLore](https://github.com/zhk0567/Minecraft-PackLore)

> Minecraft PackLore indexes **your** installed pack on disk. It does **not** ship mod JARs, decompiled source, or copyrighted pack assets.

## Features

- **Phase 0**: FTB Quests (including pack “Wiki” chapters) + KubeJS scripts  
- **Phase 1**: Item/block lang names from jars + config text search  
- **Phase 2**: Recipe & tag summaries from datapacks inside jars  
- **Phase 3**: Crash-report / log helper + on-demand single-mod inspector  
- **Local-data Wiki**: item / mob / structure entry pages with recipes, loot links, durability where known, and pack lore notes (no scraped official wiki text)  
- **Desktop**: Ask (AI) + Wiki + crash/settings; ask can bind the open entry as context; live pixel icons from local jars  
- **Heybox**: same wiki model offline (icons inlined); back + breadcrumbs; no AI

## Quick start (desktop)

```powershell
Set-Location -LiteralPath "F:\commercial\杂\packlore"
python -m pip install -r requirements.txt
$env:PACKLORE_PACK_ROOT = "C:\path\to\your\instance\.minecraft"
python ingest\build_index.py --phases 0,1,2,3
python -m app.main
```

Open http://127.0.0.1:8787

**Desktop AI** (RAG ask tab): defaults to **local Ollama** (`qwen3:8b`). Switch to DeepSeek and paste an API key in the **AI 设置** tab (saved to `data/llm_settings.json`, gitignored). See `data/llm_settings.example.json` and `.env.example`.

## Smoke check (Windows PowerShell)

Use this before browse/UI tests to avoid startup race or port-collision failures:

```powershell
Set-Location -LiteralPath "F:\commercial\杂\packlore"
powershell -ExecutionPolicy Bypass -File .\scripts\smoke.ps1
```

Behavior:
- verify current directory is repo root
- only start server when `127.0.0.1:8787` is not already listening
- check `GET /api/health`
- run minimal browse smoke: `GET /api/wiki/browse?kind=item&limit=1` (safe for empty groups)

## Legal

| OK | Not OK |
|----|--------|
| Personal local extraction & search | Redistributing mod JARs / decompiled code in this repo |
| Publishing **this tooling** under MIT | Shipping copyrighted quest art, music, or full pack dumps in a public repo |
| Exporting **your** pack text for a private/local mini-app build | Claiming answers without citations in RAG mode |

Keep `data/*.db` and `data/exports/` gitignored. Only commit code + empty `data/.gitkeep`.

## Layout

```
packlore/
  app/                 FastAPI search + optional RAG
  ingest/              Extractors + build_index + export_heybox
  static/              Desktop web UI
  tools/inspect_mod.py On-demand jar deep-dive
  heybox-miniprogram/  Xiaoheihe workshop mini-app (offline wiki)
  examples/            Example env / pack-root notes
```

## Heybox mini-program

See [heybox-miniprogram/README.md](heybox-miniprogram/README.md) and [docs/HEYBOX_ZH.md](docs/HEYBOX_ZH.md) (简体中文操作说明).

Suggested display name: **乌托邦整合包 Wiki** (change `package.json#heybox.name`).

## Example pack path (not a default)

Some maintainers use Utopia Adventure (`乌托邦探险之旅`) locally:

`E:\游戏\MC\.minecraft\instances\乌托邦探险之旅-3.5.2\.minecraft`

Always pass via `PACKLORE_PACK_ROOT` or `--pack`.

## License

MIT — see [LICENSE](LICENSE).
