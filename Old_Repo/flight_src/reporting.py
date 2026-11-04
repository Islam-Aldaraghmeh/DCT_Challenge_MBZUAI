"""
Route selection, training and planner-oriented evaluation for the final
flight model. Keeps the final notebook short: the notebook calls these
functions and draws the charts.
"""
import numpy as np
import pandas as pd

from Old_Repo.flight_src.FlightDataset import FlightRowBuilder
from Old_Repo.flight_src.FlightModel import FlightGBM
from Old_Repo.flight_src.Preprocessor import FlightDataProcessor
from Old_Repo.flight_src.train_validation_utils import baseline_predictions, confidence_flags, score
from Old_Repo.flight_src.utils import AIRLINE_TYPES, ROUTE_COLS, wape


# =====================================================================
# Route selection (uses only data up to the training cutoff)
# =====================================================================

def route_ids(df):
    return (df["Departure Country Name"].astype(str) + " | " + df["Departure City"].astype(str)
            + " | " + df["Airline Name"].astype(str))


def select_routes(grid, until, lookback_days=365, min_operating_days=120,
                  min_p2p_per_flight=30, exclude_charter=True):
    """
    "Decent" routes over the `lookback_days` before `until`:
      * operated on at least `min_operating_days` days (regular, not patchy)
      * carried at least `min_p2p_per_flight` P2P passengers per flight on average
      * not a charter airline
    Returns (set of route_ids, per-route summary table).
    """
    until = pd.Timestamp(until)
    w = grid[(grid["Date"] > until - pd.Timedelta(days=lookback_days)) & (grid["Date"] <= until)]
    s = w.groupby(ROUTE_COLS).agg(operating_days=("operational", "sum"), p2p=("Total P2P", "sum"))
    s = s[s["operating_days"] > 0].copy()
    s["p2p_per_flight"] = s["p2p"] / s["operating_days"]
    s["airline_type"] = [AIRLINE_TYPES.get(a, "unknown") for a in s.index.get_level_values("Airline Name")]
    s["selected"] = (s["operating_days"] >= min_operating_days) & (s["p2p_per_flight"] >= min_p2p_per_flight)
    if exclude_charter:
        s["selected"] &= s["airline_type"] != "charter"
    s = s.reset_index()
    s["route_id"] = route_ids(s)
    return set(s.loc[s["selected"], "route_id"]), s


def keep_routes(grid, routes):
    return grid[route_ids(grid).isin(routes)].reset_index(drop=True)


# =====================================================================
# Training
# =====================================================================

def fit_flight_model(grid, train_end, horizon, calendar=None, processor_kwargs=None,
                     model_kwargs=None, train_stride=15, cold_start_frac=0.15):
    """
    Fit the processor (category codes) and the LF x share model on data up to
    train_end. train_stride: days between training origins (15 is not a
    multiple of 7, so origins rotate through the weekdays).
    Returns (model, processor, builder, transformed data).
    """
    train_end = pd.Timestamp(train_end)
    processor = FlightDataProcessor(**(processor_kwargs or {}))
    processor.fit(grid[grid["Date"] <= train_end])
    data = processor.transform(grid)

    builder = FlightRowBuilder(horizon=horizon, calendar=calendar)
    rows = builder.build(data, processor, origin_start=data["Date"].min(), origin_end=train_end,
                         stride=train_stride, max_target_date=train_end)
    rows = builder.add_cold_start_rows(rows, frac=cold_start_frac)

    model = FlightGBM(builder.feature_names(processor), processor.categorical_features,
                      **(model_kwargs or {}))
    model.fit(rows)
    return model, processor, builder, data


def forecast_rows(model, processor, builder, data, origin_start, origin_end, end, stride=7):
    """Forecasts from every origin in [origin_start, origin_end] (every `stride`
    days), each as far ahead as the horizon allows but not past `end`."""
    rows = builder.build(data, processor, origin_start=origin_start, origin_end=origin_end,
                         stride=stride, max_target_date=end, complete_windows=False)
    s = score(model, rows)
    b = baseline_predictions(s)
    s["p2p_naive_blend"] = b["naive_blend"]
    # seasonal naive: last year's P2P per seat x this year's seats (blend where last year is missing)
    s["p2p_last_year"] = (s["yoy364"].astype(float) * s["seats"]).fillna(b["naive_blend"])
    s["low_confidence"] = confidence_flags(s)
    s["week"] = s["date"].dt.to_period("W-SUN").dt.start_time
    s["month"] = s["date"].dt.to_period("M").dt.start_time
    return s


# =====================================================================
# Planner-oriented evaluation
# =====================================================================

