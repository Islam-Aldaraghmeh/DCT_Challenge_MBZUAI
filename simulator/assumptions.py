"""
Assumptions linking flights to hotels - all visible and editable.

conversion rate: hotel arrivals per 100 extra P2P passengers from a nationality's own country.
    central  the bridge's estimate: how much the hotel model's out-of-sample error moved with
             the country's actual P2P above normal (same day + day before)
    low/high the 10th / 90th percentile of the same estimate refitted on resampled weeks of
             history (the conversion rate is the scenario's largest uncertainty)
    Nationalities without an estimate (no own-country flights in the history) and countries
    new to the data get the median of their region's estimates (all regions' if fewer than 2).
seasonal factor: a region's monthly pattern of hotel arrivals per P2P passenger.
substitution: share of a schedule change taken from / given to other routes from the same
    city (measured on real route exits).
"""
import numpy as np
import pandas as pd

from bridge_src.aggregate import REGION, region_of
from bridge_src.route_link import length_of_stay, seasonal_factors

SUBSTITUTION = 0.20
RANGE = (0.10, 0.90)            # quantiles of the re-estimated rates used as low / high
LEVELS = ["low", "central", "high"]


def conversion_table(hotel, bridge, draws, quantiles=RANGE):
    """One row per international nationality: low / central / high hotel arrivals per 100 extra P2P."""
    t = pd.DataFrame(index=sorted(hotel.loc[hotel["series"] != "DOMESTIC", "series"].unique()))
    t["region"] = [region_of(n) for n in t.index]
    est = bridge.coefficients().sum(axis=1) * 100                    # same day + day before
    redo = draws.sum(axis=1).mul(100).groupby(level="series")
    t["source"] = np.where(t.index.isin(est.index), "estimated", "region median")
    t["central"] = est.reindex(t.index)
    t["low"] = np.minimum(redo.quantile(quantiles[0]).reindex(t.index), t["central"])
    t["high"] = np.maximum(redo.quantile(quantiles[1]).reindex(t.index), t["central"])
    for n in t.index[t["source"] == "region median"]:
        t.loc[n, LEVELS] = fallback_rates(t, t.at[n, "region"])
    t[LEVELS] = t[LEVELS].astype(float)
    return t


def fallback_rates(table, region):
    """(low, central, high) for a nationality without its own estimate: its region's median."""
    est = table[table["source"] == "estimated"]
    same = est[est["region"] == region]
    return tuple((same if len(same) >= 2 else est)[LEVELS].median())


def seasonal_table(hotel, flight_grid):
    factors, _ = seasonal_factors(hotel[hotel["series"] != "DOMESTIC"], flight_grid)
    return factors


def stay_by_region(hotel):
    return length_of_stay(hotel[hotel["series"] != "DOMESTIC"])


def regions():
    return sorted(set(REGION.values()))
