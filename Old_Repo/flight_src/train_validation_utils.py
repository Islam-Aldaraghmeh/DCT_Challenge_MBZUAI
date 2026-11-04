"""
Training, evaluation and backtesting for the tree-based flight model.
"""
import numpy as np
import pandas as pd

from Old_Repo.flight_src.FlightDataset import FlightRowBuilder
from Old_Repo.flight_src.FlightModel import FlightGBM
from Old_Repo.flight_src.Preprocessor import FlightDataProcessor
from Old_Repo.flight_src.utils import wape


# =====================================================================
# Baselines (computed from the rows themselves: they are features)
# =====================================================================

def baseline_predictions(rows):
    """P2P forecasts from simple rules, with fallbacks for missing history."""
    seats = rows["seats"]
    r28 = rows["r28"].fillna(rows["r91"]).fillna(rows["r_last"])
    wd8 = rows["wd8"].fillna(r28)
    naive = rows["naive_ratio"].fillna(r28)
    return pd.DataFrame({
        "recent28": r28 * seats,
        "weekday8": wd8 * seats,
        "naive_blend": naive * seats,
    }, index=rows.index)


# =====================================================================
# Evaluation
# =====================================================================

def evaluate(scored, pred_col="p2p_hat", baselines=True, horizon_bucket=None,
             verbose=True, label=""):
    """
    scored: rows + prediction columns (see score()).
    Rows with no usable baseline (e.g. brand-new routes) are scored by the
    model but excluded from the baseline comparison.
    """
    res = {"model": wape(scored[pred_col], scored["p2p"])}

    if baselines:
        b = baseline_predictions(scored)
        ok = b.notna().all(axis=1)
        for c in b:
            res[c] = wape(b.loc[ok, c], scored.loc[ok, "p2p"])
        res["model (same rows as baselines)"] = wape(scored.loc[ok, pred_col], scored.loc[ok, "p2p"])

    if verbose:
        print(f"--- {label}  ({scored['route_id'].nunique()} routes, {len(scored):,} route-days)")
        for k, v in res.items():
            print(f"  {k:32s} WAPE {v:6.2f}%")

    if "lf_hat" in scored:
        pax_w = scored["pax"].clip(lower=0)
        ok = scored["share_target"].notna()
        res["lf_mae"] = np.average(np.abs(scored["lf_hat"] - scored["lf_target"]), weights=scored["seats"])
        res["share_mae"] = np.average(np.abs(scored.loc[ok, "share_hat"] - scored.loc[ok, "share_target"]),
                                      weights=pax_w[ok] + 1e-9)
        res["passengers_wape"] = wape(scored["lf_hat"] * scored["seats"], scored["pax"])
        if verbose:
            print(f"  load factor MAE (seat-weighted)  {res['lf_mae']:.4f}   "
                  f"-> passengers WAPE {res['passengers_wape']:.2f}%")
            print(f"  P2P share MAE (pax-weighted)     {res['share_mae']:.4f}")

    bucket = horizon_bucket or max(1, int(scored["h"].max() + 1) // 6)
    by_h = scored.groupby(scored["h"] // bucket * bucket).apply(
        lambda g: wape(g[pred_col], g["p2p"]), include_groups=False)
    by_m = scored.groupby(scored["date"].dt.to_period("M")).apply(
        lambda g: wape(g[pred_col], g["p2p"]), include_groups=False)

    if verbose:
        print("  by horizon:", "  ".join(f"d+{h}: {v:.1f}%" for h, v in by_h.items()))
        print("  by month:  ", "  ".join(f"{p}: {v:.1f}%" for p, v in by_m.items()))

    res["by_horizon"] = by_h
    res["by_month"] = by_m
    return res


def confidence_flags(rows, low=0.7, high=1.5):
    """
    True where the route's recent history and last year disagree strongly:
    P2P per seat (yoy_trend) or P2P share (share_trend) over the last 28 days
    is below `low` x or above `high` x the same 28 days one year earlier.

    A regime may be starting or ending, so the forecast is less reliable.
    In the 3-fold backtest, flagged forecasts covered ~11% of P2P with ~30%
    WAPE, against ~18% for the rest. Pulling flagged forecasts toward last
    year did NOT help on average, so this is a warning, not a correction.
    """
    trends = rows[["yoy_trend", "share_trend"]].astype(float)
    return ((trends < low) | (trends > high)).any(axis=1)


def score(model, rows, **predict_kwargs):
    return pd.concat([rows, model.predict(rows, **predict_kwargs)], axis=1)


# =====================================================================
# One fold: fit on data up to train_end, forecast origins in the target range
# =====================================================================

def run_fold(
    grid,
    train_end,
    target_start,
    target_end,
    horizon=30,
    train_stride=7,
    test_stride=1,
    cold_start_frac=0.15,
    complete_windows=True,
    calendar=None,
    processor_kwargs=None,
    model_kwargs=None,
    verbose=True,
):
    """
    Returns (model, processor, builder, scored_test_rows).

    test_stride: days between test origins. 1 matches the original
    validation; use 7 for long horizons (row counts grow with horizon).

    Categories are learned from data up to train_end only, so routes first
    seen afterwards enter the test as genuinely new routes.
    """
    train_end = pd.Timestamp(train_end)

    processor = FlightDataProcessor(**(processor_kwargs or {}))
    processor.fit(grid[grid["Date"] <= train_end])
    data = processor.transform(grid)

    builder = FlightRowBuilder(horizon=horizon, calendar=calendar)
    features = builder.feature_names(processor)

    train = builder.build(
        data, processor,
        origin_start=data["Date"].min(), origin_end=train_end,
        stride=train_stride, max_target_date=train_end,
    )
    if cold_start_frac:
        train = builder.add_cold_start_rows(train, frac=cold_start_frac)

    test = builder.build(
        data, processor,
        origin_start=target_start, origin_end=target_end,
        stride=test_stride, max_target_date=target_end,
        complete_windows=complete_windows,
    )

    model = FlightGBM(features, processor.categorical_features, **(model_kwargs or {}))
    model.fit(train)
    scored = score(model, test)

    if verbose:
        evaluate(scored, label=f"train <= {train_end.date()}, targets "
                               f"{pd.Timestamp(target_start).date()} -> {pd.Timestamp(target_end).date()}")

    return model, processor, builder, scored


def backtest(grid, folds, **fold_kwargs):
    """
    folds: list of (train_end, target_start, target_end).
    Returns one summary row per fold plus the scored rows of every fold.
    """
    summary, all_scored = [], []
    for train_end, t_start, t_end in folds:
        _, _, _, scored = run_fold(grid, train_end, t_start, t_end, **fold_kwargs)
        res = evaluate(scored, verbose=False)
        summary.append({
            "train_end": train_end, "targets": f"{t_start} -> {t_end}",
            **{k: v for k, v in res.items() if not isinstance(v, pd.Series)},
        })
        all_scored.append(scored.assign(fold=f"{t_start} -> {t_end}"))

    summary = pd.DataFrame(summary)
    num = summary.select_dtypes("number").columns
    summary.loc["mean"] = summary[num].mean()
    return summary, pd.concat(all_scored, ignore_index=True)


# =====================================================================
# Cold start: routes that launched after the training cutoff
# =====================================================================

def launched_routes(grid, after, min_days=30):
    """route_ids whose first operation is after `after` and that have at
    least `min_days` days of data after launch."""
    op = grid[grid["operational"] == 1]
    rid = (op["Departure Country Name"] + " | " + op["Departure City"]
           + " | " + op["Airline Name"])
    first = op.groupby(rid)["Date"].min()
    end = grid["Date"].max()
    ok = (first > pd.Timestamp(after)) & ((end - first).dt.days >= min_days)
    return first[ok]


def cold_start_evaluation(grid, model, processor, builder, train_end, first_days=None,
                          verbose=True):
    """
    For every route launched after train_end, forecast its first days from
    its launch date (no history exists, its route code is unknown to the
    model) and compare with simple fallbacks learned on the training period.
    """
    first_days = min(first_days or builder.horizon, builder.horizon)
    launches = launched_routes(grid, train_end, min_days=first_days)
    data = processor.transform(grid)

    parts = []
    for route_id, launch in launches.items():
        rows = builder.build(
            data, processor,
            origin_start=launch, origin_end=launch, stride=1,
            routes={route_id},
        )
        if len(rows):
            parts.append(rows[rows["h"] < first_days])
    if not parts:
        print("No launches to evaluate.")
        return None
    rows = pd.concat(parts, ignore_index=True)
    scored = score(model, rows)

    # Fallback baselines from the training period: average P2P per seat of
    # the same airline (if it existed), else of the same airline type
    train = data[(data["Date"] <= pd.Timestamp(train_end)) & (data["operational"] == 1)]
    by_airline = train.groupby("Airline Name").apply(
        lambda g: g["Total P2P"].sum() / g["Total Seats"].sum(), include_groups=False)
    by_type = train.groupby("airline_type").apply(
        lambda g: g["Total P2P"].sum() / g["Total Seats"].sum(), include_groups=False)
    airline_type = data.drop_duplicates("route_id").set_index("route_id")["airline_type"]
    fallback = scored["Airline Name"].map(by_airline).fillna(
        scored["route_id"].map(airline_type).map(by_type))
    scored["p2p_fallback"] = fallback * scored["seats"]

    if verbose:
        print(f"--- Cold start: {scored['route_id'].nunique()} routes launched after "
              f"{pd.Timestamp(train_end).date()}, first {first_days} days from launch")
        print(f"  model                        WAPE {wape(scored['p2p_hat'], scored['p2p']):6.2f}%")
        print(f"  airline / airline-type mean  WAPE {wape(scored['p2p_fallback'], scored['p2p']):6.2f}%")

    return scored
