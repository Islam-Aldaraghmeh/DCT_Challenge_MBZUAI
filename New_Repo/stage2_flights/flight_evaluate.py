"""
Stage 2 - how good the flight model is, next to the simple baselines. Every evaluation is cached.

    validation_scores()   validation model, a forecast every week of Jan - Sep 2025 (39 forecasts)
    test_scores()         test model, one forecast made 1 Oct 2025, to 28 Feb 2026
    new_route_scores()    routes the model has never seen: models trained at rolling cutoffs, each scored on
                          the routes launched in the 6 months after its cutoff (first 30 and 90 days)

Metric: WMAPE % = 100 x sum |forecast - actual| / sum actual (the total miss as a share of the total).
Levels: forecasts are summed within (forecast day, route / country / all, period) before scoring, so forecasts
made on different days are never mixed in one cell. Bias % = total forecast / total actual - 1.
"""
import numpy as np
import pandas as pd

import cache
import config
from stage1_load.load_flights import load_flights
from stage2_flights import flight_train

PREDICTORS = ["p2p_hat", "same as last year", "recent + last year blend"]
LEVELS = {
    "route x day": ["route", "date"],
    "route x week": ["route", "week"],
    "route x month": ["route", "month"],
    "country x month": ["country", "month"],
    "all routes x day": ["date"],
    "all routes x week": ["week"],
    "all routes x month": ["month"],
}


def wmape(forecast, actual):
    return 100 * np.abs(np.asarray(forecast, float) - np.asarray(actual, float)).sum() / np.asarray(actual, float).sum()


def bias(forecast, actual):
    return 100 * (np.asarray(forecast, float).sum() / np.asarray(actual, float).sum() - 1)


def add_periods(scored):
    scored = scored.copy()
    scored["week"] = scored["date"].dt.to_period("W-SUN").dt.start_time      # weeks start on Monday
    scored["month"] = scored["date"].dt.to_period("M").dt.start_time
    return scored


def accuracy_by_level(scored, predictors=PREDICTORS):
    """One row per level, one column per predictor (WMAPE %), plus the model's bias."""
    scored = add_periods(scored)
    table = {}
    for level, keys in LEVELS.items():
        totals = scored.groupby(["origin"] + keys)[["p2p"] + predictors].sum()
        table[level] = {name: wmape(totals[name], totals["p2p"]) for name in predictors}
    table = pd.DataFrame(table).T.rename(columns={"p2p_hat": "model"})
    table["model bias %"] = bias(scored["p2p_hat"], scored["p2p"])
    return table


