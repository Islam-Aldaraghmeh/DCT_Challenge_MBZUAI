"""
Build, evaluate and report every model of the project.

    python build_models.py                         build anything missing, evaluate, write outputs and the report
    python build_models.py --status                what is on disk (builds nothing)
    python build_models.py --rebuild hotel/departure flight/p2p_test
                                                   rebuild these (and everything built from them), then as above
    python build_models.py --rebuild-evals         re-run every evaluation (models stay cached)

Everything is cached in Models/ (see model_store.py) and built once. Outputs:

    Outputs/model_report.md     the performance of every model, always in the same order and format
    Outputs/model_report.json   the same numbers, machine-readable
    Outputs/hotel_test_predictions.csv, flight_test_predictions.csv, hotel_forecast_no_inputs.csv

Metric, unless stated: WMAPE % = 100 x sum |forecast - actual| / sum actual (lower is better).
"""
import argparse
import json
import sys
import time
import warnings
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

import model_store as store
from model_store import (BRIDGE_REFITS, DEPARTURE_SEEDS, FLIGHT_TEST_HORIZON, FLIGHT_TEST_TRAIN_END, FLIGHT_VAL_END,
                         FLIGHT_VAL_TRAIN_END, ROOT, SIMULATOR_HORIZON, artifact, load)

warnings.filterwarnings("ignore")
OUT = ROOT / "Outputs"
REPORT_MD, REPORT_JSON = OUT / "model_report.md", OUT / "model_report.json"

HOTEL_WINDOWS = {                                      # departure model: (trained to, first day, last day, forecasts)
    "team protocol (Dec 2024 - Apr 2025, a forecast every day)": ("2024-11-30", "2024-12-01", "2025-04-30", "every day"),
    "hold-out (Jul - Nov 2024, a forecast every day)": ("2024-06-30", "2024-07-01", "2024-11-30", "every day"),
    "hold-out (May - Jul 2025, a forecast every day)": ("2025-04-30", "2025-05-01", "2025-07-31", "every day"),
    "dress rehearsal (Aug 2024 - Mar 2025, the test's season and length, a forecast every day)":
        ("2024-07-31", "2024-08-01", "2025-03-31", "every day"),
}
TEAM_REFERENCE = {"team: CatBoost + LSTM average": 11.61, "team: CatBoost": 12.35, "team: LSTM": 12.26}   # team protocol
EVALS = ["eval/flight_validation", "eval/flight_test", "eval/hotel_departure", "eval/hotel_full", "eval/bridge_test",
         "eval/bridge_folds", "eval/route_events", "eval/guest_engine", "eval/uncertainty"]

_simulator = None


def simulator():
    global _simulator
    if _simulator is None:
        from simulator import Simulator
        _simulator = Simulator.load(verbose=False)
    return _simulator


def wape(pred, true):
    return 100 * np.abs(np.asarray(pred, float) - np.asarray(true, float)).sum() / np.asarray(true, float).sum()


# =====================================================================
# Evaluations (cached like models: Models/eval/*.joblib)
# =====================================================================

@artifact("eval/flight_validation", "backtest/flight scored: a forecast every Monday Jan - Sep 2025",
          depends_on=["backtest/flight"])
def _flight_validation():
    from flight_src.reporting import accuracy_by_level, horizon_curve, weekly_error_band
    val = load("backtest/flight")
    curve, span = horizon_curve(val, FLIGHT_VAL_TRAIN_END, FLIGHT_TEST_HORIZON)
    curve.index = [f"{d}-{d + 29} days" for d in curve.index]
    return {"accuracy": accuracy_by_level(val), "by days ahead": curve.to_frame("route x day WMAPE %"),
            "weekly band": weekly_error_band(val), "routes": val["route_id"].nunique(), "origins": val["origin"].nunique(),
            "days ahead span": [str(d) for d in span]}


@artifact("eval/flight_test", "flight/p2p_test: one forecast made 1 Oct 2025 for every scheduled flight to 28 Feb 2026",
          depends_on=["flight/p2p_test", "data/flight_grid", "eval/flight_validation"])
