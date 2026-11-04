"""
Stage 4 - the link: the table the bridge learns from (bridge.py). One row per (nationality, forecast day, target
day): what the hotel model got wrong, next to how far the nationality's own country's flights were from normal.

    residual  = actual arrivals - the hotel model's forecast (out of sample: the model never saw that day)
    own_0     = the own country's P2P surprise on the target day   (actual P2P - normal, country_p2p.py)
    own_1     = the same on the day before the target day           (passengers who check in the next day)

How: the stage 3 arrivals model (international) is refitted on hotel data up to each of 5 dates (Mar 2024 -
Mar 2025). From each refit to the next, it forecasts the next 30 days once a week. The normal P2P uses the trend
known on the forecast day, like the hotel model. If extra passengers bring guests, the hotel model (which knows
nothing about flights) misses them, and the residual moves with own_0 / own_1.

    table = load_bridge_table()      # cached: stage4/bridge_table

Rows are kept as in the reference: unpublished hotel days count as 0 arrivals (the grid's fill) - they are
rare for the nationalities with flights.
"""
import numpy as np
import pandas as pd

import cache
from stage1_load.load_flights import load_flights
from stage1_load.load_hotels import load_train
from stage3_hotels import hotel_arrivals_features
from stage3_hotels import hotel_arrivals_model
from stage4_link.country_p2p import country_daily_p2p, normal_p2p
from stage4_link.regions import own_countries

REFITS = ["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31", "2025-03-31"]
HORIZON = 30                      # days ahead of each forecast: short, so the hotel model is at its best
FORECAST_EVERY = "7D"             # one forecast a week
TRAIN_STRIDE = 7                  # days between the training forecast days of each refit
DAY = pd.Timedelta(days=1)


def hotel_errors(hotel, refits=REFITS, end=None):
    """Out-of-sample forecasts of every international series: one model per refit, forecasting weekly until
    the next refit (the last one until `end`, default: the hotel data's end). Targets after `end` are not used.
    Returns series, origin, date, arrivals, arrivals_hat."""
    international = hotel_arrivals_model.segment_of(hotel, "international")
    if end is None:
        end = international["date"].max()
    end = pd.Timestamp(end)
    parts = []
    for i, refit in enumerate(refits):
        refit = pd.Timestamp(refit)
        if i + 1 < len(refits):
            stop = pd.Timestamp(refits[i + 1])
        else:
            stop = end
        origins = pd.date_range(refit + DAY, stop, freq=FORECAST_EVERY)

        trained = hotel_arrivals_model.train_arrivals_model(international, refit, HORIZON, stride=TRAIN_STRIDE)
        rows = hotel_arrivals_features.build_rows(international, trained["codes"], origins.min(), origins.max(),
                                                  HORIZON, stride=1, max_target_date=end)
        rows = rows[rows["origin"].isin(origins)].reset_index(drop=True)
        forecast = trained["model"].predict(rows)
        part = rows[["series", "origin", "date", "arrivals"]].copy()
        part["arrivals_hat"] = forecast["arrivals_hat"].to_numpy()
        parts.append(part)
        print(f"refit {refit.date()}: {len(origins)} forecasts")
    return pd.concat(parts, ignore_index=True)


def own_surprise(daily, rows, own, lag):
    """For each row: its nationality's own-country P2P surprise `lag` days before the target day, with the
    normal as known on the row's forecast day. 0 for nationalities without flights and after the flight data."""
    surprise = np.zeros(len(rows))
    country_of_row = rows["series"].map(own)
    for country in country_of_row.dropna().unique():
        mine = (country_of_row == country).to_numpy()
        days = pd.DatetimeIndex(rows.loc[mine, "date"]) - lag * DAY
        origins = pd.DatetimeIndex(rows.loc[mine, "origin"])
        actual = daily[country].reindex(days).to_numpy()
        normal = normal_p2p(daily[[country]], origins, days)[country].to_numpy()
        surprise[mine] = np.nan_to_num(actual - normal)
    return surprise


def build_bridge_table(hotel, flights, refits=REFITS, end=None):
    """The table, from any hotel and flight data, refit dates and last target day (see hotel_errors)."""
    daily = country_daily_p2p(flights)
    table = hotel_errors(hotel, refits, end)
    own = own_countries(daily.columns, set(table["series"]))
    table["own_0"] = own_surprise(daily, table, own, lag=0)
    table["own_1"] = own_surprise(daily, table, own, lag=1)
    table["country"] = table["series"].map(own)
    table["residual"] = table["arrivals"] - table["arrivals_hat"]
    return table


def load_bridge_table(force=False):
    """The stage 4 table: all 5 refits, hotel data to 31 Jul 2025."""
    def build():
        return build_bridge_table(load_train(), load_flights())
    return cache.cached("stage4/bridge_table", build, force=force)
