"""
Stage 2 - flight features: the stage 1 route grid -> the table the flight model learns from.

One row = (route, forecast day "origin", target day "date") for every target day in the next `horizon` days on
which the route is scheduled to fly. h = date - origin.

    route identity     country / city / airline / route, as integer codes learned before the training cutoff
    schedule of date   seats, seat_rel, ops_week, business_share, first_share     (the planner's schedule: known)
    calendar of date   see calendar_features.py                                     (known)
    h                  days ahead                                                   (known)
    history            r_last ... naive_ratio: computed ONLY from days strictly before the origin
    targets            lf_target (load factor), share_target (P2P share), ratio_target (P2P per seat), p2p, pax

The leakage rule is the history rule: nothing about the origin day or later goes into a history feature.

How it is built - three lookup tables, then joins:
    history_table(flights)        per (route, day t): what is known at the START of day t
    target_day_table(flights)     per (route, day d): the schedule of d, last year around d, the targets
    same_weekday_table(flights)   per (route, day e): P2P per seat over e, e-7, ..., e-49 (8 same weekdays)
    build_rows(...)               origins x days ahead -> join the three tables and the calendar

The tables are cached for the stage 1 grid (training reuses them for 70+ forecast days). A scenario edits the
schedule of a few routes after the forecasting date: tables_for_routes builds the three tables for those routes
from the edited grid and replace_routes swaps them into a copy of the cached tables. Only the schedule columns
change (seats, ops_week, business_share, first_share, flies): the history is read at the origin and last year
361+ days back, both before any edit (Simulator/schedule.py refuses edits on or before the forecasting date).
"""
import numpy as np
import pandas as pd

import cache
from calendar_features import calendar_features

MIN_HISTORY_DAYS = 120      # the first forecast day is 120 days into the data, so every history window is real
MAX_HORIZON = 350           # last year's window (around date - 354) must end before the origin
TREND_CLIP = (0.7, 1.4)     # year-on-year trend used by the naive forecast: one odd month cannot swing it

CATEGORY_COLUMNS = ["country", "city", "airline", "route"]
MAX_CATEGORIES = 254        # the tree model handles at most 255 categories per column

SCHEDULE_FEATURES = ["seats", "seat_rel", "ops_week", "business_share", "first_share"]
CALENDAR_FEATURES = ["dow", "doy", "month", "d_eid_fitr", "d_eid_adha", "d_ramadan", "in_ramadan"]
HISTORY_FEATURES = [
    "r_last",           # P2P per seat on the last day the route flew before the origin
    "days_since_op",    # days from that day to the origin
    "r7", "r28", "r91", # P2P per seat over the last 7 / 28 / 91 days before the origin
    "lf28",             # load factor over the last 28 days
    "share28",          # P2P share of passengers over the last 28 days
    "ops28",            # share of the last 28 days the route flew
    "wd8",              # P2P per seat on the same weekday as the date, the last 8 of them before the origin
    "yoy364",           # P2P per seat in the week around date - 364 (same weekday last year)
    "yoy354",           # ... around date - 354 (one lunar year: lines up Ramadan and Eid)
    "yoy_trend",        # r28 / the same 28 days one year earlier
    "route_age",        # days since the route first flew (capped at 365)
    "naive_ratio",      # a strong simple forecast: average of wd8 and yoy364 x trend
]


def category_feature_names():
    return [f"{column}_code" for column in CATEGORY_COLUMNS]


def feature_names():
    """Every column the model sees, in order."""
    return category_feature_names() + SCHEDULE_FEATURES + CALENDAR_FEATURES + ["h"] + HISTORY_FEATURES


# =====================================================================
# Small helpers
# =====================================================================

def safe_ratio(numerator, denominator):
    """numerator / denominator, empty (NaN) where the denominator is 0 or missing."""
    result = numerator / denominator
    return result.where(denominator > 0)


def window_sum_before(series, days):
    """For each day t: the sum over the `days` days before t ([t - days, t - 1]). Empty if the data does not
    reach back that far. The grid has every calendar day, so rows are consecutive days."""
    return series.rolling(days, min_periods=days).sum().shift(1)


# =====================================================================
# Table 1: what is known at the start of each day
# =====================================================================