def _flight_test():
    from flight_src.reporting import (accuracy_by_level, confidence_summary, error_sources, export_table, forecast_rows,
                                      keep_routes)
    grid, p = load("data/flight_grid"), load("flight/p2p_test")
    start = FLIGHT_TEST_TRAIN_END + pd.Timedelta(days=1)
    data = p["processor"].transform(keep_routes(grid, p["routes"]))
    test = forecast_rows(p["model"], p["processor"], p["builder"], data, start, start, grid["Date"].max(), stride=1)
    lo, hi = load("eval/flight_validation")["weekly band"]
    wk = test.groupby("week").agg(actual=("p2p", "sum"), forecast=("p2p_hat", "sum"), days=("date", "nunique"))
    wk = wk[wk["days"] == 7]
    inside = ((wk["actual"] >= wk["forecast"] * (1 + lo)) & (wk["actual"] <= wk["forecast"] * (1 + hi))).mean()
    monthly = test.groupby("month")[["p2p", "p2p_hat", "p2p_last_year"]].sum().set_axis(["actual", "forecast", "same as last year"], axis=1)
    monthly["forecast vs actual %"] = 100 * (monthly["forecast"] / monthly["actual"] - 1)
    return {"accuracy": accuracy_by_level(test), "monthly": monthly, "error sources": error_sources(test),
            "confidence": confidence_summary(test), "weekly band coverage": float(inside), "full weeks": len(wk),
            "routes": test["route_id"].nunique(), "predictions": export_table(test)}


@artifact("eval/hotel_departure", "departure-rate model vs the team's benchmark, refitted for 4 validation windows",
          depends_on=["data/hotel_train"])
def _hotel_departure():
    from hotel_src.departure import EnsembleDepartureModel, HotelArrays, benchmark_rates, evaluate
    arr = HotelArrays(load("data/hotel_train"))
    rows = {}
    for window, (train_end, first, last, how) in HOTEL_WINDOWS.items():
        s, e = arr.row(first), arr.row(last)
        origins = np.arange(s, e + 1) if how == "every day" else np.array([s])
        models = {"departure-rate model": EnsembleDepartureModel(DEPARTURE_SEEDS).fit(arr, train_end),
                  "benchmark (month x weekday rate)": benchmark_rates(arr, train_end)}
        for name, m in models.items():
            rows[(window, name)] = evaluate(arr, origins, e, m.rollout(arr, origins, e)["guests"])
        print(f"           {window}: done", flush=True)
    return {"table": pd.DataFrame(rows).T}


@artifact("eval/hotel_full", "hotel forecast with nothing known vs the actual arrivals in the test files (Aug 2025 - Feb 2026)",
          depends_on=["hotel/full_international", "hotel/full_domestic", "data/hotel_train", "data/hotel_test"])
def _hotel_full():
    from hotel_src.evaluate import forecast
    hotel, test = load("data/hotel_train"), load("data/hotel_test")
    start = hotel["date"].max() + pd.Timedelta(days=1)
    parts = []
    for segment in ("international", "domestic"):
        grid = hotel[(hotel["series"] == "DOMESTIC") == (segment == "domestic")]
        m = load(f"hotel/full_{segment}")
        parts.append(forecast(m["model"], m["builder"], grid, start, SIMULATOR_HORIZON))
    f = pd.concat(parts, ignore_index=True)
    f = f[f["date"] <= test["date"].max()]
    chk = f.merge(test[["series", "date", "arrivals"]], on=["series", "date"], suffixes=("_hat", ""))
    rows = {}
    for segment, sel in (("international", chk["series"] != "DOMESTIC"), ("domestic", chk["series"] == "DOMESTIC"),
                         ("all guests", chk["series"].notna())):
        c = chk[sel]
        total = lambda rule: c.groupby(c["date"].dt.to_period(rule) if rule else c["date"])[["arrivals_hat", "arrivals"]].sum()
        rows[segment] = {"nationality x day": wape(c["arrivals_hat"], c["arrivals"]),
                         **{f"total x {k}": wape(*total(r).T.values) for k, r in (("day", None), ("week", "W-SUN"), ("month", "M"))},
                         "bias %": 100 * (c["arrivals_hat"].sum() / c["arrivals"].sum() - 1)}
    monthly = chk.groupby(chk["date"].dt.to_period("M").dt.start_time)[["arrivals", "arrivals_hat"]].sum().set_axis(["actual", "forecast"], axis=1)
    monthly["forecast vs actual %"] = 100 * (monthly["forecast"] / monthly["actual"] - 1)
    predictions = f.rename(columns={"series": "nationality", "arrivals_hat": "arrivals", "same_day_hat": "same_day_guests",
                                    "rate_hat": "departure_rate", "departures_hat": "departures", "guests_hat": "guests"})
    return {"arrivals": pd.DataFrame(rows).T, "monthly": monthly, "predictions": predictions}


