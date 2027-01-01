@echo off
setlocal
cd /d "%~dp0\.."

if not exist data mkdir data
if not exist logs mkdir logs
if not exist indian_quant_platform\storage mkdir indian_quant_platform\storage
if not exist .env copy .env.example .env >nul

set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe

echo [SmartTrade AI] Starting FastAPI backend on http://127.0.0.1:55555 ...
start "SmartTrade AI Backend" cmd /k "%PY% -m uvicorn backend.server:app --host 127.0.0.1 --port 55555 --reload"

if exist frontend\node_modules (
  echo [SmartTrade AI] Starting Vite frontend on http://localhost:5173 ...
  start "SmartTrade AI Frontend" cmd /k "npm --prefix frontend run dev"
) else (
  echo [SmartTrade AI] Run "npm --prefix frontend install" to install UI dependencies.
)
