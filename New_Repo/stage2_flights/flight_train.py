"""
Stage 2 - training the flight model: which routes, which cutoff, which horizon. Every trained model is cached.

    validation model   regular routes, trained to 31 Dec 2024; scored on a forecast every week of Jan - Sep 2025
    test model         regular routes, trained to 30 Sep 2025; scored on one forecast made 1 Oct 2025 (to Feb 2026)
    simulator model    ALL routes, trained to 31 Jul 2025 (the hotel data's end); used by the simulator

"Regular" routes (validation / test): flew at least 120 days and carried at least 30 P2P per flown day in the
year before the cutoff. They carry about 95% of P2P; irregular, tiny and charter-like routes are left out of
the scored models because their errors would dominate without saying anything about the model. The simulator
model keeps every route, because a planner may edit any of them.

A trained model is a dict: model, codes, routes, cutoff, horizon, anchored (and profiles, for new routes).
    trained = load_test_model()
    rows = forecast(trained, flights, origins=[pd.Timestamp("2025-10-01")], end=pd.Timestamp("2026-02-28"))
"""
import pandas as pd

import cache
import config
from stage1_load.load_flights import load_flights
from stage2_flights import flight_features
from stage2_flights.airlines import airline_profiles
from stage2_flights.flight_baselines import all_baselines
from stage2_flights.flight_model import FlightModel

TRAIN_STRIDE = 15                 # days between training forecast days (not a multiple of 7: they rotate through weekdays)
REGULAR_MIN_DAYS_FLOWN = 120      # in the year before the cutoff
REGULAR_MIN_P2P_PER_DAY = 30      # P2P passengers per flown day, same year


def select_regular_routes(flights, cutoff):
    """Routes that flew regularly with real volume in the 365 days up to the cutoff. Returns (set, table)."""
    cutoff = pd.Timestamp(cutoff)
    year = flights[(flights["date"] > cutoff - pd.Timedelta(days=365)) & (flights["date"] <= cutoff)]

    per_route = year.groupby("route").agg(days_flown=("operational", "sum"), p2p=("p2p", "sum"))
    per_route = per_route[per_route["days_flown"] > 0].copy()
    per_route["p2p_per_day_flown"] = per_route["p2p"] / per_route["days_flown"]
    per_route["regular"] = ((per_route["days_flown"] >= REGULAR_MIN_DAYS_FLOWN)
                            & (per_route["p2p_per_day_flown"] >= REGULAR_MIN_P2P_PER_DAY))

    regular = set(per_route.index[per_route["regular"]])
    return regular, per_route.sort_values("p2p", ascending=False)


def train_flight_model(flights, cutoff, horizon, routes=None, exclude_routes=(), anchored=False):
    """
    Train on forecast days every 15 days up to the cutoff, with targets up to the cutoff only.
    routes:          train on these routes only (None = every route)
    exclude_routes:  routes hidden from everything the model learns from (rows, codes, profiles)
    """
    cutoff = pd.Timestamp(cutoff)
    known = flights[~flights["route"].isin(exclude_routes)]
    if routes is not None:
        known = known[known["route"].isin(routes)]

    tables = flight_features.load_tables(flights)
    codes = flight_features.learn_category_codes(known, cutoff)
    profiles = airline_profiles(known, cutoff)

    origins = flight_features.forecast_days(flights, flights["date"].min(), cutoff, stride=TRAIN_STRIDE)
    rows = flight_features.build_rows(flights, tables, origins, horizon, codes, max_target_date=cutoff,
                                      routes=routes, exclude_routes=exclude_routes)
    rows = flight_features.add_cold_start_rows(rows)
    print(f"training rows: {len(rows):,} ({rows['route'].nunique()} routes, {len(origins)} forecast days)")

    model = FlightModel(anchored=anchored).fit(rows, profiles)
    return {"model": model, "codes": codes, "profiles": profiles, "routes": routes, "cutoff": cutoff,
            "horizon": horizon, "anchored": anchored}


def forecast(trained, flights, origins, end=None, routes=None):
    """
    Forecasts from each origin for the model's horizon (not past `end`), with every baseline next to them.
    routes: forecast these routes (default: the routes the model was trained on; every route if it was
    trained on all).
    """
    if routes is None:
        routes = trained["routes"]
    tables = flight_features.load_tables(flights)
    rows = flight_features.build_rows(flights, tables, origins, trained["horizon"], trained["codes"],
                                      max_target_date=end, routes=routes)
    predictions = trained["model"].predict(rows)
    baselines = all_baselines(rows, trained["profiles"])
    return pd.concat([rows, predictions, baselines], axis=1)


# =====================================================================
# The three trained models (cached)
# =====================================================================

def load_validation_model(force=False):
    def build():
        flights = load_flights()
        routes, _ = select_regular_routes(flights, config.FLIGHT_VALIDATION_TRAIN_END)
        return train_flight_model(flights, config.FLIGHT_VALIDATION_TRAIN_END, config.FLIGHT_TEST_HORIZON, routes=routes)
    return cache.cached("stage2/model_validation", build, force=force)


def load_test_model(force=False):
    def build():
        flights = load_flights()
        routes, _ = select_regular_routes(flights, config.FLIGHT_TEST_TRAIN_END)
        return train_flight_model(flights, config.FLIGHT_TEST_TRAIN_END, config.FLIGHT_TEST_HORIZON, routes=routes)
    return cache.cached("stage2/model_test", build, force=force)


def load_simulator_model(force=False):
    def build():
        flights = load_flights()
        return train_flight_model(flights, config.HOTEL_TRAIN_END, config.SIMULATOR_HORIZON, routes=None)
    return cache.cached("stage2/model_simulator", build, force=force)
