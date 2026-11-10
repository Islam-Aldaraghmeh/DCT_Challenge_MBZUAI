"""
Backend - practical accuracy: not "how far off is the number" but "would the planner's decision have been right".
Every metric is held out: a forecast made at a back-test date is scored on months it never saw. Five questions:

    pick the better   of two routes (or markets), did the forecast put the better one first?            (M1)
    confidence        when the simulator says "A beats B, 80% sure", was it right 80% of the time?       (M2)
    top five          of the five markets it ranked highest for the window, how many were really top 5?  (M3)
    the cost of a pick had a planner backed the forecast's best market, what share of the best achievable did they get? (M4)
    good enough       share of market-month forecasts within 10% / 20% of what happened                  (M5)

Rules fixed before looking at results: a route or market counts only if it really carried at least MIN_PASSENGERS
a day over the window (below that "better" is noise); rates are passengers staying in Abu Dhabi per seat over the
window (seats are known, so this is the model's job alone); gap buckets are GAP_BUCKETS; confidence buckets are
CONFIDENCE_BUCKETS. Results go on screen as they come out.

    table = decision_metrics(workspace)       # dict for the API (cached under evaluation/)
"""
import itertools

import numpy as np
import pandas as pd

from Backend import paths  # noqa: F401  (puts src/ on sys.path)
from Backend import ranges

import cache
from Simulator import uncertainty

MIN_PASSENGERS = 30                      # a route / market counts if it carried at least this many a day
GAP_BUCKETS = [0, 10, 25, 50, 1e9]       # the forecast's stated gap between two rates, in %
GAP_LABELS = ["under 10%", "10 to 25%", "25 to 50%", "over 50%"]
CONFIDENCE_BUCKETS = [50, 60, 70, 80, 90, 100.01]
CONFIDENCE_LABELS = ["50-60%", "60-70%", "70-80%", "80-90%", "90-100%"]
TOP = 5
WITHIN = [10, 20]                        # "good enough" tolerances, in %
LEVEL_FOR_FACTORS = "route x month"      # the size-class stretch used for the confidence replay


def rates_by_unit(scored, seats, unit):
    """Per back-test date and unit: actual and forecast passengers per seat over the window, and passengers a day."""
    frame = scored.merge(seats, on=["route", "date"], how="left")
    grouped = frame.groupby(["forecast_date", unit]).agg(actual=("actual", "sum"), model=("model", "sum"),
                                                          seats=("seats", "sum"), days=("date", "nunique")).reset_index()
    grouped = grouped[grouped["seats"] > 0]
    grouped["per_day"] = grouped["actual"] / grouped["days"]
    grouped["actual_rate"] = grouped["actual"] / grouped["seats"]
    grouped["model_rate"] = grouped["model"] / grouped["seats"]
    return grouped[grouped["per_day"] >= MIN_PASSENGERS]


def pick_better(rates, unit):
    """M1: every pair of counted units at every date; a hit when forecast and actual agree on who is higher."""
    rows = []
    for _, part in rates.groupby("forecast_date"):
        part = part.set_index(unit)
        for a, b in itertools.combinations(part.index, 2):
            fa, fb = part.at[a, "model_rate"], part.at[b, "model_rate"]
            aa, ab = part.at[a, "actual_rate"], part.at[b, "actual_rate"]
            if min(fa, fb) <= 0 or aa == ab:
                continue
            gap = 100 * abs(fa - fb) / min(fa, fb)
            rows.append({"gap": gap, "hit": (fa > fb) == (aa > ab)})
    pairs = pd.DataFrame(rows)
    pairs["bucket"] = pd.cut(pairs["gap"], GAP_BUCKETS, labels=GAP_LABELS, right=False)
    by_gap = pairs.groupby("bucket", observed=True)["hit"].agg(["size", "mean"])
    return {"pairs": int(len(pairs)), "hit_pct": round(100 * float(pairs["hit"].mean()), 1),
            "by_gap": [{"gap": str(label), "pairs": int(row["size"]), "hit_pct": round(100 * float(row["mean"]), 1)}
                       for label, row in by_gap.iterrows()]}


def top_and_regret(rates, unit):
    """M3 and M4 per date: the forecast's top TOP units vs the actual top TOP; the actual rate of the forecast's best
    as a share of the actual best."""
    tops, regrets = [], []
    for date, part in rates.groupby("forecast_date"):
        if len(part) < TOP + 1:
            continue
        forecast_top = set(part.nlargest(TOP, "model_rate")[unit])
        actual_top = set(part.nlargest(TOP, "actual_rate")[unit])
        tops.append({"date": str(pd.Timestamp(date).date()), "in_top": len(forecast_top & actual_top)})
        chosen = part.loc[part["model_rate"].idxmax(), "actual_rate"]
        best = part["actual_rate"].max()
        regrets.append({"date": str(pd.Timestamp(date).date()), "share_of_best_pct": round(100 * float(chosen / best), 1)})
    return ({"of": TOP, "mean_in_top": round(float(np.mean([t["in_top"] for t in tops])), 1), "per_date": tops},
            {"mean_pct_of_best": round(float(np.mean([r["share_of_best_pct"] for r in regrets])), 1),
             "worst_pct_of_best": round(float(min(r["share_of_best_pct"] for r in regrets)), 1), "per_date": regrets})


