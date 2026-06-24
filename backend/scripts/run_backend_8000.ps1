$ErrorActionPreference = "Continue"

$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimeDir = Join-Path $projectRoot "runtime"
$stdoutPath = Join-Path $runtimeDir "backend-8000.stdout.log"
$stderrPath = Join-Path $runtimeDir "backend-8000.stderr.log"
$previousSchedulerEnabled = $env:SCHEDULER_ENABLED
$previousPythonPath = $env:PYTHONPATH
$previousNoColors = $env:UVICORN_NO_USE_COLORS

if (-not (Test-Path $runtimeDir)) {
    New-Item -ItemType Directory -Path $runtimeDir | Out-Null
}

Set-Location $projectRoot
Remove-Item Env:SCHEDULER_ENABLED -ErrorAction SilentlyContinue
$env:PYTHONPATH = "."
$env:UVICORN_NO_USE_COLORS = "1"

"[$(Get-Date -Format s)] starting backend on 127.0.0.1:8000" | Out-File -FilePath $stdoutPath -Encoding utf8 -Append

try {
    & "E:\Python311\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 1>> $stdoutPath 2>> $stderrPath
}
finally {
    if ($null -eq $previousSchedulerEnabled) {
        Remove-Item Env:SCHEDULER_ENABLED -ErrorAction SilentlyContinue
    }
    else {
        $env:SCHEDULER_ENABLED = $previousSchedulerEnabled
    }

    if ($null -eq $previousPythonPath) {
        Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
    }
    else {
        $env:PYTHONPATH = $previousPythonPath
    }

    if ($null -eq $previousNoColors) {
        Remove-Item Env:UVICORN_NO_USE_COLORS -ErrorAction SilentlyContinue
    }
    else {
        $env:UVICORN_NO_USE_COLORS = $previousNoColors
    }
}
