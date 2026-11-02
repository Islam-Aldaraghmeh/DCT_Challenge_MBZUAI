"""
Stage 3 - hotels: the seasonal naive forecast, and the reconciliation that fixes the level of the "nothing known"
arrivals forecast. The result is the simulator's baseline arrivals.

Why: the tree model (hotel_arrivals_model.py) is the best forecast per nationality and day, but its TOTAL drifts
(international -5.7% over the Aug 2025 - Feb 2026 test window). The seasonal naive - the same weekday a year
earlier x the series' recent year-on-year trend - is poor per nationality but its total is at the right level
(international monthly total 3.8% vs the model's 10.1% on the test window).

Reconciliation: on every day, each segment's forecasts (international / DOMESTIC) are scaled by one factor so the
segment's total = the average of the model's total and the naive's total. The nationality mix stays the model's.
Only arrivals are scaled; same-day guests stay the model's (kept as in the reference; same-day guests are a small
part of arrivals).

    naive = seasonal_naive(grid, origin, dates)          # [dates x series]
    reconciled = reconcile(forecast, grid, origin)
    baseline = baseline_arrivals()                        # cached: the simulator's baseline
"""
import numpy as np
import pandas as pd

import cache
import config
from stage1_load.load_hotels import load_train
from stage3_hotels.hotel_arrivals_model import nothing_known_forecast

TREND_CLIP = (0.7, 1.4)           # the same cap as everywhere: one odd month cannot swing the forecast
NAIVE_WEIGHT = 0.5                # share of the naive in each segment's daily total
DAY = pd.Timedelta(days=1)


def published_arrivals(grid, origin):
    """[days x series] arrivals before the origin; NaN on unpublished days."""
    known = grid[grid["date"] < origin]
    arrivals = known.pivot_table(index="date", columns="series", values="arrivals").asfreq("D")
    observed = known.pivot_table(index="date", columns="series", values="observed").asfreq("D")
    observed = observed.reindex(arrivals.index).fillna(0).astype(bool)
    return arrivals.where(observed)


def seasonal_naive(grid, origin, dates):
    """
    [dates x series] arrivals, using only days before `origin`:
        the same weekday 364 days earlier
        (if that day was unpublished: the mean of the published days in the week around it;
         if none: the series' mean over the 28 days before the origin)
        x trend = arrivals over the 28 days before the origin / the same 28 days a year earlier, clipped.
    """
    origin = pd.Timestamp(origin)
    arrivals = published_arrivals(grid, origin)

    recent = arrivals.loc[origin - 28 * DAY:origin - DAY]
    year_ago = arrivals.loc[origin - 392 * DAY:origin - 365 * DAY]
    trend = recent.mean() / year_ago.mean()
    trend = trend.clip(TREND_CLIP[0], TREND_CLIP[1]).fillna(1.0)

    dates = pd.DatetimeIndex(dates)
    last_year = dates - 364 * DAY
    same_day_last_year = arrivals.reindex(last_year)
    week_around = arrivals.rolling(7, center=True, min_periods=1).mean().reindex(last_year)

    naive = same_day_last_year.fillna(week_around)
    naive = naive.fillna(recent.mean().fillna(0.0))
    naive.index = dates
    return naive * trend


def reconcile(forecast, grid, origin, column="arrivals_hat", weight=NAIVE_WEIGHT):
    """
    forecast: one row per (series, date) from one origin. Returns a copy where `column` is scaled per segment
    and day so the segment's total = (1 - weight) x the forecast's total + weight x the naive's total.
    """
    dates = pd.DatetimeIndex(sorted(forecast["date"].unique()))
    naive = seasonal_naive(grid, origin, dates)
    model = forecast.pivot_table(index="date", columns="series", values=column).reindex(dates)

    domestic = [name for name in model.columns if name == "DOMESTIC"]
    international = [name for name in model.columns if name != "DOMESTIC"]

    factor_of_series = {}
    for segment in [domestic, international]:
        if not segment:
            continue
        model_total = model[segment].sum(axis=1)
        naive_total = naive.reindex(columns=segment).fillna(0.0).sum(axis=1)
        target_total = (1 - weight) * model_total + weight * naive_total
        factor = (target_total / model_total.where(model_total > 0)).fillna(1.0)
        for name in segment:
            factor_of_series[name] = factor

    factors = []
    for name, date in zip(forecast["series"], forecast["date"]):
        if name in factor_of_series:
            factors.append(factor_of_series[name].get(date, 1.0))
        else:
            factors.append(1.0)

    reconciled = forecast.copy()
    reconciled[column] = forecast[column].to_numpy() * np.array(factors)
    return reconciled


def baseline_arrivals(force=False):
    """The simulator's baseline: arrivals (reconciled) and same-day guests per series and day, 213 days from
    1 Aug 2025, with nothing known about flights."""
    def build():
        hotel = load_train()
        origin = config.HOTEL_TRAIN_END + pd.Timedelta(days=1)
        forecast = nothing_known_forecast()
        reconciled = reconcile(forecast, hotel, origin)
        baseline = reconciled.rename(columns={"arrivals_hat": "arrivals", "same_day_hat": "same_day"})
        return baseline[["series", "date", "arrivals", "same_day"]]
    return cache.cached("stage3/baseline_arrivals", build, force=force)
