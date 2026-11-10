"""
Backend - the conversion chain of a scenario, month by month, for the Evidence tab: every number between the
planner's seats and the hotel guests, with where it comes from and how sure it is.

    seats changed -> seats filled -> share staying -> extra passengers -> fill of the changed seats
          -> conversion rate -> season & timing -> extra hotel guests (-> other nationalities, if switched on)

Each step carries:
    source        "planner" (set by the planner), "modelled" (a model's forecast), "measured" (estimated from the
                  data, not a model), "assumed" (borrowed or a stated assumption)
    months        the value per month of the change (monthly only), with low / high for modelled steps
    uncertainty   one sentence saying what the doubt is and how big
    drivers       for the two model forecasts (seats filled, share staying): the three inputs that moved the forecast
                  most, as exact Shapley values over the model's input groups, written as what they mean for this
                  route against its own values a year earlier (never the raw feature names or numbers)

    steps = route_chain(workspace, route, core, request)      # one list of steps per changed route
"""
import itertools
import math

import numpy as np
import pandas as pd

from Backend import paths  # noqa: F401  (puts src/ on sys.path)
from Backend import ranges
from Backend.evidence import WHY_GROUPS, YEAR, route_record

from stage2_flights import flight_train

TOP_DRIVERS = 3
TARGETS = {"seats filled": "lf_hat", "share staying": "share_hat"}


# ---------------------------------------------------------------------
# The model's reasons, by month, in words
# ---------------------------------------------------------------------

def shapley_by_month(trained, flights, route, start, end, forecast_date):
    """
    Exact Shapley values of the flight model's two rates over its five input groups, against the same route's inputs a
    year earlier, per month of [start, end] (seat-weighted). Returns None for a route with no forecast a year earlier.
        {"months": [...], "parts": {target: {group: [per month]}}, "before": {target: [per month]},
         "after": {target: [per month]}, "inputs": {name: {"this": [per month], "last": [per month]}}}
    """
    model = trained["model"]
    groups = dict(WHY_GROUPS)
    grouped = [column for columns in groups.values() for column in columns]
    groups["other"] = [column for column in model.features if column not in grouped]
    players = list(groups)
    origin = pd.Timestamp(forecast_date) + pd.Timedelta(days=1)
    start, end = pd.Timestamp(start), pd.Timestamp(end)

    this = flight_train.forecast(trained, flights, [origin], end=end, routes=[route])
    last = flight_train.forecast(trained, flights, [origin - YEAR], end=end - YEAR, routes=[route])
    this = this[this["date"] >= start].set_index("h", drop=False)
    last = last.set_index("h", drop=False)
    common = this.index.intersection(last.index)
    if len(common) == 0 or last.loc[common, "seats"].sum() == 0:
        return None
    this, last = this.loc[common], last.loc[common]

    value = {}
    for size in range(len(players) + 1):
        for subset in itertools.combinations(players, size):
            mixed = last.copy()
            for player in subset:
                for column in groups[player]:
                    mixed[column] = this[column]
            predicted = model.predict(mixed)
            value[frozenset(subset)] = {target: predicted[column].to_numpy() for target, column in TARGETS.items()}

    n = len(players)
    contributions = {target: {} for target in TARGETS}
    for player in players:
        others = [p for p in players if p != player]
        for target in TARGETS:
            total = np.zeros(len(this))
            for size in range(n):
                weight = math.factorial(size) * math.factorial(n - size - 1) / math.factorial(n)
                for subset in itertools.combinations(others, size):
                    total += weight * (value[frozenset(subset) | {player}][target] - value[frozenset(subset)][target])
            contributions[target][player] = total

    months = this["date"].dt.to_period("M")
    month_list = [str(m) for m in months.unique()]
    seats = this["seats"].to_numpy(float)

    def by_month(values):
        out = []
        for month in months.unique():
            mask = (months == month).to_numpy()
            w = seats[mask]
            out.append(float((values[mask] * w).sum() / w.sum()) if w.sum() > 0 else float(values[mask].mean()))
        return out

    parts = {target: {player: by_month(contributions[target][player]) for player in players} for target in TARGETS}
    before = {target: by_month(value[frozenset()][target]) for target in TARGETS}
    after = {target: by_month(value[frozenset(players)][target]) for target in TARGETS}
    inputs = {}
    for name in ["seats", "ops_week", "lf28", "share28", "yoy364", "route_age"]:
        if name in this.columns:
            inputs[name] = {"this": by_month(this[name].to_numpy(float)), "last": by_month(last[name].to_numpy(float))}
    return {"months": month_list, "parts": parts, "before": before, "after": after, "inputs": inputs}


