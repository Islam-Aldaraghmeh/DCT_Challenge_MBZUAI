"""
Stage 4 - the link: the additive structure. Each nationality's hotel arrivals are split into the part that comes from
its own country's Abu Dhabi flights, and everything else:

    flight_part(n, d) = k_n x season(month of d, region of n) x [ (1 - lam_n) x P2P_c(d) + lam_n x P2P_c(d - 1) ]
    rest(n, d)        = arrivals(n, d) - flight_part(n, d)          (never below 0)

    n = a hotel nationality, c = its own departure country, d = a day, P2P_c = point-to-point passengers from c
    k_n    check-ins per extra passenger, 0-1: the weekday barcode's same-day + next-day rate (weekday_barcode.py).
           It is learned from within-week timing (Tuesday flights -> Tuesday check-ins), which shared demand cannot
           fake. The stage 4 bridge is NOT used here: used as production would use it, it mixed the flight effect
           with shared demand.
    lam_n  the share that checks in the day after landing = 1 - same-day rate / same+next-day rate (0-1)
    season the barcode by season for the regions where it varies (season_multipliers.py); 1 elsewhere
Only OWN nationalities are in the flight part: other nationalities on a country's flights (an Indian resident of
Kuwait) cannot be measured (other_nationalities.py), so they stay inside the rest, and a planner who knows a route's
passengers can add them to a scenario as their own number. Nothing assumed sits inside a model's output.
DOMESTIC has no flight part: all its arrivals are the rest.

A country with no measured nationality (new to the data, or a hotel market with no flights of its own, 8 Nov) gets
the simplest robust rule, not a model: k and the next-day share of the MEDIAN of the measured markets in its region (regions.py covers every country), marked
source = "region median" and shown as borrowed. Tested 7 Nov 2026 on six held-out countries: the region median beat
attribute-similarity weighting and all-country similarity for P2P per seat, and nothing better exists for k.

Training subtracts the flight part of the flights that actually flew (history: no leakage) and the hotel
arrivals model learns the rest.
2022 has no daily flights, only monthly totals: they are spread evenly over each month's days (p2p_history), so the rest
means the same thing in every year. Without it the 2022 rest was full arrivals and the rest model learned a false
decline (bias -2.3%; with it +0.9% and slightly better at every monthly level, 5 back-test dates).
A forecast adds back the flight part of the flight model's FORECAST P2P; a scenario changes only that part.
Tested before it was built (4 Nov 2026): no accuracy cost; with correct flights the UK's daily error falls 25.7 -> 19.1.
Richer versions of k (lags 0-3, a weekend split, each market's own seasons) did not do better.

    rates = flight_part_rates(flights, hotel, end)        # k, lam per nationality + the season table
    part = flight_part(p2p_daily, rates, dates)            # [dates x nationality] check-ins from own-country flights
    grid, report = rest_grid(hotel, p2p_daily, rates)      # the hotel grid with arrivals replaced by the rest
    history = p2p_history(flights)                         # daily P2P per country incl. 2022 (from monthly totals)
    rates = rates_with_borrowed_countries(rates, p2p_daily.columns)   # a row for every new country (region median)
"""
import numpy as np
import pandas as pd

from stage1_load.load_flights import load_raw
from stage4_link.country_p2p import country_daily_p2p
from stage4_link.regions import HOTEL_MARKETS, canonical_name, own_countries, region_of
from stage4_link.season_multipliers import month_table, season_multipliers
from stage4_link.weekday_barcode import weekday_rates

DAY = pd.Timedelta(days=1)


def flight_part_rates(flights, hotel, end):
    """
    Everything the flight part needs, measured on data up to `end`:
        table    one row per nationality with an own departure country: country, region, k, lam
        seasons  [month x region] multiplier of k
    """
    weekday = weekday_rates(flights, hotel, end=end).astype(float)
    same_and_next_day = weekday["rate_01"]
    same_day = weekday["rate"]

    table = pd.DataFrame(index=weekday.index)
    table["k"] = same_and_next_day.clip(0, 1)
    next_day_share = 1 - same_day / same_and_next_day.where(same_and_next_day > 0)
    table["lam"] = next_day_share.clip(0, 1).fillna(0.0)

    daily = country_daily_p2p(flights)
    own = own_countries(daily.columns, set(table.index))
    table["country"] = pd.Series(own).reindex(table.index)
    table["region"] = [region_of(name) for name in table.index]
    table["source"] = "measured"
    seasons = month_table(season_multipliers(flights, hotel, end=end))
    return {"table": table, "seasons": seasons, "end": pd.Timestamp(end)}


def rates_with_borrowed_countries(rates, countries):
    """
    The rates with one extra row per departure country in `countries` that has no measured nationality
    (a country new to the data): nationality = its name, k and lam = the median of the measured markets of its
    region, source = "region median". Measured rows are untouched; a country already in the table is skipped.
    """
    table = rates["table"]
    if "source" not in table.columns:
        table = table.assign(source="measured")
    measured = table[(table["source"] == "measured") & (table["k"] > 0)]
    known_countries = set(table["country"].dropna())
    new_rows = {}
    for country in countries:
        if country in known_countries:
            continue
        nationality = canonical_name(country)
        if nationality in table.index:
            continue                                        # measured already
        region = region_of(country)
        same_region = measured[measured["region"] == region]
        if len(same_region) == 0:
            same_region = measured                          # no market in the region: all markets (regions.py should prevent this)
        source = "region median"
        if nationality in HOTEL_MARKETS:
            # a hotel market with no flights of its own (e.g. Australia): its k could never be measured by the
            # weekday barcode, so it borrows like a new country; its hotel series still carries its rest forecast
            source = "region median (own market, no flights to measure)"
        new_rows[nationality] = {"k": float(same_region["k"].median()), "lam": float(same_region["lam"].median()),
                                 "country": country, "region": region, "source": source}
    if not new_rows:
        return {**rates, "table": table}
    extra = pd.DataFrame.from_dict(new_rows, orient="index")
    combined = pd.concat([table, extra])
    combined.index.name = table.index.name                  # "series": concat drops the name
    return {**rates, "table": combined}


