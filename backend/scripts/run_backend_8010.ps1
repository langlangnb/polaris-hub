$ErrorActionPreference = "Continue"

$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimeDir = Join-Path $projectRoot "runtime"
$logPath = Join-Path $runtimeDir "backend-8010.log"
$previousSchedulerEnabled = $env:SCHEDULER_ENABLED

Set-Location $projectRoot
$env:SCHEDULER_ENABLED = "false"
$env:PYTHONPATH = "."
$env:UVICORN_NO_USE_COLORS = "1"

if (-not (Test-Path $runtimeDir)) {
    New-Item -ItemType Directory -Path $runtimeDir | Out-Null
}

"[$(Get-Date -Format s)] starting backend on 127.0.0.1:8010" | Out-File -FilePath $logPath -Encoding utf8 -Append

try {
    & "E:\Python311\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8010 --no-access-log 2>&1 | Out-File -FilePath $logPath -Encoding utf8 -Append
}
finally {
    if ($null -eq $previousSchedulerEnabled) {
        Remove-Item Env:SCHEDULER_ENABLED -ErrorAction SilentlyContinue
    }
    else {
        $env:SCHEDULER_ENABLED = $previousSchedulerEnabled
    }
}
