"""
The weekday "barcode": a second, independent measurement of how many hotel check-ins of a nationality one
extra passenger from its own country brings.

Demand (season, growth, holidays) moves slowly and does not know Tuesday from Wednesday; the flight
schedule does. Keep only each series' WITHIN-WEEK shape and how it differs from its usual shape:

    hp(x)(t) = x(t) - centred 7-day mean of x                 (the shape inside the week)
    z(x)(t)  = hp(t) - average hp on the same weekday over the 6 weeks before and after (this week excluded)

z of a country's P2P moves when its schedule moves between weekdays; z of a nationality's check-ins moves
when those passengers check in. Regressing the nationality's z on its own country's z (same day and the day
before), with every OTHER nationality's z as a control for hotel-wide weekday patterns, gives hotel arrivals
per passenger free of the shared demand that confounds volume-based estimates. Standard errors come from a
bootstrap over whole weeks. Flights shifted to other weekdays give nothing (the placebo; research E2).

The rate is marginal (per extra passenger) and measured on data up to `end` only.
"""
import numpy as np
import pandas as pd

from Old_Repo.bridge_src.aggregate import region_of
from Old_Repo.bridge_src.signals import country_daily_p2p, nationality_country_map

START = "2023-02-01"            # daily flights start 2023-01-01; the first centred window needs 6 weeks
SEASONS = {"Nov-Mar": (11, 12, 1, 2, 3), "Apr-May": (4, 5), "Jun-Aug": (6, 7, 8), "Sep-Oct": (9, 10)}
SEASON_DAYS = {"Nov-Mar": 151, "Apr-May": 61, "Jun-Aug": 92, "Sep-Oct": 61}
# regions whose rate measurably varies by season (winter / summer ratio 2-4 with a 90% interval above 1,
# research E10-B); the Gulf, East Asia & Pacific and South Asia show no measurable variation
SEASONAL_REGIONS = ("Western Europe", "Russia & CIS", "Eastern Europe & Turkey", "Americas", "Middle East & Africa")


def weekly_shape(x, half=6):
    """z(x) for every column of a daily frame."""
    hp = x - x.rolling(7, center=True).mean()
    out = hp * np.nan
    for d in range(7):
        s = hp[hp.index.dayofweek == d]
        tot = s.rolling(2 * half + 1, center=True, min_periods=2 * half + 1).sum()
        out.loc[s.index] = s - (tot - s) / (2 * half)
    return out


def _design(flight_grid, hotel, end=None):
    """Per nationality with an own country: the regression rows (X = own-country z same day, the day before,
    every other nationality's z; y = the nationality's z) with their dates."""
    end = pd.Timestamp(hotel["date"].max() if end is None else end)
    P = country_daily_p2p(flight_grid).loc[START:end]
    A = (hotel[hotel["series"] != "DOMESTIC"].pivot_table(index="date", columns="series", values="arrivals")
         .asfreq("D").reindex(P.index))
    zP, zA = weekly_shape(P), weekly_shape(A)
    total = zA.sum(axis=1, min_count=1)
    out = {}
    for n, c in nationality_country_map(P).items():
        if n not in zA.columns:
            continue
        x0, x1, ctrl, y = zP[c], zP[c].shift(1), total - zA[n], zA[n]
        m = x0.notna() & x1.notna() & ctrl.notna() & y.notna()
        X, yv = np.column_stack([x0[m], x1[m], ctrl[m]]), y[m].to_numpy()
        if len(yv) >= 100 and (X[:, 0] ** 2).sum() > 0:
            out[n] = (X, yv, x0[m].index)
    return out


def _week_bootstrap(dates, n_boot, seed):
    """Index sets of resampled whole weeks."""
    weeks = dates.to_period("W").astype(str).to_numpy()
    uw = np.unique(weeks)
    idx = {u: np.flatnonzero(weeks == u) for u in uw}
    rng = np.random.default_rng(seed)
    return uw, [np.concatenate([idx[u] for u in rng.choice(uw, len(uw))]) for _ in range(n_boot)]


def weekday_rates(flight_grid, hotel, end=None, n_boot=400, seed=0):
    """
    One row per nationality with an own departure country: hotel check-ins per extra passenger.
        rate, se        same day
        rate_01, se_01  same day + next day (the quantity the surprise bridge measures)
        weeks           weeks of data used
    hotel: long table (series, date, arrivals); end: last date used (default: the hotel data's end).
    """
    rows = {}
    for n, (X, yv, dates) in _design(flight_grid, hotel, end).items():
        uw, draws = _week_bootstrap(dates, n_boot, seed)
        b = np.linalg.lstsq(X, yv, rcond=None)[0]
        bs = np.array([np.linalg.lstsq(X[s], yv[s], rcond=None)[0] for s in draws])
        rows[n] = {"rate": b[0], "se": bs[:, 0].std(), "rate_01": b[0] + b[1], "se_01": (bs[:, 0] + bs[:, 1]).std(),
                   "weeks": len(uw)}
    return pd.DataFrame(rows).T.rename_axis("series")


def seasonal_multipliers(flight_grid, hotel, end=None, regions=SEASONAL_REGIONS, n_boot=300, seed=0):
    """
    How the own-nationality rate varies through the year, for the regions where it measurably does.
    Pooled over those regions' markets: the season's coefficient (same day + next day, common factor
    controlled) divided by what the markets' full-period rates would give with that season's schedule
    variation (so only change WITHIN markets counts, not which markets changed schedules), normalised to
    a day-weighted mean of 1 over the year. One row per season: multiplier, low, high (90% week-block
    bootstrap), weeks. Flights moved to other weekdays give flat multipliers (the placebo, research E10-B).
    """
    design = {n: v for n, v in _design(flight_grid, hotel, end).items() if region_of(n) in regions}
    names = list(design)
    X = np.vstack([design[n][0] for n in names])
    y = np.concatenate([design[n][1] for n in names])
    dates = pd.DatetimeIndex(np.concatenate([design[n][2] for n in names]))
    market = np.concatenate([np.full(len(design[n][1]), j) for j, n in enumerate(names)])
    season_of = {m: i for i, ms in enumerate(SEASONS.values()) for m in ms}
    season = np.array([season_of[m] for m in dates.month])
    days = np.array([SEASON_DAYS[s] for s in SEASONS])

    def estimate(idx):
        full = np.zeros(len(names))
        for j in range(len(names)):
            r = idx[market[idx] == j]
            if len(r) >= 50:
                b = np.linalg.lstsq(X[r], y[r], rcond=None)[0]
                full[j] = b[0] + b[1]
        out = np.full(len(SEASONS), np.nan)
        for s in range(len(SEASONS)):
            r = idx[season[idx] == s]
            b = np.linalg.lstsq(X[r], y[r], rcond=None)[0]
            share = np.bincount(market[r], X[r, 0] ** 2, len(names))
            expected = (full * share).sum() / share.sum()
            out[s] = (b[0] + b[1]) / expected
        return out / (out * days).sum() * days.sum()

    uw, draws = _week_bootstrap(dates, n_boot, seed)
    point = estimate(np.arange(len(y)))
    boot = np.array([estimate(s) for s in draws])
    weeks = [len(np.unique(dates[season == s].to_period("W"))) for s in range(len(SEASONS))]
    return pd.DataFrame({"multiplier": point, "low": np.nanpercentile(boot, 5, axis=0), "high": np.nanpercentile(boot, 95, axis=0),
                         "weeks": weeks}, index=pd.Index(list(SEASONS), name="season"))
