"""
Length of stay by region: guest nights per arrival, used for nationalities the hotel data has never seen
(a country new to the data) - every other nationality's stay comes from the departure model.
"""
import pandas as pd

from Old_Repo.bridge_src.aggregate import region_of


def length_of_stay(hotel_grid, months=12):
    """Guest nights per arrival by region over the last `months` months."""
    recent = hotel_grid[hotel_grid["date"] > hotel_grid["date"].max() - pd.DateOffset(months=months)]
    g = recent.assign(region=recent["series"].map(region_of)).groupby("region")
    return g["guests"].sum() / g["arrivals"].sum()
