"""
Backend - calibrated 80% ranges for what a scenario adds, and the "normal ups and downs" it is compared with.

A scenario's extra hotel guests = extra passengers (the flight model) x the conversion rate (measured). So the range
replays the two doubts that really drive it, nothing provisional:

    1. flight model error   every back-test forecast (Simulator/evaluation) gives, per route and days ahead, the
                            ratio actual / forecast. A replayed path multiplies the extra passengers by one whole past
                            pattern (same block logic as Simulator/uncertainty.py, but on the ratio itself: the extra
                            can be negative, so the level smoothing there does not apply). A route with no track
                            record (new) takes the typical route error of the same back-test day (the median).
                            Calibrated: raw ranges from 7 dates are too narrow, so the replayed error (ratio - 1) is
                            stretched by the factor that makes held-out back-tests fall inside 80% of the time, per
                            period and per route size class (small routes replay far worse: 28% inside under 10
                            passengers a day vs 58% above 120, so one factor for all would stretch a big route by
                            the small ones' misses). Only this flight-side doubt is calibrated; the rate's doubt
                            below is a measured sd and is used as it is.
    2. conversion rate      each path draws one multiplier per nationality from the rate table's 80% range
                            (stage4_link/combine_rates: low / high = central -/+ 1.28 sd). Other-nationality guests
                            (a planner's region estimate) get the reference research's doubt instead: E9 measured
                            9.6 per 100 with an 80% range of 0-22, about +-100%.

    normal ups and downs    the baseline hotel forecast's own calibrated range for the affected markets (the
                            Forecaster's error library, nationality / region / all x period): an extra smaller than
                            this half-width would not show in the hotel numbers.

    library = flight_error_library(forecaster, backtests)              # {date: [days ahead x route] ratios}
    factors = flight_widen_factors(backtests)                           # widen factor per (level, size class)
    f = [factor_for(factors, "route x week", per_day) for ...]          # one per route, by its passengers a day
    ratios = ratio_paths(days_ahead, routes, library, f)                # [paths x days x routes], calibrated
    multipliers = rate_multipliers(rate_table, nationalities, rng)      # [paths x nationalities]
    table = summarise(paths, point, dates, group_of, "week")            # low / median / high per group and week
"""
import numpy as np
import pandas as pd

from Backend import paths  # noqa: F401  (puts src/ on sys.path)

import cache
from Simulator import uncertainty
from Simulator.evaluation import metrics, performance
from stage4_link import combine_rates

COVERAGE = 0.8                 # the ranges are 80% ranges, like the Forecaster's
Z80 = 1.2816                   # the rate table's low / high are central -/+ 1.28 sd
OTHERS_RELATIVE_SD = 1.0       # reference research E9: 9.6 per 100 non-own passengers, 80% range 0-22 (sd ~ the rate)
N_PATHS = uncertainty.N_PATHS
SEED = 0
SIZE_BINS = [0, 10, 30, 60, 120, np.inf]   # route size classes (P2P passengers a day) for the calibration factor
MIN_OWN_DAYS = 8               # a back-test date lends a 28-day block to a route only with at least this many of the route's
                               # OWN flying-day errors inside it (a twice-a-week route has 8); shorter tail blocks need
                               # proportionally fewer. Decided 10 Nov: a route replays its own record, never another route's.
MIN_LENDERS = 2                # a block needs at least two lending dates: one date alone gives every path the same
                               # error, i.e. a range of zero width that no calibration factor can open
RANGE_METHOD = ("80% range: the flight model's past errors on routes of this size (7 back-test dates, calibrated to "
                "80% coverage) x the conversion rate's measured 80% range. Normal ups and downs: the hotel forecast's "
                "calibrated 80% range for the affected markets.")


# ---------------------------------------------------------------------
# The flight model's error library and its calibration
# ---------------------------------------------------------------------

def flight_error_library(forecaster, backtests):
    """{back-test date: [days ahead x route] actual / forecast}, with errors on days after the forecast date removed."""
    scored = backtests["scored"]["flights"]
    ratios = uncertainty.error_ratios(scored, "route")
    return uncertainty.blank_days(ratios, forecaster.first_forecast_day, pd.Timestamp.max)


