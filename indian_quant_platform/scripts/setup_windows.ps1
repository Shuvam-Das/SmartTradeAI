# ==============================================================================
# Windows 10 / 11 PowerShell Setup Script (Location-Independent)
# Indian Stock Market Quantitative Research & Paper-Trading Platform
# ==============================================================================

$ErrorActionPreference = "Stop"

$PackageDir = Split-Path -Parent $PSScriptRoot
$WorkspaceRoot = Split-Path -Parent $PackageDir
Set-Location $WorkspaceRoot

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  NSE QUANTITATIVE RESEARCH & PAPER-TRADING PLATFORM SETUP  " -ForegroundColor Cyan
Write-Host "  Platform: Windows 10/11 Native Execution                  " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "Install Root: $WorkspaceRoot" -ForegroundColor DarkGray
Write-Host ""

# 1. Check Python installation
Write-Host "[1/5] Checking Python 3.11+ Installation..." -ForegroundColor Yellow
$pythonCmd = Get-Command python -ErrorAction SilentlyContinue

if (-not $pythonCmd) {
    Write-Host "ERROR: Python is not found in PATH." -ForegroundColor Red
    Write-Host "Please install Python 3.11 or higher from https://www.python.org/downloads/ and ensure 'Add Python to PATH' is checked." -ForegroundColor Red
    exit 1
}

$pyVersion = python --version
Write-Host "Found $pyVersion" -ForegroundColor Green

# 2. Create Virtual Environment
Write-Host "`n[2/5] Creating isolated virtual environment (.venv)..." -ForegroundColor Yellow
$VenvDir = Join-Path $WorkspaceRoot ".venv"
if (-not (Test-Path $VenvDir)) {
    python -m venv $VenvDir
    Write-Host "Virtual environment created at $VenvDir" -ForegroundColor Green
} else {
    Write-Host "Virtual environment .venv already exists." -ForegroundColor Green
}

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvPip = Join-Path $VenvDir "Scripts\pip.exe"

# 3. Upgrade pip and install dependencies
Write-Host "`n[3/5] Installing required quantitative dependencies..." -ForegroundColor Yellow
& $VenvPython -m pip install --upgrade pip
& $VenvPip install -r (Join-Path $PackageDir "requirements.txt")

# 4. Copy .env if not exists
Write-Host "`n[4/5] Initializing configuration (.env)..." -ForegroundColor Yellow
$EnvFile = Join-Path $WorkspaceRoot ".env"
$EnvExample = Join-Path $PackageDir ".env.example"
if (-not (Test-Path $EnvFile)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "Created .env from .env.example with safe default settings." -ForegroundColor Green
} else {
    Write-Host ".env configuration already exists." -ForegroundColor Green
}

# 5. Run Automated Test Suite
Write-Host "`n[5/5] Executing test suite to verify math and execution integrity..." -ForegroundColor Yellow
$env:PYTHONPATH = $WorkspaceRoot
& $VenvPython -m unittest discover -s (Join-Path $PackageDir "tests") -p "test_*.py" -v

Write-Host "`n============================================================" -ForegroundColor Green
Write-Host "  INSTALLATION COMPLETED SUCCESSFULLY!                      " -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
Write-Host ""
Write-Host "To launch the web dashboard, double-click:" -ForegroundColor Cyan
Write-Host "  indian_quant_platform\scripts\run_dashboard.bat" -ForegroundColor Yellow
Write-Host "Or run in PowerShell:" -ForegroundColor Cyan
Write-Host "  .\indian_quant_platform\scripts\run_dashboard.ps1" -ForegroundColor Yellow
Write-Host ""
