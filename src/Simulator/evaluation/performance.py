"""
Simulator evaluation - performance level: how accurate each model is, how steady across forecast dates, how it degrades with
days ahead, and how it compares with simple baselines. Called by Forecaster.eval(performance=True).

At every back-test date the models are trained on data up to that day only (Forecaster.models_at, cached), then one
forecast is made from the next day for train_horizon days and compared with what happened:

    flights            P2P per route and day vs actual P2P
                       baselines: same as last year; recent + last year blend
    hotel arrivals     the additive forecast (rest model + flight part of the FORECAST flights; nothing else known)
                       per series and day vs published arrivals (train + test files). Scored as two models, because
                       flights only touch international arrivals and DOMESTIC (UAE residents, the biggest series)
                       would blur the international numbers:
                         international   nationality / region / all international
                         domestic        its total (no flight part: the arrivals model alone)
                       baseline: the seasonal naive; shown next to international: one arrivals model with no split
    guests             guests in house from KNOWN arrivals (the deliverable's setting) vs published guests
                       (only up to 31 Jul 2025, the last day with guests); baseline: the team's month x weekday rate

Ranges (Simulator/uncertainty.py): hotel arrivals only so far, international and domestic apart. Coverage is checked
by holding each back-test date out:
an 80% range should hold the actual about 80% of the time, at every level. The raw ranges are too narrow with few
back-test dates; the check also gives the widen factor per level that calibrates them (used by the Forecaster).
Not scored yet (said, not faked): ranges for flights and guests; guests with nothing known - they need the forecast
path, not built yet.

    result = run(forecaster)        # dict of DataFrames, cached per set of dates and horizon
    result["summary"]               # one row per (model, level): mean / sd / worst WMAPE, bias, best baseline, skill
    result["by_horizon"]            # the same per days-ahead band (mixes seasons: read with lead_effect)
    result["lead_effect"]           # error growth per 30 days of lead, same target month (season held fixed)
    result["per_date"]              # every (model, level, predictor, forecast date)
    result["ranges coverage"]       # hotel arrivals: raw coverage of the 80% range and the widen factor, per level
"""
import numpy as np
import pandas as pd

import cache
from Simulator import uncertainty
from Simulator.evaluation import metrics
from stage2_flights import flight_train
from stage3_hotels import hotel_arrivals_model
from stage3_hotels.departure_model import MonthWeekdayBenchmark, roll_forward
from stage3_hotels.hotel_tables import HotelTables
from stage3_hotels.seasonal_naive import seasonal_naive
from stage4_link.regions import region_of

# quick: for development - 3 dates whose 213-day windows together cover every month, all with guests to score
# full: for numbers we report - every quarter Jan 2024 - Jul 2025
BACKTEST_DATES = {
    "quick": ["2024-07-31", "2025-01-31", "2025-04-30"],
    "full": ["2024-01-31", "2024-04-30", "2024-07-31", "2024-10-31", "2025-01-31", "2025-04-30", "2025-07-31"],
}
DAY = pd.Timedelta(days=1)

FLIGHT_UNITS = {"route": "route", "country": "country", "all routes": None}
FLIGHT_PREDICTORS = ["model", "same as last year", "recent + last year blend"]
HOTEL_UNITS = {"nationality": "series", "region": "region", "all": None}
ARRIVAL_PREDICTORS = ["model", "one model, no split", "seasonal naive"]
GUEST_PREDICTORS = ["model", "month x weekday benchmark"]
# baselines are simple forecasts to beat; components are parts of our own forecast, shown next to it
INTERNATIONAL = "hotel arrivals (international)"
DOMESTIC = "hotel arrivals (domestic)"
DOMESTIC_UNITS = {"domestic": None}
MODEL_BASELINES = {"flights": ["same as last year", "recent + last year blend"],
                   INTERNATIONAL: ["seasonal naive"], DOMESTIC: ["seasonal naive"],
                   "guests": ["month x weekday benchmark"]}
