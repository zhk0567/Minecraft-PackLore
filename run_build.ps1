Set-Location -LiteralPath $PSScriptRoot
Write-Host "cwd:" (Get-Location)
if (-not $env:PACKLORE_PACK_ROOT) {
  Write-Host "Set PACKLORE_PACK_ROOT first. See .env.example"
  exit 1
}
python -m pip install -r requirements.txt
python ingest\build_index.py @args
