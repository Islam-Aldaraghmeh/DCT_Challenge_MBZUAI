"""
Backend - one worked example per challenge question on the Evals page: a real case from the cached back-tests or
measurements, scored exactly as the page's number was, so a reader can see how the number was obtained.
Each example is a dict: title, date (the forecast date it was made at), sentence, chart (labelled points with
forecast / actual and sometimes a third series), table, note (the honest context: how typical the case is).

Picking rule, fixed here: where a "best case" is shown (the launch), the note gives the median over all cases.
"""
import numpy as np
import pandas as pd

from Backend import paths  # noqa: F401  (puts src/ on sys.path)
from Backend import measurements

MIN_PASSENGERS = 30
MIN_MONTHS = 5
BIG_ROUTE = 300


def monthly(part, columns):
    m = part.assign(month=part["date"].dt.to_period("M")).groupby("month")[columns].sum()
    return m[m["actual"] > 0]


def wmape(model, actual):
    return 100 * float((model - actual).abs().sum() / actual.sum())


def points(m, columns, labels):
    return [{"label": str(month), **{labels[c]: round(float(m.at[month, c])) for c in columns}} for month in m.index]


def launch_stats(scored, flights):
    """(number of launches the back-tests saw, best monthly error %, median monthly error %)."""
    flown = flights[flights["operational"] == 1]
    first_day = flown.groupby("route")["date"].min()
    errors = []
    for forecast_date, part in scored.groupby("forecast_date"):
        forecast_date = pd.Timestamp(forecast_date)
        for route, one in part.groupby("route"):
            first = first_day.get(route)
            if first is None or first <= forecast_date:
                continue
            m = monthly(one, ["actual", "model"])
            flying_days = one[one["actual"] > 0]["date"].nunique()
            if len(m) < 3 or flying_days == 0 or one["actual"].sum() / flying_days < MIN_PASSENGERS:
                continue
            errors.append(wmape(m["model"], m["actual"]))
    if not errors:
        return 0, float("nan"), float("nan")
    return len(errors), float(min(errors)), float(np.median(errors))


def launch_example(scored, flights):
    """A route launched after the forecast date (never seen by the model): monthly forecast vs actual over its first
    months. The best case by monthly error among launches with MIN_MONTHS months and 100+ passengers a day; the note
    gives the median over every launch the back-tests saw."""
    flown = flights[flights["operational"] == 1]
    first_day = flown.groupby("route")["date"].min()
    cases = []
    for forecast_date, part in scored.groupby("forecast_date"):
        forecast_date = pd.Timestamp(forecast_date)
        for route, one in part.groupby("route"):
            first = first_day.get(route)
            if first is None or first <= forecast_date:
                continue
            m = monthly(one, ["actual", "model"])
            flying_days = one[one["actual"] > 0]["date"].nunique()
            if len(m) < 3 or flying_days == 0 or one["actual"].sum() / flying_days < MIN_PASSENGERS:
                continue
            cases.append({"date": forecast_date, "route": route, "launch": first, "months": len(m), "per_day": one["actual"].sum() / flying_days,
                          "error": wmape(m["model"], m["actual"]), "m": m})
    if not cases:
        return None
    median = float(np.median([c["error"] for c in cases]))
    good = [c for c in cases if c["months"] >= MIN_MONTHS and c["per_day"] >= 100] or cases
    best = min(good, key=lambda c: c["error"])
    # a realistic case rather than the best: the launch whose error is closest to half the median
    shown = min(good, key=lambda c: abs(c["error"] - median / 2))
    city, airline = shown["route"].split(" | ")[1], shown["route"].split(" | ")[2]
    return {"title": f"{city} ({airline}): a route launched {shown['launch'].date()}, forecast made {shown['date'].date()}",
            "date": str(shown["date"].date()),
            "sentence": f"The forecast was made {(shown['launch'] - shown['date']).days} days before the first flight, with no history of the route. "
                        f"Over its first {shown['months']} months the monthly error was {shown['error']:.1f}%.",
            "chart": {"points": points(shown["m"], ["model", "actual"], {"model": "forecast", "actual": "actual"}), "series": ["forecast", "actual"]},
            "table": None,
            "note": f"A typical good case, not the best: of the {len(cases)} launches the back-tests saw, the best was {best['error']:.1f}% "
                    f"({best['route'].split(' | ')[1]}) and the median monthly error is {median:.0f}%."}


