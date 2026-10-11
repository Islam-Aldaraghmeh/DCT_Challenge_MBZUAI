"""
Route changes -> extra hotel arrivals and guest nights, by region and month.

    extra arrivals(region, month) = route P2P change (that month)
                                    x (1 - substitution)
                                    x conversion rate(region)
                                    x seasonal factor(region, month)

    extra guest nights = extra arrivals x length of stay(region)

* route P2P change: flight model, baseline vs edited schedule
* substitution:     0.2 if another route serves the same city that month
                    (measured on real route exits), else 0; schedule changes only
* conversion rate:  hotel arrivals per P2P passenger by market type
                    (low / central / high), editable
* seasonal factor:  each region's monthly pattern of hotel arrivals per P2P
                    passenger (1 where the pattern does not repeat)
"""
import numpy as np
import pandas as pd

from bridge_src.aggregate import region_of
from bridge_src.scenario import apply_schedule_edits, route_p2p
from flight_src.reporting import route_ids

# hotel arrivals per 100 P2P passengers: (low, central, high)
VISITOR, GULF, RESIDENT = (8, 10, 50), (1, 5, 31), (0, 3, 8)
CONVERSION = {
    "Western Europe": VISITOR, "Eastern Europe & Turkey": VISITOR, "Russia & CIS": VISITOR,
    "East Asia & Pacific": VISITOR, "Americas": VISITOR,
    "Gulf": GULF,
    "South Asia": RESIDENT, "Middle East & Africa": RESIDENT,
}
SUBSTITUTION = 0.2


# ---------------------------------------------------------------------
# Inputs learned from data
# ---------------------------------------------------------------------

def _monthly_ratio(hotel_grid, flight_grid):
    """Hotel arrivals / P2P passengers, per region and calendar month."""
    f = flight_grid[flight_grid["operational"] == 1]
    p2p = f.groupby([f["Date"].dt.to_period("M"), f["Departure Country Name"].map(region_of)])["Total P2P"].sum()
    arr = hotel_grid.groupby([hotel_grid["date"].dt.to_period("M"), hotel_grid["series"].map(region_of)])["arrivals"].sum()
    p2p, arr = p2p.unstack(), arr.unstack()
    p2p.index.name = arr.index.name = "month"
    return (arr / p2p).dropna(how="all")


def seasonal_factors(hotel_grid, flight_grid, years=(2023, 2024), min_repeat=0.6):
    """
    Region x month (1-12) factors: the month's hotel-arrivals-per-passenger
    ratio relative to its year's average, averaged over `years`. Regions whose
    pattern does not repeat between years (correlation < min_repeat) get 1.
    """
    ratio = _monthly_ratio(hotel_grid, flight_grid)
    profiles = []
    for y in years:
        r = ratio[ratio.index.year == y]
        profiles.append((r / r.mean()).set_axis(r.index.month))
    factors = sum(profiles) / len(profiles)
    repeat = pd.Series({c: np.corrcoef(profiles[0][c], profiles[1][c])[0, 1] for c in factors.columns})
    factors.loc[:, repeat < min_repeat] = 1.0
    factors.index.name = "month"
    return factors, repeat


def length_of_stay(hotel_grid, months=12):
    """Guest nights per arrival by region over the last `months` months."""
    recent = hotel_grid[hotel_grid["date"] > hotel_grid["date"].max() - pd.DateOffset(months=months)]
    g = recent.assign(region=recent["series"].map(region_of)).groupby("region")
    return g["guests"].sum() / g["arrivals"].sum()


# ---------------------------------------------------------------------
# Route P2P change and substitution
# ---------------------------------------------------------------------

def route_changes(flight, grid, origin, edits):
    """Monthly P2P change per edited route (scenario - baseline), with the
    substitution share that applies to it."""
    routes = {e["route"] for e in edits}
    lf = {e["route"]: e["value"] for e in edits if e["kind"] == "set_load_factor"}
    share = {e["route"]: e["value"] for e in edits if e["kind"] == "set_p2p_share"}
    base = route_p2p(flight, grid, origin, routes)
    scen = route_p2p(flight, apply_schedule_edits(grid, edits), origin, routes, lf, share)
    both = pd.concat([base.assign(change=-base["p2p"].astype(float)),
                      scen.assign(change=scen["p2p"].astype(float))])
    both["month"] = pd.to_datetime(both["date"]).dt.to_period("M")
    ch = both.groupby(["route_id", "Departure Country Name", "month"])["change"].sum().reset_index()
    ch["city"] = ch["route_id"].str.split(" | ", regex=False).str[1]

    # another route serving the same city that month (baseline schedule)?
    g = grid.assign(route_id=route_ids(grid), month=grid["Date"].dt.to_period("M"))
    served = g[g["operational"] == 1].groupby(["Departure City", "month"])["route_id"].agg(set)
    others = [bool(served.get((c, m), set()) - {r}) for r, c, m in zip(ch["route_id"], ch["city"], ch["month"])]
    # substitution only for schedule changes (load factor / share edits move no passengers between routes)
    schedule = {e["route"] for e in edits if e["kind"] not in ("set_load_factor", "set_p2p_share")}
    ch["substitution"] = np.where(np.array(others) & ch["route_id"].isin(schedule), SUBSTITUTION, 0.0)
    return ch


# ---------------------------------------------------------------------
# Scenario effect
# ---------------------------------------------------------------------

def scenario_effect(edits, flight, grid, origin, factors, los, conversion=CONVERSION, baseline=None):
    """
    Returns a region x month table: P2P change, extra arrivals and extra
    guest nights (low / central / high). With `baseline` (region, period,
    arrivals), also the % change in the region's arrivals.
    """
    ch = route_changes(flight, grid, origin, edits)
    ch["region"] = ch["Departure Country Name"].map(region_of)
    unknown = sorted(ch.loc[ch["region"].isna(), "Departure Country Name"].unique())
    if unknown:
        raise ValueError(f"No region for {unknown}. Assign one first, e.g. "
                         f"bridge_src.aggregate.REGION['{str(unknown[0]).upper()}'] = 'Middle East & Africa'")
    ch["net_p2p"] = ch["change"] * (1 - ch["substitution"])
    t = ch.groupby(["region", "month"])[["change", "net_p2p"]].sum().reset_index()
    season = np.array([factors.at[m.month, r] if r in factors.columns else 1.0 for r, m in zip(t["region"], t["month"])])
    for k, name in enumerate(("low", "central", "high")):
        rate = t["region"].map(lambda r: conversion.get(r, VISITOR)[k] / 100)
        t[f"extra arrivals ({name})"] = t["net_p2p"] * rate * season
        t[f"extra guest nights ({name})"] = t[f"extra arrivals ({name})"] * t["region"].map(los).fillna(los.mean())
    t = t.rename(columns={"change": "P2P change", "net_p2p": "P2P change after substitution"})
    if baseline is not None:
        b = baseline.assign(month=pd.to_datetime(baseline["period"]).dt.to_period("M"))[["region", "month", "arrivals"]]
        t = t.merge(b, on=["region", "month"], how="left")
        t["change in region's arrivals %"] = 100 * t["extra arrivals (central)"] / t["arrivals"]
        t = t.drop(columns="arrivals")
    return t


def summary(effect):
    """Totals over the whole scenario period."""
    cols = [c for c in effect.columns if c.startswith(("P2P", "extra"))]
    return effect[cols].sum().round(0)