def history_for_one_route(route_days):
    """route_days: one route's grid rows, consecutive days. Returns the history columns for every day t."""
    flew = route_days["operational"] == 1
    seats = route_days["seats"].where(flew, 0.0)
    p2p = route_days["p2p"].where(flew, 0.0)
    pax = route_days["pax"].where(flew, 0.0)

    out = pd.DataFrame({"route": route_days["route"], "date": route_days["date"]})

    seats_28, p2p_28, pax_28 = window_sum_before(seats, 28), window_sum_before(p2p, 28), window_sum_before(pax, 28)
    out["r7"] = safe_ratio(window_sum_before(p2p, 7), window_sum_before(seats, 7))
    out["r28"] = safe_ratio(p2p_28, seats_28)
    out["lf28"] = safe_ratio(pax_28, seats_28)
    out["share28"] = safe_ratio(p2p_28, pax_28)

    # r91 accepts a shorter window at the very start of the data (forecast days start 120 days in, so in
    # practice the window is always full)
    seats_91 = seats.rolling(91, min_periods=1).sum().shift(1)
    p2p_91 = p2p.rolling(91, min_periods=1).sum().shift(1)
    out["r91"] = safe_ratio(p2p_91, seats_91)

    days_flown_28 = flew.astype(float).rolling(28, min_periods=1).sum().shift(1)
    out["ops28"] = days_flown_28 / 28
    out["days_flown_28"] = days_flown_28
    out["seats_per_flown_day_28"] = seats_28.fillna(0) / days_flown_28.clip(lower=1)     # used for seat_rel

    # the same 28 days one year earlier = r28 as it was 364 days ago
    r28_last_year = out["r28"].shift(364)
    out["yoy_trend"] = out["r28"] / r28_last_year

    # the last day the route flew before t
    ratio_on_flown_days = (p2p / seats.clip(lower=1)).where(flew)
    out["r_last"] = ratio_on_flown_days.ffill().shift(1)
    date_if_flown = route_days["date"].where(flew)
    last_flown_date = date_if_flown.ffill().shift(1)
    out["days_since_op"] = (route_days["date"] - last_flown_date).dt.days

    # age: days since the first day the route ever flew, if that is before t
    if flew.any():
        first_flight = route_days.loc[flew, "date"].min()
        age = (route_days["date"] - first_flight).dt.days.astype(float)
        out["route_age"] = age.where(age > 0).clip(upper=365)
    else:
        out["route_age"] = np.nan
    return out


def history_table(flights):
    """Per (route, day t): the history features known at the start of t (from days before t only)."""
    pieces = []
    for route, route_days in flights.groupby("route", sort=False):
        pieces.append(history_for_one_route(route_days.sort_values("date").reset_index(drop=True)))
    return pd.concat(pieces, ignore_index=True)


# =====================================================================
# Table 2: the target day itself
# =====================================================================

def target_day_for_one_route(route_days):
    """The schedule of each day, last year's P2P per seat around it, and the targets."""
    flew = route_days["operational"] == 1
    seats = route_days["seats"].where(flew, 0.0)
    p2p = route_days["p2p"].where(flew, 0.0)
    pax = route_days["pax"].where(flew, 0.0)
    seats_if_flying = seats.where(flew & (seats > 0))

    out = pd.DataFrame({"route": route_days["route"], "date": route_days["date"], "flies": flew & (seats > 0)})
    out["seats"] = seats
    out["business_share"] = route_days["business_seats"] / seats_if_flying
    out["first_share"] = route_days["first_seats"] / seats_if_flying
    out["ops_week"] = flew.astype(float).rolling(7, center=True, min_periods=1).sum()      # flights in [d-3, d+3]

    # last year: the 7 days d-367 .. d-361 (same weekday a year ago in the middle) and d-357 .. d-351 (lunar year)
    seats_7 = seats.rolling(7, min_periods=7).sum()
    p2p_7 = p2p.rolling(7, min_periods=7).sum()
    out["yoy364"] = safe_ratio(p2p_7.shift(361), seats_7.shift(361))
    out["yoy354"] = safe_ratio(p2p_7.shift(351), seats_7.shift(351))

    # targets (only meaningful on days the route flies)
    out["p2p"] = p2p
    out["pax"] = pax
    out["lf_target"] = pax / seats_if_flying
    out["share_target"] = safe_ratio(p2p, pax)
    out["ratio_target"] = p2p / seats_if_flying
    return out


def target_day_table(flights):
    pieces = []
    for route, route_days in flights.groupby("route", sort=False):
        pieces.append(target_day_for_one_route(route_days.sort_values("date").reset_index(drop=True)))
    return pd.concat(pieces, ignore_index=True)


