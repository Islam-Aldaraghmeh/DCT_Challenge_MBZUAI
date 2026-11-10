"""
Stage 2 - training the flight model: which routes, which cutoff, which horizon. Every trained model is cached.

    validation model   regular routes, trained to 31 Dec 2024; scored on a forecast every week of Jan - Sep 2025
    test model         regular routes, trained to 30 Sep 2025; scored on one forecast made 1 Oct 2025 (to Feb 2026)
    simulator model    ALL routes, trained to 31 Jul 2025 (the hotel data's end); used by the simulator

"Regular" routes (validation / test): flew at least 120 days and carried at least 30 P2P per flown day in the
year before the cutoff. They carry about 95% of P2P; irregular, tiny and charter-like routes are left out of
the scored models because their errors would dominate without saying anything about the model. The simulator
model keeps every route, because a planner may edit any of them.

New routes (no history at the forecast date) go through the model's cold-start path: it still sees the schedule
(seats, weekdays, flights per week) and the calendar, and that beats a plain reference level by half the error on real
launches (weeks 1-8 of 183 launch cases over the 7 full back-tests, 7 Nov 2026: WMAPE 22.5 vs 46.7 for "P2P per seat
of the same city's other airline / the same country's routes"). It ran 15% high on those launches, so NEW_ROUTE_FACTOR
corrects it (held out by back-test date: bias 0, error unchanged). After the factor, a launch's first 8 weeks came in
at 0.5-1.6 of the forecast (80% range): that is a new route's range. Routes that come back after a pause have
history, so they are not new.

A trained model is a dict: model, codes, profiles (for the airline-average baseline), routes, cutoff, horizon.
    trained = load_test_model()
    rows = forecast(trained, flights, origins=[pd.Timestamp("2025-10-01")], end=pd.Timestamp("2026-02-28"))
    rows = apply_route_overrides(rows, {"Kuwait | Kuwait | Jazeera Airways": {"load_factor": 0.75}})   # planner
"""
import pandas as pd

import cache
import config
from stage1_load.load_flights import load_flights
from stage2_flights import flight_features
from stage2_flights.airlines import airline_profiles
from stage2_flights.flight_baselines import all_baselines
from stage2_flights.flight_model import MAX_LOAD_FACTOR, FlightModel

TRAIN_STRIDE = 15                 # days between training forecast days (not a multiple of 7: they rotate through weekdays)
REGULAR_MIN_DAYS_FLOWN = 120      # in the year before the cutoff
REGULAR_MIN_P2P_PER_DAY = 30      # P2P passengers per flown day, same year
ROUTE_OVERRIDES = {"load_factor": ("lf_hat", MAX_LOAD_FACTOR), "p2p_share": ("share_hat", 1.0)}   # key: (column, max)
NEW_ROUTE_FACTOR = 0.87           # the model's P2P for a route with no history, corrected: it ran 15% high on real launches
NEW_ROUTE_RANGE = (0.5, 1.6)      # actual / corrected forecast over a launch's first 8 weeks, 10th-90th percentile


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


def train_flight_model(flights, cutoff, horizon, routes=None, exclude_routes=()):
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

    model = FlightModel().fit(rows)
    return {"model": model, "codes": codes, "profiles": profiles, "routes": routes, "cutoff": cutoff,
            "horizon": horizon}


def forecast(trained, flights, origins, end=None, routes=None, tables=None, new_route_factor=NEW_ROUTE_FACTOR):
    """
    Forecasts from each origin for the model's horizon (not past `end`), with every baseline next to them.
    routes: forecast these routes (default: the routes the model was trained on; every route if it was
    trained on all).
    tables: the feature tables to use (default: the cached ones of the stage 1 grid). A scenario passes the
    tables patched for its edited routes (flight_features.replace_routes) together with its edited `flights`.
    new_route_factor: the cold-start correction (NEW_ROUTE_FACTOR, measured); a planner may replace it.
    """
    if routes is None:
        routes = trained["routes"]
    if tables is None:
        tables = flight_features.load_tables(flights)
    rows = flight_features.build_rows(flights, tables, origins, trained["horizon"], trained["codes"],
                                      max_target_date=end, routes=routes)
    predictions = trained["model"].predict(rows)
    new_route = rows["route_age"].isna().to_numpy()          # never flew before the forecast date
    for column in ["lf_hat", "ratio_hat", "p2p_hat"]:
        predictions.loc[new_route, column] = predictions.loc[new_route, column] * new_route_factor
    baselines = all_baselines(rows, trained["profiles"])
    return pd.concat([rows, predictions, baselines], axis=1)


def apply_route_overrides(rows, overrides):
    """
    A planner's own rates for some routes, mostly new ones (the model can only guess a route's first months from its
    airline, city and schedule). `rows`: forecast(...) output. For example
        {"Kuwait | Kuwait | Jazeera Airways":   {"load_factor": 0.75},
         "India | Delhi | Air India Express":   {"load_factor": {"2025-12": 0.55, "2026-01": 0.70}, "p2p_share": 0.9}}
    A number applies to every forecast day of the route; a {"YYYY-MM": value} dict only to those months (a ramp-up),
    the other months keep the model's rate. "start" / "end" (YYYY-MM-DD) in the override limit it to those days
    (the days of the planner's edit). lf_hat / share_hat are replaced and ratio_hat / p2p_hat recomputed.
    """
    rows = rows.copy()
    month = rows["date"].dt.strftime("%Y-%m")
    for route, override in overrides.items():
        on_route = rows["route"] == route
        if not on_route.any():
            raise ValueError(f"route override {route!r}: not in the forecast (names look like 'Country | City | Airline')")
        if override.get("start") is not None:
            on_route = on_route & (rows["date"] >= pd.Timestamp(override["start"]))
        if override.get("end") is not None:
            on_route = on_route & (rows["date"] <= pd.Timestamp(override["end"]))
        if not on_route.any():
            raise ValueError(f"route override {route!r}: no forecast days between its start and end")
        unknown_keys = set(override) - set(ROUTE_OVERRIDES) - {"start", "end"}
        if unknown_keys:
            raise ValueError(f"route override {route!r}: unknown keys {sorted(unknown_keys)}; use {list(ROUTE_OVERRIDES)}")

        for key, (column, largest) in ROUTE_OVERRIDES.items():
            value = override.get(key)
            if value is None:
                continue
            if isinstance(value, dict):
                by_month = value
            else:
                by_month = {one_month: value for one_month in month[on_route].unique()}
            for one_month, rate in by_month.items():
                if not 0 <= rate <= largest:
                    raise ValueError(f"route override {route!r}: {key} must be between 0 and {largest}")
                in_month = on_route & (month == one_month)
                if not in_month.any():
                    raise ValueError(f"route override {route!r}: no forecast days in {one_month!r} (use 'YYYY-MM')")
                rows.loc[in_month, column] = float(rate)

        rows.loc[on_route, "ratio_hat"] = rows.loc[on_route, "lf_hat"] * rows.loc[on_route, "share_hat"]
        rows.loc[on_route, "p2p_hat"] = rows.loc[on_route, "ratio_hat"] * rows.loc[on_route, "seats"]
    return rows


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
