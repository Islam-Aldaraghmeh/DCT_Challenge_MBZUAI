"""
Stage 4 - the link: real route launches and exits, the third, independent check of the conversion rates.

When a route starts or stops, its country's P2P changes by tens to hundreds of passengers a day for reasons
that have nothing to do with hotel demand. For every such event, compare 8 weeks after vs 8 weeks before:
    x = the COUNTRY's net P2P change per day (so passengers who moved to its other routes do not count as lost)
    y = the own nationality's hotel arrivals change per day
both with last year's after/before ratio removed (the season). Events of one country within 14 days are merged
into one (a "swap" when launches and exits mix). Noise: the same y at 60 ordinary dates of the country (none
within 90 days of an event) gives each event's standard error. The pooled rate is the precision-weighted slope
of y on x through the origin (bootstrap over events for its range). Placebo: every event moved by +-26 weeks.

These measure the response to a WHOLE route change (its passengers, marketing, packages); the bridge and the
weekday barcode measure one more passenger on a route that exists. If they agree on average, the rate table can
be used for the route changes a planner makes.

    result = load_route_events()   # cached: stage4/route_events
"""
import numpy as np
import pandas as pd

import cache
from stage1_load.load_flights import load_flights
from stage1_load.load_hotels import load_test, load_train
from stage4_link.combine_rates import load_rate_table
from stage4_link.regions import nationality_of

START = pd.Timestamp("2023-03-01")    # event dates from ...
END = pd.Timestamp("2026-01-01")      # ... to
WINDOW = 56                           # days before / after an event
GAP = 60                              # a route idle this long and flying again = an exit + a launch
MIN_P2P = 20                          # a route's P2P per day over the window, to count as an event
MERGE = 14                            # events of one country within 14 days of the first = one event
N_ORDINARY = 60                       # ordinary dates per country for the noise
AWAY_FROM_EVENTS = 90                 # ordinary dates are this far from any event of the country
PLACEBO_WEEKS = 26
BOOTSTRAP_DRAWS = 2000
SEED = 0
DAY = pd.Timedelta(days=1)
YEAR = 364 * DAY


def window_change(daily, t):
    """
    For every column of a daily table: mean over the WINDOW days from t - mean over the WINDOW days before t,
    the before-mean first scaled by last year's after/before ratio (clipped 0.5-2) when a full year of history
    precedes the before-window. Returns one value per column.
    """
    window = WINDOW * DAY
    after = daily.loc[t:t + window - DAY].mean()
    before = daily.loc[t - window:t - DAY].mean()
    if t - window - YEAR < daily.index.min():
        return after - before
    after_last_year = daily.loc[t - YEAR:t + window - DAY - YEAR].mean()
    before_last_year = daily.loc[t - window - YEAR:t - DAY - YEAR].mean()
    seasonal_ratio = (after_last_year / before_last_year.where(before_last_year > 0)).clip(0.5, 2).fillna(1.0)
    return after - before * seasonal_ratio


def daily_tables(flights, hotel):
    """P2P per route, flying flag per route, P2P per country [days x ...]; own-nationality arrivals [days x
    nationality] on published days; the country of every route."""
    flown = flights[flights["operational"] == 1]
    days = pd.date_range(flights["date"].min(), flights["date"].max(), freq="D")
    p2p = flown.pivot_table(index="date", columns="route", values="p2p", aggfunc="sum").reindex(days).fillna(0.0)
    flying = flown.pivot_table(index="date", columns="route", values="operational", aggfunc="max")
    flying = flying.reindex(days).fillna(0).astype(bool)
    country = flown.drop_duplicates("route").set_index("route")["country"]
    country_p2p = p2p.T.groupby(country).sum().T
    published = hotel[(hotel["observed"] == 1) & (hotel["series"] != "DOMESTIC")]
    arrivals = published.pivot_table(index="date", columns="series", values="arrivals").asfreq("D")
    return {"p2p": p2p, "flying": flying, "country": country, "country_p2p": country_p2p, "arrivals": arrivals}


