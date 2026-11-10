"""
Backend - guest nights: the last step of the challenge's chain (seats -> passengers -> hotel guests -> guest nights).

The stage 3 departure model gives the house day by day from arrivals (departure_model.py):
    overnight(t) = guests(t-1) - same_day(t-1);  departures(t) = overnight(t) x rate(t);  guests(t) = overnight - departures + arrivals(t)
    guest nights over a period = sum over its days of (guests in house - same-day guests)
A scenario's extra guest nights = the house rolled forward on baseline + extra arrivals, minus the house rolled
forward on the baseline (before and after, same model): the extra guests also change the house's make-up, which the
departure rate reads, so the difference is taken from two rolls rather than scaled.

    grid = grid_with_forecast(known, forecast)          # known hotel days + the forecast days (arrivals, same-day)
    house = roll(model, grid, first_day, last_day)      # [days x series] guests in house, same-day, overnight, rate
    stay = average_stay(hotels, end)                    # nights per guest by nationality and calendar month (Little's law)

Not validated the way the rest is: guests in house from KNOWN arrivals is back-tested (1.9% per month); from FORECAST
arrivals it cannot be, because no guests are published after the last training day. The range of extra nights is the
arrivals' range times the average stay (stated as an approximation).
"""
import numpy as np
import pandas as pd

from Backend import paths  # noqa: F401  (puts src/ on sys.path)

from stage3_hotels.departure_model import roll_forward
from stage3_hotels.hotel_tables import HotelTables

STAY_YEARS = 2                 # the average stay is measured on the last two years before the forecast date
GRID_COLUMNS = ["series", "date", "guests", "arrivals", "same_day", "observed"]


def grid_with_forecast(known, forecast):
    """
    The hotel grid HotelTables needs: the known days as published, then the forecast days with the forecast
    arrivals and same-day guests, guests unknown. known: hotel rows up to the forecast date (guests published up to
    it); forecast: rows (series, date, arrivals_hat, same_day_hat) after it.
    """
    last_known = known["date"].max()
    future = forecast[forecast["date"] > last_known]
    future = pd.DataFrame({"series": future["series"].to_numpy(), "date": future["date"].to_numpy(),
                           "guests": np.nan, "arrivals": future["arrivals_hat"].to_numpy(float),
                           "same_day": future["same_day_hat"].to_numpy(float), "observed": 0})
    grid = pd.concat([known[GRID_COLUMNS], future[GRID_COLUMNS]], ignore_index=True)
    return grid.sort_values(["series", "date"]).reset_index(drop=True)


def roll(model, grid, first_day, last_day, series=None):
    """Guests in house per day and series from first_day to last_day, as DataFrames [days x series]
    (series: the names to roll, default all; the others come back NaN):
    {"guests", "same_day", "overnight_guests", "rate"} (overnight = guests - same-day: the ones who stay the night;
    rate = the departure rate the model predicted that day, per series)."""
    tables = HotelTables(grid)
    origin, end = tables.row_of(first_day), tables.row_of(last_day)
    if np.isnan(tables.guests[origin - 1]).any():
        raise ValueError(f"guests in house are not published on {tables.dates[origin - 1].date()}: the roll cannot start")
    columns = None if series is None else [list(tables.series).index(name) for name in series]
    result = roll_forward(model, tables, origin, end, columns)
    dates = pd.DatetimeIndex(result["dates"])
    guests = pd.DataFrame(result["guests"], index=dates, columns=tables.series)
    same_day = pd.DataFrame(tables.same_day[origin:end + 1], index=dates, columns=tables.series)
    rate = pd.DataFrame(result["rate"], index=dates, columns=tables.series)
    return {"guests": guests, "same_day": same_day, "overnight_guests": (guests - same_day).clip(lower=0), "rate": rate}


def average_stay(hotels, end):
    """
    Nights per guest by nationality and calendar month, from the published data in the STAY_YEARS before `end`:
    average overnight guests in house / average overnight arrivals per day (Little's law: guests in house =
    arrival rate x mean stay). One row per (series, month): nights, and the arrivals it rests on.
    """
    end = pd.Timestamp(end)
    known = hotels[(hotels["date"] <= end) & (hotels["date"] > end - pd.DateOffset(years=STAY_YEARS)) & hotels["guests"].notna()]
    known = known[known["series"] != "DOMESTIC"]
    overnight_guests = (known["guests"] - known["same_day"].fillna(0)).clip(lower=0)
    overnight_arrivals = (known["arrivals"] - known["same_day"].fillna(0)).clip(lower=0)
    frame = pd.DataFrame({"series": known["series"], "month": known["date"].dt.month,
                          "overnight_guests": overnight_guests, "overnight_arrivals": overnight_arrivals})
    grouped = frame.groupby(["series", "month"]).agg(guests=("overnight_guests", "mean"), arrivals=("overnight_arrivals", "mean")).reset_index()
    grouped["nights"] = grouped["guests"] / grouped["arrivals"].where(grouped["arrivals"] > 0)
    return grouped[["series", "month", "nights", "arrivals"]]


def stay_lookup(stay_table):
    """{(series, month): nights}, with a series' all-month mean as the fallback for a month it lacks."""
    lookup = {}
    overall = stay_table.groupby("series")["nights"].mean().to_dict()
    for _, row in stay_table.iterrows():
        nights = row["nights"] if pd.notna(row["nights"]) else overall.get(row["series"], np.nan)
        lookup[(row["series"], int(row["month"]))] = float(nights)
    return lookup, overall
