"""
Stage 4 - the link: how the own-nationality conversion rate varies through the year.

A winter passenger from Europe, Russia & CIS, the Americas or the Middle East brings 2-3 times the hotel
arrivals of a summer one (in summer more of them visit family, transit, or are residents travelling home). It is
measured with the weekday barcode (weekday_barcode.py) by season, pooled over the markets of the regions where
it varies (reference research E10-B: the Gulf, East Asia & Pacific and South Asia show no measurable variation;
they get 1).

For each season: the pooled weekday coefficient (same day + next day) in that season, divided by what the markets'
full-year rates would give with that season's mix of markets (so only change WITHIN markets counts, not which
markets happened to change schedules), normalised so the day-weighted mean over the year is 1. Range: 90%
bootstrap over whole weeks.

    multipliers = load_season_multipliers()    # cached: stage4/season_multipliers, one row per season
    by_month = month_table(multipliers)         # [month x region] multiplier of the rate (1 where it does not vary)
"""
import numpy as np
import pandas as pd

import cache
from stage1_load.load_flights import load_flights
from stage1_load.load_hotels import load_train
from stage4_link.regions import region_of, regions
from stage4_link.weekday_barcode import regression_rows, resampled_weeks

SEASONS = {"Nov-Mar": (11, 12, 1, 2, 3), "Apr-May": (4, 5), "Jun-Aug": (6, 7, 8), "Sep-Oct": (9, 10)}
SEASON_DAYS = {"Nov-Mar": 151, "Apr-May": 61, "Jun-Aug": 92, "Sep-Oct": 61}
SEASONAL_REGIONS = ("Western Europe", "Russia & CIS", "Eastern Europe & Turkey", "Americas", "Middle East & Africa")
MIN_MARKET_DAYS = 50              # a market's full-year rate needs at least this many days in the sample
BOOTSTRAP_DRAWS = 300
SEED = 0


def same_and_next_day(X, y):
    """The weekday regression's coefficient: same day + next day."""
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    return b[0] + b[1]


def estimate(positions, X, y, market, season, n_markets):
    """Multiplier per season from the rows at `positions` (the full sample, or one bootstrap draw)."""
    full_year = np.zeros(n_markets)
    for j in range(n_markets):
        rows = positions[market[positions] == j]
        if len(rows) >= MIN_MARKET_DAYS:
            full_year[j] = same_and_next_day(X[rows], y[rows])

    ratios = np.full(len(SEASONS), np.nan)
    for s in range(len(SEASONS)):
        rows = positions[season[positions] == s]
        pooled = same_and_next_day(X[rows], y[rows])
        # the markets' full-year rates, weighted by how much each market's flights moved in this season
        weight = np.bincount(market[rows], X[rows, 0] ** 2, n_markets)
        expected = (full_year * weight).sum() / weight.sum()
        ratios[s] = pooled / expected

    days = np.array([SEASON_DAYS[name] for name in SEASONS])
    return ratios / (ratios * days).sum() * days.sum()          # day-weighted mean over the year = 1


def season_multipliers(flights, hotel, end=None, draws=BOOTSTRAP_DRAWS, seed=SEED):
    """One row per season: multiplier, low, high (90% bootstrap), weeks of data."""
    rows = regression_rows(flights, hotel, end)
    names = [name for name in rows if region_of(name) in SEASONAL_REGIONS]
    X = np.vstack([rows[name][0] for name in names])
    y = np.concatenate([rows[name][1] for name in names])
    dates = pd.DatetimeIndex(np.concatenate([rows[name][2] for name in names]))
    market = np.concatenate([np.full(len(rows[name][1]), j) for j, name in enumerate(names)])
    season_number = {}
    for s, months in enumerate(SEASONS.values()):
        for month in months:
            season_number[month] = s
    season = np.array([season_number[month] for month in dates.month])

    point = estimate(np.arange(len(y)), X, y, market, season, len(names))
    _, sets = resampled_weeks(dates, draws, seed)
    resampled = np.array([estimate(s, X, y, market, season, len(names)) for s in sets])
    weeks = [len(np.unique(dates[season == s].to_period("W"))) for s in range(len(SEASONS))]
    return pd.DataFrame({"multiplier": point,
                         "low": np.nanpercentile(resampled, 5, axis=0),
                         "high": np.nanpercentile(resampled, 95, axis=0),
                         "weeks": weeks}, index=pd.Index(list(SEASONS), name="season"))


def month_table(multipliers):
    """[month (1-12) x region] multiplier of the own rate: the season's multiplier in the seasonal regions, 1 elsewhere."""
    table = pd.DataFrame(1.0, index=pd.Index(range(1, 13), name="month"), columns=regions())
    for name, months in SEASONS.items():
        for region in SEASONAL_REGIONS:
            table.loc[list(months), region] = float(multipliers.at[name, "multiplier"])
    return table


def load_season_multipliers(force=False):
    def build():
        return season_multipliers(load_flights(), load_train())
    return cache.cached("stage4/season_multipliers", build, force=force)