@artifact("eval/bridge_test", "hotel forecast alone vs + bridge with forecast P2P vs + bridge with actual P2P, test period",
          depends_on=["bridge/model", "flight/p2p_simulator", "simulator/baseline_arrivals", "hotel/departure", "data/hotel_test"])
def _bridge_test():
    from simulator.evaluation import bridge_scores, bridge_test_set, p2p_scores
    test = bridge_test_set(simulator())
    return {"scores": bridge_scores(test), "p2p": p2p_scores(test)}


@artifact("eval/bridge_folds", "total daily hotel error: no correction vs own-country bridge vs one network-wide rate, "
                               "leave-one-refit-out", depends_on=["bridge/table"])
def _bridge_folds():
    from scipy.optimize import lsq_linear
    from bridge_src.model import OWN, FlightHotelBridge
    t = load("bridge/table")
    t = t[t["series"] != "DOMESTIC"].copy()
    t["fold"] = np.searchsorted(np.array([pd.Timestamp(r) for r in BRIDGE_REFITS[1:]], dtype="datetime64[ns]"),
                                t["origin"].values, side="right")
    g = t.groupby(["origin", "date"])
    d = pd.DataFrame({"residual": g["residual"].sum(), "s0": g["own_0"].sum(), "s1": g["own_1"].sum(), "fold": g["fold"].first()})
    single = lambda x: lsq_linear(x[["s0", "s1"]].to_numpy(float), x["residual"].to_numpy(float), bounds=(0, 1)).x
    mae = lambda e: float(np.abs(e).mean())
    rows = {}
    for f in sorted(d["fold"].unique()):
        tr, te, tt = d[d["fold"] != f], d[d["fold"] == f], t[t["fold"] == f]
        own = FlightHotelBridge(columns=OWN).fit(t[t["fold"] != f])
        own_pred = pd.Series(own.predict(tt), index=tt.index).groupby([tt["origin"], tt["date"]]).sum().reindex(te.index)
        a = single(tr)
        rows[f"held out: from {BRIDGE_REFITS[f]}"] = {
            "no correction": mae(te["residual"]), "own-country bridge, summed": mae(te["residual"] - own_pred),
            "one network-wide rate": mae(te["residual"] - te[["s0", "s1"]].to_numpy() @ a), "network rate per 100": 100 * a.sum()}
    table = pd.DataFrame(rows).T
    table.loc["mean"] = table.mean()
    return {"table": table, "network rate per 100": 100 * single(d).sum()}


@artifact("eval/route_events", "real route launches / exits: measured hotel response vs the simulator's conversion rates",
          depends_on=["data/flight_grid", "data/hotel_train", "bridge/model", "bridge/draws"])
def _route_events():
    from bridge_src.aggregate import region_of
    from bridge_src.events import measured_rate, route_events
    from simulator import assumptions as A
    hotel, grid = load("data/hotel_train"), load("data/flight_grid")
    intl = hotel[hotel["series"] != "DOMESTIC"]
    events = route_events(grid, intl)
    measured, lo, hi = measured_rate(events)
    conv, season = A.conversion_table(hotel, load("bridge/model"), load("bridge/draws")), A.seasonal_table(hotel, grid)
    factor = np.array([season.at[d.month, r] if r in season.columns else 1.0 for d, r in zip(events["date"], events["country"].map(region_of))])
    w = events["p2p_change"].abs()
    implied = {l: float(np.average(conv.loc[events["nationality"], l].to_numpy() * factor, weights=w)) for l in ("low", "central", "high")}
    return {"events": len(events), "launches": int((events["kind"] == "launch").sum()), "exits": int((events["kind"] == "exit").sum()),
            "countries": events["country"].nunique(), "measured": (measured, lo, hi), "simulator": implied}


