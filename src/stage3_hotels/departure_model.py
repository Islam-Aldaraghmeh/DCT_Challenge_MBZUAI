"""
Stage 3 - hotels: guests in house from KNOWN arrivals (the hotel test deliverable, and the simulator's last step).

Each day, per nationality:
    overnight(t)   = guests(t-1) - same_day(t-1)          guests carried in from last night
    departures(t)  = overnight(t) x departure_rate(t)     <- the only thing the model predicts
    guests(t)      = overnight(t) - departures(t) + arrivals(t)

The departure rate comes from gradient-boosted trees (features: departure_features.py), trained on real days,
weighted by the guests carried in. The loss is SQUARED error, so the model predicts the AVERAGE rate: rates
have a right tail (mass check-outs after events) and the median runs low, which made guests drift upward
over a long forecast in the reference tests (+2.6% bias with absolute error).

roll_forward() runs it day by day: the guests it computes for day t are carried into day t+1. Errors fade
instead of piling up, because each day only a fraction of the house leaves.

    model = DepartureEnsemble().fit(tables, train_end)
    forecast = roll_forward(model, tables, origin=tables.row_of("2025-08-01"), end=...)

MonthWeekdayBenchmark is the team's benchmark (average real rate per nationality, month and weekday) with the
same fit / predict, so it can be rolled forward the same way.
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

import cache
import config
from stage1_load.load_hotels import load_test, load_train
from stage3_hotels.departure_features import departure_features
from stage3_hotels.hotel_tables import HotelTables

# tree settings
TREES = 500
LEARNING_RATE = 0.04
LEAVES_PER_TREE = 31
MIN_ROWS_PER_LEAF = 100
L2_REGULARIZATION = 1.0

SEEDS = (0, 1, 2)                 # the ensemble averages three seeds: a steadier rate
TRAIN_START = "2022-03-01"        # first training day (the 28-day arrival windows need January-February)
SAMPLES_PER_DAY = 2               # each real day is used twice, with two random forecast starts
MAX_DAYS_AHEAD = 245              # forecast starts are drawn up to 245 days before the training day
EARLIEST_ORIGIN_ROW = 60          # no forecast start in the first 60 days (no 8-week weekday rate yet)
BENCHMARK_START = "2023-01-01"    # the team's benchmark averages rates from here


class DepartureModel:
    """One tree model of the departure rate (one seed)."""

    def __init__(self, seed=0):
        self.seed = seed

    def training_rows(self, tables, train_end):
        """
        Every published day with guests carried in and a known rate, from TRAIN_START to train_end, used
        SAMPLES_PER_DAY times. Each copy gets a random forecast start 0-244 days earlier, so the model learns
        days_ahead and the weekday rate "as known at the forecast start" for any start.
        Returns (features, target rate, weight).
        """
        rng = np.random.default_rng(self.seed)
        first, last = tables.row_of(TRAIN_START), tables.row_of(train_end)

        observed = tables.observed[first:last + 1]
        has_guests = np.nan_to_num(tables.overnight[first:last + 1]) > 0
        has_rate = np.isfinite(tables.departure_rate[first:last + 1])
        days, series = np.nonzero(observed & has_guests & has_rate)
        days = days + first

        days = np.repeat(days, SAMPLES_PER_DAY)
        series = np.repeat(series, SAMPLES_PER_DAY)
        days_back = rng.integers(0, MAX_DAYS_AHEAD, len(days))
        origins = np.maximum(days - days_back, EARLIEST_ORIGIN_ROW)

        overnight = tables.overnight[days, series]
        features = departure_features(tables, days, origins, overnight, series)
        rate = np.clip(tables.departure_rate[days, series], 0, 1)
        return features, rate, overnight

    def fit(self, tables, train_end):
        features, rate, weight = self.training_rows(tables, train_end)
        self.trees = HistGradientBoostingRegressor(
            loss="squared_error",
            categorical_features=[0],              # column 0 = nationality
            max_iter=TREES,
            learning_rate=LEARNING_RATE,
            max_leaf_nodes=LEAVES_PER_TREE,
            min_samples_leaf=MIN_ROWS_PER_LEAF,
            l2_regularization=L2_REGULARIZATION,
            random_state=self.seed,
        )
        self.trees.fit(features.to_numpy(), rate, sample_weight=weight)
        self.feature_names = list(features.columns)
        return self

    def predict(self, tables, days, origins, overnight, series):
        """Departure rate (0-1) for each (day, forecast start, guests carried in, nationality)."""
        features = departure_features(tables, days, origins, overnight, series)
        return np.clip(self.trees.predict(features.to_numpy()), 0, 1)


class DepartureEnsemble:
    """The average rate of one DepartureModel per seed."""

    def __init__(self, seeds=SEEDS):
        self.models = [DepartureModel(seed) for seed in seeds]

    def fit(self, tables, train_end):
        for model in self.models:
            model.fit(tables, train_end)
        return self

    def predict(self, tables, days, origins, overnight, series):
        rates = [model.predict(tables, days, origins, overnight, series) for model in self.models]
        return np.mean(rates, axis=0)


class MonthWeekdayBenchmark:
    """The team's benchmark: the average real departure rate per nationality x month x weekday on training days;
    else per nationality x weekday; else per nationality."""

    def fit(self, tables, train_end):
        first, last = tables.row_of(BENCHMARK_START), tables.row_of(train_end)
        usable = tables.observed[first:last + 1] & np.isfinite(tables.departure_rate[first:last + 1])
        days, series = np.nonzero(usable)
        days = days + first

        rates = pd.DataFrame({
            "series": series,
            "month": tables.dates.month[days],
            "weekday": tables.dates.dayofweek[days],
            "rate": tables.departure_rate[days, series],
        })
        self.by_month_weekday = rates.groupby(["series", "month", "weekday"])["rate"].mean()
        self.by_weekday = rates.groupby(["series", "weekday"])["rate"].mean()
        self.overall = rates.groupby("series")["rate"].mean()
        return self

    def predict(self, tables, days, origins, overnight, series):
        days = np.asarray(days)
        keys = pd.DataFrame({"series": np.asarray(series), "month": tables.dates.month[days],
                             "weekday": tables.dates.dayofweek[days]})
        month_weekday_keys = pd.MultiIndex.from_frame(keys[["series", "month", "weekday"]])
        weekday_keys = pd.MultiIndex.from_frame(keys[["series", "weekday"]])

        rate = pd.Series(self.by_month_weekday.reindex(month_weekday_keys).to_numpy())
        rate = rate.fillna(pd.Series(self.by_weekday.reindex(weekday_keys).to_numpy()))
        rate = rate.fillna(pd.Series(self.overall.reindex(keys["series"]).to_numpy()))
        return rate.to_numpy()


# =====================================================================
# Rolling guests forward
# =====================================================================

def roll_forward(model, tables, origin, end, columns=None):
    """
    ONE forecast from row `origin` to row `end` (both included): guests, departures and rate per day and
    nationality. Uses the real guests of the day before the origin, and the known arrivals / same-day guests
    of every forecast day. Returns a dict of [days x series] arrays (row 0 = the origin day) and the dates.

    columns: the series (column numbers) to roll; default all. Each nationality's features are its own (its
    house, its arrivals, its weekday rate), so rolling a subset gives the same numbers for those columns and
    leaves the others NaN. The simulator rolls only the nationalities a scenario touches.
    """
    n_days = end - origin + 1
    n_series = len(tables.series)
    rolled = np.arange(n_series) if columns is None else np.asarray(columns)
    guests = np.full((n_days, n_series), np.nan)
    departures = np.full((n_days, n_series), np.nan)
    rates = np.full((n_days, n_series), np.nan)

    guests_yesterday = tables.guests[origin - 1, rolled].copy()
    same_day_yesterday = tables.same_day[origin - 1, rolled].copy()

    for step in range(n_days):
        day = origin + step
        overnight = np.maximum(guests_yesterday - same_day_yesterday, 0)

        day_of_row = np.full(len(rolled), day)
        origin_of_row = np.full(len(rolled), origin)
        rate = model.predict(tables, day_of_row, origin_of_row, overnight, rolled)

        leaving = overnight * rate
        in_house = overnight - leaving + tables.arrivals[day, rolled]

        guests[step, rolled] = in_house
        departures[step, rolled] = leaving
        rates[step, rolled] = rate
        guests_yesterday = in_house
        same_day_yesterday = tables.same_day[day, rolled]

    return {"guests": guests, "departures": departures, "rate": rates, "dates": tables.dates[origin:end + 1]}


def forecast_to_frame(forecast, tables):
    """A roll_forward result as one row per (nationality, date), with the known inputs next to it."""
    first = tables.row_of(forecast["dates"][0])
    last = first + len(forecast["dates"]) - 1
    frames = []
    for column, name in enumerate(tables.series):
        frames.append(pd.DataFrame({
            "nationality": name,
            "date": forecast["dates"],
            "arrivals": tables.arrivals[first:last + 1, column],
            "same_day_guests": tables.same_day[first:last + 1, column],
            "departure_rate": forecast["rate"][:, column],
            "departures": forecast["departures"][:, column],
            "guests": forecast["guests"][:, column],
        }))
    return pd.concat(frames, ignore_index=True)


# =====================================================================
# The deliverable (cached)
# =====================================================================

def train_and_test_tables():
    """The training days followed by the test days (arrivals and same-day known, guests unknown)."""
    columns = ["series", "date", "guests", "arrivals", "same_day", "observed"]
    grid = pd.concat([load_train()[columns], load_test()[columns]], ignore_index=True)
    return HotelTables(grid)


def load_departure_model(force=False):
    """The ensemble trained on every hotel day up to 31 Jul 2025."""
    def build():
        tables = HotelTables(load_train())
        return DepartureEnsemble().fit(tables, config.HOTEL_TRAIN_END)
    return cache.cached("stage3/departure_model", build, force=force)


def test_predictions(force=False):
    """Guests for every test day (1 Aug 2025 - 28 Feb 2026), one forecast from 1 Aug 2025."""
    def build():
        model = load_departure_model()
        tables = train_and_test_tables()
        first = tables.row_of(config.HOTEL_TRAIN_END + pd.Timedelta(days=1))
        last = len(tables.dates) - 1
        forecast = roll_forward(model, tables, first, last)
        return forecast_to_frame(forecast, tables)
    return cache.cached("stage3/test_predictions", build, force=force)
