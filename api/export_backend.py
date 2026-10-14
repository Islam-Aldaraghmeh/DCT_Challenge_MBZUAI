"""
Write backend/: everything the frontend needs to run the API - and nothing else.

    python api/export_backend.py          (from the repository root; re-run after retraining any model)

backend/
    README.md, CONTRACT.md, QA_REQUIREMENTS.md, requirements.txt
    api/app.py                   the HTTP API
    model_store.py, simulator/, flight_src/, hotel_src/, bridge_src/      the code it runs
    Models/                      only the trained files the API loads (nothing is trained on start-up)
    Outputs/model_report.*       model performance (served at /api/model_performance)
    examples/*.json              one response per endpoint (long lists shortened)
    static/                      kept between exports: put the frontend page here to serve it at /
"""
import json
import shutil
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "backend"
PACKAGES = ["simulator", "flight_src", "hotel_src", "bridge_src"]
FILES = ["model_store.py", "api/__init__.py", "api/app.py"]
DOCS = {"api/CONTRACT.md": "CONTRACT.md", "api/QA_REQUIREMENTS.md": "QA_REQUIREMENTS.md", "api/README.md": "README.md"}
ARTIFACTS = ["data/flight_grid", "data/flight_raw", "data/hotel_train", "data/hotel_test", "hotel/departure",
             "flight/p2p_simulator", "bridge/model", "bridge/draws", "simulator/baseline_arrivals",
             "backtest/hotel", "backtest/flight"]
REQUIREMENTS = ["numpy", "pandas", "scipy", "scikit-learn", "joblib", "matplotlib", "fastapi", "uvicorn"]


def copy_code():
    for pkg in PACKAGES:
        for f in (ROOT / pkg).glob("*.py"):
            target = OUT / pkg / f.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
    for f in FILES:
        (OUT / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, OUT / f)
    for src, dst in DOCS.items():
        shutil.copy2(ROOT / src, OUT / dst)


def copy_models():
    sys.path.insert(0, str(ROOT))
    import model_store as store
    manifest = json.loads(store.MANIFEST.read_text())
    for name in ARTIFACTS:
        store.load(name)                                   # builds it first if it is missing
        target = OUT / "Models" / f"{name}.joblib"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(store.path(name), target)
    keep = {k: v for k, v in manifest.items() if k in ARTIFACTS}
    (OUT / "Models" / "manifest.json").write_text(json.dumps(keep, indent=2, sort_keys=True))
    (OUT / "Outputs").mkdir(exist_ok=True)
    for f in ("model_report.md", "model_report.json"):
        if (ROOT / "Outputs" / f).exists():
            shutil.copy2(ROOT / "Outputs" / f, OUT / "Outputs" / f)


def write_requirements():
    lines = ["# Python 3.10+. Versions the models were trained and tested with (scikit-learn must match to load them)."]
    for pkg in REQUIREMENTS:
        try:
            lines.append(f"{pkg}=={version(pkg)}")
        except PackageNotFoundError:
            lines.append(pkg)
    (OUT / "requirements.txt").write_text("\n".join(lines) + "\n")


def shorten(x, n=3):
    """Long lists and dicts cut to their first n items, so an example stays readable."""
    if isinstance(x, list):
        return [shorten(v, n) for v in x[:n]] + ([f"... {len(x) - n} more"] if len(x) > n else [])
    if isinstance(x, dict):                              # data maps (days, views, routes) shortened, records kept whole
        items = list(x.items())
        keep = items if len(items) <= 20 else items[:n]
        out = {k: shorten(v, n) for k, v in keep}
        if len(keep) < len(items):
            out["..."] = f"{len(items) - len(keep)} more keys"
        return out
    return x


def write_examples():
    try:
        from fastapi.testclient import TestClient
    except ImportError:
        print("fastapi / httpx not installed here: examples skipped (pip install -r backend/requirements.txt httpx)")
        return
    sys.path.insert(0, str(OUT))
    from api.app import app
    calls = {
        "total_guests_by_day": ("get", "/api/total_guests_by_day?view=ALL", None),
        "flights_by_day": ("get", "/api/flights_by_day?date=2025-08-01", None),
        "flight_routes": ("get", "/api/flight_routes", None),
        "flight_route_options": ("get", "/api/flight_route_options", None),
        "other_departure_places": ("get", "/api/other_departure_places", None),
        "new_route_placeholder_metrics": ("get", "/api/new_route_placeholder_metrics?country=Poland&city=Gdansk&airline=Wizz%20Air&weekly_flights=3"
                                          "&seats_per_flight=230&start_date=2025-10-01&end_date=2026-02-28", None),
        "guests_by_nationality": ("get", "/api/guests_by_nationality", None),
        "status": ("get", "/api/status", None),
        "regions": ("get", "/api/regions", None),
        "total_p2p_by_day": ("get", "/api/total_p2p_by_day?freq=month", None),
        "hotel_by_period": ("get", "/api/hotel_by_period?view=ALL&freq=month", None),
        "assumptions": ("get", "/api/assumptions", None),
        "scenario": ("post", "/api/scenario", {
            "flight_edits": {"United Kingdom|London|Etihad Airways": {"removed": True},
                             "India|Mumbai|IndiGo": {"seats_per_flight": 300, "load_factor": 0.9}},
            "added_routes": [{"id": "Poland|Gdansk|Wizz Air|added 1", "country": "Poland", "city": "Gdansk",
                              "airline": "Wizz Air", "start_date": "2025-10-01", "end_date": "2026-02-28",
                              "weekly_flights": 3, "seats_per_flight": 230}],
            "hotel_changes": [{"type": "event", "pct": 20, "start_date": "2025-12-20", "end_date": "2026-01-03",
                               "region": "Western Europe", "name": "winter holidays"}]}),
    }
    (OUT / "examples").mkdir(exist_ok=True)
    with TestClient(app) as client:
        for name, (method, url, body) in calls.items():
            r = client.get(url) if method == "get" else client.post(url, json=body)
            r.raise_for_status()
            example = {"request": f"{method.upper()} {url}", "body": body, "response (long lists shortened)": shorten(r.json())}
            (OUT / "examples" / f"{name}.json").write_text(json.dumps(example, indent=2))
            print(f"[example]  {name}")


def main():
    if OUT.exists():                                      # keep the frontend page if someone put it here
        static = OUT / "static"
        keep = static.rename(ROOT / ".backend_static_keep") if static.exists() else None
        shutil.rmtree(OUT)
        OUT.mkdir()
        if keep:
            keep.rename(OUT / "static")
    OUT.mkdir(exist_ok=True)
    copy_code()
    copy_models()
    write_requirements()
    write_examples()
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6
    print(f"backend/ written ({size:.0f} MB). Run: cd backend && pip install -r requirements.txt && uvicorn api.app:app")


if __name__ == "__main__":
    main()
