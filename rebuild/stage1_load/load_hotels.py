"""
Stage 1 - hotels: the four hotel files -> one complete daily table per period (train / test).

Output: one row per series and day. A series is one nationality (45 of them) or DOMESTIC (residents).
    series, date            the row's key
    guests                  guests in house that day (train only; the test files do not have it)
    arrivals                new check-ins that day ("New Arrivals"; includes same-day guests)
    same_day                guests who checked in and out the same day
    observed                1 = the row was published; 0 = missing from the file
    overnight, departures,  the flows implied by the guest identity (train only, see add_flows)
    departure_rate

Missing rows: the files leave out a nationality-day when it is below the publication threshold
(fewer than 10 guests in train; fewer than 10 arrivals in test). Such a day becomes a row with zero
counts and observed = 0, so the forecast can run through it and scoring can skip it.

Cached as stage1/hotels_train and stage1/hotels_test.
"""
import numpy as np
import pandas as pd

import cache
import config

RENAME = {
    "Date": "date",
    "Nationality": "series",
    "Guests": "guests",
    "New Arrivals": "arrivals",
    "Same-Day Guests": "same_day",
}
DOMESTIC = "DOMESTIC"


def read_hotel_file(path):
    """One xlsx file -> its rows, with our column names. Only the rows that exist in the file."""
    raw = pd.read_excel(path)

    # The domestic files have no Nationality column: they are one series, the residents.
    if "Nationality" not in raw.columns:
        raw["Nationality"] = DOMESTIC

    table = raw.rename(columns=RENAME)
    table["date"] = pd.to_datetime(table["date"])

    keep = [column for column in ["series", "date", "guests", "arrivals", "same_day"] if column in table.columns]
    table = table[keep]

    duplicates = table.duplicated(subset=["series", "date"]).sum()
    if duplicates > 0:
        raise ValueError(f"{path.name}: {duplicates} duplicated (series, date) rows")
    return table


def make_complete_grid(table, value_column):
    """
    Every series x every day between the file's first and last date.
    value_column decides what "published" means: a row counts as observed when this column has a value
    (guests in train, arrivals in test). Missing counts become 0.
    """
    all_series = sorted(table["series"].unique())
    all_dates = pd.date_range(table["date"].min(), table["date"].max(), freq="D")
    grid = pd.MultiIndex.from_product([all_series, all_dates], names=["series", "date"]).to_frame(index=False)

    grid = grid.merge(table, on=["series", "date"], how="left")
    grid["observed"] = grid[value_column].notna().astype(np.int8)

    count_columns = [column for column in ["guests", "arrivals", "same_day"] if column in grid.columns]
    grid[count_columns] = grid[count_columns].fillna(0.0)
    return grid


def add_flows(grid):
    """
    The guest identity. Guests tonight = guests from last night who stayed + new arrivals:

        overnight(t)      = guests(t-1) - same_day(t-1)        guests carried in from last night
        departures(t)     = overnight(t) + arrivals(t) - guests(t)
        departure_rate(t) = departures(t) / overnight(t)        empty when nobody stayed overnight

    The first day of each series has no "last night", so its flows are empty.
    """
    grid = grid.sort_values(["series", "date"]).reset_index(drop=True)

    guests_yesterday = grid.groupby("series")["guests"].shift(1)
    same_day_yesterday = grid.groupby("series")["same_day"].shift(1)

    grid["overnight"] = guests_yesterday - same_day_yesterday
    grid["departures"] = grid["overnight"] + grid["arrivals"] - grid["guests"]

    has_overnight = grid["overnight"] > 0
    grid["departure_rate"] = np.nan
    grid.loc[has_overnight, "departure_rate"] = grid.loc[has_overnight, "departures"] / grid.loc[has_overnight, "overnight"]
    return grid


def _build_train():
    international = make_complete_grid(read_hotel_file(config.HOTEL_INTERNATIONAL_TRAIN), value_column="guests")
    domestic = make_complete_grid(read_hotel_file(config.HOTEL_DOMESTIC_TRAIN), value_column="guests")
    grid = pd.concat([international, domestic], ignore_index=True)

    # Rows that were published (guests known) but have a blank arrivals cell: kept as observed, arrivals = 0.
    raw = read_hotel_file(config.HOTEL_INTERNATIONAL_TRAIN)
    blank_arrivals = raw["guests"].notna() & raw["arrivals"].isna()
    print(f"train: {blank_arrivals.sum()} published rows with a blank arrivals cell (set to 0)")

    return add_flows(grid)


def _build_test():
    international = make_complete_grid(read_hotel_file(config.HOTEL_INTERNATIONAL_TEST), value_column="arrivals")
    domestic = make_complete_grid(read_hotel_file(config.HOTEL_DOMESTIC_TEST), value_column="arrivals")
    grid = pd.concat([international, domestic], ignore_index=True)
    grid["guests"] = np.nan            # not in the test files: this is what we forecast
    return grid.sort_values(["series", "date"]).reset_index(drop=True)


def load_train(force=False):
    """Hotel train period (to 31 Jul 2025): guests, arrivals, same-day guests and the flows."""
    return cache.cached("stage1/hotels_train", _build_train, force=force)


def load_test(force=False):
    """Hotel test period (Aug 2025 - Feb 2026): arrivals and same-day guests only."""
    return cache.cached("stage1/hotels_test", _build_test, force=force)


def summary(grid):
    """A quick look: size, date range, how much is observed, and daily averages per year."""
    international = grid[grid["series"] != DOMESTIC]
    domestic = grid[grid["series"] == DOMESTIC]
    print(f"rows: {len(grid):,}   series: {grid['series'].nunique()}   "
          f"dates: {grid['date'].min():%Y-%m-%d} to {grid['date'].max():%Y-%m-%d}")
    print(f"unobserved series-days: {(grid['observed'] == 0).sum():,} "
          f"({100 * (grid['observed'] == 0).mean():.2f}%)")

    per_year = {}
    for year, rows in international.groupby(international["date"].dt.year):
        days = rows["date"].nunique()
        per_year[year] = {
            "international arrivals / day": rows["arrivals"].sum() / days,
            "international guests / day": rows["guests"].sum(min_count=1) / days,     # empty in test (no guests)
        }
    for year, rows in domestic.groupby(domestic["date"].dt.year):
        days = rows["date"].nunique()
        per_year[year]["domestic arrivals / day"] = rows["arrivals"].sum() / days
        per_year[year]["domestic guests / day"] = rows["guests"].sum(min_count=1) / days
    return pd.DataFrame(per_year).T.round(0)
