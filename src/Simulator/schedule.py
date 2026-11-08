"""
Simulator - schedule edits: the planner's changes to the flight grid, applied so the flight model sees them.

An edit is a plain dict (JSON-ready). Four kinds, all on days AFTER the forecasting date:

    {"type": "add_seats", "route": "Kuwait | Kuwait | Etihad Airways", "seats": 100,
     "weekdays": [0, 2, 4], "start": "2025-09-01", "end": "2025-11-30"}       # seats per flying day; weekdays
                                                                               # None = every day; Monday = 0
    {"type": "edit_route", "route": "Kuwait | Kuwait | Etihad Airways", "seats": 650,
     "weekdays": [0, 2, 4], "start": "2025-09-01", "end": "2025-11-30"}       # the route's schedule becomes this:
                                                                               # `seats` per flying day (absolute) or
                                                                               # "seats_change": +100 / -100; days
                                                                               # outside `weekdays` stop flying
    {"type": "new_route", "country": "Peru", "city": "Lima", "airline": "Etihad Airways", "seats": 180,
     "weekdays": None, "start": "2025-10-01", "end": "2026-02-28", "business_seats": 0, "first_seats": 0}
    {"type": "remove", "route": "India | Mumbai | Air Arabia Abu Dhabi", "start": "2025-09-01", "end": "2025-11-30"}

    flights_edited, edited_routes = apply_edits(flights, edits, forecast_date)
    tables = patched_tables(flights, flights_edited, edited_routes)      # the feature tables with those routes rebuilt
    rows = scenario_routes(baseline_rows, edits, forecast_date, new_route_rows)   # the scenario's route forecast

How a scenario is forecast (scenario_routes). Existing routes keep the flight model's BASELINE forecast of load
factor and P2P share; the edits are arithmetic on it:
    add_seats   extra P2P = added seats x the route's forecast P2P per seat that day x ADDED_SEAT_FILL
                (a day the route did not fly: its forecast rate averaged over that month)
    edit_route  per day, the difference from the baseline seats: more seats as add_seats; fewer seats lose P2P in
                proportion (routes cut to 0.5-0.8x kept the same P2P per seat, median ratio 1.01 on 72 route-months;
                decided 7 Nov); days outside the edit's weekdays are removed
    remove      the days are dropped
    new_route   the flight model's cold-start forecast on the edited grid (the only edit that needs the model)
Why not re-run the model on the edited schedule for existing routes: its answer to "the same flight, bigger"
is a step (a 4% and a 17% seat increase gave the same drop in load factor: a tree split on seats, not an
elasticity). The data says added seats fill almost like the existing ones: on 1,153 route-months with more seats
than the same month a year earlier, the extra seats carried 0.93 of the route's earlier P2P per seat (0.88-1.08
by size of the increase; day-level additions 0.96). ADDED_SEAT_FILL is that number, and a planner can set it.

Rules: an edit on or before the forecasting date is refused (history must stay what was known); an edit past the
end of the flight grid is refused (the window ends there); add_seats / remove need an existing route, new_route a
route that does not exist yet (use add_seats for one that does). Added seats are economy seats; a day the route
did not fly becomes a flying day with only the added seats. Removed days get 0 seats and operational = 0.
The grid keeps the real passengers of edited days (they are targets for the reveal, never inputs to a forecast).
"""
import pandas as pd

from stage2_flights import flight_features

EDIT_TYPES = ["add_seats", "edit_route", "new_route", "remove"]
ADDED_SEAT_FILL = 0.93     # P2P per added seat / the route's forecast P2P per seat (measured, see the docstring)
PASSENGER_COLUMNS = ["load_factor", "pax", "transfer", "p2p", "business_p2p", "economy_p2p", "first_p2p"]
DAY = pd.Timedelta(days=1)


def route_name(country, city, airline):
    return f"{country} | {city} | {airline}"