MODEL_COMPONENTS = {"flights": [], INTERNATIONAL: ["one model, no split"], DOMESTIC: [], "guests": []}
MODEL_UNITS = {"flights": FLIGHT_UNITS, INTERNATIONAL: HOTEL_UNITS, DOMESTIC: DOMESTIC_UNITS, "guests": HOTEL_UNITS}
MODEL_PREDICTORS = {"flights": FLIGHT_PREDICTORS, INTERNATIONAL: ARRIVAL_PREDICTORS, DOMESTIC: ARRIVAL_PREDICTORS,
                    "guests": GUEST_PREDICTORS}
HORIZON_UNITS = {"flights": ["route", None], INTERNATIONAL: ["series", None], DOMESTIC: [None],
                 "guests": ["series", None]}
RANGE_COVERAGE = 0.8      # the range the coverage check tests: 80% of actuals should fall inside
NOT_SCORED_YET = ["ranges for flights and guests",
                  "guests with nothing known (needs the forecast path)"]


def region_of_series(series):
    """Hotel series -> reporting region; DOMESTIC is its own group."""
    if series == "DOMESTIC":
        return "Domestic"
    return region_of(series)


def hotel_groups(series_list, unit):
    """
    {series: group label} for a hotel arrivals unit. "nationality" (each its own), "region", "all" (= all
    international): DOMESTIC is left out, flights do not touch it. "domestic": DOMESTIC alone.
    """
    if unit not in ["nationality", "region", "all", "domestic"]:
        raise ValueError(f"unit must be nationality, region, all (international) or domestic, not {unit}")
    groups = {}
    for series in series_list:
        is_domestic = series == "DOMESTIC"
        if unit == "domestic":
            if is_domestic:
                groups[series] = "DOMESTIC"
        elif is_domestic:
            continue
        elif unit == "nationality":
            groups[series] = series
        elif unit == "region":
            groups[series] = region_of_series(series)
        else:
            groups[series] = "all"
    return groups


def ranges_coverage(scored_international, scored_domestic):
    """Held-out hotel arrivals ranges vs actuals at every unit x period (uncertainty.coverage_check), international
    and domestic apart (each replays only its own errors)."""
    hits = []
    for scored, units in [(scored_international, HOTEL_UNITS), (scored_domestic, DOMESTIC_UNITS)]:
        series_list = scored["series"].unique()
        levels = {}
        for unit in units:
            for period in metrics.PERIODS:
                levels[f"{unit} x {period}"] = (hotel_groups(series_list, unit), period)
        hits.append(uncertainty.coverage_check(scored, "series", levels, coverage=RANGE_COVERAGE))
    return pd.concat(hits, ignore_index=True)


# =====================================================================
# One scored table per model and forecast date
# =====================================================================

def flight_scored(forecaster, forecast_date, models):
    first_day = forecast_date + DAY
    end = min(forecast_date + forecaster.train_horizon * DAY, forecaster.flights["date"].max())
    rows = flight_train.forecast(models["flight_model"], forecaster.flights, [first_day], end=end)
    scored = pd.DataFrame({
        "forecast_date": forecast_date,
        "date": rows["date"].to_numpy(),
        "route": rows["route"].to_numpy(),
        "country": rows["country"].to_numpy(),
        "actual": rows["p2p"].to_numpy(float),
        "model": rows["p2p_hat"].to_numpy(float),
        "same as last year": rows["same as last year"].to_numpy(float),
        "recent + last year blend": rows["recent + last year blend"].to_numpy(float),
    })
    scored["days_ahead"] = (scored["date"] - forecast_date).dt.days
    return scored


