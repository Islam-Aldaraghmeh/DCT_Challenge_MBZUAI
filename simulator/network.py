"""
The route network: an editable table, one row per route, and what the flight model says each
route carries under its settings.

    country, city, airline        the route (route_id = "Country | City | Airline")
    enabled                       False: not flying
    pattern                       "as scheduled", or a weekly pattern ("daily", "Mon Wed Fri", ...)
    seats                         seats per operating day (as scheduled: the period's average)
    load_factor, transfer_share   NaN: the flight model's forecast; a value: the period average (the model's
                                  day-to-day pattern scaled to it - see at_average)
    dated                         changes for some dates only: (setting, value, start, end), in order;
                                  on each day the last one covering it wins
    start, end                    added routes only: first / last day flown (NaT: the whole period)
    added                         True for routes not in the data

Every edit applies from the forecast start; the routes' history stays as observed (an added route
starts with no history). A "day" in the flight data can hold several flights, so a weekly pattern
sets the days a route operates and `seats` the seats per operating day.
"""
import difflib
import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

from bridge_src.scenario import apply_schedule_edits, route_p2p
from flight_src.reporting import route_ids
from flight_src.utils import to_hotel_nationality
from simulator import assumptions as A
from simulator.changes import Change, _date, pattern_days, pattern_name

AS_SCHEDULED = "as scheduled"
COLUMNS = ["country", "city", "airline", "enabled", "pattern", "seats", "load_factor", "transfer_share",
           "dated", "start", "end", "added"]
SETTINGS = ["enabled", "pattern", "seats", "load_factor", "transfer_share"]     # what a change can set


@dataclass
class State:
    """Everything a scenario can change: the route network and the hotel-side changes (in order)."""
    network: pd.DataFrame
    hotel: tuple = ()


# =====================================================================
# The table
# =====================================================================

def network_table(sim):
    """Every route flying in the forecast period, as scheduled."""
    info = sim.routes(active=True)
    t = pd.DataFrame({"country": info["country"], "city": info["city"], "airline": info["airline"],
                      "enabled": True, "pattern": AS_SCHEDULED, "seats": info["seats per flight"].astype(float),
                      "load_factor": np.nan, "transfer_share": np.nan,
                      "dated": pd.Series([()] * len(info), index=info.index, dtype=object),
                      "start": pd.NaT, "end": pd.NaT, "added": False})
    t[["start", "end"]] = t[["start", "end"]].astype("datetime64[ns]")
    return t[COLUMNS]


def find(net, text):
    """Exact route_id, or a unique match of all words, e.g. 'london etihad'."""
    if text in net.index:
        return text
    words = [w for w in re.split(r"[\s|]+", str(text).lower()) if w]
    hits = [r for r in net.index if all(w in r.lower() for w in words)]
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise ValueError(f"'{text}' matches several routes: {hits[:8]}")
    close = difflib.get_close_matches(str(text), list(net.index), n=5, cutoff=0.3)
    raise ValueError(f"No route in the network matches '{text}'. Did you mean: {close}?")


def check(net):
    """Catch hand edits the simulator cannot read."""
    missing = [c for c in COLUMNS if c not in net]
    if missing:
        raise ValueError(f"network is missing columns {missing}")
    for rid, row in net.iterrows():
        if row["pattern"] != AS_SCHEDULED:
            pattern_days(row["pattern"])
        elif row["added"]:
            raise ValueError(f"'{rid}' is an added route: give it a weekly pattern, not '{AS_SCHEDULED}'")
        if row["enabled"] not in (True, False):
            raise ValueError(f"'{rid}': enabled must be True or False, got {row['enabled']!r}")
        for col in ("load_factor", "transfer_share"):
            if pd.notna(row[col]) and not 0 <= row[col] <= 1:
                raise ValueError(f"'{rid}': {col} must be between 0 and 1, got {row[col]}")
        if any(len(d) != 4 or d[0] not in SETTINGS for d in row["dated"]):
            raise ValueError(f"'{rid}': dated changes must be (setting, value, start, end), setting one of {SETTINGS}")


# =====================================================================
# Applying changes
# =====================================================================

