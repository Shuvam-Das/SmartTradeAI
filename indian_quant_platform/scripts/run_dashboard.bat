@echo off
TITLE Indian Stock Market Paper-Trading Platform
echo ========================================================
echo   STARTING NSE QUANT RESEARCH ^& PAPER-TRADING PLATFORM
echo ========================================================
echo.

cd /d "%~dp0\..\.."
set PYTHONPATH=%CD%

if exist .venv\Scripts\python.exe (
    set PYTHON_BIN=.venv\Scripts\python.exe
) else (
    set PYTHON_BIN=python
)

echo Starting web server on http://127.0.0.1:8501 ...
start "" "http://127.0.0.1:8501"

%PYTHON_BIN% -m uvicorn indian_quant_platform.web.api:app --host 127.0.0.1 --port 8501
pause
