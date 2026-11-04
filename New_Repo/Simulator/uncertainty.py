"""
Simulator - ranges for forecasts, by replaying whole past error patterns ("residual-path replay").

Why not a range per day: ranges cannot be added up. A month's range is not the sum of its days' ranges; it depends on
how errors move together, and ours mostly do (a weak month is weak on every day and in most markets). So instead of
modelling ranges, we replay errors that really happened, whole, and add up afterwards:

    1. every back-test forecast (Simulator/evaluation/performance.py) gives an error pattern: for each unit (nationality,
       route) and days ahead,  ratio = (actual + 1) / (forecast + 1)
    2. a replayed path = today's forecast x a past pattern. The forecast window is cut into 4-week blocks and each block
       takes its pattern from a randomly chosen back-test date, at the same days ahead. Inside a block every unit and
       day keeps the error it really had on the same back-test, so shared misses stay shared.
    3. paths are summed to any level (nationality / region / all x day / week / month); the range is the spread of the
       totals (e.g. the 10th-90th percentile for 80%)

Errors are matched by days ahead (error grows with lead), not by season (a summer block can land on a winter forecast).
The Forecaster only uses errors on days up to its forecasting date.

Calibration (conformal): k patterns per block can hold a new outcome at most (k-1)/(k+1) of the time (4 patterns: 60%),
so raw ranges are too narrow. coverage_check holds each back-test date out, builds its ranges from the other dates with
its own target days blanked (the same calendar days share the same shocks), and measures how much each range would have
had to widen around its median to hold the actual. The `coverage` quantile of that, per level, is the widen factor;
ranges widened by it hold the actual `coverage` of the time on the held-out back-tests.

    ratios = error_ratios(scored, "series")                        # {back-test date: [days ahead x unit] ratios}
    ratios = blank_days(ratios, first_day, last_day)               # remove errors on days that may not be used
    paths, report = replay_paths(forecast_wide, ratios)            # [paths x days ahead x units]
    table = summarise(paths, forecast_wide, dates, group_of, "month", coverage=0.8)
    hits = coverage_check(scored, "series", levels)                # held-out ranges vs actuals
    summary = coverage_summary(hits, coverage=0.8)                 # inside %, and the widen factor per level
    table = widen(table, factor)                                   # calibrated ranges
"""
import numpy as np
import pandas as pd

SMOOTHING = 1.0           # added to actual and forecast before the ratio, so a forecast near 0 cannot give a huge ratio
BLOCK_DAYS = 28           # long enough to keep a bad month bad on every day, short enough to mix back-test dates
N_PATHS = 500             # percentiles of 500 replayed totals are steady to about a point
MIN_BLOCK_COVERAGE = 0.9  # a back-test date lends a block only if it has errors for 90% of the block's cells
MAX_WIDEN = 1000.0        # a range of zero width cannot be widened to hold anything: its need is capped here
SEED = 0


def error_ratios(scored, unit_column):
    """{back-test date: [days ahead x unit] (actual + 1) / (model + 1)}; cells without a published actual are NaN."""
    ratios = {}
    for forecast_date, one in scored.groupby("forecast_date"):
        ratio = (one["actual"] + SMOOTHING) / (one["model"] + SMOOTHING)
        long = pd.DataFrame({"days_ahead": one["days_ahead"].to_numpy(), "unit": one[unit_column].to_numpy(),
                             "ratio": ratio.to_numpy()})
        ratios[pd.Timestamp(forecast_date)] = long.pivot(index="days_ahead", columns="unit", values="ratio")
    return ratios


def blank_days(ratios, first_day, last_day):
    """Copies of the error patterns with the errors on calendar days first_day..last_day removed (NaN)."""
    kept = {}
    for forecast_date, table in ratios.items():
        target_dates = forecast_date + pd.to_timedelta(table.index, unit="D")
        inside = (target_dates >= first_day) & (target_dates <= last_day)
        table = table.copy()
        table.loc[inside] = np.nan
        kept[forecast_date] = table
    return kept


def replay_paths(forecast_wide, ratios, n_paths=N_PATHS, seed=SEED):
    """
    forecast_wide: [days ahead x units] point forecast (index 1, 2, ...). Returns the replayed paths
    [n_paths x days ahead x units] and a report: how many back-test dates each block could draw from.
    A block no back-test date can lend keeps the point forecast (no range there: the report shows it).
    """
    days_ahead = forecast_wide.index.to_numpy()
    units = forecast_wide.columns
    base = forecast_wide.to_numpy(float) + SMOOTHING
    paths = np.repeat(base[np.newaxis], n_paths, axis=0)
    rng = np.random.default_rng(seed)
    report = []
    for start in range(0, len(days_ahead), BLOCK_DAYS):
        rows = slice(start, start + BLOCK_DAYS)
        block_days = days_ahead[rows]

        # every back-test date with errors for (almost) the whole block; a missing cell replays no error (ratio 1)
        candidates = []
        for table in ratios.values():
            block = table.reindex(index=block_days, columns=units)
            if block.notna().to_numpy().mean() >= MIN_BLOCK_COVERAGE:
                candidates.append(block.fillna(1.0).to_numpy())
        report.append({"days ahead": f"{block_days[0]}-{block_days[-1]}", "back-test dates": len(candidates)})
        if not candidates:
            continue

        choice = rng.integers(0, len(candidates), size=n_paths)
        for number, block in enumerate(candidates):
            chosen = choice == number
            paths[chosen, rows, :] = paths[chosen, rows, :] * block
    paths = np.clip(paths - SMOOTHING, 0, None)
    return paths, pd.DataFrame(report)