def raw_events(p2p, flying):
    """One row per launch / exit: route, date, kind, own = the route's P2P per day in the window that defines it
    (negative for an exit). A route's flying spells are separated by at least GAP idle days."""
    rows = []
    for route in p2p.columns:
        flown_days = flying.index[flying[route].to_numpy()]
        if len(flown_days) == 0:
            continue
        idle = (np.diff(flown_days.to_numpy()) / np.timedelta64(1, "D")).astype(int) - 1
        breaks = np.flatnonzero(idle >= GAP)
        spell_starts = np.concatenate([[0], breaks + 1])
        spell_ends = np.concatenate([breaks, [len(flown_days) - 1]])
        for start, end in zip(spell_starts, spell_ends):
            first = flown_days[start]
            stop = flown_days[end] + DAY                     # the first day without the route
            launch_p2p = p2p[route].loc[first:first + WINDOW * DAY - DAY].mean()
            if START <= first <= END and launch_p2p >= MIN_P2P:
                rows.append({"route": route, "date": first, "kind": "launch", "own": launch_p2p})
            exit_p2p = p2p[route].loc[stop - WINDOW * DAY:stop - DAY].mean()
            if START <= stop <= END and exit_p2p >= MIN_P2P:
                rows.append({"route": route, "date": stop, "kind": "exit", "own": -exit_p2p})
    return pd.DataFrame(rows).sort_values(["date", "route"]).reset_index(drop=True)


def merged_events(raw, country):
    """Events of one country within MERGE days of a cluster's first event -> one event at the largest member's
    date; kind 'swap' when launches and exits mix."""
    events = raw.assign(country=raw["route"].map(country)).sort_values(["country", "date"])
    clusters = []
    for _, part in events.groupby("country"):
        current = []
        for _, event in part.iterrows():
            if current and (event["date"] - current[0]["date"]).days > MERGE:
                clusters.append(current)
                current = []
            current.append(event)
        clusters.append(current)

    merged = []
    for cluster in clusters:
        largest = max(cluster, key=lambda event: abs(event["own"]))
        kinds = {event["kind"] for event in cluster}
        if len(kinds) == 1:
            kind = kinds.pop()
        else:
            kind = "swap"
        merged.append({"country": largest["country"], "date": largest["date"], "kind": kind,
                       "routes": [event["route"] for event in cluster]})
    return merged


def ordinary_dates(raw, country, one_country):
    """Up to N_ORDINARY evenly spread dates of the country, none within AWAY_FROM_EVENTS days of its events."""
    days = pd.date_range(START, END, freq="D")
    keep = np.ones(len(days), bool)
    for event_date in raw.loc[raw["route"].map(country) == one_country, "date"]:
        keep = keep & (np.abs((days - event_date).days) > AWAY_FROM_EVENTS)
    days = days[keep]
    if len(days) < 10:
        return days[:0]
    picks = np.unique(np.linspace(0, len(days) - 1, N_ORDINARY).round().astype(int))
    return days[picks]


def country_events(tables, raw):
    """One row per merged event with a hotel series: x, y, se (see the top of the file), gross = the event's
    routes' own change."""
    arrivals, country = tables["arrivals"], tables["country"]
    noise, rows = {}, []
    for event in merged_events(raw, country):
        one_country = event["country"]
        nationality = nationality_of(one_country)
        if nationality not in arrivals.columns:
            continue
        if one_country not in noise:
            dates = ordinary_dates(raw, country, one_country)
            if len(dates):
                changes = [window_change(arrivals[[nationality]], d).iloc[0] for d in dates]
                noise[one_country] = float(np.std(changes))
            else:
                noise[one_country] = np.nan
        if not np.isfinite(noise[one_country]) or noise[one_country] <= 0:
            continue
        rows.append({
            "country": one_country, "nationality": nationality, "date": event["date"], "kind": event["kind"],
            "routes": len(event["routes"]),
            "gross": float(window_change(tables["p2p"][event["routes"]], event["date"]).sum()),
            "x": float(window_change(tables["country_p2p"][[one_country]], event["date"]).iloc[0]),
            "y": float(window_change(arrivals[[nationality]], event["date"]).iloc[0]),
            "se": noise[one_country],
        })
    return pd.DataFrame(rows)


