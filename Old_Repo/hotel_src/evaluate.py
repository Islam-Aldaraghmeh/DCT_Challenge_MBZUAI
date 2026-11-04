"""
Scoring, backtesting and forecasting for the hotel models.
"""
import numpy as np
import pandas as pd

from Old_Repo.flight_src.utils import wape
from Old_Repo.hotel_src.data import extend_grid
from Old_Repo.hotel_src.model import HotelGBM, rollout
from Old_Repo.hotel_src.rows import HotelRowBuilder


def naive_inputs(rows):
    """Simple rules: arrivals = same weekday / last year blend, same-day =
    last 28 days, departure rate = same weekday (else last 28 days)."""
    a = rows["a_naive"].astype(float).fillna(rows["a28"].astype(float)).fillna(0).to_numpy()
    s = rows["s28"].astype(float).fillna(0).to_numpy()
    r = rows["r_wd8"].astype(float).fillna(rows["r28"].astype(float)).fillna(0.3).to_numpy()
    return a, s, r


def score(model, rows, arrival_correction=None):
    """
    rows + model forecasts (and naive forecasts for comparison).
    arrival_correction: optional array aligned with rows, added to the
    predicted arrivals before the rollout (e.g. the flight-based correction).
    The identity then carries it into guests and departures.
    """
    p = model.predict(rows)
    arr = p["arrivals_hat"].to_numpy()
    if arrival_correction is not None:
        arr = np.maximum(arr + np.asarray(arrival_correction, float), 0)
    g, d = rollout(rows, arr, p["same_day_hat"], p["rate_hat"])
    a_n, s_n, r_n = naive_inputs(rows)
    g_n, d_n = rollout(rows, a_n, s_n, r_n)
    return rows.assign(
        arrivals_hat=arr, same_day_hat=p["same_day_hat"].to_numpy(), rate_hat=p["rate_hat"].to_numpy(),
        guests_hat=g, departures_hat=d,
        arrivals_naive=a_n, guests_naive=g_n, departures_naive=d_n,
    )


def evaluate(scored, verbose=True, label=""):
    """WAPE of arrivals, guests and departures, model vs naive, per series-day
    and for the total of all series per day."""
    res = {}
    tot = scored.groupby(["origin", "date"])[
        ["arrivals", "arrivals_hat", "arrivals_naive", "guests", "guests_hat", "guests_naive",
         "departures", "departures_hat", "departures_naive"]].sum()
    for q in ("arrivals", "guests", "departures"):
        ok = scored[q].notna()
        res[f"{q} (series x day)"] = (wape(scored.loc[ok, f"{q}_hat"], scored.loc[ok, q]),
                                      wape(scored.loc[ok, f"{q}_naive"], scored.loc[ok, q]))
        res[f"{q} (total x day)"] = (wape(tot[f"{q}_hat"], tot[q]), wape(tot[f"{q}_naive"], tot[q]))
    table = pd.DataFrame(res, index=["model", "naive"]).T

    bucket = max(1, int(scored["h"].max() + 1) // 6)
    by_h = scored.groupby(scored["h"] // bucket * bucket).apply(
        lambda g: wape(g["guests_hat"], g["guests"]), include_groups=False)

    if verbose:
        print(f"--- {label}  ({scored['series'].nunique()} series, {len(scored):,} series-days)")
        print(table.round(2).to_string())
        print("  guests WAPE by horizon:", "  ".join(f"d+{h}: {v:.1f}%" for h, v in by_h.items()))
    return {"table": table, "guests_by_horizon": by_h}


def run_fold(grid, train_end, target_start, target_end, horizon=30, train_stride=7,
             test_stride=1, calendar=None, params=None, model_kwargs=None, verbose=True):
    """Fit on data up to train_end; forecast every origin in the target range
    with complete windows. Returns (model, builder, scored_test_rows)."""
    train_end = pd.Timestamp(train_end)
    builder = HotelRowBuilder(horizon=horizon, calendar=calendar).fit_codes(grid[grid["date"] <= train_end])
    train = builder.build(grid, grid["date"].min(), train_end, stride=train_stride, max_target_date=train_end)
    test = builder.build(grid, target_start, target_end, stride=test_stride,
                         max_target_date=target_end, complete_windows=True)
    model = HotelGBM(builder.feature_names(), params=params, **(model_kwargs or {})).fit(train)
    scored = score(model, test)
    if verbose:
        evaluate(scored, label=f"train <= {train_end.date()}, targets "
                               f"{pd.Timestamp(target_start).date()} -> {pd.Timestamp(target_end).date()}")
    return model, builder, scored


def backtest(grid, folds, **fold_kwargs):
    rows = []
    for train_end, t_start, t_end in folds:
        _, _, scored = run_fold(grid, train_end, t_start, t_end, verbose=False, **fold_kwargs)
        t = evaluate(scored, verbose=False)["table"]
        rows.append({"targets": f"{t_start} -> {t_end}",
                     **{f"{k} | {m}": t.loc[k, m] for k in t.index for m in t.columns}})
    out = pd.DataFrame(rows).set_index("targets")
    out.loc["mean"] = out.mean()
    return out


def forecast(model, builder, grid, origin, horizon=None, arrival_correction=None):
    """
    Forecast every series for `horizon` days from `origin` (data must exist up
    to the day before the origin). Dates past the data are added automatically.
    arrival_correction: optional DataFrame with columns series, date, correction.
    Returns one row per series and day: arrivals, same-day guests, departure
    rate, departures and guests.
    """
    horizon = horizon or builder.horizon
    origin = pd.Timestamp(origin)
    g = extend_grid(grid, origin + pd.Timedelta(days=horizon - 1))
    rows = builder.build(g, origin, origin, stride=1, complete_windows=True)
    corr = None
    if arrival_correction is not None:
        corr = rows[["series", "date"]].merge(arrival_correction, on=["series", "date"], how="left")["correction"].fillna(0).to_numpy()
    s = score(model, rows, arrival_correction=corr)
    return s[["series", "date", "h", "arrivals_hat", "same_day_hat", "rate_hat", "departures_hat", "guests_hat"]]