def flight_widen_factors(backtests):
    """
    Widen factor per (level, route size class): how much the raw replayed ranges must widen to hold the actual 80%
    of the time on held-out back-tests, for routes of that size (passengers a day in the back-test forecast).
    Returns a DataFrame indexed by level and size class with widen factor, cells and raw inside %.
    Cached next to the evaluation it comes from.
    """
    scored = backtests["scored"]["flights"]
    dates = backtests["dates"]
    name = f"evaluation/flight_ranges_hits_{dates[0].date()}_to_{dates[-1].date()}_{len(dates)}dates_own{MIN_OWN_DAYS}_lenders{MIN_LENDERS}"
    hits = cache.cached(name, lambda: flight_coverage_hits(scored))
    hits = hits.copy()
    hits["size"] = size_class(hits["forecast"] / hits["days"])
    hits["inside"] = (hits["actual"] >= hits["low"]) & (hits["actual"] <= hits["high"])
    table = hits.groupby(["level", "size"], observed=True).agg(
        cells=("inside", "size"), raw_inside=("inside", "mean"),
        widen_factor=("widen needed", lambda needed: needed.quantile(COVERAGE)))
    table["raw inside %"] = 100 * table.pop("raw_inside")
    return table.rename(columns={"widen_factor": "widen factor"})


def size_class(per_day):
    """The route size class of a number of passengers a day (SIZE_BINS)."""
    return pd.cut(pd.Series(per_day), SIZE_BINS, right=True, include_lowest=True)


def factor_for(factors, level, per_day):
    """The widen factor for a route with `per_day` passengers a day at this level (1 if the class has no cells)."""
    size = size_class([abs(float(per_day))]).iloc[0]
    if (level, size) in factors.index:
        return float(factors.at[(level, size), "widen factor"])
    return 1.0


def flight_coverage_hits(scored):
    """
    The held-out check behind the calibration, route by route: each back-test date's forecast gets ranges from the
    other dates' errors (its own target days blanked, as in uncertainty.coverage_check) built exactly as the scenario
    builds them (ratio_paths: a route replays its own record only; a route no date can lend to has no row). One row
    per (level, date, route, period) with the range, the actual and the widening needed to hold it.
    """
    ratios = uncertainty.error_ratios(scored, "route")
    hits = []
    for forecast_date, one in scored.groupby("forecast_date"):
        forecast_date = pd.Timestamp(forecast_date)
        others = {date: table for date, table in ratios.items() if date != forecast_date}
        others = uncertainty.blank_days(others, one["date"].min(), one["date"].max())

        all_days = np.arange(1, one["days_ahead"].max() + 1)
        forecast_wide = one.pivot(index="days_ahead", columns="route", values="model").reindex(all_days)
        actual_wide = one.pivot(index="days_ahead", columns="route", values="actual").reindex(all_days)
        keep = actual_wide.notna().to_numpy().astype(float)      # score only cells with a published actual
        forecast_wide = forecast_wide.fillna(0.0)
        actual_wide = actual_wide.fillna(0.0)
        dates = forecast_date + pd.to_timedelta(all_days, unit="D")
        routes = list(forecast_wide.columns)

        paths = forecast_wide.to_numpy(float)[np.newaxis] * ratio_paths(all_days, routes, others)
        group_of = {route: route for route in routes}
        for period in metrics.PERIODS:
            table = uncertainty.summarise(paths, forecast_wide, dates, group_of, period, COVERAGE, keep, actual_wide)
            table = table[(table["forecast"] > 0) & table["low"].notna()].rename(columns={period: "period"})
            hits.append(table.assign(level=f"route x {period}", forecast_date=forecast_date))
        print(f"flight ranges checked at {forecast_date.date()}", flush=True)
    hits = pd.concat(hits, ignore_index=True)

    # how much the range would have to widen around its median to hold the actual (same rule as coverage_check)
    below_median = hits["actual"] < hits["median"]
    needed_below = (hits["median"] - hits["actual"]) / (hits["median"] - hits["low"])
    needed_above = (hits["actual"] - hits["median"]) / (hits["high"] - hits["median"])
    needed = needed_above.where(~below_median, needed_below)
    hits["widen needed"] = needed.fillna(0.0).clip(upper=uncertainty.MAX_WIDEN)
    return hits


