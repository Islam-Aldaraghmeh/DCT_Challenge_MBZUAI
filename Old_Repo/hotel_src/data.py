"""
Loading hotel data into a complete daily grid, one series per nationality
(international file) or a single series (domestic file), plus the flows
implied by the guest identity:

    overnight(t)  = guests(t-1) - same_day(t-1)          guests carried in from last night
    departures(t) = overnight(t) + arrivals(t) - guests(t)
    dep_rate(t)   = departures(t) / overnight(t)

"New Arrivals" includes same-day guests, so guests(t) = overnight(t) - departures(t) + arrivals(t).
"""
from pathlib import Path

import numpy as np
import pandas as pd

RENAME = {
    "Date": "date", "Guests": "guests", "New Arrivals": "arrivals",
    "Same-Day Guests": "same_day", "Nationality": "series",
}
VALUE_COLS = ["guests", "arrivals", "same_day"]


def load_hotel(source, series_name=None):
    """
    source: path to an Excel file, or a DataFrame with the raw columns.
    series_name: name for files without a Nationality column (default:
                 the "Residence (groups)" value, e.g. "DOMESTIC").
    Days missing for a nationality (below the publication threshold of
    10 guests) are filled with zeros and marked observed = 0.
    """
    raw = pd.read_excel(source) if isinstance(source, (str, Path)) else source.copy()
    if "Nationality" not in raw:
        name = series_name or str(raw.get("Residence (groups)", pd.Series(["TOTAL"])).iloc[0]).upper()
        raw["Nationality"] = name
    raw = raw.rename(columns=RENAME)
    raw["date"] = pd.to_datetime(raw["date"])
    raw = raw[["series", "date"] + VALUE_COLS].groupby(["series", "date"], as_index=False).sum(min_count=1)

    dates = pd.date_range(raw["date"].min(), raw["date"].max(), freq="D")
    grid = pd.MultiIndex.from_product(
        [sorted(raw["series"].unique()), dates], names=["series", "date"]).to_frame(index=False)
    grid = grid.merge(raw, on=["series", "date"], how="left")
    grid["observed"] = grid["guests"].notna().astype(np.int8)
    grid[VALUE_COLS] = grid[VALUE_COLS].fillna(0.0)
    return add_flows(grid)


def add_flows(grid):
    g = grid.sort_values(["series", "date"]).reset_index(drop=True).copy()
    prev = g.groupby("series")[["guests", "same_day"]].shift(1)
    g["overnight"] = prev["guests"] - prev["same_day"]
    g["departures"] = g["overnight"] + g["arrivals"] - g["guests"]
    g["dep_rate"] = np.where(g["overnight"] > 0, g["departures"] / g["overnight"], np.nan)
    return g


def extend_grid(grid, until):
    """Append future dates (values unknown = NaN) so forecasts can run past the data."""
    until = pd.Timestamp(until)
    last = grid["date"].max()
    if until <= last:
        return grid
    future = pd.MultiIndex.from_product(
        [grid["series"].unique(), pd.date_range(last + pd.Timedelta(days=1), until)],
        names=["series", "date"]).to_frame(index=False)
    future["observed"] = np.int8(0)
    out = pd.concat([grid, future], ignore_index=True)
    return out.sort_values(["series", "date"]).reset_index(drop=True)