def good_enough(scored, unit):
    """M5: share of (unit, complete month) forecasts within WITHIN % of the actual."""
    frame = scored.assign(month=scored["date"].dt.to_period("M"))
    monthly = frame.groupby(["forecast_date", unit, "month"]).agg(actual=("actual", "sum"), model=("model", "sum"), days=("date", "nunique")).reset_index()
    complete = monthly["days"] >= monthly["month"].dt.days_in_month
    monthly = monthly[complete & (monthly["actual"] / monthly["days"] >= MIN_PASSENGERS)]
    miss = 100 * (monthly["model"] - monthly["actual"]).abs() / monthly["actual"]
    return {"months": int(len(monthly)), **{f"within_{w}_pct": round(100 * float((miss <= w).mean()), 1) for w in WITHIN}}


def confidence_calibration(scored, seats, flight_factors, first_forecast_days):
    """
    M2: for each date, replay the OTHER dates' route errors on its forecast exactly as a scenario does (ratio paths,
    size-class stretch, that date's target days blanked), giving 500 rate paths per route. For every pair the stated
    confidence is the share of paths where the predicted winner wins; buckets of stated confidence vs observed hits.
    """
    library_all = uncertainty.error_ratios(scored, "route")
    frame = scored.merge(seats, on=["route", "date"], how="left")
    rows = []
    for forecast_date, one in frame.groupby("forecast_date"):
        forecast_date = pd.Timestamp(forecast_date)
        others = {d: t for d, t in library_all.items() if d != forecast_date}
        others = uncertainty.blank_days(others, one["date"].min(), one["date"].max())
        per_route = one.groupby("route").agg(actual=("actual", "sum"), model=("model", "sum"), seats=("seats", "sum"), days=("date", "nunique"))
        per_route = per_route[(per_route["seats"] > 0) & (per_route["actual"] / per_route["days"] >= MIN_PASSENGERS)]
        routes = list(per_route.index)
        if len(routes) < 2:
            continue
        days_ahead = np.arange(1, int(one["days_ahead"].max()) + 1)
        forecast_wide = one[one["route"].isin(routes)].pivot(index="days_ahead", columns="route", values="model").reindex(days_ahead).reindex(columns=routes).fillna(0.0)
        factors = [ranges.factor_for(flight_factors, LEVEL_FOR_FACTORS, per_route.at[r, "model"] / per_route.at[r, "days"]) for r in routes]
        paths = forecast_wide.to_numpy(float)[np.newaxis] * ranges.ratio_paths(days_ahead, routes, others, factors)
        rate_paths = paths.sum(axis=1) / per_route["seats"].to_numpy()[np.newaxis, :]          # [paths x routes]
        actual_rate = (per_route["actual"] / per_route["seats"]).to_numpy()
        for i, j in itertools.combinations(range(len(routes)), 2):
            p = float((rate_paths[:, i] > rate_paths[:, j]).mean())
            winner_is_i = p >= 0.5
            stated = 100 * max(p, 1 - p)
            if actual_rate[i] == actual_rate[j]:
                continue
            hit = (actual_rate[i] > actual_rate[j]) == winner_is_i
            rows.append({"stated": stated, "hit": hit})
    pairs = pd.DataFrame(rows)
    pairs["bucket"] = pd.cut(pairs["stated"], CONFIDENCE_BUCKETS, labels=CONFIDENCE_LABELS, right=False)
    by_bucket = pairs.groupby("bucket", observed=True)["hit"].agg(["size", "mean"])
    sure = pairs[pairs["stated"] >= 80]
    return {"pairs": int(len(pairs)),
            "buckets": [{"stated": str(label), "pairs": int(row["size"]), "observed_pct": round(100 * float(row["mean"]), 1)}
                        for label, row in by_bucket.iterrows()],
            "at_least_80": {"pairs": int(len(sure)), "observed_pct": round(100 * float(sure["hit"].mean()), 1) if len(sure) else None}}


def decision_metrics(workspace):
    """All five, cached next to the evaluation they come from."""
    dates = workspace.backtests["dates"]
    name = f"evaluation/decision_metrics_{dates[0].date()}_to_{dates[-1].date()}_{len(dates)}dates"

    def build():
        scored = workspace.backtests["scored"]["flights"]
        seats = workspace.flights[["route", "date", "seats"]]
        hotel = workspace.backtests["scored"]["hotel arrivals (international)"]
        routes = rates_by_unit(scored, seats, "route")
        countries = rates_by_unit(scored, seats, "country")
        top, regret = top_and_regret(countries, "country")
        return {"dates": [str(d.date()) for d in dates],
                "pick_better_routes": pick_better(routes, "route"),
                "pick_better_markets": pick_better(countries, "country"),
                "confidence": confidence_calibration(scored, seats, workspace.flight_factors, workspace.forecaster.first_forecast_day),
                "top_markets": top, "cost_of_a_pick": regret,
                "good_enough_markets": good_enough(scored, "country"),
                "good_enough_hotel": good_enough(hotel, "series")}

    return cache.cached(name, build)