def slope_per_100(x, y, w):
    """100 x the weighted slope of y on x through the origin."""
    return 100 * (w * x * y).sum() / (w * x ** 2).sum()


def pooled_rate(events, draws=BOOTSTRAP_DRAWS, seed=SEED):
    """Hotel arrivals per 100 extra P2P: precision-weighted slope, and its 90% range from resampled events."""
    x = events["x"].to_numpy(float)
    y = events["y"].to_numpy(float)
    w = 1 / events["se"].to_numpy(float) ** 2
    rng = np.random.default_rng(seed)
    resampled = []
    for _ in range(draws):
        pick = rng.integers(0, len(x), len(x))
        resampled.append(slope_per_100(x[pick], y[pick], w[pick]))
    return float(slope_per_100(x, y, w)), float(np.percentile(resampled, 5)), float(np.percentile(resampled, 95))


def implied_rate(events, rate_per_passenger):
    """What a rate table predicts for the same events, pooled with the same weights (per 100 passengers)."""
    rate = events["nationality"].map(rate_per_passenger)
    has_rate = rate.notna()
    weight = (1 / events["se"] ** 2) * events["x"] ** 2
    return float(100 * (weight * rate)[has_rate].sum() / weight[has_rate].sum())


def placebo_events(tables, raw, events, weeks=PLACEBO_WEEKS):
    """Every event moved by +-weeks (moved dates within WINDOW days of a real event of the country dropped)."""
    arrivals, country = tables["arrivals"], tables["country"]
    last = arrivals.index.max() - WINDOW * DAY
    out = {}
    for label, shift in [(f"+{weeks} weeks", pd.Timedelta(weeks=weeks)), (f"-{weeks} weeks", -pd.Timedelta(weeks=weeks))]:
        rows = []
        for _, event in events.iterrows():
            t = event["date"] + shift
            real_dates = raw.loc[raw["route"].map(country) == event["country"], "date"]
            too_close = (np.abs((real_dates - t).dt.days) <= WINDOW).any()
            if not (START <= t <= min(END, last)) or too_close:
                continue
            rows.append({"country": event["country"], "nationality": event["nationality"], "date": t,
                         "kind": event["kind"],
                         "x": float(window_change(tables["country_p2p"][[event["country"]]], t).iloc[0]),
                         "y": float(window_change(arrivals[[event["nationality"]]], t).iloc[0]),
                         "se": event["se"]})
        out[label] = pd.DataFrame(rows)
    return out


def load_route_events(force=False):
    def build():
        hotel = pd.concat([load_train(), load_test()], ignore_index=True)
        tables = daily_tables(load_flights(), hotel)
        raw = raw_events(tables["p2p"], tables["flying"])
        events = country_events(tables, raw)
        rates = load_rate_table()
        result = {
            "events": len(events),
            "launches": int((events["kind"] == "launch").sum()),
            "exits": int((events["kind"] == "exit").sum()),
            "countries": events["country"].nunique(),
            "measured": pooled_rate(events),
            "rate table (same weights)": {level: implied_rate(events, rates[level]) for level in ["low", "central", "high"]},
            "bridge (same weights)": implied_rate(events, rates["bridge"]),
            "weekday (same weights)": implied_rate(events, rates["weekday"]),
            "by kind": {},
            "placebo": {},
            "table": events,
        }
        for kind in ["exit", "launch"]:
            if (events["kind"] == kind).sum() >= 5:
                result["by kind"][kind] = pooled_rate(events[events["kind"] == kind])
        for label, moved in placebo_events(tables, raw, events).items():
            if len(moved) >= 5:
                result["placebo"][label] = pooled_rate(moved)[0]
        return result
    return cache.cached("stage4/route_events", build, force=force)
