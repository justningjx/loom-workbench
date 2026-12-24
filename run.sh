#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
PORT="${PORT:-8080}"
python3 -c "import fastapi, uvicorn, httpx" 2>/dev/null || pip install -q -r requirements.txt
echo "Loom 启动中 → http://127.0.0.1:${PORT}"
exec python3 -m uvicorn app:app --host 0.0.0.0 --port "${PORT}"
