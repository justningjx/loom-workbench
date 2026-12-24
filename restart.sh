#!/usr/bin/env bash
cd "$(dirname "$0")"
pkill -f "uvicorn app:app" 2>/dev/null || true
sleep 1
nohup python3 -m uvicorn app:app --host 127.0.0.1 --port 8123 --reload > /tmp/loom.log 2>&1 &
sleep 3
curl -s localhost:8123/api/health || tail -20 /tmp/loom.log
