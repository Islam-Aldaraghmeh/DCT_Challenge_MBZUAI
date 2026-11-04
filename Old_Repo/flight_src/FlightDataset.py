"""
Turns the processed daily route grid into a flat table for tree models.

One row = (route, forecast origin o, target day d) on which the route
operates according to the schedule. The horizon is h = d - o.

Leakage rule: every HISTORY feature uses only days strictly before o.
SCHEDULE and CALENDAR features describe day d itself; the schedule is
assumed known at forecast time (planner's schedule).
"""
import numpy as np
import pandas as pd

from Old_Repo.flight_src.utils import Calendar, ROUTE_COLS


class FlightRowBuilder:

    SCHEDULE_FEATURES = [
        "seats",            # scheduled seats on day d
        "seat_rel",         # seats_d / avg seats per operating day, 28d before o
        "ops_week",         # operating days in [d-3, d+3] (schedule density)
        "business_share",   # business seats / seats on day d
        "first_share",
    ]

    HISTORY_FEATURES = [
        "r_last",           # P2P/seat on the last operating day before o
        "days_since_op",    # days between that day and o
        "r7", "r28", "r91", # P2P/seat over the last 7 / 28 / 91 days before o
        "lf28",             # load factor over the last 28 days
        "share28",          # P2P share of passengers over the last 28 days
        "ops28",            # share of the last 28 days the route operated
        "wd8",              # same weekday as d, last 8 occurrences before o
        "yoy364",           # P2P/seat in the week around d - 364 (same weekday)
        "yoy354",           # ... around d - 354 (lunar year: aligns Eid/Ramadan)
        "yoy_trend",        # r28 / the same 28 days one year earlier
        "route_age",        # days since the route's first operation (cap 365)
        "naive_ratio",      # avg(wd8, yoy364 x trend): a strong naive forecast
    ]

    MIN_HISTORY_DAYS = 120   # origins this close to the grid start are skipped:
                             # their history is truncated, not genuinely empty
    MAX_HORIZON = 350        # yoy354 must stay strictly before the origin

    def __init__(self, horizon=30, calendar=None):
        if horizon > self.MAX_HORIZON:
            raise ValueError(f"horizon must be <= {self.MAX_HORIZON}")
        self.horizon = horizon
        self.calendar = calendar or Calendar()
        self.static_features = []

    # ---------------------------------------------------------------
    # Feature list
    # ---------------------------------------------------------------

    def feature_names(self, processor):
        return (
            processor.static_features
            + self.SCHEDULE_FEATURES
            + self.calendar.feature_names
            + ["h"]
            + self.HISTORY_FEATURES
        )

    # ---------------------------------------------------------------
    # Row construction
    # ---------------------------------------------------------------

    def build(
        self,
        df,
        processor,
        origin_start,
        origin_end,
        stride=1,
        max_target_date=None,
        complete_windows=False,
        routes=None,
    ):
        """
        df:               output of FlightDataProcessor.transform (daily grid)
        origin_start/end: range of forecast origins (inclusive)
        stride:           days between consecutive origins
        max_target_date:  drop rows whose target day is after this date
                          (use the training cutoff when building training rows;
                          windows need NOT be complete)
        complete_windows: only origins whose whole horizon fits in the data
                          and before max_target_date
        routes:           optional list of route_id strings to restrict to
        """
        origin_start = pd.Timestamp(origin_start)
        origin_end = pd.Timestamp(origin_end)
        max_target = pd.Timestamp(max_target_date) if max_target_date is not None else None

        static_cols = processor.static_features
        parts = []

        for route_id, r in df.groupby("route_id", sort=False):
            if routes is not None and route_id not in routes:
                continue
            rows = self._build_route(
                r, static_cols, origin_start, origin_end, stride,
                max_target, complete_windows,
            )
            if rows is not None:
                parts.append(rows)

        if not parts:
            return pd.DataFrame()
        rows = pd.concat(parts, ignore_index=True)

        # 32-bit floats halve memory (long horizons create millions of rows);
        # the precision loss is far below anything the model can resolve
        float_cols = rows.select_dtypes("float64").columns
        rows[float_cols] = rows[float_cols].astype(np.float32)
        return rows

    def _build_route(self, r, static_cols, origin_start, origin_end, stride,
                     max_target, complete_windows):
        H = self.horizon
        dates = pd.DatetimeIndex(r["Date"].values)
        n = len(dates)

        op = r["operational"].to_numpy() == 1
        s = np.where(op, r["Total Seats"].to_numpy(float), 0.0)
        p = np.where(op, r["Total P2P"].to_numpy(float), 0.0)
        x = np.where(op, r["pax"].to_numpy(float), 0.0)

        # cumulative sums -> any window total in O(1); index i = sum of [0, i)
        cs, cp, cx = (np.r_[0.0, np.cumsum(v)] for v in (s, p, x))
        cop = np.r_[0, np.cumsum(op)]

        # stride-7 cumulative sums for same-weekday windows
        s7, p7 = s.copy(), p.copy()
        for i in range(7, n):
            s7[i] += s7[i - 7]
            p7[i] += p7[i - 7]

        # most recent operating day strictly before each index
        prev_op = np.full(n + 1, -1)
        last = -1
        for i in range(n):
            prev_op[i] = last
            if op[i]:
                last = i
        prev_op[n] = last

        first_op = int(np.argmax(op)) if op.any() else n

        # ---- origins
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
        T0, D = T0[keep], D[keep]
        keep = op[D] & (s[D] > 0)
        if max_target is not None:
            keep &= dates[D] <= max_target
        T0, D = T0[keep], D[keep]
        if len(D) == 0:
            return None
        Hh = D - T0

        # ---- window helpers: totals over days [lo, hi)
        def tot(c, lo, hi):
            return c[np.clip(hi, 0, n)] - c[np.clip(lo, 0, n)]

        def ratio(num_c, den_c, lo, hi, full_only=True):
            den = tot(den_c, lo, hi)
            out = tot(num_c, lo, hi) / np.where(den > 0, den, 1.0)
            bad = den <= 0
            if full_only:
                bad |= lo < 0
            return np.where(bad, np.nan, out)

        r7 = ratio(cp, cs, T0 - 7, T0)
        r28 = ratio(cp, cs, T0 - 28, T0)
        r91 = ratio(cp, cs, T0 - 91, T0, full_only=False)
        lf28 = ratio(cx, cs, T0 - 28, T0)
        share28 = ratio(cp, cx, T0 - 28, T0)
        ops28 = tot(cop, T0 - 28, T0) / 28.0

        # same weekday as d, 8 occurrences strictly before the origin
        e = D - 7 * (Hh // 7 + 1)
        lo = e - 56
        s8 = np.where(e >= 0, s7[np.clip(e, 0, n - 1)], 0) - np.where(lo >= 0, s7[np.clip(lo, 0, n - 1)], 0)
        p8 = np.where(e >= 0, p7[np.clip(e, 0, n - 1)], 0) - np.where(lo >= 0, p7[np.clip(lo, 0, n - 1)], 0)
        wd8 = np.where(s8 > 0, p8 / np.where(s8 > 0, s8, 1), np.nan)

        yoy364 = ratio(cp, cs, D - 367, D - 360)
        yoy354 = ratio(cp, cs, D - 357, D - 350)
        ly28 = ratio(cp, cs, T0 - 28 - 364, T0 - 364)
        yoy_trend = r28 / ly28

        # Diagnostics, NOT model features (adding share / LF history as features
        # was tested and did not improve the backtest). share_trend feeds the
        # low-confidence flag in train_validation_utils.confidence_flags.
        share_yoy364 = ratio(cp, cx, D - 367, D - 360)
        share_trend = share28 / ratio(cp, cx, T0 - 28 - 364, T0 - 364)

        prev = prev_op[T0]
        has_prev = prev >= 0
        r_last = np.where(has_prev, p[np.clip(prev, 0, n - 1)] / np.maximum(s[np.clip(prev, 0, n - 1)], 1), np.nan)
        days_since_op = np.where(has_prev, T0 - prev, np.nan)
        route_age = np.where(first_op < T0, np.minimum(T0 - first_op, 365), np.nan)

        n28 = tot(cop, T0 - 28, T0)
        seats28 = tot(cs, T0 - 28, T0) / np.maximum(n28, 1)
        seat_rel = np.where(n28 > 0, s[D] / np.maximum(seats28, 1), np.nan)
        ops_week = tot(cop, D - 3, D + 4)

        trend = np.clip(np.nan_to_num(yoy_trend, nan=1.0), 0.7, 1.4)
        yoy_adj = yoy364 * trend
        naive = 0.5 * (wd8 + np.where(np.isnan(yoy_adj), wd8, yoy_adj))
        naive = np.where(np.isnan(naive), r28, naive)
        naive = np.where(np.isnan(naive), r91, naive)

        target_dates = dates[D]
        out = pd.DataFrame({
            "route_id": r["route_id"].iloc[0],
            **{c: r[c].iloc[0] for c in ROUTE_COLS},
            "airline_type": r["airline_type"].iloc[0],
            "origin": dates[T0],
            "date": target_dates,
            "h": Hh,
            "seats": s[D],
            "seat_rel": seat_rel,
            "ops_week": ops_week,
            "business_share": r["business_share"].to_numpy()[D],
            "first_share": r["first_share"].to_numpy()[D],
            "r_last": r_last,
            "days_since_op": days_since_op,
            "r7": r7, "r28": r28, "r91": r91,
            "lf28": lf28, "share28": share28, "ops28": ops28,
            "wd8": wd8,
            "yoy364": yoy364, "yoy354": yoy354, "yoy_trend": yoy_trend,
            "share_yoy364": share_yoy364,     # diagnostic
            "share_trend": share_trend,       # diagnostic (confidence flag)
            "route_age": route_age,
            "naive_ratio": naive,
            # targets / bookkeeping
            "p2p": p[D],
            "pax": x[D],
            "lf_target": x[D] / s[D],
            "share_target": np.where(x[D] > 0, p[D] / np.maximum(x[D], 1e-9), np.nan),
            "ratio_target": p[D] / s[D],
            "is_cold_start": 0,
        })

        for col in static_cols:
            out[col] = r[col].iloc[0]

        country = r["Departure Country Name"].iloc[0]
        for k, v in self.calendar.features(target_dates, country=country).items():
            out[k] = v

        return out

    # ---------------------------------------------------------------
    # Cold-start augmentation
    # ---------------------------------------------------------------

    def add_cold_start_rows(self, rows, frac=0.15, seed=0,
                            city_mask_frac=0.5, country_mask_frac=0.25):
        """
        Duplicate a random fraction of TRAINING rows with all history
        features and the route code removed, so the model learns a
        "brand-new route" mode that relies on the route description and
        schedule alone. Some copies also hide the city (new city for this
        airline) and the country (new market).
        """
        rng = np.random.default_rng(seed)
        cold = rows.sample(frac=frac, random_state=seed).copy()

        # blank with each column's own dtype (avoids pandas all-NA concat warnings)
        blank = self.HISTORY_FEATURES + ["seat_rel"] + (
            ["route_id_code"] if "route_id_code" in cold else [])
        for col in blank:
            cold[col] = pd.Series(np.nan, index=cold.index, dtype=rows[col].dtype)

        hide_city = rng.random(len(cold)) < city_mask_frac
        if "Departure City_code" in cold:
            cold.loc[hide_city, "Departure City_code"] = np.nan
        hide_country = hide_city & (rng.random(len(cold)) < country_mask_frac / city_mask_frac)
        if "Departure Country Name_code" in cold:
            cold.loc[hide_country, "Departure Country Name_code"] = np.nan

        cold["is_cold_start"] = 1
        return pd.concat([rows, cold], ignore_index=True)