def apply(sim, state, change):
    """The state after one change (the input is not modified)."""
    if change.side == "hotel":
        return State(state.network, state.hotel + (change,))
    net, p, kind = state.network.copy(), change.params, change.kind
    if kind == "add_route":
        net = _add(sim, net, p["country"], p["city"], p["airline"], p["seats"], p["pattern"], p)
    elif kind == "add_country" and p["routes"] is not None:
        for city, airline, seats, pattern in p["routes"]:
            net = _add(sim, net, p["country"], city, airline, seats, pattern, p)
    elif kind in ("add_country", "remove_country"):
        for rid in _country_routes(net, p["country"]):
            _set(net, rid, p, enabled=kind == "add_country")
    elif kind == "reset_route":
        rid = find(net, p["route"])
        if net.at[rid, "added"]:
            net = net.drop(index=rid)
        else:
            net.loc[rid] = sim._data_network.loc[rid]
    else:
        rid = find(net, p["route"])
        values = {"enable_route": lambda: {"enabled": True},
                  "disable_route": lambda: {"enabled": False},
                  "set_pattern": lambda: {"pattern": p["pattern"]},
                  "set_seats": lambda: {"seats": float(p["seats"]) if p["seats"] is not None
                                        else net.at[rid, "seats"] * (1 + p["pct"] / 100)},
                  "set_load_factor": lambda: {"load_factor": p["value"]},
                  "set_transfer_share": lambda: {"transfer_share": p["value"]}}
        if kind not in values:
            raise ValueError(f"Unknown change '{kind}'")
        _set(net, rid, p, **values[kind]())
    return State(net, state.hotel)


def _add(sim, net, country, city, airline, seats, pattern, p):
    rid = f"{country} | {city} | {airline}"
    if rid in net.index:
        raise ValueError(f"'{rid}' is already in the network: use enable_route / set_pattern / set_seats")
    if sim.region_of(country) is None:
        if p.get("region") is None:
            raise ValueError(f"No region for '{country}': pass region= (one of {A.regions()})")
        sim.add_country(country, p["region"])
    lf, ts = p.get("load_factor"), p.get("transfer_share")
    row = pd.DataFrame([[country, city, airline, True, pattern_name(pattern), float(seats),
                         np.nan if lf is None else lf, np.nan if ts is None else ts, (),
                         p.get("start"), p.get("end"), True]], columns=COLUMNS, index=[rid])
    row[["start", "end"]] = row[["start", "end"]].astype("datetime64[ns]")
    return pd.concat([net, row])


def _set(net, rid, p, **values):
    """Whole-period settings go in their columns; dated ones are added to the route's 'dated' list."""
    if p.get("start") is None and p.get("end") is None:
        for col, v in values.items():
            net.at[rid, col] = v
    else:
        net.at[rid, "dated"] = net.at[rid, "dated"] + tuple((col, v, p.get("start"), p.get("end")) for col, v in values.items())


def _country_routes(net, country):
    rids = net.index[net["country"].str.lower() == str(country).lower()]
    if not len(rids):
        raise ValueError(f"No routes from '{country}' in the network")
    return rids


# =====================================================================
# Flight model: daily P2P of a route under its settings
# =====================================================================
# A setting is (added, enabled, weekdays or None, seats, load factor, transfer share). Each distinct
# setting is forecast once for the whole period (cached); a route's days take the forecast of the
# setting in force that day.

FIELD = {"enabled": 1, "pattern": 2, "seats": 3, "load_factor": 4, "transfer_share": 5}


def _value(col, v):
    if col == "pattern":
        return None if v == AS_SCHEDULED else tuple(pattern_days(v))
    if col == "seats":
        return round(float(v), 1)
    if col == "enabled":
        return bool(v)
    return None if pd.isna(v) else round(float(v), 4)


def _base(row):
    return (bool(row["added"]),) + tuple(_value(c, row[c]) for c in SETTINGS)


def _scheduled(sim, rid):
    """The setting of a data route as scheduled (None: not a data route)."""
    if rid not in sim._data_network.index:
        return None
    return _base(sim._data_network.loc[rid])


def changed(sim, net, rid):
    """Does the route differ from the data schedule?"""
    if rid not in net.index:
        return rid in sim._data_network.index
    row = net.loc[rid]
    return bool(row["added"]) or bool(row["dated"]) or _base(row) != _scheduled(sim, rid)


def _day_settings(row, dates):
    """The settings a route uses over the period, and which one is in force each day (dated changes: the last
    one covering a day wins)."""
    settings, day = [_base(row)], np.zeros(len(dates), int)
    for col, v, start, end in row["dated"]:
        inside = (dates >= (start or dates[0])) & (dates <= (end or dates[-1]))
        for k in np.unique(day[inside]):
            s = list(settings[k])
            s[FIELD[col]] = _value(col, v)
            if tuple(s) not in settings:
                settings.append(tuple(s))
            day[inside & (day == k)] = settings.index(tuple(s))
    return settings, day


def _outside_life(row, dates):
    """An added route's days before its first / after its last day."""
    if not row["added"]:
        return np.zeros(len(dates), bool)
    return (dates < (_date(row["start"]) or dates[0])) | (dates > (_date(row["end"]) or dates[-1]))