@artifact("eval/guest_engine", "simulator guests: fixed departure rates vs re-running the departure model, 4 test changes",
          depends_on=["hotel/departure", "simulator/baseline_arrivals"])
def _guest_engine():
    e = simulator().engine
    rows = {}
    for nat, per_day in (("UNITED KINGDOM", 100), ("SAUDI ARABIA", -300), ("CHINA", 400), ("INDIA", 50)):
        j = e.series.index(nat)
        extra = np.zeros_like(e.arrivals)
        extra[:, j] = per_day
        full = e.run(e.arrivals + extra)[0][:, j].sum() - e.guests[:, j].sum()
        fast = e.roll(e.arrivals + extra)[:, j].sum() - e.guests[:, j].sum()
        rows[f"{nat.title()} {per_day:+d} arrivals/day"] = {"guest nights, model re-run": full, "guest nights, fixed rates": fast,
                                                             "difference %": 100 * (fast / full - 1)}
    return {"table": pd.DataFrame(rows).T}


def _coverage(forecast, actual, freq, table, start):
    """Share of full test periods whose actual landed inside the 80% band, and the band's average width."""
    from simulator import uncertainty as U
    dates = forecast.index
    period = U.period_start(dates, freq)
    f, a = forecast.groupby(period).sum(), actual.reindex(dates).groupby(period).sum()
    days = pd.Series(1, index=dates).groupby(period).sum()
    full = days == (7 if freq == "w" else pd.DatetimeIndex(days.index).days_in_month)
    f, a = f[full].rename("forecast"), a[full]
    lo, hi = U.apply_band(f, start, table)
    return {"periods": int(full.sum()), "inside band %": 100 * float(((a >= lo) & (a <= hi)).mean()),
            "band ± %": 100 * float(((hi - lo) / (2 * f)).mean())}


@artifact("eval/uncertainty", "80% bands from the back-tests, checked on the real test period: how often the actual fell inside",
          depends_on=["backtest/hotel", "backtest/flight", "simulator/baseline_arrivals", "flight/p2p_simulator", "data/hotel_test"])
def _uncertainty():
    sim, test = simulator(), load("data/hotel_test")
    dates = sim.engine.dates
    actual = test.pivot_table(index="date", columns="series", values="arrivals").reindex(index=dates, columns=sim.series).fillna(0)
    rows = {}
    for name, who in (("hotel arrivals, all guests", sim.series), ("hotel arrivals, international", sim.nationalities()),
                      ("hotel arrivals, domestic", ["DOMESTIC"]), ("hotel arrivals, Western Europe", sim._who(None, "Western Europe")),
                      ("hotel arrivals, South Asia", sim._who(None, "South Asia"))):
        fc = pd.Series(sim.engine.arrivals[:, [sim.series.index(x) for x in who]].sum(axis=1), index=dates)
        for freq in ("w", "m"):
            rows[(name, {"w": "week", "m": "month"}[freq])] = _coverage(fc, actual[who].sum(axis=1), freq,
                                                                        sim.hotel_band("arrivals", freq, who), sim.start)
    cd = sim.country_p2p("actual")
    for name, region in (("flight P2P, all routes", None), ("flight P2P, Western Europe", "Western Europe"),
                         ("flight P2P, South Asia", "South Asia")):
        fc = sim.p2p("d", region=region)["flight forecast"].dropna()
        cols = [c for c in cd.columns if region is None or sim.region_of(c) == region]
        for freq in ("w", "m"):
            rows[(name, {"w": "week", "m": "month"}[freq])] = _coverage(fc, cd[cols].sum(axis=1), freq,
                                                                        sim.flight_band(freq, region=region), sim.start)
    table = pd.DataFrame(rows).T
    table["periods"] = table["periods"].astype(int)
    return {"table": table}


# =====================================================================
# Deliverables
# =====================================================================