# =====================================================================
# Table 3: the same weekday over the last 8 weeks
# =====================================================================

def same_weekday_for_one_route(route_days):
    """For each day e: P2P per seat summed over e, e-7, ..., e-49 (fewer at the start of the data)."""
    flew = route_days["operational"] == 1
    seats = route_days["seats"].where(flew, 0.0)
    p2p = route_days["p2p"].where(flew, 0.0)

    out = pd.DataFrame({"route": route_days["route"], "date": route_days["date"]})
    out["wd8_at"] = np.nan
    weekday = route_days["date"].dt.dayofweek
    for day in range(7):
        rows = weekday == day                 # one weekday: consecutive rows are 7 days apart
        seats_8 = seats[rows].rolling(8, min_periods=1).sum()
        p2p_8 = p2p[rows].rolling(8, min_periods=1).sum()
        out.loc[rows, "wd8_at"] = safe_ratio(p2p_8, seats_8)
    return out


def same_weekday_table(flights):
    pieces = []
    for route, route_days in flights.groupby("route", sort=False):
        pieces.append(same_weekday_for_one_route(route_days.sort_values("date").reset_index(drop=True)))
    return pd.concat(pieces, ignore_index=True)


def load_tables(flights, force=False):
    """The three lookup tables, cached (they only depend on the stage 1 grid)."""
    def build():
        return {"history": history_table(flights),
                "target_day": target_day_table(flights),
                "same_weekday": same_weekday_table(flights)}
    return cache.cached("stage2/feature_tables", build, force=force)


def tables_for_routes(flights, routes):
    """The three tables for `routes` only, built from the given (edited) grid."""
    subset = flights[flights["route"].isin(routes)]
    return {"history": history_table(subset),
            "target_day": target_day_table(subset),
            "same_weekday": same_weekday_table(subset)}


def replace_routes(tables, patch):
    """A copy of `tables` where every route present in `patch` takes its rows from `patch` (new routes are added)."""
    patched = {}
    for name in ["history", "target_day", "same_weekday"]:
        edited_routes = set(patch[name]["route"].unique())
        kept = tables[name][~tables[name]["route"].isin(edited_routes)]
        patched[name] = pd.concat([kept, patch[name]], ignore_index=True)
    return patched


# =====================================================================
# Category codes (learned before the training cutoff)
# =====================================================================

def learn_category_codes(flights, train_end, exclude_routes=()):
    """
    country / city / airline / route -> integer codes, from days flown up to train_end, without the excluded
    routes. Anything first seen later (a new route, a hidden route) gets no code: that is how the model sees
    a brand-new route.
    """
    flown = flights[(flights["operational"] == 1) & (flights["date"] <= pd.Timestamp(train_end))]
    flown = flown[~flown["route"].isin(exclude_routes)]
    codes = {}
    for column in CATEGORY_COLUMNS:
        values = sorted(flown[column].unique())
        if len(values) > MAX_CATEGORIES:
            raise ValueError(f"{column} has {len(values)} values; the tree model accepts at most {MAX_CATEGORIES}")
        codes[column] = {value: number for number, value in enumerate(values)}
    return codes


def apply_category_codes(rows, codes):
    rows = rows.copy()
    for column, mapping in codes.items():
        rows[f"{column}_code"] = rows[column].map(mapping).astype(float)     # unseen -> NaN
    return rows


# =====================================================================
# The rows
# =====================================================================

def forecast_days(flights, first, last, stride):
    """Forecast days ("origins") from first to last, every `stride` days, never earlier than 120 days in."""
    earliest = flights["date"].min() + pd.Timedelta(days=MIN_HISTORY_DAYS)
    start = max(pd.Timestamp(first), earliest)
    return pd.date_range(start, pd.Timestamp(last), freq=f"{stride}D")


