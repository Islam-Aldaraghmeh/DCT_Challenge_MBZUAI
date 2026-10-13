"""
simulate(): what changes do to hotel demand - new arrivals and guest nights, by source market
(nationality) and period, each with a low-high range.

    results, combined = sim.simulate([add_route(...), remove_country(...), ...], freq="month")

results[i] is change i on its own, against the state before; combined is all of them, one after
the other (its log shows each step). The state is the route network plus hotel-side changes.

    extra arrivals (nationality, day) = net P2P change from its own country (day)
                                        x seasonal factor (region, month) x conversion rate / 100
                                      + events (pct % of the baseline arrivals)

Passenger mix (optional, a planner assumption): the conversion rate is measured per nationality on
its own country's flights - extra British arrivals per extra passenger from the UK - so it stays as
it is. Other nationalities on a country's flights are ADDED on top:

    extra arrivals (other nationality n) = net P2P change x seasonal factor x share of n on board
                                           x n's own conversion rate / 100
    sim.passenger_mix = {"United Kingdom": {"INDIA": 0.15, "UNITED STATES OF AMERICA": 0.05}}
    guests in house: the guest identity with the departure model's baseline rates (divided by the
                     length-of-stay factor); guest nights over a period = the sum of guests in house

Range: low / high put every conversion rate at the 10th / 90th percentile of its re-estimates on
resampled weeks of history - the conversion rate is the largest uncertainty in a scenario. Rates
set by hand (conversion=, or the table) have no range.
"""
from dataclasses import dataclass

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from simulator import assumptions as A
from simulator import network as N
from flight_src.utils import to_hotel_nationality
from simulator.changes import Change
from simulator.engine import stay_curve

LEVELS = A.LEVELS
FREQS = ("day", "week", "month", "season")
SEASONS = {11: "winter", 12: "winter", 1: "winter", 2: "winter", 3: "winter", 4: "spring", 5: "spring",
           6: "summer", 7: "summer", 8: "summer", 9: "autumn", 10: "autumn"}       # Abu Dhabi's tourism year


def periods(dates, freq):
    """Period of each date: 'day', 'week' (Monday start), 'month' or 'season' ('winter 2025/26', 'summer 2025')."""
    if freq == "day":
        return pd.Index(dates, name="day")
    if freq == "week":
        return pd.Index(dates.to_period("W-SUN").start_time, name="week")
    if freq == "month":
        return pd.Index(dates.to_period("M").start_time, name="month")
    if freq == "season":
        season = dates.month.map(SEASONS)
        year = dates.year - ((season == "winter") & (dates.month <= 3))
        return pd.Index([f"winter {y}/{(y + 1) % 100:02d}" if s == "winter" else f"{s} {y}" for s, y in zip(season, year)],
                        name="season")
    raise ValueError(f"freq must be one of {FREQS}")


# =====================================================================
# Rates and hotel-side changes
# =====================================================================

def conversion_rates(sim, conversion=None):
    """(nationality, region) -> (low, central, high) hotel arrivals per 100 extra P2P passengers.
    conversion overrides the table: one number for every nationality, or {nationality or region: rate}."""
    if conversion is not None and not isinstance(conversion, dict):
        return lambda nationality, region: (float(conversion),) * 3
    override = {str(k).upper(): float(v) for k, v in (conversion or {}).items()}

    def rates(nationality, region):
        for key in (nationality, str(region).upper()):
            if key in override:
                return (override[key],) * 3
        if nationality in sim.conversion.index:
            return tuple(sim.conversion.loc[nationality, LEVELS].astype(float))
        return sim._new_country_rates.get(nationality, A.fallback_rates(sim.conversion, region))
    return rates


def passenger_mixes(sim, override=None):
    """{route country's nationality: {other nationality: share of passengers}}: sim.passenger_mix,
    updated by override (this call only)."""
    out = {}
    for source in (sim.passenger_mix, override or {}):
        for country, mix in source.items():
            own, mix = to_hotel_nationality(country), {str(n).upper(): float(v) for n, v in mix.items()}
            unknown = set(mix) - set(sim.series) - {"DOMESTIC"}
            if unknown or "DOMESTIC" in mix:
                raise ValueError(f"passenger mix for {country}: not international hotel nationalities {sorted(unknown) or ['DOMESTIC']}")
            if own in mix:
                raise ValueError(f"passenger mix for {country}: {own.title()} itself is already measured - list only the others")
            if min(mix.values(), default=0) < 0 or sum(mix.values()) > 1:
                raise ValueError(f"passenger mix for {country}: shares must be >= 0 and add up to at most 1")
            out[own] = mix
    return out


