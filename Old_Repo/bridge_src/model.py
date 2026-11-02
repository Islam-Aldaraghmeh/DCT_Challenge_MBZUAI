"""
The bridge: a small linear model per nationality, the first of the two measurements of the conversion
rate (the second is bridge_src/weekday.py; bridge_src/rates.py combines them).

    hotel-model error(n, d) = b_0 * own(c, d) + b_1 * own(c, d-1)

where the error is the hotel model's out-of-sample arrival error (actual - forecast) and own(c, d) the
nationality's own departure country's P2P surprise (actual - "normal": same week last year x the 28-day
trend known at the forecast origin; bridge_src/signals.normal_p2p). No intercept (no flight change ->
no correction), b >= 0 (more passengers never remove guests), b_0 + b_1 <= 1 (at most one hotel arrival
per extra passenger), and a mild ridge pull toward 0 (sparse data should not create large effects).
b_1 / (b_0 + b_1) is the share of the effect that lands the day after the flight.

Caveat: the surprise is measured against a baseline much weaker than the flight model, so it contains
predictable schedule changes and demand shocks shared with hotels (holidays); the rates can lean high
for markets with such shocks. The weekday measurement does not share this weakness, which is why the
two are combined and their disagreement is reported.

The SCHEDULE / DEMAND columns (expected vs unexpected passengers, from a flight model) are an earlier
variant kept for research; the stored model uses OWN.
"""
import numpy as np
import pandas as pd
from scipy.optimize import lsq_linear

SCHEDULE = ["sched_0", "sched_1"]
DEMAND = ["demand_0", "demand_1"]
OWN = ["own_0", "own_1"]            # own-country P2P surprise (the simulator's bridge)
PAIRS = [SCHEDULE, DEMAND, OWN]     # same-day + next-day effect of one signal


class FlightHotelBridge:

    def __init__(self, columns=SCHEDULE + DEMAND, ridge=0.05):
        self.columns = list(columns)
        self.ridge = ridge

    def _fit_one(self, X, y):
        scale = X.std(axis=0) + 1e-9
        k = X.shape[1]
        # coefficients on standardised inputs are in arrival units; the ridge
        # row adds ridge * N pseudo-observations pulling each toward zero
        A = np.vstack([X / scale, np.sqrt(self.ridge * len(y)) * np.eye(k)])
        b = np.r_[y, np.zeros(k)]
        # each coefficient between 0 and 1 hotel arrival per passenger
        return lsq_linear(A, b, bounds=(np.zeros(k), scale)).x / scale

    @staticmethod
    def _cap(coef):
        """Same-day + next-day effect of one signal: at most 1 arrival per passenger."""
        for pair in PAIRS:
            if all(c in coef.index for c in pair):
                total = coef[pair].sum()
                if total > 1:
                    coef[pair] = coef[pair] / total
        return coef

    def fit(self, table):
        self.coef_ = {}
        for n, t in table.groupby("series"):
            if t["country"].isna().all():
                continue                      # no flights from this nationality's country
            self.coef_[n] = self._cap(pd.Series(
                self._fit_one(t[self.columns].to_numpy(float), t["residual"].to_numpy(float)),
                index=self.columns))
        return self

    def predict(self, table, use_demand=True):
        """Correction to add to the hotel arrivals forecast (0 for nationalities
        without own-country flights)."""
        cols = [c for c in self.columns if use_demand or c not in DEMAND]
        out = np.zeros(len(table))
        for n, idx in table.groupby("series").indices.items():
            if n in self.coef_:
                out[idx] = table.iloc[idx][cols].to_numpy(float) @ self.coef_[n][cols].to_numpy()
        return out

    def coefficients(self):
        return pd.DataFrame(self.coef_).T

    def bootstrap(self, table, n_boot=100, seed=0):
        """Refit on resampled weeks (whole weeks, since nearby days and
        overlapping forecasts are correlated). Returns one row per nationality
        and draw with the coefficients."""
        rng = np.random.default_rng(seed)
        draws = []
        for n, t in table.groupby("series"):
            if n not in self.coef_:
                continue
            week = t["date"].dt.to_period("W").to_numpy()
            weeks = np.unique(week)
            groups = {w: np.flatnonzero(week == w) for w in weeks}
            X, y = t[self.columns].to_numpy(float), t["residual"].to_numpy(float)
            for b in range(n_boot):
                idx = np.concatenate([groups[w] for w in rng.choice(weeks, len(weeks))])
                draws.append(self._cap(pd.Series(self._fit_one(X[idx], y[idx]), index=self.columns, name=(n, b))))
        out = pd.DataFrame(draws)
        out.index = pd.MultiIndex.from_tuples(out.index, names=["series", "draw"])
        return out
