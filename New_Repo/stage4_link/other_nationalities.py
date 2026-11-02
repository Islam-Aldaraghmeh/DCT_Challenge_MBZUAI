"""
Stage 4 - the link: hotel arrivals of OTHER nationalities brought by a country's passengers (an Indian resident of
the UK flying London -> Abu Dhabi checks in as INDIA, not UNITED KINGDOM).

This rate is an ASSUMPTION, shown as one: the data cannot measure it (reference research E9: 9.6 per 100
non-own passengers, 80% range 0-22, not distinguishable from zero or from a placebo). So:

    other arrivals per passenger of country c = non_own_share(c) x OTHER_RATE
    non_own_share(c) = the share of c's residents NOT born in c (UN International Migrant Stock 2024)

The same UN table splits "other" by nationality (other_mix); a planner's passenger mix can replace it.

    mix = load_mix()                          # [departure country x hotel nationality] resident shares
    shares = non_own_shares(mix, names)       # per hotel nationality
    other_mix(mix, "United Kingdom")          # {nationality: share of the UK's residents}, own excluded
"""
import numpy as np
import pandas as pd

import config
from stage4_link.regions import nationality_of

OTHER_RATE = {"low": 0.0, "central": 0.096, "high": 0.224}     # hotel arrivals per non-own passenger
LEVELS = ["low", "central", "high"]


def load_mix():
    """[departure country x hotel nationality]: share of the country's residents (UN IMS 2024, data/external)."""
    return pd.read_csv(config.PASSENGER_MIX_FILE, index_col=0)


def non_own_shares(mix, nationalities):
    """Per hotel nationality: 1 - the share of its country's residents born there. A nationality whose country
    is not in the UN table gets 1 - the median own share."""
    own_share = {}
    for country in mix.index:
        nationality = nationality_of(country)
        if nationality in mix.columns:
            own_share[nationality] = mix.at[country, nationality]
    median_own_share = float(np.median(list(own_share.values())))
    shares = 1 - pd.Series(own_share).reindex(nationalities)
    return shares.fillna(1 - median_own_share)


def add_other_rates(table, mix=None):
    """table: one row per hotel nationality. Adds non_own_share and other low / central / high (per passenger)."""
    if mix is None:
        mix = load_mix()
    table = table.copy()
    table["non_own_share"] = non_own_shares(mix, table.index)
    for level in LEVELS:
        table[f"other {level}"] = table["non_own_share"] * OTHER_RATE[level]
    return table


def other_mix(mix, country):
    """{nationality: share of the country's residents} for the nationalities other than the country's own
    (empty for a country not in the UN table)."""
    if country not in mix.index:
        return {}
    row = mix.loc[country].drop(nationality_of(country), errors="ignore")
    shares = {}
    for nationality, share in row.items():
        if share > 0:
            shares[nationality] = float(share)
    return shares
