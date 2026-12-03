#!/usr/bin/env bash
# Run every quality gate locally: ruff, mypy, pytest, tsc, web tests, next build, gitleaks.
# Usage: scripts/check.sh   (GITLEAKS=/path/to/gitleaks to override the binary)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
GITLEAKS="${GITLEAKS:-gitleaks}"
API_PORT="${E2E_API_PORT:-8010}"; WEB_PORT="${E2E_WEB_PORT:-3010}"

echo "== api: ruff";   (cd "$ROOT/apps/api" && .venv/bin/ruff check app tests scripts)
echo "== api: mypy";   (cd "$ROOT/apps/api" && .venv/bin/mypy app)
echo "== api: pytest"; (cd "$ROOT/apps/api" && .venv/bin/pytest -q -p no:warnings)
echo "== web: tsc";    (cd "$ROOT/apps/web" && npx tsc --noEmit)
echo "== web: test";   (cd "$ROOT/apps/web" && npm test --silent)
echo "== web: build";  (cd "$ROOT/apps/web" && NEXT_PUBLIC_API_URL=http://localhost:$API_PORT NEXT_TELEMETRY_DISABLED=1 npx next build >/tmp/next-build.log && tail -n 12 /tmp/next-build.log)
echo "== gitleaks (full history)"; "$GITLEAKS" git "$ROOT" --log-opts="--all" --redact --no-banner
if [[ "${E2E:-0}" == "1" ]]; then
  echo "== e2e (headless Chrome, mock mode; API :$API_PORT, web :$WEB_PORT)"
  # Refuse to run against servers we didn't start (a stale server would test old code).
  for p in "$API_PORT" "$WEB_PORT"; do
    if (exec 3<>"/dev/tcp/127.0.0.1/$p") 2>/dev/null; then
      echo "port $p is already in use; set E2E_API_PORT/E2E_WEB_PORT to free ports"; exit 1
    fi
  done
  (cd "$ROOT/apps/api" && GEMINI_API_KEY= ALLOWED_ORIGINS="http://localhost:$WEB_PORT" TOKEN_DELAY_MS=15 TOOL_LATENCY_MS=150 \
     exec .venv/bin/uvicorn app.main:app --port "$API_PORT" >/tmp/e2e-api.log 2>&1) & API_PID=$!
  (cd "$ROOT/apps/web" && exec npx next start -p "$WEB_PORT" >/tmp/e2e-web.log 2>&1) & WEB_PID=$!
  cleanup() {  # npx doesn't forward signals to next-server, so also stop whatever listens on *our* ports
    kill "$API_PID" "$WEB_PID" 2>/dev/null || true
    for p in "$API_PORT" "$WEB_PORT"; do
      for pid in $(ss -ltnpH "sport = :$p" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u); do kill "$pid" 2>/dev/null || true; done
    done
  }
  trap cleanup EXIT
  for _ in $(seq 1 30); do curl -sf "localhost:$API_PORT/health" >/dev/null && curl -sf "localhost:$WEB_PORT" >/dev/null && break; sleep 1; done
  (cd "$ROOT/apps/web" && WEB_URL="http://localhost:$WEB_PORT" SHOTS_DIR="${SHOTS_DIR:-}" node e2e/smoke.mjs)
fi
echo "ALL GREEN"
