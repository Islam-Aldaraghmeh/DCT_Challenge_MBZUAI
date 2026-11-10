# Flights to hotel guests

Quick way: put the data in `src/data/raw/`, then `./setup.sh` once and `./run.sh` every time (both print one line per step). The steps below are what they do.

## 1. Backend

1. Install Python 3.14 and Node 20.
2. `cd` to the repo root (this folder).
3. `python3.14 -m venv .venv`
4. `.venv/bin/pip install -r src/requirements.txt`
5. Put the challenge files (xlsx) in `src/data/raw/` (confidential: never commit them).
6. Build the caches once (data, models, baseline): `cd src && ../.venv/bin/python -c "import config, pandas as pd; from stage1_load.load_flights import load_flights; from stage1_load.load_hotels import load_train, load_test; from Simulator.forecasting import Forecaster; Forecaster(pd.concat([load_train(), load_test()], ignore_index=True), load_flights(), config.HOTEL_TRAIN_END, config.SIMULATOR_HORIZON, 367).fit(config.HOTEL_TRAIN_END)" && cd ..` (minutes the first time; seconds after).
7. Start the API: `.venv/bin/uvicorn Backend.app:app --port 8000`
8. Check it: open http://localhost:8000/docs or `curl localhost:8000/api/health`.

## 2. UI

9. `cd UI && npm install`
10. `npm run dev` (serves http://localhost:5173 and proxies `/api` to the backend on :8000).
11. Open http://localhost:5173 ; `?demo` loads and runs the Moscow / Kuwait case.
12. Production build: `npm run build` (type-check + `dist/`).

## 3. Where things are

- `src/` modelling code (stages 1–4, `Simulator/`, `cache/`, notebooks); its own `CLAUDE.md` has the coding rules.
- `Backend/` FastAPI over `src` (`README.md` inside).
- `UI/` React + TypeScript + Vite, plain CSS (`README.md` inside).
- `features.md` what the demo does and the backend contract; `training_sheets/` team question sheets and `00_assumptions.pdf`.

## 4. After changing the modelling code

13. Rebuild the affected caches with `force=True` (no dependency tracking), then restart the backend.
14. Back-tests: `forecaster.eval(mode="quick")` for development, `mode="full"` for any reported number.
