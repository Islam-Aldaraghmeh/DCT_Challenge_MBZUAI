"""
Stage 4 - the link: the weekday "barcode", the second, independent measurement of the conversion rate (hotel
check-ins of a nationality per extra P2P passenger from its own country).

Idea: demand (season, growth, holidays) moves slowly and does not know Tuesday from Wednesday; the flight
schedule does. So keep only each series' shape INSIDE the week, and how that shape differs from usual:

    within_week(x)(t) = x(t) - the centred 7-day mean of x
    unusual(x)(t)     = within_week(t) - the mean within_week on the same weekday over the 6 weeks before
                        and the 6 weeks after (this week left out)

unusual(P2P of a country) moves when its flights move between weekdays; unusual(check-ins of a nationality) moves
when those passengers check in. Regress the nationality's unusual check-ins on its own country's unusual P2P
(the same day and the day before), with the sum of every OTHER nationality's unusual check-ins as a control
for hotel-wide weekday effects (e.g. a long weekend). The coefficient is check-ins per extra passenger, free of
the slow shared demand that confounds the bridge. Errors: bootstrap over whole weeks. Moving the flights to the
wrong weekdays gives nothing (the placebo, reference research E2).

    rates = load_weekday_rates()     # cached: stage4/weekday_rates
        rate, se         same day only
        rate_01, se_01   same day + next day (the quantity the bridge measures)
        weeks            weeks of data used
"""
import numpy as np
import pandas as pd

import cache
from stage1_load.load_flights import load_flights
from stage1_load.load_hotels import load_train
from stage4_link.country_p2p import country_daily_p2p
from stage4_link.regions import own_countries

START = "2023-02-01"              # daily flights start 1 Jan 2023; the first centred window needs room
HALF_WINDOW_WEEKS = 6             # the "usual" weekday shape: 6 weeks before and 6 after
MIN_DAYS = 100                    # a nationality needs at least this many usable days
BOOTSTRAP_DRAWS = 400
SEED = 0


def unusual_weekday_shape(daily, half=HALF_WINDOW_WEEKS):
    """unusual(x) for every column of a daily table (see the top of the file). NaN where a window is incomplete."""
    within_week = daily - daily.rolling(7, center=True).mean()
    unusual = within_week * np.nan
    window = 2 * half + 1                                  # this week and `half` weeks on each side
    for weekday in range(7):
        same_weekday = within_week[within_week.index.dayofweek == weekday]
        window_sum = same_weekday.rolling(window, center=True, min_periods=window).sum()
        usual = (window_sum - same_weekday) / (2 * half)   # the other 12 weeks' mean
        unusual.loc[same_weekday.index] = same_weekday - usual
    return unusual


def regression_rows(flights, hotel, end=None):
    """
    Per nationality with an own departure country: (X, y, dates) where
        X = [own country's unusual P2P that day, the day before, all OTHER nationalities' unusual check-ins]
        y = the nationality's unusual check-ins
    on the days where all four exist. end: last date used (default: the hotel data's end).
    """
    if end is None:
        end = hotel["date"].max()
    end = pd.Timestamp(end)
    p2p = country_daily_p2p(flights).loc[START:end]
    international = hotel[hotel["series"] != "DOMESTIC"]
    arrivals = international.pivot_table(index="date", columns="series", values="arrivals").asfreq("D")
    arrivals = arrivals.reindex(p2p.index)

    unusual_p2p = unusual_weekday_shape(p2p)
    unusual_arrivals = unusual_weekday_shape(arrivals)
    all_nationalities = unusual_arrivals.sum(axis=1, min_count=1)

    rows = {}
    own = own_countries(p2p.columns, set(unusual_arrivals.columns))
    for nationality, country in own.items():
        same_day = unusual_p2p[country]
        day_before = unusual_p2p[country].shift(1)
        others = all_nationalities - unusual_arrivals[nationality]
        y = unusual_arrivals[nationality]
        usable = same_day.notna() & day_before.notna() & others.notna() & y.notna()
        X = np.column_stack([same_day[usable], day_before[usable], others[usable]])
        if usable.sum() >= MIN_DAYS and (X[:, 0] ** 2).sum() > 0:
            rows[nationality] = (X, y[usable].to_numpy(), same_day[usable].index)
    return rows


def resampled_weeks(dates, draws, seed):
    """`draws` sets of row positions, each made of whole weeks drawn with replacement. Returns (weeks, sets)."""
    week = dates.to_period("W").astype(str).to_numpy()
    weeks = np.unique(week)
    positions_of = {}
    for one_week in weeks:
        positions_of[one_week] = np.flatnonzero(week == one_week)
    rng = np.random.default_rng(seed)
    sets = []
    for _ in range(draws):
        picked = rng.choice(weeks, len(weeks))
        sets.append(np.concatenate([positions_of[one_week] for one_week in picked]))
    return weeks, sets


def weekday_rates(flights, hotel, end=None, draws=BOOTSTRAP_DRAWS, seed=SEED):
    """One row per nationality: rate, se, rate_01, se_01, weeks (see the top of the file)."""
    rows = {}
    for nationality, (X, y, dates) in regression_rows(flights, hotel, end).items():
        weeks, sets = resampled_weeks(dates, draws, seed)
        b = np.linalg.lstsq(X, y, rcond=None)[0]
        resampled = np.array([np.linalg.lstsq(X[s], y[s], rcond=None)[0] for s in sets])
        rows[nationality] = {
            "rate": b[0],
            "se": resampled[:, 0].std(),
            "rate_01": b[0] + b[1],
            "se_01": (resampled[:, 0] + resampled[:, 1]).std(),
            "weeks": len(weeks),
        }
    return pd.DataFrame(rows).T.rename_axis("series")


def load_weekday_rates(force=False):
    """Measured on all hotel data up to 31 Jul 2025."""
    def build():
        return weekday_rates(load_flights(), load_train())
    return cache.cached("stage4/weekday_rates", build, force=force)
