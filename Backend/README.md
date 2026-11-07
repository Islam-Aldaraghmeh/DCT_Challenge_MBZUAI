# Backend

FastAPI server over the modelling code in `../src`. Run from the repo root:

    .venv/bin/uvicorn Backend.app:app --port 8000

Startup loads the data, the fitted models and the back-tests for the default forecast date (from `src/cache`, a few
seconds), computes the baseline forecast once and the calibration of the ranges. Every request is arithmetic on that
baseline; a scenario takes about a second. Docs: http://localhost:8000/docs (the contract any client can call).

    paths.py       puts src/ on sys.path
    workspace.py   the Workspace: data, the fitted Forecaster, the baseline, every function the API exposes
    schemas.py     request / response models (the contract; UI/src/api/types.ts mirrors it by hand)
    ranges.py      calibrated 80% ranges for a scenario's extra guests and the "normal ups and downs" band
    app.py         the routes

Endpoints: health, dates, routes, countries, route (card), rank, scenario, report, precedents, why, plan, money,
trust, reveal. Not built: a separate `confidence` call (the verdict and noise band sit inside `scenario`; "weeks to
90% sure" is not implemented).
