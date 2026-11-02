"""
Stage 2 - the simple forecasts every flight result is compared with. A model is only worth its complexity
where it beats these. All of them use only what is known on the forecast day (they are built from the same
rows as the model) and multiply by the scheduled seats, like the model.

    same_as_last_year    P2P per seat in the same week last year x seats (the blend where last year is missing)
    recent_blend         average of the same weekday over the last 8 weeks and last year x trend
                         (the row's naive_ratio), x seats
    recent_28_days       P2P per seat over the last 28 days x seats
    same_weekday_8       P2P per seat on the same weekday over the last 8 weeks x seats
    airline_average      the airline's load factor x P2P share from the training period x seats
                         (needs no route history: the baseline for brand-new routes)

    table = all_baselines(rows, profiles)       # one column per baseline, aligned with rows
"""
import pandas as pd


def recent_28_days(rows):
    """P2P per seat over the last 28 days (else the last 91 days, else the last day flown) x seats."""
    ratio = rows["r28"].fillna(rows["r91"]).fillna(rows["r_last"])
    return ratio * rows["seats"]


def same_weekday_8(rows):
    ratio = rows["wd8"].fillna(rows["r28"]).fillna(rows["r91"]).fillna(rows["r_last"])
    return ratio * rows["seats"]


def recent_blend(rows):
    ratio = rows["naive_ratio"].fillna(rows["r28"]).fillna(rows["r91"]).fillna(rows["r_last"])
    return ratio * rows["seats"]


def same_as_last_year(rows):
    """Last year's P2P per seat x this year's seats; the recent blend where last year is missing."""
    last_year = rows["yoy364"] * rows["seats"]
    return last_year.fillna(recent_blend(rows))


def airline_average(rows, profiles):
    """The airline's typical rates x seats; the median airline for an airline new to the data."""
    load_factor = rows["airline"].map(profiles["load_factor"]).fillna(profiles["load_factor"].median())
    p2p_share = rows["airline"].map(profiles["p2p_share"]).fillna(profiles["p2p_share"].median())
    return load_factor * p2p_share * rows["seats"]


def all_baselines(rows, profiles):
    table = pd.DataFrame(index=rows.index)
    table["same as last year"] = same_as_last_year(rows)
    table["recent + last year blend"] = recent_blend(rows)
    table["recent 28 days"] = recent_28_days(rows)
    table["same weekday, 8 weeks"] = same_weekday_8(rows)
    table["airline average"] = airline_average(rows, profiles)
    return table.astype(float)
