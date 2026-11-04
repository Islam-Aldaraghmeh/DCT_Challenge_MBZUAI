"""
Stage 4 - the link: hotel arrivals of OTHER nationalities brought by a country's passengers (an Indian resident of
the UK flying London -> Abu Dhabi checks in as INDIA, not UNITED KINGDOM).

This rate is an ASSUMPTION, shown as one: the data cannot measure it (reference research E9: 9.6 per 100
non-own passengers, 80% range 0-22, not distinguishable from zero or from a placebo). So:

    other arrivals per passenger of country c = non_own_share(c) x OTHER_RATE
    non_own_share(c) = the share of c's residents NOT born in c (UN International Migrant Stock 2024)

The same UN table splits "other" by nationality (other_mix); a planner's passenger mix can replace it.
Non-own residents whose nationality the hotel data does not list (e.g. Bangladeshis in Kuwait) are one group,
NOT_TRACKED: they cannot show up in the hotel numbers.

other_part gives these check-ins per day, departure country and nationality, for the two-layer route report
(Forecaster.route_arrivals): all nationalities from a country's routes = own (measured) + others (this assumption).

A planner often knows a route's passengers better than the UN table, so every input can be overridden per country:
    overrides = {"Kuwait": {"others_mix": {"INDIA": 0.40, "EGYPT": 0.10, NOT_TRACKED: 0.15},   # share of passengers
                            "other_rate": 0.15},                    # per non-own passenger (or low/central/high)
                 "United Kingdom": {"own_k": 0.50}}        # own check-ins per passenger, before the season (default: measured)

    mix = load_mix()                          # [departure country x hotel nationality] resident shares
    shares = non_own_shares(mix, names)       # per hotel nationality
    other_mix(mix, "United Kingdom")          # {nationality: share of the UK's residents}, own excluded
    others = other_part(p2p_daily, rates, dates, "central")    # rows of (date, country, nationality, others)
    check_overrides(overrides, countries, nationalities)        # a clear error for a wrong name or share
"""
import numpy as np
import pandas as pd

import config
from stage4_link.regions import nationality_of

OTHER_RATE = {"low": 0.0, "central": 0.096, "high": 0.224}     # hotel arrivals per non-own passenger
LEVELS = ["low", "central", "high"]
NOT_TRACKED = "(not in the hotel data)"     # non-own residents of nationalities the hotel data does not list
DAY = pd.Timedelta(days=1)
OVERRIDE_KEYS = ["own_k", "others_mix", "other_rate"]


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


def non_own_share_of(mix, country, fallback):
    """1 - the share of the country's residents born there; `fallback` when the UN table does not have it."""
    nationality = nationality_of(country)
    if country in mix.index and nationality in mix.columns:
        return 1 - float(mix.at[country, nationality])
    return fallback


def check_overrides(overrides, countries, nationalities):
    """Raise a clear error for a planner override that cannot be right (unknown name, share outside 0-1, ...)."""
    for country, override in overrides.items():
        if country not in countries:
            raise ValueError(f"override for {country!r}: not a departure country in the flight data")
        unknown_keys = set(override) - set(OVERRIDE_KEYS)
        if unknown_keys:
            raise ValueError(f"override for {country!r}: unknown keys {sorted(unknown_keys)}; use {OVERRIDE_KEYS}")
        if "own_k" in override and not 0 <= override["own_k"] <= 1:
            raise ValueError(f"override for {country!r}: own_k must be between 0 and 1 (check-ins per passenger)")
        rate = override.get("other_rate")
        if isinstance(rate, dict):
            if set(rate) != set(LEVELS):
                raise ValueError(f"override for {country!r}: other_rate as a dict needs exactly {LEVELS}")
            rate_values = list(rate.values())
        elif rate is not None:
            rate_values = [rate]
        else:
            rate_values = []
        for value in rate_values:
            if not 0 <= value <= 1:
                raise ValueError(f"override for {country!r}: other_rate must be between 0 and 1 (per passenger)")
        shares = override.get("others_mix", {})
        for nationality, share in shares.items():
            if nationality == nationality_of(country):
                raise ValueError(f"override for {country!r}: others_mix excludes the own nationality (use own_k)")
            if nationality not in nationalities and nationality != NOT_TRACKED:
                raise ValueError(f"override for {country!r}: {nationality!r} is not a hotel nationality "
                                 f"(use {NOT_TRACKED!r} for the rest)")
            if not 0 <= share <= 1:
                raise ValueError(f"override for {country!r}: the share of {nationality!r} must be between 0 and 1")
        if sum(shares.values()) > 1:
            raise ValueError(f"override for {country!r}: others_mix shares add up to more than 1")


def other_rate_of(country, level, overrides):
    """Check-ins per non-own passenger: the planner's, else OTHER_RATE."""
    rate = overrides.get(country, {}).get("other_rate")
    if rate is None:
        return OTHER_RATE[level]
    if isinstance(rate, dict):
        return float(rate[level])
    return float(rate)


def passenger_shares(mix, country, fallback, overrides):
    """{nationality: share of the country's passengers} for the non-own nationalities, NOT_TRACKED included:
    the planner's others_mix, else the UN resident mix."""
    planner_mix = overrides.get(country, {}).get("others_mix")
    if planner_mix is not None:
        return dict(planner_mix)
    shares = other_mix(mix, country)
    listed = sum(shares.values())
    shares[NOT_TRACKED] = max(non_own_share_of(mix, country, fallback) - listed, 0.0)
    return shares


def other_part(p2p_daily, rates, dates, level="central", mix=None, overrides=None):
    """
    Check-ins of OTHER nationalities brought by each country's passengers (the assumption at the top of the file):
        others(c -> n, d) = timed P2P_c(d) x share of n among c's passengers x rate per non-own passenger
    shares and rate: the planner's overrides, else the UN resident mix and OTHER_RATE[level].
    timed P2P uses the country's own next-day share (lam, flight_part.py); no season multiplier (not measurable for
    other nationalities). p2p_daily: [days x countries]; rates: flight_part_rates(...).
    Returns rows of (date, country, nationality, others); NOT_TRACKED holds the residents the hotel data does not list.
    """
    if mix is None:
        mix = load_mix()
    if overrides is None:
        overrides = {}
    dates = pd.DatetimeIndex(dates)
    lam_of_country = rates["table"].dropna(subset=["country"]).set_index("country")["lam"]
    fallback = float(np.median([non_own_share_of(mix, country, np.nan) for country in mix.index]))

    frames = []
    for country in p2p_daily.columns:
        lam = float(lam_of_country.get(country, 0.0))
        passengers = p2p_daily[country]
        landing_today = passengers.reindex(dates).fillna(0.0).to_numpy()
        landing_yesterday = passengers.reindex(dates - DAY).fillna(0.0).to_numpy()
        timed = (1 - lam) * landing_today + lam * landing_yesterday

        shares = passenger_shares(mix, country, fallback, overrides)
        rate = other_rate_of(country, level, overrides)
        for nationality, share in shares.items():
            frames.append(pd.DataFrame({"date": dates, "country": country, "nationality": nationality,
                                        "others": timed * share * rate}))
    return pd.concat(frames, ignore_index=True)