def hotel_arrivals_scored(forecaster, forecast_date, models):
    known = forecaster.known_hotels_at(forecast_date)
    first_day = forecast_date + DAY
    parts = []
    for segment in hotel_arrivals_model.SEGMENTS:
        grid = hotel_arrivals_model.segment_of(known, segment)
        trained = models["arrivals_models"][segment]
        parts.append(hotel_arrivals_model.forecast_from(trained, grid, first_day, forecaster.train_horizon))
    one_model = pd.concat(parts, ignore_index=True)
    additive = forecaster.arrivals_at(forecast_date, models)

    naive = seasonal_naive(known, first_day, sorted(one_model["date"].unique())).stack()
    naive = naive.rename("seasonal naive").reset_index()
    naive.columns = ["date", "series", "seasonal naive"]

    published = forecaster.hotels[forecaster.hotels["observed"] == 1][["series", "date", "arrivals"]]
    scored = one_model[["series", "date", "arrivals_hat"]].rename(columns={"arrivals_hat": "one model, no split"})
    additive = additive[["series", "date", "arrivals_hat", "flight_part"]].rename(columns={"arrivals_hat": "model"})
    scored = scored.merge(additive, on=["series", "date"])
    scored = scored.merge(naive, on=["series", "date"]).merge(published, on=["series", "date"])
    scored = scored.rename(columns={"arrivals": "actual"})
    scored["forecast_date"] = forecast_date
    scored["days_ahead"] = (scored["date"] - forecast_date).dt.days
    scored["region"] = scored["series"].map(region_of_series)
    return scored


def guests_scored(forecaster, forecast_date, models):
    """Guests rolled forward from the known arrivals; None when no guests are published after the date."""
    last_guests_day = forecaster.last_guests_day()
    if forecast_date >= last_guests_day:
        return None
    tables = HotelTables(forecaster.hotels[forecaster.hotels["date"] <= last_guests_day])
    origin = tables.row_of(forecast_date + DAY)
    end = min(origin + forecaster.train_horizon - 1, len(tables.dates) - 1)
    model = roll_forward(models["departure_model"], tables, origin, end)["guests"]
    benchmark_model = MonthWeekdayBenchmark().fit(tables, forecast_date)
    benchmark = roll_forward(benchmark_model, tables, origin, end)["guests"]

    days = tables.dates[origin:end + 1]
    actual = tables.guests[origin:end + 1]
    published = tables.observed[origin:end + 1] & np.isfinite(actual)
    frames = []
    for column, series in enumerate(tables.series):
        keep = published[:, column]
        frames.append(pd.DataFrame({
            "series": series,
            "date": days[keep],
            "actual": actual[keep, column],
            "model": model[keep, column],
            "month x weekday benchmark": benchmark[keep, column],
        }))
    scored = pd.concat(frames, ignore_index=True)
    scored["forecast_date"] = forecast_date
    scored["days_ahead"] = (scored["date"] - forecast_date).dt.days
    scored["region"] = scored["series"].map(region_of_series)
    return scored


# =====================================================================
# Summaries
# =====================================================================

def compare_with_baselines(model_name, part):
    """part: across_dates rows of one (model, level[, band]) indexed by predictor -> the row of the summary."""
    mine = part.loc["model"]
    baselines = part.loc[MODEL_BASELINES[model_name]]
    best = baselines["wmape mean"].idxmin()
    row = {"WMAPE mean": mine["wmape mean"], "WMAPE sd": mine["wmape sd"], "WMAPE worst": mine["wmape worst"],
           "bias mean %": mine["bias mean"], "best baseline": best,
           "baseline WMAPE": baselines.at[best, "wmape mean"],
           "skill %": 100 * (1 - mine["wmape mean"] / baselines.at[best, "wmape mean"])}
    for component in MODEL_COMPONENTS[model_name]:
        row[f"{component} WMAPE"] = part.at[component, "wmape mean"]
    row["dates"] = int(mine["dates"])
    return row


def summary_table(per_date):
    """One row per (model, level): the model's WMAPE across dates (mean, sd, worst), its bias, the best baseline,
    the skill against it (% of the baseline's error removed), and the model's own components."""
    by_predictor = metrics.across_dates(per_date, ["model_name", "level", "predictor"])
    rows = {}
    for (model_name, level), part in by_predictor.groupby(level=["model_name", "level"]):
        rows[(model_name, level)] = compare_with_baselines(model_name, part.droplevel(["model_name", "level"]))
    table = pd.DataFrame(rows).T
    table.index.names = ["model", "level"]
    return table


