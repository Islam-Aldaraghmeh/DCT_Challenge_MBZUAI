"""
Every call the UI guide (UI_ALIGNMENT.md) tells the UI's server to make, run once, printing the reference values
the UI's numbers must match. Run from the repository root:  python handoff/reference_values.py
"""
import warnings
warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd

from simulator import (Simulator, add_route, disable_route, remove_country, set_load_factor, set_pattern, set_seats,
                       add_event)
from simulator import network as N
from simulator.simulation import SEASONS, periods

sim = Simulator.load(verbose=False)
p = lambda *a: print(*a, flush=True)

p("== 1. Calendar")
p("today (first forecast day):", sim.start.date(), "| last day:", sim.end.date(), "| recorded hotel days to:", sim.hotel["date"].max().date())
axis = pd.date_range("2025-07-01", sim.end)
p("seasons:", [(s, g.index.min().date(), g.index.max().date()) for s, g in pd.Series(periods(axis, "season"), index=axis).groupby(lambda d: periods(pd.DatetimeIndex([d]), "season")[0], sort=False)])

p("\n== 2. Hotel guests, no changes")
g = sim.guests(freq="d", start="2025-07-01")
p("ALL guests 2025-07-31 (recorded):", g.loc["2025-07-31", "observed"])
p("ALL guests 2025-08-01 forecast / low / high:", g.loc["2025-08-01", ["hotel forecast", "hotel forecast low", "hotel forecast high"]].round(1).tolist())
gi = sim.guests(freq="d", segment="international")
p("INTERNATIONAL guests 2025-08-01 forecast:", round(gi.loc["2025-08-01", "hotel forecast"], 1))
gm = sim.guests(freq="m", nationality="INDIA")
p("INDIA guests per day, Dec 2025 average / low / high:", gm.loc["2025-12-01", ["hotel forecast", "hotel forecast low", "hotel forecast high"]].round(1).tolist())
b = sim.baseline("month")
p("ALL arrivals Aug 2025 / low / high:", b.loc[pd.Timestamp("2025-08-01"), ["arrivals", "arrivals low", "arrivals high"]].tolist())
p("ALL guest nights Aug 2025 / low / high:", b.loc[pd.Timestamp("2025-08-01"), ["guest_nights", "guest_nights low", "guest_nights high"]].tolist())
e, j = sim.engine, sim.series.index("UNITED KINGDOM")
p("UNITED KINGDOM 2025-08-01 equation terms: arrivals", round(e.arrivals[0, j], 3), "same-day", round(e.same_day[0, j], 3),
  "departures", round(e.departures[0, j], 3), "guests", round(e.guests[0, j], 3), "| guests 2025-07-31", sim.hotel[(sim.hotel.series == "UNITED KINGDOM") & (sim.hotel.date == "2025-07-31")]["guests"].iloc[0])

p("\n== 3. Flights, no changes")
f = sim.p2p(freq="m", start="2025-07-01")
p("ALL routes P2P Aug 2025 (per-day average) forecast / low / high:", f.loc["2025-08-01", ["flight forecast", "flight forecast low", "flight forecast high"]].round(1).tolist())
lon = "United Kingdom | London | Etihad Airways"
d = N.route_detail(sim, sim.network, lon)
p("London-Etihad 2025-08-01 seats / load factor / P2P share / P2P:", d.loc["2025-08-01"].round(4).tolist())
p("London-Etihad load factor over Aug 2025 - Feb 2026: min", round(d["load_factor"].min(), 3), "max", round(d["load_factor"].max(), 3), "distinct", d["load_factor"].round(4).nunique())

p("\n== 4. Scenarios (each from the schedule in the data)")
def run(name, changes, **kw):
    results, c = sim.simulate(changes, freq="month", **kw)
    t = c.total.sum()
    p(f"{name}: arrivals {t['arrivals']:+,.1f} ({t['arrivals low']:+,.1f} to {t['arrivals high']:+,.1f}) | guest nights "
      f"{t['guest nights']:+,.1f} ({t['guest nights low']:+,.1f} to {t['guest nights high']:+,.1f})")
    return results, c
