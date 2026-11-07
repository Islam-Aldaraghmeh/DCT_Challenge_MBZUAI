"""
Stage 3 - hotels: the "nothing known" forecast of hotel ARRIVALS and SAME-DAY guests, per series and day,
for any day ahead (no flight information). Used by the simulator's baseline (213 days, after reconciliation in
seasonal_naive.py) and by the bridge in stage 4 (its 30-day errors).

Two gradient-boosted tree models, each predicting the RATIO to a simple level (rows: hotel_arrivals_features.py):
    arrivals   / a_naive (same weekday recently and last year x trend; else a28, else a91)
    same-day   / s28     (last 28 days; else the same week last year)
weighted by that level, with absolute error: ratio error x level = the error in guests, so the loss is the
absolute error on counts. Hotel demand is strongly seasonal, so the seasonal blend is a better level to start
from than the last 28 days alone (which go wrong at every season change).

Changed from the reference (HotelGBM): it also forecast the departure rate, but nothing used that forecast
(guests always come from the departure model, departure_model.py), so it is left out. The arrivals and
same-day forecasts are unchanged.

International (45 nationalities) and DOMESTIC are separate models.

    model = HotelArrivalsModel().fit(training_rows)
    forecast = nothing_known_forecast()       # cached: both segments, 213 days from 1 Aug 2025
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

import cache
import config
from stage1_load.load_hotels import load_train
from stage3_hotels import hotel_arrivals_features as features

TREES = 300
LEARNING_RATE = 0.05
LEAVES_PER_TREE = 31
MIN_ROWS_PER_LEAF = 100
L2_REGULARIZATION = 1.0
RANDOM_STATE = 0

TRAIN_STRIDE = 14                 # days between training forecast days
SEGMENTS = ["international", "domestic"]


def arrivals_level(rows):
    """a_naive, else a28, else a91, else 1; never below 1 (it is divided by)."""
    level = rows["a_naive"].astype(float)
    level = level.fillna(rows["a28"].astype(float))
    level = level.fillna(rows["a91"].astype(float))
    return np.maximum(level.fillna(1.0).to_numpy(), 1.0)


def same_day_level(rows):
    """s28, else s_yoy364, else 1; never below 1."""
    level = rows["s28"].astype(float)
    level = level.fillna(rows["s_yoy364"].astype(float))
    return np.maximum(level.fillna(1.0).to_numpy(), 1.0)


class HotelArrivalsModel:

    def __init__(self):
        self.features = features.feature_names()

    def new_trees(self):
        is_categorical = [name == "series_code" for name in self.features]
        return HistGradientBoostingRegressor(
            loss="absolute_error",
            categorical_features=is_categorical,
            max_iter=TREES,
            learning_rate=LEARNING_RATE,
            max_leaf_nodes=LEAVES_PER_TREE,
            min_samples_leaf=MIN_ROWS_PER_LEAF,
            l2_regularization=L2_REGULARIZATION,
            random_state=RANDOM_STATE,
        )

    def fit(self, rows):
        X = rows[self.features]

        level = arrivals_level(rows)
        ratio = rows["arrivals"].to_numpy(float) / level
        self.arrivals_trees = self.new_trees().fit(X, ratio, sample_weight=level)

        level = same_day_level(rows)
        ratio = rows["same_day"].to_numpy(float) / level
        self.same_day_trees = self.new_trees().fit(X, ratio, sample_weight=level)
        return self

    def predict(self, rows):
        """arrivals_hat and same_day_hat, aligned with rows."""
        X = rows[self.features]
        arrivals = self.arrivals_trees.predict(X) * arrivals_level(rows)
        same_day = self.same_day_trees.predict(X) * same_day_level(rows)

        forecast = pd.DataFrame(index=rows.index)
        forecast["arrivals_hat"] = np.maximum(arrivals, 0)
        forecast["same_day_hat"] = np.maximum(same_day, 0)
        return forecast


# =====================================================================
# Training and forecasting
# =====================================================================

def segment_of(grid, segment):
    """The international rows (every nationality) or the domestic rows of a hotel grid."""
    is_domestic = grid["series"] == "DOMESTIC"
    if segment == "domestic":
        return grid[is_domestic]
    return grid[~is_domestic]


def train_arrivals_model(grid, train_end, horizon, stride=TRAIN_STRIDE):
    """One segment's model on forecast days every `stride` days, targets up to train_end only."""
    train_end = pd.Timestamp(train_end)
    known = grid[grid["date"] <= train_end]
    codes = features.learn_series_codes(known)
    rows = features.build_rows(known, codes, known["date"].min(), train_end, horizon, stride=stride,
                               max_target_date=train_end)
    model = HotelArrivalsModel().fit(rows)
    return {"model": model, "codes": codes, "horizon": horizon, "train_end": train_end}


def forecast_from(trained, grid, origin, horizon=None):
    """Every series of the segment, `horizon` days from `origin` (data needed up to the day before)."""
    horizon = horizon or trained["horizon"]
    origin = pd.Timestamp(origin)
    extended = features.extend_grid(grid, origin + pd.Timedelta(days=horizon - 1))
    rows = features.build_rows(extended, trained["codes"], origin, origin, horizon, complete_windows=True)
    forecast = trained["model"].predict(rows)
    return pd.concat([rows[["series", "origin", "date", "h"]], forecast], axis=1)


def load_arrivals_models(force=False):
    """International and domestic models trained on every hotel day up to 31 Jul 2025, for 213 days ahead."""
    def build():
        hotel = load_train()
        trained = {}
        for segment in SEGMENTS:
            trained[segment] = train_arrivals_model(segment_of(hotel, segment), config.HOTEL_TRAIN_END,
                                                    config.SIMULATOR_HORIZON)
        return trained
    return cache.cached("stage3/arrivals_models", build, force=force)


def nothing_known_forecast(force=False):
    """Arrivals and same-day guests for every series, 213 days from 1 Aug 2025 (before reconciliation)."""
    def build():
        hotel = load_train()
        trained = load_arrivals_models()
        origin = config.HOTEL_TRAIN_END + pd.Timedelta(days=1)
        parts = []
        for segment in SEGMENTS:
            parts.append(forecast_from(trained[segment], segment_of(hotel, segment), origin))
        return pd.concat(parts, ignore_index=True)
    return cache.cached("stage3/nothing_known_forecast", build, force=force)
