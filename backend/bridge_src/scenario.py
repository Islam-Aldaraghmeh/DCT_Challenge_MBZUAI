"""
Scenario engine: schedule / passenger assumptions -> hotel demand.

    1. edit the flight schedule (or set load factor / P2P share on routes)
    2. flight model: P2P per route-day under the baseline and the scenario
    3. change in P2P per departure country and day
    4. bridge (schedule coefficients only): change in hotel arrivals per nationality
    5. hotel model + guest identity: guests in house and guest nights, with an
       optional change to length of stay

Only the routes touched by the scenario are re-forecast, so the change in P2P
comes from those routes alone.
"""
import numpy as np
import pandas as pd

from flight_src.reporting import route_ids
from flight_src.utils import to_hotel_nationality
from hotel_src.data import extend_grid
from hotel_src.model import rollout

SEAT_COLS = ["Total Seats", "Business Class Seat Capacity", "Economy Class Seat Capacity",
             "First Class Seat Capacity"]


# =====================================================================
# 1. Schedule edits
# =====================================================================

def scale_seats(route, factor, start=None, end=None):
    """Bigger / smaller aircraft (or more / fewer flights per day) on a route."""
    return dict(kind="scale_seats", route=route, factor=factor, start=start, end=end)


def weekly_days(route, days, start=None, end=None, seats=None):
    """Weekly frequency: operate on these weekdays (0 = Monday) only."""
    return dict(kind="weekly_days", route=route, days=days, start=start, end=end, seats=seats)


def remove_route(route, start=None, end=None):
    return dict(kind="remove_route", route=route, start=start, end=end)


def add_route(country, city, airline, seats, days=range(7), start=None, end=None, business_share=0.0):
    """A new route, possibly from a country never served before."""
    return dict(kind="add_route", route=f"{country} | {city} | {airline}", country=country, city=city,
                airline=airline, seats=seats, days=list(days), start=start, end=end,
                business_share=business_share)


def set_load_factor(route, value):
    return dict(kind="set_load_factor", route=route, value=value)


def set_p2p_share(route, value):
    """P2P share = 1 - transfer/transit share."""
    return dict(kind="set_p2p_share", route=route, value=value)


def apply_schedule_edits(grid, edits):
    g = grid.copy()
    rid = route_ids(g)
    for e in edits:
        start = pd.Timestamp(e["start"]) if e.get("start") is not None else g["Date"].min()
        end = pd.Timestamp(e["end"]) if e.get("end") is not None else g["Date"].max()
        when = g["Date"].between(start, end)
        m = (rid == e["route"]) & when

        if e["kind"] == "scale_seats":
            g.loc[m & (g["operational"] == 1), SEAT_COLS] *= e["factor"]

        elif e["kind"] == "remove_route":
            g.loc[m, "operational"] = 0
            g.loc[m, SEAT_COLS] = 0.0

        elif e["kind"] == "weekly_days":
            hist = g[(rid == e["route"]) & (g["operational"] == 1)]
            typical = hist[SEAT_COLS].median()
            if e.get("seats"):
                typical = typical * e["seats"] / max(typical["Total Seats"], 1)
            on = g.loc[m, "Date"].dt.dayofweek.isin(e["days"])
            g.loc[m, "operational"] = on.astype(np.int8).to_numpy()
            g.loc[m, SEAT_COLS] = np.outer(on.to_numpy(), typical.to_numpy())

        elif e["kind"] == "add_route":
            dates = pd.date_range(g["Date"].min(), g["Date"].max(), freq="D")
            new = pd.DataFrame({"Date": dates, "Departure Country Name": e["country"],
                                "Departure City": e["city"], "Airline Name": e["airline"]})
            for c in g.columns:
                if c not in new:
                    new[c] = 0
            on = new["Date"].between(start, end) & new["Date"].dt.dayofweek.isin(e["days"])
            new["operational"] = on.astype(np.int8)
            new["Total Seats"] = np.where(on, e["seats"], 0.0)
            new["Business Class Seat Capacity"] = new["Total Seats"] * e["business_share"]
            new["Economy Class Seat Capacity"] = new["Total Seats"] - new["Business Class Seat Capacity"]
            new["First Class Seat Capacity"] = 0.0
            g = pd.concat([g[~(rid == e["route"])], new[g.columns]], ignore_index=True)
            rid = route_ids(g)
    return g


# =====================================================================
# 2-3. Flight model: change in P2P per country and day
# =====================================================================