run("S1 disable London-Etihad", [disable_route(lon)])
_, c = run("S2 add Gdansk-Wizz Air 3/week, 230 seats, 2025-10-01..2026-02-28, model load factor",
           [add_route("Poland", "Gdansk", "Wizz Air", 230, 3, "2025-10-01", "2026-02-28")])
gd = N.route_detail(sim, c.after.network, "Poland | Gdansk | Wizz Air"); fly = gd[gd["seats"] > 0]
p("   flight-days", len(fly), "| weekdays", sorted(set(fly.index.day_name().str[:3])), "| P2P per flight-day min / median / max",
  round(fly["p2p"].min(), 1), round(fly["p2p"].median(), 1), round(fly["p2p"].max(), 1), "| load factor", round(fly["load_factor"].min(), 3), "-", round(fly["load_factor"].max(), 3))
_, c = run("S3 London-Etihad average load factor 0.95", [set_load_factor(lon, 0.95)])
ld = N.route_detail(sim, c.after.network, lon)
p("   seat-weighted load factor", round((ld["load_factor"] * ld["seats"]).sum() / ld["seats"].sum(), 4), "| distinct daily values", ld["load_factor"].round(4).nunique())
_, c = run("S4 London-Etihad 14 flights/week from 2025-11-01", [set_pattern(lon, "daily", "2025-11-01", "2026-03-31"),
                                                                 set_seats(lon, seats=407 * 2, start="2025-11-01", end="2026-03-31")])
ld = N.route_detail(sim, c.after.network, lon)
p("   seats per day before 2025-11-01:", round(ld.loc["2025-10-15", "seats"], 1), "| from 2025-11-01:", round(ld.loc["2025-11-15", "seats"], 1))
_, c = run("S5 remove Saudi Arabia in January 2026", [remove_country("Saudi Arabia", "2026-01-01", "2026-01-31")])
sa = [r for r in c.after.network.index if r.startswith("Saudi Arabia")]
p("   Saudi routes:", len(sa), "| P2P in January after:", round(sum(N.route_detail(sim, c.after.network, r).loc["2026-01"].p2p.sum() for r in sa), 1))
_, c = run("S6 event +20% arrivals, Western Europe, 2025-12-20..2026-01-03", [add_event(20, "2025-12-20", "2026-01-03", region="Western Europe")])
_, c = run("S7 disable London-Etihad, UK conversion 30 per 100", [disable_route(lon)], conversion={"UNITED KINGDOM": 30})
_, c = run("S8 disable London-Etihad + 15% Indian, 5% US passengers on UK flights", [disable_route(lon)],
           passenger_mix={"United Kingdom": {"INDIA": 0.15, "UNITED STATES OF AMERICA": 0.05}})
p("   by nationality:", c.summary()["arrivals"].to_dict())
results, c = run("S9 all of S1 + S2 + S6 together", [disable_route(lon), add_route("Poland", "Gdansk", "Wizz Air", 230, 3, "2025-10-01", "2026-02-28"),
                                                     add_event(20, "2025-12-20", "2026-01-03", region="Western Europe")])
p("   each alone:", [(r.name[:40], round(r.total["arrivals"].sum(), 1)) for r in results])
p("   by season:", c.at("season").total[["arrivals", "guest nights"]].round(1).to_dict("index"))
p("   explanation:", repr(c))

p("\n== 5. Assumptions")
p("conversion per 100 (low / central / high): UK", sim.conversion.loc["UNITED KINGDOM", ["low", "central", "high"]].astype(float).round(1).tolist(),
  "| INDIA", sim.conversion.loc["INDIA", ["low", "central", "high"]].astype(float).round(1).tolist(), "| AUSTRALIA (", sim.conversion.loc["AUSTRALIA", "source"], ")",
  sim.conversion.loc["AUSTRALIA", ["low", "central", "high"]].astype(float).round(1).tolist())
p("seasonal factor Western Europe, Dec:", round(sim.seasonal.loc[12, "Western Europe"], 3), "| substitution:", sim.substitution)