def write_outputs():
    """The test-period predictions, rewritten only when the model behind them is newer."""
    from hotel_src.departure import forecast_test
    OUT.mkdir(exist_ok=True)
    outputs = {
        "hotel_test_predictions.csv": ("hotel/departure", lambda: forecast_test(load("hotel/departure"), load("data/hotel_train"), load("data/hotel_test"))),
        "flight_test_predictions.csv": ("eval/flight_test", lambda: load("eval/flight_test")["predictions"]),
        "hotel_forecast_no_inputs.csv": ("eval/hotel_full", lambda: load("eval/hotel_full")["predictions"]),
    }
    for file, (source, make) in outputs.items():
        target = OUT / file
        if target.exists() and target.stat().st_mtime >= store.path(source).stat().st_mtime:
            continue
        make().to_csv(target, index=False)
        print(f"[written]  Outputs/{file}", flush=True)


# =====================================================================
# Report
# =====================================================================

def md_table(df, digits=1):
    """A DataFrame as a Markdown table (index included)."""
    df = df.copy()
    fmt = lambda v: "" if v is None or (isinstance(v, float) and np.isnan(v)) else \
        f"{v:,.{digits}f}" if isinstance(v, (float, np.floating)) else \
        f"{v:%Y-%m-%d}" if isinstance(v, pd.Timestamp) else str(v)
    names = [n for n in df.index.names if n] if isinstance(df.index, pd.MultiIndex) else [df.index.name or ""]
    head = [" / ".join(names)] + [str(c) for c in df.columns]
    cell = lambda v: fmt(v).replace("|", "\\|")                       # a | inside a cell would break the table
    align = ["---:" if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c]) else "---" for c in df.columns]
    lines = ["| " + " | ".join(head) + " |", "|" + "|".join(["---"] + align) + "|"]
    for idx, row in df.iterrows():
        lines.append("| " + " | ".join([cell(idx) if not isinstance(idx, tuple) else " / ".join(map(str, idx))] + [cell(v) for v in row]) + " |")
    return "\n".join(lines)


