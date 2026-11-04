"""
Loading and cleaning the raw files, and building the daily route grid.
"""
from pathlib import Path

import numpy as np
import pandas as pd

from Old_Repo.flight_src.utils import ROUTE_COLS


def load_data(root_path, dataset=None):
    root_path = Path(root_path)
    paths = {
        "train_dom": root_path / "data domestic_train.xlsx",
        "test_dom": root_path / "data domestic_test.xlsx",
        "train_inter": root_path / "data international_train.xlsx",
        "test_inter": root_path / "data international_test.xlsx",
        "flight": root_path / "flight_data.xlsx",
    }

    def hotel():
        return tuple(
            pd.read_excel(paths[k])
            for k in ("train_dom", "test_dom", "train_inter", "test_inter")
        )

    if not dataset:
        return hotel(), pd.read_excel(paths["flight"])
    if dataset == "flight":
        return pd.read_excel(paths["flight"])
    if dataset == "hotel":
        return hotel()
    raise ValueError("Only 'flight' and 'hotel' arguments are accepted")


IMPORTANT_FLIGHT_COLUMNS = [
    "Date", "Departure Country Name", "Departure City", "Airline Name",
    "Total Seats", "Load Factor", "Total P2P",
    "Business Class Seat Capacity", "Economy Class Seat Capacity",
    "First Class Seat Capacity",
    "Business Class P2P Count", "Economy Class P2P Count", "First Class P2P Count",
]


def clean_dataset(df, start_date="2023-01-01"):
    """
    Keep daily data (2022 rows are monthly aggregates) and the columns the
    model uses.

    Note: the previous version patched transfer/PAX columns of one Saudi row,
    but those columns were dropped right afterwards, so the patch had no
    effect and has been removed.
    """
    df = df.copy()
    df["Date"] = pd.to_datetime(df["Date"])
    df = df[df["Date"] >= start_date]
    return df[IMPORTANT_FLIGHT_COLUMNS].reset_index(drop=True)


def add_route_class(
    df,
    route_classes,
    city_col="Departure City",
    airline_col="Airline Name",
    output_col="route_class",
    default=np.nan,
):
    """
    Adds a route class column (e.g. Seasonal / Non-Seasonal).

    Use this for analysis and reporting only. The classes were derived from
    the full history, so using them as a model feature would leak future
    information, and a new route has no class.
    """
    df = df.copy()
    lookup = {
        tuple(route): cls
        for cls, routes in route_classes.items()
        for route in routes
    }
    df[output_col] = [
        lookup.get((c, a), default)
        for c, a in zip(df[city_col], df[airline_col])
    ]
    return df


def fill_missing_combinations_with_flag(
    df,
    cat_cols=ROUTE_COLS,
    time_col="Date",
    start_date=None,
    end_date=None,
):
    """
    One row per (route, day) in the date range. Days on which a route did
    not appear get operational = 0 and zeros elsewhere.
    Defaults to the data's own first and last date.
    """
    df = df.copy()
    df[time_col] = pd.to_datetime(df[time_col])

    start_date = start_date or df[time_col].min()
    end_date = end_date or df[time_col].max()

    combos = df[cat_cols].drop_duplicates().reset_index(drop=True)
    dates = pd.DataFrame({time_col: pd.date_range(start_date, end_date, freq="D")})
    skeleton = combos.merge(dates, how="cross")

    full = skeleton.merge(df, on=cat_cols + [time_col], how="left", indicator=True)
    full["operational"] = (full["_merge"] == "both").astype(np.int8)
    full = full.drop(columns="_merge")

    value_cols = [
        c for c in full.columns
        if c not in cat_cols and c not in (time_col, "operational")
    ]
    full[value_cols] = full[value_cols].fillna(0)

    return full.sort_values(cat_cols + [time_col]).reset_index(drop=True)


def build_flight_grid(df_raw, start_date="2023-01-01", end_date=None):
    """Raw flight file -> cleaned daily grid for every route."""
    clean = clean_dataset(df_raw, start_date=start_date)
    return fill_missing_combinations_with_flag(
        clean, ROUTE_COLS, "Date", start_date=start_date, end_date=end_date
    )
