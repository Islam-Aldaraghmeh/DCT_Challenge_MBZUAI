"""
Every dataset and trained model of the project, in one place.

    from model_store import load
    grid = load("data/flight_grid")
    departure = load("hotel/departure")

Files live in Models/<group>/<name>.joblib. load() returns the cached file, or builds it (loading
whatever it depends on first), saves it and records it in Models/manifest.json - nothing is
trained twice. `python build_models.py` builds everything, evaluates it and writes the report.

    data/        the raw files, cleaned onto daily grids
    hotel/       guests from known arrivals (test submission), and the forecast with nothing known
    flight/      P2P passengers per route and day: the competition test model, and the simulator's
    bridge/      flights -> hotel arrivals: training table, coefficients, bootstrap re-estimates
    simulator/   derived inputs of the simulator
    backtest/    forecasts made at past dates vs what happened: validation and uncertainty bands
    eval/        evaluation results (built by build_models.py)
"""
import json
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import joblib
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "Data"
MODELS_DIR = ROOT / "Models"
MANIFEST = MODELS_DIR / "manifest.json"

# ---- settings every model is trained with ------------------------------------------------------
FLIGHT_TEST_TRAIN_END = pd.Timestamp("2025-09-30")    # flight deliverable: one forecast made on 1 Oct 2025
FLIGHT_TEST_HORIZON = 220                             # days ahead the flight test model is trained for
SIMULATOR_HORIZON = 213                               # days ahead from the hotel data's end (Aug 2025 - Feb 2026)
DEPARTURE_SEEDS = (0, 1, 2)                           # departure-rate model: average of 3 seeds
BRIDGE_REFITS = ["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31", "2025-03-31"]
BRIDGE_HORIZON = 30                                   # days ahead of the hotel forecasts the bridge learns from
BRIDGE_DRAWS = 200                                    # bootstrap re-estimates of the bridge (conversion-rate ranges)
FLIGHT_VAL_TRAIN_END = pd.Timestamp("2024-12-31")     # flight back-test: trained to here, a forecast every Monday
FLIGHT_VAL_END = pd.Timestamp("2025-09-30")           # ... until here
HOTEL_BACKTEST_REFITS = ["2023-12-31", "2024-06-30"]  # hotel back-test: models refitted here ...
HOTEL_BACKTEST_ORIGINS = pd.date_range("2024-01-01", "2025-01-01", freq="MS")   # ... forecasting from each month start

# old flat file names -> new names (moved on first use, not retrained)
LEGACY = {
    "data/flight_grid": "data_flight_grid", "data/hotel_train": "data_hotel_train", "data/hotel_test": "data_hotel_test",
    "hotel/departure": "hotel_departure_model",
    "hotel/full_international": "hotel_full_model_international", "hotel/full_domestic": "hotel_full_model_domestic",
    "flight/p2p_test": "flight_p2p_model", "flight/p2p_simulator": "sim_flight_model",
    "bridge/table": "sim_bridge_table", "bridge/model": "sim_flight_bridge", "bridge/draws": "sim_bridge_draws",
    "simulator/baseline_arrivals": "sim_baseline_arrivals",
}
UNUSED = ["flight_final", "sim_hotel_baseline"]       # moved to Models/unused/ (nothing reads them)


# =====================================================================
# The store
# =====================================================================

@dataclass
class Artifact:
    name: str
    description: str
    build: callable
    depends_on: list = field(default_factory=list)


REGISTRY = {}
_memory = {}


def artifact(name, description, depends_on=()):
    """Register a builder: @artifact("hotel/departure", "...", depends_on=["data/hotel_train"])."""
    def register(build):
        REGISTRY[name] = Artifact(name, description, build, list(depends_on))
        return build
    return register


def path(name):
    return MODELS_DIR / f"{name}.joblib"


