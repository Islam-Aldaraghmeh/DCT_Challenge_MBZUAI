"""
HTTP API for the frontend.

Every endpoint of the frontend's existing contract (FRONTEND_CONTRACT.md sections 5.1 - 5.7: same paths, same
JSON shapes, same invariants), now filled from the trained models, plus what the frontend was missing:
scenarios (POST /api/scenario), regions, P2P and hotel totals per period, uncertainty bands, assumptions,
model performance and a readiness check. The contract for the frontend is api/CONTRACT.md.

    uvicorn api.app:app --port 8000          (run from the folder that holds model_store.py)

The models load once, in the background, at start-up (about 40 s); calls made before that wait for it.
If a folder static/ with index.html sits next to model_store.py, it is served at / (the frontend page).
"""
import json
import threading
import time
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Literal

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import model_store as store
from simulator.uncertainty import AHEAD, apply_band, period_start

AXIS_START = pd.Timestamp("2025-07-01")         # the frontend's first day: recorded July, then the forecast
WINDOW_OPTIONS = [
    {"label": "1 day", "step_days": 1, "days_before": 3, "days_after": 4},
    {"label": "1 week", "step_days": 7, "days_before": 3, "days_after": 6},
    {"label": "30 days", "step_days": 30, "days_before": 7, "days_after": 29},
    {"label": "90 days", "step_days": 90, "days_before": 14, "days_after": 89},
    {"label": "Season", "step_days": None, "days_before": None, "days_after": None},
]
PREDICTED_VARIABLES = ["new_arrivals", "same_day_rate", "departure_rate"]
DAY_METRICS = ["departures", "total_seats", "total_pax", "total_transfer", "total_transit", "total_p2p", "p2p_low", "p2p_high"]
OUTCOMES = ["Load Factor", "Total P2P", "Total PAX", "Total PAX Excluding Infant", "Total Transfer", "Total Transit",
            "Business Class P2P Count", "Economy Class P2P Count", "First Class P2P Count", "Transfer Business Class Count",
            "Transfer Economy Class Count", "Transfer First Class Count", "Transit Business Class Count",
            "Transit Economy Class Count", "Transit First Count"]       # not known in advance: blank on forecast days
FREQS = {"day": "d", "week": "w", "month": "m"}


# =====================================================================
# Helpers
# =====================================================================

def iso(d):
    return f"{pd.Timestamp(d):%Y-%m-%d}"


def num(values, digits=3):
    """Floats for JSON: NaN / inf -> null."""
    out = [None if v is None or not np.isfinite(v) else round(float(v), digits) for v in np.asarray(values, float).ravel()]
    return out


def frontend_id(route_id):
    """'Country | City | Airline' (model) -> 'Country|City|Airline' (frontend)."""
    return route_id.replace(" | ", "|")


def bad_request(message):
    raise HTTPException(status_code=400, detail=message)


# =====================================================================
# Everything the endpoints serve, built once
# =====================================================================

