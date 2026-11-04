"""
Flat training rows for the hotel models, same design as the flight model.

One row = (series, forecast origin o, target day d), horizon h = d - o.
HISTORY features use only days strictly before o; CALENDAR features
describe day d. Every day of the horizon gets a row (hotels have no
"non-operating" days), which the guest rollout needs.
"""
import numpy as np
import pandas as pd

from Old_Repo.flight_src.utils import Calendar


class HotelRowBuilder:

    HISTORY_FEATURES = [
        "a7", "a28", "a91",       # mean daily arrivals over the last 7 / 28 / 91 days
        "a_wd8",                  # arrivals on the same weekday as d, last 8 occurrences
        "a_yoy364", "a_yoy354",   # arrivals in the week around d-364 (weekday) / d-354 (lunar)
        "a_trend",                # a28 / the same 28 days one year earlier
        "a_naive",                # avg(a_wd8, a_yoy364 x trend): strong naive forecast
        "s28", "s_yoy364",        # same-day guests: last 28 days, same week last year
        "r7", "r28",              # departure rate (departures / overnight) over 7 / 28 days
        "r_wd8",                  # departure rate on the same weekday, last 8 occurrences
        "r_yoy364",               # departure rate in the week around d-364
        "g_last",                 # guests in house on the day before the origin
    ]
    MIN_HISTORY_DAYS = 120
    MAX_HORIZON = 350

    def __init__(self, horizon=30, calendar=None):
        if horizon > self.MAX_HORIZON:
            raise ValueError(f"horizon must be <= {self.MAX_HORIZON}")
        self.horizon = horizon
        self.calendar = calendar or Calendar()
        self.codes = {}

    def fit_codes(self, grid):
        self.codes = {s: i for i, s in enumerate(sorted(grid["series"].unique()))}
        return self

    def feature_names(self):
        return ["series_code"] + self.calendar.feature_names + ["h"] + self.HISTORY_FEATURES

    # ---------------------------------------------------------------

    def build(self, grid, origin_start, origin_end, stride=1,
              max_target_date=None, complete_windows=False):
        origin_start, origin_end = pd.Timestamp(origin_start), pd.Timestamp(origin_end)
        max_target = pd.Timestamp(max_target_date) if max_target_date is not None else None
        parts = [
            self._build_series(name, r, origin_start, origin_end, stride, max_target, complete_windows)
            for name, r in grid.groupby("series", sort=False)
        ]
        parts = [p for p in parts if p is not None]
        if not parts:
            return pd.DataFrame()
        rows = pd.concat(parts, ignore_index=True)
        f64 = rows.select_dtypes("float64").columns
        rows[f64] = rows[f64].astype(np.float32)
        return rows

    def _build_series(self, name, r, origin_start, origin_end, stride, max_target, complete_windows):
        H = self.horizon
        dates = pd.DatetimeIndex(r["date"].values)
        n = len(dates)

        A = np.nan_to_num(r["arrivals"].to_numpy(float))
        S = np.nan_to_num(r["same_day"].to_numpy(float))
        G = r["guests"].to_numpy(float)
        ON = r["overnight"].to_numpy(float)
        DEP = r["departures"].to_numpy(float)
        ok = np.isfinite(ON) & np.isfinite(DEP) & (ON > 0)
        ONv, DEPv = np.where(ok, ON, 0.0), np.where(ok, DEP, 0.0)

        cA, cS, cON, cDEP = (np.r_[0.0, np.cumsum(v)] for v in (A, S, ONv, DEPv))
        A7, ON7, DEP7 = A.copy(), ONv.copy(), DEPv.copy()
        for i in range(7, n):
            A7[i] += A7[i - 7]; ON7[i] += ON7[i - 7]; DEP7[i] += DEP7[i - 7]

        o_lo = max(np.searchsorted(dates, origin_start), self.MIN_HISTORY_DAYS)
        o_hi = np.searchsorted(dates, origin_end, side="right")
        if complete_windows:
            last_ok = n - H
            if max_target is not None:
                last_ok = min(last_ok, np.searchsorted(dates, max_target, side="right") - H)
            o_hi = min(o_hi, last_ok + 1)
        t0 = np.arange(o_lo, o_hi, stride)
        if len(t0) == 0:
            return None

        T0 = np.repeat(t0, H)
        D = T0 + np.tile(np.arange(H), len(t0))
        keep = D < n
        if max_target is not None:
            keep &= dates[np.minimum(D, n - 1)] <= max_target
        T0, D = T0[keep], D[keep]
        if len(D) == 0:
            return None
        Hh = D - T0

        def tot(c, lo, hi):
            return c[np.clip(hi, 0, n)] - c[np.clip(lo, 0, n)]

        def mean(c, lo, hi):
            return np.where(lo >= 0, tot(c, lo, hi) / (hi - lo), np.nan)

        def rate(lo, hi):
            den = tot(cON, lo, hi)
            return np.where((lo >= 0) & (den > 0), tot(cDEP, lo, hi) / np.where(den > 0, den, 1), np.nan)

        e = D - 7 * (Hh // 7 + 1)                 # last same-weekday day before the origin
        lo = e - 56
        valid = lo >= 0
        ei, li = np.clip(e, 0, n - 1), np.clip(lo, 0, n - 1)
        a_wd8 = np.where(valid, (A7[ei] - A7[li]) / 8.0, np.nan)
        on8 = ON7[ei] - ON7[li]
        r_wd8 = np.where(valid & (on8 > 0), (DEP7[ei] - DEP7[li]) / np.where(on8 > 0, on8, 1), np.nan)

        a28 = mean(cA, T0 - 28, T0)
        a_yoy364 = mean(cA, D - 367, D - 360)
        a_trend = a28 / mean(cA, T0 - 28 - 364, T0 - 364)
        trend = np.clip(np.nan_to_num(a_trend, nan=1.0, posinf=1.0), 0.7, 1.4)
        a_naive = 0.5 * (a_wd8 + np.where(np.isnan(a_yoy364), a_wd8, a_yoy364 * trend))

        out = pd.DataFrame({
            "series": name,
            "series_code": float(self.codes.get(name, np.nan)),
            "origin": dates[T0], "date": dates[D], "h": Hh,
            "a7": mean(cA, T0 - 7, T0), "a28": a28, "a91": mean(cA, T0 - 91, T0),
            "a_wd8": a_wd8, "a_yoy364": a_yoy364, "a_yoy354": mean(cA, D - 357, D - 350),
            "a_trend": a_trend, "a_naive": a_naive,
            "s28": mean(cS, T0 - 28, T0), "s_yoy364": mean(cS, D - 367, D - 360),
            "r7": rate(T0 - 7, T0), "r28": rate(T0 - 28, T0), "r_wd8": r_wd8,
            "r_yoy364": rate(D - 367, D - 360),
            "g_last": G[T0 - 1],
            # rollout state at the origin
            "g0": G[T0 - 1], "s0": S[T0 - 1],
            # targets / truth
            "arrivals": r["arrivals"].to_numpy(float)[D],
            "same_day": r["same_day"].to_numpy(float)[D],
            "dep_rate": r["dep_rate"].to_numpy(float)[D],
            "guests": G[D], "departures": DEP[D], "overnight": ON[D],
        })
        for k, v in self.calendar.features(dates[D], country=name).items():
            out[k] = v
        return out