def edit_days(edit, forecast_date, last_day):
    """The calendar days an edit touches, checked against the forecasting date and the end of the grid."""
    start, end = pd.Timestamp(edit["start"]), pd.Timestamp(edit["end"])
    if start <= forecast_date:
        raise ValueError(f"edit starts {start.date()}, on or before the forecasting date {forecast_date.date()}: "
                         f"the past cannot be edited")
    if end > last_day:
        raise ValueError(f"edit ends {end.date()}, after the last day of the flight data {last_day.date()}")
    if end < start:
        raise ValueError(f"edit ends {end.date()} before it starts {start.date()}")
    days = pd.date_range(start, end)
    weekdays = edit.get("weekdays")
    if weekdays is not None:
        days = days[days.dayofweek.isin(weekdays)]
    return days


def check_edit(edit, routes):
    """A clear error for an edit that cannot be applied."""
    kind = edit.get("type")
    if kind not in EDIT_TYPES:
        raise ValueError(f"edit type must be one of {EDIT_TYPES}, not {kind!r}")
    if kind in ["add_seats", "edit_route", "remove"] and edit.get("route") not in routes:
        raise ValueError(f"{kind}: route {edit.get('route')!r} is not in the flight data (new_route creates one)")
    if kind == "edit_route" and edit.get("seats") is None and edit.get("seats_change") is None:
        raise ValueError("edit_route: give seats (per flying day) or seats_change (+/- per flying day)")
    if kind == "edit_route" and edit.get("seats") is not None and not edit["seats"] >= 0:
        raise ValueError("edit_route: seats must be 0 or more")
    if kind == "new_route":
        name = route_name(edit["country"], edit["city"], edit["airline"])
        if name in routes:
            raise ValueError(f"new_route: {name!r} already exists (use add_seats)")
    if kind in ["add_seats", "new_route"] and not edit.get("seats", 0) > 0:
        raise ValueError(f"{kind}: seats must be a positive number")


def add_seats(grid, edit, days):
    """More seats on an existing route on `days` (economy seats; a non-flying day starts flying)."""
    on_days = (grid["route"] == edit["route"]) & grid["date"].isin(days)
    grid.loc[on_days, "seats"] = grid.loc[on_days, "seats"] + edit["seats"]
    grid.loc[on_days, "economy_seats"] = grid.loc[on_days, "economy_seats"] + edit["seats"]
    grid.loc[on_days, "operational"] = 1
    return grid


def edit_route(grid, edit, days, forecast_date, last_day):
    """The route's schedule on `days` becomes the edit's seats; days of the date range outside its weekdays stop."""
    on_route = grid["route"] == edit["route"]
    every_day = edit_days({**edit, "weekdays": None}, forecast_date, last_day)
    stopped = (on_route & grid["date"].isin(every_day)) & ~grid["date"].isin(days)
    grid.loc[stopped, ["seats", "business_seats", "economy_seats", "first_seats"]] = 0.0
    grid.loc[stopped, "operational"] = 0
    flying = on_route & grid["date"].isin(days)
    if edit.get("seats") is not None:
        new_seats = float(edit["seats"])
    else:
        new_seats = grid.loc[flying, "seats"] + float(edit["seats_change"])
    grid.loc[flying, "economy_seats"] = grid.loc[flying, "economy_seats"] + (new_seats - grid.loc[flying, "seats"])
    grid.loc[flying, "seats"] = new_seats
    grid.loc[flying, "operational"] = 1
    return grid


def remove(grid, edit, days):
    """No flights on an existing route on `days`."""
    on_days = (grid["route"] == edit["route"]) & grid["date"].isin(days)
    for column in ["seats", "business_seats", "economy_seats", "first_seats"] + PASSENGER_COLUMNS:
        grid.loc[on_days, column] = 0.0
    grid.loc[on_days, "operational"] = 0
    return grid


