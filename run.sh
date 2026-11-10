#!/usr/bin/env bash
# Start the backend (port 8000) and the UI (port 5173) together; Ctrl+C stops both.
#   ./run.sh              (from the repo root, after ./setup.sh)
set -u
cd "$(dirname "$0")"

step() { printf '\033[1m[%s]\033[0m %s\n' "$1" "$2"; }
ok()   { printf '    ok: %s\n' "$1"; }
fail() { printf '    \033[31mproblem:\033[0m %s\n' "$1"; exit 1; }

stop_port() {
  local pid
  pid=$(lsof -tiTCP:"$1" -sTCP:LISTEN 2>/dev/null || true)
  if [ -n "$pid" ]; then
    kill $pid 2>/dev/null
    return 0
  fi
  return 1
}

[ -x .venv/bin/uvicorn ] || fail "no .venv/bin/uvicorn: run ./setup.sh first"
[ -d UI/node_modules ] || fail "no UI/node_modules: run ./setup.sh first"

LOG_DIR=${TMPDIR:-/tmp}
LOG_DIR=${LOG_DIR%/}/flights-to-hotels
mkdir -p "$LOG_DIR"

# a previous run still listening: stop it first
for port in 8000 5173; do
  if stop_port "$port"; then
    printf '    stopped the old process on port %s\n' "$port"
    sleep 1
  fi
done

step 1/3 "starting the backend on :8000 (loads data, models and back-tests from src/cache)"
.venv/bin/uvicorn Backend.app:app --port 8000 > "$LOG_DIR/backend.log" 2>&1 &
BACK=$!
for i in $(seq 1 90); do
  sleep 2
  if curl -s -m 2 localhost:8000/api/health > /dev/null; then break; fi
  if ! kill -0 $BACK 2>/dev/null; then
    tail -20 "$LOG_DIR/backend.log"
    fail "backend exited (log above, full log: $LOG_DIR/backend.log)"
  fi
done
curl -s -m 2 localhost:8000/api/health > /dev/null || fail "backend did not answer within 3 minutes (log: $LOG_DIR/backend.log)"
HEALTH=$(curl -s localhost:8000/api/health | .venv/bin/python -c "import json, sys; h = json.load(sys.stdin); print(h['routes'], 'routes, forecast date', h['forecast_date'], '- started in', h['startup_seconds'], 's')")
ok "$HEALTH"

step 2/3 "starting the UI on :5173"
( cd UI && exec node_modules/.bin/vite > "$LOG_DIR/ui.log" 2>&1 ) &
FRONT=$!
for i in $(seq 1 30); do
  sleep 1
  if curl -s -m 2 -o /dev/null localhost:5173/; then break; fi
done
if ! curl -s -m 2 -o /dev/null localhost:5173/; then
  tail -20 "$LOG_DIR/ui.log"
  fail "UI did not start (log: $LOG_DIR/ui.log)"
fi
ok "serving"

step 3/3 "ready"
printf '    UI        http://localhost:5173/?demo   (the Moscow / Kuwait case; drop ?demo for an empty scenario)\n'
printf '    API docs  http://localhost:8000/docs\n'
printf '    logs      %s/backend.log and ui.log\n' "$LOG_DIR"
printf '    Ctrl+C stops both.\n'

cleanup() {
  printf '\nstopping...\n'
  kill $BACK $FRONT 2>/dev/null
  stop_port 8000
  stop_port 5173
  exit 0
}
trap cleanup INT TERM
wait
