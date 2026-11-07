"""
Stage 3 - hotels: the stage 1 hotel grid -> wide daily tables, one row per day, one column per series
(45 nationalities + DOMESTIC). The departure model reads everything it needs from here.

    tables = HotelTables(grid)
    tables.arrivals          [days x series]  new check-ins (unpublished days = 0)
    tables.same_day          [days x series]  guests who checked in and out the same day
    tables.guests            [days x series]  guests in house (NaN where unknown, e.g. the test period)
    tables.observed          [days x series]  True where the day was published
    tables.overnight_arrivals                 arrivals who stay the night = arrivals - same_day (at least 0)
    tables.overnight         [days x series]  guests carried in from last night = guests(t-1) - same_day(t-1)
    tables.departures        [days x series]  overnight + arrivals - guests
    tables.departure_rate    [days x series]  departures / overnight (NaN when nobody was carried in)
    tables.weekday_rate      [days x series x 7]  per weekday: departures / overnight over the 56 days BEFORE
                                                  each day (published days only)
    tables.calendar          DataFrame [days]     calendar features of each day (calendar_features.py)

The tables are numpy arrays, so a row number stands for a day: tables.row_of(date) gives it, tables.dates[i]
gives the day back. Rows are days in order with no gaps; columns follow tables.series (sorted).

The guest identity (stage 1):  guests(t) = overnight(t) - departures(t) + arrivals(t)
"""
import numpy as np
import pandas as pd

from calendar_features import calendar_features

WEEKDAY_RATE_DAYS = 56          # the "recent weekday rate" looks 8 weeks back


class HotelTables:

    def __init__(self, grid):
        """grid: stage 1 hotel rows (series, date, guests, arrivals, same_day, observed); may include future
        days where guests is NaN."""
        self.series = sorted(grid["series"].unique())
        self.dates = pd.DatetimeIndex(sorted(grid["date"].unique()))
        self.check_no_gaps()

        self.arrivals = self.wide(grid, "arrivals").fillna(0).to_numpy(float)
        self.same_day = self.wide(grid, "same_day").fillna(0).to_numpy(float)
        self.guests = self.wide(grid, "guests").to_numpy(float)
        self.observed = self.wide(grid, "observed").fillna(0).to_numpy() == 1

        self.overnight_arrivals = np.maximum(self.arrivals - self.same_day, 0)
        self.add_flows()
        self.add_weekday_rate()
        self.calendar = calendar_features(self.dates).reset_index(drop=True)

        # running total of overnight arrivals, with a row of zeros on top, for fast window sums
        zeros = np.zeros((1, len(self.series)))
        self.cumulative_overnight_arrivals = np.vstack([zeros, np.cumsum(self.overnight_arrivals, axis=0)])

    # -----------------------------------------------------------------
    # Building the tables
    # -----------------------------------------------------------------

    def check_no_gaps(self):
        expected = pd.date_range(self.dates.min(), self.dates.max(), freq="D")
        if len(expected) != len(self.dates):
            raise ValueError("the hotel grid has missing days; rows must be consecutive days")

    def wide(self, grid, column):
        """One column of the grid as a [days x series] table."""
        table = grid.pivot(index="date", columns="series", values=column)
        return table.reindex(index=self.dates, columns=self.series)

    def add_flows(self):
        """overnight, departures, departure_rate from the guest identity. The first day has no yesterday."""
        no_yesterday = np.full((1, len(self.series)), np.nan)
        carried_in = self.guests[:-1] - self.same_day[:-1]
        self.overnight = np.vstack([no_yesterday, carried_in])

        self.departures = self.overnight + self.arrivals - self.guests

        has_guests = self.overnight > 0
        safe_overnight = np.where(has_guests, self.overnight, 1)
        self.departure_rate = np.where(has_guests, self.departures / safe_overnight, np.nan)

    def add_weekday_rate(self):
        """
        For every day and weekday: departures / overnight on that weekday over the 56 days before the day.
        Only published days count. The departures of a published day count even when nobody was carried in
        (kept as in the reference; it is rare and tiny).
        """
        departures = np.nan_to_num(np.where(self.observed, self.departures, 0))
        counted = self.observed & (np.nan_to_num(self.overnight) > 0)
        overnight = np.nan_to_num(np.where(counted, self.overnight, 0))
        weekday_of_row = self.dates.dayofweek.to_numpy()

        self.weekday_rate = np.full((len(self.dates), len(self.series), 7), np.nan)
        for weekday in range(7):
            on_this_weekday = (weekday_of_row == weekday)[:, None]
            departures_sum = rolling_sum_before(departures * on_this_weekday, WEEKDAY_RATE_DAYS)
            overnight_sum = rolling_sum_before(overnight * on_this_weekday, WEEKDAY_RATE_DAYS)
            has_overnight = overnight_sum > 0
            safe_sum = np.where(has_overnight, overnight_sum, 1)
            self.weekday_rate[:, :, weekday] = np.where(has_overnight, departures_sum / safe_sum, np.nan)

    # -----------------------------------------------------------------
    # Lookups
    # -----------------------------------------------------------------

    def row_of(self, date):
        return self.dates.get_loc(pd.Timestamp(date))

    def overnight_arrivals_between(self, days, first_lag, last_lag):
        """
        Overnight arrivals from `last_lag` days ago to `first_lag` days ago (both included), for every series.
        days: array of row numbers. Returns [len(days) x series]. Windows that start before the data are cut.
        """
        upper = np.clip(days - first_lag + 1, 0, None)
        lower = np.clip(days - last_lag, 0, None)
        return self.cumulative_overnight_arrivals[upper] - self.cumulative_overnight_arrivals[lower]

    def to_frame(self, name):
        """Any [days x series] table as a DataFrame, for looking at it."""
        return pd.DataFrame(getattr(self, name), index=self.dates, columns=self.series)


def rolling_sum_before(values, days):
    """Sum over the `days` rows BEFORE each row (the row itself is not included); partial windows allowed."""
    table = pd.DataFrame(values)
    return table.rolling(days, min_periods=1).sum().shift(1).to_numpy()
