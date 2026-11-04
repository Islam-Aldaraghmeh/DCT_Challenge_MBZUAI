"""
Daily P2P per departure country and the "normal" P2P the bridge measures surprises against.

    country_daily_p2p(grid)        [date x country] P2P over all operational routes, every calendar day
    nationality_country_map(cd)    hotel nationality -> its own departure country (exact name match)
    normal_p2p(cd, keys)           what a model that only knows history would expect on a date: the
                                   country's P2P in the same week last year x its recent trend (the 28 days
                                   before the forecast origin vs the same 28 days a year earlier, clipped
                                   0.7-1.4). The bridge's "surprise" = actual - normal.

The normal is deliberately simple (it describes what the hotel model can know), so a surprise contains
schedule changes the flight model could have predicted as well as true demand shocks; that is why the
bridge's rates are checked against the weekday barcode and real route events (bridge_src/rates.py).
"""
import pandas as pd

from Old_Repo.flight_src.utils import to_hotel_nationality


def country_daily_p2p(flight_grid):
    """Daily P2P per departure country (all routes), every calendar day."""
    op = flight_grid[flight_grid["operational"] == 1]
    cd = op.pivot_table(index="Date", columns="Departure Country Name", values="Total P2P", aggfunc="sum")
    full = pd.date_range(flight_grid["Date"].min(), flight_grid["Date"].max(), freq="D")
    return cd.reindex(full).fillna(0.0)


def nationality_country_map(cd):
    return {to_hotel_nationality(c): c for c in cd.columns}


def normal_p2p(cd, keys):
    """keys: DataFrame with origin, date, country. Returns normal P2P per row."""
    ly = cd.rolling(7).mean().shift(361)              # mean of days d-367 .. d-361
    s28 = cd.rolling(28).sum().shift(1)               # the 28 days before each date
    trend = (s28 / s28.shift(364)).clip(0.7, 1.4)
    ly_s = ly.stack().rename("ly")
    tr_s = trend.stack().rename("trend")
    ly_s.index.names = ["date", "country"]
    tr_s.index.names = ["origin", "country"]
    k = keys.merge(ly_s.reset_index(), on=["date", "country"], how="left")
    k = k.merge(tr_s.reset_index(), on=["origin", "country"], how="left")
    return (k["ly"].fillna(0.0) * k["trend"].fillna(1.0)).to_numpy()
