#!/usr/bin/env bash
# One-time setup: Python env, packages, data check, every cache the backend needs, UI packages.
#   ./setup.sh            (from the repo root; safe to run again, skips what is done)
set -u
cd "$(dirname "$0")"

step() { printf '\033[1m[%s]\033[0m %s\n' "$1" "$2"; }
ok()   { printf '    ok: %s\n' "$1"; }
fail() { printf '    \033[31mproblem:\033[0m %s\n' "$1"; exit 1; }

# 1. interpreters
step 1/6 "checking Python and Node"
PY=$(command -v python3.14 || command -v python3 || true)
[ -n "$PY" ] || fail "no python3 found; install Python 3.14 (brew install python@3.14)"
PYV=$("$PY" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')
[ "$PYV" = "3.14" ] || printf '    warning: using Python %s; the caches were built with 3.14, a different version rebuilds them\n' "$PYV"
command -v node >/dev/null || fail "node not found; install Node 20 (brew install node)"
ok "python $PYV, node $(node --version)"

# 2. virtual environment
step 2/6 "Python environment (.venv)"
if [ ! -x .venv/bin/python ]; then
  "$PY" -m venv .venv || fail "could not create .venv"
  ok "created .venv"
else
  ok ".venv exists"
fi

# 3. packages
step 3/6 "Python packages (src/requirements.txt)"
.venv/bin/pip install -q --disable-pip-version-check -r src/requirements.txt || fail "pip install failed (see above)"
ok "installed"

# 4. the confidential data must be put in place by hand
step 4/6 "data files in src/data/raw"
missing=0
for f in "flight_data.xlsx" "data international_train.xlsx" "data international_test.xlsx" "data domestic_train.xlsx" "data domestic_test.xlsx"; do
  [ -f "src/data/raw/$f" ] || { printf '    missing: src/data/raw/%s\n' "$f"; missing=1; }
done
[ "$missing" = 0 ] || fail "put the challenge xlsx files in src/data/raw/ (never commit them) and run again"
ok "all five files present"

# 5. caches: data, models, back-tests, baseline (everything the backend loads at startup)
step 5/6 "building caches (seconds if they exist; minutes to hours on a fresh machine: 7 back-tests)"
.venv/bin/python -c "from Backend.workspace import Workspace; w = Workspace(); print(f'    ok: {w.health()[\"routes\"]} routes, forecast date {w.health()[\"forecast_date\"]}')" 2>&1 \
  | grep -v "Warning\|\[cache\]\|warnings.warn" || fail "cache build failed (see above)"

# 6. UI packages
step 6/6 "UI packages (npm install)"
( cd UI && npm install --silent ) || fail "npm install failed (see above)"
ok "installed"

printf '\nSetup done. Start everything with ./run.sh\n'
