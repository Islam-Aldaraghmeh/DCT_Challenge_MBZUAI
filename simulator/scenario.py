"""
A scenario: a named list of changes, built with chainable methods or from a dict.

    s = sim.scenario("Summer test").add_route("Poland", "Gdansk", "Wizz Air", seats=180)
    s = sim.scenario_from_dict({"name": "...", "changes": [{"type": "add_route", ...}]})
"""
import numpy as np

LEVERS = {
    "add_route": "new route: country, city, airline, seats per flight, flights per week",
    "remove_route": "stop a route",
    "set_frequency": "flights per week on a route",
    "scale_capacity": "seats per flight on a route, +/- %",
    "set_load_factor": "share of seats filled on a route",
    "set_transfer_share": "share of a route's passengers connecting onward",
    "set_length_of_stay": "how long guests stay, +/- %",
    "set_conversion": "hotel arrivals per 100 extra passengers (assumption)",
}


def weekdays(per_week):
    """n flights a week spread over the week (0 = Monday)."""
    n = int(per_week)
    if not 1 <= n <= 7:
        raise ValueError("per_week must be between 1 and 7")
    return sorted(set(np.round(np.linspace(0, 7, n, endpoint=False)).astype(int) % 7))


def as_fraction(value):
    """0.9 or 90 -> 0.9"""
    v = float(value)
    return v / 100 if v > 1 else v


class Scenario:

    def __init__(self, sim, name="Scenario"):
        self.sim, self.name, self.changes = sim, name, []

    def _add(self, **change):
        self.changes.append(change)
        return self

    # ---- flights ----------------------------------------------------
    def add_route(self, country, city, airline, seats, per_week=7, days=None, start=None, end=None):
        if self.sim.region_of(country) is None:
            raise ValueError(f"No region for '{country}'. Assign one first: sim.add_country('{country}', region=...) "
                             f"- regions: {self.sim.regions()}")
        return self._add(type="add_route", country=country, city=city, airline=airline, seats=seats,
                         days=list(days) if days is not None else weekdays(per_week), start=start, end=end)

    def remove_route(self, route, start=None, end=None):
        return self._add(type="remove_route", route=self.sim.find_route(route), start=start, end=end)

    def set_frequency(self, route, per_week=None, days=None, start=None, end=None):
        days = list(days) if days is not None else weekdays(per_week)
        return self._add(type="set_frequency", route=self.sim.find_route(route), days=days, start=start, end=end)

    def scale_capacity(self, route, pct, start=None, end=None):
        return self._add(type="scale_capacity", route=self.sim.find_route(route), pct=pct, start=start, end=end)

    def set_load_factor(self, route, value):
        return self._add(type="set_load_factor", route=self.sim.find_route(route), value=as_fraction(value))

    def set_transfer_share(self, route, value):
        return self._add(type="set_transfer_share", route=self.sim.find_route(route), value=as_fraction(value))

    # ---- hotels and assumptions -------------------------------------
    def set_length_of_stay(self, pct, nationality=None, region=None, include_domestic=False):
        """International guests stay pct % longer (negative: shorter). nationality / region: who
        (default: all nationalities). Domestic guests only with include_domestic=True or region='Domestic'."""
        return self._add(type="set_length_of_stay", pct=pct, nationality=nationality, region=region,
                         include_domestic=include_domestic)

    def set_conversion(self, central, low=None, high=None, nationality=None, region=None):
        """Hotel arrivals per 100 extra passengers, for this scenario only."""
        return self._add(type="set_conversion", central=central, low=low if low is not None else central,
                         high=high if high is not None else central, nationality=nationality, region=region)

    # ---- conversion -------------------------------------------------
    def flight_edits(self):
        """Changes as edits for the flight model."""
        out = []
        for c in self.changes:
            t = c["type"]
            if t == "add_route":
                out.append(dict(kind="add_route", route=f"{c['country']} | {c['city']} | {c['airline']}",
                                country=c["country"], city=c["city"], airline=c["airline"], seats=c["seats"],
                                days=c["days"], start=c["start"], end=c["end"], business_share=0.0))
            elif t == "remove_route":
                out.append(dict(kind="remove_route", route=c["route"], start=c["start"], end=c["end"]))
            elif t == "set_frequency":
                out.append(dict(kind="weekly_days", route=c["route"], days=c["days"], start=c["start"], end=c["end"], seats=None))
            elif t == "scale_capacity":
                out.append(dict(kind="scale_seats", route=c["route"], factor=1 + c["pct"] / 100, start=c["start"], end=c["end"]))
            elif t == "set_load_factor":
                out.append(dict(kind="set_load_factor", route=c["route"], value=c["value"]))
            elif t == "set_transfer_share":
                out.append(dict(kind="set_p2p_share", route=c["route"], value=1 - c["value"]))
        return out

    def of_type(self, kind):
        return [c for c in self.changes if c["type"] == kind]

    def to_dict(self):
        return {"name": self.name, "changes": [dict(c) for c in self.changes]}

    @classmethod
    def from_dict(cls, sim, spec):
        s = cls(sim, spec.get("name", "Scenario"))
        for c in spec.get("changes", []):
            c = dict(c)
            kind = c.pop("type")
            if kind not in LEVERS:
                raise ValueError(f"Unknown change type '{kind}'. Use one of: {list(LEVERS)}")
            getattr(s, kind)(**c)
        return s

    def __repr__(self):
        lines = [f"Scenario '{self.name}'"] + [f"  - {c['type']}: " + ", ".join(f"{k}={v}" for k, v in c.items() if k != "type" and v is not None)
                                                for c in self.changes]
        return "\n".join(lines if self.changes else lines + ["  (no changes)"])