class Backend:

    def __init__(self):
        from simulator import Simulator
        from simulator.network import route_forecast
        from flight_src.reporting import route_ids
        self.sim = sim = Simulator.load(verbose=False)
        self.today, self.end = sim.start, sim.end
        self.dates = pd.date_range(AXIS_START, self.end)
        self.iso = [iso(d) for d in self.dates]
        self.recorded = self.dates < self.today
        self.nationalities = sorted(sim.nationalities())
        self.route_forecast = route_forecast

        # ---- flights: the raw file on the axis, one row per route and day
        raw = store.load("data/flight_raw")
        raw = raw[(raw["Date"] >= AXIS_START) & (raw["Date"] <= self.end) & (raw["Total Seats"] > 0)].copy()
        raw["route"] = raw["Departure Country Name"] + "|" + raw["Departure City"] + "|" + raw["Airline Name"]
        raw["model_route"] = route_ids(raw)
        raw["departures"] = np.maximum(1, np.round(raw["Average Weekly Frequency"] * raw["Date"].dt.days_in_month / 7))
        self.raw = raw.sort_values(["Departure Country Name", "Departure City", "Airline Name", "Date"])
        day = (raw.groupby(["route", "model_route", "Departure Country Name", "Departure City", "Airline Name", "Date"])
               [["departures", "Total Seats", "Total PAX", "Total Transfer", "Total Transit", "Total P2P"]].sum().reset_index())

        # forecast days: the schedule from the file, passengers from the flight model (seats x load factor x P2P share)
        model, processor, builder = sim._flight
        grid = sim.flight_grid[route_ids(sim.flight_grid).isin(set(day["model_route"]))]
        rows = builder.build(processor.transform(grid), processor, self.today, self.today, stride=1)
        p = model.predict(rows)
        fc = pd.DataFrame({"model_route": rows["route_id"].to_numpy(), "Date": pd.to_datetime(rows["date"]).to_numpy(),
                           "lf": np.clip(p["lf_hat"].to_numpy(), 0.01, None), "share": np.clip(p["share_hat"].to_numpy(), 0, 1)})
        day = day.merge(fc, on=["model_route", "Date"], how="left")
        recent = day[day["Date"] < self.today].groupby("model_route")
        fallback_lf = (recent["Total PAX"].sum() / recent["Total Seats"].sum()).clip(0.01, None)
        fallback_share = (recent["Total P2P"].sum() / recent["Total PAX"].sum()).clip(0, 1)
        day["lf"] = day["lf"].fillna(day["model_route"].map(fallback_lf)).fillna(0.8)
        day["share"] = day["share"].fillna(day["model_route"].map(fallback_share)).fillna(0.5)
        future = day["Date"] >= self.today
        day.loc[future, "Total PAX"] = day.loc[future, "Total Seats"] * day.loc[future, "lf"]
        day.loc[future, "Total P2P"] = day.loc[future, "Total PAX"] * day.loc[future, "share"]
        day.loc[future, "Total Transfer"] = day.loc[future, "Total PAX"] - day.loc[future, "Total P2P"]
        day.loc[future, "Total Transit"] = 0.0
        day["p2p_low"], day["p2p_high"] = day["Total P2P"], day["Total P2P"]     # recorded days: no band
        for route, idx in day[future].groupby("model_route").groups.items():
            band = sim.flight_band("d", route=route)                              # this route's daily 80% band
            ahead = (day.loc[idx, "Date"] - self.today).dt.days.to_numpy()
            b = AHEAD[np.searchsorted(AHEAD, ahead, side="right") - 1]
            day.loc[idx, "p2p_low"] = day.loc[idx, "Total P2P"].to_numpy() * (1 + band.loc[b, "low"].to_numpy())
            day.loc[idx, "p2p_high"] = day.loc[idx, "Total P2P"].to_numpy() * (1 + band.loc[b, "high"].to_numpy())
        self.route_days = day
        self._hotel = {}

    # ---- hotels -------------------------------------------------------

    def who(self, view):
        sim = self.sim
        if view == "ALL":
            return list(sim.series)
        if view == "INTERNATIONAL":
            return sim.nationalities()
        if view in sim.series:
            return [view]
        raise HTTPException(status_code=404, detail=f"Unknown view '{view}'. Use ALL, INTERNATIONAL, DOMESTIC or a nationality from 'views'.")

    def hotel_days(self, view):
        """Daily guest equation terms for a view on the axis (recorded July, then the model), with bands."""
        if view not in self._hotel:
            self._hotel[view] = self._hotel_days(view)
        return self._hotel[view]

    def _hotel_days(self, view):
        sim, who = self.sim, self.who(view)
        h = sim.hotel[sim.hotel["series"].isin(who) & (sim.hotel["date"] >= AXIS_START - pd.Timedelta(days=1))]
        rec = h.groupby("date")[["guests", "arrivals", "same_day"]].sum()
        missing = h.groupby("date")["observed"].min() == 0 if len(who) == 1 else pd.Series(False, index=rec.index)
        cols = [sim.series.index(s) for s in who]
        e = sim.engine
        fc = pd.DataFrame({"guests": e.guests[:, cols].sum(1), "arrivals": e.arrivals[:, cols].sum(1),
                           "same_day": e.same_day[:, cols].sum(1), "model_departures": e.departures[:, cols].sum(1)}, index=e.dates)
        t = pd.concat([rec, fc])
        t["guests_yesterday"], t["same_day_yesterday"] = t["guests"].shift(), t["same_day"].shift()
        implied = t["guests_yesterday"] - t["same_day_yesterday"] + t["arrivals"] - t["guests"]
        t["departures"] = t["model_departures"].where(t.index >= self.today, implied)
        base = t["guests_yesterday"] - t["same_day_yesterday"]
        t["departure_rate"] = np.where(base > 0, t["departures"] / base.where(base > 0, 1), 0.0)
        t["same_day_rate"] = np.where(t["arrivals"] > 0, t["same_day"] / t["arrivals"].where(t["arrivals"] > 0, 1), 0.0)
        t = t.loc[self.dates]
        t["guests_low"], t["guests_high"] = self._band(t["guests"], sim.hotel_band("guests", "d", who))
        t["is_missing"] = missing.reindex(t.index, fill_value=False).astype(bool)
        return t

    def _band(self, values, table):
        """Daily band for a forecast series on the axis (recorded days: none)."""
        future = values[values.index >= self.today].rename("v")
        lo, hi = apply_band(future, self.today, table)
        return lo.reindex(values.index), hi.reindex(values.index)


_backend, _ready, _error, _started = None, threading.Event(), None, time.time()


def _load():
    global _backend, _error
    try:
        _backend = Backend()
    except Exception as e:                       # surfaced by /api/status and every call
        _error = f"{type(e).__name__}: {e}"
    finally:
        _ready.set()


def backend():
    if not _ready.wait(timeout=600):
        raise HTTPException(status_code=503, detail="The models are still loading; see /api/status")
    if _error:
        raise HTTPException(status_code=500, detail=f"The models failed to load: {_error}")
    return _backend


@asynccontextmanager
async def lifespan(app):
    threading.Thread(target=_load, daemon=True).start()
    yield


