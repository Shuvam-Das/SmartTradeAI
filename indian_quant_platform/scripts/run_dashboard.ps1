# PowerShell Dashboard Launcher (Location-Independent)
$ErrorActionPreference = "Stop"

$PackageDir = Split-Path -Parent $PSScriptRoot
$WorkspaceRoot = Split-Path -Parent $PackageDir
Set-Location $WorkspaceRoot

Write-Host "Starting Indian Stock Market Paper-Trading Dashboard..." -ForegroundColor Cyan
$env:PYTHONPATH = $WorkspaceRoot

$VenvPython = Join-Path $WorkspaceRoot ".venv\Scripts\python.exe"
if (Test-Path $VenvPython) {
    $pythonExec = $VenvPython
} else {
    $pythonExec = "python"
}

Write-Host "Opening Dashboard at http://127.0.0.1:8501 ..." -ForegroundColor Green
Start-Process "http://127.0.0.1:8501"

& $pythonExec -m uvicorn indian_quant_platform.web.api:app --host 127.0.0.1 --port 8501