def load(name, verbose=True):
    """The cached artifact; built, saved and recorded in the manifest if missing."""
    if name in _memory:
        return _memory[name]
    if name not in REGISTRY:
        raise KeyError(f"Unknown artifact '{name}'. Known: {sorted(REGISTRY)}")
    _migrate(name)
    p = path(name)
    if p.exists():
        obj = joblib.load(p)
    else:
        if verbose:
            print(f"[building] {name}: {REGISTRY[name].description}", flush=True)
        start = time.time()
        obj = REGISTRY[name].build()
        p.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(obj, p)
        _record(name, time.time() - start)
        if verbose:
            print(f"[built]    {name} ({time.time() - start:.0f} s)", flush=True)
    _memory[name] = obj
    return obj


def downstream(names):
    """The artifacts and everything built from them."""
    out, changed = set(names), True
    while changed:
        more = {a.name for a in REGISTRY.values() if set(a.depends_on) & out} - out
        out |= more
        changed = bool(more)
    return out


def discard(names):
    """Delete the cached files of these artifacts and everything built from them (they rebuild on next load)."""
    gone = sorted(downstream(names))
    for name in gone:
        _migrate(name)
        path(name).unlink(missing_ok=True)
        _memory.pop(name, None)
        manifest = _manifest()
        manifest.pop(name, None)
        _write_manifest(manifest)
    return gone


def status():
    """One row per registered artifact: is it on disk, how big, when it was built."""
    for name in REGISTRY:
        _migrate(name)
    manifest = _manifest()
    rows = []
    for name, a in REGISTRY.items():
        p, m = path(name), manifest.get(name, {})
        rows.append({"artifact": name, "description": a.description, "on disk": p.exists(),
                     "size MB": round(p.stat().st_size / 1e6, 1) if p.exists() else None,
                     "built": m.get("built"), "build seconds": m.get("build_seconds"),
                     "depends on": ", ".join(a.depends_on)})
    return pd.DataFrame(rows).set_index("artifact")


def _manifest():
    return json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}


def _write_manifest(m):
    MODELS_DIR.mkdir(exist_ok=True)
    MANIFEST.write_text(json.dumps(m, indent=2, sort_keys=True))


def _record(name, seconds, built=None):
    m = _manifest()
    m[name] = {"file": str(path(name).relative_to(ROOT)), "description": REGISTRY[name].description,
               "depends_on": REGISTRY[name].depends_on, "built": built or datetime.now().isoformat(timespec="seconds"),
               "build_seconds": None if seconds is None else round(seconds, 1)}
    _write_manifest(m)


def _migrate(name):
    """Move a file saved under its old flat name to its new place (once)."""
    old = MODELS_DIR / f"{LEGACY.get(name, '')}.joblib"
    if name in LEGACY and old.exists() and not path(name).exists():
        path(name).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(old, path(name))
        _record(name, None, datetime.fromtimestamp(path(name).stat().st_mtime).isoformat(timespec="seconds"))
    for unused in UNUSED:
        f = MODELS_DIR / f"{unused}.joblib"
        if f.exists():
            (MODELS_DIR / "unused").mkdir(parents=True, exist_ok=True)
            shutil.move(f, MODELS_DIR / "unused" / f.name)


def hotel_train_end():
    return load("data/hotel_train")["date"].max()


# =====================================================================
# Data
# =====================================================================

@artifact("data/flight_grid", "daily grid of every route (country | city | airline), flight_data.xlsx")
def _flight_grid():
    from Old_Repo.flight_src.dataset_processing import build_flight_grid, load_data
    return build_flight_grid(load_data(DATA_DIR, "flight"))


@artifact("data/flight_raw", "flight_data.xlsx as given (every column), for the API's flight tables")
def _flight_raw():
    from Old_Repo.flight_src.dataset_processing import load_data
    raw = load_data(DATA_DIR, "flight")
    raw["Date"] = pd.to_datetime(raw["Date"])
    return raw


@artifact("data/hotel_train", "daily hotel grid per nationality + DOMESTIC, to 31 Jul 2025 (train files)")
def _hotel_train():
    from Old_Repo.hotel_src.data import load_hotel
    return pd.concat([load_hotel(DATA_DIR / "data international_train.xlsx"),
                      load_hotel(DATA_DIR / "data domestic_train.xlsx")], ignore_index=True)