def build_rows(flights, tables, origins, horizon, codes, max_target_date=None, complete_windows=False,
               routes=None, exclude_routes=()):
    """
    flights:          the stage 1 grid
    tables:           dict with the three tables: {"history", "target_day", "same_weekday"}
    origins:          forecast days (see forecast_days)
    horizon:          days ahead from each origin (target days origin .. origin + horizon - 1)
    codes:            from learn_category_codes
    max_target_date:  drop target days after this date (the training cutoff, when building training rows)
    complete_windows: keep only origins whose whole horizon fits before the end of the data / max_target_date
    routes:           keep only these routes (None = all)
    exclude_routes:   drop these routes entirely (held-out routes)
    """
    if horizon > MAX_HORIZON:
        raise ValueError(f"horizon must be at most {MAX_HORIZON}")
    last_date = flights["date"].max()
    if max_target_date is not None:
        last_date = min(last_date, pd.Timestamp(max_target_date))

    flying = tables["target_day"][tables["target_day"]["flies"]]
    if routes is not None:
        flying = flying[flying["route"].isin(routes)]
    flying = flying[~flying["route"].isin(exclude_routes)]

    pieces = []
    for origin in origins:
        window_end = origin + pd.Timedelta(days=horizon - 1)
        if complete_windows and window_end > last_date:
            continue
        in_window = flying[(flying["date"] >= origin) & (flying["date"] <= min(window_end, last_date))]
        rows = in_window.drop(columns="flies").copy()
        rows["origin"] = origin
        pieces.append(rows)
    if not pieces:
        return pd.DataFrame()
    rows = pd.concat(pieces, ignore_index=True)
    rows["h"] = (rows["date"] - rows["origin"]).dt.days

    # route description
    route_info = flights[["route", "country", "city", "airline"]].drop_duplicates("route")
    rows = rows.merge(route_info, on="route", how="left")

    # history as known at the origin
    history = tables["history"].rename(columns={"date": "origin"})
    rows = rows.merge(history, on=["route", "origin"], how="left")

    # same weekday: the 8 weeks ending at the last same-weekday day before the origin
    weeks_back = rows["h"] // 7 + 1
    rows["wd8_date"] = rows["date"] - pd.to_timedelta(7 * weeks_back, unit="D")
    same_weekday = tables["same_weekday"].rename(columns={"date": "wd8_date", "wd8_at": "wd8"})
    rows = rows.merge(same_weekday, on=["route", "wd8_date"], how="left").drop(columns="wd8_date")

    # schedule relative to recent weeks
    has_recent_flights = rows["days_flown_28"] > 0
    rows["seat_rel"] = (rows["seats"] / rows["seats_per_flown_day_28"].clip(lower=1)).where(has_recent_flights)

    # the naive forecast: average of the same weekday recently and last year x trend, with fallbacks
    trend = rows["yoy_trend"].fillna(1.0).clip(*TREND_CLIP)
    last_year_adjusted = rows["yoy364"] * trend
    naive = 0.5 * (rows["wd8"] + last_year_adjusted.fillna(rows["wd8"]))
    naive = naive.fillna(rows["r28"])
    naive = naive.fillna(rows["r91"])
    rows["naive_ratio"] = naive

    # calendar of the target day
    calendar = calendar_features(rows["date"]).reset_index(drop=True)
    rows = pd.concat([rows.reset_index(drop=True), calendar], axis=1)

    rows = apply_category_codes(rows, codes)
    rows["is_cold_start"] = 0

    # same order as the reference builder (route, then origin, then date): it decides which rows the
    # cold-start sample picks, so keeping it makes results reproducible
    rows = rows.sort_values(["country", "city", "airline", "origin", "date"]).reset_index(drop=True)

    # 32-bit floats halve the memory; the precision lost is far below what the model can resolve
    float_columns = rows.select_dtypes("float64").columns
    rows[float_columns] = rows[float_columns].astype(np.float32)
    return rows


def add_cold_start_rows(rows, fraction=0.15, seed=0, hide_city_fraction=0.5, hide_country_fraction=0.25):
    """
    Training only. Copies a random 15% of rows with all history removed (and the route code), so the model
    also learns to forecast a route it has never seen from its description and schedule alone. Half of the
    copies also hide the city (a new city for the airline), a quarter also the country (a new market).
    """
    rng = np.random.default_rng(seed)
    cold = rows.sample(frac=fraction, random_state=seed).copy()

    for column in HISTORY_FEATURES + ["seat_rel", "route_code"]:
        cold[column] = pd.Series(np.nan, index=cold.index, dtype=rows[column].dtype)

    hide_city = rng.random(len(cold)) < hide_city_fraction
    cold.loc[hide_city, "city_code"] = np.nan
    hide_country = hide_city & (rng.random(len(cold)) < hide_country_fraction / hide_city_fraction)
    cold.loc[hide_country, "country_code"] = np.nan

    cold["is_cold_start"] = 1
    return pd.concat([rows, cold], ignore_index=True)
