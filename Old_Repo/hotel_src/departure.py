"""
Departure-rate model for the hotel TEST setting: daily arrivals and
same-day guests are KNOWN for every forecast day; guests are not.

Each day, per nationality:
    overnight(t)   = guests(t-1) - same_day(t-1)            (guests carried in)
    departures(t)  = overnight(t) x departure_rate(t)
    guests(t)      = overnight(t) - departures(t) + arrivals(t)

The model predicts departure_rate(t) from
  * who is in the house: overnight arrivals of the last 1..7, 8-14 and 15-28
    days as shares of overnight(t), and overnight(t) relative to recent
    arrivals (how many days of arrivals are still in house)
  * the calendar of day t
  * the nationality's same-weekday departure rate in the 8 weeks before the
    forecast start, and the days since the forecast start
It is trained on real states, weighted by overnight guests, with SQUARED
error: the model must predict the AVERAGE departure rate. With absolute error
it predicts the median rate; departure rates have a right tail (mass check-
outs after events), so the median runs low, departures are under-predicted
and guests drift upward over a long forecast (+2.6% bias, 12.8% vs 11.0%
WMAPE on the team's validation protocol).

It is run recursively: the guests it computes for day t are carried into
day t+1. Errors fade because departures are a fraction of guests in house.
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from Old_Repo.flight_src.utils import Calendar, wape

PARAMS = dict(max_iter=500, learning_rate=0.04, max_leaf_nodes=31,
              min_samples_leaf=100, l2_regularization=1.0)
MAX_DAYS = 245                       # longest forecast the model is trained for


class HotelArrays:
    """Daily arrays [date, nationality] from a hotel grid (load_hotel output,
    possibly with future rows where guests are unknown)."""

    def __init__(self, grid, calendar=None):
        g = grid.sort_values(["series", "date"])
        self.series = sorted(g["series"].unique())
        self.dates = pd.DatetimeIndex(sorted(g["date"].unique()))
        piv = lambda c: g.pivot(index="date", columns="series", values=c).reindex(index=self.dates, columns=self.series)
        self.arrivals = piv("arrivals").fillna(0).to_numpy(float)
        self.same_day = piv("same_day").fillna(0).to_numpy(float)
        self.guests = piv("guests").to_numpy(float)                       # NaN where unknown
        self.observed = (piv("observed").fillna(0).to_numpy() == 1)
        self.ov_arrivals = np.maximum(self.arrivals - self.same_day, 0)    # guests who stay the night
        prev = np.vstack([np.full((1, len(self.series)), np.nan), self.guests[:-1] - self.same_day[:-1]])
        self.overnight = prev
        self.departures = prev + self.arrivals - self.guests
        self.rate = np.where(prev > 0, self.departures / np.where(prev > 0, prev, 1), np.nan)
        cal = (calendar or Calendar()).features(self.dates)
        self.calendar = np.column_stack([cal[k] for k in sorted(cal)])
        self.calendar_names = sorted(cal)
        self.cum_ov = np.vstack([np.zeros((1, len(self.series))), np.cumsum(self.ov_arrivals, 0)])
        # same-weekday departure rate over the 8 weeks before each date
        dep = np.nan_to_num(np.where(self.observed, self.departures, 0))
        on = np.nan_to_num(np.where(self.observed & (prev > 0), prev, 0))
        dow = self.dates.dayofweek.to_numpy()
        self.weekday_rate = np.full((len(self.dates), len(self.series), 7), np.nan)
        for d in range(7):
            m = (dow == d)[:, None]
            num = pd.DataFrame(dep * m).rolling(56, min_periods=1).sum().shift(1).to_numpy()
            den = pd.DataFrame(on * m).rolling(56, min_periods=1).sum().shift(1).to_numpy()
            self.weekday_rate[:, :, d] = np.where(den > 0, num / np.where(den > 0, den, 1), np.nan)

    def row(self, date):
        return self.dates.get_loc(pd.Timestamp(date))

    def window_sum(self, t, a, b):
        """overnight arrivals over days t-b .. t-a (inclusive), per nationality; t: int array."""
        hi, lo = np.clip(t - a + 1, 0, None), np.clip(t - b, 0, None)
        return self.cum_ov[hi] - self.cum_ov[lo]


FEATURE_NAMES = None


def features(arr, t, origin, overnight, series_idx):
    """Feature matrix for days t (int array), forecast starts `origin` (int
    array), current overnight guests and nationality indices (same length)."""
    on = np.maximum(overnight, 1.0)
    cols = {"nationality": series_idx.astype(float),
            "log_overnight": np.log1p(np.maximum(overnight, 0)),
            "days_ahead": (t - origin).astype(float)}
    for k in range(1, 8):
        cols[f"arrived_{k}d_ago"] = arr.ov_arrivals[t - k, series_idx] / on
    cols["arrived_8_14d_ago"] = arr.window_sum(t, 8, 14)[np.arange(len(t)), series_idx] / on
    cols["arrived_15_28d_ago"] = arr.window_sum(t, 15, 28)[np.arange(len(t)), series_idx] / on
    recent = arr.window_sum(t, 1, 7)[np.arange(len(t)), series_idx] / 7
    cols["days_of_arrivals_in_house"] = overnight / np.maximum(recent, 1)
    cols["arrivals_today"] = arr.ov_arrivals[t, series_idx] / on
    cols["same_day_yesterday"] = arr.same_day[t - 1, series_idx] / on
    dow = arr.dates.dayofweek.to_numpy()[t]
    cols["weekday_rate_before_start"] = arr.weekday_rate[origin, series_idx, dow]
    for j, name in enumerate(arr.calendar_names):
        cols[name] = arr.calendar[t, j]
    global FEATURE_NAMES
    FEATURE_NAMES = list(cols)
    return np.column_stack(list(cols.values()))


class DepartureRateModel:

    def __init__(self, params=None, seed=0, loss="squared_error"):
        self.params = dict(PARAMS, **(params or {}))
        self.seed = seed
        self.loss = loss

    def fit(self, arr, train_end, start="2022-03-01", samples_per_day=2):
        """Real states up to train_end. Each training day gets random forecast
        starts 0..MAX_DAYS-1 days earlier (for the weekday anchor / days ahead)."""
        rng = np.random.default_rng(self.seed)
        lo, hi = arr.row(start), arr.row(train_end)
        t, s = np.nonzero(arr.observed[lo:hi + 1] & (np.nan_to_num(arr.overnight[lo:hi + 1]) > 0)
                          & np.isfinite(arr.rate[lo:hi + 1]))
        t = t + lo
        t, s = np.repeat(t, samples_per_day), np.repeat(s, samples_per_day)
        origin = np.maximum(t - rng.integers(0, MAX_DAYS, len(t)), 60)
        X = features(arr, t, origin, arr.overnight[t, s], s)
        y = np.clip(arr.rate[t, s], 0, 1)
        w = arr.overnight[t, s]
        self.names_ = list(FEATURE_NAMES)
        self.model_ = HistGradientBoostingRegressor(
            loss=self.loss, categorical_features=[0], random_state=self.seed, **self.params).fit(X, y, sample_weight=w)
        return self

    def predict(self, arr, t, origin, overnight, s):
        return np.clip(self.model_.predict(features(arr, t, origin, overnight, s)), 0, 1)

    def predict_X(self, X):
        return self.model_.predict(X)

    def rollout(self, arr, origins, end):
        """Guests forecast from each origin (int rows) to `end` (int row), using
        known arrivals / same-day and guests observed the day before each origin.
        Returns guests, departures, rates: [origins, days, nationalities] (NaN after end)."""
        origins = np.asarray(origins)
        S = len(arr.series)
        H = end - origins.min() + 1
        out = {k: np.full((len(origins), H, S), np.nan) for k in ("guests", "departures", "rate")}
        guests_prev = arr.guests[origins - 1].copy()
        same_prev = arr.same_day[origins - 1].copy()
        sidx = np.tile(np.arange(S), len(origins))
        for j in range(H):
            active = origins + j <= end
            if not active.any():
                break
            o = origins[active]; t = o + j
            on = np.maximum(guests_prev[active] - same_prev[active], 0)
            tt, oo = np.repeat(t, S), np.repeat(o, S)
            rate = self.predict(arr, tt, oo, on.ravel(), np.tile(np.arange(S), len(o))).reshape(len(o), S)
            dep = on * rate
            g = on - dep + arr.arrivals[t]
            out["guests"][active, j] = g; out["departures"][active, j] = dep; out["rate"][active, j] = rate
            guests_prev[active] = g; same_prev[active] = arr.same_day[t]
        return out


class EnsembleDepartureModel:
    """Average departure rate of several seeds (more stable)."""

    def __init__(self, seeds=(0, 1, 2), params=None, loss="squared_error"):
        self.models = [DepartureRateModel(params, s, loss) for s in seeds]

    def fit(self, arr, train_end, **kw):
        for m in self.models:
            m.fit(arr, train_end, **kw)
        self.names_ = self.models[0].names_
        return self

    def predict(self, arr, t, origin, overnight, s):
        return np.mean([m.predict(arr, t, origin, overnight, s) for m in self.models], axis=0)

    def predict_X(self, X):
        return np.mean([m.predict_X(X) for m in self.models], axis=0)

    rollout = DepartureRateModel.rollout


# =====================================================================
# Evaluation
# =====================================================================

GROUPS = [(1, 7), (8, 30), (31, 90), (91, 151), (152, 245)]


def clean_windows(arr, origins, end, history=28):
    """[origins, nationalities] True if no missing day from origin-history to end."""
    miss = np.vstack([np.zeros((1, len(arr.series))), np.cumsum(~arr.observed, 0)])
    return (miss[end + 1] - miss[np.asarray(origins) - history]) == 0


def evaluate(arr, origins, end, pred_guests, groups=GROUPS):
    """
    Metrics on the guests forecast (pred_guests: [origins, days, nationalities]):
      macro WMAPE by days-ahead group (average over nationalities, as in the
      team's results log), level error of the all-nationality total, mix error
      (share of guests assigned to the wrong nationality), bias, DOMESTIC.
    """
    origins = np.asarray(origins)
    H = pred_guests.shape[1]
    t = origins[:, None] + np.arange(H)[None, :]
    valid_t = t <= end
    true = np.where(valid_t[..., None], arr.guests[np.minimum(t, len(arr.dates) - 1)], np.nan)
    ok = clean_windows(arr, origins, end)[:, None, :] & valid_t[..., None] & np.isfinite(true) & np.isfinite(pred_guests)
    err = np.where(ok, np.abs(pred_guests - true), 0); act = np.where(ok, true, 0)
    res = {}
    used = []
    for a, b in groups:
        d = slice(a - 1, min(b, H))
        if a - 1 >= H or act[:, d].sum() == 0:
            continue
        num, den = err[:, d].sum((0, 1)), act[:, d].sum((0, 1))
        per = np.where(den > 0, 100 * num / np.where(den > 0, den, 1), np.nan)
        res[f"WMAPE {a}-{b} days"] = np.nanmean(per); used.append(f"WMAPE {a}-{b} days")
    res["average of groups"] = np.mean([res[k] for k in used if not k.startswith("WMAPE 152")]) if used else np.nan
    # level and mix, on (origin, day) cells where every nationality is scored
    full = ok.all(axis=2)
    P, T = np.where(ok, pred_guests, 0).sum(2), act.sum(2)
    res["total guests WMAPE"] = 100 * np.abs(P - T)[full].sum() / T[full].sum()
    ps = np.where(ok, pred_guests, 0) / np.maximum(P[..., None], 1e-9)
    ts = act / np.maximum(T[..., None], 1e-9)
    mix = 0.5 * np.abs(ps - ts).sum(2)
    res["mix error %"] = 100 * np.average(mix[full], weights=T[full])
    res["bias %"] = 100 * (np.where(ok, pred_guests, 0).sum() - act.sum()) / act.sum()
    if "DOMESTIC" in arr.series:
        k = arr.series.index("DOMESTIC")
        res["DOMESTIC WMAPE"] = 100 * err[..., k].sum() / act[..., k].sum()
    return res


def evaluate_single(arr, origin, end, pred_guests, groups=GROUPS, history=28):
    """
    The deliverable's setting: ONE forecast from row `origin` to row `end`, pred_guests [H, S] with
    index 0 = the origin day. Per nationality WMAPE on observed days, for nationalities with no gap in
    the `history` days before the origin; macro = their unweighted mean, by days-ahead group and over
    all days. Total guests = per day, the sum of forecasts vs the sum of actuals over every nationality
    observed that day; bias % over the window; DOMESTIC WMAPE; monthly bias of the total.
    """
    H = end - origin + 1
    pred = pred_guests[:H]
    t = origin + np.arange(H)
    true = arr.guests[t]
    clean = arr.observed[origin - history:origin].all(axis=0)
    ok_tot = arr.observed[t].astype(bool) & np.isfinite(pred)
    ok_nat = ok_tot & clean[None, :]
    err, act = np.where(ok_nat, np.abs(pred - true), 0), np.where(ok_nat, true, 0)
    res, used = {"nationalities scored": int(clean.sum()), "days": H}, []
    for a, b in groups:
        if a - 1 >= H:
            continue
        d = slice(a - 1, min(b, H))
        num, den = err[d].sum(0), act[d].sum(0)
        res[f"WMAPE {a}-{b}"] = float(np.nanmean(np.where(den > 0, 100 * num / np.where(den > 0, den, 1), np.nan)))
        used.append(f"WMAPE {a}-{b}")
    res["average of groups"] = float(np.mean([res[k] for k in used if not k.startswith("WMAPE 152")]))
    num, den = err.sum(0), act.sum(0)
    per_all = np.where(den > 0, 100 * num / np.where(den > 0, den, 1), np.nan)
    res["macro all days"] = float(np.nanmean(per_all))
    P, T = np.where(ok_tot, pred, 0).sum(1), np.where(ok_tot, true, 0).sum(1)
    res["total guests WMAPE"] = float(100 * np.abs(P - T).sum() / T.sum())
    res["bias %"] = float(100 * (P.sum() - T.sum()) / T.sum())
    res["DOMESTIC WMAPE"] = float(per_all[arr.series.index("DOMESTIC")])
    months = pd.Series(arr.dates[t]).dt.to_period("M")
    mon = pd.DataFrame({"P": P, "T": T}).groupby(months.to_numpy()).sum()
    return res, 100 * (mon["P"] / mon["T"] - 1)


def per_nationality(arr, origins, end, pred_guests):
    origins = np.asarray(origins)
    H = pred_guests.shape[1]
    t = origins[:, None] + np.arange(H)[None, :]
    valid_t = t <= end
    true = np.where(valid_t[..., None], arr.guests[np.minimum(t, len(arr.dates) - 1)], np.nan)
    ok = clean_windows(arr, origins, end)[:, None, :] & valid_t[..., None] & np.isfinite(true)
    err = np.where(ok, np.abs(pred_guests - true), 0).sum((0, 1)); act = np.where(ok, true, 0).sum((0, 1))
    bias = np.where(ok, pred_guests - true, 0).sum((0, 1))
    return pd.DataFrame({"guests per day": act / max(ok.any(2).sum(), 1), "WMAPE %": 100 * err / np.maximum(act, 1e-9),
                         "bias %": 100 * bias / np.maximum(act, 1e-9)}, index=arr.series).sort_values("guests per day", ascending=False)


def benchmark_rates(arr, train_end, start="2023-01-01"):
    """The team's benchmark: average real departure rate per nationality, month
    and weekday on training days (fallbacks: weekday, then overall)."""
    lo, hi = arr.row(start), arr.row(train_end)
    sl = slice(lo, hi + 1)
    ok = arr.observed[sl] & np.isfinite(arr.rate[sl])
    t, s = np.nonzero(ok)
    d = pd.DataFrame({"s": s, "m": arr.dates.month[t + lo], "w": arr.dates.dayofweek[t + lo], "r": arr.rate[t + lo, s]})
    mw = d.groupby(["s", "m", "w"]).r.mean(); wk = d.groupby(["s", "w"]).r.mean(); al = d.groupby("s").r.mean()

    class Bench:
        def predict(self, a, t, origin, overnight, s):
            key = pd.DataFrame({"s": s, "m": a.dates.month[t], "w": a.dates.dayofweek[t]})
            r = (key.merge(mw.rename("a").reset_index(), how="left", on=["s", "m", "w"])
                 .merge(wk.rename("b").reset_index(), how="left", on=["s", "w"])
                 .merge(al.rename("c").reset_index(), how="left", on="s"))
            return r["a"].fillna(r["b"]).fillna(r["c"]).to_numpy()
        rollout = DepartureRateModel.rollout
    return Bench()


# =====================================================================
# Test-period loading and submission
# =====================================================================

def load_test_file(path, series_name="DOMESTIC"):
    """Test file: Date, (Nationality), New Arrivals, Same-Day Guests; no Guests."""
    raw = pd.read_excel(path)
    if "Nationality" not in raw:
        raw["Nationality"] = series_name
    out = pd.DataFrame({"series": raw["Nationality"], "date": pd.to_datetime(raw["Date"]),
                        "arrivals": raw["New Arrivals"], "same_day": raw["Same-Day Guests"].fillna(0)})
    out = out.groupby(["series", "date"], as_index=False).sum(min_count=1)
    dates = pd.date_range(out["date"].min(), out["date"].max(), freq="D")
    full = pd.MultiIndex.from_product([sorted(out["series"].unique()), dates], names=["series", "date"]).to_frame(index=False)
    full = full.merge(out, on=["series", "date"], how="left")
    # a nationality-day absent from the file was not published (fewer than 10 arrivals): it enters the
    # rollout as 0 arrivals but is flagged, so scoring can leave it out (as the train grid does)
    full["observed"] = full["arrivals"].notna().astype(np.int8)
    full = full.fillna({"arrivals": 0, "same_day": 0})
    full["guests"] = np.nan
    return full


def forecast_test(model, train_grid, test_grid, calendar=None):
    """Guests for every test day: start from the last observed guests and roll
    forward with the test arrivals / same-day guests."""
    cols = ["series", "date", "guests", "arrivals", "same_day", "observed"]
    grid = pd.concat([train_grid[cols], test_grid[cols]], ignore_index=True)
    arr = HotelArrays(grid, calendar)
    first = arr.row(test_grid["date"].min()); last = arr.row(test_grid["date"].max())
    out = model.rollout(arr, [first], last)
    days = arr.dates[first:last + 1]
    frames = []
    for k, s in enumerate(arr.series):
        frames.append(pd.DataFrame({"nationality": s, "date": days,
                                    "arrivals": arr.arrivals[first:last + 1, k],
                                    "same_day_guests": arr.same_day[first:last + 1, k],
                                    "departure_rate": out["rate"][0, :len(days), k],
                                    "departures": out["departures"][0, :len(days), k],
                                    "guests": out["guests"][0, :len(days), k]}))
    return pd.concat(frames, ignore_index=True)


def driver_importance(model, arr, t, origin, s, groups, n_repeats=3, seed=0):
    """How much the departure error grows (in % of departures) when a group
    of inputs is shuffled, on real states. Larger = more important."""
    rng = np.random.default_rng(seed)
    on = arr.overnight[t, s]
    X = features(arr, t, origin, on, s)
    true_dep = arr.rate[t, s] * on
    base = np.abs(np.clip(model.predict_X(X), 0, 1) * on - true_dep).sum() / true_dep.sum()
    out = {}
    for name, cols in groups.items():
        idx = [FEATURE_NAMES.index(c) for c in cols if c in FEATURE_NAMES]
        scores = []
        for _ in range(n_repeats):
            Xs = X.copy(); perm = rng.permutation(len(X))
            Xs[:, idx] = X[perm][:, idx]
            scores.append(np.abs(np.clip(model.predict_X(Xs), 0, 1) * on - true_dep).sum() / true_dep.sum())
        out[name] = 100 * (np.mean(scores) - base)
    return pd.Series(out, name="extra departure error (points)").sort_values(ascending=False)


DRIVER_GROUPS = {
    "who arrived 1-7 days ago": [f"arrived_{k}d_ago" for k in range(1, 8)],
    "who arrived 8-28 days ago": ["arrived_8_14d_ago", "arrived_15_28d_ago"],
    "days of arrivals in house": ["days_of_arrivals_in_house"],
    "guests in house (size)": ["log_overnight"],
    "arrivals / same-day today": ["arrivals_today", "same_day_yesterday"],
    "recent weekday rate": ["weekday_rate_before_start"],
    "calendar (weekday, season, Eid, Ramadan)": ["dow", "doy", "month", "d_eid_fitr", "d_eid_adha", "d_ramadan", "in_ramadan"],
    "nationality": ["nationality"],
    "days since forecast start": ["days_ahead"],
}
