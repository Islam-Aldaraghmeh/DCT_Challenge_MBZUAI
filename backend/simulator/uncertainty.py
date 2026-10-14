"""
Uncertainty bands for forecasts, from back-tests: the same forecast made at past dates and compared
with what happened (Models/backtest/*).

    band = forecast x (1 - X, 1 + X),   X = the 80th percentile of past misses |actual / forecast - 1|

for the same selection (all guests, a region, a nationality, a route, ...), the same period length
(day, week, month, whole period) and a similar distance ahead (0-30, 31-91, 92+ days). Read it as:
"in 80% of past forecasts, the miss was within +/- X%". A distance with fewer than MIN_POINTS past
periods uses all distances together.
"""
import numpy as np
import pandas as pd

COVERAGE = 0.80
AHEAD = np.array([0, 31, 92])        # distance buckets: days from the forecast start to the period's first day
MIN_POINTS = 15
RULES = {"d": None, "w": "W-SUN", "m": "M"}


def period_start(dates, freq):
    """'d' day, 'w' week (Monday start), 'm' month."""
    dates = pd.DatetimeIndex(dates)
    return dates if RULES[freq] is None else dates.to_period(RULES[freq]).start_time


def past_errors(daily, freq, last=None, length=None):
    """
    daily: origin, date, actual, forecast - one forecast per origin, summed over the selection.
    freq 'd' / 'w' / 'm', or 'all' (the first `length` days of each forecast).
    last: last day each origin's forecast covers (default: its last row).
    -> one row per (origin, period) the forecast covers completely: days ahead and relative error.
    """
    last = daily.groupby("origin")["date"].max() if last is None else last
    if freq == "all":
        daily = daily[(daily["date"] - daily["origin"]).dt.days < length]
        daily = daily.assign(period=daily["origin"])
    else:
        daily = daily.assign(period=period_start(daily["date"], freq))
    g = (daily.groupby(["origin", "period"]).agg(actual=("actual", "sum"), forecast=("forecast", "sum")).reset_index())
    days = (length if freq == "all" else 1 if freq == "d" else 7 if freq == "w"
            else pd.DatetimeIndex(g["period"]).days_in_month)
    end = g["period"] + pd.to_timedelta(np.asarray(days) - 1, unit="D")
    g = g[(g["period"] >= g["origin"]) & (end <= g["origin"].map(last)) & (g["forecast"] > 0)]
    return g.assign(ahead=(g["period"] - g["origin"]).dt.days.clip(lower=0), error=g["actual"] / g["forecast"] - 1)


def band_table(errors):
    """+/- X per distance bucket: index = bucket start (days ahead), columns low (-X) / high (+X)."""
    if errors.empty:
        return pd.DataFrame(np.nan, index=AHEAD, columns=["low", "high"])
    miss = errors["error"].abs()
    bucket = AHEAD[np.searchsorted(AHEAD, errors["ahead"].to_numpy(), side="right") - 1]
    pooled = miss.quantile(COVERAGE)
    x = {b: miss[bucket == b].quantile(COVERAGE) if (bucket == b).sum() >= MIN_POINTS else pooled for b in AHEAD}
    return pd.DataFrame({"low": {b: -v for b, v in x.items()}, "high": x})


def apply_band(forecast, start, table):
    """forecast: Series indexed by period start (or day). Returns (low, high) Series."""
    ahead = np.clip((pd.DatetimeIndex(forecast.index) - pd.Timestamp(start)).days, 0, None)
    b = AHEAD[np.searchsorted(AHEAD, ahead, side="right") - 1]
    return (forecast * (1 + table.loc[b, "low"].to_numpy())).rename(f"{forecast.name} low"), \
           (forecast * (1 + table.loc[b, "high"].to_numpy())).rename(f"{forecast.name} high")
