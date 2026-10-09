"""
Gradient-boosted tree models for route-day P2P passengers.

Default (mode="lf_share") - the transparent chain the brief asks for:

    passengers = seats x load factor         LF model,    weight = seats
    P2P        = passengers x P2P share      share model, weight = passengers

    P2P = seats x LF x share

Both models use absolute error. Weighting the LF error by seats turns it into
a passenger error; weighting the share error by passengers turns it into a
P2P error. On the 2025 validation split this chain is within ~0.4 WAPE points
of modelling P2P per seat directly, and its share estimate is ~30% more
accurate than deriving share as ratio / LF.

mode="ratio" models P2P per seat directly (slightly more accurate P2P,
no separate LF / share).

anchor=True (default): each model predicts the CHANGE from a value observed
at the forecast origin (last-28-day load factor / share / P2P per seat),
falling back to the training-period average of the route's airline type when
there is no history. The loss is unchanged; "no change" just becomes the
trees' natural default. In a 3-fold backtest this improved P2P WAPE in every
fold (mean 19.78% -> 19.32%).
"""
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from flight_src.utils import wape


DEFAULT_PARAMS = dict(
    max_iter=300,
    learning_rate=0.05,
    max_leaf_nodes=31,
    min_samples_leaf=200,
    l2_regularization=1.0,
    early_stopping=False,
)

# Groups used for the sensitivity analysis (permutation importance)
FEATURE_GROUPS = {
    "route identity": ["Departure Country Name_code", "Departure City_code",
                       "Airline Name_code", "route_id_code"],
    "airline type": ["airline_type_code"],
    "market attributes": ["population_m", "gdp_per_capita_usd", "uae_diaspora_k",
                          "visa_on_arrival", "distance_km"],
    "capacity / schedule": ["seats", "seat_rel", "ops_week",
                            "business_share", "first_share"],
    "season & weekday": ["dow", "doy", "month"],
    "Eid / Ramadan": ["d_eid_fitr", "d_eid_adha", "d_ramadan", "in_ramadan"],
    "holidays & events": ["d_origin_holiday", "origin_holiday",
                          "d_uae_event", "uae_event"],
    "recent level": ["r_last", "days_since_op", "r7", "r28", "r91",
                     "lf28", "share28", "ops28", "wd8", "naive_ratio"],
    "last year": ["yoy364", "yoy354", "yoy_trend"],
    "horizon & route age": ["h", "route_age"],
}