def held_out_countries_example():
    """The 7 Nov test: six countries' flights hidden from the model, their passengers per seat forecast by five rules."""
    rows = [["A: the model's cold-start path", "25.6%", "-0.7%"], ["B: model + country attributes", "23.6%", "+2.5%"],
            ["C: similarity lookup", "71.0%", "+16.5%"], ["D: region median", "46.0%", "+29.8%"], ["E: the airline's other routes", "65.1%", "-11.6%"]]
    return {"title": "Six countries hidden from the model (Germany, Italy, Kazakhstan, Kuwait, Poland, Turkey)",
            "date": "2025-07-31",
            "sentence": "Each country's flights were removed from everything the model learns from, then its routes were forecast as new. "
                        "Pooled over the six, the model's cold-start path missed by 25.6%; the lookup rules missed by 46 to 71%.",
            "chart": {"points": [{"label": r[0].split(":")[0], "error": float(r[1].rstrip("%"))} for r in rows], "series": ["error"]},
            "table": {"columns": ["rule", "error (WMAPE)", "bias"], "rows": rows},
            "note": "Measured 7 Nov; the conversion rate of a country new to the hotel data has no measured alternative to the region's median."}


def exit_example(events, winter=False):
    """A real route exit: the country's passengers a day before vs after, and its nationality's hotel arrivals."""
    exits = events[events["kind"] == "exit"].copy()
    if winter:
        exits = exits[exits["date"].dt.month.isin([11, 12, 1, 2])]
    exits["agree"] = (exits["x"] * exits["y"] > 0) & (exits["y"].abs() > exits["se"])
    clear = exits[exits["agree"] & (exits["x"] < -50)].sort_values("x")
    if clear.empty:
        return None
    e = clear.iloc[0]
    per_100 = 100 * e["y"] / e["x"]
    return {"title": f"{e['country']}: a route exit on {e['date'].date()}" + (" (winter)" if winter else ""),
            "date": str(e["date"].date()),
            "sentence": f"The country's passengers fell by {abs(e['x']):.0f} a day (8 weeks after vs before, season removed); "
                        f"{e['nationality'].title()} hotel arrivals fell by {abs(e['y']):.0f} a day (+-{e['se']:.0f}), {per_100:.0f} per 100 passengers.",
            "chart": {"points": [{"label": "passengers a day", "change": round(float(e["x"]))}, {"label": "hotel arrivals a day", "change": round(float(e["y"]))}], "series": ["change"]},
            "table": {"columns": ["country", "date", "routes", "passengers a day", "hotel arrivals a day", "standard error"],
                      "rows": [[e["country"], str(e["date"].date()), str(int(e["routes"])), f"{e['x']:+.0f}", f"{e['y']:+.0f}", f"{e['se']:.0f}"]]},
            "note": f"One of {len(exits)} exits; the pooled rate over all events is the number quoted on the card. A single event carries its standard error."}


