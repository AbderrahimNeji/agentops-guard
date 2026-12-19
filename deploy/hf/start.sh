#!/usr/bin/env bash
# API on localhost:8000 (not exposed), console on :7860 forwarding /api/* to it.
set -euo pipefail
# Public demo accounts unless the Space defines AUTH_USERS as a secret
export AUTH_USERS="${AUTH_USERS:-operator:operator-demo:operator,viewer:viewer-demo:viewer}"
uvicorn agentops_guard.api.main:app --host 127.0.0.1 --port 8000 &
for _ in $(seq 1 60); do
  python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')" 2>/dev/null && break
  sleep 1
done
cd web && PORT="${PORT:-7860}" HOSTNAME=0.0.0.0 exec node server.js