def new_route(grid, edit, days, all_days):
    """A route that does not exist yet: one row per calendar day of the grid, flying on `days`."""
    name = route_name(edit["country"], edit["city"], edit["airline"])
    rows = pd.DataFrame({"date": all_days, "country": edit["country"], "city": edit["city"],
                         "airline": edit["airline"], "route": name})
    flying = rows["date"].isin(days)
    business = float(edit.get("business_seats", 0))
    first = float(edit.get("first_seats", 0))
    rows["business_seats"] = business * flying
    rows["first_seats"] = first * flying
    rows["economy_seats"] = (edit["seats"] - business - first) * flying
    rows["seats"] = edit["seats"] * flying
    for column in PASSENGER_COLUMNS:
        rows[column] = 0.0
    rows["operational"] = flying.astype("int8")
    rows = rows[grid.columns]
    return pd.concat([grid, rows], ignore_index=True)


def apply_edits(flights, edits, forecast_date):
    """
    The stage 1 grid with the planner's edits applied, and the names of the routes they touched.
    Edits apply in order; an error names the first edit that cannot be applied.
    """
    forecast_date = pd.Timestamp(forecast_date)
    last_day = flights["date"].max()
    all_days = pd.date_range(flights["date"].min(), last_day)
    grid = flights.copy()
    edited_routes = []
    for number, edit in enumerate(edits):
        try:
            check_edit(edit, set(grid["route"].unique()))
            days = edit_days(edit, forecast_date, last_day)
            if edit["type"] == "add_seats":
                grid = add_seats(grid, edit, days)
                edited_routes.append(edit["route"])
            elif edit["type"] == "edit_route":
                grid = edit_route(grid, edit, days, forecast_date, last_day)
                edited_routes.append(edit["route"])
            elif edit["type"] == "remove":
                grid = remove(grid, edit, days)
                edited_routes.append(edit["route"])
            else:
                grid = new_route(grid, edit, days, all_days)
                edited_routes.append(route_name(edit["country"], edit["city"], edit["airline"]))
        except (ValueError, KeyError) as error:
            raise ValueError(f"edit {number + 1} ({edit.get('type')}): {error}") from error
    grid = grid.sort_values(["route", "date"]).reset_index(drop=True)
    return grid, sorted(set(edited_routes))


def patched_tables(flights, flights_edited, edited_routes):
    """The cached feature tables of the stage 1 grid, with the edited routes rebuilt from the edited grid."""
    tables = flight_features.load_tables(flights)
    patch = flight_features.tables_for_routes(flights_edited, edited_routes)
    return flight_features.replace_routes(tables, patch)


def forecast_rate_by_day(route_rows, days):
    """The route's forecast P2P per seat on each of `days`: the day's own forecast where it flies, else the
    average of its flying days in that month (a route adding a weekday fills like its other days)."""
    by_day = route_rows.set_index("date")
    rate = (by_day["lf_hat"] * by_day["share_hat"]).reindex(days)
    monthly = (by_day["lf_hat"] * by_day["share_hat"]).groupby(by_day.index.to_period("M")).mean()
    missing = rate.isna()
    rate[missing] = monthly.reindex(days[missing].to_period("M")).to_numpy()
    return rate.fillna(0.0)