def meaning(group, inputs, month_index):
    """What an input group means for this route, conditioned on its own values now and a year earlier."""
    def val(name, which):
        return inputs.get(name, {}).get(which, [np.nan])[month_index]
    if group == "schedule (seats)":
        return (f"the schedule itself: {val('seats', 'this'):.0f} seats a day on {val('ops_week', 'this'):.1f} flying days a week, "
                f"against {val('seats', 'last'):.0f} seats and {val('ops_week', 'last'):.1f} days a year earlier")
    if group == "recent momentum":
        return (f"the route's last four weeks before the forecast: {val('lf28', 'this'):.0%} filled and {val('share28', 'this'):.0%} staying, "
                f"against {val('lf28', 'last'):.0%} and {val('share28', 'last'):.0%} at the same point a year earlier")
    if group == "last year's level":
        return (f"what the route did on the same days last year: {val('yoy364', 'this'):.2f} passengers staying per seat, "
                f"against {val('yoy364', 'last'):.2f} the year before")
    if group == "calendar & holidays":
        return "the calendar of these days (weekday mix, Ramadan and Eid timing) compared with a year earlier"
    return f"the route's age and remaining inputs ({val('route_age', 'this'):.0f} days old, against {val('route_age', 'last'):.0f} a year earlier)"


