"""
Backend - the pieces of evidence behind a scenario number that need a computation of their own:

    why_shapley(...)      the model's reasons for a route's passengers per seat: exact Shapley values over three groups
                          of its inputs (the route's record, schedule, calendar, other), against the
                          same route's inputs a year earlier. 2^4 model predictions; seat-weighted over the edit's days.
                          Lifted from notebooks/main.ipynb (the poster's "why" bars).
    route_record(...)     how the flight model did on this route at each back-test date (bias and error)

Everything else the Evidence tab shows is read from the scenario's own numbers (Backend/workspace.py, evidence()).
"""
import itertools
import math

import numpy as np
import pandas as pd

from Backend import paths  # noqa: F401  (puts src/ on sys.path)

from stage2_flights import flight_train

WHY_GROUPS = {
    # recent weeks and last year are one group: they describe the same thing (the route's own record) and are
    # correlated, so split in two they traded credit and flipped sign with the date window (seen 10 Nov, Bahrain)
    "the route's record": ["r_last", "days_since_op", "r7", "r28", "r91", "lf28", "share28", "ops28", "wd8", "yoy_trend",
                           "route_age", "yoy364", "yoy354", "naive_ratio"],
    "schedule (seats)": ["seats", "seat_rel", "ops_week", "business_share", "first_share"],
    "calendar & holidays": ["dow", "doy", "month", "d_eid_fitr", "d_eid_adha", "d_ramadan", "in_ramadan"],
}
YEAR = pd.Timedelta(days=364)      # the same weekday a year earlier


def why_shapley(trained, flights, route, start, end, forecast_date):
    """
    {group: change in P2P per seat it explains}, the model's P2P per seat from last year's inputs ("before") and
    from this year's ("after"); before + sum of the parts = after (exact Shapley). None when the route has no
    forecast a year earlier (new route).
    """
    model = trained["model"]
    groups = dict(WHY_GROUPS)
    grouped = [column for columns in groups.values() for column in columns]
    groups["other"] = [column for column in model.features if column not in grouped]
    players = list(groups)
    origin = pd.Timestamp(forecast_date) + pd.Timedelta(days=1)
    start, end = pd.Timestamp(start), pd.Timestamp(end)

    this = flight_train.forecast(trained, flights, [origin], end=end, routes=[route])
    last = flight_train.forecast(trained, flights, [origin - YEAR], end=end - YEAR, routes=[route])
    this = this[this["date"] >= start].set_index("h", drop=False)
    last = last.set_index("h", drop=False)
    common = this.index.intersection(last.index)
    if len(common) == 0 or last.loc[common, "seats"].sum() == 0:
        return None
    this, last = this.loc[common], last.loc[common]

    value = {}
    for size in range(len(players) + 1):
        for subset in itertools.combinations(players, size):
            mixed = last.copy()
            for player in subset:
                for column in groups[player]:
                    mixed[column] = this[column]
            value[frozenset(subset)] = model.predict(mixed)["ratio_hat"].to_numpy()

    seat_weights = this["seats"].to_numpy(float) / this["seats"].sum()
    n = len(players)
    parts = {}
    for player in players:
        others = [p for p in players if p != player]
        contribution = np.zeros(len(this))
        for size in range(n):
            weight = math.factorial(size) * math.factorial(n - size - 1) / math.factorial(n)
            for subset in itertools.combinations(others, size):
                contribution += weight * (value[frozenset(subset) | {player}] - value[frozenset(subset)])
        parts[player] = float((contribution * seat_weights).sum())
    before = float((value[frozenset()] * seat_weights).sum())
    after = float((value[frozenset(players)] * seat_weights).sum())
    return {"parts": parts, "before": before, "after": after,
            "seats_last_year": float(last["seats"].mean()), "seats_this_year": float(this["seats"].mean())}


def route_record(scored, route):
    """One row per back-test date: the route's actual and forecast passengers over the whole forecast, bias %, and the
    error % at month level (the level a planner reads; the day level is the harshest number and is not shown)."""
    one = scored[scored["route"] == route]
    rows = []
    for forecast_date, part in one.groupby("forecast_date"):
        actual, model = float(part["actual"].sum()), float(part["model"].sum())
        if actual <= 0:
            continue
        monthly = part.groupby(part["date"].dt.to_period("M"))[["actual", "model"]].sum()
        monthly_error = 100 * float((monthly["model"] - monthly["actual"]).abs().sum()) / actual
        rows.append({"date": str(pd.Timestamp(forecast_date).date()), "actual": round(actual), "forecast": round(model),
                     "bias_pct": round(100 * (model / actual - 1), 1), "error_pct": round(monthly_error, 1)})
    return rows