app = FastAPI(title="DCT flight -> hotel simulator API", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def no_cache_for_page(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static"):
        response.headers["Cache-Control"] = "no-cache"
    return response


# =====================================================================
# 5.1 - 5.7: the frontend's existing endpoints
# =====================================================================

@app.get("/api/total_guests_by_day")
def total_guests_by_day(view: str = "ALL"):
    backend().who(view)                          # unknown view -> 404
    return _total_guests_by_day(view)


@lru_cache(maxsize=64)
def _total_guests_by_day(view):
    b = backend()
    t = b.hotel_days(view)
    # round the stocks first, then derive departures and both rates from the rounded values: the browser's
    # recursion (invariant I3) then reproduces every day exactly
    g, a, s = (t[c].round(3) for c in ("guests", "arrivals", "same_day"))
    g_y, s_y = (pd.Series(np.r_[t[c].iloc[0], x.to_numpy()[:-1]], index=t.index).round(3)
                for c, x in (("guests_yesterday", g), ("same_day_yesterday", s)))
    dep = (g_y - s_y + a - g).round(3)
    base = g_y - s_y
    t = t.assign(guests=g, arrivals=a, same_day=s, guests_yesterday=g_y, same_day_yesterday=s_y, departures=dep,
                 departure_rate=np.where(base > 0, dep / base.where(base > 0, 1), 0.0).clip(0, 1),
                 same_day_rate=np.where(a > 0, s / a.where(a > 0, 1), 0.0).clip(0, 1))
    views = [{"id": "ALL", "label": "All nationalities"}, {"id": "INTERNATIONAL", "label": "All international"},
             {"id": "DOMESTIC", "label": "DOMESTIC"}] + [{"id": n, "label": n} for n in b.nationalities]
    days = []
    for i, (d, r) in enumerate(t.iterrows()):
        days.append({"date": b.iso[i], "is_recorded": bool(b.recorded[i]), "is_missing": bool(r["is_missing"]),
                     "guests": round(float(r["guests"]), 3), "guests_yesterday": round(float(r["guests_yesterday"]), 3),
                     "new_arrivals": round(float(r["arrivals"]), 3), "same_day_guests": round(float(r["same_day"]), 3),
                     "same_day_guests_yesterday": round(float(r["same_day_yesterday"]), 3),
                     "departures": round(float(r["departures"]), 3), "departure_rate": round(float(r["departure_rate"]), 8),
                     "same_day_rate": round(float(r["same_day_rate"]), 8),
                     "guests_low": num([r["guests_low"]])[0], "guests_high": num([r["guests_high"]])[0]})
    return {"today_date": iso(b.today), "window_options": WINDOW_OPTIONS, "predicted_variables": PREDICTED_VARIABLES,
            "views": views, "view": view, "days": days}


@app.get("/api/flights_by_day")
def flights_by_day(date: str):
    b = backend()
    rows = b.raw[b.raw["Date"] == pd.Timestamp(date)].drop(columns=["route", "model_route", "departures"])
    if pd.Timestamp(date) >= b.today:
        rows = rows.assign(**{c: np.nan for c in OUTCOMES if c in rows})
    rows = rows.assign(Date=rows["Date"].dt.strftime("%Y-%m-%d")).astype(object)
    return {"date": date, "flights": rows.where(rows.notna(), None).to_dict(orient="records")}


@app.get("/api/flight_routes")
@lru_cache(maxsize=1)
def flight_routes():
    b = backend()
    out = []
    for (route, country, city, airline), g in b.route_days.groupby(["route", "Departure Country Name", "Departure City", "Airline Name"]):
        m = g[["departures", "Total Seats", "Total PAX", "Total Transfer", "Total Transit", "Total P2P", "p2p_low", "p2p_high"]].to_numpy(float)
        out.append({"id": route, "country": country, "city": city, "airline": airline,
                    "region": b.sim.region_of(country),
                    "days": {iso(d): [int(v[0])] + num(v[1:]) for d, v in zip(g["Date"], m)}})
    return {"today_date": iso(b.today), "day_metric_names": DAY_METRICS, "routes": out}


@app.get("/api/flight_route_options")
@lru_cache(maxsize=1)
def flight_route_options():
    b = backend()
    grid = b.sim.flight_grid
    countries = [{"country": c, "cities": sorted(g["Departure City"].unique())} for c, g in grid.groupby("Departure Country Name")]
    return {"countries": countries, "airlines": sorted(grid["Airline Name"].unique())}


@app.get("/api/other_departure_places")
@lru_cache(maxsize=1)
def other_departure_places():
    """Hotel nationalities with no route in the flight data: a planner can add a route from them (any city)."""
    b = backend()
    flown = {c.upper() for c in b.sim.flight_grid["Departure Country Name"].unique()}
    other = [n for n in b.nationalities if n not in flown]
    return {"countries": [{"country": n.title(), "cities": [], "region": b.sim.region_of(n)} for n in other]}


@app.get("/api/new_route_placeholder_metrics")
def new_route_placeholder_metrics(country: str, city: str = "", airline: str = "", weekly_flights: float | None = None,
                                  seats_per_flight: float | None = None, start_date: str | None = None,
                                  end_date: str | None = None):
    """
    "Predicted" values for a route that may not exist yet.
    weekly_flights, seats_per_flight (the schedule, a planner's choice): typical values of similar routes in the
    90 days before today - the same route, else the airline in this country, the airline anywhere, the city, the
    country, every route - unless given.
    load_factor, transfer_share: the flight model's forecast for THIS route with that schedule, as averages over
    start_date - end_date (default: today to the end of the period); by_month shows how the model expects them to
    move. Sending them back unchanged in POST /api/scenario gives exactly the model's forecast.
    """
    b = backend()
    from simulator.changes import pattern_days
    from simulator.network import model_days
    r = b.route_days[(b.route_days["Date"] < b.today) & (b.route_days["Date"] >= b.today - pd.Timedelta(days=90))]
    stats = r.groupby(["Departure Country Name", "Departure City", "Airline Name"]).agg(
        departures=("departures", "sum"), seats=("Total Seats", "sum")).reset_index()
    stats = stats.assign(weekly_flights=stats["departures"] / 90 * 7, seats_per_flight=stats["seats"] / stats["departures"])
    low = lambda col, v: stats[col].str.lower() == str(v).lower()
    for basis, m in (("this route", low("Departure Country Name", country) & low("Departure City", city) & low("Airline Name", airline)),
                     ("the airline in this country", low("Departure Country Name", country) & low("Airline Name", airline)),
                     ("the airline", low("Airline Name", airline)), ("this city", low("Departure City", city)),
                     ("this country", low("Departure Country Name", country)), ("every route", stats["seats"] > 0)):
        if m.any():
            typical = stats[m].median(numeric_only=True)
            break
    weekly = float(np.clip(weekly_flights if weekly_flights is not None else round(typical["weekly_flights"]), 1, 70))
    seats = float(np.clip(seats_per_flight if seats_per_flight is not None else round(typical["seats_per_flight"]), 1, 1000))
    rid = f"{country} | {city} | {airline}"            # as a brand-new route (no history), even if it exists
    edit = dict(kind="add_route", route=rid, country=country, city=city, airline=airline,
                seats=seats * max(weekly / 7, 1), days=pattern_days(7 if weekly > 7 else max(int(round(weekly)), 1)),
                start=b.today, end=b.end, business_share=0.0)
    f = model_days(b.sim, rid, edit)
    first, last = pd.Timestamp(start_date or b.today), pd.Timestamp(end_date or b.end)
    f = f[(f["date"] >= first) & (f["date"] <= last)]
    if f.empty:
        bad_request("start_date - end_date has no flight day")
    pax = f["seats"] * f["lf"]
    month = f["date"].dt.to_period("M").dt.start_time
    by_month = (pd.DataFrame({"seats": f["seats"], "pax": pax, "p2p": pax * f["share"], "month": month})
                .groupby("month").sum())
    return {"weekly_flights": int(round(weekly)), "seats_per_flight": int(round(seats)),
            "load_factor": round(float(pax.sum() / f["seats"].sum()), 3),
            "transfer_share": round(float(1 - (pax * f["share"]).sum() / pax.sum()), 3), "transit_share": 0.0,
            "based_on": f"schedule: median of {int(m.sum())} route(s) ({basis}, last 90 days); load factor and transfer "
                        f"share: the flight model's forecast for this route, {iso(first)} to {iso(last)}",
            "by_month": [{"month": iso(k), "load_factor": round(float(v["pax"] / v["seats"]), 3),
                          "transfer_share": round(float(1 - v["p2p"] / v["pax"]), 3),
                          "p2p_per_flight": round(float(v["p2p"] / v["seats"] * seats), 1)} for k, v in by_month.iterrows()]}


@app.get("/api/guests_by_nationality")
@lru_cache(maxsize=1)
def guests_by_nationality():
    b = backend()
    per = {n: b.hotel_days(n) for n in b.nationalities}
    days = {}
    for i, d in enumerate(b.dates):
        g = [per[n].at[d, "guests"] for n in b.nationalities]
        days[b.iso[i]] = {"without_flight_changes": num(g), "with_flight_changes": num(g),
                          "without_flight_changes_low": num([per[n].at[d, "guests_low"] for n in b.nationalities]),
                          "without_flight_changes_high": num([per[n].at[d, "guests_high"] for n in b.nationalities])}
    return {"nationalities": b.nationalities, "days": days}


# =====================================================================
# New endpoints
# =====================================================================

@app.get("/api/status")
def status():
    return {"ready": _ready.is_set() and _error is None, "error": _error,
            "seconds_since_start": round(time.time() - _started, 1)}


@app.get("/api/regions")
@lru_cache(maxsize=1)
def regions():
    b = backend()
    return {"regions": sorted(set(b.sim.regions())), "nationality_region": {s: b.sim.region_of(s) for s in b.sim.series}}


@app.get("/api/total_p2p_by_day")
def total_p2p_by_day(route: str | None = None, country: str | None = None, region: str | None = None,
                     freq: Literal["day", "week", "month"] = "day"):
    """P2P passengers (all routes, or one route / country / region) per day, week or month: recorded before today,
    the flight model from today, with the 80% band."""
    b = backend()
    d = b.route_days
    model_route = None
    if route is not None:
        if route not in set(d["route"]):
            raise HTTPException(status_code=404, detail=f"Unknown route '{route}'")
        d, model_route = d[d["route"] == route], d.loc[d["route"] == route, "model_route"].iloc[0]
    if country is not None:
        d = d[d["Departure Country Name"].str.lower() == country.lower()]
    if region is not None:
        d = d[d["Departure Country Name"].map(b.sim.region_of) == region]
    daily = d.groupby("Date")["Total P2P"].sum().reindex(b.dates, fill_value=0.0)
    f = FREQS[freq]
    period = pd.Index(period_start(b.dates, f))
    t = daily.groupby(period).sum().rename("p2p")
    recorded = pd.Series(b.recorded, index=b.dates).groupby(period).all()
    lo, hi = apply_band(t[~recorded], b.today, b.sim.flight_band(f, route=model_route, country=country, region=region))
    return {"freq": freq, "today_date": iso(b.today),
            "periods": [{"start": iso(p), "is_recorded": bool(recorded[p]), "p2p": round(float(v), 3),
                         "p2p_low": None if recorded[p] else num([lo[p]])[0], "p2p_high": None if recorded[p] else num([hi[p]])[0]}
                        for p, v in t.items()]}


@app.get("/api/hotel_by_period")
def hotel_by_period(view: str = "ALL", freq: Literal["day", "week", "month"] = "month"):
    """New arrivals and guest nights per day, week or month for a view: recorded before today, the model from today,
    with 80% bands."""
    b = backend()
    who, t = b.who(view), b.hotel_days(view)
    f = FREQS[freq]
    period = pd.Index(period_start(b.dates, f))
    a, g = t["arrivals"].groupby(period).sum(), t["guests"].groupby(period).sum()
    recorded = pd.Series(b.recorded, index=b.dates).groupby(period).all()
    alo, ahi = apply_band(a[~recorded].rename("a"), b.today, b.sim.hotel_band("arrivals", f, who))
    glo, ghi = apply_band(g[~recorded].rename("g"), b.today, b.sim.hotel_band("guests", f, who))
    rows = []
    for p in a.index:
        r = {"start": iso(p), "is_recorded": bool(recorded[p]), "arrivals": round(float(a[p]), 3), "guest_nights": round(float(g[p]), 3)}
        for k, s in (("arrivals_low", alo), ("arrivals_high", ahi), ("guest_nights_low", glo), ("guest_nights_high", ghi)):
            r[k] = None if recorded[p] else num([s[p]])[0]
        rows.append(r)
    return {"view": view, "freq": freq, "today_date": iso(b.today), "periods": rows}


@app.get("/api/assumptions")
@lru_cache(maxsize=1)
def assumptions():
    sim = backend().sim
    conv = sim.conversion.reset_index().rename(columns={"index": "nationality"})
    return {"conversion_per_100_passengers": json.loads(conv.to_json(orient="records")),
            "seasonal_factor_by_month_and_region": json.loads(sim.seasonal.to_json(orient="index")),
            "substitution_share": sim.substitution,
            "length_of_stay_nights_by_region": json.loads(sim.stay.to_json())}


LIMITATIONS = [
    "Who is on each flight is not in the data: extra passengers from a country move that country's own nationality "
    "in the hotel data (plus any other nationalities the planner adds with a passenger mix).",
    "Conversion rates come from how hotel arrivals moved with each country's passengers in the past; flights and hotels "
    "share holiday demand, so they may lean high. On 45 real route launches and exits the measured response was lower.",
    "Visitors who arrive through Dubai, by road or on connections are not in the Abu Dhabi flight data.",
    "Residents (DOMESTIC) are never moved by flights; only hotel-side changes (events, length of stay) move them.",
    "The hotel test files carry arrivals but no guests, so guest forecasts for Aug 2025 - Feb 2026 cannot be checked "
    "against actuals; their bands come from back-tests.",
    "Scenario ranges cover the conversion rate; forecast bands cover forecast error. Neither covers events the data "
    "has never seen.",
]


@app.get("/api/model_performance")
def model_performance():
    path = store.ROOT / "Outputs" / "model_report.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Outputs/model_report.json not found (run build_models.py)")
    return {**json.loads(path.read_text()), "limitations": LIMITATIONS}


@app.get("/api/seasons")
@lru_cache(maxsize=1)
def seasons():
    """Abu Dhabi's tourism seasons as the models use them, and the seasons on the date axis."""
    from simulator.simulation import SEASONS, periods
    b = backend()
    label = pd.Series(periods(b.dates, "season"), index=b.dates)
    return {"by_month": {str(m): s for m, s in SEASONS.items()},
            "periods": [{"season": s, "start": iso(g.index.min()), "end": iso(g.index.max())}
                        for s, g in label.groupby(label, sort=False)]}


# =====================================================================
# Scenarios
# =====================================================================

class FlightEdit(BaseModel):
    removed: bool = False
    weekly_flights: float | None = None         # 1-70: up to 7 = that many days a week, above 7 = daily, more seats
    seats_per_flight: float | None = None
    load_factor: float | None = None            # period average (the model's daily pattern is kept)
    transfer_share: float | None = None         # period average; transfer + transit = connecting onward
    transit_share: float | None = None
    start_date: str | None = None               # the edit applies between these dates (default: today to the end)
    end_date: str | None = None


class CountryRemoval(BaseModel):
    country: str
    start_date: str | None = None
    end_date: str | None = None


class AddedRoute(BaseModel):
    id: str | None = None
    country: str
    city: str
    airline: str
    start_date: str
    end_date: str
    weekly_flights: float
    seats_per_flight: float
    load_factor: float | None = None            # None: the flight model's daily forecast; a value: its period average
    transfer_share: float | None = None         # same; transfer + transit = passengers connecting onward
    transit_share: float | None = None
    region: str | None = None


class HotelChange(BaseModel):
    type: Literal["length_of_stay", "event"]
    pct: float
    start_date: str | None = None
    end_date: str | None = None
    nationality: str | None = None
    region: str | None = None
    name: str = "event"


class ScenarioRequest(BaseModel):
    flight_edits: dict[str, FlightEdit] = {}
    removed_countries: list[CountryRemoval] = []
    added_routes: list[AddedRoute] = []
    hotel_changes: list[HotelChange] = []
    conversion: float | dict[str, float] | None = None
    passenger_mix: dict[str, dict[str, float]] = {}
    views: list[str] | None = None
    equation_edits: dict | None = None          # applied in the browser, never here


def _changes(b, req):
    """The request as simulator levers; the frontend id of every route it named; the weekly flights it set
    (route -> (weekly, start, end), for the departures shown back)."""
    from simulator import (add_event, add_route, disable_route, remove_country, set_length_of_stay, set_load_factor,
                           set_pattern, set_seats, set_transfer_share)
    sim, changes, named, weekly = b.sim, [], {}, {}
    for fid, e in req.flight_edits.items():
        rid = fid.replace("|", " | ")
        if rid not in sim.network.index:
            bad_request(f"flight_edits: unknown route '{fid}' (ids as in /api/flight_routes)")
        named[rid] = fid
        when = dict(start=e.start_date, end=e.end_date)
        if e.removed:
            changes.append(disable_route(rid, **when))
            continue
        r = b.route_days[(b.route_days["model_route"] == rid) & (b.route_days["Date"] >= b.today)]
        default_spf = r["Total Seats"].sum() / max(r["departures"].sum(), 1)
        if e.seats_per_flight is not None and not 1 <= e.seats_per_flight <= 2000:
            bad_request(f"flight_edits['{fid}'].seats_per_flight must be in 1..2000")
        spf = e.seats_per_flight if e.seats_per_flight is not None else default_spf
        if e.weekly_flights is not None:
            if not 1 <= e.weekly_flights <= 70:
                bad_request(f"flight_edits['{fid}'].weekly_flights must be in 1..70")
            changes.append(set_pattern(rid, "daily" if e.weekly_flights > 7 else int(round(e.weekly_flights)), **when))
            changes.append(set_seats(rid, seats=spf * max(e.weekly_flights / 7, 1), **when))
            weekly[rid] = (e.weekly_flights, e.start_date, e.end_date)
        elif e.seats_per_flight is not None:
            changes.append(set_seats(rid, pct=100 * (e.seats_per_flight / default_spf - 1), **when))
        if e.load_factor is not None:
            changes.append(set_load_factor(rid, _share(e.load_factor, f"flight_edits['{fid}'].load_factor"), **when))
        if e.transfer_share is not None or e.transit_share is not None:
            changes.append(set_transfer_share(rid, _share((e.transfer_share or 0) + (e.transit_share or 0),
                                                          f"flight_edits['{fid}'] transfer + transit share"), **when))
    countries = {c.lower() for c in sim.network["country"]}
    for c in req.removed_countries:
        if c.country.lower() not in countries:
            bad_request(f"removed_countries: no routes from '{c.country}'")
        changes.append(remove_country(c.country, c.start_date, c.end_date))
    for k, a in enumerate(req.added_routes, 1):
        airline = a.airline
        if f"{a.country} | {a.city} | {airline}" in sim.network.index:
            airline = f"{airline} (added {k})"            # a second route on an existing triple
        if not 1 <= a.weekly_flights <= 70 or not 1 <= a.seats_per_flight <= 1000:
            bad_request(f"added_routes[{k - 1}]: weekly_flights 1..70, seats_per_flight 1..1000")
        pattern = "daily" if a.weekly_flights > 7 else int(round(a.weekly_flights))
        seats_per_day = a.seats_per_flight * max(a.weekly_flights / 7, 1)
        if sim.region_of(a.country) is None and a.region is None:
            bad_request(f"added_routes[{k - 1}]: '{a.country}' has no region - pass 'region' (one of /api/regions)")
        rid = f"{a.country} | {a.city} | {airline}"
        lf = None if a.load_factor is None else _share(a.load_factor, f"added_routes[{k - 1}].load_factor")
        ts = (None if a.transfer_share is None and a.transit_share is None else
              _share((a.transfer_share or 0) + (a.transit_share or 0), f"added_routes[{k - 1}] transfer + transit share"))
        changes.append(add_route(a.country, a.city, airline, seats_per_day, pattern, a.start_date, a.end_date, a.region,
                                 load_factor=lf, transfer_share=ts))
        named[rid] = a.id or f"{a.country}|{a.city}|{a.airline}|added {k}"
        weekly[rid] = (a.weekly_flights, a.start_date, a.end_date)
    for h in req.hotel_changes:
        if h.type == "length_of_stay":
            changes.append(set_length_of_stay(h.pct, h.nationality, h.region, h.start_date, h.end_date))
        else:
            if h.start_date is None or h.end_date is None:
                bad_request("hotel_changes: an event needs start_date and end_date")
            changes.append(add_event(h.pct, h.start_date, h.end_date, h.nationality, h.region, h.name))
    return changes, named, weekly


def _route_arrays(b, rid, combined, weekly=None):
    """A route's daily numbers on the axis, without and with the scenario: recorded days from the flight file,
    forecast days from the flight model (route_detail). Rates are null on days the route does not fly."""
    from simulator.network import route_detail
    rec = (b.route_days[(b.route_days["model_route"] == rid)].set_index("Date")
           .reindex(b.dates)[["departures", "Total Seats", "Total PAX", "Total Transfer", "Total Transit", "Total P2P"]])
    past = b.recorded
    out = {}
    for name, net in (("without", combined.before.network), ("with", combined.after.network)):
        d = route_detail(b.sim, net, rid)
        seats = np.r_[rec["Total Seats"].fillna(0).to_numpy()[past], d["seats"].to_numpy()]
        lf = np.r_[(rec["Total PAX"] / rec["Total Seats"]).to_numpy()[past], d["load_factor"].to_numpy()]
        transfer = np.r_[((rec["Total Transfer"] + rec["Total Transit"]) / rec["Total PAX"]).to_numpy()[past],
                         1 - d["p2p_share"].to_numpy()]
        p2p = np.r_[rec["Total P2P"].fillna(0).to_numpy()[past], d["p2p"].to_numpy()]
        dep = rec["departures"].fillna(0).to_numpy().copy()
        if name == "with" and weekly is not None:            # the planner set weekly flights on these dates
            w, start, end = weekly
            inside = (b.dates >= pd.Timestamp(start or b.today)) & (b.dates <= pd.Timestamp(end or b.end)) & ~past
            dep[inside] = max(w / 7, 1)
        dep = np.where(seats > 0, np.where(dep > 0, dep, 1), 0)
        out.update({f"p2p_{name}": num(p2p), f"seats_{name}": num(seats), f"load_factor_{name}": num(lf, 4),
                    f"transfer_share_{name}": num(transfer, 4), f"departures_{name}": num(dep, 2)})
    return out


def _p2p_total(b, delta):
    """All routes' P2P per day without and with the scenario, with the 80% band (forecast days)."""
    without = b.route_days.groupby("Date")["Total P2P"].sum().reindex(b.dates, fill_value=0.0)
    lo, hi = b._band(without, b.sim.flight_band("d"))
    with_ = without + delta
    rel = lambda x: (x / without.where(without > 0)).to_numpy()
    return {"without": num(without), "without_low": num(lo), "without_high": num(hi), "with": num(with_),
            "with_low": num(with_.to_numpy() * rel(lo)), "with_high": num(with_.to_numpy() * rel(hi))}


def _share(v, what):
    if not 0 <= v <= 1:
        bad_request(f"{what} must be between 0 and 1")
    return v


@app.post("/api/scenario")
def scenario(req: ScenarioRequest):
    """
    What the flight edits, added routes and hotel changes do to hotel demand, against the schedule in the data.
    Every number carries its range: levels (guests) the 80% back-test band; changes the conversion-rate range.
    """
    b = backend()
    sim = b.sim
    try:
        changes, named, weekly = _changes(b, req)
        results, combined = sim.simulate(changes, freq="month", conversion=req.conversion, passenger_mix=req.passenger_mix)
    except HTTPException:
        raise
    except (ValueError, KeyError) as e:
        bad_request(str(e))
    daily, cols = combined.daily, combined.daily["columns"]
    future = ~b.recorded
    pad = lambda x: np.r_[np.zeros(int(b.recorded.sum())), x]       # nothing changes on recorded days

    def view_cols(view):
        if view == "ALL":
            return list(range(len(cols)))
        if view == "INTERNATIONAL":
            return [j for j, c in enumerate(cols) if c != "DOMESTIC"]
        return [cols.index(view)] if view in cols else []

    changed = [c for j, c in enumerate(cols) if np.abs(daily["central"][1][:, j]).sum() > 0.5 or np.abs(daily["central"][0][:, j]).sum() > 0.5]
    wanted = req.views or ["ALL", "INTERNATIONAL", "DOMESTIC"] + changed
    views = {}
    for view in dict.fromkeys(wanted):
        idx = view_cols(view)
        if not idx:
            bad_request(f"views: unknown view '{view}'")
        base = b.hotel_days(view) if view in ("ALL", "INTERNATIONAL") or view in sim.series else None
        without = base["guests"].to_numpy() if base is not None else np.zeros(len(b.dates))
        rel_lo = np.where(without > 0, base["guests_low"].to_numpy() / np.where(without > 0, without, 1), np.nan) if base is not None else np.full(len(b.dates), np.nan)
        rel_hi = np.where(without > 0, base["guests_high"].to_numpy() / np.where(without > 0, without, 1), np.nan) if base is not None else np.full(len(b.dates), np.nan)
        ch = {l: (pad(daily[l][0][:, idx].sum(1)), pad(daily[l][1][:, idx].sum(1))) for l in ("low", "central", "high")}
        with_ = without + ch["central"][1]
        views[view] = {
            "guests_without": num(without), "guests_without_low": num(base["guests_low"]) if base is not None else num(np.full(len(b.dates), np.nan)),
            "guests_without_high": num(base["guests_high"]) if base is not None else num(np.full(len(b.dates), np.nan)),
            "guests_with": num(with_), "guests_with_low": num(with_ * rel_lo), "guests_with_high": num(with_ * rel_hi),
            "guests_change": num(ch["central"][1]), "guests_change_low": num(np.minimum(ch["low"][1], ch["high"][1])),
            "guests_change_high": num(np.maximum(ch["low"][1], ch["high"][1])),
            "arrivals_change": num(ch["central"][0]), "arrivals_change_low": num(np.minimum(ch["low"][0], ch["high"][0])),
            "arrivals_change_high": num(np.maximum(ch["low"][0], ch["high"][0]))}

    bars = guests_by_nationality()
    nat_change = {n: pad(daily["central"][1][:, cols.index(n)]) for n in b.nationalities}
    by_nat_days = {d: {"without_flight_changes": v["without_flight_changes"],
                       "with_flight_changes": num(np.array(v["without_flight_changes"], float)
                                                  + np.array([nat_change[n][i] for n in b.nationalities]))}
                   for i, (d, v) in enumerate(bars["days"].items())}

    routes, p2p_delta = {}, np.zeros(len(b.dates))
    for rid in dict.fromkeys(list(named) + ([r for r in combined.log["route_id"].dropna()] if len(combined.log) else [])):
        if not isinstance(rid, str) or rid.startswith("("):
            continue
        routes[named.get(rid, frontend_id(rid))] = r = _route_arrays(b, rid, combined, weekly.get(rid))
        p2p_delta += np.nan_to_num(np.array(r["p2p_with"], float)) - np.nan_to_num(np.array(r["p2p_without"], float))
    p2p_total = _p2p_total(b, p2p_delta)

    def records(df):
        df = df if isinstance(df.index, pd.RangeIndex) else df.reset_index()
        df = df.assign(**{c: df[c].round(1) for c in df.select_dtypes("number").columns if c != "step"})
        return json.loads(df.to_json(orient="records", date_format="iso"))

    t = combined.total.sum()
    seasons = combined.at("season")
    summary = {m: {"change": round(float(t[m]), 1), "low": round(float(t[f"{m} low"]), 1), "high": round(float(t[f"{m} high"]), 1)}
               for m in ("arrivals", "guest nights")}
    alone = [{"change": r.name, **{f"{m}{s}": round(float(r.total[f"{m}{s}"].sum()), 1)
                                   for m in ("arrivals", "guest nights") for s in ("", " low", " high")},
              "explanation": repr(r)} for r in results]
    notes = ["equation_edits are applied in the browser and ignored here"] if req.equation_edits else []
    new = [c for c in cols if c not in sim.series]
    if new:
        notes.append(f"nationalities new to the hotel data (in views ALL / INTERNATIONAL and by_nationality only): {new}")
    return {"today_date": iso(b.today), "dates": b.iso,
            "summary": {"arrivals": summary["arrivals"], "guest_nights": summary["guest nights"]},
            "explanation": repr(combined),
            "changes": alone,
            "by_month": records(combined.total.rename_axis("month")),
            "by_season": records(seasons.total.rename_axis("season")),
            "by_nationality": records(combined.summary()),
            "by_region": records(combined.summary(by="region")),
            "views": views,
            "guests_by_nationality": {"nationalities": b.nationalities, "days": by_nat_days},
            "routes": routes,
            "p2p_total": p2p_total,
            "steps": records(combined.steps),
            "log": records(combined.log) if len(combined.log) else [],
            "notes": notes}


# =====================================================================
# The frontend page, if it sits next to the backend (static/index.html)
# =====================================================================

_static = store.ROOT / "static"
if (_static / "index.html").exists():
    app.mount("/static", StaticFiles(directory=_static), name="static")

    @app.get("/")
    def page():
        return FileResponse(_static / "index.html")