def route_forecast(sim, net, rid):
    """Daily P2P over the period [days] for the route as set in `net`."""
    dates = sim.engine.dates
    if rid not in net.index:
        return np.zeros(len(dates))
    row = net.loc[rid]
    if not row["dated"] and _base(row) == _scheduled(sim, rid):          # as scheduled: one batch for every route
        return _scheduled_p2p(sim).get(rid, np.zeros(len(dates)))
    return route_detail(sim, net, rid)["p2p"].to_numpy()


def route_detail(sim, net, rid):
    """
    Per day of the period, the flight model's forecast for the route as set in `net`: seats, load factor,
    P2P share (NaN on days it does not fly) and P2P passengers. A planner's load factor / transfer share is the
    average over the days its setting is in force (at_average), so a dated change hits its own average.
    """
    dates = sim.engine.dates
    out = pd.DataFrame({"seats": 0.0, "load_factor": np.nan, "p2p_share": np.nan, "p2p": 0.0}, index=dates)
    if rid not in net.index:
        return out
    row = net.loc[rid]
    settings, day = _day_settings(row, dates)
    pieces = []
    for k, s in enumerate(settings):
        if not (day == k).any() or (s[0] and not s[1]):              # unused, or an added route switched off
            continue
        m = _setting_rows(sim, row, rid, s)
        if m is None:
            continue
        m = m[m["date"].isin(dates[day == k])]
        pieces.append(at_average(m, s[4], None if s[5] is None else 1 - s[5]))
    if not pieces:
        return out
    m = pd.concat(pieces)
    m = m.assign(pax=m["seats"] * m["lf"], p2p=m["seats"] * m["lf"] * m["share"])
    g = m.groupby("date")[["seats", "pax", "p2p"]].sum().reindex(dates, fill_value=0.0)
    g.loc[_outside_life(row, dates)] = 0.0
    fly = g["seats"] > 0
    return pd.DataFrame({"seats": g["seats"], "load_factor": (g["pax"] / g["seats"]).where(fly),
                         "p2p_share": (g["p2p"] / g["pax"]).where(fly & (g["pax"] > 0)), "p2p": g["p2p"]})


def _scheduled_p2p(sim):
    """Every data route as scheduled, forecast in one call: {route_id: daily P2P}."""
    cache = sim._cache.setdefault("route_p2p", {})
    if "scheduled" not in cache:
        p = route_p2p(sim._flight, sim.flight_grid, sim.start, set(sim._data_network.index))
        cache["scheduled"] = {r: _daily(sim, g["date"], g["p2p"]) for r, g in p.groupby("route_id")}
    return cache["scheduled"]


def _setting_rows(sim, row, rid, setting):
    """The model's flight-days for a setting's schedule (load factor / transfer share are applied later)."""
    cache = sim._cache.setdefault("route_rows", {})
    key = (rid, setting[:4])
    if key not in cache:
        cache[key] = model_days(sim, rid, _edit(sim, row, rid, setting))
    return cache[key]


def _edit(sim, row, rid, setting):
    """The schedule edit that turns the data's route into this setting (None: as scheduled)."""
    added, enabled, days, seats, lf, transfer = setting
    start, end = sim.start, sim.end
    if added:
        return dict(kind="add_route", route=rid, country=row["country"], city=row["city"], airline=row["airline"],
                    seats=seats, days=list(days), start=start, end=end, business_share=0.0)
    if not enabled:
        return dict(kind="remove_route", route=rid, start=start, end=end)
    if days is not None:
        return dict(kind="weekly_days", route=rid, days=list(days), start=start, end=end, seats=seats)
    scheduled = _scheduled(sim, rid)[3]
    if abs(seats - scheduled) >= 0.5:
        return dict(kind="scale_seats", route=rid, factor=seats / scheduled, start=start, end=end)
    return None


def model_days(sim, rid, edit=None):
    """The flight model's forecast for a route from the forecast start, after a schedule edit (e.g. an
    add_route for a route not in the data): one row per flight-day - date, seats, load factor, P2P share."""
    rids = sim._cache.setdefault("route_ids", route_ids(sim.flight_grid))
    own = sim.flight_grid[rids == rid]
    grid = own if len(own) else sim.flight_grid[rids == rids.iloc[0]]     # a new route: any route's dates
    grid = apply_schedule_edits(grid, [edit]) if edit else grid
    grid = grid[route_ids(grid) == rid]
    if grid.empty or grid["operational"].sum() == 0:
        return None
    model, processor, builder = sim._flight
    rows = builder.build(processor.transform(grid), processor, sim.start, sim.start, stride=1)
    if rows.empty:
        return None
    p = model.predict(rows)
    return pd.DataFrame({"date": pd.to_datetime(rows["date"]).to_numpy(), "seats": rows["seats"].to_numpy(float),
                         "lf": p["lf_hat"].to_numpy(), "share": p["share_hat"].to_numpy()})