def route_p2p(flight, grid, origin, routes, lf=None, share=None):
    """Forecast P2P per route-day from `origin`, for the given routes.
    lf / share: {route_id: value} overrides."""
    model, processor, builder = flight
    sub = grid[route_ids(grid).isin(routes)]
    if sub.empty or sub["operational"].sum() == 0:
        return pd.DataFrame(columns=["route_id", "Departure Country Name", "date", "p2p"])
    data = processor.transform(sub)
    rows = builder.build(data, processor, origin, origin, stride=1)
    if rows.empty:
        return pd.DataFrame(columns=["route_id", "Departure Country Name", "date", "p2p"])
    p = model.predict(rows)
    lf_v = p["lf_hat"].to_numpy().copy()
    sh_v = p["share_hat"].to_numpy().copy()
    for r, v in (lf or {}).items():
        lf_v[(rows["route_id"] == r).to_numpy()] = v
    for r, v in (share or {}).items():
        sh_v[(rows["route_id"] == r).to_numpy()] = v
    return rows[["route_id", "Departure Country Name", "date"]].assign(p2p=rows["seats"].to_numpy() * lf_v * sh_v)


def p2p_change(flight, grid, origin, edits):
    known = set(route_ids(grid).unique())
    missing = [e["route"] for e in edits if e["kind"] != "add_route" and e["route"] not in known]
    if missing:
        raise ValueError(f"Unknown route(s): {missing}")
    routes = {e["route"] for e in edits}
    lf = {e["route"]: e["value"] for e in edits if e["kind"] == "set_load_factor"}
    share = {e["route"]: e["value"] for e in edits if e["kind"] == "set_p2p_share"}
    base = route_p2p(flight, grid, origin, routes)
    scen = route_p2p(flight, apply_schedule_edits(grid, edits), origin, routes, lf, share)
    both = pd.concat([base.assign(p2p_change=-base["p2p"].astype(float)),
                      scen.assign(p2p_change=scen["p2p"].astype(float))], ignore_index=True)
    d = (both.groupby(["Departure Country Name", "date"])["p2p_change"].sum().reset_index()
         .rename(columns={"Departure Country Name": "country"}))
    d["date"] = pd.to_datetime(d["date"])
    return d, base, scen


# =====================================================================
# 4-5. Bridge + hotel model
# =====================================================================

class HotelSide:
    """Hotel model, its row builder and grid, ready to forecast from `origin`."""

    def __init__(self, model, builder, grid, origin, horizon):
        g = extend_grid(grid, pd.Timestamp(origin) + pd.Timedelta(days=horizon - 1))
        self.rows = builder.build(g, origin, origin, stride=1, complete_windows=True)
        p = model.predict(self.rows)
        self.arrivals, self.same_day, self.rate = (p[c].to_numpy() for c in ("arrivals_hat", "same_day_hat", "rate_hat"))
        self.mean_rate = float(np.average(self.rate, weights=np.maximum(self.arrivals, 1e-9)))
        self.series = set(self.rows["series"])

    def run(self, extra_arrivals=None, los_factor=1.0, los_series=None):
        """Guests from the identity. extra_arrivals: array aligned with rows.
        los_factor: length of stay x factor (departure rate / factor),
        for all nationalities or only those in los_series."""
        arr = self.arrivals + (0 if extra_arrivals is None else extra_arrivals)
        rate = self.rate.copy()
        if los_factor != 1.0:
            m = np.ones(len(rate), bool) if los_series is None else self.rows["series"].isin(los_series).to_numpy()
            rate[m] = np.clip(rate[m] / los_factor, 0, 1)
        guests, deps = rollout(self.rows, np.maximum(arr, 0), self.same_day, rate)
        return self.rows[["series", "date"]].assign(arrivals=arr, guests=guests, departures=deps)


