"""
Stage 1 - flights: flight_data.xlsx -> one row per route and day.

A route is (departure country, departure city, airline), written "Country | City | Airline".
Output columns:
    date, country, city, airline, route      the row's key
    seats                                     seats flown that day ("Total Seats")
    load_factor                               passengers / seats
    pax                                       all passengers on board ("Total PAX")
    transfer                                  passengers connecting onward at Abu Dhabi
    p2p                                       passengers whose trip ends in Abu Dhabi = pax - transfer - transit
    business_seats, economy_seats, first_seats, business_p2p, economy_p2p, first_p2p
    operational                               1 = the route flew that day (a row exists in the file); 0 = it did not

Only daily data is kept: rows before 2023-01-01 are monthly totals.
Every route gets every day from the first to the last date in the file; days it did not fly are
rows with zeros and operational = 0, so "no flight" is explicit instead of a missing row.

Cached as stage1/flights_raw (the file as given) and stage1/flights (the grid).
"""
import numpy as np
import pandas as pd

import cache
import config

RENAME = {
    "Date": "date",
    "Departure Country Name": "country",
    "Departure City": "city",
    "Airline Name": "airline",
    "Total Seats": "seats",
    "Load Factor": "load_factor",
    "Total PAX": "pax",
    "Total Transfer": "transfer",
    "Total P2P": "p2p",
    "Business Class Seat Capacity": "business_seats",
    "Economy Class Seat Capacity": "economy_seats",
    "First Class Seat Capacity": "first_seats",
    "Business Class P2P Count": "business_p2p",
    "Economy Class P2P Count": "economy_p2p",
    "First Class P2P Count": "first_p2p",
}
ROUTE_KEYS = ["country", "city", "airline"]
VALUE_COLUMNS = ["seats", "load_factor", "pax", "transfer", "p2p",
                 "business_seats", "economy_seats", "first_seats",
                 "business_p2p", "economy_p2p", "first_p2p"]


def read_flight_file():
    """The xlsx exactly as given (every column). Slow to read, so it is cached."""
    raw = pd.read_excel(config.FLIGHT_FILE)
    raw["Date"] = pd.to_datetime(raw["Date"])
    return raw


def keep_daily(raw):
    """Daily rows only (from 2023-01-01), with our column names and the route id."""
    daily = raw[raw["Date"] >= config.FLIGHT_DAILY_START]
    daily = daily.rename(columns=RENAME)
    daily = daily[["date"] + ROUTE_KEYS + VALUE_COLUMNS].copy()
    daily["route"] = daily["country"] + " | " + daily["city"] + " | " + daily["airline"]

    duplicates = daily.duplicated(subset=["route", "date"]).sum()
    if duplicates > 0:
        raise ValueError(f"flight file: {duplicates} duplicated (route, date) rows")
    return daily.reset_index(drop=True)


def make_route_grid(daily):
    """Every route x every day. Days without a row get operational = 0 and zero values."""
    routes = daily[["route"] + ROUTE_KEYS].drop_duplicates().reset_index(drop=True)
    all_dates = pd.DataFrame({"date": pd.date_range(daily["date"].min(), daily["date"].max(), freq="D")})
    grid = routes.merge(all_dates, how="cross")

    grid = grid.merge(daily.drop(columns=ROUTE_KEYS), on=["route", "date"], how="left", indicator=True)
    grid["operational"] = (grid["_merge"] == "both").astype(np.int8)
    grid = grid.drop(columns="_merge")

    grid[VALUE_COLUMNS] = grid[VALUE_COLUMNS].fillna(0.0)
    columns = ["date"] + ROUTE_KEYS + ["route"] + VALUE_COLUMNS + ["operational"]
    return grid[columns].sort_values(["route", "date"]).reset_index(drop=True)


def load_raw(force=False):
    """flight_data.xlsx as given."""
    return cache.cached("stage1/flights_raw", read_flight_file, force=force)


def load_flights(force=False):
    """The daily route grid."""
    def build():
        return make_route_grid(keep_daily(load_raw()))
    return cache.cached("stage1/flights", build, force=force)


def summary(grid):
    """A quick look: size, routes, countries, how often routes fly, and daily averages per year."""
    flying = grid[grid["operational"] == 1]
    print(f"rows: {len(grid):,}   routes: {grid['route'].nunique()}   countries: {grid['country'].nunique()}   "
          f"airlines: {grid['airline'].nunique()}")
    print(f"dates: {grid['date'].min():%Y-%m-%d} to {grid['date'].max():%Y-%m-%d}   "
          f"route-days flown: {len(flying):,} ({100 * grid['operational'].mean():.1f}%)")

    per_year = {}
    for year, rows in flying.groupby(flying["date"].dt.year):
        days = grid.loc[grid["date"].dt.year == year, "date"].nunique()
        per_year[year] = {
            "seats / day": rows["seats"].sum() / days,
            "passengers / day": rows["pax"].sum() / days,
            "transfer / day": rows["transfer"].sum() / days,
            "P2P / day": rows["p2p"].sum() / days,
            "P2P share of passengers %": 100 * rows["p2p"].sum() / rows["pax"].sum(),
        }
    return pd.DataFrame(per_year).T.round(1)
