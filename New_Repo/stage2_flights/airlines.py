"""
Airline profiles measured from the data (no outside labels): how full each airline's flights are and how many
of its passengers end their trip in Abu Dhabi, over the training period only.

    profiles = airline_profiles(flights, train_end)
    load_factor, p2p_share = fallback_rates(profiles, "Wizz Air Abu Dhabi")

Used when a route has no history of its own (a new route): it starts from its airline's typical rates.
An airline new to the data gets the median airline's rates (the planner can override both with the
load-factor and transfer-share levers).

What the data shows: Etihad is the one airline whose passengers mostly connect onward (P2P share ~0.26);
almost every other airline is ~0.8-1.0. That difference is why the airline matters, and it is measured here
rather than assumed.
"""
import pandas as pd


def airline_profiles(flights, train_end, exclude_routes=()):
    """
    One row per airline, from flown days up to train_end, without the excluded (held-out) routes:
        routes, days_flown, seats, pax, p2p
        load_factor = pax / seats        (seat-weighted: big flights count more)
        p2p_share   = p2p / pax          (passenger-weighted)
    """
    flown = flights[(flights["operational"] == 1) & (flights["date"] <= pd.Timestamp(train_end))]
    flown = flown[~flown["route"].isin(exclude_routes)]

    profiles = flown.groupby("airline").agg(
        routes=("route", "nunique"),
        days_flown=("date", "size"),
        seats=("seats", "sum"),
        pax=("pax", "sum"),
        p2p=("p2p", "sum"),
    )
    profiles["load_factor"] = profiles["pax"] / profiles["seats"]
    profiles["p2p_share"] = profiles["p2p"] / profiles["pax"]
    return profiles.sort_values("p2p", ascending=False)


def fallback_rates(profiles, airline):
    """(load_factor, p2p_share) for a route with no history: its airline's, or the median airline's."""
    if airline in profiles.index:
        row = profiles.loc[airline]
        return float(row["load_factor"]), float(row["p2p_share"])

    return float(profiles["load_factor"].median()), float(profiles["p2p_share"].median())
