"""
Backend - the four stress tests on the Evals page: the challenge statement's "new situation" questions, each as
one number of ours next to one simple baseline, both scored on the same held-out back-tests.

    cards = stress_tests(workspace)      # cached next to the back-tests; four dicts {key, question, ours, baseline}

The baselines are what a planner would do by hand with last year's numbers:
    new country    the best lookup rule (the region's typical route), from the held-out-country test of 7 Nov
    seats added    last year's passengers on the route (reading history, ignoring the seat change)
    seats cut      the same
    better market  the fuller planes: last year's load factor of each market (the Moscow trap: full of connecting
                   passengers); any rule that ignores who stays is a coin flip, any rule that uses last year's
                   staying passengers per seat is within a point of the model (94% vs 95%: ordering barely moves)
    top five       last year's staying passengers per seat: 4.1 of 5 against the model's 4.6 (fuller planes: 0.4)
Last year's RATE x this year's seats (the back-tests' standard baseline) is NOT the one shown on the seat cards:
it knows the schedule and lands within a point of the model on seat changes. Both facts are for the Q&A.
"""
import itertools

import pandas as pd

import cache
from Backend import decision_metrics

SEATS_UP = 1.2                 # a route-month counts as "seats added" at 20% or more seats than the same month a year earlier
SEATS_CUT = 0.8                # ... and as "seats cut" at 20% or fewer
YEAR = 364                     # days: last year's same weekday
TOP = 5                        # the top-5 metric: how many of the forecast's five best markets were really in the top five
HELD_OUT_COUNTRIES = {"ours": 25.6, "best_lookup": 46.0}      # the 7 Nov test (Backend/examples.py held_out_countries_example)


def wmape(part, column):
    return 100 * float((part[column] - part["actual"]).abs().sum() / part["actual"].sum())


def route_months(scored, flights):
    """Scored route-days summed per (forecast date, route, month), with this month's seats, last year's seats and
    last year's passengers on the same days a year earlier."""
    flown = flights[flights["operational"] == 1][["route", "date", "seats", "p2p"]]
    rows = scored.merge(flown[["route", "date", "seats"]], on=["route", "date"], how="left")
    last_year = flown.assign(date=flown["date"] + pd.Timedelta(days=YEAR)).rename(columns={"p2p": "last_year"})
    rows = rows.merge(last_year[["route", "date", "last_year"]], on=["route", "date"], how="left")
    rows["month"] = rows["date"].dt.to_period("M")
    months = rows.groupby(["forecast_date", "route", "month"]).agg(
        actual=("actual", "sum"), model=("model", "sum"), last_year=("last_year", "sum"), seats=("seats", "sum")).reset_index()
    seats_ly = flown.assign(month=flown["date"].dt.to_period("M")).groupby(["route", "month"])["seats"].sum().rename("seats_ly").reset_index()
    seats_ly["month"] = seats_ly["month"] + 12
    months = months.merge(seats_ly, on=["route", "month"], how="left")
    months = months[(months["actual"] > 0) & months["seats_ly"].notna()]
    months["ratio"] = months["seats"] / months["seats_ly"]
    return months


