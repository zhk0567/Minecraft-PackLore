# PackLore · Heybox Mini Program (Offline Wiki)

Retrieval-only wiki browser for a Minecraft modpack (default branding: **乌托邦整合包Wiki**).

**No AI chat** — Heybox production CSP sets `connect-src 'none'`; all content is bundled under `public/data/`.

## Bind existing mini program

Open platform ID (your console):

`01a226a1-6a0c-75c9-888b-ca3c01438dab`

```powershell
Set-Location -LiteralPath "F:\commercial\杂\packlore\heybox-miniprogram"
npm install
npx hb-sdk login
npx hb-sdk remote bind 01a226a1-6a0c-75c9-888b-ca3c01438dab
```

## Export pack data then preview

```powershell
Set-Location -LiteralPath "F:\commercial\杂\packlore"
$env:PACKLORE_PACK_ROOT = "C:\path\to\instance\.minecraft"
python ingest\export_heybox.py
Set-Location .\heybox-miniprogram
npm run dev
```

## Submit version

Bump `package.json` `version` (SemVer, not `0.0.0`), replace placeholder art if required, then:

```powershell
npm run deploy -- --release-note "首次：离线Wiki检索"
```

Or use Open console「提交新版本」after `hb-sdk build`.

Full Chinese guide: [../docs/HEYBOX_ZH.md](../docs/HEYBOX_ZH.md)