def with_typical_errors(library, units):
    """
    Copies of the error tables with every unit in `units` as a column. A unit with no record at all (no usable cell
    in any table: a new route, or one that started after the last back-test could score it) gets the day's median
    ratio across the routes the table does have. A unit the tables know keeps only its own cells: a day it did not fly stays empty.
    """
    known = set()                                  # units with at least one usable error cell somewhere
    for table in library.values():
        known.update(table.columns[table.notna().any(axis=0).to_numpy()])
    new_units = [unit for unit in units if unit not in known]
    completed = {}
    for date, table in library.items():
        typical = table.median(axis=1)                 # over the full table, before any column is dropped
        table = table.reindex(columns=list(units))
        for unit in new_units:
            table[unit] = typical
        completed[date] = table
    return completed


def without_record(library, units):
    """The units with no usable error cell in any table: their range is borrowed (the typical route error)."""
    known = set()
    for table in library.values():
        known.update(table.columns[table.notna().any(axis=0).to_numpy()])
    return [unit for unit in units if unit not in known]


def own_days_needed(block_length):
    """How many own flying-day errors a block of this length needs before a date may lend it (MIN_OWN_DAYS for a full block)."""
    return max(2, int(np.ceil(MIN_OWN_DAYS * block_length / uncertainty.BLOCK_DAYS)))


def ratio_paths(days_ahead, units, library, factors=None, n_paths=N_PATHS, seed=SEED):
    """
    [n_paths x days ahead x units] error multipliers. The forecast window is cut into blocks (uncertainty.BLOCK_DAYS)
    and, unit by unit, each block of each path takes the pattern of one back-test date that has at least
    own_days_needed() of that unit's own errors in the block; the block's other days (days the unit did not fly in
    that back-test) take the unit's own median error of the block. Units are drawn independently of each other.
    A block fewer than MIN_LENDERS dates can lend keeps 1 (the point: no error replayed there). A unit with no
    lent block at all comes back NaN on every day: it has no range, and the caller says so.
    factors: one calibration factor per unit; the replayed error is stretched around the middle error of the
    lending dates (the coverage check measured the widening around the median, so the stretch is around it too:
    a route's bias is kept, not doubled): middle + factor x (ratio - middle), never below 0. None: raw.
    The bias is kept on purpose (decided 7 Nov): a range that sits off the point forecast says the model has missed
    this route one way before; dropping it would hide a known lean.
    """
    days_ahead = np.asarray(days_ahead)
    library = with_typical_errors(library, units)
    paths = np.ones((n_paths, len(days_ahead), len(units)))
    middle = np.ones((len(days_ahead), len(units)))
    lent = np.zeros(len(units), dtype=bool)
    rng = np.random.default_rng(seed)
    for start in range(0, len(days_ahead), uncertainty.BLOCK_DAYS):
        rows = slice(start, start + uncertainty.BLOCK_DAYS)
        block_days = days_ahead[rows]
        needed = own_days_needed(len(block_days))
        for number, unit in enumerate(units):
            candidates = []
            for table in library.values():
                column = table[unit].reindex(block_days)
                if column.notna().sum() >= needed:
                    candidates.append(column.fillna(column.median()).to_numpy())
            if len(candidates) < MIN_LENDERS:
                continue
            lent[number] = True
            stack = np.stack(candidates)                                   # [dates x block days]
            choice = rng.integers(0, len(candidates), size=n_paths)
            paths[:, rows, number] = stack[choice]
            middle[rows, number] = np.median(stack, axis=0)
    if factors is not None:
        stretch = np.asarray(factors, float)[np.newaxis, np.newaxis, :]
        paths = (middle[np.newaxis] + stretch * (paths - middle[np.newaxis])).clip(min=0)
    paths[:, :, ~lent] = np.nan
    return paths


