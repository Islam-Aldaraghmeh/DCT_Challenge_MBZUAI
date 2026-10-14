"""
Levers: each function returns a Change for sim.simulate([...]) or sim.apply([...]).

Flights - edit the route network. Each takes start= / end= (dates) to apply to some dates only, e.g.
fewer flights in winter; on each day the last change covering it wins.

    add_route(country, city, airline, seats, pattern)   a new route (region= for a country new to the data;
                                                         load_factor= / transfer_share= to set them, else the model's)
    disable_route(route) / enable_route(route)           stop / restart a route
    reset_route(route)                                   back to the schedule (an added route is removed)
    set_pattern(route, pattern)                          weekly frequency
    set_seats(route, seats=None, pct=None)               seats per operating day (aircraft size): a number or +/- %
    set_load_factor(route, value)                        share of seats filled, period average: 0.85 or 85
    set_transfer_share(route, value)                     share of passengers connecting onward, period average: 0.3 or 30
    add_country(country, routes=None)                    re-enable its routes, or add new ones
    remove_country(country)                              disable every route from it

Load factor and transfer share are period AVERAGES: the flight model's day-to-day forecast is kept and scaled
to them, never replaced by a constant. Left unset, both are the model's own forecast.

Hotels - for chosen nationalities / regions (default: every international nationality):

    set_length_of_stay(pct)                              guests stay pct % longer (negative: shorter)
    add_event(pct, start, end)                           pct % more hotel arrivals (negative: fewer), e.g. a holiday

route:   a route_id ("Country | City | Airline") or words matching one ("london etihad")
pattern: "daily", "weekdays", "weekends", flights per week (1-7) or weekday names ("Mon Wed Fri")
"""
import numpy as np
import pandas as pd

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
PATTERNS = {"daily": [0, 1, 2, 3, 4, 5, 6], "weekdays": [0, 1, 2, 3, 4], "weekends": [5, 6]}
HOTEL = {"set_length_of_stay", "add_event"}

LEVERS = {
    "add_route": "new route: country, city, airline, seats per operating day, weekly pattern",
    "disable_route": "stop a route", "enable_route": "restart a disabled route",
    "reset_route": "back to the schedule (an added route is removed)",
    "set_pattern": "weekly frequency (which days the route operates)",
    "set_seats": "seats per operating day: aircraft size or flights per day",
    "set_load_factor": "share of seats filled", "set_transfer_share": "share of passengers connecting onward",
    "add_country": "re-enable a country's routes, or add new routes from it",
    "remove_country": "disable every route from a country",
    "set_length_of_stay": "guests stay longer / shorter, in %",
    "add_event": "more / fewer hotel arrivals over some dates, in % (events, holidays)",
}


# =====================================================================
# Weekly patterns and values
# =====================================================================

def pattern_days(pattern):
    """A weekly pattern -> weekday numbers (0 = Monday)."""
    given = pattern
    if isinstance(pattern, str) and pattern.strip().isdigit():
        pattern = int(pattern)
    if isinstance(pattern, (int, np.integer)):
        if not 1 <= pattern <= 7:
            raise ValueError("Flights per week must be between 1 and 7")
        return sorted(set(np.round(np.linspace(0, 7, int(pattern), endpoint=False)).astype(int) % 7))
    if isinstance(pattern, str):
        if pattern.strip().lower() in PATTERNS:
            return PATTERNS[pattern.strip().lower()]
        pattern = pattern.replace(",", " ").split()
    lower = [d.lower() for d in DAYS]
    try:
        days = sorted({int(d) if isinstance(d, (int, np.integer)) else lower.index(str(d).lower()[:3]) for d in pattern})
    except (ValueError, TypeError):
        raise ValueError(f"Unknown pattern {given!r}. Use {list(PATTERNS)}, 1-7 flights a week, "
                         f"or weekday names like 'Mon Wed Fri'") from None
    if not days or not set(days) <= set(range(7)):
        raise ValueError(f"Pattern {given!r} has no valid weekdays")
    return days


def pattern_name(pattern):
    days = pattern_days(pattern)
    named = [k for k, v in PATTERNS.items() if v == days]
    return named[0] if named else " ".join(DAYS[d] for d in days)


def as_fraction(value):
    """0.85 or 85 -> 0.85"""
    v = float(value)
    if not 0 <= v <= 100:
        raise ValueError(f"{value} is not a share (0-1 or 0-100)")
    return v / 100 if v > 1 else v


def _date(d):
    return None if d is None or pd.isna(d) else pd.Timestamp(d)