def at_average(m, load_factor=None, p2p_share=None):
    """
    A planner's load factor / P2P share as an AVERAGE over the flight-days given, not a constant: the model's
    day-to-day pattern is kept and scaled so that passengers / seats (load factor) and P2P / passengers
    (P2P share) over those days equal the value given. Days are capped at 1 (the scale is found with the cap).
    """
    m = m.copy()
    if load_factor is not None:
        m["lf"] = _scaled(m["lf"].to_numpy(), m["seats"].to_numpy(), load_factor)
    if p2p_share is not None:
        m["share"] = _scaled(m["share"].to_numpy(), (m["seats"] * m["lf"]).to_numpy(), p2p_share)
    return m


def _scaled(values, weights, target):
    """values x k, capped at 1, with the weighted average equal to target (all 1 when target >= 1)."""
    if target >= 0.999:
        return np.ones_like(values)
    if target <= 0 or weights.sum() <= 0:
        return np.zeros_like(values) if target <= 0 else values
    k = 1.0
    for _ in range(50):
        mean = np.average(np.clip(values * k, 0, 1), weights=weights)
        if mean <= 0 or abs(mean - target) < 1e-6:
            break
        k *= target / mean
    return np.clip(values * k, 0, 1)


def _daily(sim, dates, p2p):
    s = pd.Series(np.asarray(p2p, float), index=pd.to_datetime(np.asarray(dates)))
    return s.groupby(level=0).sum().reindex(sim.engine.dates, fill_value=0.0).to_numpy()


def describe(net, rid):
    """A route's settings in words, for the log."""
    if rid not in net.index:
        return "not in network"
    r = net.loc[rid]
    word = lambda col, v: ("on" if v else "disabled") if col == "enabled" else v if col == "pattern" else \
        f"{v:.0f} seats/day" if col == "seats" else f"{col.replace('_', ' ')} {v:.0%}"
    parts = ["disabled"] if not r["enabled"] else (["new"] if r["added"] else []) + [r["pattern"], word("seats", r["seats"])]
    parts += [word(c, r[c]) for c in ("load_factor", "transfer_share") if r["enabled"] and pd.notna(r[c])]
    f = lambda d: f"{d:%d %b %Y}" if d is not None and pd.notna(d) else "..."
    if r["added"] and (pd.notna(r["start"]) or pd.notna(r["end"])):
        parts.append(f"flies {f(r['start'])} - {f(r['end'])}")
    parts += [f"{word(c, v)} {f(s)} - {f(e)}" for c, v, s, e in r["dated"]]
    return ", ".join(parts)


# =====================================================================
# Routes that differ from the schedule: their P2P change and where it goes
# =====================================================================

def flight_effect(sim, net):
    """
    {route_id: ...} for every route that differs from the data schedule:
      p2p, p2p_data   daily P2P now / as scheduled
      net             daily P2P change after substitution: the substitution share of the change is taken
                      from (given to) other routes when another route from the same city still flies that month
      nationality, region, season (the region's seasonal factor, per day)
    """
    routes = [r for r in sim._data_network.index.union(net.index, sort=False) if changed(sim, net, r)]
    if not routes:
        return {}
    months = sim.engine.dates.month.to_numpy()
    codes = pd.factorize(sim.engine.dates.to_period("M"))[0]
    n = codes.max() + 1
    flies, count = {}, {}
    for rid in net.index:                                   # who flies from each city, month by month
        f = np.bincount(codes, weights=route_forecast(sim, net, rid) > 0, minlength=n) > 0
        key = (net.at[rid, "country"], net.at[rid, "city"])
        flies[rid], count[key] = f, count.get(key, 0) + f.astype(int)
    out = {}
    for rid in routes:
        info = (net if rid in net.index else sim._data_network).loc[rid]
        p_data, p_now = route_forecast(sim, sim._data_network, rid), route_forecast(sim, net, rid)
        others = count.get((info["country"], info["city"]), np.zeros(n, int)) - flies.get(rid, False)
        sub = np.where(others[codes] > 0, sim.substitution, 0.0)
        region = sim.region_of(info["country"])
        season = (sim.seasonal[region].reindex(months).fillna(1.0).to_numpy()
                  if region in sim.seasonal.columns else np.ones(len(months)))
        out[rid] = dict(nationality=to_hotel_nationality(info["country"]), region=region, season=season,
                        p2p=p_now, p2p_data=p_data, net=(p_now - p_data) * (1 - sub))
    return out
