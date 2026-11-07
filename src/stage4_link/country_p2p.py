"""
Stage 4 - the link: daily P2P passengers per departure country, the "normal" level, and the surprise.

    daily = country_daily_p2p(flights)                  # [days x countries] P2P on every calendar day
    normal = normal_p2p(daily, origins, dates)          # [dates x countries]
    surprise = p2p_surprise(daily, origins, dates)      # actual - normal

The normal level of a country on day d, as known on the forecast day ("origin"):
    the country's mean daily P2P over d-367 .. d-361 (the same week last year, by weekday)
    x its trend = P2P over the 28 days before the origin / the same 28 days a year earlier (clipped 0.7-1.4)
The surprise is what flew minus that. A route that did not fly last year has a normal of 0, so its whole P2P
is surprise. A hotel forecast already expects the normal level (it learned last year's pattern and the trend);
only the surprise is news to it, which is why the link works with surprises and never with levels.

origins: one forecast day for every date (a fixed forecast), or one per date.
Days without daily flights a year earlier (before ~8 Jan 2024) have no normal: it counts as 0 (as in the
reference), so their whole P2P is surprise.
"""
import numpy as np
import pandas as pd

TREND_CLIP = (0.7, 1.4)           # the same cap as the hotel and flight models
LAST_YEAR_SHIFT = 361             # rolling 7-day mean shifted 361 days = the mean of d-367 .. d-361
YEAR = 364                        # 52 weeks: keeps the weekday


def country_daily_p2p(flights, exclude_routes=()):
    """[days x countries] P2P passengers on every calendar day of the flight data (0 where nothing flew).
    exclude_routes: routes left out."""
    flown = flights[(flights["operational"] == 1) & ~flights["route"].isin(exclude_routes)]
    daily = flown.pivot_table(index="date", columns="country", values="p2p", aggfunc="sum")
    all_days = pd.date_range(flights["date"].min(), flights["date"].max(), freq="D")
    return daily.reindex(all_days).fillna(0.0)


def last_year_level(daily):
    """[days x countries] the mean daily P2P over d-367 .. d-361, for every day d."""
    return daily.rolling(7).mean().shift(LAST_YEAR_SHIFT)


def trend_known_on(daily):
    """[days x countries] the trend as known on each day: the 28 days before it / the same 28 days a year earlier."""
    last_28_days = daily.rolling(28).sum().shift(1)
    a_year_earlier = last_28_days.shift(YEAR)
    return (last_28_days / a_year_earlier).clip(TREND_CLIP[0], TREND_CLIP[1])


def normal_p2p(daily, origins, dates):
    """[dates x countries] normal P2P. origins: one Timestamp, or one per date. Missing last year -> 0;
    missing trend -> 1."""
    dates = pd.DatetimeIndex(dates)
    if isinstance(origins, (str, pd.Timestamp)):
        origins = pd.DatetimeIndex([pd.Timestamp(origins)] * len(dates))
    origins = pd.DatetimeIndex(origins)

    last_year = last_year_level(daily).reindex(dates).fillna(0.0).to_numpy()
    trend = trend_known_on(daily).reindex(origins).fillna(1.0).to_numpy()
    return pd.DataFrame(last_year * trend, index=dates, columns=daily.columns)


def p2p_surprise(daily, origins, dates):
    """[dates x countries] actual P2P - normal P2P. Days outside the flight data -> 0."""
    dates = pd.DatetimeIndex(dates)
    actual = daily.reindex(dates).to_numpy()
    normal = normal_p2p(daily, origins, dates).to_numpy()
    surprise = np.nan_to_num(actual - normal)
    return pd.DataFrame(surprise, index=dates, columns=daily.columns)