def p2p_2022_from_monthly():
    """[days of 2022 x countries] P2P: the flight file's 2022 monthly totals per country, spread evenly over each
    month's days (no weekday shape: it only has to get the level right for the year-ago features)."""
    raw = load_raw()
    raw = raw.assign(Date=pd.to_datetime(raw["Date"]))
    monthly = raw[raw["Date"] < "2023-01-01"]
    monthly = monthly.groupby(["Date", "Departure Country Name"])["Total P2P"].sum().unstack().fillna(0.0)
    days = pd.date_range("2022-01-01", "2022-12-31")
    per_day = monthly.reindex(days.to_period("M").to_timestamp()).set_axis(days)
    return per_day.div(days.days_in_month, axis=0).fillna(0.0)


def p2p_history(flights):
    """[days x countries] P2P per country for the rest series: daily flights from 2023, 2022 from monthly totals."""
    daily = country_daily_p2p(flights)
    early = p2p_2022_from_monthly().reindex(columns=daily.columns).fillna(0.0)
    early = early[early.index < daily.index.min()]
    return pd.concat([early, daily]).sort_index()


def flight_part(p2p_daily, rates, dates):
    """
    [dates x nationality] check-ins from own-country flights, for any daily P2P table [days x countries]
    (actual flights for the past, the flight model's forecast for the future). The day before each date must be in
    p2p_daily too (the next-day share uses it); a missing day counts as 0 passengers.
    """
    dates = pd.DatetimeIndex(dates)
    table, seasons = rates["table"], rates["seasons"]
    part = pd.DataFrame(0.0, index=dates, columns=table.index)
    for nationality, row in table.iterrows():
        if row["k"] <= 0 or pd.isna(row["country"]):
            continue
        if row["country"] not in p2p_daily.columns:
            continue                                    # a borrowed country with no column here (e.g. the history)
        passengers = p2p_daily[row["country"]]
        landing_today = passengers.reindex(dates).fillna(0.0).to_numpy()
        landing_yesterday = passengers.reindex(dates - DAY).fillna(0.0).to_numpy()
        timed = (1 - row["lam"]) * landing_today + row["lam"] * landing_yesterday
        multiplier = np.ones(len(dates))
        if row["region"] in seasons.columns:
            multiplier = seasons[row["region"]].reindex(dates.month).to_numpy()
        part[nationality] = row["k"] * multiplier * timed
    return part


def as_long(wide, value_name):
    """[dates x series] -> rows of (series, date, value)."""
    long = wide.stack().rename(value_name).reset_index()
    long.columns = ["date", "series", value_name]
    return long[["series", "date", value_name]]


def rest_grid(hotel, p2p_daily, rates):
    """
    The hotel grid with arrivals replaced by the rest (arrivals - flight part, never below 0), for training the hotel
    arrivals model. Also returns the per-row flight part actually removed (after the clip) and a short report.
    """
    dates = pd.DatetimeIndex(sorted(hotel["date"].unique()))
    own = as_long(flight_part(p2p_daily, rates, dates), "flight_part")
    grid = hotel.merge(own, on=["series", "date"], how="left")
    grid["flight_part"] = grid["flight_part"].fillna(0.0)

    rest = grid["arrivals"] - grid["flight_part"]
    published = grid["observed"] == 1
    clipped = (rest < 0) & published
    grid["flight_part_removed"] = np.minimum(grid["flight_part"], grid["arrivals"])
    grid["arrivals"] = rest.clip(lower=0)

    international = grid["series"] != "DOMESTIC"
    international_arrivals = hotel.loc[(hotel["observed"] == 1) & (hotel["series"] != "DOMESTIC"), "arrivals"].sum()
    report = {
        "flight part share of international arrivals %":
            100 * grid.loc[published & international, "flight_part_removed"].sum() / international_arrivals,
        "published international days clipped at 0 %": 100 * clipped[international].sum() / (published & international).sum(),
    }
    return grid.drop(columns=["flight_part"]), report


def contribution(arrivals, flight_part_values, series, regions, by_month=None):
    """
    How much of hotel arrivals the flight part is. Inputs are aligned arrays (one value per series-day).
    Returns one table: share % per nationality, per region, and for all international and all arrivals.
    """
    frame = pd.DataFrame({"series": series, "region": regions, "arrivals": arrivals, "flight part": flight_part_values})
    rows = {}
    international = frame[frame["series"] != "DOMESTIC"]
    rows[("all", "all arrivals (incl. residents)")] = frame[["arrivals", "flight part"]].sum()
    rows[("all", "all international")] = international[["arrivals", "flight part"]].sum()
    for region, part in international.groupby("region"):
        rows[("region", region)] = part[["arrivals", "flight part"]].sum()
    for nationality, part in international.groupby("series"):
        rows[("nationality", nationality)] = part[["arrivals", "flight part"]].sum()
    table = pd.DataFrame(rows).T
    table.index.names = ["level", "name"]
    table["flight part %"] = 100 * table["flight part"] / table["arrivals"]
    return table
