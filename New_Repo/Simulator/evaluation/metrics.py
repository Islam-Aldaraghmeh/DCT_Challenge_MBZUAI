"""
Simulator evaluation - the measuring tools every evaluation shares.

A "scored" table has one row per (unit, day) of one forecast, with:
    forecast_date   the last observed day of that forecast
    date            the target day;  days_ahead = date - forecast_date (1 = the first forecast day)
    actual          what happened
    <predictor>     one column per forecast being judged (the model, its baselines)
    plus the columns used to group (e.g. route, country / series, region)

    table = score_levels(scored, UNITS, ["model", "baseline"])     # WMAPE % and bias % per level and forecast
    bands = score_by_horizon(scored, "route", ["model"])            # the same by days-ahead band

WMAPE % = 100 x sum |forecast - actual| / sum actual (the total miss as a share of the total).
Bias %  = 100 x (sum forecast / sum actual - 1) (+ = over-forecast).
Levels: forecasts are summed within (forecast date, unit, period) before scoring, so different forecasts are
never mixed in one cell. Weeks run Monday-Sunday and only complete weeks inside a forecast window are scored.
"""
import numpy as np
import pandas as pd

PERIODS = ["day", "week", "month"]
HORIZON_BANDS = [(1, 7), (8, 30), (31, 90), (91, 213)]


def wmape(forecast, actual):
    forecast = np.asarray(forecast, float)
    actual = np.asarray(actual, float)
    return 100 * np.abs(forecast - actual).sum() / actual.sum()


def bias(forecast, actual):
    return 100 * (np.asarray(forecast, float).sum() / np.asarray(actual, float).sum() - 1)


def add_periods(scored):
    """day / week (Monday start) / month columns, and full_week = the week lies whole inside its forecast window."""
    scored = scored.copy()
    scored["day"] = scored["date"]
    scored["week"] = scored["date"].dt.to_period("W-SUN").dt.start_time
    scored["month"] = scored["date"].dt.to_period("M").dt.start_time
    days_in_week = scored.groupby(["forecast_date", "week"])["date"].transform("nunique")
    scored["full_week"] = days_in_week == 7
    return scored


def score_levels(scored, units, predictors):
    """
    units: {unit name: grouping column, or None for everything}. Every unit is scored by day, week and month.
    Returns one row per (level, forecast_date, predictor) with wmape and bias.
    """
    scored = add_periods(scored)
    rows = []
    for unit_name, unit_column in units.items():
        for period in PERIODS:
            part = scored
            if period == "week":
                part = scored[scored["full_week"]]
            keys = ["forecast_date", period]
            if unit_column is not None:
                keys = ["forecast_date", unit_column, period]
            totals = part.groupby(keys)[["actual"] + predictors].sum().reset_index()
            for forecast_date, one in totals.groupby("forecast_date"):
                for predictor in predictors:
                    rows.append({"level": f"{unit_name} x {period}", "forecast_date": forecast_date,
                                 "predictor": predictor, "wmape": wmape(one[predictor], one["actual"]),
                                 "bias": bias(one[predictor], one["actual"])})
    return pd.DataFrame(rows)


def horizon_band(days_ahead):
    """'1-7', '8-30', ... for each days-ahead value (NaN beyond the last band)."""
    labels = pd.Series(np.nan, index=range(len(days_ahead)), dtype=object)
    days_ahead = np.asarray(days_ahead)
    for first, last in HORIZON_BANDS:
        inside = (days_ahead >= first) & (days_ahead <= last)
        labels[inside] = f"{first}-{last}"
    return labels.to_numpy()


def score_by_horizon(scored, unit_column, predictors):
    """WMAPE and bias per days-ahead band, per unit and day (unit_column None = all units summed per day).
    One row per (band, forecast_date, predictor)."""
    keys = ["forecast_date", "date", "days_ahead"]
    if unit_column is not None:
        keys = ["forecast_date", unit_column, "date", "days_ahead"]
    totals = scored.groupby(keys)[["actual"] + predictors].sum().reset_index()
    totals["band"] = horizon_band(totals["days_ahead"])
    rows = []
    for (band, forecast_date), one in totals.dropna(subset=["band"]).groupby(["band", "forecast_date"]):
        for predictor in predictors:
            rows.append({"band": band, "forecast_date": forecast_date, "predictor": predictor,
                         "wmape": wmape(one[predictor], one["actual"]), "bias": bias(one[predictor], one["actual"])})
    return pd.DataFrame(rows)


def lead_effect(scored, unit_column, predictors):
    """
    How error grows with distance, with the season held fixed: the same target month forecast from different
    forecast dates. (Plain days-ahead bands mix seasons: a hard month - Ramadan, summer - lands in whichever band it
    falls in, and hides the effect of distance.) Per predictor:
        growth per 30 days   error points added per 30 extra days of lead, within the same target month
                             (least-squares slope after removing each month's own mean error and lead)
        longer lead worse %  months where the forecast from the furthest date was worse than from the nearest
        short / long lead    mean error from the nearest and from the furthest forecast date of each month
    """
    scored = scored.copy()
    scored["target_month"] = scored["date"].dt.to_period("M")
    keys = ["target_month", "forecast_date", "date"]
    if unit_column is not None:
        keys = ["target_month", "forecast_date", unit_column, "date"]
    totals = scored.groupby(keys)[["actual"] + predictors].sum().reset_index()
    totals["days_ahead"] = (totals["date"] - totals["forecast_date"]).dt.days

    rows = {}
    for predictor in predictors:
        cells = []
        for (month, forecast_date), one in totals.groupby(["target_month", "forecast_date"]):
            cells.append({"target_month": month, "lead": one["days_ahead"].mean(),
                          "error": wmape(one[predictor], one["actual"])})
        cells = pd.DataFrame(cells)
        cells = cells.groupby("target_month").filter(lambda month: len(month) >= 2)
        lead_centred = cells["lead"] - cells.groupby("target_month")["lead"].transform("mean")
        error_centred = cells["error"] - cells.groupby("target_month")["error"].transform("mean")
        slope = (lead_centred * error_centred).sum() / (lead_centred ** 2).sum()
        nearest = cells.loc[cells.groupby("target_month")["lead"].idxmin()]
        furthest = cells.loc[cells.groupby("target_month")["lead"].idxmax()]
        rows[predictor] = {"growth per 30 days": 30 * slope,
                           "longer lead worse %": 100 * (furthest["error"].to_numpy() > nearest["error"].to_numpy()).mean(),
                           "short lead": nearest["error"].mean(), "long lead": furthest["error"].mean(),
                           "months compared": len(nearest)}
    return pd.DataFrame(rows).T


def across_dates(per_date, keys):
    """Summary over forecast dates: mean, sd and worst WMAPE, mean bias, number of dates."""
    grouped = per_date.groupby(keys)
    summary = pd.DataFrame({
        "wmape mean": grouped["wmape"].mean(),
        "wmape sd": grouped["wmape"].std(),
        "wmape worst": grouped["wmape"].max(),
        "bias mean": grouped["bias"].mean(),
        "dates": grouped["wmape"].size(),
    })
    return summary
