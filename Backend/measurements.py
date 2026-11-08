"""
Backend - measurements quoted on the Evals page that are not part of the back-tests: how extra seats on a route
really filled, from the flight data itself. Two clean methods (both remove the market's own movement, which the naive
year-on-year ratio does not: that gave fills above 100% for small increases):

    difference in differences   route-months with 5%+ more seats than a year earlier vs the same country's other
                                routes whose seats did not change (+-5%); fill = what the extra seats carried beyond
                                what the control routes' movement predicts, per seat, relative to last year's rate
    panel elasticity            log P2P on log seats with a route effect and a country-month effect (the market),
                                over every route-month; fill at a seat increase x = ((1+x)^b - 1) / x

    table = added_seat_fill(flights, end)     # route-months up to `end` only (the forecast date: nothing after it is
                                              # used for a number quoted at that date); cached per end
"""
import numpy as np
import pandas as pd

from Backend import paths  # noqa: F401  (puts src/ on sys.path)

import cache

MIN_DAYS = 20                 # a route-month counts with at least this many flying days
CONTROL_BAND = 0.05           # a control route's seats are within +-5% of a year earlier
SIZE_BINS = [1.05, 1.2, 1.5, 2.0, 4.0, 100]
SIZE_LABELS = ["5-20% more seats", "20-50%", "1.5-2x", "2-4x", "over 4x"]
DEMEANING_ROUNDS = 20         # alternating demeaning converges to the two-way fixed-effects estimator


def route_months(flights, end):
    f = flights[(flights["operational"] == 1) & (flights["date"] >= "2023-01-01") & (flights["date"] <= pd.Timestamp(end))]
    m = f.assign(month=f["date"].dt.to_period("M")).groupby(["route", "country", "month"]).agg(
        seats=("seats", "sum"), p2p=("p2p", "sum"), days=("date", "size")).reset_index()
    m = m[(m["seats"] > 0) & (m["days"] >= MIN_DAYS)]
    m["rate"] = m["p2p"] / m["seats"]
    return m


def difference_in_differences(m):
    last = m[["route", "month", "seats", "p2p", "rate"]].copy()
    last["month"] = last["month"] + 12
    pair = m.merge(last, on=["route", "month"], suffixes=("", "_ly"))
    pair["seat_ratio"] = pair["seats"] / pair["seats_ly"]
    control = pair[(pair["seat_ratio"] > 1 - CONTROL_BAND) & (pair["seat_ratio"] < 1 + CONTROL_BAND)]
    growth = control.groupby(["country", "month"]).apply(
        lambda c: c["p2p"].sum() / c["seats"].sum() / (c["p2p_ly"].sum() / c["seats_ly"].sum()), include_groups=False).rename("g")
    treated = pair[pair["seat_ratio"] > 1.05].merge(growth, on=["country", "month"])
    treated = treated[(treated["g"] > 0.5) & (treated["g"] < 2.0)]
    expected = treated["seats_ly"] * treated["rate_ly"] * treated["g"]
    denominator = (treated["seats"] - treated["seats_ly"]) * treated["rate_ly"] * treated["g"]
    pooled = float((treated["p2p"] - expected).sum() / denominator.sum())
    naive = float(((treated["p2p"] - treated["p2p_ly"]).sum() / (treated["seats"] - treated["seats_ly"]).sum())
                  / (treated["p2p_ly"].sum() / treated["seats_ly"].sum()))
    bins = pd.cut(treated["seat_ratio"], SIZE_BINS, labels=SIZE_LABELS, right=True)
    by_size = []
    for label, part in treated.groupby(bins, observed=True):
        exp = part["seats_ly"] * part["rate_ly"] * part["g"]
        den = (part["seats"] - part["seats_ly"]) * part["rate_ly"] * part["g"]
        by_size.append({"size": str(label), "route_months": int(len(part)), "fill": round(float((part["p2p"] - exp).sum() / den.sum()), 2)})
    return {"route_months": int(len(treated)), "fill": round(pooled, 3), "naive_fill": round(naive, 3), "by_size": by_size}


def panel_elasticity(m):
    p = m[m["p2p"] > 0].copy()
    p["ls"], p["lp"] = np.log(p["seats"]), np.log(p["p2p"])
    p["cm"] = p["country"].astype(str) + "|" + p["month"].astype(str)
    for _ in range(DEMEANING_ROUNDS):
        for key in ["route", "cm"]:
            for col in ["ls", "lp"]:
                p[col] = p[col] - p.groupby(key)[col].transform("mean")
    b = float((p["ls"] * p["lp"]).sum() / (p["ls"] ** 2).sum())
    resid = p["lp"] - b * p["ls"]
    se = float(np.sqrt((resid ** 2).sum() / (len(p) - 2) / (p["ls"] ** 2).sum()))
    fill = {f"{int(x * 100)}%": round(((1 + x) ** b - 1) / x, 3) for x in [0.1, 0.5, 1.0]}
    return {"route_months": int(len(p)), "elasticity": round(b, 3), "se": round(se, 3), "fill_at_increase": fill}


def added_seat_fill(flights, end):
    end = pd.Timestamp(end)

    def build():
        m = route_months(flights, end)
        return {"end": str(end.date()), "difference_in_differences": difference_in_differences(m), "panel_elasticity": panel_elasticity(m)}
    return cache.cached(f"evaluation/added_seat_fill_to_{end.date()}", build)