def top_drivers(shap, target, unit_label):
    """The three input groups that moved this rate most over the months shown, in words, with their effect in points."""
    if shap is None:
        return []
    months = shap["months"]
    totals = {group: float(np.mean(values)) for group, values in shap["parts"][target].items()}
    ranked = sorted(totals.items(), key=lambda kv: -abs(kv[1]))[:TOP_DRIVERS]
    drivers = []
    for group, effect in ranked:
        if abs(effect) < 1e-4:
            continue
        drivers.append({"text": meaning(group, shap["inputs"], len(months) // 2),
                        "effect": round(100 * effect, 1), "effect_text": f"{100 * effect:+.1f} points of {unit_label}"})
    return drivers


# ---------------------------------------------------------------------
# The steps of one route
# ---------------------------------------------------------------------

def month_values(values_by_day, days, months):
    """{month: sum} of a daily series over the given months (YYYY-MM strings)."""
    series = pd.Series(values_by_day, index=pd.DatetimeIndex(days))
    by_month = series.groupby(series.index.to_period("M")).sum()
    return [float(by_month.get(pd.Period(m, "M"), 0.0)) for m in months]


def month_range(paths, days, months):
    """[(low, high)] per month: 10th and 90th percentiles of the paths' monthly sums. paths: [n x days]."""
    periods = pd.DatetimeIndex(days).to_period("M")
    out = []
    for m in months:
        mask = np.asarray(periods == pd.Period(m, "M"))
        totals = paths[:, mask].sum(axis=1)
        out.append((float(np.quantile(totals, 0.1)), float(np.quantile(totals, 0.9))))
    return out


def rate_by_month(rows, column, months):
    """Seat-weighted mean of a rate column per month over the route's scenario rows."""
    r = rows.assign(month=rows["date"].dt.to_period("M"))
    out = []
    for m in months:
        part = r[r["month"] == pd.Period(m, "M")]
        w = part["seats"].to_numpy(float)
        out.append(float((part[column].to_numpy(float) * w).sum() / w.sum()) if w.sum() > 0 else float("nan"))
    return out


def route_chain(workspace, route, core, request):
    """The steps of the chain for one changed route, monthly, with sources, uncertainty and drivers."""
    w = workspace
    edits = [e for e in core["edits"] if w.edit_route(e) == route]
    is_new = any(e["type"] == "new_route" for e in edits)
    setting = core["settings"].get(route, {})
    rows = core["rows"][core["rows"]["route"] == route]
    extra_routes = core["extra_routes"]
    extra = extra_routes[route].to_numpy() if route in extra_routes.columns else np.zeros(len(w.days))
    changed = extra != 0
    months = [str(m) for m in pd.DatetimeIndex(w.days)[changed].to_period("M").unique()]
    if not months:
        return None
    country = route.split(" | ")[0]
    city = route.split(" | ")[1]
    start, end = min(e["start"] for e in edits), max(e["end"] for e in edits)

    # passengers: the model's two rates and the extra, with the route's error paths (month level)
    baseline = w.baseline_rows[w.baseline_rows["route"] == route]
    base_seats = baseline.set_index("date")["seats"].reindex(w.days).fillna(0.0).to_numpy()
    scen_seats = rows.set_index("date")["seats"].reindex(w.days).fillna(0.0).to_numpy()
    seat_change = np.where(changed, scen_seats - base_seats, 0.0)
    flying_days = [int(((pd.DatetimeIndex(w.days).to_period("M") == pd.Period(m, "M")) & changed).sum()) for m in months]
    seats_per_day = [month_values(seat_change, w.days, [m])[0] / d if d else 0.0 for m, d in zip(months, flying_days)]
    ratio_paths = core["route_ratios"]["month"][route]                                  # [paths x days]
    pax_paths = extra[np.newaxis, :] * ratio_paths
    pax_months = month_values(extra, w.days, months)
    pax_range = month_range(pax_paths, w.days, months)

    shap = None if is_new else shapley_by_month(w.forecaster.flight_model, w.flights, route, start, end, w.date)
    record = route_record(w.backtests["scored"]["flights"], route)
    if record:
        errors = [r["error_pct"] for r in record]
        rate_doubt = (f"the model's record on this route: monthly error {min(errors):.0f}-{max(errors):.0f}% over {len(record)} past forecasts "
                      f"(the two rates are scored together as passengers per seat); the range is on the passengers step")
    else:
        n, best, median = w.launch_stats()
        rate_doubt = f"a route the model has never seen: over {n} real launches its first months missed by {median:.0f}% in the median case (best {best:.1f}%)"
    lf_source = "planner" if setting.get("load_factor") is not None else "modelled"
    share_source = "planner" if setting.get("p2p_share") is not None else "modelled"

    # guests: this route's own-nationality guests and paths
    point, paths, _ = w.guest_paths(extra_routes[[route]], {route: ratio_paths}, core["country_overrides"])
    rates = w.last_rates
    table = rates["table"]
    own_rows = table[table["country"] == country]
    nationality = own_rows.index[0] if len(own_rows) else None
    k = float(own_rows["k"].iloc[0]) if len(own_rows) else float("nan")
    lam = float(own_rows["lam"].iloc[0]) if len(own_rows) else 0.0
    source_k = str(own_rows["source"].iloc[0]) if len(own_rows) and "source" in own_rows.columns else "measured"
    region = own_rows["region"].iloc[0] if len(own_rows) else None
    seasons = rates["seasons"]
    season_months = [float(seasons[region].get(pd.Period(m, "M").month, 1.0)) if region in seasons.columns else 1.0 for m in months]

    # the rate's 80% range, as the scenario's paths use it (a relative spread around the rate in use)
    if setting.get("conversion_rate") is not None:
        k_source, k_doubt = "planner", "set by the planner: no measured doubt attached"
        k_low, k_high = k, k
    elif source_k.startswith("region median"):
        k_source = "assumed"
        k_doubt = f"borrowed from the region's measured markets: a rough guess, right to about a factor of two (held out, the region median misses by 68% in the median case); the planner can set it"
        log_sd = ranges.between_market_log_sd(table, region)
        k_low, k_high = k * np.exp(-ranges.Z80 * log_sd), k * np.exp(ranges.Z80 * log_sd)
    else:
        k_source = "measured"
        low, central, high = w.rate_table.loc[nationality, ["low", "central", "high"]] if nationality in w.rate_table.index else (np.nan, np.nan, np.nan)
        k_doubt = (f"measured from the weekday pattern of check-ins; 80% range from two independent methods pooled "
                   f"(the pooled rate itself is {central:.2f}, {low:.2f}-{high:.2f})")
        spread = ranges.Z80 * ranges.rate_relative_sd(w.rate_table, nationality)
        k_low, k_high = max(0.0, k * (1 - spread)), k * (1 + spread)

    guests_months, guests_range = [], []
    if nationality in point.columns:
        column = list(point.columns).index(nationality)
        guests_months = month_values(point[nationality].to_numpy(), w.days, months)
        guests_range = month_range(paths[:, :, column], w.days, months)
    else:
        guests_months, guests_range = [0.0] * len(months), [(0.0, 0.0)] * len(months)

    fill = w.added_seat_fill
    did, elastic = fill["difference_in_differences"], fill["panel_elasticity"]
    if is_new:
        fill_value, fill_source = request.new_route_factor, ("planner" if request.new_route_factor != 0.87 else "measured")
        fill_doubt = f"the cold-start correction: on 183 real launches the model ran 15% high; the range over a launch's first 8 weeks is {flight_train.NEW_ROUTE_RANGE[0]}-{flight_train.NEW_ROUTE_RANGE[1]}"
        fill_title = "cold-start correction"
    else:
        fill_value, fill_source = request.added_seat_fill, ("planner" if request.added_seat_fill != 0.93 else "measured")
        fill_doubt = (f"measured on data up to {fill['end']}: {did['fill']:.2f} by difference in differences ({did['route_months']} route-months), "
                      f"{elastic['fill_at_increase']['10%']:.2f} by the panel elasticity; by size of increase "
                      + ", ".join(f"{b['size']} {b['fill']:.2f}" for b in did["by_size"]))
        fill_title = "fill of the changed seats"

    steps = [
        {"key": "seats", "title": "Seats changed per flying day", "unit": "seats", "source": "planner",
         "months": [{"month": m, "value": round(v), "note": f"{d} flying days"} for m, v, d in zip(months, seats_per_day, flying_days)],
         "uncertainty": "the planner's own number", "drivers": []},
        {"key": "seats_filled", "title": "Seats filled", "unit": "share of seats", "source": lf_source,
         "months": [{"month": m, "value": round(v, 3)} for m, v in zip(months, rate_by_month(rows[rows["date"].isin(pd.DatetimeIndex(w.days)[changed])], "lf_hat", months))],
         "uncertainty": "set by the planner" if lf_source == "planner" else rate_doubt,
         "drivers": [] if lf_source == "planner" else top_drivers(shap, "seats filled", "seats filled")},
        {"key": "stay_share", "title": "Share staying in Abu Dhabi", "unit": "share of passengers", "source": share_source,
         "months": [{"month": m, "value": round(v, 3)} for m, v in zip(months, rate_by_month(rows[rows["date"].isin(pd.DatetimeIndex(w.days)[changed])], "share_hat", months))],
         "uncertainty": "set by the planner" if share_source == "planner" else rate_doubt,
         "drivers": [] if share_source == "planner" else top_drivers(shap, "share staying", "share staying")},
        {"key": "fill", "title": fill_title, "unit": "share of the route's rate", "source": fill_source,
         "months": [{"month": m, "value": round(float(fill_value), 2)} for m in months],
         "uncertainty": fill_doubt, "drivers": []},
        {"key": "passengers", "title": "Extra passengers staying in Abu Dhabi", "unit": "passengers", "source": "modelled",
         "months": [{"month": m, "value": round(v), "low": round(lo), "high": round(hi)} for m, v, (lo, hi) in zip(months, pax_months, pax_range)],
         "uncertainty": "80% range from the route's own past forecast errors, replayed and calibrated by route size", "drivers": []},
        {"key": "conversion", "title": f"Conversion rate ({str(nationality).title()})", "unit": "check-ins per passenger", "source": k_source,
         "months": [{"month": m, "value": round(k, 3), "low": round(float(k_low), 3), "high": round(float(k_high), 3)} for m in months],
         "uncertainty": k_doubt, "drivers": []},
        {"key": "season", "title": "Season and timing", "unit": "multiplier", "source": "measured",
         "months": [{"month": m, "value": round(s, 2), "note": f"{lam:.0%} check in the day after landing"} for m, s in zip(months, season_months)],
         "uncertainty": "measured by season and region from the same weekday pattern (bootstrapped in the measurement); not propagated into the range", "drivers": []},
        {"key": "guests", "title": f"Extra hotel guests ({str(nationality).title()})", "unit": "guests", "source": k_source if k_source != "measured" else "modelled",
         "months": [{"month": m, "value": round(v), "low": round(lo), "high": round(hi)} for m, v, (lo, hi) in zip(months, guests_months, guests_range)],
         "uncertainty": "80% range: the passengers' range times the conversion rate's own spread", "drivers": []},
    ]

    others = core["country_overrides"].get(country, {})
    if others.get("other_rate") is not None:
        other_cols = [c for c in point.columns if c != nationality]
        total = point[other_cols].to_numpy().sum(axis=1) if other_cols else np.zeros(len(w.days))
        choice = setting.get("others")
        steps.append({"key": "others", "title": "Other nationalities on these flights", "unit": "guests",
                      "source": "planner" if choice == "rate" else "assumed",
                      "months": [{"month": m, "value": round(v)} for m, v in zip(months, month_values(total, w.days, months))],
                      "uncertainty": f"{others['other_rate']:.3f} check-ins per non-own passenger, spread by the country's resident mix; the reference research puts this rate at 0-0.22 (about +-100%)",
                      "drivers": []})
    return {"route": route, "label": w.edit_label(edits[0]) if edits else city, "country": country,
            "nationality": str(nationality).title() if nationality else None, "months": months, "steps": steps}
