"""
Flight -> hotel bridge for FORECASTING, at planner level: region x period.

1. The hotel model forecasts nationality x day as usual. Its outputs are rolled
   up to (forecast start, region, period): arrivals A_hat and guest nights
   N_hat (sum of guests in house over the period's days).
2. The bridge predicts one number per region and period:
       correction = log(actual arrivals / hotel-model forecast)
   Arrivals and guest nights are scaled by exp(correction) (length of stay
   is stable by region); the market mix follows from the corrected arrivals.
3. Its input is the SEAT SIGNAL - scheduled capacity change beyond the trend
   the hotel model already extrapolates:
       seat signal = log(seats in period / same period a year earlier)
                   - log(seats in the 91 days before the forecast start /
                         the same 91 days a year earlier)
   Published schedules make this known months ahead. The same signal built
   from realized P2P passengers is a ceiling check (not known in advance).

period = "M" (calendar months, default) or "W" (weeks, Monday-Sunday).
"""
import numpy as np
import pandas as pd

from flight_src.utils import wape
from hotel_src.data import extend_grid
from hotel_src.evaluate import score
from hotel_src.model import HotelGBM
from hotel_src.rows import HotelRowBuilder

REGION = {
    **{n: "Gulf" for n in ["SAUDI ARABIA", "KUWAIT", "QATAR", "OMAN", "BAHRAIN"]},
    **{n: "South Asia" for n in ["INDIA", "PAKISTAN"]},
    **{n: "Middle East & Africa" for n in ["EGYPT", "JORDAN", "LEBANON", "MOROCCO", "ISRAEL", "SOUTH AFRICA"]},
    **{n: "Russia & CIS" for n in ["RUSSIAN FEDERATION", "KAZAKHSTAN", "UZBEKISTAN", "AZERBAIJAN", "ARMENIA"]},
    **{n: "East Asia & Pacific" for n in ["CHINA", "JAPAN", "SOUTH KOREA", "PHILIPPINES", "AUSTRALIA"]},
    **{n: "Americas" for n in ["UNITED STATES OF AMERICA", "CANADA", "BRAZIL", "MEXICO"]},
    **{n: "Western Europe" for n in ["UNITED KINGDOM", "IRELAND", "FRANCE", "GERMANY", "NETHERLANDS", "BELGIUM",
                                     "SWITZERLAND", "AUSTRIA", "ITALY", "SPAIN", "DENMARK", "SWEDEN", "NORWAY", "FINLAND"]},
    **{n: "Eastern Europe & Turkey" for n in ["POLAND", "CZECHIA", "ROMANIA", "TURKEY"]},
}


def region_of(name):
    """Hotel nationality or flight departure country -> region (None if unknown)."""
    return REGION.get(str(name).upper())


# =====================================================================
# Periods
# =====================================================================

def period_start(dates, freq="M"):
    dates = pd.DatetimeIndex(dates)
    if freq == "M":
        return dates.to_period("M").start_time
    if freq == "W":
        return dates.to_period("W-SUN").start_time
    raise ValueError("freq must be 'M' or 'W'")


def period_days(starts, freq="M"):
    starts = pd.DatetimeIndex(starts)
    return starts.days_in_month.to_numpy() if freq == "M" else np.full(len(starts), 7)


def periods_back_one_year(freq):
    return 12 if freq == "M" else 52


# =====================================================================
# 1. Hotel forecasts rolled up to region x period (out of sample)
# =====================================================================

def hotel_period_table(hotel_grid, refits, end, horizon_days=213, freq="M", origin_freq="MS",
                       calendar=None, train_stride=14, verbose=True):
    """
    At each refit date the hotel model is trained on data up to that date and
    forecasts `horizon_days` from every origin (month starts by default)
    until the next refit. Only periods fully inside the forecast window and
    before `end` are kept. One row per (origin, region, period).
    """
    end = pd.Timestamp(end)
    out = []
    for i, refit in enumerate(refits):
        refit = pd.Timestamp(refit)
        stop = pd.Timestamp(refits[i + 1]) if i + 1 < len(refits) else end
        origins = pd.date_range(refit + pd.Timedelta(days=1), min(stop, end), freq=origin_freq)
        builder = HotelRowBuilder(horizon=horizon_days, calendar=calendar).fit_codes(hotel_grid[hotel_grid["date"] <= refit])
        model = HotelGBM(builder.feature_names()).fit(
            builder.build(hotel_grid, hotel_grid["date"].min(), refit, stride=train_stride, max_target_date=refit))
        for o in origins:
            rows = builder.build(hotel_grid, o, o, stride=1, max_target_date=end)
            if rows.empty:
                continue
            out.append(rollup(score(model, rows), o, freq).assign(refit=refit))
        if verbose:
            print(f"refit {refit.date()}: {len(origins)} forecast starts")
    return pd.concat(out, ignore_index=True)