def seat_increase_example(flights, end):
    """A route-month with 1.5-2x the seats of a year earlier, scored by difference in differences: the arithmetic."""
    m = measurements.route_months(flights, end)
    last = m[["route", "month", "seats", "p2p", "rate"]].copy()
    last["month"] = last["month"] + 12
    pair = m.merge(last, on=["route", "month"], suffixes=("", "_ly"))
    pair["seat_ratio"] = pair["seats"] / pair["seats_ly"]
    control = pair[(pair["seat_ratio"] > 0.95) & (pair["seat_ratio"] < 1.05)]
    growth = control.groupby(["country", "month"]).apply(lambda c: c["p2p"].sum() / c["seats"].sum() / (c["p2p_ly"].sum() / c["seats_ly"].sum()), include_groups=False).rename("g")
    n_controls = control.groupby(["country", "month"]).size().rename("n")
    treated = pair[(pair["seat_ratio"] >= 1.5) & (pair["seat_ratio"] <= 2.0)].merge(growth, on=["country", "month"]).merge(n_controls, on=["country", "month"])
    treated = treated[(treated["n"] >= 2) & (treated["p2p_ly"] / treated["days_ly"] >= 100)] if "days_ly" in treated else treated[treated["n"] >= 2]
    if treated.empty:
        return None
    expected = treated["seats_ly"] * treated["rate_ly"] * treated["g"]
    treated = treated.assign(fill=(treated["p2p"] - expected) / ((treated["seats"] - treated["seats_ly"]) * treated["rate_ly"] * treated["g"]))
    e = treated.iloc[(treated["fill"] - 0.93).abs().argsort().iloc[0]]
    city = e["route"].split(" | ")[1]
    exp = e["seats_ly"] * e["rate_ly"] * e["g"]
    return {"title": f"{city} ({e['route'].split(' | ')[2]}), {e['month']}: {e['seat_ratio']:.2f}x the seats of a year earlier",
            "date": str(e["month"]),
            "sentence": f"Seats {e['seats_ly']:,.0f} -> {e['seats']:,.0f}; passengers {e['p2p_ly']:,.0f} -> {e['p2p']:,.0f}. The country's other routes with unchanged seats moved x{e['g']:.2f}, "
                        f"so with no seat change the route would have carried {exp:,.0f}. The extra {e['seats'] - e['seats_ly']:,.0f} seats carried {e['p2p'] - exp:,.0f}: "
                        f"{e['fill']:.2f} of the route's old rate.",
            "chart": {"points": [{"label": "a year earlier", "passengers": round(float(e["p2p_ly"]))}, {"label": "expected, no seat change", "passengers": round(float(exp))},
                                 {"label": "actual", "passengers": round(float(e["p2p"]))}], "series": ["passengers"]},
            "table": {"columns": ["seats a year earlier", "seats", "passengers a year earlier", "expected with no change", "actual", "fill of extra seats"],
                      "rows": [[f"{e['seats_ly']:,.0f}", f"{e['seats']:,.0f}", f"{e['p2p_ly']:,.0f}", f"{exp:,.0f}", f"{e['p2p']:,.0f}", f"{e['fill']:.2f}"]]},
            "note": f"The route-month closest to the pooled value among {len(treated)} increases of 1.5-2x with at least two control routes; the pooled fill is the card's number."}


def big_route_example(scored):
    """A big route's passengers per month, forecast vs actual, at the latest back-test date."""
    latest = scored[scored["forecast_date"] == scored["forecast_date"].max()]
    best = None
    for route, one in latest.groupby("route"):
        days = one[one["actual"] > 0]["date"].nunique()
        if days == 0 or one["actual"].sum() / days < BIG_ROUTE:
            continue
        m = monthly(one, ["actual", "model"])
        if len(m) < MIN_MONTHS:
            continue
        error = wmape(m["model"], m["actual"])
        if best is None or error < best["error"]:
            best = {"route": route, "m": m, "error": error, "per_day": one["actual"].sum() / days}
    if best is None:
        return None
    date = pd.Timestamp(latest["forecast_date"].iloc[0]).date()
    city, airline = best["route"].split(" | ")[1], best["route"].split(" | ")[2]
    return {"title": f"{city} ({airline}), {best['per_day']:.0f} passengers a day: forecast made {date}",
            "date": str(date),
            "sentence": f"Passengers per month over the next seven months, forecast vs actual: monthly error {best['error']:.1f}%. The forecast is seats x seats filled x share staying, so this is the two rates scored together.",
            "chart": {"points": points(best["m"], ["model", "actual"], {"model": "forecast", "actual": "actual"}), "series": ["forecast", "actual"]},
            "table": None,
            "note": f"The best big route (300+ a day) at that date; across all routes the monthly error is the card's number."}


