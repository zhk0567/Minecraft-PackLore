[CmdletBinding()]
param(
  [string]$HostName = "127.0.0.1",
  [int]$Port = 8787,
  [int]$HealthTimeoutSec = 5,
  [int]$BrowseTimeoutSec = 8,
  [int]$StartupWaitSec = 12
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$EXIT_OK = 0
$EXIT_BAD_CWD = 2
$EXIT_START_FAILED = 3
$EXIT_HEALTH_FAILED = 4
$EXIT_BROWSE_FAILED = 5
$EXIT_UNEXPECTED = 6

function Log([string]$Message) {
  Write-Host "[smoke] $Message"
}

try {
  $repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
  $cwd = (Get-Location).Path
  Log "cwd=$cwd"
  Log "repo=$repoRoot"

  if ($cwd -ne $repoRoot) {
    Log "ERROR: 请在仓库根目录运行。先执行: Set-Location -LiteralPath `"$repoRoot`""
    exit $EXIT_BAD_CWD
  }

  if (-not (Test-Path (Join-Path $repoRoot "app\\main.py"))) {
    Log "ERROR: 当前目录不是 PackLore 仓库根目录。"
    exit $EXIT_BAD_CWD
  }

  $listenPattern = "$HostName`:$Port\s+.*LISTENING"
  $isListening = [bool](netstat -ano | Select-String $listenPattern)

  if ($isListening) {
    Log "server already listening on $HostName`:$Port, skip start"
  } else {
    $env:PACKLORE_HOST = $HostName
    $env:PACKLORE_PORT = "$Port"
    if (-not $env:PACKLORE_PACK_ROOT) {
      Log "WARN: PACKLORE_PACK_ROOT 未设置，沿用应用默认配置。"
    }

    $outLog = Join-Path $repoRoot ".tmp_server_${Port}.out.log"
    $errLog = Join-Path $repoRoot ".tmp_server_${Port}.err.log"
    $proc = Start-Process -FilePath "python" -ArgumentList "-m app.main" -WorkingDirectory $repoRoot -RedirectStandardOutput $outLog -RedirectStandardError $errLog -PassThru
    Log "started server pid=$($proc.Id)"
  }

  $healthUrl = "http://$HostName`:$Port/api/health"
  $healthOk = $false
  $healthBody = ""
  for ($i = 0; $i -lt ($StartupWaitSec * 2); $i++) {
    try {
      $resp = Invoke-WebRequest -UseBasicParsing $healthUrl -TimeoutSec $HealthTimeoutSec
      if ($resp.StatusCode -eq 200) {
        $healthOk = $true
        $healthBody = $resp.Content
        break
      }
    } catch {
      Start-Sleep -Milliseconds 500
    }
  }

  if (-not $healthOk) {
    Log "ERROR: health check failed: $healthUrl"
    exit $EXIT_HEALTH_FAILED
  }
  Log "health ok: 200"

  $browseUrl = "http://$HostName`:$Port/api/wiki/browse?kind=item&limit=1"
  $browseResp = Invoke-WebRequest -UseBasicParsing $browseUrl -TimeoutSec $BrowseTimeoutSec
  if ($browseResp.StatusCode -ne 200) {
    Log "ERROR: browse status=$($browseResp.StatusCode)"
    exit $EXIT_BROWSE_FAILED
  }

  $payload = $browseResp.Content | ConvertFrom-Json
  $mode = if ($null -ne $payload.mode) { [string]$payload.mode } else { "unknown" }
  $total = if ($null -ne $payload.total) { [int]$payload.total } else { -1 }
  $groupsCount = 0
  if ($null -ne $payload.groups) {
    try { $groupsCount = @($payload.groups).Count } catch { $groupsCount = 0 }
  }

  # 仅验证接口可用与结构基本可解析，不假设 groups[0] 存在
  Log "browse ok: status=200 mode=$mode total=$total groups=$groupsCount"
  exit $EXIT_OK
}
catch {
  Log "ERROR: unexpected failure: $($_.Exception.Message)"
  exit $EXIT_UNEXPECTED
}
