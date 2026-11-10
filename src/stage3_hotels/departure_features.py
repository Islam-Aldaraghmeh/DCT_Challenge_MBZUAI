"""
Stage 3 - hotels: what the departure model sees when it predicts the departure rate of one nationality on
one day. Used to train the model (on real days) and to roll guests forward (on forecast days).

One row per (day, nationality), from:
    tables      HotelTables (hotel_tables.py)
    days        row numbers of the days being predicted
    origins     row numbers of the forecast start of each row (the day the forecast was made from)
    overnight   guests carried in that night: real during training, the model's own figure in a forecast
    series      column numbers of the nationality of each row

Features (in this order; the reference's order, so its trees can be reproduced without d_f1):
    nationality                    the series' column number (categorical)
    log_overnight                  log(1 + guests carried in): the size of the house
    days_ahead                     days since the forecast start
    arrived_1d_ago .. 7d_ago       overnight arrivals k days ago, as a share of the guests carried in
    arrived_8_14d_ago              the same, summed over 8-14 days ago
    arrived_15_28d_ago             the same, summed over 15-28 days ago
    days_of_arrivals_in_house      guests carried in / average daily overnight arrivals of the last week
                                   (about how many days of arrivals are still in house: long stays -> high)
    arrivals_today                 overnight arrivals today, as a share of the guests carried in
    same_day_yesterday             same-day guests yesterday, as a share of the guests carried in
    weekday_rate_before_start      the nationality's departure rate on this weekday over the 8 weeks before
                                   the forecast start (known when the forecast is made)
    calendar                       d_eid_adha, d_eid_fitr, d_ramadan, dow, doy, in_ramadan, month
    d_f1                           days to the nearest Abu Dhabi Grand Prix race day (+-10). Added after the
                                   reference: on 6 past 212-day forecasts it cut the total-guests error 3.04 -> 2.99
                                   and the bias +0.45% -> +0.22%; in the 2024 race week, total guests 7.2 -> 6.2
                                   and 7.7 -> 5.5 (forecasts from 1 Aug and 1 Nov 2024). The arrivals model does
                                   not use it: there the gain was within noise.

Why "who arrived when": a guest who checked in yesterday rarely leaves today; one who came 5 days ago often
does. The shares tell the model how fresh the house is.
"""
import numpy as np
import pandas as pd

# the reference's columns (in its order), then the Abu Dhabi F1 race (added 3 Nov 2026: fans leave on the Monday)
CALENDAR_COLUMNS = ["d_eid_adha", "d_eid_fitr", "d_ramadan", "dow", "doy", "in_ramadan", "month", "d_f1"]


def feature_names():
    names = ["nationality", "log_overnight", "days_ahead"]
    for k in range(1, 8):
        names.append(f"arrived_{k}d_ago")
    names += ["arrived_8_14d_ago", "arrived_15_28d_ago", "days_of_arrivals_in_house",
              "arrivals_today", "same_day_yesterday", "weekday_rate_before_start"]
    names += CALENDAR_COLUMNS
    return names


def departure_features(tables, days, origins, overnight, series):
    days = np.asarray(days)
    origins = np.asarray(origins)
    overnight = np.asarray(overnight, float)
    series = np.asarray(series)

    # shares are taken of at least 1 guest, so an empty house does not divide by zero
    house = np.maximum(overnight, 1.0)
    pick = np.arange(len(days))                       # row k of a window sum belongs to rows' k-th series

    # the columns are collected in a dict and made into one DataFrame at the end: the roll calls this once per
    # day, and adding 24 columns one by one to a DataFrame cost more than the trees did
    features = {}
    features["nationality"] = series.astype(float)
    features["log_overnight"] = np.log1p(np.maximum(overnight, 0))
    features["days_ahead"] = (days - origins).astype(float)

    for k in range(1, 8):
        features[f"arrived_{k}d_ago"] = tables.overnight_arrivals[days - k, series] / house

    arrived_8_14 = tables.overnight_arrivals_between(days, 8, 14)[pick, series]
    arrived_15_28 = tables.overnight_arrivals_between(days, 15, 28)[pick, series]
    features["arrived_8_14d_ago"] = arrived_8_14 / house
    features["arrived_15_28d_ago"] = arrived_15_28 / house

    last_week_per_day = tables.overnight_arrivals_between(days, 1, 7)[pick, series] / 7
    features["days_of_arrivals_in_house"] = overnight / np.maximum(last_week_per_day, 1)

    features["arrivals_today"] = tables.overnight_arrivals[days, series] / house
    features["same_day_yesterday"] = tables.same_day[days - 1, series] / house

    weekday = tables.dates.dayofweek.to_numpy()[days]
    features["weekday_rate_before_start"] = tables.weekday_rate[origins, series, weekday]

    calendar = tables.calendar.iloc[days]
    for column in CALENDAR_COLUMNS:
        features[column] = calendar[column].to_numpy(float)

    return pd.DataFrame(features, index=pick)[feature_names()]