def _selected(sim, cols, change):
    """Columns a hotel-side change applies to: its nationalities / region, else every international one."""
    nat, region = change.params["nationality"], change.params["region"]
    if nat is not None:
        names = {str(n).upper() for n in ([nat] if isinstance(nat, str) else nat)}
        unknown = names - set(cols)
        if unknown:
            raise ValueError(f"Unknown nationality {sorted(unknown)}")
        return np.array([c in names for c in cols])
    if region is not None:
        return np.array([sim.region_of(c) == region for c in cols])
    return np.array([c != "DOMESTIC" for c in cols])


def _hotel_side(sim, changes, cols, base):
    """Extra arrivals from events and the length-of-stay factor, [days, cols] each."""
    dates = sim.engine.dates
    events, stay = np.zeros_like(base), np.ones_like(base)
    for c in changes:
        p = c.params
        days = ((dates >= (p["start"] or dates[0])) & (dates <= (p["end"] or dates[-1])))[:, None]
        cell = days & _selected(sim, cols, c)[None, :]
        if c.kind == "add_event":
            events += np.where(cell, base * p["pct"] / 100, 0.0)
        else:
            stay *= np.where(cell, 1 + p["pct"] / 100, 1.0)
    return events, stay


# =====================================================================
# One state -> daily arrivals and guests
# =====================================================================

def _outcome(sim, state, effects, rates, mixes, cols):
    """Daily arrivals and guests in house [days, cols] per conversion level, and the route effects."""
    S, idx = len(sim.series), {c: j for j, c in enumerate(cols)}
    base = np.zeros((len(sim.engine.dates), len(cols)))
    base[:, :S] = sim.engine.arrivals
    events, stay = _hotel_side(sim, state.hotel, cols, base)
    flights = {l: np.zeros_like(base) for l in LEVELS}
    for e in effects.values():
        to = {e["nationality"]: rates(e["nationality"], e["region"])}          # own nationality, as measured
        for n, share in mixes.get(e["nationality"], {}).items():             # others on board: share x their rate
            to[n] = tuple(share * r for r in rates(n, sim.region_of(n)))
        e["rates"] = tuple(sum(r[i] for r in to.values()) for i in range(3))   # all nationalities, per 100 passengers
        for n, rs in to.items():
            for l, r in zip(LEVELS, rs):
                flights[l][:, idx[n]] += e["net"] * e["season"] * r / 100
    out = {}
    for l in LEVELS:
        arrivals = np.maximum(base + events + flights[l], 0)      # a nationality cannot lose more arrivals than it has
        guests = np.zeros_like(arrivals)
        guests[:, :S] = sim.engine.roll(arrivals[:, :S], stay[:, :S])
        for j in range(S, len(cols)):                 # nationalities new to the hotel data
            los = float(sim.stay.get(sim.region_of(cols[j]), sim.stay.mean()))
            guests[:, j] = stay_curve(arrivals[:, j], los * stay[:, j])
        out[l] = (arrivals, guests)
    return out, effects