def horizon_table(per_band):
    by_predictor = metrics.across_dates(per_band, ["model_name", "unit", "band", "predictor"])
    rows = {}
    for (model_name, unit, band), part in by_predictor.groupby(level=["model_name", "unit", "band"]):
        part = part.droplevel(["model_name", "unit", "band"])
        rows[(model_name, unit, band)] = compare_with_baselines(model_name, part)
    table = pd.DataFrame(rows).T
    table.index.names = ["model", "unit", "days ahead"]
    band_order = {f"{a}-{b}": i for i, (a, b) in enumerate(metrics.HORIZON_BANDS)}
    order = sorted(table.index, key=lambda key: (key[0], key[1], band_order[key[2]]))
    return table.loc[order]


def lead_table(scored_tables):
    """lead_effect for every model at its finest unit and day (model, its baselines, its components)."""
    parts = {}
    for model_name, scored in scored_tables.items():
        unit = HORIZON_UNITS[model_name][0]
        parts[model_name] = metrics.lead_effect(scored, unit, MODEL_PREDICTORS[model_name])
    table = pd.concat(parts, names=["model", "predictor"])
    return table


# =====================================================================
# The whole performance evaluation
# =====================================================================

def run(forecaster, mode="quick", dates=None, force=False):
    """Back-test every model at each date: mode "quick" (3 dates) or "full" (7), or your own `dates` list (overrides
    mode). Cached per set of dates + horizon, so quick and full keep separate caches."""
    if dates is None:
        dates = BACKTEST_DATES[mode]
    dates = [pd.Timestamp(d) for d in dates]
    name = (f"evaluation/performance_{dates[0].date()}_to_{dates[-1].date()}_{len(dates)}dates_"
            f"{forecaster.train_horizon}d")

    def build():
        per_date, per_band = [], []
        scored_tables = {model_name: [] for model_name in MODEL_UNITS}
        for forecast_date in dates:
            models = forecaster.models_at(forecast_date)
            arrivals = hotel_arrivals_scored(forecaster, forecast_date, models)
            is_domestic = arrivals["series"] == "DOMESTIC"
            scored = {"flights": flight_scored(forecaster, forecast_date, models),
                      INTERNATIONAL: arrivals[~is_domestic], DOMESTIC: arrivals[is_domestic],
                      "guests": guests_scored(forecaster, forecast_date, models)}
            for model_name, table in scored.items():
                if table is None or table.empty:
                    continue
                scored_tables[model_name].append(table)
                levels = metrics.score_levels(table, MODEL_UNITS[model_name], MODEL_PREDICTORS[model_name])
                per_date.append(levels.assign(model_name=model_name))
                for unit in HORIZON_UNITS[model_name]:
                    bands = metrics.score_by_horizon(table, unit, MODEL_PREDICTORS[model_name])
                    unit_label = "all" if unit is None else unit
                    per_band.append(bands.assign(model_name=model_name, unit=unit_label))
            print(f"evaluated forecast date {forecast_date.date()}", flush=True)

        return {"per_date": pd.concat(per_date, ignore_index=True), "per_band": pd.concat(per_band, ignore_index=True),
                "scored": {k: pd.concat(v, ignore_index=True) for k, v in scored_tables.items() if v}, "dates": dates}

    # the back-tests are cached; the summary tables are rebuilt from them every time (cheap), so changing how they
    # are summarised never needs the back-tests again
    raw = cache.cached(name, build, force=force)

    def build_coverage():
        return ranges_coverage(raw["scored"][INTERNATIONAL], raw["scored"][DOMESTIC])
    coverage_hits = cache.cached(name + "_ranges_hits", build_coverage, force=force)
    coverage_summary = uncertainty.coverage_summary(coverage_hits, coverage=RANGE_COVERAGE)
    return {"summary": summary_table(raw["per_date"]), "by_horizon": horizon_table(raw["per_band"]),
            "lead_effect": lead_table(raw["scored"]),
            "ranges coverage": coverage_summary, "ranges hits": coverage_hits,
            "per_date": raw["per_date"], "per_band": raw["per_band"], "scored": raw["scored"],
            "dates": raw["dates"], "not scored yet": NOT_SCORED_YET}