def edited_route_rows(rows, edit, days, forecast_date, last_day, added_seat_fill):
    """
    scenario_routes for one edit_route: days of the range outside the edit's weekdays are dropped; on the flying
    days the seats become the edit's. More seats than the baseline: added seats fill at added_seat_fill x the
    route's rate (as add_seats). Fewer: P2P falls in proportion to the seats (a cut keeps the P2P per seat).
    """
    on_route = rows["route"] == edit["route"]
    every_day = edit_days({**edit, "weekdays": None}, forecast_date, last_day)
    stopped = on_route & rows["date"].isin(every_day) & ~rows["date"].isin(days)
    rows = rows[~stopped]
    on_route = rows["route"] == edit["route"]

    route_rows = rows[on_route]
    rate = forecast_rate_by_day(route_rows, days)
    baseline = route_rows.set_index("date").reindex(days)
    baseline_seats = baseline["seats"].fillna(0.0)
    if edit.get("seats") is not None:
        new_seats = pd.Series(float(edit["seats"]), index=days)
    else:
        new_seats = (baseline_seats + float(edit["seats_change"])).clip(lower=0.0)
    more = (new_seats - baseline_seats).clip(lower=0.0)
    kept_share = (new_seats / baseline_seats.where(baseline_seats > 0)).clip(upper=1.0).fillna(1.0)

    edited = baseline.copy()
    new_days = edited["route"].isna()
    if new_days.any():                           # days the route did not fly: a row with the new seats only
        first = route_rows.iloc[0]
        for column in ["route", "country", "city", "airline"]:
            edited.loc[new_days, column] = first[column]
        edited.loc[new_days, ["seats", "p2p_hat"]] = 0.0
        edited.loc[new_days, "lf_hat"] = rate[new_days].to_numpy()
        edited.loc[new_days, "share_hat"] = 1.0
    edited["p2p_hat"] = edited["p2p_hat"].fillna(0.0) * kept_share + more * rate * added_seat_fill
    edited["seats"] = new_seats
    edited = edited.reset_index().rename(columns={"index": "date"})
    edited = edited[edited["seats"] > 0]
    return pd.concat([rows[~(on_route & rows["date"].isin(days))], edited[rows.columns]], ignore_index=True)


def scenario_routes(baseline_rows, edits, forecast_date, new_route_rows=None, added_seat_fill=ADDED_SEAT_FILL):
    """
    The scenario's route forecast from the baseline one (Forecaster.forecast_routes with no edits):
    add_seats and remove are arithmetic on the baseline rows (see the docstring); new_route rows come from the
    flight model on the edited grid and are appended as they are. added_seat_fill: a planner may replace the
    measured 0.93.
    """
    forecast_date = pd.Timestamp(forecast_date)
    last_day = baseline_rows["date"].max()
    rows = baseline_rows.copy()
    if new_route_rows is not None and len(new_route_rows):
        # new routes join first, so a later edit on one of them (more seats on some days) works like any route
        rows = pd.concat([rows, new_route_rows[rows.columns]], ignore_index=True)
    for number, edit in enumerate(edits):
        kind = edit["type"]
        if kind == "new_route":
            continue
        days = edit_days(edit, forecast_date, last_day)
        on_route = rows["route"] == edit["route"]
        if kind == "remove":
            rows = rows[~(on_route & rows["date"].isin(days))]
            continue
        if kind == "edit_route":
            rows = edited_route_rows(rows, edit, days, forecast_date, last_day, added_seat_fill)
            continue
        route_rows = rows[on_route]
        rate = forecast_rate_by_day(route_rows, days)
        extra = pd.DataFrame({"date": days, "extra_seats": float(edit["seats"]),
                              "extra_p2p": edit["seats"] * rate.to_numpy() * added_seat_fill})
        existing = route_rows.merge(extra, on="date", how="right")
        new_days = existing["route"].isna()
        if new_days.any():                       # days the route did not fly: a row with the added seats only
            first = route_rows.iloc[0]
            for column in ["route", "country", "city", "airline"]:
                existing.loc[new_days, column] = first[column]
            existing.loc[new_days, "seats"] = 0.0
            existing.loc[new_days, "p2p_hat"] = 0.0
            existing.loc[new_days, "lf_hat"] = rate.to_numpy()[new_days.to_numpy()]
            existing.loc[new_days, "share_hat"] = 1.0
        existing["seats"] = existing["seats"] + existing["extra_seats"]
        existing["p2p_hat"] = existing["p2p_hat"] + existing["extra_p2p"]
        existing = existing.drop(columns=["extra_seats", "extra_p2p"])
        rows = pd.concat([rows[~(on_route & rows["date"].isin(days))], existing], ignore_index=True)
    return rows.sort_values(["route", "date"]).reset_index(drop=True)
