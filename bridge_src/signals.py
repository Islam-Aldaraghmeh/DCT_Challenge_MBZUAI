"""
Out-of-sample training table for the flight -> hotel bridge.

For each refit date, a flight model and a hotel model are trained on data up
to that date only, then forecast the following weeks. Each row of the table
is one (nationality, forecast origin, target day) with:

    residual   = actual hotel arrivals - hotel-only forecast        (target)
    sched_0/1  = expected P2P from the departure country (flight model, actual
                 schedule) minus the "normal" level, on day d / day d-1
    demand_0/1 = actual P2P minus the flight model's forecast, on day d / d-1
                 (known for past dates only)
    demand_f7  = demand surprise one week LATER (placebo: must not matter)

"Normal" P2P = the country's P2P in the same week last year x its recent
trend (last 28 days vs the same 28 days a year earlier). It describes what a
model that only knows history would expect, like the hotel model.
"""
import numpy as np
import pandas as pd

from flight_src.reporting import fit_flight_model
from flight_src.train_validation_utils import score as score_flights
from flight_src.utils import to_hotel_nationality
from hotel_src.model import HotelGBM
from hotel_src.rows import HotelRowBuilder


def country_daily_p2p(flight_grid):
    """Daily P2P per departure country (all routes), every calendar day."""
    op = flight_grid[flight_grid["operational"] == 1]
    cd = op.pivot_table(index="Date", columns="Departure Country Name", values="Total P2P", aggfunc="sum")
    full = pd.date_range(flight_grid["Date"].min(), flight_grid["Date"].max(), freq="D")
    return cd.reindex(full).fillna(0.0)


def nationality_country_map(cd):
    return {to_hotel_nationality(c): c for c in cd.columns}


def normal_p2p(cd, keys):
    """keys: DataFrame with origin, date, country. Returns normal P2P per row."""
    ly = cd.rolling(7).mean().shift(361)              # mean of days d-367 .. d-361
    s28 = cd.rolling(28).sum().shift(1)               # the 28 days before each date
    trend = (s28 / s28.shift(364)).clip(0.7, 1.4)
    ly_s = ly.stack().rename("ly")
    tr_s = trend.stack().rename("trend")
    ly_s.index.names = ["date", "country"]
    tr_s.index.names = ["origin", "country"]
    k = keys.merge(ly_s.reset_index(), on=["date", "country"], how="left")
    k = k.merge(tr_s.reset_index(), on=["origin", "country"], how="left")
    return (k["ly"].fillna(0.0) * k["trend"].fillna(1.0)).to_numpy()


def flight_signals(flight_bundle, origins, horizon, end, cd):
    """Country x day flight signals for every origin (every calendar day of
    the horizon, so days without flights count as zero P2P)."""
    model, processor, builder, data = flight_bundle
    rows = builder.build(data, processor, origins.min(), origins.max(), stride=1, max_target_date=end)
    rows = rows[rows["origin"].isin(origins)]
    s = score_flights(model, rows)
    agg = (s.groupby(["origin", "date", "Departure Country Name"])
           .agg(p2p_hat=("p2p_hat", "sum"), p2p_act=("p2p", "sum"))
           .rename_axis(["origin", "date", "country"]).reset_index())

    keys = pd.MultiIndex.from_product([origins, range(horizon), cd.columns],
                                      names=["origin", "h", "country"]).to_frame(index=False)
    keys["date"] = keys["origin"] + pd.to_timedelta(keys["h"], unit="D")
    keys = keys[keys["date"] <= end].drop(columns="h")
    sig = keys.merge(agg, on=["origin", "date", "country"], how="left").fillna({"p2p_hat": 0.0, "p2p_act": 0.0})
    sig["p2p_normal"] = normal_p2p(cd, sig[["origin", "date", "country"]])
    sig["sched"] = sig["p2p_hat"] - sig["p2p_normal"]
    sig["demand"] = sig["p2p_act"] - sig["p2p_hat"]
    return sig


def hotel_forecasts(hotel_grid, refit, origins, horizon, end, calendar=None):
    builder = HotelRowBuilder(horizon=horizon, calendar=calendar).fit_codes(hotel_grid[hotel_grid["date"] <= refit])
    train = builder.build(hotel_grid, hotel_grid["date"].min(), refit, stride=7, max_target_date=refit)
    model = HotelGBM(builder.feature_names()).fit(train)
    rows = builder.build(hotel_grid, origins.min(), origins.max(), stride=1,
                         max_target_date=end, complete_windows=True)
    rows = rows[rows["origin"].isin(origins)]
    return pd.concat([rows, model.predict(rows)], axis=1)


def attach_signals(hot, sig):
    """Join the departure-country signals to each nationality row:
    same day (_0), previous day (_1) and one week later (placebo)."""
    base = sig[["origin", "date", "country", "sched", "demand", "p2p_hat", "p2p_normal"]]
    out = hot.merge(base.rename(columns={"sched": "sched_0", "demand": "demand_0"}),
                    on=["origin", "date", "country"], how="left")
    lag = base[["origin", "date", "country", "sched", "demand"]].assign(date=base["date"] + pd.Timedelta(days=1))
    out = out.merge(lag.rename(columns={"sched": "sched_1", "demand": "demand_1"}),
                    on=["origin", "date", "country"], how="left")
    fut = base[["origin", "date", "country", "demand"]].assign(date=base["date"] - pd.Timedelta(days=7))
    out = out.merge(fut.rename(columns={"demand": "demand_f7"}), on=["origin", "date", "country"], how="left")
    cols = ["sched_0", "sched_1", "demand_0", "demand_1", "demand_f7", "p2p_hat", "p2p_normal"]
    out[cols] = out[cols].fillna(0.0)
    out["residual"] = out["arrivals"] - out["arrivals_hat"]
    return out


def build_bridge_table(flight_grid, hotel_grid, refits, end, horizon=30,
                       calendar=None, flight_kwargs=None, verbose=True):
    """
    refits: training cutoffs; each one forecasts weekly origins until the next.
    end:    last date with both flight and hotel data.
    """
    end = pd.Timestamp(end)
    cd = country_daily_p2p(flight_grid)
    nat2country = nationality_country_map(cd)
    parts = []
    for i, refit in enumerate(refits):
        refit = pd.Timestamp(refit)
        stop = pd.Timestamp(refits[i + 1]) if i + 1 < len(refits) else end
        last_origin = min(stop, end - pd.Timedelta(days=horizon - 1))
        origins = pd.date_range(refit + pd.Timedelta(days=1), last_origin, freq="7D")
        if len(origins) == 0:
            continue
        flight = fit_flight_model(flight_grid, refit, horizon, calendar=calendar, **(flight_kwargs or {}))
        sig = flight_signals(flight, origins, horizon, end, cd)
        hot = hotel_forecasts(hotel_grid, refit, origins, horizon, end, calendar)
        hot["country"] = hot["series"].map(nat2country)
        parts.append(attach_signals(hot, sig).assign(refit=refit))
        if verbose:
            print(f"refit {refit.date()}: {len(origins)} weekly origins, {len(parts[-1]):,} rows")
    return pd.concat(parts, ignore_index=True)