def period_start(dates, period):
    """The day / week (Monday start, as in evaluation/metrics.py) / month each date belongs to."""
    dates = pd.DatetimeIndex(dates)
    if period == "day":
        return dates
    if period == "week":
        return dates.to_period("W-SUN").start_time
    if period == "month":
        return dates.to_period("M").start_time
    raise ValueError(f"period must be day, week or month, not {period}")


def summarise(paths, forecast_wide, dates, group_of, period, coverage=0.8, keep=None, actual_wide=None):
    """
    Ranges per (group, period): the forecast, the median path, and low / high holding `coverage` of the paths.
        dates        the calendar day of each row of forecast_wide
        group_of     {unit: group label}; units missing from it are left out
        keep         optional [days x units] 0/1 mask: only those cells are added up (the coverage check uses it to
                     match the published actuals)
        actual_wide  optional [days x units] actuals, added up the same way into an "actual" column
    """
    units = list(forecast_wide.columns)
    point = forecast_wide.to_numpy(float)
    actual = None
    if actual_wide is not None:
        actual = actual_wide.to_numpy(float)
    if keep is not None:
        paths = paths * keep[np.newaxis]
        point = point * keep

    periods = period_start(dates, period)
    low_quantile = (1 - coverage) / 2
    high_quantile = 1 - low_quantile
    groups = pd.Series(group_of).reindex(units)

    rows = []
    for group in groups.dropna().unique():
        columns = np.flatnonzero((groups == group).to_numpy())
        group_paths = paths[:, :, columns].sum(axis=2)          # [paths x days]
        group_point = point[:, columns].sum(axis=1)             # [days]
        for start in pd.unique(periods):
            days = np.flatnonzero(periods == start)
            totals = group_paths[:, days].sum(axis=1)           # one total per path
            row = {"group": group, period: start, "days": len(days), "forecast": group_point[days].sum(),
                   "low": np.quantile(totals, low_quantile), "median": np.median(totals),
                   "high": np.quantile(totals, high_quantile)}
            if actual is not None:
                row["actual"] = actual[days][:, columns].sum()
            rows.append(row)
    return pd.DataFrame(rows)


def coverage_check(scored, unit_column, levels, coverage=0.8, n_paths=N_PATHS):
    """
    Are the ranges honest? Each back-test date is held out; its ranges come from the other dates' errors with its own
    target days blanked, then we count how often its actual falls inside.
        levels  {level name: (group_of, period)}
    Returns one row per level, back-test date, group and period, with the range, the actual and "widen needed".
    """
    ratios = error_ratios(scored, unit_column)
    hits = []
    for forecast_date, one in scored.groupby("forecast_date"):
        forecast_date = pd.Timestamp(forecast_date)
        others = {date: table for date, table in ratios.items() if date != forecast_date}
        others = blank_days(others, one["date"].min(), one["date"].max())

        all_days = np.arange(1, one["days_ahead"].max() + 1)
        forecast_wide = one.pivot(index="days_ahead", columns=unit_column, values="model").reindex(all_days)
        actual_wide = one.pivot(index="days_ahead", columns=unit_column, values="actual").reindex(all_days)
        keep = actual_wide.notna().to_numpy().astype(float)     # score only cells with a published actual
        forecast_wide = forecast_wide.fillna(0.0)
        actual_wide = actual_wide.fillna(0.0)
        dates = forecast_date + pd.to_timedelta(all_days, unit="D")

        paths, _ = replay_paths(forecast_wide, others, n_paths)
        for level, (group_of, period) in levels.items():
            table = summarise(paths, forecast_wide, dates, group_of, period, coverage, keep, actual_wide)
            table = table[table["forecast"] > 0]                # periods with nothing published
            table = table.rename(columns={period: "period"})
            hits.append(table.assign(level=level, forecast_date=forecast_date))

    hits = pd.concat(hits, ignore_index=True)

    # how much the range would have to widen around its median to hold the actual (1 = exactly on the edge)
    below_median = hits["actual"] < hits["median"]
    needed_below = (hits["median"] - hits["actual"]) / (hits["median"] - hits["low"])
    needed_above = (hits["actual"] - hits["median"]) / (hits["high"] - hits["median"])
    needed = needed_above.where(~below_median, needed_below)
    hits["widen needed"] = needed.fillna(0.0).clip(upper=MAX_WIDEN)     # 0 / 0: the actual is the median
    return hits


def coverage_summary(hits, coverage=0.8):
    """Per level: how often the actual fell inside the raw range, and the widen factor that makes it `coverage`."""
    hits = hits.copy()
    hits["inside"] = (hits["actual"] >= hits["low"]) & (hits["actual"] <= hits["high"])
    hits["below"] = hits["actual"] < hits["low"]
    hits["above"] = hits["actual"] > hits["high"]
    hits["width %"] = 100 * (hits["high"] - hits["low"]) / hits["forecast"]
    summary = hits.groupby("level").agg(ranges=("inside", "size"), inside=("inside", "mean"),
                                        below=("below", "mean"), above=("above", "mean"),
                                        width=("width %", "median"))
    for column in ["inside", "below", "above"]:
        summary[column] = 100 * summary[column]
    summary = summary.rename(columns={"inside": "raw inside %", "below": "raw below low %",
                                      "above": "raw above high %", "width": "raw median width % of forecast"})
    summary["widen factor"] = hits.groupby("level")["widen needed"].quantile(coverage)
    summary["target %"] = 100 * coverage
    return summary


def widen(table, factor):
    """Ranges widened around their median by `factor` (the calibration from coverage_summary); never below 0."""
    table = table.copy()
    gap_below = table["median"] - table["low"]
    gap_above = table["high"] - table["median"]
    table["low"] = (table["median"] - factor * gap_below).clip(lower=0)
    table["high"] = table["median"] + factor * gap_above
    return table