def _when(start, end):
    if start is None and end is None:
        return ""
    f = lambda d: f"{pd.Timestamp(d):%d %b %Y}" if d is not None else "..."
    return f" [{f(start)} - {f(end)}]"


# =====================================================================
# Changes
# =====================================================================

class Change:
    """One lever pulled; build it with the functions below."""

    def __init__(self, kind, label, **params):
        self.kind, self.label, self.params = kind, label, params

    @property
    def side(self):
        return "hotel" if self.kind in HOTEL else "flight"

    def __repr__(self):
        return self.label


def _flight(kind, label, start=None, end=None, **params):
    start, end = _date(start), _date(end)
    return Change(kind, label + _when(start, end), start=start, end=end, **params)


def add_route(country, city, airline, seats, pattern="daily", start=None, end=None, region=None,
              load_factor=None, transfer_share=None):
    """seats per operating day; load_factor / transfer_share: period averages (0.85 or 85) the model's daily
    forecast is scaled to; unset: the flight model's own forecast."""
    name = pattern_name(pattern)
    lf = None if load_factor is None else as_fraction(load_factor)
    ts = None if transfer_share is None else as_fraction(transfer_share)
    return _flight("add_route", f"add {country} | {city} | {airline} ({name}, {seats:.0f} seats)", start, end,
                   country=country, city=city, airline=airline, seats=float(seats), pattern=name, region=region,
                   load_factor=lf, transfer_share=ts)


def disable_route(route, start=None, end=None):
    return _flight("disable_route", f"disable {route}", start, end, route=route)


def enable_route(route, start=None, end=None):
    return _flight("enable_route", f"enable {route}", start, end, route=route)


def reset_route(route):
    return _flight("reset_route", f"reset {route}", route=route)


def set_pattern(route, pattern, start=None, end=None):
    name = pattern_name(pattern)
    return _flight("set_pattern", f"{route}: fly {name}", start, end, route=route, pattern=name)


def set_seats(route, seats=None, pct=None, start=None, end=None):
    """Seats per operating day: a number, or pct % more (negative: fewer) than now."""
    if (seats is None) == (pct is None):
        raise ValueError("Give either seats or pct")
    what = f"{seats:.0f} seats/day" if seats is not None else f"seats {pct:+g}%"
    return _flight("set_seats", f"{route}: {what}", start, end, route=route, seats=seats, pct=pct)


def set_load_factor(route, value, start=None, end=None):
    v = as_fraction(value)
    return _flight("set_load_factor", f"{route}: load factor {v:.0%}", start, end, route=route, value=v)


def set_transfer_share(route, value, start=None, end=None):
    v = as_fraction(value)
    return _flight("set_transfer_share", f"{route}: transfer share {v:.0%}", start, end, route=route, value=v)


def add_country(country, routes=None, start=None, end=None, region=None):
    """routes None: enable every route from the country in the network.
    routes: [(city, airline, seats), (city, airline, seats, pattern), ...] -> new routes (default daily)."""
    if routes is not None:
        routes = [tuple(r) + ("daily",) * (4 - len(r)) for r in routes]
        label = f"add {country} ({len(routes)} new route{'s' if len(routes) > 1 else ''})"
    else:
        label = f"add {country} (enable its routes)"
    return _flight("add_country", label, start, end, country=country, routes=routes, region=region)


def remove_country(country, start=None, end=None):
    return _flight("remove_country", f"remove {country}", start, end, country=country)


def _who(nationality, region):
    if nationality is not None:
        return ", ".join([nationality] if isinstance(nationality, str) else list(nationality))
    return region or "all nationalities"


def set_length_of_stay(pct, nationality=None, region=None, start=None, end=None):
    """Guests stay pct % longer (negative: shorter). nationality: a name or list; region: a region
    name. Default: every international nationality (domestic: nationality="DOMESTIC" or region="Domestic")."""
    start, end = _date(start), _date(end)
    return Change("set_length_of_stay", f"length of stay {pct:+g}% ({_who(nationality, region)})" + _when(start, end),
                  pct=float(pct), nationality=nationality, region=region, start=start, end=end)


def add_event(pct, start, end, nationality=None, region=None, name="event"):
    """pct % more hotel arrivals (negative: fewer) between start and end, e.g. a festival or a
    source-market holiday. Who: as in set_length_of_stay."""
    start, end = _date(start), _date(end)
    return Change("add_event", f"{name}: arrivals {pct:+g}% ({_who(nationality, region)})" + _when(start, end),
                  pct=float(pct), nationality=nationality, region=region, start=start, end=end)
