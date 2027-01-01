#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

mkdir -p data logs indian_quant_platform/storage

if [ ! -f .env ] && [ -f .env.example ]; then
  cp .env.example .env
  echo "[SmartTrade AI] Created .env from .env.example (Paper + HITL Safe mode)."
fi

PYTHON_BIN="python3"
if [ -x "$ROOT_DIR/.venv/bin/python" ]; then
  PYTHON_BIN="$ROOT_DIR/.venv/bin/python"
fi

echo "[SmartTrade AI] Starting FastAPI backend on http://127.0.0.1:55555 ..."
"$PYTHON_BIN" -m uvicorn backend.server:app --host 127.0.0.1 --port 55555 --reload &
BACKEND_PID=$!

trap 'kill "$BACKEND_PID" 2>/dev/null || true' EXIT INT TERM

if [ -d "$ROOT_DIR/frontend/node_modules" ]; then
  echo "[SmartTrade AI] Starting Vite frontend on http://localhost:5173 ..."
  npm --prefix "$ROOT_DIR/frontend" run dev
else
  echo "[SmartTrade AI] Tip: run 'npm --prefix frontend install' to enable the React UI."
  wait "$BACKEND_PID"
fi
