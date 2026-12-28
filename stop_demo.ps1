<#
.SYNOPSIS
    Stops AsliRate demo API and UI processes recorded in logs\demo_pids.json.
#>
$ErrorActionPreference = "SilentlyContinue"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PidFile = Join-Path $RepoRoot "logs\demo_pids.json"

if (Test-Path $PidFile) {
    $info = Get-Content $PidFile -Raw | ConvertFrom-Json
    foreach ($p in @($info.api_pid, $info.ui_pid)) {
        if ($p) {
            Stop-Process -Id $p -Force -ErrorAction SilentlyContinue
            Write-Output "Stopped PID $p"
        }
    }
    Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
} else {
    Write-Output "No logs\demo_pids.json found; nothing to stop."
}
