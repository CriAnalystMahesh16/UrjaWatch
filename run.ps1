$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    throw "Virtual environment not found at $Py"
}

$BackendProc = Start-Process -FilePath $Py -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000" -PassThru -NoNewWindow
Write-Host "Started UrjaWatch Backend (PID $($BackendProc.Id)) on http://127.0.0.1:8000"

try {
    Set-Location (Join-Path $Root "frontend")
    npm run dev -- --host 127.0.0.1 --port 5173
} finally {
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Stop-Process -Id $BackendProc.Id -Force
    }
}
