#!/usr/bin/env bash
# One-command local demo in mock mode (no API keys, no accounts, no network calls to AI services).
#   scripts/demo.sh            -> API on :8000, web on :3000, open http://localhost:3000
# First run installs dependencies (Python 3.12 venv via uv, npm packages). Ctrl-C stops both servers.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
API_PORT="${API_PORT:-8000}"; WEB_PORT="${WEB_PORT:-3000}"

if [[ ! -x "$ROOT/apps/api/.venv/bin/uvicorn" ]]; then
  echo "== installing API deps (uv, Python 3.12)"
  (cd "$ROOT/apps/api" && uv venv -q -p 3.12 && uv pip install -q -e ".[dev,agent]")
fi
if [[ ! -d "$ROOT/apps/web/node_modules" ]]; then
  echo "== installing web deps"; (cd "$ROOT/apps/web" && npm install --silent)
fi

for p in "$API_PORT" "$WEB_PORT"; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$p") 2>/dev/null; then echo "port $p is in use; try API_PORT=8001 WEB_PORT=3001 scripts/demo.sh"; exit 1; fi
done

echo "== building web (points at http://localhost:$API_PORT)"
(cd "$ROOT/apps/web" && NEXT_PUBLIC_API_URL="http://localhost:$API_PORT" NEXT_TELEMETRY_DISABLED=1 npx next build >/tmp/demo-web-build.log)

# Mock mode is forced by clearing GEMINI_API_KEY. Small delays make streaming and status chips visible on camera.
(cd "$ROOT/apps/api" && GEMINI_API_KEY= ALLOWED_ORIGINS="http://localhost:$WEB_PORT" TOKEN_DELAY_MS="${TOKEN_DELAY_MS:-25}" \
   TOOL_LATENCY_MS="${TOOL_LATENCY_MS:-350}" DEMO_FAULTS=true \
   .venv/bin/uvicorn app.main:app --port "$API_PORT" --log-level warning) & API_PID=$!
(cd "$ROOT/apps/web" && exec npx next start -p "$WEB_PORT") >/tmp/demo-web.log 2>&1 & WEB_PID=$!
trap 'kill $API_PID $WEB_PID 2>/dev/null || true; for p in "$API_PORT" "$WEB_PORT"; do for pid in $(ss -ltnpH "sport = :$p" 2>/dev/null | grep -o "pid=[0-9]*" | cut -d= -f2 | sort -u); do kill "$pid" 2>/dev/null || true; done; done' EXIT INT TERM

for _ in $(seq 1 30); do
  curl -sf "localhost:$API_PORT/health" >/dev/null && curl -sf "localhost:$WEB_PORT" >/dev/null && break; sleep 1
done
echo
echo "  Demo running (mock mode): http://localhost:$WEB_PORT   ·   API: http://localhost:$API_PORT/health"
echo "  Script: docs/DEMO.md   ·   Ctrl-C to stop"
wait
