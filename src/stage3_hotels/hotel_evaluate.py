"""
Stage 3 - hotels: how good the departure model is, scored the way the deliverable works.

The test submission is ONE forecast from 1 Aug 2025, rolled for 212 days with known arrivals. We do the same
thing from 6 past forecast starts (Feb 2024 - May 2025): before each, the model is refitted on the days before
it; then one 212-day forecast is rolled forward and compared with the real guests. The team's benchmark
(average rate per nationality x month x weekday) is rolled forward the same way.

Scores per forecast (published days only):
    WMAPE a-b       per nationality, WMAPE over days a..b ahead; then the average over nationalities ("macro")
    average of groups   mean of the 1-7, 8-30, 31-90 and 91-151 groups (the team's protocol metric)
    macro all days      per nationality WMAPE over the whole forecast, averaged over nationalities
    total guests WMAPE  per day, all nationalities summed; then WMAPE over days (the level of the house)
    bias %              total forecast / total actual - 1
    DOMESTIC WMAPE      the residents' series alone
Only nationalities with no unpublished day in the 28 days before the start are scored per nationality (their
starting guests are real); the totals use every published cell.

    result = single_origin_scores()     # cached: stage3/eval_single_origin
    result["mean"]                      # the average over the 6 starts, model vs benchmark
"""
import numpy as np
import pandas as pd

import cache
from stage1_load.load_hotels import load_train
from stage3_hotels.departure_model import DepartureEnsemble, MonthWeekdayBenchmark, roll_forward
from stage3_hotels.hotel_tables import HotelTables

SINGLE_ORIGINS = ["2024-02-01", "2024-05-01", "2024-08-01", "2024-11-01", "2025-02-01", "2025-05-01"]
FORECAST_DAYS = 212               # the test window, 1 Aug 2025 - 28 Feb 2026
CLEAN_HISTORY_DAYS = 28           # a nationality is scored if published every day of the 4 weeks before the start
DAY_GROUPS = [(1, 7), (8, 30), (31, 90), (91, 151), (152, 245)]
GROUPS_IN_AVERAGE = [(1, 7), (8, 30), (31, 90), (91, 151)]


def wmape_per_series(forecast, actual, keep):
    """WMAPE % of each column over the kept cells; NaN for a column with no actual guests."""
    errors = np.where(keep, np.abs(forecast - actual), 0).sum(axis=0)
    totals = np.where(keep, actual, 0).sum(axis=0)
    has_guests = totals > 0
    safe_totals = np.where(has_guests, totals, 1)
    return np.where(has_guests, 100 * errors / safe_totals, np.nan)


def score_one_forecast(tables, origin, forecast_guests):
    """
    origin: row of the forecast start; forecast_guests: [days x series] from roll_forward.
    Returns (dict of scores, monthly bias % of the total).
    """
    n_days = len(forecast_guests)
    days = origin + np.arange(n_days)
    actual = tables.guests[days]

    clean_start = tables.observed[origin - CLEAN_HISTORY_DAYS:origin].all(axis=0)
    published = tables.observed[days] & np.isfinite(forecast_guests)
    scored = published & clean_start[None, :]

    scores = {"nationalities scored": int(clean_start.sum()), "days": n_days}
    for first, last in DAY_GROUPS:
        if first > n_days:
            continue
        in_group = slice(first - 1, min(last, n_days))
        per_series = wmape_per_series(forecast_guests[in_group], actual[in_group], scored[in_group])
        scores[f"WMAPE {first}-{last}"] = float(np.nanmean(per_series))

    group_scores = [scores[f"WMAPE {a}-{b}"] for a, b in GROUPS_IN_AVERAGE if f"WMAPE {a}-{b}" in scores]
    scores["average of groups"] = float(np.mean(group_scores))

    per_series_all_days = wmape_per_series(forecast_guests, actual, scored)
    scores["macro all days"] = float(np.nanmean(per_series_all_days))

    forecast_total = np.where(published, forecast_guests, 0).sum(axis=1)
    actual_total = np.where(published, actual, 0).sum(axis=1)
    scores["total guests WMAPE"] = float(100 * np.abs(forecast_total - actual_total).sum() / actual_total.sum())
    scores["bias %"] = float(100 * (forecast_total.sum() / actual_total.sum() - 1))
    scores["DOMESTIC WMAPE"] = float(per_series_all_days[tables.series.index("DOMESTIC")])

    month = tables.dates[days].to_period("M")
    by_month = pd.DataFrame({"forecast": forecast_total, "actual": actual_total}).groupby(month.to_numpy()).sum()
    monthly_bias = 100 * (by_month["forecast"] / by_month["actual"] - 1)
    return scores, monthly_bias


