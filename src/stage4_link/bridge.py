"""
Stage 4 - the link: the bridge, the first of the two measurements of the conversion rate (extra hotel arrivals
of a nationality per extra P2P passenger from its own country). Learns from bridge_table.py.

Per nationality, a small linear model with no intercept:

    residual(d) = b_0 x own_0(d) + b_1 x own_1(d)

    b_0, b_1 >= 0           more passengers never remove guests
    b_0 + b_1 <= 1          at most one hotel arrival per extra passenger
    a mild ridge pull to 0  sparse data should not create large effects
    no intercept            no flight change -> no correction

rate = b_0 + b_1 (all arrivals per passenger), next_day_share = b_1 / (b_0 + b_1).
Uncertainty: the fit is repeated on resampled WHOLE WEEKS (nearby days and overlapping forecasts are
correlated, so resampling single days would overstate the precision).

Caveat (why a second measurement exists, weekday_barcode.py): the surprise is measured against a simple normal,
so it also contains schedule changes a flight model could foresee and demand shocks shared with hotels
(holidays); for markets with such shocks the bridge can lean high.

    rates = load_bridge()            # cached: stage4/bridge (coefficients per nationality)
    draws = load_bridge_draws()      # cached: stage4/bridge_draws (200 re-estimates)
"""
import numpy as np
import pandas as pd
from scipy.optimize import lsq_linear

import cache
from stage4_link.bridge_table import load_bridge_table

COLUMNS = ["own_0", "own_1"]      # same-day and next-day own-country surprise
RIDGE = 0.05                      # pull toward 0, in units of the data's size (0.05 x rows pseudo-observations)
DRAWS = 200                       # resampled-week re-estimates
SEED = 0


def fit_one(X, y, ridge=RIDGE):
    """
    Coefficients of y on the columns of X: no intercept, each between 0 and 1 arrival per passenger, with a
    ridge pull toward 0. Solved on standardised columns, so the ridge treats every column alike.
    """
    scale = X.std(axis=0) + 1e-9
    n_columns = X.shape[1]
    # the ridge as extra rows: sqrt(ridge x n) x identity, with target 0
    ridge_rows = np.sqrt(ridge * len(y)) * np.eye(n_columns)
    A = np.vstack([X / scale, ridge_rows])
    b = np.concatenate([y, np.zeros(n_columns)])
    # on standardised columns, "between 0 and 1 per passenger" becomes "between 0 and scale"
    solution = lsq_linear(A, b, bounds=(np.zeros(n_columns), scale))
    return solution.x / scale


def cap_at_one(coefficients):
    """Same-day + next-day: at most one arrival per passenger (scaled down together if above)."""
    total = coefficients.sum()
    if total > 1:
        coefficients = coefficients / total
    return coefficients


def fit_bridge(table):
    """One row per nationality with an own departure country: own_0, own_1."""
    rows = {}
    for nationality, part in table.groupby("series"):
        if part["country"].isna().all():
            continue                                     # no flights from this nationality's country
        X = part[COLUMNS].to_numpy(float)
        y = part["residual"].to_numpy(float)
        rows[nationality] = cap_at_one(fit_one(X, y))
    return pd.DataFrame(rows, index=COLUMNS).T.rename_axis("series")


def week_groups(dates):
    """{week: row positions} for resampling whole weeks."""
    week = dates.dt.to_period("W").to_numpy()
    weeks = np.unique(week)
    groups = {}
    for one_week in weeks:
        groups[one_week] = np.flatnonzero(week == one_week)
    return weeks, groups


def bootstrap_bridge(table, coefficients, draws=DRAWS, seed=SEED):
    """
    The fit repeated `draws` times per nationality on resampled whole weeks. One row per (nationality, draw)
    with own_0, own_1. One random generator runs through the nationalities in order (as in the reference).
    """
    rng = np.random.default_rng(seed)
    rows, keys = [], []
    for nationality, part in table.groupby("series"):
        if nationality not in coefficients.index:
            continue
        weeks, groups = week_groups(part["date"])
        X = part[COLUMNS].to_numpy(float)
        y = part["residual"].to_numpy(float)
        for draw in range(draws):
            picked_weeks = rng.choice(weeks, len(weeks))
            positions = np.concatenate([groups[week] for week in picked_weeks])
            rows.append(cap_at_one(fit_one(X[positions], y[positions])))
            keys.append((nationality, draw))
    index = pd.MultiIndex.from_tuples(keys, names=["series", "draw"])
    return pd.DataFrame(rows, index=index, columns=COLUMNS)


def summary(coefficients, draws):
    """Per nationality: rate (= own_0 + own_1), its sd over the draws, next_day_share."""
    rate = coefficients.sum(axis=1)
    rate_sd = draws.sum(axis=1).groupby(level="series").std().reindex(rate.index)
    next_day = (coefficients["own_1"] / rate.replace(0, np.nan)).fillna(0.0)
    table = pd.DataFrame({"rate": rate, "rate_sd": rate_sd, "next_day_share": next_day})
    return table.sort_values("rate", ascending=False)


def load_bridge(force=False):
    return cache.cached("stage4/bridge", lambda: fit_bridge(load_bridge_table()), force=force)


def load_bridge_draws(force=False):
    def build():
        return bootstrap_bridge(load_bridge_table(), load_bridge())
    return cache.cached("stage4/bridge_draws", build, force=force)
