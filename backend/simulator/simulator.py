"""
The simulator: one object for every question about flights and hotel demand.

    from simulator import Simulator
    sim = Simulator.load()
    result = sim.run(sim.scenario("Gdansk").add_route("Poland", "Gdansk", "Wizz Air", seats=180))
    result.summary(); result.by("month"); result.plot()

A run takes ~5-10 s: the departure model rolls guests forward day by day for each
conversion level (low / central / high).
"""
import difflib
import re

import numpy as np
import pandas as pd

import matplotlib.pyplot as plt

from bridge_src.aggregate import REGION
from bridge_src.scenario import route_p2p
from bridge_src.signals import country_daily_p2p, nationality_country_map, normal_p2p
from flight_src.reporting import route_ids
from simulator import assumptions as A
from simulator import network as N
from simulator import simulation
from simulator import uncertainty as U
from simulator.changes import LEVERS as CHANGE_LEVERS
from simulator.engine import HotelEngine, own_surprise, route_changes, stay_curve
from simulator.result import LEVELS, Result, aggregate
from simulator.scenario import Scenario, as_fraction
from simulator.training import load_parts

ROUTE_COLUMNS = ["route_id", "date", "country", "city", "p2p_before", "p2p_after", "change", "substitution", "net change"]


class Simulator:

    # =================================================================
    # Set-up
    # =================================================================

    @classmethod
    def load(cls, baseline="forecast", retrain=False, verbose=True):
        """
        Load every model from the model store (model_store.py; anything missing is built once).
        baseline: "forecast" - hotel arrivals forecast from hotel history (default)
                  "actual"   - the arrivals in the test files, where available
        retrain:  rebuild the simulator's own models first
        """
        return cls(load_parts(retrain, verbose), baseline)

    def __init__(self, parts, baseline="forecast"):
        self.flight_grid, self.hotel, self.hotel_test = parts["flight_grid"], parts["hotel"], parts["hotel_test"]
        self._flight, self._departure = parts["flight"], parts["departure"]
        self.start = self.hotel["date"].max() + pd.Timedelta(days=1)
        self.end = self.flight_grid["Date"].max()

        future = self._baseline_arrivals(parts, baseline)
        self.engine = HotelEngine(self._departure, self.hotel, future)
        self.series = self.engine.series
        self._base_guests = self.engine.guests

        self.conversion = A.conversion_table(self.hotel, parts["flight_bridge"], parts["bridge_draws"])
        self.seasonal = A.seasonal_table(self.hotel, self.flight_grid)
        self.stay = A.stay_by_region(self.hotel)
        self.substitution = A.SUBSTITUTION
        self._new_country_rates = {}
        self._route_info = self._routes_table()
        self._baseline_kind = baseline
        self._flight_bridge = parts["flight_bridge"]
        self._cd = country_daily_p2p(self.flight_grid)
        self._nat2country = nationality_country_map(self._cd)
        self._cache = {}
        self._data_network = N.network_table(self)
        self.network = self._data_network.copy()      # editable: one row per route
        self.hotel_changes = []                        # length of stay / events kept with apply()
        self.passenger_mix = {}                        # other nationalities on a country's flights (assumption)
        self._backtest_hotel, self._backtest_flight = parts["backtest_hotel"], parts["backtest_flight"]

    def _baseline_arrivals(self, parts, baseline):
        if baseline == "actual":
            if self.hotel_test is None:
                raise ValueError("baseline='actual' needs the test files in the data folder")
            t = self.hotel_test
            return t[(t["date"] >= self.start) & (t["date"] <= self.end)][["series", "date", "arrivals", "same_day"]]
        f = parts["baseline_arrivals"]
        return f[f["date"] <= self.end]

    def _routes_table(self):
        g = self.flight_grid.assign(route_id=route_ids(self.flight_grid))
        period = g[(g["Date"] >= self.start) & (g["Date"] <= self.end) & (g["operational"] == 1)]
        recent = g[(g["Date"] < self.start) & (g["Date"] >= self.start - pd.Timedelta(days=90)) & (g["operational"] == 1)]
        info = g.drop_duplicates("route_id").set_index("route_id")[["Departure Country Name", "Departure City", "Airline Name"]]
        info.columns = ["country", "city", "airline"]
        info["flights in period"] = period.groupby("route_id").size().reindex(info.index).fillna(0).astype(int)
        info["seats per flight"] = period.groupby("route_id")["Total Seats"].mean().reindex(info.index).round(0)
        info["P2P per flight (last 90 days)"] = (recent.groupby("route_id")["Total P2P"].sum()
                                                 / recent.groupby("route_id").size()).reindex(info.index).round(0)
        return info.sort_index()

    def __repr__(self):
        active = (self._route_info["flights in period"] > 0).sum()
        return (f"Simulator: {self.start:%d %b %Y} - {self.end:%d %b %Y} | {len(self.series)} guest series "
                f"({len(self.series) - 1} international nationalities + domestic) | {active} routes flying in the period")

    # =================================================================
    # Discovery
    # =================================================================

    @property
    def period(self):
        return self.start, self.end

    def routes(self, country=None, city=None, airline=None, active=True):
        """Routes (route_id = 'Country | City | Airline'), optionally filtered (case-insensitive)."""
        t = self._route_info
        for col, val in (("country", country), ("city", city), ("airline", airline)):
            if val:
                t = t[t[col].str.contains(val, case=False)]
        return t[t["flights in period"] > 0] if active else t

    def find_route(self, text):
        """Exact route_id, or a unique match of all words, e.g. 'london etihad'."""
        if text in self._route_info.index:
            return text
        words = [w for w in re.split(r"[\s|]+", text.lower()) if w]
        hits = [r for r in self._route_info.index if all(w in r.lower() for w in words)]
        active = [r for r in hits if self._route_info.at[r, "flights in period"] > 0]
        hits = active if len(active) == 1 else hits
        if len(hits) == 1:
            return hits[0]
        if hits:
            raise ValueError(f"'{text}' matches several routes: {hits[:8]}")
        close = difflib.get_close_matches(text, list(self._route_info.index), n=5, cutoff=0.3)
        raise ValueError(f"No route matches '{text}'. Did you mean: {close}?")

    def nationalities(self):
        """The 45 international nationalities (domestic guests are a segment, not a nationality)."""
        return [x for x in self.series if x != "DOMESTIC"]

    def segment_of(self, series):
        return "domestic" if series == "DOMESTIC" else "international"

    def regions(self):
        return A.regions() + ["Domestic"]

    def levers(self):
        return dict(CHANGE_LEVERS)

    def region_of(self, name):
        n = str(name).upper()
        return "Domestic" if n == "DOMESTIC" else REGION.get(n)

    def add_country(self, country, region):
        """Assign a region to a country new to the data (needed before adding a route from it)."""
        if region not in A.regions():
            raise ValueError(f"Unknown region '{region}'. Use one of: {A.regions()}")
        REGION[str(country).upper()] = region

    # =================================================================
    # Baseline and history
    # =================================================================

    def _baseline_daily(self):
        D, S = len(self.engine.dates), len(self.series)
        return pd.DataFrame({
            "date": np.repeat(self.engine.dates, S), "nationality": np.tile(self.series, D),
            "segment": np.tile([self.segment_of(s) for s in self.series], D),
            "region": np.tile([self.region_of(s) for s in self.series], D),
            "arrivals": self.engine.arrivals.ravel(), "same_day": self.engine.same_day.ravel(),
            "guests": self._base_guests.ravel()})

    def baseline(self, *dims):
        """Expected hotel demand if nothing changes, e.g. baseline('month'), baseline('month', 'region'),
        with an 80% band (low / high) for arrivals and guest nights from the back-tests."""
        a = aggregate(self._baseline_daily(), list(dims), ["arrivals", "same_day", "guests"])
        a = a.rename(columns={"guests": "guest_nights"})
        time = [d for d in dims if d in ("day", "week", "month")]
        freq = {"day": "d", "week": "w", "month": "m"}[time[0]] if time else "all"
        kind = "guests" if self._baseline_kind == "forecast" else "guests_known"
        for metric, col in (("arrivals", "arrivals"), (kind, "guest_nights")):
            low, high = [], []
            for key, value in a[col].items():
                at = dict(zip(dims, key if isinstance(key, tuple) else (key,))) if dims else {}
                who = self._who(at.get("nationality"), at.get("region"), at.get("segment", "all"))
                start = at[time[0]] if time else self.start
                lo, hi = U.apply_band(pd.Series([value], index=[start], name=col), self.start, self.hotel_band(metric, freq, who))
                low.append(lo.iloc[0]); high.append(hi.iloc[0])
            a.insert(a.columns.get_loc(col) + 1, f"{col} low", low)
            a.insert(a.columns.get_loc(col) + 2, f"{col} high", high)
        return a.round(0)

    def history(self, metric="arrivals", by="region", freq="month"):
        """Hotel history: metric 'arrivals' / 'guests' / 'same_day', by 'region' / 'nationality' / None."""
        h = self.hotel.assign(region=[self.region_of(s) for s in self.hotel["series"]], nationality=self.hotel["series"])
        period = h["date"].dt.to_period({"day": "D", "week": "W-SUN", "month": "M", "year": "Y"}[freq]).dt.start_time
        keys = [period.rename(freq)] + ([h[by]] if by else [])
        out = h.groupby(keys)[metric].sum()
        return out.unstack() if by else out

    def flight_history(self, by="region", freq="month"):
        """P2P passengers by 'region' / 'country' / 'route' / None."""
        g = self.flight_grid[self.flight_grid["operational"] == 1]
        g = g.assign(region=g["Departure Country Name"].map(self.region_of), country=g["Departure Country Name"],
                     route=route_ids(g))
        period = g["Date"].dt.to_period({"day": "D", "week": "W-SUN", "month": "M", "year": "Y"}[freq]).dt.start_time
        keys = [period.rename(freq)] + ([g[by]] if by else [])
        out = g.groupby(keys)["Total P2P"].sum()
        return out.unstack() if by else out

    # =================================================================
    # Scenarios
    # =================================================================

    def scenario(self, name="Scenario"):
        return Scenario(self, name)

    def scenario_from_dict(self, spec):
        return Scenario.from_dict(self, spec)

    def _rates(self, nationality, region, scenario):
        if nationality in self.conversion.index:
            rates = tuple(self.conversion.loc[nationality, ["low", "central", "high"]])
        else:
            rates = self._new_country_rates.get(nationality, A.fallback_rates(self.conversion, region))
        for c in scenario.of_type("set_conversion"):
            if ((c["nationality"] is None or str(c["nationality"]).upper() == nationality)
                    and (c["region"] is None or c["region"] == region)):
                rates = (c["low"], c["central"], c["high"])
        return dict(zip(LEVELS, rates))

    def run(self, scenario, substitution=None, seasonal=True):
        """Run a Scenario (or its dict) against the baseline. Returns a Result."""
        sc = scenario if isinstance(scenario, Scenario) else Scenario.from_dict(self, scenario)
        sub = self.substitution if substitution is None else substitution
        edits = sc.flight_edits()
        routes = (route_changes(self._flight, self.flight_grid, self.start, self.end, edits, sub)
                  if edits else pd.DataFrame(columns=ROUTE_COLUMNS))

        dates, series = self.engine.dates, self.series
        D, S = len(dates), len(series)
        extra = {l: np.zeros((D, S)) for l in LEVELS}
        new = []
        if len(routes):
            daily = routes.groupby(["date", "country"])["net change"].sum().reset_index()
            for country, g in daily.groupby("country"):
                nat, region = str(country).upper(), self.region_of(country)
                rates = self._rates(nat, region, sc)
                idx = (g["date"] - self.start).dt.days.to_numpy()
                season = np.array([self.seasonal.at[d.month, region] if seasonal and region in self.seasonal.columns else 1.0
                                   for d in g["date"]])
                base = g["net change"].to_numpy(dtype=float) * season / 100
                if nat in series:
                    for l in LEVELS:
                        extra[l][idx, series.index(nat)] += base * rates[l]
                else:
                    new.append((nat, region, idx, base, rates))

        stay = np.ones(S)
        for c in sc.of_type("set_length_of_stay"):
            who = np.array([(c["nationality"] is None or str(c["nationality"]).upper() == s)
                            and (c["region"] is None or c["region"] == self.region_of(s))
                            and (s != "DOMESTIC" or c.get("include_domestic") or c["region"] == "Domestic")
                            for s in series])
            stay[who] *= 1 + c["pct"] / 100
        stay = None if np.allclose(stay, 1) else stay

        guests, cache = {}, {}
        for l in LEVELS:
            key = extra[l].tobytes()
            if key not in cache:
                cache[key] = (self._base_guests if (stay is None and not extra[l].any())
                              else self.engine.roll(self.engine.arrivals + extra[l], stay))
            guests[l] = cache[key]

        frame = self._baseline_daily().rename(columns={"arrivals": "baseline_arrivals", "guests": "baseline_guests"})
        for l in LEVELS:
            frame[f"arrivals_{l}"] = (self.engine.arrivals + extra[l]).ravel()
            frame[f"guests_{l}"] = guests[l].ravel()
        rows = [frame.drop(columns="same_day")]
        notes = []
        for nat, region, idx, base, rates in new:
            los = float(self.stay.get(region, self.stay.mean()))
            t = pd.DataFrame({"date": dates, "nationality": nat, "segment": "international", "region": region,
                              "baseline_arrivals": 0.0, "baseline_guests": 0.0})
            for l in LEVELS:
                a = np.zeros(D)
                np.add.at(a, idx, base * rates[l])
                t[f"arrivals_{l}"], t[f"guests_{l}"] = a, stay_curve(a, los)
            rows.append(t)
            notes.append(f"{nat.title()} is new to the hotel data: assumed {rates['central']:.0f} hotel arrivals per 100 passengers "
                         f"and a {los:.1f}-night stay ({region} average).")
        return Result(sc.name, pd.concat(rows, ignore_index=True), routes, notes)

    def compare(self, scenarios):
        """Totals of several scenarios (list of Scenario, or {name: Scenario}) side by side."""
        items = scenarios.items() if isinstance(scenarios, dict) else [(s.name, s) for s in scenarios]
        out = {}
        for name, s in items:
            r = s if isinstance(s, Result) else self.run(s)
            t = r.summary()
            out[name] = {f"{m} change ({l})": t.loc[m, f"change ({l})"] for m in ("hotel arrivals", "guest nights") for l in LEVELS}
            out[name]["guest nights change %"] = t.loc["guest nights", "change %"]
        t = pd.DataFrame(out).T
        t[t.columns[:-1]] = t[t.columns[:-1]].round(0)
        t["guest nights change %"] = t["guest nights change %"].round(3)
        return t

    def sensitivity(self, scenario):
        """How much each assumption moves the scenario's extra guest nights (central)."""
        base = self.run(scenario)
        central = base.summary().loc["guest nights", "change (central)"]
        out = {"conversion rate: low end": base.summary().loc["guest nights", "change (low)"],
               "conversion rate: high end": base.summary().loc["guest nights", "change (high)"],
               "substitution 0%": self.run(scenario, substitution=0.0).summary().loc["guest nights", "change (central)"],
               "substitution 40%": self.run(scenario, substitution=0.4).summary().loc["guest nights", "change (central)"],
               "no seasonal pattern": self.run(scenario, seasonal=False).summary().loc["guest nights", "change (central)"]}
        t = pd.DataFrame({"extra guest nights": out})
        t["vs central"] = t["extra guest nights"] - central
        return t.round(0).sort_values("vs central")

    # =================================================================
    # simulate(): changes -> hotel arrivals and guest nights
    # =================================================================

    def simulate(self, changes, freq="month", conversion=None, passenger_mix=None):
        """
        Levers (see sim.levers()) against the current state: sim.network + sim.hotel_changes.
        Returns (results, combined):
          results:  one ChangeResult per change, each applied alone
          combined: all changes one after the other (its log shows each step)
        freq: 'day' / 'week' / 'month' / 'season'.
        conversion: hotel arrivals per 100 extra passengers for this call only - one number for every
                    nationality, or {nationality or region: rate}. sim.conversion changes it for good.
        passenger_mix: other nationalities on a country's flights, added on top of its own nationality
                    (measured), for this call only: {"United Kingdom": {"INDIA": 0.15, ...}}.
                    sim.passenger_mix changes it for good.
        Nothing is modified: apply() keeps changes.
        """
        return simulation.simulate(self, changes, freq, conversion, passenger_mix)

    def apply(self, changes):
        """Keep changes, so later simulate() calls start from them."""
        state = N.State(self.network, tuple(self.hotel_changes))
        for c in [changes] if isinstance(changes, N.Change) else changes:
            state = N.apply(self, state, c)
        self.network, self.hotel_changes = state.network, list(state.hotel)
        return self.network

    def reset(self):
        """Back to the schedule in the data, with no hotel-side changes."""
        self.network, self.hotel_changes = self._data_network.copy(), []
        return self.network

    # =================================================================
    # Assumptions
    # =================================================================

    def assumptions(self):
        return {"conversion (hotel arrivals per 100 extra passengers)": self.conversion.round(1),
                "seasonal factor (month x region)": self.seasonal.round(2),
                "substitution": self.substitution,
                "length of stay by region (for countries new to the data)": self.stay.round(2)}

    def set_conversion(self, central, low=None, high=None, nationality=None, region=None):
        """Change conversion rates for every scenario from now on."""
        low, high = (central if low is None else low), (central if high is None else high)
        if nationality is not None and str(nationality).upper() not in self.conversion.index:
            self._new_country_rates[str(nationality).upper()] = (low, central, high)
            return
        mask = pd.Series(True, index=self.conversion.index)
        if nationality is not None:
            mask &= self.conversion.index == str(nationality).upper()
        if region is not None:
            mask &= self.conversion["region"] == region
        self.conversion.loc[mask, ["low", "central", "high"]] = [low, central, high]

    def set_substitution(self, share):
        self.substitution = as_fraction(share)

    # =================================================================
    # The models directly
    # =================================================================

    def forecast_p2p(self, route, load_factor=None, transfer_share=None, freq="month"):
        """P2P passengers for one route in the period. load_factor / transfer_share: period averages the
        model's daily forecast is scaled to (see network.at_average); unset: the model's own."""
        r = self.find_route(route)
        m = N.model_days(self, r)
        if m is None:
            raise ValueError(f"'{r}' has no flights in the period")
        m = N.at_average(m, as_fraction(load_factor) if load_factor is not None else None,
                         1 - as_fraction(transfer_share) if transfer_share is not None else None)
        t = pd.DataFrame({"date": m["date"], "seats": m["seats"], "load_factor": m["lf"], "p2p_share": m["share"],
                          "p2p": m["seats"] * m["lf"] * m["share"]}).reset_index(drop=True)
        t = t[t["date"] <= self.end]
        if freq == "day":
            lo, hi = U.apply_band(t.set_index("date")["p2p"], self.start, self.flight_band("d", route=r))
            return t.assign(**{"p2p low": lo.to_numpy(), "p2p high": hi.to_numpy()}).round(3)
        t[freq] = t["date"].dt.to_period({"week": "W-SUN", "month": "M"}[freq]).dt.start_time
        t["passengers"] = t["seats"] * t["load_factor"]
        a = t.groupby(freq).agg(operating_days=("date", "size"), seats=("seats", "sum"), passengers=("passengers", "sum"), p2p=("p2p", "sum"))
        a["load_factor"] = a["passengers"] / a["seats"]
        a["p2p_share"] = a["p2p"] / a["passengers"]
        lo, hi = U.apply_band(a["p2p"], self.start, self.flight_band(freq[0], route=r))
        a.insert(a.columns.get_loc("p2p") + 1, "p2p low", lo)
        a.insert(a.columns.get_loc("p2p") + 2, "p2p high", hi)
        return a.drop(columns="passengers").round(3)

    def forecast_guests(self, arrivals=None):
        """
        Guests in house from known daily arrivals, with the departure model.
        arrivals: table with nationality (or series), date, arrivals, same_day (or same_day_guests);
                  default: the test files' arrivals.
        """
        t = self.hotel_test if arrivals is None else arrivals
        if t is None:
            raise ValueError("No arrivals given and no test files found")
        t = t.rename(columns={"series": "nationality", "same_day_guests": "same_day"})
        idx = pd.MultiIndex.from_product([self.engine.dates, self.series], names=["date", "nationality"])
        m = t.set_index(["date", "nationality"])[["arrivals", "same_day"]].reindex(idx).fillna(0.0)
        D, S = len(self.engine.dates), len(self.series)
        arr, same = m["arrivals"].to_numpy().reshape(D, S), m["same_day"].to_numpy().reshape(D, S)
        guests, departures, rate = self.engine.run(arr, same)
        low, high = np.zeros_like(guests), np.zeros_like(guests)
        for j, s in enumerate(self.series):                    # band: this nationality's past daily errors
            lo, hi = U.apply_band(pd.Series(guests[:, j], index=self.engine.dates, name="guests"), self.start,
                                  self.hotel_band("guests_known", "d", [s]))
            low[:, j], high[:, j] = lo.to_numpy(), hi.to_numpy()
        return pd.DataFrame({"nationality": np.tile(self.series, D),
                             "segment": np.tile([self.segment_of(x) for x in self.series], D),
                             "date": np.repeat(self.engine.dates, S),
                             "arrivals": arr.ravel(), "same_day_guests": same.ravel(), "departure_rate": rate.ravel(),
                             "departures": departures.ravel(), "guests": guests.ravel(),
                             "guests low": low.ravel(), "guests high": high.ravel()})

    # =================================================================
    # Nationality mix
    # =================================================================

    def nationality_mix(self, metric="guests", when="recent", days=30, start=None, end=None,
                        include_flights=False, by="nationality"):
        """
        Share (0-1, summing to 1) of international guests by nationality - domestic excluded.

        metric: "guests" (guests in house, i.e. guest nights) or "arrivals"
        when:   "recent"   - observed, the `days` days before the forecast starts
                "forecast" - the forecast period (narrow it with start / end);
                             include_flights adds the observed-flight correction
        by:     "nationality" or "region"
        """
        if metric not in ("guests", "arrivals"):
            raise ValueError("metric must be 'guests' or 'arrivals'")
        intl = self.nationalities()
        if when == "recent":
            h = self.hotel[(self.hotel["date"] >= self.start - pd.Timedelta(days=days)) & (self.hotel["date"] < self.start)]
            totals = h[h["series"].isin(intl)].groupby("series")[metric].sum()
        elif when == "forecast":
            if include_flights:
                arrivals, guests = self.guests_with_flights()
            else:
                arrivals, guests = self.engine.arrivals, self._base_guests
            values = guests if metric == "guests" else arrivals
            keep = np.ones(len(self.engine.dates), bool)
            if start is not None:
                keep &= self.engine.dates >= pd.Timestamp(start)
            if end is not None:
                keep &= self.engine.dates <= pd.Timestamp(end)
            totals = pd.Series(values[keep].sum(axis=0), index=self.series).reindex(intl)
        else:
            raise ValueError("when must be 'recent' or 'forecast'")
        if by == "region":
            totals = totals.groupby(totals.index.map(self.region_of)).sum()
        return (totals / totals.sum()).sort_values(ascending=False).rename("share").rename_axis(by)

    # =================================================================
    # Observed vs forecast, as tables and plots
    # =================================================================

    # =================================================================
    # Uncertainty bands (back-tests; see simulator/uncertainty.py)
    # =================================================================

    def hotel_band(self, metric, freq, who):
        """Past relative errors -> band table for hotel 'arrivals', 'guests' (nothing known) or 'guests_known'
        (from known arrivals), summed over the series `who`, per freq 'd' / 'w' / 'm' / 'all'."""
        key = ("hotel", metric, freq, tuple(sorted(who)))
        bands = self._cache.setdefault("bands", {})
        if key not in bands:
            b = self._backtest_hotel
            last = b.groupby("origin")["date"].max()
            b = b[b["series"].isin(who) & (b["observed"] == 1)]
            forecast = {"arrivals": "arrivals_hat", "guests": "guests_hat", "guests_known": "guests_known_hat"}[metric]
            daily = (b.groupby(["origin", "date"]).agg(actual=("arrivals" if metric == "arrivals" else "guests", "sum"),
                                                      forecast=(forecast, "sum")).reset_index())
            bands[key] = U.band_table(U.past_errors(daily, freq, last, len(self.engine.dates)))
        return bands[key]

    def flight_band(self, freq, route=None, country=None, region=None):
        """Past relative errors of the P2P forecast -> band table, for one route, a country, a region or all routes.
        A route not in the back-test gets a typical route's errors."""
        key = ("flight", freq, route, country, region)
        bands = self._cache.setdefault("bands", {})
        if key not in bands:
            b = self._backtest_flight
            last = b.groupby("origin")["date"].max()
            sel = b if route is None else b[b["route_id"] == route]
            if country is not None:
                sel = sel[sel["Departure Country Name"].str.lower() == country.lower()]
            if region is not None:
                sel = sel[sel["Departure Country Name"].map(self.region_of) == region]
            daily = lambda x: x.groupby(["origin", "date"]).agg(actual=("p2p", "sum"), forecast=("p2p_hat", "sum")).reset_index()
            if sel.empty and route is not None:                # a typical route: every back-test route's errors
                typical = ("flight typical route", freq)
                if typical not in bands:
                    bands[typical] = U.band_table(pd.concat([U.past_errors(daily(g), freq, last, len(self.engine.dates))
                                                             for _, g in b.groupby("route_id")]))
                bands[key] = bands[typical]
            else:
                bands[key] = U.band_table(U.past_errors(daily(sel), freq, last, len(self.engine.dates)))
        return bands[key]

    def _with_bands(self, t, columns, table):
        for col in columns:
            if col in t:
                s = t[col].dropna()
                lo, hi = U.apply_band(s, self.start, table)
                t[f"{col} low"], t[f"{col} high"] = lo, hi
        return t

    @staticmethod
    def _per_period(daily, freq):
        """Daily series / frame -> 'd' daily, 'w' weekly or 'm' monthly average per day."""
        f = str(freq).lower()
        if f not in ("d", "w", "m"):
            raise ValueError("freq must be 'd' (daily), 'w' (weekly) or 'm' (monthly)")
        if f == "d":
            return daily
        rule = "W-SUN" if f == "w" else "M"
        return daily.groupby(daily.index.to_period(rule).start_time).mean()

    def _who(self, nationality, region, segment="all"):
        """Series (columns) selected by segment ('all' / 'international' / 'domestic'), nationality, region."""
        if segment not in ("all", "international", "domestic"):
            raise ValueError("segment must be 'all', 'international' or 'domestic'")
        out = [x for x in self.series if segment == "all" or self.segment_of(x) == segment]
        if nationality is not None:
            names = {str(n).upper() for n in ([nationality] if isinstance(nationality, str) else nationality)}
            out = [s for s in out if s in names]
        if region is not None:
            out = [s for s in out if self.region_of(s) == region]
        if not out:
            raise ValueError(f"No guest series for nationality={nationality}, region={region}")
        return out

    def country_p2p(self, flights="actual"):
        """Daily P2P per departure country [date x country]: actual, or with flights="forecast"
        the flight model's forecast from the forecast start (actual before it)."""
        if flights == "actual":
            return self._cd
        if flights != "forecast":
            raise ValueError("flights must be 'actual' or 'forecast'")
        if "cd_forecast" not in self._cache:
            routes = set(self._route_info.index[self._route_info["flights in period"] > 0])
            f = route_p2p(self._flight, self.flight_grid, self.start, routes)
            f = f.assign(date=pd.to_datetime(f["date"])).pivot_table(index="date", columns="Departure Country Name",
                                                                       values="p2p", aggfunc="sum")
            cd = self._cd.copy()
            cd.loc[cd.index >= self.start] = 0.0
            cd.loc[f.index, f.columns] = f.fillna(0.0)
            self._cache["cd_forecast"] = cd
        return self._cache["cd_forecast"]

    def guests_with_flights(self, flights="actual"):
        """Daily arrivals and guests [days, series] with the hotel forecast corrected by flights:
        arrivals + coefficient x own-country P2P surprise (same day and day before).
        flights: "actual" (observed P2P) or "forecast" (the flight model's P2P, known in advance)."""
        if self._baseline_kind != "forecast":
            raise ValueError("The flight correction applies to the hotel forecast: load with baseline='forecast'")
        key = "flights" if flights == "actual" else f"flights_{flights}"
        if key not in self._cache:
            D, S = len(self.engine.dates), len(self.series)
            rows = pd.DataFrame({"series": np.tile(self.series, D), "date": np.repeat(self.engine.dates, S),
                                 "origin": self.start})
            rows = rows.assign(**own_surprise(self.country_p2p(flights), rows, self._nat2country, normal_p2p))
            extra = self._flight_bridge.predict(rows).reshape(D, S)
            extra[:, self.series.index("DOMESTIC")] = 0.0          # domestic guests are not flight-driven
            arrivals = np.maximum(self.engine.arrivals + extra, 0)
            self._cache[key] = (arrivals, self.engine.run(arrivals)[0])
        return self._cache[key]

    def guests(self, include_flights=False, freq="d", nationality=None, region=None, segment="all", start=None):
        """
        Guests in house per day: 'observed' (hotel data, before the forecast starts), 'hotel forecast' and,
        with include_flights, 'forecast + flights'. freq 'w' / 'm': average per day.
        """
        who = self._who(nationality, region, segment)
        start = pd.Timestamp(start) if start is not None else self.start - pd.Timedelta(days=365)
        h = self.hotel[(self.hotel["series"].isin(who)) & (self.hotel["date"] >= start) & (self.hotel["date"] < self.start)]
        cols = [self.series.index(s) for s in who]
        out = pd.DataFrame({"observed": h.groupby("date")["guests"].sum()})
        fc = pd.DataFrame({"hotel forecast": self._base_guests[:, cols].sum(axis=1)}, index=self.engine.dates)
        if include_flights:
            fc["forecast + flights"] = self.guests_with_flights()[1][:, cols].sum(axis=1)
        t = self._per_period(pd.concat([out, fc], axis=1), freq)
        kind = "guests" if self._baseline_kind == "forecast" else "guests_known"
        return self._with_bands(t, ["hotel forecast", "forecast + flights"], self.hotel_band(kind, freq.lower(), who))

    def p2p(self, freq="d", country=None, region=None, route=None, start=None):
        """P2P passengers per day: 'observed' (actual, before the forecast starts) and 'flight forecast'.
        freq 'w' / 'm': average per day."""
        start = pd.Timestamp(start) if start is not None else self.start - pd.Timedelta(days=365)
        g = self.flight_grid[(self.flight_grid["operational"] == 1) & (self.flight_grid["Date"] >= start)
                             & (self.flight_grid["Date"] < self.start)]           # observed: only before the forecast starts
        g = g.assign(route_id=route_ids(g))
        if "p2p" not in self._cache:
            routes = set(self._route_info.index[self._route_info["flights in period"] > 0])
            f = route_p2p(self._flight, self.flight_grid, self.start, routes)
            f["date"] = pd.to_datetime(f["date"])
            self._cache["p2p"] = f[f["date"] <= self.end]
        f = self._cache["p2p"]
        if route is not None:
            r = self.find_route(route)
            g, f = g[g["route_id"] == r], f[f["route_id"] == r]
        if country is not None:
            g = g[g["Departure Country Name"].str.lower() == country.lower()]
            f = f[f["Departure Country Name"].str.lower() == country.lower()]
        if region is not None:
            g = g[g["Departure Country Name"].map(self.region_of) == region]
            f = f[f["Departure Country Name"].map(self.region_of) == region]
        out = pd.concat([g.groupby("Date")["Total P2P"].sum().rename("observed"),
                         f.groupby("date")["p2p"].sum().rename("flight forecast")], axis=1)
        t = self._per_period(out, freq)
        band = self.flight_band(freq.lower(), route=self.find_route(route) if route is not None else None,
                                country=country, region=region)
        return self._with_bands(t, ["flight forecast"], band)

    @staticmethod
    def _line_plot(t, colors, title, ylabel, start, ax):
        ax = ax or plt.subplots(figsize=(11, 4))[1]
        for col, color in colors.items():
            if col in t:
                s = t[col].dropna()
                ax.plot(s.index, s.values, color=color, lw=1.4 if col == "observed" else 1.2, label=col)
            if f"{col} low" in t:                              # 80% band from the back-tests
                b = t[[f"{col} low", f"{col} high"]].dropna()
                ax.fill_between(b.index, b.iloc[:, 0], b.iloc[:, 1], color=color, alpha=0.18, lw=0,
                                label=f"{col}: 80% band")
        ax.axvline(start, color="grey", ls="--", lw=0.9, label="forecast starts")
        ax.set(title=title, ylabel=ylabel, ylim=(0, None))
        ax.legend(fontsize=9)
        plt.tight_layout()
        return ax

    def plot_guests(self, include_flights=False, freq="d", nationality=None, region=None, segment="all",
                    start=None, ax=None):
        """Observed guests, then the hotel forecast (and, with include_flights, the forecast corrected by
        flights - international nationalities only; domestic guests are never flight-corrected)."""
        t = self.guests(include_flights, freq, nationality, region, segment, start)
        who = nationality or region or {"all": "all guests", "international": "international guests",
                                        "domestic": "domestic guests"}[segment]
        unit = {"d": "per day", "w": "per day (weekly average)", "m": "per day (monthly average)"}[freq.lower()]
        label = "hotel forecast" if self._baseline_kind == "forecast" else "hotel forecast"
        return self._line_plot(t, {"observed": "black", label: "tab:orange", "forecast + flights": "tab:green"},
                               f"Hotel guests in house: {who if isinstance(who, str) else ', '.join(who)}",
                               f"guests in house {unit}", self.start, ax)

    def plot_flights(self, freq="d", country=None, region=None, route=None, start=None, ax=None):
        """Actual P2P passengers up to the forecast start, then the flight model's forecast."""
        t = self.p2p(freq, country, region, route, start)
        who = route or country or region or "all routes"
        unit = {"d": "per day", "w": "per day (weekly average)", "m": "per day (monthly average)"}[freq.lower()]
        return self._line_plot(t, {"observed": "black", "flight forecast": "tab:blue"},
                               f"P2P passengers into Abu Dhabi: {who}", f"P2P passengers {unit}", self.start, ax)

