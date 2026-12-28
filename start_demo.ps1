<#
.SYNOPSIS
    Starts AsliRate API (FastAPI) and UI (Streamlit) locally in isolated offline demo mode.
#>
param(
    [int]$ApiPort = 8000,
    [int]$UiPort = 8501,
    [string]$DbPath = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

$Python = if (Test-Path "$RepoRoot\.venv\Scripts\python.exe") {
    "$RepoRoot\.venv\Scripts\python.exe"
} else {
    "python"
}

if (-not $DbPath) {
    $DbPath = Join-Path $RepoRoot "data\asli_rate_demo.db"
}

$env:ASLIRATE_OFFLINE = "1"
$env:ASLIRATE_DB = $DbPath
$env:ASLIRATE_API_HOST = "127.0.0.1"
$env:ASLIRATE_ENV = "prod"
# Never export GEMINI_API_KEY in offline demo launcher
Remove-Item Env:GEMINI_API_KEY -ErrorAction SilentlyContinue

New-Item -ItemType Directory -Force -Path (Join-Path $RepoRoot "data"), (Join-Path $RepoRoot "logs") | Out-Null

$ApiLog = Join-Path $RepoRoot "logs\demo_api.log"
$UiLog = Join-Path $RepoRoot "logs\demo_ui.log"
$PidFile = Join-Path $RepoRoot "logs\demo_pids.json"

Write-Output "Starting AsliRate API on http://127.0.0.1:$ApiPort ..."
$ApiProc = Start-Process -FilePath $Python `
    -ArgumentList "-m","uvicorn","api.main:app","--host","127.0.0.1","--port","$ApiPort" `
    -WorkingDirectory $RepoRoot `
    -RedirectStandardOutput $ApiLog `
    -RedirectStandardError "$ApiLog.err" `
    -PassThru -WindowStyle Hidden

Write-Output "Starting AsliRate UI on http://127.0.0.1:$UiPort ..."
$UiProc = Start-Process -FilePath $Python `
    -ArgumentList "-m","streamlit","run","ui/app.py","--server.headless=true","--server.address=127.0.0.1","--server.port=$UiPort" `
    -WorkingDirectory $RepoRoot `
    -RedirectStandardOutput $UiLog `
    -RedirectStandardError "$UiLog.err" `
    -PassThru -WindowStyle Hidden

@{
    api_pid = $ApiProc.Id
    ui_pid = $UiProc.Id
    api_port = $ApiPort
    ui_port = $UiPort
    db_path = $DbPath
} | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8

Start-Sleep -Seconds 3
Write-Output "API health: http://127.0.0.1:$ApiPort/api/health"
Write-Output "UI URL:     http://127.0.0.1:$UiPort"
Write-Output "Demo login: demo@aslirate.test / AsliRateDemo@2026"
Write-Output "Stop with:  .\stop_demo.ps1"