def unlent_units(paths):
    """Positions of the units ratio_paths could not lend to (NaN everywhere)."""
    return [number for number in range(paths.shape[2]) if np.isnan(paths[:, :, number]).all()]


# ---------------------------------------------------------------------
# The conversion rate's doubt
# ---------------------------------------------------------------------

def rate_relative_sd(rate_table, nationality):
    """The conversion rate's sd as a share of its central value (the rate table's 80% range / 2.56); a nationality
    without a row gets its region's median rates."""
    if nationality in rate_table.index:
        low = float(rate_table.at[nationality, "low"])
        central = float(rate_table.at[nationality, "central"])
        high = float(rate_table.at[nationality, "high"])
    else:
        low, central, high = combine_rates.fallback_rates(rate_table, performance.region_of_series(nationality))
    if central <= 0:
        return 0.0
    return (high - low) / (2 * Z80) / central


def rate_multipliers(rate_table, nationalities, rng, n_paths=N_PATHS, borrowed_log_sd=None):
    """[n_paths x nationalities] multipliers of the conversion rate, one draw per path (constant over the window:
    the rate is one number we are unsure of, not a daily noise). Never below 0.
    borrowed_log_sd: {nationality: sd of log k} for rates borrowed from a region (a country new to the hotel data):
    their doubt is the between-market spread of the region, drawn lognormal (median 1), not a measured market's sd."""
    multipliers = np.ones((n_paths, len(nationalities)))
    for column, nationality in enumerate(nationalities):
        if borrowed_log_sd and nationality in borrowed_log_sd:
            multipliers[:, column] = np.exp(borrowed_log_sd[nationality] * rng.standard_normal(n_paths))
            continue
        sd = rate_relative_sd(rate_table, nationality)
        multipliers[:, column] = 1 + sd * rng.standard_normal(n_paths)
    return multipliers.clip(min=0)


def between_market_log_sd(rates_table, region, min_markets=3):
    """The spread of log k across the measured markets of a region (all markets when the region has fewer than
    min_markets): what a borrowed rate can be wrong by. Held out one market at a time (9 Nov), the region median
    missed by 68% in the median case: about a factor of two either way."""
    measured = rates_table[rates_table["k"] > 0]
    if "source" in measured.columns:
        measured = measured[measured["source"] == "measured"]
    same = measured[measured["region"] == region]
    pool = same if len(same) >= min_markets else measured
    return float(np.log(pool["k"]).std())


def others_multipliers(rng, n_paths=N_PATHS):
    """[n_paths] multipliers for other-nationality guests (one assumed rate, so one draw per path)."""
    return (1 + OTHERS_RELATIVE_SD * rng.standard_normal(n_paths)).clip(min=0)


def load_rate_table():
    return combine_rates.load_rate_table()


# ---------------------------------------------------------------------
# Summaries
# ---------------------------------------------------------------------

def summarise(paths, point, dates, group_of, period):
    """
    Ranges per (group, period): one row with forecast, low, median, high (the paths are already calibrated).
        paths     [n_paths x days x units]       point   [days x units] DataFrame (the normal case)
        dates     the calendar day of each row    group_of {unit: group}
    """
    table = uncertainty.summarise(paths, point, dates, group_of, period, COVERAGE)
    return table.rename(columns={period: "start"})


def totals(paths, point, group_of):
    """Per group: the whole window's total (forecast, low, median, high)."""
    groups = pd.Series(group_of).reindex(point.columns)
    rows = []
    for group in groups.dropna().unique():
        columns = np.flatnonzero((groups == group).to_numpy())
        path_totals = paths[:, :, columns].sum(axis=(1, 2))
        rows.append({"group": group, "forecast": float(point.iloc[:, columns].to_numpy().sum()),
                     "low": float(np.quantile(path_totals, (1 - COVERAGE) / 2)),
                     "median": float(np.median(path_totals)),
                     "high": float(np.quantile(path_totals, 1 - (1 - COVERAGE) / 2))})
    return pd.DataFrame(rows, columns=["group", "forecast", "low", "median", "high"])