@artifact("data/hotel_test", "hotel test period: arrivals and same-day guests (no guests), Aug 2025 - Feb 2026")
def _hotel_test():
    from Old_Repo.hotel_src.departure import load_test_file
    files = [DATA_DIR / "data international_test.xlsx", DATA_DIR / "data domestic_test.xlsx"]
    missing = [f.name for f in files if not f.exists()]
    if missing:
        raise FileNotFoundError(f"Test files not in Data/: {missing}")
    return pd.concat([load_test_file(f) for f in files], ignore_index=True)


# =====================================================================
# Hotel models
# =====================================================================

@artifact("hotel/departure", "departure-rate model (3 seeds): guests from known arrivals - the test submission",
          depends_on=["data/hotel_train"])
def _departure():
    from Old_Repo.hotel_src.departure import EnsembleDepartureModel, HotelArrays
    hotel = load("data/hotel_train")
    return EnsembleDepartureModel(DEPARTURE_SEEDS).fit(HotelArrays(hotel), hotel["date"].max())


def _segment(hotel, segment):
    return hotel[(hotel["series"] == "DOMESTIC") == (segment == "domestic")]


def _fit_hotel_full(grid, end):
    from Old_Repo.hotel_src.model import HotelGBM
    from Old_Repo.hotel_src.rows import HotelRowBuilder
    grid = grid[grid["date"] <= end]
    builder = HotelRowBuilder(horizon=SIMULATOR_HORIZON).fit_codes(grid)
    model = HotelGBM(builder.feature_names()).fit(builder.build(grid, grid["date"].min(), end, stride=14, max_target_date=end))
    return {"model": model, "builder": builder}


def _hotel_full(segment):
    hotel = load("data/hotel_train")
    return _fit_hotel_full(_segment(hotel, segment), hotel["date"].max())


@artifact("hotel/full_international", "hotel forecast with nothing known (arrivals, same-day, departure rate), 45 nationalities",
          depends_on=["data/hotel_train"])
def _hotel_full_international():
    return _hotel_full("international")


@artifact("hotel/full_domestic", "hotel forecast with nothing known (arrivals, same-day, departure rate), DOMESTIC",
          depends_on=["data/hotel_train"])
def _hotel_full_domestic():
    return _hotel_full("domestic")


# =====================================================================
# Flight models
# =====================================================================

@artifact("flight/p2p_test", "flight P2P model, regular routes, trained to 30 Sep 2025 - the flight test deliverable",
          depends_on=["data/flight_grid"])
def _flight_test():
    from Old_Repo.flight_src.reporting import fit_flight_model, keep_routes, select_routes
    grid = load("data/flight_grid")
    routes, _ = select_routes(grid, FLIGHT_TEST_TRAIN_END)
    model, processor, builder, _ = fit_flight_model(keep_routes(grid, routes), FLIGHT_TEST_TRAIN_END,
                                                    FLIGHT_TEST_HORIZON, model_kwargs=dict(anchor=True))
    return {"model": model, "processor": processor, "builder": builder, "routes": routes, "train_end": FLIGHT_TEST_TRAIN_END}


@artifact("flight/p2p_simulator", "flight P2P model, all routes, trained to the hotel data's end (31 Jul 2025) - the simulator's",
          depends_on=["data/flight_grid", "data/hotel_train"])
def _flight_simulator():
    from Old_Repo.flight_src.reporting import fit_flight_model
    return fit_flight_model(load("data/flight_grid"), hotel_train_end(), SIMULATOR_HORIZON)[:3]


# =====================================================================
# Bridge: flights -> hotel arrivals
# =====================================================================

@artifact("bridge/table", "out-of-sample hotel errors vs own-country P2P surprise, 5 refits (Mar 2024 - Jul 2025)",
          depends_on=["data/flight_grid", "data/hotel_train"])