def breakdown(scored, by):
    """WMAPE and bias of the model per group (e.g. by='month', 'airline', 'horizon'), with the group's share of P2P."""
    scored = add_periods(scored)
    if by == "horizon":
        scored["horizon"] = (scored["h"] // 30 * 30).astype(int).astype(str) + "+ days"
    rows = {}
    for group, part in scored.groupby(by):
        rows[group] = {"share of P2P %": 100 * part["p2p"].sum() / scored["p2p"].sum(),
                       "model WMAPE %": wmape(part["p2p_hat"], part["p2p"]),
                       "blend WMAPE %": wmape(part["recent + last year blend"], part["p2p"]),
                       "model bias %": bias(part["p2p_hat"], part["p2p"])}
    return pd.DataFrame(rows).T


# =====================================================================
# Validation and test
# =====================================================================

def validation_scores(force=False):
    def build():
        flights = load_flights()
        trained = flight_train.load_validation_model()
        origins = pd.date_range(config.FLIGHT_VALIDATION_TRAIN_END + pd.Timedelta(days=1), config.FLIGHT_VALIDATION_END, freq="7D")
        scored = flight_train.forecast(trained, flights, origins, end=config.FLIGHT_VALIDATION_END)
        return {"scored": scored, "accuracy": accuracy_by_level(scored), "forecasts": len(origins)}
    return cache.cached("stage2/eval_validation", build, force=force)


def test_scores(force=False):
    def build():
        flights = load_flights()
        trained = flight_train.load_test_model()
        origin = config.FLIGHT_TEST_TRAIN_END + pd.Timedelta(days=1)
        scored = flight_train.forecast(trained, flights, [origin], end=flights["date"].max())
        monthly = add_periods(scored).groupby("month")[["p2p", "p2p_hat", "same as last year"]].sum()
        monthly["model vs actual %"] = 100 * (monthly["p2p_hat"] / monthly["p2p"] - 1)
        return {"scored": scored, "accuracy": accuracy_by_level(scored), "monthly": monthly}
    return cache.cached("stage2/eval_test", build, force=force)


# =====================================================================
# Routes the model has never seen
# =====================================================================

NEW_ROUTE_CUTOFFS = [pd.Timestamp(d) for d in ["2023-12-31", "2024-06-30", "2024-12-31", "2025-06-30"]]
NEW_ROUTE_DAYS = 90               # score the first 90 days after launch (and the first 30)
MIN_P2P_PER_FLOWN_DAY = 20        # leave out routes too small to matter
REGULAR_SHARE_OF_DAYS = 0.33      # "regular" = flew on at least a third of its first days; else "sporadic"


def find_launches(flights):
    """
    Routes whose FIRST flight in the data comes at least 120 days after it starts (so they are new, not just
    the start of the data) and at least 30 days before it ends. One row per launch: route, launch date, the
    days flown and P2P per flown day in the first 90 days, and kind (regular / sporadic).
    """
    flown = flights[flights["operational"] == 1]
    first_flight = flown.groupby("route")["date"].min()
    data_start, data_end = flights["date"].min(), flights["date"].max()

    rows = []
    for route, launch in first_flight.items():
        if launch < data_start + pd.Timedelta(days=120) or launch > data_end - pd.Timedelta(days=30):
            continue
        window_end = launch + pd.Timedelta(days=NEW_ROUTE_DAYS - 1)
        first_days = flown[(flown["route"] == route) & (flown["date"] <= window_end)]
        days_available = min(NEW_ROUTE_DAYS, (data_end - launch).days + 1)
        rows.append({"route": route, "launch": launch, "airline": first_days["airline"].iloc[0],
                     "country": first_days["country"].iloc[0], "days_flown": len(first_days),
                     "days_available": days_available,
                     "p2p_per_flown_day": first_days["p2p"].sum() / len(first_days)})
    launches = pd.DataFrame(rows)
    launches = launches[launches["p2p_per_flown_day"] >= MIN_P2P_PER_FLOWN_DAY].copy()
    is_regular = launches["days_flown"] >= REGULAR_SHARE_OF_DAYS * launches["days_available"]
    launches["kind"] = np.where(is_regular, "regular", "sporadic")
    return launches.sort_values("launch").reset_index(drop=True)


def airline_country_average(rows, flights, cutoff):
    """Baseline: the same airline's load factor x P2P share on its OTHER routes from the same country, up to
    the cutoff; the airline's overall rates where it has none there."""
    flown = flights[(flights["operational"] == 1) & (flights["date"] <= cutoff)]
    per_pair = flown.groupby(["airline", "country"])[["seats", "pax", "p2p"]].sum()
    per_pair["ratio"] = per_pair["p2p"] / per_pair["seats"]                  # = load factor x P2P share
    per_airline = flown.groupby("airline")[["seats", "p2p"]].sum()
    per_airline["ratio"] = per_airline["p2p"] / per_airline["seats"]

    keys = list(zip(rows["airline"], rows["country"]))
    ratio = pd.Series([per_pair["ratio"].get(key, np.nan) for key in keys], index=rows.index)
    ratio = ratio.fillna(rows["airline"].map(per_airline["ratio"]))
    ratio = ratio.fillna(per_airline["ratio"].median())
    return ratio * rows["seats"]


def new_route_forecasts(anchored=False, force=False):
    """For each cutoff: train on every route up to the cutoff, then forecast each route launched in the next
    6 months from its launch day, for its first 90 days. One row per forecast route-day."""
    def build():
        flights = load_flights()
        launches = find_launches(flights)
        pieces = []
        for i, cutoff in enumerate(NEW_ROUTE_CUTOFFS):
            until = NEW_ROUTE_CUTOFFS[i + 1] if i + 1 < len(NEW_ROUTE_CUTOFFS) else flights["date"].max()
            batch = launches[(launches["launch"] > cutoff) & (launches["launch"] <= until)]
            print(f"cutoff {cutoff.date()}: {len(batch)} launches")
            trained = cache.cached(f"stage2/new_routes/model_{cutoff.date()}_{'anchored' if anchored else 'direct'}",
                                   lambda: flight_train.train_flight_model(flights, cutoff, config.SIMULATOR_HORIZON,
                                                                           anchored=anchored))
            for _, launch in batch.iterrows():
                end = launch["launch"] + pd.Timedelta(days=NEW_ROUTE_DAYS - 1)
                scored = flight_train.forecast(trained, flights, [launch["launch"]], end=end, routes={launch["route"]})
                scored["airline + country average"] = airline_country_average(scored, flights, cutoff)
                scored["cutoff"] = cutoff
                scored["kind"] = launch["kind"]
                pieces.append(scored)
        return pd.concat(pieces, ignore_index=True)
    name = f"stage2/eval_new_routes_{'anchored' if anchored else 'direct'}"
    return cache.cached(name, build, force=force)


def new_route_scores(scored, days=NEW_ROUTE_DAYS):
    """
    Per group (all / regular / sporadic): the error of each route's TOTAL P2P over its first `days` days
    (what a planner reads), the route x day error, and bias, for the model and the two airline baselines.
    """
    first = scored[scored["h"] < days]
    predictors = {"model": "p2p_hat", "airline average": "airline average",
                  "airline + country average": "airline + country average"}
    table = {}
    for group in ["all", "regular", "sporadic"]:
        part = first if group == "all" else first[first["kind"] == group]
        totals = part.groupby("route")[["p2p"] + list(predictors.values())].sum()
        for name, column in predictors.items():
            table[(group, name)] = {"routes": len(totals),
                                    f"route total, first {days} days, WMAPE %": wmape(totals[column], totals["p2p"]),
                                    "route x day WMAPE %": wmape(part[column], part["p2p"]),
                                    "bias %": bias(part[column], part["p2p"])}
    return pd.DataFrame(table).T