def _log(sim, steps, outcomes):
    """What each step did, in total (steps) and route by route (log; hotel-side changes get one row)."""
    totals, rows = [], []
    for k, change, before, after in steps:
        (a, ea), (b, eb) = outcomes[id(before)], outcomes[id(after)]
        totals.append({"step": k, "change": change.label,
                       **{f"{m} change": (b["central"][i] - a["central"][i]).sum() for i, m in enumerate(("arrivals", "guest nights"))}})
        if change.side == "hotel":
            rows.append({"step": k, "change": change.label, "arrivals change": totals[-1]["arrivals change"]})
            continue
        for rid in dict.fromkeys(list(ea) + list(eb)):
            e0, e1 = ea.get(rid), eb.get(rid)
            arr = lambda e: 0.0 if e is None else e["net"] * e["season"] * e["rates"][1] / 100
            net = lambda e: 0.0 if e is None else e["net"]
            if np.allclose(arr(e1), arr(e0)) and np.allclose(net(e1), net(e0)):
                continue
            e = e1 or e0
            rows.append({"step": k, "change": change.label, "route_id": rid, "nationality": e["nationality"],
                         "before": N.describe(before.network, rid), "after": N.describe(after.network, rid),
                         "P2P before": N.route_forecast(sim, before.network, rid).sum(),
                         "P2P after": N.route_forecast(sim, after.network, rid).sum(),
                         "P2P change after substitution": np.sum(net(e1) - net(e0)),
                         "conversion per 100 (all nationalities)": e["rates"][1],
                         "arrivals change": np.sum(arr(e1) - arr(e0))})
        capped = totals[-1]["arrivals change"] - sum(r["arrivals change"] for r in rows if r["step"] == k)
        if abs(capped) > 0.5:
            rows.append({"step": k, "change": change.label, "route_id": "(hotel arrivals cannot fall below zero)",
                         "arrivals change": capped})
    log = pd.DataFrame(rows)
    if len(log) and "P2P before" in log:
        log.insert(log.columns.get_loc("P2P after") + 1, "P2P change", log["P2P after"] - log["P2P before"])
    return pd.DataFrame(totals).set_index("step"), log


# =====================================================================
# Results
# =====================================================================

@dataclass(repr=False)
class ChangeResult:
    """
    What changes do to hotel demand, against the state before them.

    name          what was changed
    freq          'day', 'week' (Monday start), 'month' or 'season'; result.at(freq) for another
    total         per period: change in new arrivals and in guest nights, each with low / high
    arrivals      change in new arrivals, periods x guest series (45 nationalities + DOMESTIC)
    guest_nights  change in guest nights (guests in house summed over the period), periods x series
    steps         what each step did: change in arrivals and guest nights (central)
    log           what each step did, route by route
    before, after the states either side (route network + hotel-side changes)
    low / high:   every conversion rate at the 10th / 90th percentile of its re-estimates
    """
    name: str
    freq: str
    total: pd.DataFrame
    arrivals: pd.DataFrame
    guest_nights: pd.DataFrame
    steps: pd.DataFrame
    log: pd.DataFrame
    before: N.State
    after: N.State
    daily: dict                 # {level: (arrivals, guests) changes [days, series]}, dates, columns, regions

    @classmethod
    def build(cls, name, freq, daily, steps, log, before, after):
        when = periods(daily["dates"], freq)
        frame = lambda x: pd.DataFrame(x, index=daily["dates"], columns=daily["columns"]).groupby(when.values, sort=False).sum().rename_axis(freq)
        per = {l: [frame(x) for x in daily[l]] for l in LEVELS}
        total = pd.DataFrame(index=per["central"][0].index)
        for i, metric in enumerate(("arrivals", "guest nights")):
            levels = [per[l][i].sum(axis=1) for l in LEVELS]
            total[metric] = levels[1]
            total[f"{metric} low"] = np.minimum(levels[0], levels[2])      # removals: the low rate is the smaller loss
            total[f"{metric} high"] = np.maximum(levels[0], levels[2])
        return cls(name, freq, total, per["central"][0], per["central"][1], steps, log, before, after, daily)

    def at(self, freq):
        """The same result per 'day', 'week', 'month' or 'season'."""
        return ChangeResult.build(self.name, freq, self.daily, self.steps, self.log, self.before, self.after)

    def summary(self, by="nationality"):
        """Whole period, by 'nationality' or 'region': change in arrivals and guest nights with ranges."""
        cols, out = self.daily["columns"], {}
        keys = cols if by == "nationality" else [self.daily["regions"][c] for c in cols] if by == "region" else None
        if keys is None:
            raise ValueError("by must be 'nationality' or 'region'")
        for i, metric in enumerate(("arrivals", "guest nights")):
            levels = [pd.Series(self.daily[l][i].sum(axis=0), index=cols).groupby(keys).sum() for l in LEVELS]
            out[metric], out[f"{metric} low"], out[f"{metric} high"] = levels[1], np.minimum(levels[0], levels[2]), np.maximum(levels[0], levels[2])
        t = pd.DataFrame(out).rename_axis(by)
        t = t[(t.abs() > 0.5).any(axis=1)]
        return t.reindex(t["guest nights"].abs().sort_values(ascending=False).index).round(0)

    def plot(self, metric="guest nights", ax=None):
        """Change per period with the low-high range."""
        t = self.total
        ax = ax or plt.subplots(figsize=(10, 3.6))[1]
        labels = [f"{p:%d %b %Y}" if self.freq in ("day", "week") else f"{p:%b %Y}" if self.freq == "month" else p for p in t.index]
        c, lo, hi = t[metric], t[f"{metric} low"], t[f"{metric} high"]
        ax.bar(labels, c, yerr=[(c - lo).clip(lower=0), (hi - c).clip(lower=0)], capsize=3, color="tab:blue", alpha=0.8)
        ax.axhline(0, color="grey", lw=0.8)
        ax.set(ylabel=f"change in {metric}", title=f"{self.name}: change in {metric} per {self.freq} (bars: low - high)")
        ax.tick_params(axis="x", rotation=45 if len(labels) > 7 else 0)
        plt.tight_layout()
        return ax

    def __repr__(self):
        t = self.total.sum()
        g = self.summary()["guest nights"]
        most = "; most affected: " + ", ".join(f"{n.title()} {g[n]:+,.0f}" for n in g.index[:3]) if len(g) else ""
        return (f"{self.name}: arrivals {t['arrivals']:+,.0f} ({t['arrivals low']:+,.0f} to {t['arrivals high']:+,.0f}), "
                f"guest nights {t['guest nights']:+,.0f} ({t['guest nights low']:+,.0f} to {t['guest nights high']:+,.0f}) "
                f"over {len(self.total)} {self.freq}s{most}")