def season_example(hotel_scored):
    """A nationality where the model beats the seasonal rule clearly: monthly arrivals forecast vs actual vs naive."""
    best = None
    for forecast_date, part in hotel_scored.groupby("forecast_date"):
        for series, one in part.groupby("series"):
            m = monthly(one, ["actual", "model", "seasonal naive"])
            if len(m) < MIN_MONTHS or one["actual"].sum() / 213 < 100:
                continue
            model, naive = wmape(m["model"], m["actual"]), wmape(m["seasonal naive"], m["actual"])
            gain = naive - model
            if best is None or gain > best["gain"]:
                best = {"date": pd.Timestamp(forecast_date), "series": series, "m": m, "model": model, "naive": naive, "gain": gain}
    if best is None:
        return None
    return {"title": f"{best['series'].title()} hotel arrivals per month, forecast made {best['date'].date()}",
            "date": str(best["date"].date()),
            "sentence": f"Monthly error {best['model']:.1f}% for the model against {best['naive']:.1f}% for 'same as last year'.",
            "chart": {"points": points(best["m"], ["model", "actual", "seasonal naive"], {"model": "forecast", "actual": "actual", "seasonal naive": "last year's season"}),
                      "series": ["forecast", "actual", "last year's season"]},
            "table": None,
            "note": "The clearest win among the big markets; across all nationalities and months the model only ties the seasonal rule (the card's number)."}


def guests_example(guests_scored):
    """Guests in house from known arrivals, all markets per month, at one date: forecast vs actual vs benchmark."""
    date = guests_scored["forecast_date"].max()
    part = guests_scored[guests_scored["forecast_date"] == date]
    m = monthly(part, ["actual", "model", "month x weekday benchmark"])
    if len(m) < 3:
        dates = sorted(guests_scored["forecast_date"].unique())
        for date in reversed(dates):
            part = guests_scored[guests_scored["forecast_date"] == date]
            m = monthly(part, ["actual", "model", "month x weekday benchmark"])
            if len(m) >= 3:
                break
    error, bench = wmape(m["model"], m["actual"]), wmape(m["month x weekday benchmark"], m["actual"])
    return {"title": f"Guests in house, all international markets, forecast made {pd.Timestamp(date).date()}",
            "date": str(pd.Timestamp(date).date()),
            "sentence": f"From the known arrivals, the departure model's guests in house per month missed by {error:.1f}% against {bench:.1f}% for the month x weekday benchmark.",
            "chart": {"points": points(m, ["model", "actual", "month x weekday benchmark"], {"model": "forecast", "actual": "actual", "month x weekday benchmark": "benchmark"}),
                      "series": ["forecast", "actual", "benchmark"]},
            "table": None,
            "note": "This is the nights engine scored on known arrivals; on forecast arrivals it cannot be scored (no guests are published after the training cut)."}


def top_markets_example(scored, flights):
    """One date's forecast top five countries by passengers per seat vs the actual top five."""
    seats = flights[["route", "date", "seats"]]
    date = scored["forecast_date"].max()
    part = scored[scored["forecast_date"] == date].merge(seats, on=["route", "date"], how="left")
    g = part.groupby("country").agg(actual=("actual", "sum"), model=("model", "sum"), seats=("seats", "sum"), days=("date", "nunique"))
    g = g[(g["seats"] > 0) & (g["actual"] / g["days"] >= MIN_PASSENGERS)]
    g["forecast rate"], g["actual rate"] = g["model"] / g["seats"], g["actual"] / g["seats"]
    top_f = g.nlargest(5, "forecast rate")
    top_a = set(g.nlargest(5, "actual rate").index)
    rows = [[c, f"{r['forecast rate']:.2f}", f"{r['actual rate']:.2f}", "yes" if c in top_a else "no"] for c, r in top_f.iterrows()]
    hits = sum(c in top_a for c in top_f.index)
    return {"title": f"Forecast top five markets by passengers per seat, made {pd.Timestamp(date).date()}",
            "date": str(pd.Timestamp(date).date()),
            "sentence": f"{hits} of the forecast's five were in the actual top five over the next seven months.",
            "chart": {"points": [{"label": c, "forecast": round(float(r["forecast rate"]), 2), "actual": round(float(r["actual rate"]), 2)} for c, r in top_f.iterrows()], "series": ["forecast", "actual"]},
            "table": {"columns": ["country", "forecast passengers per seat", "actual", "in the actual top 5"], "rows": rows},
            "note": "One date; the card's number is the mean over the seven dates. Hotel guests per seat multiply this by the measured conversion rate."}
