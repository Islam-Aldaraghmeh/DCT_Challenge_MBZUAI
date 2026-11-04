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

The trees predict the rates themselves, from the route, its schedule, the calendar and its recent history
(lf28, share28, ... are features). Every target day is forecast on its own; no day's forecast feeds the next.

Tried and dropped: predicting the CHANGE from the route's last-28-day rates ("anchored"). The same accuracy per
route (within 0.3 points), but a larger under-forecast at totals (-2.4% vs -1.7% on the 2025 validation, -3.4% vs
-2.6% on the Oct 2025 test), because a low recent month is carried into every target day, and worse on new
routes (first 90 days 17.4% vs 16.3%).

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


def usable_features(rows, names):
    """
    The features with at least 2 distinct values in the training rows. A column with one value (or none) gives
    the trees nothing to split on, so leaving it out changes nothing the model can learn - and scikit-learn 1.9.1
    crashes on a single-valued column. It happens only for models trained on 2023 alone: their training days
    (May-Dec 2023) have no Ramadan day, and no day a year earlier for the year-on-year columns.
    """
    usable = []
    for name in names:
        if rows[name].nunique(dropna=True) >= 2:
            usable.append(name)
    return usable


class FlightModel:

    def __init__(self):
        self.features = flight_features.feature_names()
        self.categorical = flight_features.category_feature_names()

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

    def fit(self, rows):
        """rows: training rows (flight_features.build_rows, with cold-start copies)."""
        self.features = usable_features(rows, flight_features.feature_names())
        X = rows[self.features]

        # model 1: load factor, errors weighted by seats
        load_factor = rows["lf_target"].to_numpy(float)
        self.load_factor_trees = self.new_trees()
        self.load_factor_trees.fit(X, load_factor, sample_weight=rows["seats"].to_numpy(float))

        # model 2: P2P share, only where there were passengers, errors weighted by passengers
        has_passengers = rows["share_target"].notna().to_numpy() & (rows["pax"].to_numpy() > 0)
        p2p_share = rows["share_target"].to_numpy(float)
        self.p2p_share_trees = self.new_trees()
        self.p2p_share_trees.fit(X[has_passengers], p2p_share[has_passengers],
                                 sample_weight=rows.loc[has_passengers, "pax"].to_numpy(float))
        return self

    def predict(self, rows, load_factor=None, p2p_share=None):
        """
        One row per input row: lf_hat, share_hat, ratio_hat (P2P per seat), p2p_hat (P2P passengers).
        load_factor / p2p_share: optional scenario overrides (a number or one value per row) that replace
        the model's rate.
        """
        X = rows[self.features]

        lf = np.clip(self.load_factor_trees.predict(X), 0, MAX_LOAD_FACTOR)
        share = np.clip(self.p2p_share_trees.predict(X), 0, 1)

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