def simulate(sim, changes, freq="month", conversion=None, passenger_mix=None):
    """
    results:  one ChangeResult per change, each applied ALONE to the current state
    combined: all changes one after the other (its log shows each step)
    freq: 'day' / 'week' / 'month' / 'season'
    conversion: hotel arrivals per 100 extra passengers, this call only - one number for every
                nationality, or {nationality or region: rate}; the rest from sim.conversion
    passenger_mix: other nationalities on a country's flights, this call only -
                {country: {nationality: share of passengers}}; added to sim.passenger_mix
    """
    if freq not in FREQS:
        raise ValueError(f"freq must be one of {FREQS}")
    changes = [changes] if isinstance(changes, Change) else list(changes)
    rates, mixes = conversion_rates(sim, conversion), passenger_mixes(sim, passenger_mix)
    start = N.State(sim.network.copy(), tuple(sim.hotel_changes))
    N.check(start.network)
    alone = [N.apply(sim, start, c) for c in changes]
    chain = [start]
    for c in changes:
        chain.append(N.apply(sim, chain[-1], c))

    states = [start] + alone + chain[1:]
    effects = {id(s): N.flight_effect(sim, s.network) for s in states}
    new = sorted({e["nationality"] for eff in effects.values() for e in eff.values()} - set(sim.series))
    cols = list(sim.series) + new
    outcomes = {id(s): _outcome(sim, s, effects[id(s)], rates, mixes, cols) for s in states}
    regions = {c: sim.region_of(c) for c in cols}

    def result(name, steps, after):
        a, b = outcomes[id(start)][0], outcomes[id(after)][0]
        daily = {l: (b[l][0] - a[l][0], b[l][1] - a[l][1]) for l in LEVELS}
        daily.update(dates=sim.engine.dates, columns=cols, regions=regions)
        return ChangeResult.build(name, freq, daily, *_log(sim, steps, outcomes), start, after)

    results = [result(c.label, [(1, c, start, s)], s) for c, s in zip(changes, alone)]
    steps = [(k + 1, c, chain[k], chain[k + 1]) for k, c in enumerate(changes)]
    name = changes[0].label if len(changes) == 1 else f"all {len(changes)} changes"
    return results, result(name, steps, chain[-1])
