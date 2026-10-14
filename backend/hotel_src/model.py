"""
Hotel models: arrivals, same-day guests and departure rate, each a
gradient-boosted tree predicting ANY horizon directly; guests and
departures then follow from the identity (no model is fed its own output):

    guests(t) = (guests(t-1) - same_day(t-1)) x (1 - dep_rate(t)) + arrivals(t)

Anchoring:
  arrivals: predict the RATIO to a reference level, weighted by that level
      (= absolute error on counts). Default reference: the naive blend of
      same weekday and last year (hotel demand is strongly seasonal, so the
      last 28 days alone are a poor starting point at season changes).
  same-day guests: ratio to the last-28-day level.
  departure rate: predict the CHANGE from the same-weekday rate (default),
      weighted by guests carried overnight (= absolute error on departures).
"""
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

DEFAULT_PARAMS = dict(max_iter=300, learning_rate=0.05, max_leaf_nodes=31,
                      min_samples_leaf=100, l2_regularization=1.0)


def count_anchor(rows, recent, fallbacks):
    a = rows[recent].astype(float)
    for f in fallbacks:
        a = a.fillna(rows[f].astype(float))
    return np.maximum(a.fillna(1.0).to_numpy(), 1.0)


class HotelGBM:

    def __init__(self, features, categorical=("series_code",), params=None, random_state=0,
                 arrivals_anchor="naive", rate_anchor="weekday"):
        """
        arrivals_anchor: "naive"  -> same weekday / last-year blend (a_naive)
                         "recent" -> last 28 days (a28)
        rate_anchor:     "weekday" -> same weekday, last 8 weeks (r_wd8)
                         "recent"  -> last 28 days (r28)
        """
        self.arrivals_anchor = arrivals_anchor
        self.rate_anchor = rate_anchor
        self.features = list(features)
        self.categorical = [c for c in categorical if c in self.features]
        self.params = dict(DEFAULT_PARAMS, **(params or {}))
        self.random_state = random_state

    def _new(self):
        return HistGradientBoostingRegressor(
            loss="absolute_error", random_state=self.random_state,
            categorical_features=[f in self.categorical for f in self.features],
            **self.params)

    def _anchors(self, rows):
        if self.arrivals_anchor == "naive":
            a = count_anchor(rows, "a_naive", ["a28", "a91"])
        else:
            a = count_anchor(rows, "a28", ["a91", "a_wd8"])
        s = count_anchor(rows, "s28", ["s_yoy364"])
        first, second = ("r_wd8", "r28") if self.rate_anchor == "weekday" else ("r28", "r_wd8")
        r = rows[first].astype(float).fillna(rows[second].astype(float)).fillna(self.rate_fallback_).to_numpy()
        return a, s, r

    def fit(self, rows):
        X = rows[self.features]
        ok = rows["dep_rate"].notna() & (rows["overnight"] > 0)
        self.rate_fallback_ = float(np.average(rows.loc[ok, "dep_rate"].clip(0, 1), weights=rows.loc[ok, "overnight"]))
        a, s, r = self._anchors(rows)

        self.arrivals_model_ = self._new().fit(X, rows["arrivals"].to_numpy(float) / a, sample_weight=a)
        self.same_day_model_ = self._new().fit(X, rows["same_day"].to_numpy(float) / s, sample_weight=s)
        okv = ok.to_numpy()
        self.rate_model_ = self._new().fit(
            X[okv], (rows["dep_rate"].clip(0, 1).to_numpy(float) - r)[okv],
            sample_weight=rows.loc[ok, "overnight"].to_numpy(float))
        return self

    def predict(self, rows):
        X = rows[self.features]
        a, s, r = self._anchors(rows)
        return pd.DataFrame({
            "arrivals_hat": np.maximum(self.arrivals_model_.predict(X) * a, 0),
            "same_day_hat": np.maximum(self.same_day_model_.predict(X) * s, 0),
            "rate_hat": np.clip(r + self.rate_model_.predict(X), 0, 1),
        }, index=rows.index)

    def save(self, path):
        joblib.dump(self, path)

    @staticmethod
    def load(path):
        return joblib.load(path)


def rollout(rows, arrivals, same_day, rate):
    """
    Guests and departures for every (series, origin) window, rolled forward
    from the guests observed on the day before the origin. Windows must
    contain every horizon 0..H-1. Returns (guests, departures) aligned with rows.
    """
    df = pd.DataFrame({"series": rows["series"].to_numpy(), "origin": rows["origin"].to_numpy(),
                       "h": rows["h"].to_numpy(int), "g0": rows["g0"].to_numpy(float),
                       "s0": rows["s0"].to_numpy(float), "a": np.asarray(arrivals, float),
                       "s": np.asarray(same_day, float), "r": np.asarray(rate, float)})
    key = df.groupby(["series", "origin"], sort=False).ngroup().to_numpy()
    H = int(df["h"].max()) + 1
    nG = key.max() + 1
    mats = {}
    for c in ("a", "s", "r"):
        m = np.full((nG, H), np.nan)
        m[key, df["h"].to_numpy()] = df[c].to_numpy()
        mats[c] = m
    g_prev = np.zeros(nG); s_prev = np.zeros(nG)
    g_prev[key] = df["g0"].to_numpy(); s_prev[key] = df["s0"].to_numpy()

    guests = np.full((nG, H), np.nan); deps = np.full((nG, H), np.nan)
    for h in range(H):
        on = np.maximum(g_prev - s_prev, 0)
        dep = on * mats["r"][:, h]
        g = on - dep + mats["a"][:, h]
        guests[:, h], deps[:, h] = g, dep
        g_prev = np.where(np.isnan(g), g_prev, g)
        s_prev = np.where(np.isnan(mats["s"][:, h]), s_prev, mats["s"][:, h])

    h_idx = df["h"].to_numpy()
    return guests[key, h_idx], deps[key, h_idx]