def _bridge_table():
    from Old_Repo.bridge_src.signals import country_daily_p2p, nationality_country_map, normal_p2p
    from Old_Repo.hotel_src.model import HotelGBM
    from Old_Repo.hotel_src.rows import HotelRowBuilder
    from Archive.simulator.engine import own_surprise
    hotel, grid = load("data/hotel_train"), load("data/flight_grid")
    intl = hotel[hotel["series"] != "DOMESTIC"]
    end = intl["date"].max()
    cd = country_daily_p2p(grid)
    nat2country = nationality_country_map(cd)
    parts = []
    for i, refit in enumerate(map(pd.Timestamp, BRIDGE_REFITS)):
        stop = pd.Timestamp(BRIDGE_REFITS[i + 1]) if i + 1 < len(BRIDGE_REFITS) else end
        origins = pd.date_range(refit + pd.Timedelta(days=1), stop, freq="7D")
        b = HotelRowBuilder(horizon=BRIDGE_HORIZON).fit_codes(intl[intl["date"] <= refit])
        m = HotelGBM(b.feature_names()).fit(b.build(intl, intl["date"].min(), refit, stride=7, max_target_date=refit))
        rows = b.build(intl, origins.min(), origins.max(), stride=1, max_target_date=end)
        rows = rows[rows["origin"].isin(origins)].reset_index(drop=True)
        rows = pd.concat([rows, m.predict(rows)], axis=1)
        parts.append(rows[["series", "origin", "date", "arrivals", "arrivals_hat"]])
    t = pd.concat(parts, ignore_index=True)
    return t.assign(**own_surprise(cd, t, nat2country, normal_p2p), country=t["series"].map(nat2country),
                    residual=t["arrivals"] - t["arrivals_hat"])


@artifact("bridge/model", "bridge coefficients: extra own-nationality hotel arrivals per extra own-country P2P passenger",
          depends_on=["bridge/table"])
def _bridge_model():
    from Old_Repo.bridge_src.model import OWN, FlightHotelBridge
    return FlightHotelBridge(columns=OWN).fit(load("bridge/table"))


@artifact("bridge/draws", f"bridge coefficients re-estimated {BRIDGE_DRAWS} times on resampled weeks (conversion ranges)",
          depends_on=["bridge/model", "bridge/table"])
def _bridge_draws():
    return load("bridge/model").bootstrap(load("bridge/table"), n_boot=BRIDGE_DRAWS)


@artifact("bridge/weekday", "weekday barcode: own-nationality check-ins per passenger from within-week timing, with "
          "bootstrap errors (independent of the bridge; hotel data to 31 Jul 2025)",
          depends_on=["data/flight_grid", "data/hotel_train"])
def _bridge_weekday():
    from Old_Repo.bridge_src.weekday import weekday_rates
    return weekday_rates(load("data/flight_grid"), load("data/hotel_train"))


@artifact("bridge/season", "seasonal multipliers of the conversion rate (weekday barcode by season, regions where it varies)",
          depends_on=["data/flight_grid", "data/hotel_train"])
def _bridge_season():
    from Old_Repo.bridge_src.weekday import seasonal_multipliers
    return seasonal_multipliers(load("data/flight_grid"), load("data/hotel_train"))


@artifact("bridge/rates", "conversion rates per nationality: bridge and weekday measurements combined by precision, "
          "80% range; plus the other-nationality assumption",
          depends_on=["bridge/model", "bridge/draws", "bridge/weekday", "data/hotel_train"])
def _bridge_rates():
    from Old_Repo.bridge_src.rates import combine, rate_table
    hotel = load("data/hotel_train")
    combined = combine(load("bridge/model"), load("bridge/draws"), load("bridge/weekday"))
    return rate_table(combined, sorted(hotel.loc[hotel["series"] != "DOMESTIC", "series"].unique()))


# =====================================================================
# Simulator inputs
# =====================================================================

@artifact("simulator/baseline_arrivals", "hotel arrivals and same-day guests forecast for the simulation period (no flights): "
          "HotelGBM per nationality, totals reconciled with the seasonal naive",
          depends_on=["hotel/full_international", "hotel/full_domestic", "data/hotel_train"])
def _baseline_arrivals():
    from Old_Repo.hotel_src.evaluate import forecast
    from Old_Repo.hotel_src.reconcile import reconcile
    hotel = load("data/hotel_train")
    start = hotel["date"].max() + pd.Timedelta(days=1)
    out = []
    for segment, grid in (("international", hotel[hotel["series"] != "DOMESTIC"]), ("domestic", hotel[hotel["series"] == "DOMESTIC"])):
        m = load(f"hotel/full_{segment}")
        out.append(forecast(m["model"], m["builder"], grid, start, SIMULATOR_HORIZON))
    f = pd.concat(out, ignore_index=True).rename(columns={"arrivals_hat": "arrivals", "same_day_hat": "same_day"})
    return reconcile(f[["series", "date", "arrivals", "same_day"]], hotel, start)


