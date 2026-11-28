#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [[ -d ".venv/Scripts" ]]; then
  PY=".venv/Scripts/python.exe"
elif [[ -d ".venv/bin" ]]; then
  PY=".venv/bin/python"
else
  PY="${PYTHON:-python3}"
fi

echo "Starting UrjaWatch Backend on http://127.0.0.1:8000 ..."
"$PY" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!

cleanup() {
  echo "Shutting down UrjaWatch..."
  kill "$BACKEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting UrjaWatch Frontend on http://127.0.0.1:5173 ..."
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