def pick_by_rule(scored, flights, seats, rule):
    """Share of market pairs where a hand rule computed on the same window a year earlier (rule: frame of last
    year's country totals -> a number per country) agrees with the actual passengers per seat on who is higher."""
    actual = decision_metrics.rates_by_unit(scored, seats, "country")[["forecast_date", "country", "actual_rate"]]
    flown = flights[flights["operational"] == 1]
    windows = scored.groupby("forecast_date")["date"].agg(["min", "max"]).reset_index()
    parts = []
    for _, window in windows.iterrows():
        last_year = flown[(flown["date"] >= window["min"] - pd.Timedelta(days=YEAR)) & (flown["date"] <= window["max"] - pd.Timedelta(days=YEAR))]
        totals = last_year.groupby("country").agg(seats=("seats", "sum"), pax=("pax", "sum"), p2p=("p2p", "sum")).reset_index()
        totals["forecast_date"] = window["forecast_date"]
        totals["rule"] = rule(totals)
        parts.append(totals[["forecast_date", "country", "rule"]])
    table = actual.merge(pd.concat(parts), on=["forecast_date", "country"])
    hits, in_top = [], []
    for _, part in table.groupby("forecast_date"):
        by_country = part.set_index("country")
        for a, b in itertools.combinations(by_country.index, 2):
            rule_a, rule_b = by_country.at[a, "rule"], by_country.at[b, "rule"]
            actual_a, actual_b = by_country.at[a, "actual_rate"], by_country.at[b, "actual_rate"]
            if rule_a == rule_b or actual_a == actual_b:
                continue
            hits.append((rule_a > rule_b) == (actual_a > actual_b))
        top_by_rule = set(part.nlargest(TOP, "rule")["country"])
        top_actual = set(part.nlargest(TOP, "actual_rate")["country"])
        in_top.append(len(top_by_rule & top_actual))
    return {"pairs": len(hits), "hit_pct": 100 * float(sum(hits)) / len(hits), "mean_in_top": float(sum(in_top)) / len(in_top)}


def stress_tests(workspace):
    dates = workspace.backtests["dates"]
    name = f"evaluation/stress_tests_{dates[0].date()}_to_{dates[-1].date()}_{len(dates)}dates"

    def build():
        scored = workspace.backtests["scored"]["flights"]
        seats = workspace.flights[["route", "date", "seats"]]
        months = route_months(scored, workspace.flights)
        up = months[months["ratio"] >= SEATS_UP]
        cut = months[months["ratio"] <= SEATS_CUT]

        markets_model = decision_metrics.pick_better(decision_metrics.rates_by_unit(scored, seats, "country"), "country")
        fuller_planes = pick_by_rule(scored, workspace.flights, seats, lambda totals: totals["pax"] / totals["seats"])
        staying_per_seat = pick_by_rule(scored, workspace.flights, seats, lambda totals: totals["p2p"] / totals["seats"])
        top_model, _ = decision_metrics.top_and_regret(decision_metrics.rates_by_unit(scored, seats, "country"), "country")

        def pair(ours_value, ours_label, baseline_value, baseline_label):
            return {"ours": {"value": ours_value, "label": ours_label}, "baseline": {"value": baseline_value, "label": baseline_label}}

        return [
            {"key": "launch", "question": "A new route opens from a country that did not fly to Abu Dhabi before",
             "pairs": [pair(f"{HELD_OUT_COUNTRIES['ours']:.1f}%", "error, six countries hidden from the model",
                           f"{HELD_OUT_COUNTRIES['best_lookup']:.0f}%", "the region's typical route")]},
            {"key": "seats", "question": "Airlines add seats through larger aircraft or extra flights",
             "pairs": [pair(f"{wmape(up, 'model'):.1f}%", f"error, {len(up):,} route-months with 20%+ more seats",
                           f"{wmape(up, 'last_year'):.1f}%", "last year's passengers")]},
            {"key": "exit", "question": "An airline runs fewer flights on a route",
             "pairs": [pair(f"{wmape(cut, 'model'):.1f}%", f"error, {len(cut):,} route-months with 20%+ fewer seats",
                           f"{wmape(cut, 'last_year'):.1f}%", "last year's passengers")]},
            {"key": "top", "question": "Which countries bring the most hotel guests per available seat",
             "pairs": [pair(f"{markets_model['hit_pct']:.0f}%", f"picked the better of two markets, {markets_model['pairs']:,} pairs",
                           f"{fuller_planes['hit_pct']:.0f}%", "picking the fuller planes (last year's load factor)"),
                       pair(f"{top_model['mean_in_top']:.1f} of 5", "of its top five markets really in the top five",
                           f"{staying_per_seat['mean_in_top']:.1f} of 5", "ranking by last year's staying passengers per seat")]},
        ]

    return cache.cached(name, build)