def run_scenario(edits, flight, bridge, hotel, grid, origin, new_country_coef=None,
                 los_factor=1.0, los_series=None, p2p=None):
    """
    Returns a dict:
      p2p      change in P2P per departure country and day
      hotel    per nationality and day: baseline and scenario arrivals / guests
      summary  per nationality: extra P2P, arrivals and guest nights
    new_country_coef: hotel arrivals per extra P2P passenger for countries the
      bridge has no estimate for (e.g. never served before). An explicit
      assumption; default = median own-country schedule effect.
    """
    if p2p is not None:
        dp = p2p                                     # reuse a computed P2P change
    elif edits:
        dp, _, _ = p2p_change(flight, grid, origin, edits)
    else:
        dp = pd.DataFrame(columns=["country", "date", "p2p_change"])
    coefs = bridge.coefficients()
    default = float(np.median(coefs["sched_0"] + coefs["sched_1"])) if new_country_coef is None else new_country_coef

    # change in arrivals per nationality and day
    effects = []
    for country, d in dp.groupby("country"):
        nat = to_hotel_nationality(country)
        s = d.set_index("date")["p2p_change"].sort_index()
        s = s.reindex(pd.date_range(s.index.min(), s.index.max() + pd.Timedelta(days=1)), fill_value=0.0)
        if nat in bridge.coef_:
            b0, b1 = bridge.coef_[nat]["sched_0"], bridge.coef_[nat]["sched_1"]
        else:
            b0, b1 = default, 0.0
        extra = b0 * s + b1 * s.shift(1, fill_value=0.0)
        effects.append(pd.DataFrame({"series": nat, "date": extra.index, "extra": extra.to_numpy(),
                                     "p2p_change": s.to_numpy(), "estimated": nat in bridge.coef_}))
    eff = pd.concat(effects, ignore_index=True) if effects else pd.DataFrame(
        columns=["series", "date", "extra", "p2p_change", "estimated"])

    # hotel: existing nationalities through the hotel model
    extra = hotel.rows[["series", "date"]].merge(eff[["series", "date", "extra"]], on=["series", "date"], how="left")["extra"].fillna(0.0).to_numpy()
    base = hotel.run()
    scen = hotel.run(extra, los_factor, los_series)
    out = base.rename(columns={"arrivals": "arrivals_base", "guests": "guests_base"})[["series", "date", "arrivals_base", "guests_base"]]
    out[["arrivals_scenario", "guests_scenario"]] = scen[["arrivals", "guests"]].to_numpy()

    # nationalities the hotel data has never seen: start from zero guests
    new = eff[~eff["series"].isin(hotel.series)]
    if len(new):
        dates = hotel.rows["date"].drop_duplicates().sort_values()
        for nat, d in new.groupby("series"):
            a = d.set_index("date")["extra"].reindex(dates, fill_value=0.0).to_numpy()
            g, rate = 0.0, hotel.mean_rate / los_factor
            guests = []
            for x in a:
                g = g * (1 - rate) + max(x, 0)
                guests.append(g)
            out = pd.concat([out, pd.DataFrame({"series": nat, "date": dates.to_numpy(), "arrivals_base": 0.0,
                                                "guests_base": 0.0, "arrivals_scenario": np.maximum(a, 0),
                                                "guests_scenario": guests})], ignore_index=True)

    summ = out.groupby("series").apply(lambda t: pd.Series({
        "extra arrivals": (t["arrivals_scenario"] - t["arrivals_base"]).sum(),
        "extra guest nights": (t["guests_scenario"] - t["guests_base"]).sum(),
        "baseline guest nights": t["guests_base"].sum(),
    }), include_groups=False)
    p2p_by_nat = eff.groupby("series")["p2p_change"].sum() if len(eff) else pd.Series(dtype=float)
    summ.insert(0, "extra P2P", p2p_by_nat.reindex(summ.index).fillna(0.0))
    summ["change in guest nights %"] = 100 * summ["extra guest nights"] / summ["baseline guest nights"].replace(0, np.nan)
    summ = summ[(summ.drop(columns="baseline guest nights").abs() > 0.5).any(axis=1)]
    return {"p2p": dp, "hotel": out, "summary": summ.sort_values("extra guest nights", ascending=False)}


def by_month(result):
    h = result["hotel"].assign(month=result["hotel"]["date"].dt.to_period("M"))
    return h.groupby("month").apply(lambda t: pd.Series({
        "extra arrivals": (t["arrivals_scenario"] - t["arrivals_base"]).sum(),
        "extra guest nights": (t["guests_scenario"] - t["guests_base"]).sum(),
        "change %": 100 * (t["guests_scenario"].sum() / t["guests_base"].sum() - 1),
    }), include_groups=False)


def scenario_range(result, bridge, draws, hotel, grid, origin, low=0.1, high=0.9, **kwargs):
    """
    Uncertainty range of extra guest nights: rerun the bridge and hotel steps
    with each bootstrap draw of the bridge coefficients (the P2P change from
    the flight model is reused). Returns the low / central / high totals.
    """
    import copy
    totals = []
    for d, coefs in draws.groupby(level="draw"):
        b = copy.copy(bridge)
        b.coef_ = {n: row for (n, _), row in coefs.iterrows()}
        r = run_scenario([], None, b, hotel, grid, origin, p2p=result["p2p"], **kwargs)
        totals.append(r["summary"]["extra guest nights"].sum())
    return pd.Series(np.quantile(totals, [low, 0.5, high]), index=[f"p{int(low*100)}", "p50", f"p{int(high*100)}"])