# =====================================================================
# Back-tests: forecasts made at past dates vs what happened
# =====================================================================

@artifact("backtest/hotel", "hotel forecasts from each month start Jan 2024 - Jan 2025 (models refitted twice) vs what "
          "happened: arrivals, guests, and guests from known arrivals", depends_on=["data/hotel_train"])
def _hotel_backtest():
    import numpy as np
    from Old_Repo.hotel_src.departure import EnsembleDepartureModel, HotelArrays
    from Old_Repo.hotel_src.evaluate import forecast
    from Old_Repo.hotel_src.reconcile import reconcile
    from Archive.simulator.engine import HotelEngine
    hotel = load("data/hotel_train")
    end = hotel["date"].max()
    refits = [pd.Timestamp(r) for r in HOTEL_BACKTEST_REFITS]
    parts = []
    for i, refit in enumerate(refits):
        until = refits[i + 1] if i + 1 < len(refits) else end
        origins = [o for o in HOTEL_BACKTEST_ORIGINS if refit < o <= until]
        full = {seg: _fit_hotel_full(_segment(hotel, seg), refit) for seg in ("international", "domestic")}
        departure = EnsembleDepartureModel(DEPARTURE_SEEDS).fit(HotelArrays(hotel), refit)
        for origin in origins:
            f = pd.concat([forecast(full[seg]["model"], full[seg]["builder"], _segment(hotel, seg), origin, SIMULATOR_HORIZON)
                           for seg in full], ignore_index=True)
            f = f[f["date"] <= end].rename(columns={"arrivals_hat": "arrivals", "same_day_hat": "same_day"})
            f = reconcile(f, hotel, origin)                       # totals reconciled with the seasonal naive, as in the simulator
            past, actual = hotel[hotel["date"] < origin], hotel[(hotel["date"] >= origin) & (hotel["date"] <= f["date"].max())]
            nothing_known = HotelEngine(departure, past, f[["series", "date", "arrivals", "same_day"]])
            arrivals_known = HotelEngine(departure, past, actual[["series", "date", "arrivals", "same_day"]])
            D, S = len(nothing_known.dates), len(nothing_known.series)
            parts.append(pd.DataFrame({
                "origin": origin, "series": np.tile(nothing_known.series, D), "date": np.repeat(nothing_known.dates, S),
                "arrivals_hat": nothing_known.arrivals.ravel(), "guests_hat": nothing_known.guests.ravel(),
                "guests_known_hat": arrivals_known.guests.ravel()}))
            print(f"           hotel back-test from {origin:%Y-%m-%d}: done", flush=True)
    t = pd.concat(parts, ignore_index=True)
    return t.merge(hotel[["series", "date", "arrivals", "guests", "observed"]], on=["series", "date"], how="left")


@artifact("backtest/flight", "flight model trained to 31 Dec 2024, a forecast every week Jan - Sep 2025, vs what flew",
          depends_on=["data/flight_grid"])
def _flight_backtest():
    from Old_Repo.flight_src.reporting import fit_flight_model, forecast_rows, keep_routes, select_routes
    grid = load("data/flight_grid")
    routes, _ = select_routes(grid, FLIGHT_VAL_TRAIN_END)
    model, processor, builder, data = fit_flight_model(keep_routes(grid, routes), FLIGHT_VAL_TRAIN_END, FLIGHT_TEST_HORIZON,
                                                       model_kwargs=dict(anchor=True))
    rows = forecast_rows(model, processor, builder, data, FLIGHT_VAL_TRAIN_END + pd.Timedelta(days=1), FLIGHT_VAL_END, FLIGHT_VAL_END)
    keep = ["origin", "route_id", "Departure Country Name", "airline_type", "date", "h", "week", "month",
            "p2p", "p2p_hat", "p2p_last_year", "p2p_naive_blend"]
    return rows[[c for c in keep if c in rows]].reset_index(drop=True)