def single_origin_scores(force=False):
    def build():
        tables = HotelTables(load_train())
        rows, monthly = {}, {}
        for origin_date in SINGLE_ORIGINS:
            origin = tables.row_of(origin_date)
            end = min(origin + FORECAST_DAYS - 1, len(tables.dates) - 1)     # cut at the end of the data
            train_end = pd.Timestamp(origin_date) - pd.Timedelta(days=1)

            models = {
                "departure-rate model": DepartureEnsemble().fit(tables, train_end),
                "benchmark (month x weekday rate)": MonthWeekdayBenchmark().fit(tables, train_end),
            }
            for name, model in models.items():
                forecast = roll_forward(model, tables, origin, end)
                scores, monthly_bias = score_one_forecast(tables, origin, forecast["guests"])
                rows[(origin_date, name)] = scores
                monthly[(origin_date, name)] = monthly_bias
            print(f"forecast from {origin_date}: done")

        table = pd.DataFrame(rows).T.rename_axis(["forecast from", "model"])
        mean = table.groupby(level="model").mean()
        return {"table": table, "mean": mean, "monthly bias": pd.DataFrame(monthly)}
    return cache.cached("stage3/eval_single_origin", build, force=force)


# =====================================================================
# Arrivals with nothing known, on the real test window
# =====================================================================

ARRIVAL_FORECASTS = ["tree model", "seasonal naive", "reconciled (simulator)"]


def wmape(forecast, actual):
    return 100 * np.abs(np.asarray(forecast, float) - np.asarray(actual, float)).sum() / np.asarray(actual, float).sum()


def arrival_scores(cells, name):
    """WMAPE of one forecast column per nationality x day, and of the daily / weekly / monthly totals; bias %.
    cells: published test cells with columns date, arrivals, <name>, full_week."""
    daily = cells.groupby("date")[[name, "arrivals"]].sum()
    full_weeks = cells[cells["full_week"]]
    weekly = full_weeks.groupby(full_weeks["date"].dt.to_period("W-SUN"))[[name, "arrivals"]].sum()
    monthly = cells.groupby(cells["date"].dt.to_period("M"))[[name, "arrivals"]].sum()
    return {
        "nationality x day": wmape(cells[name], cells["arrivals"]),
        "total x day": wmape(daily[name], daily["arrivals"]),
        "total x week": wmape(weekly[name], weekly["arrivals"]),
        "total x month": wmape(monthly[name], monthly["arrivals"]),
        "bias %": 100 * (cells[name].sum() / cells["arrivals"].sum() - 1),
    }


def test_window_scores(force=False):
    """
    The tree model alone, the seasonal naive, and the reconciled forecast (the simulator's baseline), all made
    on 1 Aug 2025 with nothing known, vs the arrivals published in the test files (Aug 2025 - Feb 2026).
    Weeks = complete Monday-Sunday weeks. Segments: international, domestic, all guests.
    """
    from stage1_load.load_hotels import load_test
    from stage3_hotels.hotel_arrivals_model import nothing_known_forecast
    from stage3_hotels.seasonal_naive import baseline_arrivals, seasonal_naive

    def build():
        hotel, test = load_train(), load_test()
        origin = hotel["date"].max() + pd.Timedelta(days=1)

        model = nothing_known_forecast()
        model = model[model["date"] <= test["date"].max()]
        model = model[["series", "date", "arrivals_hat"]].rename(columns={"arrivals_hat": "tree model"})

        reconciled = baseline_arrivals()[["series", "date", "arrivals"]]
        reconciled = reconciled.rename(columns={"arrivals": "reconciled (simulator)"})

        naive = seasonal_naive(hotel, origin, sorted(model["date"].unique()))
        naive = naive.stack().rename("seasonal naive").reset_index()
        naive.columns = ["date", "series", "seasonal naive"]

        published = test.loc[test["observed"] == 1, ["series", "date", "arrivals"]]
        cells = model.merge(reconciled, on=["series", "date"])
        cells = cells.merge(naive, on=["series", "date"])
        cells = cells.merge(published, on=["series", "date"])

        week = cells["date"].dt.to_period("W-SUN")
        days_in_week = cells.groupby(week)["date"].nunique()
        cells["full_week"] = week.map(days_in_week).to_numpy() == 7

        segments = {
            "international": cells[cells["series"] != "DOMESTIC"],
            "domestic": cells[cells["series"] == "DOMESTIC"],
            "all guests": cells,
        }
        rows = {}
        for segment, part in segments.items():
            for name in ARRIVAL_FORECASTS:
                rows[(segment, name)] = arrival_scores(part, name)
        table = pd.DataFrame(rows).T.rename_axis(["segment", "forecast"])

        month = cells["date"].dt.to_period("M").dt.start_time
        monthly = cells.groupby(month)[["arrivals"] + ARRIVAL_FORECASTS].sum()
        monthly = monthly.rename(columns={"arrivals": "actual"})
        monthly["reconciled vs actual %"] = 100 * (monthly["reconciled (simulator)"] / monthly["actual"] - 1)
        return {"table": table, "monthly": monthly}
    return cache.cached("stage3/eval_test_window", build, force=force)
