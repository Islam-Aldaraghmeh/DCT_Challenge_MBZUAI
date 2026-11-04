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

import Old_Repo.model_store as store
from Old_Repo.model_store import (BRIDGE_REFITS, DEPARTURE_SEEDS, FLIGHT_TEST_HORIZON, FLIGHT_TEST_TRAIN_END, FLIGHT_VAL_END,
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
HOTEL_SINGLE_ORIGINS = ["2024-02-01", "2024-05-01", "2024-08-01", "2024-11-01", "2025-02-01", "2025-05-01"]
EVALS = ["eval/flight_validation", "eval/flight_test", "eval/hotel_departure", "eval/hotel_single_origin", "eval/hotel_full",
         "eval/bridge_test", "eval/bridge_folds", "eval/route_events", "eval/guest_engine", "eval/uncertainty"]

_simulator = None


def simulator():
    global _simulator
    if _simulator is None:
        from Archive.simulator import Simulator
        _simulator = Simulator.load(verbose=False)
    return _simulator


def wape(pred, true):
    return 100 * np.abs(np.asarray(pred, float) - np.asarray(true, float)).sum() / np.asarray(true, float).sum()


# =====================================================================
# Evaluations (cached like models: Models/eval/*.joblib)
# =====================================================================

@artifact("eval/flight_validation", "backtest/flight scored: a forecast every week Jan - Sep 2025",
          depends_on=["backtest/flight"])
def _flight_validation():
    from Old_Repo.flight_src.reporting import accuracy_by_level, horizon_curve, weekly_error_band
    val = load("backtest/flight")
    curve, span = horizon_curve(val, FLIGHT_VAL_TRAIN_END, FLIGHT_TEST_HORIZON)
    curve.index = [f"{d}-{d + 29} days" for d in curve.index]
    return {"accuracy": accuracy_by_level(val), "by days ahead": curve.to_frame("route x day WMAPE %"),
            "weekly band": weekly_error_band(val), "routes": val["route_id"].nunique(), "origins": val["origin"].nunique(),
            "days ahead span": [str(d) for d in span]}


@artifact("eval/flight_test", "flight/p2p_test: one forecast made 1 Oct 2025 for every scheduled flight to 28 Feb 2026",
          depends_on=["flight/p2p_test", "data/flight_grid", "eval/flight_validation"])
def _flight_test():
    from Old_Repo.flight_src.reporting import (accuracy_by_level, confidence_summary, error_sources, export_table, forecast_rows,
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
    from Old_Repo.hotel_src.departure import EnsembleDepartureModel, HotelArrays, benchmark_rates, evaluate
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


@artifact("eval/hotel_single_origin", "departure-rate model the way the deliverable works: ONE 212-day forecast from each of 6 "
          "origins (model refitted before each) vs the team's benchmark", depends_on=["data/hotel_train"])
def _hotel_single_origin():
    from Old_Repo.hotel_src.departure import EnsembleDepartureModel, HotelArrays, benchmark_rates, evaluate_single
    arr = HotelArrays(load("data/hotel_train"))
    rows, monthly = {}, {}
    for origin in HOTEL_SINGLE_ORIGINS:
        o = arr.row(pd.Timestamp(origin))
        e = min(o + SIMULATOR_HORIZON - 2, len(arr.dates) - 1)            # 212 days, like the test window
        train_end = pd.Timestamp(origin) - pd.Timedelta(days=1)
        for name, m in (("departure-rate model", EnsembleDepartureModel(DEPARTURE_SEEDS).fit(arr, train_end)),
                        ("benchmark (month x weekday rate)", benchmark_rates(arr, train_end))):
            res, bias = evaluate_single(arr, o, e, m.rollout(arr, [o], e)["guests"][0])
            rows[(origin, name)], monthly[(origin, name)] = res, bias
        print(f"           forecast from {origin}: done", flush=True)
    table = pd.DataFrame(rows).T.rename_axis(["forecast from", "model"])
    return {"table": table, "mean": table.groupby(level="model").mean(), "monthly bias": pd.DataFrame(monthly)}


@artifact("eval/hotel_full", "hotel arrivals with nothing known, test window (Aug 2025 - Feb 2026): HotelGBM alone, the seasonal "
          "naive, and the reconciled forecast the simulator uses, vs the arrivals published in the test files",
          depends_on=["hotel/full_international", "hotel/full_domestic", "hotel/departure", "data/hotel_train", "data/hotel_test"])
def _hotel_full():
    from Old_Repo.hotel_src.evaluate import forecast
    from Old_Repo.hotel_src.reconcile import reconcile, seasonal_naive
    from Archive.simulator.engine import HotelEngine
    hotel, test = load("data/hotel_train"), load("data/hotel_test")
    start = hotel["date"].max() + pd.Timedelta(days=1)
    parts = []
    for segment in ("international", "domestic"):
        grid = hotel[(hotel["series"] == "DOMESTIC") == (segment == "domestic")]
        m = load(f"hotel/full_{segment}")
        parts.append(forecast(m["model"], m["builder"], grid, start, SIMULATOR_HORIZON))
    f = pd.concat(parts, ignore_index=True)
    f = f[f["date"] <= test["date"].max()]
    rec = reconcile(f, hotel, start, column="arrivals_hat")
    naive = seasonal_naive(hotel, start, sorted(f["date"].unique())).stack().rename("seasonal naive").reset_index()
    naive.columns = ["date", "series", "seasonal naive"]
    forecasts = ["HotelGBM", "seasonal naive", "reconciled (simulator)"]
    chk = (f[["series", "date", "arrivals_hat"]].rename(columns={"arrivals_hat": "HotelGBM"})
           .merge(rec[["series", "date", "arrivals_hat"]].rename(columns={"arrivals_hat": "reconciled (simulator)"}), on=["series", "date"])
           .merge(naive, on=["series", "date"])
           .merge(test.loc[test["observed"] == 1, ["series", "date", "arrivals"]], on=["series", "date"]))   # published cells only
    week = chk["date"].dt.to_period("W-SUN")
    full_weeks = week.map(chk.groupby(week)["date"].nunique()) == 7
    rows = {}
    for segment, sel in (("international", chk["series"] != "DOMESTIC"), ("domestic", chk["series"] == "DOMESTIC"),
                         ("all guests", chk["series"].notna())):
        for name in forecasts:
            c = chk[sel]
            total = lambda rule, keep: c[keep].groupby(c.loc[keep, "date"].dt.to_period(rule) if rule else c.loc[keep, "date"])[[name, "arrivals"]].sum()
            rows[(segment, name)] = {
                "nationality x day": wape(c[name], c["arrivals"]),
                "total x day": wape(*total(None, c.index == c.index).T.values),
                "total x week": wape(*total("W-SUN", full_weeks[sel].to_numpy()).T.values),
                "total x month": wape(*total("M", c.index == c.index).T.values),
                "bias %": 100 * (c[name].sum() / c["arrivals"].sum() - 1)}
    table = pd.DataFrame(rows).T.rename_axis(["segment", "forecast"])
    monthly = chk.groupby(chk["date"].dt.to_period("M").dt.start_time)[["arrivals"] + forecasts].sum().rename(columns={"arrivals": "actual"})
    monthly["reconciled vs actual %"] = 100 * (monthly["reconciled (simulator)"] / monthly["actual"] - 1)
    # the predictions file: reconciled arrivals; guests from the departure model on them (the simulator's baseline guests)
    future = rec.rename(columns={"arrivals_hat": "arrivals", "same_day_hat": "same_day"})[["series", "date", "arrivals", "same_day"]]
    engine = HotelEngine(load("hotel/departure"), hotel, future)
    D, S = len(engine.dates), len(engine.series)
    predictions = pd.DataFrame({"nationality": np.tile(engine.series, D), "date": np.repeat(engine.dates, S),
                                "arrivals": engine.arrivals.ravel(), "same_day_guests": engine.same_day.ravel(),
                                "departure_rate": engine.rate.ravel(), "departures": engine.departures.ravel(),
                                "guests": engine.guests.ravel()})
    return {"arrivals": table, "monthly": monthly, "predictions": predictions}


@artifact("eval/bridge_test", "hotel forecast alone vs + bridge with forecast P2P vs + bridge with actual P2P, test period",
          depends_on=["bridge/model", "flight/p2p_simulator", "simulator/baseline_arrivals", "hotel/departure", "data/hotel_test"])
def _bridge_test():
    from Archive.simulator.evaluation import bridge_scores, bridge_test_set, p2p_scores
    test = bridge_test_set(simulator())
    return {"scores": bridge_scores(test), "p2p": p2p_scores(test)}


@artifact("eval/bridge_folds", "total daily hotel error: no correction vs own-country bridge vs one network-wide rate, "
                               "leave-one-refit-out", depends_on=["bridge/table"])
def _bridge_folds():
    from scipy.optimize import lsq_linear
    from Old_Repo.bridge_src.model import OWN, FlightHotelBridge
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


@artifact("eval/route_events", "real route launches / exits at country level: the own-nationality hotel response vs the rate table, "
          "with the +-26-week placebo", depends_on=["data/flight_grid", "data/hotel_train", "data/hotel_test", "bridge/rates"])
def _route_events():
    from Old_Repo.bridge_src.events import country_events, frames, implied_rate, pooled_rate, shifted
    hotel = pd.concat([load("data/hotel_train"), load("data/hotel_test")], ignore_index=True)
    fr = frames(load("data/flight_grid"), hotel[hotel["observed"] == 1])
    ev, rates = country_events(fr), load("bridge/rates")
    return {"events": len(ev), "launches": int((ev["kind"] == "launch").sum()), "exits": int((ev["kind"] == "exit").sum()),
            "countries": ev["country"].nunique(), "measured": pooled_rate(ev),
            "rate table (same weights)": {l: implied_rate(ev, rates[l]) for l in ("low", "central", "high")},
            "bridge (same weights)": implied_rate(ev, rates["bridge"]), "weekday (same weights)": implied_rate(ev, rates["weekday"]),
            "by kind": {k: pooled_rate(ev[ev["kind"] == k]) for k in ("exit", "launch") if (ev["kind"] == k).sum() >= 5},
            "placebo": {k: pooled_rate(v)[0] for k, v in shifted(fr, ev).items() if len(v) >= 5}, "table": ev}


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
    from Archive.simulator import uncertainty as U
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
    from Old_Repo.hotel_src.departure import forecast_test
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
    hs, un = load("eval/hotel_single_origin"), load("eval/uncertainty")["table"]
    from Archive.simulator import assumptions as A
    conv, season = A.conversion_table(load("bridge/rates")), load("bridge/season")

    team = hd["table"].xs("team protocol (Dec 2024 - Apr 2025, a forecast every day)")
    single, single_b = hs["mean"].loc["departure-rate model"], hs["mean"].loc["benchmark (month x weekday rate)"]
    fa, fva = ft["accuracy"], fv["accuracy"]
    measured, lo, hi = re_["measured"]
    rt = re_["rate table (same weights)"]
    s = bt["scores"]
    hfa = hf["arrivals"]
    headlines = {
        "Flight P2P (flight/p2p_test)": f"all-routes weekly total {fa.at['all routes x week', 'model']:.1f}% "
                                        f"(same as last year {fa.at['all routes x week', 'same as last year']:.1f}%, recent + last year blend "
                                        f"{fa.at['all routes x week', 'recent + last year blend']:.1f}%), monthly "
                                        f"{fa.at['all routes x month', 'model']:.1f}%, route x day {fa.at['route x day', 'model']:.1f}%, "
                                        f"bias {fa.at['route x day', 'model bias %']:+.1f}% - one forecast from 1 Oct 2025",
        "Hotel guests from known arrivals (hotel/departure)": f"one 212-day forecast from each of {len(HOTEL_SINGLE_ORIGINS)} origins "
                                        f"(the deliverable's setting): {single['average of groups']:.1f}% per nationality (benchmark "
                                        f"{single_b['average of groups']:.1f}%), total guests {single['total guests WMAPE']:.1f}%, bias "
                                        f"{single['bias %']:+.1f}%; team protocol {team.at['departure-rate model', 'average of groups']:.1f}% "
                                        f"(team's best {TEAM_REFERENCE['team: CatBoost + LSTM average']:.2f}%)",
        "Hotel forecast with nothing known (hotel/full_* + seasonal naive)": f"all guests' arrivals, test period: monthly total "
                                        f"{hfa.at[('all guests', 'reconciled (simulator)'), 'total x month']:.1f}% (HotelGBM alone "
                                        f"{hfa.at[('all guests', 'HotelGBM'), 'total x month']:.1f}%, seasonal naive alone "
                                        f"{hfa.at[('all guests', 'seasonal naive'), 'total x month']:.1f}%), daily total "
                                        f"{hfa.at[('all guests', 'reconciled (simulator)'), 'total x day']:.1f}%; international monthly "
                                        f"{hfa.at[('international', 'reconciled (simulator)'), 'total x month']:.1f}%",
        "Flight -> hotel bridge (bridge/rates)": f"international monthly total {s.at['total per month', 'hotel only']:.1f}% -> "
                                        f"{s.at['total per month', '+ bridge (actual P2P)']:.1f}% with actual flights, "
                                        f"{s.at['total per month', '+ bridge (forecast P2P)']:.1f}% with forecast flights - test period",
        "Route changes (third check of the rates)": f"{re_['events']} real launches / exits at country level: {measured:.1f} hotel arrivals "
                                        f"per 100 passengers (90%: {lo:.1f} to {hi:.1f}); the rate table with the same weights "
                                        f"{rt['central']:.1f} ({rt['low']:.1f} - {rt['high']:.1f}); dates moved +-26 weeks: "
                                        + " / ".join(f"{v:.1f}" for v in re_["placebo"].values()),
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
        f"### Validation: trained to {FLIGHT_VAL_TRAIN_END:%d %b %Y}, a forecast every week (Wednesdays) to {FLIGHT_VAL_END:%d %b %Y} "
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
        f"### The deliverable's setting: one {SIMULATOR_HORIZON - 1}-day forecast per origin",
        "The test submission is a single forecast from 1 Aug 2025 rolled for 212 days. The same thing from "
        f"{len(HOTEL_SINGLE_ORIGINS)} past origins ({HOTEL_SINGLE_ORIGINS[0]} .. {HOTEL_SINGLE_ORIGINS[-1]}, the model refitted on the data "
        "before each; windows cut at the data's end), scored on published cells. Mean over the origins:", "",
        md_table(hs["mean"].rename_axis("model"), 2), "",
        "Per origin (departure-rate model):", "",
        md_table(hs["table"].xs("departure-rate model", level="model")[["average of groups", "macro all days", "total guests WMAPE", "bias %",
                                                                       "DOMESTIC WMAPE"]].rename_axis("forecast from"), 2), "",
        "The test period has no actual guests, so the submission itself cannot be scored here.", "",

        "## 3. Hotel forecast with nothing known - `hotel/full_international`, `hotel/full_domestic` + the seasonal naive",
        f"Arrivals, same-day guests and departure rate for every future day directly ({SIMULATOR_HORIZON} days), anchored on the same weekday "
        "recently and last year (HotelGBM). Its totals drift, so the simulator's baseline (`simulator/baseline_arrivals`) keeps its "
        "nationality mix but reconciles each segment's daily total with the seasonal naive (the same weekday last year x each series' "
        "recent year-on-year trend): the total becomes the average of the two (`hotel_src/reconcile.py`). Scored on the arrivals "
        "published in the test files (one forecast from 1 Aug 2025; weeks = complete Monday-Sunday weeks).", "",
        md_table(hfa.rename_axis(["segment", "forecast"])), "",
        md_table(hf["monthly"].rename_axis("month (all guests)"), 0), "",

        "## 4. Flight -> hotel link - `bridge/rates`",
        "Per nationality: extra own-nationality hotel arrivals per extra own-country P2P passenger, from two independent "
        "measurements combined (table below), checked a third way on real route launches and exits. *bridge* (`bridge/model`): the "
        f"hotel model's out-of-sample arrival errors vs the country's P2P surprise (same day + day before) at {len(BRIDGE_REFITS)} refits "
        f"({BRIDGE_REFITS[0]} - {BRIDGE_REFITS[-1]}). *weekday* (`bridge/weekday`): the nationality's within-week check-in shape vs the "
        "weekdays its flights land, which demand cannot fake.", "",
        "### Real test period (Aug 2025 - Feb 2026), international arrivals",
        "*forecast P2P*: the flight model's passengers, known in advance; *actual P2P*: the passengers that flew (the ceiling).", "",
        md_table(s.rename_axis("level"), 2), "",
        "Own-country P2P forecast vs the bridge's normal level (WMAPE % against actual P2P):", "",
        md_table(bt["p2p"].rename_axis("level"), 2), "",
        "### Held-out folds: does a correction predict the total daily hotel error? (mean absolute error, arrivals/day)", "",
        md_table(bf["table"].rename_axis("fold")), "",
        "### Conversion rates (own-nationality hotel arrivals per 100 extra own-country passengers)",
        "Two independent measurements combined by precision (`bridge/rates`): *bridge* = the hotel model's out-of-sample "
        f"error vs the country's P2P surprise ({store.BRIDGE_DRAWS} re-estimates on resampled weeks for its error); *weekday* = "
        "the nationality's within-week check-in shape vs the weekdays its flights land (week-block bootstrap for its error). "
        "low / high = an 80% range, widened where the two disagree (*methods agree* = False); *region median* = no own routes.", "",
        md_table(conv.sort_values("central", ascending=False)[["region", "source", "bridge", "weekday", "low", "central", "high",
                                                                "methods agree"]].rename_axis("nationality")), "",
        "### Seasonal multipliers of the rate (`bridge/season`)",
        "The weekday barcode by season, pooled over the regions where the rate measurably varies (Western Europe, Russia & CIS, "
        "Eastern Europe & Turkey, the Americas, Middle East & Africa); the Gulf, East Asia & Pacific and South Asia show no "
        "measurable variation and get 1. Normalised to a day-weighted mean of 1 over the year; 90% week-block bootstrap range.", "",
        md_table(season.rename_axis("season"), 2), "",
        "### Third check: real route launches / exits",
        f"{re_['events']} events ({re_['launches']} launches, {re_['exits']} exits, {re_['countries']} countries), merged by country within "
        "14 days: the own nationality's hotel arrivals 8 weeks after vs before (last year's seasonality removed) against the COUNTRY's net "
        "P2P change, each event weighted by the noise of its hotel series at ordinary dates. The rate table's prediction is pooled with the "
        "same weights. Placebo: every event date moved by +-26 weeks (flights and hotels move together at ordinary dates, so this is the "
        "co-movement floor, not zero).", "",
        md_table(pd.DataFrame({"hotel arrivals per 100 passengers": {
            "measured": measured, "measured, 5th percentile": lo, "measured, 95th percentile": hi,
            **{f"measured, {k}s only": v[0] for k, v in re_["by kind"].items()},
            "rate table, low": rt["low"], "rate table, central": rt["central"], "rate table, high": rt["high"],
            "bridge alone": re_["bridge (same weights)"], "weekday alone": re_["weekday (same weights)"],
            **{f"placebo, dates moved {k}": v for k, v in re_["placebo"].items()}}}).rename_axis("")), "",

        "## 5. Uncertainty bands",
        "Every forecast the simulator shows carries an 80% band, from back-tests: the same forecast made at past dates "
        "(hotels: from each month start Jan 2024 - Jan 2025, `backtest/hotel`; flights: every week Jan - Sep 2025, "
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
            "hotel_departure": records(hd["table"]), "hotel_single_origin": records(hs["table"]), "hotel_full": records(hfa),
            "bridge": {"test": records(s), "p2p": records(bt["p2p"]), "folds": records(bf["table"]),
                       "conversion": records(conv), "season": records(season),
                       "route_events": {k: v for k, v in re_.items() if k != "table"}},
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
