Set-Location -LiteralPath $PSScriptRoot
Write-Host "cwd:" (Get-Location)
python -m app.main