def build_report():
    hotel, grid = load("data/hotel_train"), load("data/flight_grid")
    test = load("data/hotel_test")
    fv, ft, hd, hf = (load(n) for n in ("eval/flight_validation", "eval/flight_test", "eval/hotel_departure", "eval/hotel_full"))
    bt, bf, re_, ge = (load(n) for n in ("eval/bridge_test", "eval/bridge_folds", "eval/route_events", "eval/guest_engine"))
    un = load("eval/uncertainty")["table"]
    from simulator import assumptions as A
    conv = A.conversion_table(hotel, load("bridge/model"), load("bridge/draws"))

    team = hd["table"].xs("team protocol (Dec 2024 - Apr 2025, a forecast every day)")
    rehearsal = hd["table"].xs("dress rehearsal (Aug 2024 - Mar 2025, the test's season and length, a forecast every day)")
    fa, fva = ft["accuracy"], fv["accuracy"]
    measured, lo, hi = re_["measured"]
    s = bt["scores"]
    headlines = {
        "Flight P2P (flight/p2p_test)": f"all-routes weekly total {fa.at['all routes x week', 'model']:.1f}% "
                                        f"(same as last year {fa.at['all routes x week', 'same as last year']:.1f}%), monthly "
                                        f"{fa.at['all routes x month', 'model']:.1f}%, route x day {fa.at['route x day', 'model']:.1f}%, "
                                        f"bias {fa.at['route x day', 'model bias %']:+.1f}% - one forecast from 1 Oct 2025",
        "Hotel guests from known arrivals (hotel/departure)": f"{team.at['departure-rate model', 'average of groups']:.1f}% per nationality "
                                        f"(benchmark {team.at['benchmark (month x weekday rate)', 'average of groups']:.1f}%, team's best "
                                        f"{TEAM_REFERENCE['team: CatBoost + LSTM average']:.2f}%); Aug 2024 - Mar 2025: total guests "
                                        f"{rehearsal.at['departure-rate model', 'total guests WMAPE']:.1f}%, bias "
                                        f"{rehearsal.at['departure-rate model', 'bias %']:+.1f}%",
        "Hotel forecast with nothing known (hotel/full_*)": f"all guests' arrivals: monthly total {hf['arrivals'].at['all guests', 'total x month']:.1f}%, "
                                        f"daily total {hf['arrivals'].at['all guests', 'total x day']:.1f}%; international monthly "
                                        f"{hf['arrivals'].at['international', 'total x month']:.1f}% - test period",
        "Flight -> hotel bridge (bridge/model)": f"international monthly total {s.at['total per month', 'hotel only']:.1f}% -> "
                                        f"{s.at['total per month', '+ bridge (actual P2P)']:.1f}% with actual flights, "
                                        f"{s.at['total per month', '+ bridge (forecast P2P)']:.1f}% with forecast flights - test period",
        "Route changes (simulator rates)": f"measured on {re_['events']} real launches / exits: {measured:+.1f} per 100 passengers "
                                        f"(90%: {lo:+.1f} to {hi:+.1f}); simulator {re_['simulator']['central']:.1f} "
                                        f"({re_['simulator']['low']:.1f} - {re_['simulator']['high']:.1f})",
        "80% uncertainty bands": f"on the test period the actual landed inside the band in "
                                 f"{un.loc[[i for i in un.index if i[0].startswith('hotel')], 'inside band %'].mean():.0f}% of hotel-arrival "
                                 f"periods and {un.loc[[i for i in un.index if i[0].startswith('flight')], 'inside band %'].mean():.0f}% "
                                 f"of flight periods (weeks and months; 80% expected)",
        "One network-wide rate": f"{bf['network rate per 100']:.1f} hotel arrivals per 100 extra passengers; held-out error "
                                 f"{bf['table'].at['mean', 'one network-wide rate']:.0f} vs own-country "
                                 f"{bf['table'].at['mean', 'own-country bridge, summed']:.0f} vs none {bf['table'].at['mean', 'no correction']:.0f}",
    }

    st = store.status()
    inventory = st[["description", "on disk", "size MB", "built"]]
    data_lines = [
        f"* Flights: {grid['Date'].min():%d %b %Y} - {grid['Date'].max():%d %b %Y}, "
        f"{(grid['Departure Country Name'] + grid['Departure City'] + grid['Airline Name']).nunique()} routes, "
        f"{grid['Departure Country Name'].nunique()} countries, daily",
        f"* Hotels, train: {hotel['date'].min():%d %b %Y} - {hotel['date'].max():%d %b %Y}, "
        f"{hotel.loc[hotel['series'] != 'DOMESTIC', 'series'].nunique()} nationalities + DOMESTIC",
        f"* Hotels, test: {test['date'].min():%d %b %Y} - {test['date'].max():%d %b %Y} (arrivals and same-day guests; no guests)",
    ]
    lo_band, hi_band = fv["weekly band"]
    md = [
        "# Model report",
        f"Generated {datetime.now():%Y-%m-%d %H:%M} by `python build_models.py`. Every number below comes from the cached models "
        "and evaluations in `Models/`; rebuild with `--rebuild <artifact>`.",
        "",
        "**Metric**, unless stated: WMAPE % (weighted mean absolute percentage error) = 100 x sum |forecast - actual| / sum actual - "
        "the total miss as a share of the total actual; each miss counts in proportion to its volume. Lower is better. "
        "*Total* = summed over all routes / nationalities before scoring; *nationality x day* = scored per cell; "
        "*macro WMAPE* = WMAPE per nationality, then averaged. Bias %: + = over-forecast. "
        "Mix error % = share of guests put on the wrong nationality.",
        "",
        "## Headline numbers", "",
        md_table(pd.DataFrame({"result": headlines}).rename_axis("model")), "",
        "## Data", "", *data_lines, "",
        "## Inventory", "",
        md_table(inventory), "",

        "## 1. Flight P2P model - `flight/p2p_test`",
        f"P2P passengers per route and day = seats x load factor x P2P share; gradient-boosted trees, each predicting the change from the "
        f"route's last 28 days. Regular routes only ({ft['routes']} routes). Trained to {FLIGHT_TEST_TRAIN_END:%d %b %Y}; horizon "
        f"{FLIGHT_TEST_HORIZON} days. The simulator uses `flight/p2p_simulator`: the same model on all routes, trained to the hotel data's end.",
        "",
        f"### Validation: trained to {FLIGHT_VAL_TRAIN_END:%d %b %Y}, a forecast every Monday to {FLIGHT_VAL_END:%d %b %Y} "
        f"({fv['origins']} forecasts, {fv['routes']} routes)", "",
        md_table(fva.rename_axis("level")), "",
        f"By days ahead (same target dates {fv['days ahead span'][0]} - {fv['days ahead span'][1]}):", "",
        md_table(fv["by days ahead"].rename_axis("days ahead")), "",
        f"80% of validation weeks: the all-routes weekly total landed between {100 * lo_band:+.1f}% and {100 * hi_band:+.1f}% of the forecast.",
        "",
        f"### Test: one forecast made {FLIGHT_TEST_TRAIN_END + pd.Timedelta(days=1):%d %b %Y} to {grid['Date'].max():%d %b %Y}", "",
        md_table(fa.rename_axis("level")), "",
        md_table(ft["monthly"].rename_axis("month"), 0), "",
        f"Validation 80% band coverage on the test: actual weekly total inside the band in {100 * ft['weekly band coverage']:.0f}% "
        f"of {ft['full weeks']} full weeks.", "",
        "Where the error comes from:", "", md_table(ft["error sources"].rename(columns=lambda c: c.replace("WAPE", "WMAPE")).rename_axis("airline type")), "",
        md_table(ft["confidence"].rename(columns=lambda c: c.replace("WAPE", "WMAPE")).rename_axis("forecast flag")), "",

        "## 2. Hotel guests from known arrivals - `hotel/departure`",
        f"Guests in house rolled forward day by day: departures = guests carried over x departure rate; the rate from gradient-boosted "
        f"trees (average of seeds {DEPARTURE_SEEDS}, squared error). Used for the hotel test submission and by the simulator. "
        "Each window refits the model on data before it. Columns: macro WMAPE (per nationality, then averaged) by days ahead; "
        "*average of groups* is the team's protocol metric; total guests WMAPE = level error; mix error = share of guests on the wrong nationality.",
        "",
        md_table(hd["table"].rename_axis(["window", "model"]), 2), "",
        "Team's results on the team protocol (average of groups): " + ", ".join(f"{k} {v:.2f}%" for k, v in TEAM_REFERENCE.items()) + ".",
        "",
        "The test period has no actual guests, so the submission itself cannot be scored here.", "",

        "## 3. Hotel forecast with nothing known - `hotel/full_international`, `hotel/full_domestic`",
        f"Arrivals, same-day guests and departure rate for every future day directly ({SIMULATOR_HORIZON} days), anchored on the same weekday "
        "recently and last year. The simulator's baseline (`simulator/baseline_arrivals`). Scored on arrivals in the test files (one "
        "forecast from 1 Aug 2025).", "",
        md_table(hf["arrivals"].rename_axis("arrivals")), "",
        md_table(hf["monthly"].rename_axis("month (all guests)"), 0), "",

        "## 4. Flight -> hotel bridge - `bridge/model`",
        "Per nationality: extra hotel arrivals per extra own-country P2P passenger above normal (same day + day before), fitted on the "
        f"hotel model's out-of-sample errors at {len(BRIDGE_REFITS)} refits ({BRIDGE_REFITS[0]} - {BRIDGE_REFITS[-1]}).", "",
        "### Real test period (Aug 2025 - Feb 2026), international arrivals",
        "*forecast P2P*: the flight model's passengers, known in advance; *actual P2P*: the passengers that flew (the ceiling).", "",
        md_table(s.rename_axis("level"), 2), "",
        "Own-country P2P forecast vs the bridge's normal level (WMAPE % against actual P2P):", "",
        md_table(bt["p2p"].rename_axis("level"), 2), "",
        "### Held-out folds: does a correction predict the total daily hotel error? (mean absolute error, arrivals/day)", "",
        md_table(bf["table"].rename_axis("fold")), "",
        "### Conversion rates (hotel arrivals per 100 extra own-country passengers)",
        "central = bridge estimate; low / high = 10th / 90th percentile of "
        f"{store.BRIDGE_DRAWS} re-estimates on resampled weeks; *region median* = no own routes in the history.", "",
        md_table(conv.sort_values("central", ascending=False)[["region", "source", "low", "central", "high"]].rename_axis("nationality")), "",
        "### Real route launches / exits",
        f"{re_['events']} events ({re_['launches']} launches, {re_['exits']} exits, {re_['countries']} countries): change in the "
        "nationality's hotel arrivals, 8 weeks after vs before, last year's seasonality removed.", "",
        md_table(pd.DataFrame({"hotel arrivals per 100 route passengers": {
            "measured": measured, "measured, 5th percentile": lo, "measured, 95th percentile": hi,
            "simulator, low": re_["simulator"]["low"], "simulator, central": re_["simulator"]["central"],
            "simulator, high": re_["simulator"]["high"]}}).rename_axis("")), "",

        "## 5. Uncertainty bands",
        "Every forecast the simulator shows carries an 80% band, from back-tests: the same forecast made at past dates "
        "(hotels: from each month start Jan 2024 - Jan 2025, `backtest/hotel`; flights: every Monday Jan - Sep 2025, "
        "`backtest/flight`) and compared with what happened. Band = forecast +/- X%, X = the miss |actual / forecast - 1| "
        "that 80% of past forecasts stayed within, for the same selection, period length and distance ahead "
        "(0-30, 31-91, 92+ days): *in 80% of past forecasts the miss was within +/- X%.* Checked on the real test "
        "period (Aug 2025 - Feb 2026): about 80% inside means the band is honest; much less means too narrow.", "",
        md_table(un.rename_axis(["forecast", "period"])), "",
        "Hotel guests have no actuals in the test period; their bands come from the same back-test (`guests` columns).",
        "Scenario results carry the conversion-rate range instead (section 4).", "",
        "## 6. Simulator guest engine",
        "Scenario guests use the departure model's baseline rates held fixed (fast, linear); check against re-running the model:", "",
        md_table(ge["table"].rename_axis("change"), 1), "",
        "## Not covered",
        "* Scenario ranges cover the conversion rate only (not flight-forecast error); see the simulator notebook.",
    ]
    REPORT_MD.write_text("\n".join(md) + "\n")

    def records(x):
        if isinstance(x, pd.DataFrame):
            x = x.copy()
            x.index = [" / ".join(map(str, i)) if isinstance(i, tuple) else str(i) for i in x.index]
            return json.loads(x.to_json(orient="index", date_format="iso"))
        return x
    data = {"generated": datetime.now().isoformat(timespec="seconds"), "headlines": headlines,
            "inventory": records(inventory),
            "flight": {"validation": records(fva), "validation by days ahead": records(fv["by days ahead"]),
                       "validation weekly band": fv["weekly band"], "test": records(fa), "test monthly": records(ft["monthly"]),
                       "test weekly band coverage": ft["weekly band coverage"]},
            "hotel_departure": records(hd["table"]), "hotel_full": records(hf["arrivals"]),
            "bridge": {"test": records(s), "p2p": records(bt["p2p"]), "folds": records(bf["table"]),
                       "conversion": records(conv), "route_events": {k: v for k, v in re_.items()}},
            "guest_engine": records(ge["table"]), "uncertainty": records(un)}
    REPORT_JSON.write_text(json.dumps(data, indent=2, default=str))
    return headlines


