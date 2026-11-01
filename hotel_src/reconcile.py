"""
Level reconciliation of the "nothing known" arrivals forecast (research E11-B).

HotelGBM forecasts each nationality's arrivals from its own history. Per nationality and day it is the
most accurate forecast available, but its TOTAL drifts: -5.7% over the Aug 2025 - Feb 2026 test window
(international), +12% for residents in the 2024 back-test. The seasonal naive - the same weekday a year
earlier x each series' recent year-on-year trend - is poor per nationality but anchored at the right
level (test window, international monthly total: 3.8% vs the model's 10.1%).

The two are combined where each is strong: on every day, each segment's (international / domestic)
forecasts are scaled by one factor so that the segment's total equals the average of the model's total
and the seasonal naive's total (equal-weight forecast combination at the total level); the nationality
mix stays the model's. Checked on 13 back-test origins and on the test window: never materially worse
than the model, better at monthly totals in both (international 8.7 -> 7.2 and 10.1 -> 6.4; residents
13.3 -> 11.2 and 6.9 -> 6.7; all guests 7.4 -> 6.3 and 4.8 -> 3.9 WMAPE %).
"""
import numpy as np
import pandas as pd

TREND_CLIP = (0.7, 1.4)
WEIGHT = 0.5                      # share of the seasonal naive in the total
DAY = pd.Timedelta(days=1)


def seasonal_naive(grid, origin, dates):
    """
    [dates x series] arrivals known at `origin`: the same weekday a year earlier (the mean of the observed
    days d-367..d-361 if that day is unobserved; the series' mean over the 28 days before the origin if
    none), times the series' trend: arrivals over the 28 days before the origin / the same 28 days a year
    earlier, clipped to TREND_CLIP. grid: long hotel table (series, date, arrivals, observed).
    """
    origin = pd.Timestamp(origin)
    g = grid[grid["date"] < origin]
    A = g.pivot_table(index="date", columns="series", values="arrivals").asfreq("D")
    obs = g.pivot_table(index="date", columns="series", values="observed").asfreq("D").reindex(A.index).fillna(0).astype(bool)
    A = A.where(obs)
    recent, year_ago = A.loc[origin - 28 * DAY:origin - DAY], A.loc[origin - 392 * DAY:origin - 365 * DAY]
    trend = (recent.mean() / year_ago.mean()).clip(*TREND_CLIP).fillna(1.0)
    dates = pd.DatetimeIndex(dates)
    ly = dates - 364 * DAY
    exact = A.reindex(ly)
    around = A.rolling(7, center=True, min_periods=1).mean().reindex(ly)
    out = exact.fillna(around).fillna(recent.mean().fillna(0.0))
    out.index = dates
    return out * trend


def reconcile(forecast, grid, origin, column="arrivals", weight=WEIGHT):
    """
    forecast: long table (series, date, <column>) for one origin. Returns it with <column> rescaled per
    segment (DOMESTIC / international) and day so that the segment's total equals
    (1 - weight) x the forecast's total + weight x the seasonal naive's total.
    """
    f = forecast.copy()
    dates = pd.DatetimeIndex(sorted(f["date"].unique()))
    naive = seasonal_naive(grid, origin, dates)
    model = f.pivot_table(index="date", columns="series", values=column).reindex(dates)
    factor = {}
    for cols in ([c for c in model.columns if c == "DOMESTIC"], [c for c in model.columns if c != "DOMESTIC"]):
        if not cols:
            continue
        m, n = model[cols].sum(axis=1), naive.reindex(columns=cols).fillna(0.0).sum(axis=1)
        k = (((1 - weight) * m + weight * n) / m.where(m > 0)).fillna(1.0)
        for c in cols:
            factor[c] = k
    f[column] = f[column].to_numpy() * np.array([factor[s].get(d, 1.0) if s in factor else 1.0 for s, d in zip(f["series"], f["date"])])
    return f
