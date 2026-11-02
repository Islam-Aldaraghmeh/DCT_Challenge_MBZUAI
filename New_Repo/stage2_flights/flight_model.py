"""
Stage 2 - the flight model: rows from flight_features.py -> P2P passengers per route and day.

    P2P = seats x load factor x P2P share
          ^^^^^   ^^^^^^^^^^^   ^^^^^^^^^
          input   model 1       model 2

Seats are the planner's schedule (an input, never forecast). Two gradient-boosted tree models forecast the
two rates:
    load factor   (passengers / seats)   errors weighted by seats       -> an error in passengers
    P2P share     (P2P / passengers)     errors weighted by passengers  -> an error in P2P passengers
Both use absolute error, so the model aims at the median outcome, which is less pulled by odd days.

Default (anchored=False): the trees predict the rates themselves, from the route, its schedule, the calendar
and its recent history (lf28, share28, ... are features). Every target day is forecast on its own; no day's
forecast feeds the next.

anchored=True (kept until the new-route test decides, then removed): the trees predict the CHANGE from the
route's last-28-day load factor / P2P share; a route without history starts from its airline's measured rates
(airlines.py), or the median airline's. Measured on 2025 validation and the Oct 2025 test: the same accuracy per
route (within 0.3 points), but a larger under-forecast at totals (-2.4% vs -1.7%, -3.4% vs -2.6%), because a
low recent month is carried into every target day.

    model = FlightModel().fit(training_rows)
    forecast = model.predict(rows)            # lf_hat, share_hat, ratio_hat, p2p_hat (aligned with rows)
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from stage2_flights import flight_features

# tree settings (the same for both models)
TREES = 300                     # trees per model
LEARNING_RATE = 0.05
LEAVES_PER_TREE = 31
MIN_ROWS_PER_LEAF = 200         # a leaf needs 200 rows: no rules learned from a handful of days
L2_REGULARIZATION = 1.0
EARLY_STOPPING = "auto"         # on for large data: a random 10% of rows is held out to decide when to stop
                                # (in practice all 300 trees are always used)
RANDOM_STATE = 0

MAX_LOAD_FACTOR = 1.2           # load factors above 1 exist (infants, overbooking); above 1.2 is an error


class FlightModel:

    def __init__(self, anchored=False):
        self.anchored = anchored
        self.features = flight_features.feature_names()
        self.categorical = flight_features.category_feature_names()

    # -----------------------------------------------------------------
    # Anchors: the value each model starts from (0 when not anchored)
    # -----------------------------------------------------------------

    def anchor_load_factor(self, rows):
        """The route's load factor over the last 28 days; else its airline's; else the median airline's."""
        if not self.anchored:
            return np.zeros(len(rows))
        recent = rows["lf28"].astype(float)
        airline = rows["airline"].map(self.fallback_load_factor)
        return recent.fillna(airline).fillna(self.median_load_factor).to_numpy()

    def anchor_p2p_share(self, rows):
        """The route's P2P share over the last 28 days; else its airline's; else the median airline's."""
        if not self.anchored:
            return np.zeros(len(rows))
        recent = rows["share28"].astype(float)
        airline = rows["airline"].map(self.fallback_p2p_share)
        return recent.fillna(airline).fillna(self.median_p2p_share).to_numpy()

    # -----------------------------------------------------------------
    # Fit / predict
    # -----------------------------------------------------------------

    def new_trees(self):
        is_categorical = [feature in self.categorical for feature in self.features]
        return HistGradientBoostingRegressor(
            loss="absolute_error",
            categorical_features=is_categorical,
            max_iter=TREES,
            learning_rate=LEARNING_RATE,
            max_leaf_nodes=LEAVES_PER_TREE,
            min_samples_leaf=MIN_ROWS_PER_LEAF,
            l2_regularization=L2_REGULARIZATION,
            early_stopping=EARLY_STOPPING,
            random_state=RANDOM_STATE,
        )

    def fit(self, rows, profiles=None):
        """
        rows:     training rows (flight_features.build_rows, with cold-start copies)
        profiles: airline profiles up to the training cutoff (airlines.airline_profiles); only used when anchored
        """
        if self.anchored:
            if profiles is None:
                raise ValueError("an anchored model needs the airline profiles")
            self.fallback_load_factor = profiles["load_factor"]
            self.fallback_p2p_share = profiles["p2p_share"]
            self.median_load_factor = float(profiles["load_factor"].median())
            self.median_p2p_share = float(profiles["p2p_share"].median())

        X = rows[self.features]

        # model 1: load factor (minus the anchor, if anchored), errors weighted by seats
        lf_change = rows["lf_target"].to_numpy(float) - self.anchor_load_factor(rows)
        self.load_factor_trees = self.new_trees()
        self.load_factor_trees.fit(X, lf_change, sample_weight=rows["seats"].to_numpy(float))

        # model 2: P2P share, only where there were passengers, errors weighted by passengers
        has_passengers = rows["share_target"].notna().to_numpy() & (rows["pax"].to_numpy() > 0)
        share_change = rows["share_target"].to_numpy(float) - self.anchor_p2p_share(rows)
        self.p2p_share_trees = self.new_trees()
        self.p2p_share_trees.fit(X[has_passengers], share_change[has_passengers],
                                 sample_weight=rows.loc[has_passengers, "pax"].to_numpy(float))
        return self

    def predict(self, rows, load_factor=None, p2p_share=None):
        """
        One row per input row: lf_hat, share_hat, ratio_hat (P2P per seat), p2p_hat (P2P passengers).
        load_factor / p2p_share: optional scenario overrides (a number or one value per row) that replace
        the model's rate.
        """
        X = rows[self.features]

        lf = self.anchor_load_factor(rows) + self.load_factor_trees.predict(X)
        lf = np.clip(lf, 0, MAX_LOAD_FACTOR)
        share = self.anchor_p2p_share(rows) + self.p2p_share_trees.predict(X)
        share = np.clip(share, 0, 1)

        if load_factor is not None:
            lf = np.broadcast_to(np.asarray(load_factor, float), lf.shape).copy()
        if p2p_share is not None:
            share = np.broadcast_to(np.asarray(p2p_share, float), share.shape).copy()

        forecast = pd.DataFrame(index=rows.index)
        forecast["lf_hat"] = lf
        forecast["share_hat"] = share
        forecast["ratio_hat"] = lf * share
        forecast["p2p_hat"] = lf * share * rows["seats"].to_numpy(float)
        return forecast
