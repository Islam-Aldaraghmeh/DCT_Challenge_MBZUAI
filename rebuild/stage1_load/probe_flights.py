"""
Looking around the flight data: plots for exploring routes. Nothing here changes data or feeds a model.

    fig = plot_routes(flights, [("Etihad Airways", "London"), ("Wizz Air Abu Dhabi", "Almaty")], years=[2025])

flights: the stage 1 grid (load_flights.load_flights()).
A route is picked by (airline, departure city).
"""
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd


def pick_routes(flights, routes):
    """The grid rows of the requested (airline, city) pairs. Fails clearly if a pair does not exist."""
    pieces = []
    for airline, city in routes:
        rows = flights[(flights["airline"] == airline) & (flights["city"] == city)]
        if rows.empty:
            raise ValueError(f"No route for airline '{airline}' from '{city}'")
        pieces.append(rows)
    return pd.concat(pieces, ignore_index=True)


def plot_routes(flights, routes, years):
    """
    Two panels sharing the date axis:
        top:     P2P passengers per day, one line per route
        bottom:  the route's schedule as a barcode, one tick per day it flew
    years: the years to show, e.g. [2025] or [2024, 2026]. Years in between that are not listed are
    left blank, so the gap is visible instead of being joined by a line.
    """
    selected = pick_routes(flights, routes)
    selected = selected[selected["date"].dt.year.isin(years)]

    # one column per route; days outside the chosen years stay empty (NaN), which breaks the line there
    all_days = pd.date_range(f"{min(years)}-01-01", f"{max(years)}-12-31", freq="D")
    all_days = all_days[all_days <= flights["date"].max()]
    p2p = selected.pivot_table(index="date", columns="route", values="p2p").reindex(all_days)
    flown = selected.pivot_table(index="date", columns="route", values="operational").reindex(all_days)

    figure, (top, bottom) = plt.subplots(2, 1, figsize=(14, 6), sharex=True,
                                         gridspec_kw={"height_ratios": [3, 1]})
    colors = plt.cm.tab10.colors

    for i, route in enumerate(p2p.columns):
        color = colors[i % len(colors)]
        top.plot(p2p.index, p2p[route], color=color, linewidth=0.9, label=route)

        days_flown = flown.index[flown[route] == 1]
        bottom.vlines(days_flown, i - 0.4, i + 0.4, color=color, linewidth=0.8)

    top.set_ylabel("P2P passengers per day")
    top.set_title(f"P2P passengers and schedule, {', '.join(str(y) for y in years)}")
    top.legend(fontsize=8, loc="upper left")
    top.grid(alpha=0.3)

    bottom.set_yticks(range(len(p2p.columns)))
    bottom.set_yticklabels([route.split(" | ", 1)[1] for route in p2p.columns], fontsize=8)   # "City | Airline"
    bottom.set_ylim(-0.6, len(p2p.columns) - 0.4)
    bottom.invert_yaxis()                       # first route on top, same order as the legend
    bottom.set_xlabel("day")
    bottom.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10]))
    bottom.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))

    figure.tight_layout()
    return figure
