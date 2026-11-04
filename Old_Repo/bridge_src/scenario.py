"""
Schedule edits and the flight model's P2P for them - the flight side of every scenario.

    1. edit the flight schedule grid (seats, weekdays, remove / add a route) for a date range
    2. forecast P2P per route-day from `origin` with the flight model, with optional load-factor /
       P2P-share overrides

Only the routes touched by a scenario are re-forecast, so a change in P2P comes from those routes alone.
The hotel side (conversion rates, guests) lives in Archive/simulator (simulation.py, engine.py).
"""
import numpy as np
import pandas as pd

from Old_Repo.flight_src.reporting import route_ids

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
    """The grid with the edits applied. An edit without start / end covers the whole grid, so callers
    that simulate a period must pass its dates (the simulator does)."""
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
# 2. Flight model: P2P per route-day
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