LEVELS = {
    "route x day": ["route_id", "date"],
    "route x week": ["route_id", "week"],
    "route x month": ["route_id", "month"],
    "country x month": ["Departure Country Name", "month"],
    "all routes x day": ["date"],
    "all routes x week": ["week"],
    "all routes x month": ["month"],
}

PREDICTORS = {
    "model": "p2p_hat",
    "same as last year": "p2p_last_year",
    "recent + last year blend": "p2p_naive_blend",
}


def accuracy_by_level(scored, levels=LEVELS, predictors=PREDICTORS):
    """
    WAPE ("typical % miss" of the total) at each planning level, for the model
    and simple rules, plus the model's bias (+ = over-forecast). Forecasts from
    different origins are never mixed.
    """
    keys_extra = ["origin"] if scored["origin"].nunique() > 1 else []
    cols = list(predictors.values()) + ["p2p"]
    out = {}
    for name, keys in levels.items():
        a = scored.groupby(keys_extra + keys)[cols].sum()
        row = {p: wape(a[c], a["p2p"]) for p, c in predictors.items()}
        row["model bias %"] = 100 * (a["p2p_hat"].sum() - a["p2p"].sum()) / a["p2p"].sum()
        out[name] = row
    return pd.DataFrame(out).T


def horizon_curve(scored, train_end, max_days_ahead, bucket=30):
    """WAPE by days ahead, scored only on target dates every horizon up to
    max_days_ahead can reach, so the curve measures distance, not season."""
    start = pd.Timestamp(train_end) + pd.Timedelta(days=max_days_ahead)
    s = scored[(scored["date"] >= start) & (scored["h"] < max_days_ahead)]
    curve = s.groupby(s["h"] // bucket * bucket).apply(
        lambda g: wape(g["p2p_hat"], g["p2p"]), include_groups=False)
    return curve, (start.date(), s["date"].max().date())


def weekly_error_band(scored, low=0.10, high=0.90):
    """
    Relative error of the all-routes weekly total (actual / forecast - 1) over
    full weeks of the validation forecasts. Returns the low / high quantiles:
    "80% of weeks land within this range of the forecast".
    """
    w = scored.groupby(["origin", "week"]).agg(p2p=("p2p", "sum"), hat=("p2p_hat", "sum"),
                                               days=("date", "nunique"))
    w = w[w["days"] == 7]
    rel = w["p2p"] / w["hat"] - 1
    return float(rel.quantile(low)), float(rel.quantile(high))


def biggest_routes(scored, n=15):
    t = scored.groupby("route_id").agg(actual=("p2p", "sum"), forecast=("p2p_hat", "sum"))
    t["difference %"] = 100 * (t["forecast"] / t["actual"] - 1)
    t["daily WAPE %"] = scored.groupby("route_id").apply(
        lambda g: wape(g["p2p_hat"], g["p2p"]), include_groups=False)
    return t.sort_values("actual", ascending=False).head(n)


def error_sources(scored, by="airline_type"):
    """Share of P2P vs share of total forecast error, typical miss and bias
    (+ = over-forecast), per group."""
    e = scored.assign(abs_err=(scored["p2p_hat"] - scored["p2p"]).abs())
    t = e.groupby(by).agg(p2p=("p2p", "sum"), hat=("p2p_hat", "sum"), abs_err=("abs_err", "sum"))
    return pd.DataFrame({
        "share of P2P %": 100 * t["p2p"] / t["p2p"].sum(),
        "share of error %": 100 * t["abs_err"] / t["abs_err"].sum(),
        "daily WAPE %": 100 * t["abs_err"] / t["p2p"],
        "bias %": 100 * (t["hat"] / t["p2p"] - 1),
    }).sort_values("share of error %", ascending=False)


def confidence_summary(scored):
    f = scored["low_confidence"]
    return pd.DataFrame({
        "share of P2P %": [100 * scored.loc[f, "p2p"].sum() / scored["p2p"].sum(),
                           100 * scored.loc[~f, "p2p"].sum() / scored["p2p"].sum()],
        "daily WAPE %": [wape(scored.loc[f, "p2p_hat"], scored.loc[f, "p2p"]),
                         wape(scored.loc[~f, "p2p_hat"], scored.loc[~f, "p2p"])],
    }, index=["low confidence", "normal"])


EXPORT_COLUMNS = {
    "route_id": "route_id", "Departure Country Name": "country", "Departure City": "city",
    "Airline Name": "airline", "date": "date", "h": "days_ahead", "seats": "seats",
    "lf_hat": "load_factor_forecast", "share_hat": "p2p_share_forecast",
    "p2p_hat": "p2p_forecast", "p2p": "p2p_actual", "low_confidence": "low_confidence",
}


def export_table(scored):
    return (scored[list(EXPORT_COLUMNS)].rename(columns=EXPORT_COLUMNS)
            .sort_values(["route_id", "date"]).reset_index(drop=True))