# =====================================================================
# Main
# =====================================================================

def main():
    p = argparse.ArgumentParser(description="Build, evaluate and report every model of the project.")
    p.add_argument("--status", action="store_true", help="show what is on disk and exit (builds nothing)")
    p.add_argument("--rebuild", nargs="+", default=[], metavar="ARTIFACT", help="rebuild these and everything built from them")
    p.add_argument("--rebuild-evals", action="store_true", help="re-run every evaluation")
    args = p.parse_args()
    pd.set_option("display.width", 200)

    if args.status:
        print(store.status()[["on disk", "size MB", "built", "description"]].to_string())
        return
    unknown = [a for a in args.rebuild if a not in store.REGISTRY]
    if unknown:
        sys.exit(f"Unknown artifact(s) {unknown}. Known: {sorted(store.REGISTRY)}")
    gone = store.discard(args.rebuild + (EVALS if args.rebuild_evals else []))
    if gone:
        print("rebuilding:", ", ".join(gone))

    start = time.time()
    for name in store.REGISTRY:            # models first, then evaluations (registered in this file)
        load(name)
    write_outputs()
    headlines = build_report()
    print(f"\nAll {len(store.REGISTRY)} artifacts in place ({time.time() - start:.0f} s). Report: {REPORT_MD.relative_to(ROOT)}\n")
    for model, line in headlines.items():
        print(f"  {model}\n    {line}")


if __name__ == "__main__":
    main()