def rollup(scored, origin, freq="M"):
    """nationality x day (actual and forecast) -> region x period, complete periods only."""
    s = scored.assign(region=scored["series"].map(region_of), period=period_start(scored["date"], freq))
    s = s[s["region"].notna() & (s["period"] >= origin)]
    agg = s.groupby(["region", "period"]).agg(
        A_hat=("arrivals_hat", "sum"), A=("arrivals", "sum"),
        N_hat=("guests_hat", "sum"), N=("guests", "sum"), days=("date", "nunique")).reset_index()
    agg = agg[agg["days"] == period_days(agg["period"], freq)].drop(columns="days")
    agg["origin"] = origin
    first = period_start([origin], freq)[0]
    step = (agg["period"].dt.to_period("M") - first.to_period("M")).apply(lambda x: x.n) if freq == "M" \
        else ((agg["period"] - first).dt.days // 7)
    agg["ahead"] = step.astype(int)
    return agg


# =====================================================================
# 2. Flight signals (seats: known ahead; P2P: ceiling)
# =====================================================================

def daily_region(flight_grid, column):
    op = flight_grid[flight_grid["operational"] == 1]
    reg = op["Departure Country Name"].map(region_of)
    d = op.assign(region=reg).dropna(subset=["region"])
    full = pd.date_range(flight_grid["Date"].min(), flight_grid["Date"].max(), freq="D")
    return d.pivot_table(index="Date", columns="region", values=column, aggfunc="sum").reindex(full).fillna(0.0)


def add_flight_signals(table, flight_grid, freq="M", recent_days=91):
    """Adds seat_signal and p2p_signal to a region x period table."""
    t = table.copy()
    for column, name in (("Total Seats", "seat_signal"), ("Total P2P", "p2p_signal")):
        daily = daily_region(flight_grid, column)
        per = daily.groupby(period_start(daily.index, freq)).sum()
        full_days = pd.Series(period_days(per.index, freq), index=per.index)
        counted = daily.groupby(period_start(daily.index, freq)).size()
        per = per[counted.reindex(per.index) == full_days]                  # complete periods only
        idx = pd.date_range(per.index.min(), per.index.max(), freq="MS" if freq == "M" else "W-MON")
        per = per.reindex(idx)
        growth = np.log(per / per.shift(periods_back_one_year(freq)))
        recent = daily.rolling(recent_days).sum().shift(1)
        rgrowth = np.log(recent / recent.shift(364))
        g = growth.stack().rename("g").rename_axis(["period", "region"]).reset_index()
        r = rgrowth.stack().rename("r").rename_axis(["origin", "region"]).reset_index()
        x = t[["origin", "period", "region"]].merge(g, on=["period", "region"], how="left") \
                                             .merge(r, on=["origin", "region"], how="left")
        sig = (x["g"] - x["r"]).replace([np.inf, -np.inf], np.nan)
        t[name] = sig.fillna(0.0).clip(-1, 1).to_numpy()
    t["log_ratio"] = np.log(t["A"] / t["A_hat"]).replace([np.inf, -np.inf], np.nan)
    return t


# =====================================================================
# 3. The bridge: correction = elasticity_region x signal
# =====================================================================

class PeriodBridge:
    """
    One elasticity per region, shrunk toward a shared elasticity (few
    periods per region). Weighted by forecast arrivals, so large markets count
    more. Elasticities are kept >= 0 (more seats than trend never lowers
    arrivals).
    """

    def __init__(self, signal="seat_signal", shrink=1.0):
        self.signal, self.shrink = signal, shrink

    def fit(self, t):
        t = t.dropna(subset=["log_ratio"])
        x, y, w = t[self.signal].to_numpy(), t["log_ratio"].to_numpy(), t["A_hat"].to_numpy()
        self.shared_ = max(float((w * x * y).sum() / max((w * x * x).sum(), 1e-12)), 0.0)
        sxx = t.assign(v=w * x * x).groupby("region")["v"].sum()
        lam = self.shrink * sxx.mean()
        self.elasticity_ = {}
        for r, g in t.groupby("region"):
            xr, yr, wr = g[self.signal].to_numpy(), g["log_ratio"].to_numpy(), g["A_hat"].to_numpy()
            u = (wr * xr * (yr - self.shared_ * xr)).sum() / ((wr * xr * xr).sum() + lam)
            self.elasticity_[r] = max(self.shared_ + u, 0.0)
        return self

    def predict(self, t):
        e = t["region"].map(self.elasticity_).fillna(self.shared_).to_numpy()
        return e * t[self.signal].to_numpy()

    def elasticities(self):
        return pd.Series(self.elasticity_, name="elasticity").sort_values(ascending=False)


def corrected(t, correction):
    f = np.exp(correction)
    return t.assign(A_corr=t["A_hat"] * f, N_corr=t["N_hat"] * f)


# =====================================================================
# 4. Planner-level evaluation
# =====================================================================

def period_metrics(t, a_col, n_col):
    """Region x period WAPE (arrivals, guest nights), total international
    WAPE, market-mix error (share of arrivals in the wrong region), bias."""
    out = {"arrivals WAPE (region x period)": wape(t[a_col], t["A"]),
           "guest nights WAPE (region x period)": wape(t[n_col], t["N"])}
    tot = t.groupby(["origin", "period"])[[a_col, "A"]].sum()
    out["total arrivals WAPE"] = wape(tot[a_col], tot["A"])
    sh = t.groupby(["origin", "period"])[[a_col, "A"]].transform("sum")
    mix = (0.5 * (t[a_col] / sh[a_col] - t["A"] / sh["A"]).abs()).groupby([t["origin"], t["period"]]).sum()
    out["market-mix error %"] = 100 * np.average(mix, weights=tot["A"].reindex(mix.index))
    out["bias %"] = 100 * (t[a_col].sum() - t["A"].sum()) / t["A"].sum()
    return out


def validate(table, cutoff, freq="M"):
    """Fit on forecasts whose start AND target period ended before `cutoff`;
    evaluate on forecasts made from `cutoff` on."""
    cutoff = pd.Timestamp(cutoff)
    period_end = table["period"] + pd.to_timedelta(period_days(table["period"], freq) - 1, unit="D")
    fit = table[(table["origin"] < cutoff) & (period_end < cutoff)]
    test = table[table["origin"] >= cutoff].copy()
    versions = {"hotel model only": np.zeros(len(test))}
    seats = PeriodBridge("seat_signal").fit(fit)
    versions["+ seat signal (known ahead)"] = seats.predict(test)
    regions = sorted(set(REGION.values()))
    rot = dict(zip(regions, np.roll(regions, 1)))                          # each region -> a different one
    plac_fit, plac_test = fit.copy(), test.copy()
    for d in (plac_fit, plac_test):                                         # another region's signal
        m = d.set_index(["origin", "period", "region"])["seat_signal"]
        d["seat_signal"] = [m.get((o, p, rot[r]), 0.0) for o, p, r in zip(d["origin"], d["period"], d["region"])]
    versions["placebo: another region's seats"] = PeriodBridge("seat_signal").fit(plac_fit).predict(plac_test)
    versions["ceiling: realized P2P (not known ahead)"] = PeriodBridge("p2p_signal").fit(fit).predict(test)
    rows, by_ahead = {}, {}
    for name, c in versions.items():
        tt = corrected(test, c)
        rows[name] = period_metrics(tt, "A_corr", "N_corr")
        by_ahead[name] = tt.groupby("ahead").apply(lambda g: wape(g["A_corr"], g["A"]), include_groups=False)
    return pd.DataFrame(rows).T, pd.DataFrame(by_ahead), seats


def bootstrap_elasticities(table, n_boot=200, seed=0, signal="seat_signal"):
    """Refit on resampled forecast starts; 10th-90th percentile per region."""
    rng = np.random.default_rng(seed)
    origins = table["origin"].unique()
    draws = []
    for _ in range(n_boot):
        pick = rng.choice(origins, len(origins))
        t = pd.concat([table[table["origin"] == o] for o in pick])
        draws.append(PeriodBridge(signal).fit(t).elasticity_)
    d = pd.DataFrame(draws)
    return pd.DataFrame({"low (p10)": d.quantile(0.1), "high (p90)": d.quantile(0.9)})


# =====================================================================
# 5. Planner forecast
# =====================================================================

def planner_forecast(hotel_grid, flight_grid, bridge, origin, horizon_days=213, freq="M",
                     calendar=None, train_stride=14):
    """
    Corrected region x period forecast from `origin` using the hotel model
    (trained up to the day before) and the published flight schedule.
    """
    origin = pd.Timestamp(origin)
    last = origin - pd.Timedelta(days=1)
    builder = HotelRowBuilder(horizon=horizon_days, calendar=calendar).fit_codes(hotel_grid[hotel_grid["date"] <= last])
    model = HotelGBM(builder.feature_names()).fit(
        builder.build(hotel_grid, hotel_grid["date"].min(), last, stride=train_stride, max_target_date=last))
    g = extend_grid(hotel_grid, origin + pd.Timedelta(days=horizon_days - 1))
    rows = builder.build(g, origin, origin, stride=1, complete_windows=True)
    t = add_flight_signals(rollup(score(model, rows), origin, freq), flight_grid, freq)
    t = corrected(t, bridge.predict(t) if bridge is not None else np.zeros(len(t)))     # bridge=None: hotel model only
    tot = t.groupby("period")["A_corr"].transform("sum")
    return t.assign(mix_corr=t["A_corr"] / tot, length_of_stay=t["N_corr"] / t["A_corr"])[
        ["period", "region", "ahead", "A_hat", "A_corr", "N_hat", "N_corr", "mix_corr", "length_of_stay", "seat_signal"]]