class FlightGBM:

    def __init__(
        self,
        features,
        categorical_features,
        params=None,
        mode="lf_share",         # "lf_share" (LF x share) or "ratio"
        anchor=True,             # predict the change from the origin's recent value
        quantiles=None,          # e.g. (0.1, 0.9) for an 80% band on P2P
        max_lf=1.2,
        max_ratio=1.1,
        random_state=0,
    ):
        if mode not in ("lf_share", "ratio"):
            raise ValueError("mode must be 'lf_share' or 'ratio'")
        self.features = list(features)
        self.categorical = [f for f in categorical_features if f in self.features]
        self.params = dict(DEFAULT_PARAMS, **(params or {}))
        self.mode = mode
        self.anchor = anchor
        self.quantiles = tuple(quantiles) if quantiles else ()
        self.max_lf = max_lf
        self.max_ratio = max_ratio
        self.random_state = random_state

    # ---------------------------------------------------------------

    def _new(self, **loss):
        return HistGradientBoostingRegressor(
            categorical_features=[f in self.categorical for f in self.features],
            random_state=self.random_state,
            **self.params,
            **loss,
        )

    # Anchors: (history column, target column, weight column)
    ANCHORS = {
        "lf": ("lf28", "lf_target", "seats"),
        "share": ("share28", "share_target", "pax"),
        "ratio": ("r28", "ratio_target", "seats"),
    }

    def _fit_anchor_fallbacks(self, rows):
        """Training-period averages per airline type, for rows with no history."""
        real = rows[rows["is_cold_start"] == 0] if "is_cold_start" in rows else rows
        self.fallback_ = {}
        for kind, (_, target, weight) in self.ANCHORS.items():
            r = real[real[target].notna() & (real[weight] > 0)]
            w = r[weight].astype(float)
            y = r[target].astype(float)
            by_type = (y * w).groupby(r["airline_type"]).sum() / w.groupby(r["airline_type"]).sum()
            overall = float((y * w).sum() / w.sum())
            self.fallback_[kind] = (by_type, overall)

    def _anchor_values(self, rows, kind):
        """Anchor for each row (zeros when anchoring is off)."""
        if not self.anchor:
            return np.zeros(len(rows))
        hist_col = self.ANCHORS[kind][0]
        by_type, overall = self.fallback_[kind]
        a = rows[hist_col].astype(float)
        a = a.fillna(rows["airline_type"].map(by_type)).fillna(overall)
        return a.to_numpy()

    def fit(self, rows):
        X = rows[self.features]
        seats = rows["seats"].to_numpy(float)

        if self.anchor:
            self._fit_anchor_fallbacks(rows)

        if self.mode == "lf_share":
            y_lf = rows["lf_target"].to_numpy(float) - self._anchor_values(rows, "lf")
            self.lf_model_ = self._new(loss="absolute_error").fit(X, y_lf, sample_weight=seats)

            ok = rows["share_target"].notna().to_numpy() & (rows["pax"].to_numpy() > 0)
            y_sh = rows["share_target"].to_numpy(float) - self._anchor_values(rows, "share")
            self.share_model_ = self._new(loss="absolute_error").fit(
                X[ok], y_sh[ok], sample_weight=rows.loc[ok, "pax"].to_numpy(float))
        else:
            y = rows["ratio_target"].to_numpy(float) - self._anchor_values(rows, "ratio")
            self.ratio_model_ = self._new(loss="absolute_error").fit(X, y, sample_weight=seats)

        # Uncertainty bands: quantiles of P2P per seat (one model each)
        self.quantile_models_ = {
            q: self._new(loss="quantile", quantile=q).fit(
                X, rows["ratio_target"], sample_weight=seats)
            for q in self.quantiles
        }
        return self

    # ---------------------------------------------------------------

    def predict(self, rows, lf_override=None, share_override=None):
        """
        Returns a DataFrame aligned with `rows`:
          lf_hat, share_hat        (mode="lf_share")
          ratio_hat, p2p_hat       P2P per seat and P2P passengers
          p2p_q10, p2p_q90 ...     if quantiles were fitted

        Scenario overrides (scalar or array, mode="lf_share"):
          lf_override    replaces the predicted load factor
          share_override replaces the predicted P2P share (1 - transfer share)
        """
        X = rows[self.features]
        seats = rows["seats"].to_numpy(float)
        out = pd.DataFrame(index=rows.index)

        if self.mode == "lf_share":
            lf = np.clip(self._anchor_values(rows, "lf") + self.lf_model_.predict(X), 0, self.max_lf)
            share = np.clip(self._anchor_values(rows, "share") + self.share_model_.predict(X), 0, 1)
            if lf_override is not None:
                lf = np.broadcast_to(np.asarray(lf_override, float), lf.shape).copy()
            if share_override is not None:
                share = np.broadcast_to(np.asarray(share_override, float), share.shape).copy()
            out["lf_hat"], out["share_hat"] = lf, share
            ratio = lf * share
        else:
            if lf_override is not None or share_override is not None:
                raise ValueError("Overrides need mode='lf_share'")
            ratio = np.clip(self._anchor_values(rows, "ratio") + self.ratio_model_.predict(X), 0, self.max_ratio)

        out["ratio_hat"] = ratio
        out["p2p_hat"] = ratio * seats

        for q, m in self.quantile_models_.items():
            out[f"p2p_q{int(round(q * 100))}"] = np.clip(m.predict(X), 0, self.max_ratio) * seats

        return out

    # ---------------------------------------------------------------

    def group_importance(self, rows, groups=FEATURE_GROUPS, n_repeats=3,
                         sample=100_000, seed=0):
        """
        Sensitivity analysis: how much WAPE worsens when a whole group of
        features is shuffled (destroying its information). Larger = more
        important. Groups make the result readable for non-technical users.
        """
        rng = np.random.default_rng(seed)
        if len(rows) > sample:
            rows = rows.sample(sample, random_state=seed)
        rows = rows.reset_index(drop=True)

        base = wape(self.predict(rows)["p2p_hat"], rows["p2p"])
        result = {}

        for name, cols in groups.items():
            cols = [c for c in cols if c in self.features]
            if not cols:
                continue
            scores = []
            for _ in range(n_repeats):
                shuffled = rows.copy()
                perm = rng.permutation(len(rows))
                shuffled[cols] = rows[cols].to_numpy()[perm]
                # shuffle the model INPUTS only: passengers are still
                # ratio x the row's true seats, so "seats" measures its
                # information, not the arithmetic
                ratio = self.predict(shuffled)["ratio_hat"].to_numpy()
                scores.append(wape(ratio * rows["seats"].to_numpy(), rows["p2p"]))
            result[name] = np.mean(scores) - base

        return (
            pd.Series(result, name="WAPE increase (points)")
            .sort_values(ascending=False)
        )

    # ---------------------------------------------------------------

    def save(self, path):
        joblib.dump(self, path)

    @staticmethod
    def load(path):
        return joblib.load(path)
