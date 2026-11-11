"""
Backend - the Workspace: the data, the fitted Forecaster for one forecast date, its back-tests (for the ranges) and
the baseline forecast, all computed once at startup. Every API function is a method here; app.py only serialises.
Numbers are own-nationality hotel guests with measured conversion rates; other nationalities only when a planner's
route setting asks for them (region estimate or their own rate), and then labelled so.

    workspace = Workspace()                      # loads data, models and back-tests from src/cache
    workspace.scenario(request)                  # extra guests: day / week / month x all / nationality / region
    workspace.rank(start, end)                   # guests per 100 seats by departure country
    workspace.route_card(route)                  # one route's facts and history
    workspace.trust() / reveal() / why() / precedents() / plan() / money() / report()
"""
import difflib
import hashlib
import json
import time

import numpy as np
import pandas as pd

from Backend import paths  # noqa: F401  (puts src/ on sys.path)
from Backend import decision_metrics as decision_metrics_module
from Backend import chain, evidence, examples, guest_nights, measurements, ranges, stress_tests
from stage2_flights import flight_train
from stage3_hotels.fast_trees import FastDepartureEnsemble

import config
from Simulator import schedule, uncertainty
from Simulator.evaluation import performance
from Simulator.forecasting import Forecaster
from stage1_load.load_flights import load_flights
from stage1_load.load_hotels import load_test, load_train
from stage4_link import flight_part, other_nationalities
from stage4_link.regions import REGION, canonical_name, is_market, nationality_of, region_of
from stage4_link.route_events import load_route_events

HISTORY_MONTHS = 21            # passengers per month shown on a route card
PERIODS = ["day", "week", "month"]
BREAKDOWNS = ["all", "nationality", "region"]
TOTAL_PERIOD = "month"         # whole-window totals use the paths calibrated at the coarsest level
SMALL = 0.5                    # a nationality whose extra guests stay below this over the window is "not affected"
STAY_MONTH_SHARE = 0.01        # a month enters the stay rate's range only if it carries 1% of the extra nights (tails are noise)
PLAN_MARKETS = 6               # the plan search splits seats across the best six markets (more adds plans no one would pick)
PLAN_MAX_UNITS = 12            # at most 12 seat steps in a search (18,564 splits over six markets); the step grows if needed
PLAN_SEATS_FACTOR = 2          # without a seat budget the search may spend up to twice the greedy plan's seats (room to spread)
PLAN_OPTIONS = 5               # plans returned
MAX_SEAT_MULTIPLE = 4          # the fill of added seats was measured on increases up to 4x a route's seats; beyond is a warning
# the route card's verdict words (decided 10 Nov: oversimple numbers that say what the problem is)
FULL_ABOVE = 0.85              # seats filled at or above this: "planes are full"
ROOM_ABOVE = 0.70              # between this and FULL_ABOVE: "room to fill"; below: "people are not filling the plane"
STAY_MOST_ABOVE = 0.60         # share staying at or above this: "most passengers stay"
STAY_HALF_ABOVE = 0.30         # between this and STAY_MOST_ABOVE: "about half connect onward"; below: "most connect onward"
SEASON_SWINGS = 1.3            # best month over worst month above this: the route "swings" with the season
CHANGED_POINTS = 5             # a rate is "changed vs a year ago" from this many percentage points
SCHEDULE_CHANGED_PCT = 10      # seats a day changed vs a year ago from this percent
LEAN_PCT = 5                   # the model's mean bias on a route beyond this: "leaning high / low"
N_PRECEDENTS = 3
DAY = pd.Timedelta(days=1)

ASSUMPTIONS = [
    "Own nationality only, with measured conversion rates; other nationalities only where the planner asks (labelled).",
    "Added seats on an existing route fill at 93% of the route's forecast rate (measured on past seat changes); "
    "seats cut from a route lose passengers in proportion (routes cut to 0.5-0.8x kept their passengers per seat).",
    "A new route opens at 87% of a comparable mature route from day one (183 real launches; range 0.5-1.6).",
    "A country new to the hotel data converts at its region's median rate (tested on six held-out countries).",
    "The rest of the hotel forecast does not move with the scenario: the extra is the flight part only.",
    "Ranges: the flight model's back-test errors on routes of the same size class, calibrated to 80% coverage, times "
    "the conversion rate's measured range; the doubt about the hotel side (the rest) is not in the extra, it is in "
    "the noise band.",
]


def period_start(date, period):
    return uncertainty.period_start([pd.Timestamp(date)], period)[0]


def seat_splits(n_markets, total_units, cap_units):
    """Every way to give 1..total_units seat steps to n_markets markets, no market above cap_units: a list of tuples."""
    splits = []

    def fill(market, units_left, so_far):
        if market == n_markets - 1:                                      # the last market takes what is given to it
            for units in range(0, min(units_left, cap_units) + 1):
                split = so_far + (units,)
                if sum(split) > 0:
                    splits.append(split)
            return
        for units in range(0, min(units_left, cap_units) + 1):
            fill(market + 1, units_left - units, so_far + (units,))

    fill(0, total_units, ())
    return splits


def period_label(start, period):
    start = pd.Timestamp(start)
    if period == "day":
        return f"{start.day} {start.strftime('%b')}"
    if period == "week":
        return f"W{start.isocalendar().week}"
    return start.strftime("%b %Y")


def title_case(name):
    return str(name).title()


def guests_per_100(row):
    """The route table's formula: 100 x seats filled x share staying x conversion rate (k x season over the window)."""
    return 100 * row["seats_filled"] * row["stay_share"] * row["conversion"]


class Workspace:
    def __init__(self, forecast_date=None):
        started = time.time()
        if forecast_date is None:
            forecast_date = config.HOTEL_TRAIN_END
        self.hotels = pd.concat([load_train(), load_test()], ignore_index=True)
        self.flights = load_flights()
        self.forecaster = Forecaster(self.hotels, self.flights, forecast_date, config.SIMULATOR_HORIZON, history_length=367)
        self.forecaster.fit(forecast_date)
        self.date = pd.Timestamp(forecast_date)
        self.days = self.forecaster.forecast_days(self.date)
        self.window_start, self.window_end = self.days[0], self.days[-1]
        self.days_ahead = np.arange(1, len(self.days) + 1)

        # the baseline, once
        self.baseline_rows = self.forecaster.forecast_routes()
        self.baseline_route_p2p = self.baseline_rows.pivot(index="date", columns="route", values="p2p_hat").reindex(self.days).fillna(0.0)
        self.baseline_arrivals = self.forecaster.forecast_arrivals()
        international = self.baseline_arrivals[self.baseline_arrivals["series"] != "DOMESTIC"]
        self.baseline_wide = international.pivot(index="date", columns="series", values="arrivals_hat").reindex(self.days).fillna(0.0)
        self.baseline_report = self.forecaster.route_arrivals(period="window")
        self.rates = self.forecaster.flight_part_rates["table"]
        self.conversion = self.conversion_per_country()
        self.monthly_conversion = self.conversion_per_country_month()
        self.route_table = self.build_route_table(self.window_start, self.window_end)
        self.known_routes = {route.lower(): route for route in self.flights["route"].unique()}
        self.known_countries = {country.lower(): country for country in self.flights["country"].unique()}
        self.reveal_cache = {}
        self.last_borrowed = []

        # the ranges: back-tests (cached) -> error libraries and calibration factors
        self.backtests = performance.run(self.forecaster, mode="full")
        self.forecaster.fit_uncertainty(mode="full")
        self.flight_library = ranges.flight_error_library(self.forecaster, self.backtests)
        self.flight_factors = ranges.flight_widen_factors(self.backtests)
        self.hotel_library = self.forecaster.error_library["hotel arrivals"]
        self.hotel_factors = self.forecaster.error_library["widen factors"].to_dict()
        self.rate_table = ranges.load_rate_table()
        self.route_events = load_route_events()
        self.added_seat_fill = measurements.added_seat_fill(self.flights, self.date)     # data up to the forecast date only

        # guest nights: the house rolled forward on the baseline arrivals (once), and the average stay table
        self.known_hotels = self.hotels[self.hotels["date"] <= self.date]
        self.hotel_series = set(self.known_hotels["series"].unique())
        # the departure model's trees walked in numpy (stage3_hotels/fast_trees.py): same numbers, 10x faster
        self.fast_departure = FastDepartureEnsemble(self.forecaster.departure_model)
        self.baseline_house = guest_nights.roll(self.fast_departure,
                                                guest_nights.grid_with_forecast(self.known_hotels, self.baseline_arrivals),
                                                self.window_start, self.window_end)
        self.stay_table = guest_nights.average_stay(self.hotels, self.date)
        self.stay_lookup, self.stay_overall = guest_nights.stay_lookup(self.stay_table)
        self.startup_seconds = time.time() - started

    # -----------------------------------------------------------------
    # Baseline helpers
    # -----------------------------------------------------------------

    def conversion_per_country(self):
        """{country: own-nationality hotel guests per P2P passenger over the window} (measured rates, season in)."""
        report = self.baseline_report.set_index("country")
        conversion = report["own"] / report["P2P"].where(report["P2P"] > 0)
        return conversion.fillna(0.0).to_dict()

    def conversion_per_country_month(self):
        """{(country, month start): own guests per P2P passenger} from the baseline, so a route's guests over any
        date range use the conversion of each month (season in)."""
        monthly = self.forecaster.route_arrivals(period="month")
        conversion = monthly["own"] / monthly["P2P"].where(monthly["P2P"] > 0)
        keys = zip(monthly["country"], pd.to_datetime(monthly["period"]))
        return dict(zip(keys, conversion.fillna(0.0)))

    def route_guests_by_day(self, rows):
        """Own-nationality guests per baseline row: P2P x the country's conversion in that month."""
        months = rows["date"].dt.to_period("M").dt.start_time
        conversion = [self.monthly_conversion.get((country, month), 0.0) for country, month in zip(rows["country"], months)]
        return rows["p2p_hat"].to_numpy() * np.asarray(conversion)

    def build_route_table(self, start, end):
        """One row per route flying in the window: facts and guests per 100 seats over [start, end]; a route with no
        flights in the range keeps its facts from the window and gets no number (note says why)."""
        rows = self.baseline_rows[self.baseline_rows["seats"] > 0].copy()
        rows["guests"] = self.route_guests_by_day(rows)
        inside = rows[(rows["date"] >= start) & (rows["date"] <= end)]
        weeks = max(((end - start).days + 1) / 7, 1e-9)
        table = inside.groupby(["route", "country", "city", "airline"]).agg(
            flying_days=("date", "size"), seats=("seats", "sum"), p2p=("p2p_hat", "sum"), guests=("guests", "sum"),
            seats_filled=("lf_hat", "mean"), stay_share=("share_hat", "mean")).reset_index()
        table["days_per_week"] = table["flying_days"] / weeks
        table["seats_per_day"] = table["seats"] / table["flying_days"]
        table["conversion"] = table["guests"] / table["p2p"].where(table["p2p"] > 0)
        table["conversion"] = table["conversion"].fillna(0.0)
        table["guests_per_100_seats"] = 100 * table["guests"] / table["seats"]
        table["note"] = None

        # routes that fly in the window but not in this range: facts from the window, no number
        all_routes = rows.groupby(["route", "country", "city", "airline"]).agg(
            flying_days=("date", "size"), seats=("seats", "sum"), seats_filled=("lf_hat", "mean"), stay_share=("share_hat", "mean")).reset_index()
        missing = all_routes[~all_routes["route"].isin(table["route"])].copy()
        if len(missing):
            window_weeks = len(self.days) / 7
            missing["days_per_week"] = missing["flying_days"] / window_weeks
            missing["seats_per_day"] = missing["seats"] / missing["flying_days"]
            missing["p2p"] = 0.0
            missing["guests"] = 0.0
            missing["conversion"] = missing["country"].map(self.conversion).fillna(0.0)
            missing["guests_per_100_seats"] = np.nan
            missing["note"] = f"no flights between {start.date()} and {end.date()}; facts are for the whole window"
            table = pd.concat([table, missing[table.columns]], ignore_index=True)

        table["region"] = table["country"].map(region_of)
        table["market"] = table["country"].map(is_market)
        table = table.sort_values("guests_per_100_seats", ascending=False, na_position="last").reset_index(drop=True)
        ranked = table["guests_per_100_seats"].notna()
        table["rank"] = np.where(ranked, np.arange(1, len(table) + 1), np.nan)
        return table

    # -----------------------------------------------------------------
    # Names: the data's spelling, whatever case the client sent
    # -----------------------------------------------------------------

    def canonical_route(self, name, new_routes=None):
        """The route name as the flight data spells it ('Country | City | Airline'), matched without case;
        new_routes: {lower-case name: name} of routes a new_route edit creates in the same request."""
        key = " | ".join(part.strip() for part in str(name).split("|")).lower()
        if new_routes and key in new_routes:
            return new_routes[key]
        if key in self.known_routes:
            return self.known_routes[key]
        close = difflib.get_close_matches(key, list(self.known_routes), n=1, cutoff=0.8)
        hint = f" (did you mean {self.known_routes[close[0]]!r}?)" if close else ""
        raise ValueError(f"route {name!r} is not in the flight data{hint}")

    def canonical_country(self, name):
        """The country as the flight data spells it; a country new to the data keeps a tidy spelling of its own."""
        key = str(name).strip().lower()
        if key in self.known_countries:
            return self.known_countries[key]
        return str(name).strip().title()

    def canonical_edits(self, edits):
        """Edits and settings with route and country names in the data's spelling."""
        fixed, new_routes = [], {}
        for edit in edits:
            edit = dict(edit)
            if edit["type"] == "new_route":
                edit["country"] = self.canonical_country(edit["country"])
                edit["city"] = str(edit["city"]).strip()
                edit["airline"] = str(edit["airline"]).strip()
                name = self.edit_route(edit)
                new_routes[name.lower()] = name
            else:
                edit["route"] = self.canonical_route(edit["route"], new_routes)
            fixed.append(edit)
        return fixed

    def canonical_settings(self, settings, edits):
        """Settings keyed by the data's route spelling; a setting on a new route takes the edit's spelling."""
        new_routes = {self.edit_route(edit).lower(): self.edit_route(edit) for edit in edits if edit["type"] == "new_route"}
        fixed = {}
        for route, setting in settings.items():
            key = " | ".join(part.strip() for part in str(route).split("|")).lower()
            fixed[new_routes.get(key) or self.canonical_route(route)] = setting
        return fixed

    def health(self):
        return {"status": "ok", "forecast_date": str(self.date.date()), "window_start": str(self.window_start.date()),
                "window_end": str(self.window_end.date()), "routes": len(self.route_table),
                "startup_seconds": round(self.startup_seconds, 1)}

    def dates(self):
        """The forecast dates with fitted models in the cache."""
        folder = config.CACHE_DIR / "forecaster"
        available = sorted(p.name.split("_")[0] for p in folder.iterdir() if p.is_dir() and (p / "rest_model.joblib").exists())
        return {"default": str(self.date.date()), "available": available}

    # -----------------------------------------------------------------
    # Lists
    # -----------------------------------------------------------------

    def routes(self, start=None, end=None):
        """Every route flying in the window, with guests per 100 seats over [start, end] (default: the window)."""
        table = self.route_table
        if start or end:
            start = pd.Timestamp(start) if start else self.window_start
            end = pd.Timestamp(end) if end else self.window_end
            table = self.build_route_table(start, end)
        records = []
        for _, row in table.iterrows():
            no_number = pd.isna(row["guests_per_100_seats"])
            records.append({"route": row["route"], "country": row["country"], "city": row["city"], "airline": row["airline"],
                            "region": row["region"], "market": bool(row["market"]),
                            "days_per_week": round(float(row["days_per_week"]), 2),
                            "seats_per_day": round(float(row["seats_per_day"])),
                            "seats_filled": round(float(row["seats_filled"]), 3),
                            "stay_share": round(float(row["stay_share"]), 3),
                            "guests_per_100_seats": None if no_number else round(float(row["guests_per_100_seats"]), 1),
                            "rank": None if no_number else int(row["rank"]), "note": row["note"]})
        return records

    def route_schedule(self, route):
        """The route's baseline schedule: seats and forecast P2P on each flying day of the window."""
        route = self.canonical_route(route)
        rows = self.baseline_rows[(self.baseline_rows["route"] == route) & (self.baseline_rows["seats"] > 0)].sort_values("date")
        if rows.empty:
            raise KeyError(route)
        days = [{"date": str(date.date()), "seats": round(float(seats)), "p2p": round(float(p2p), 1)}
                for date, seats, p2p in zip(rows["date"], rows["seats"], rows["p2p_hat"])]
        return {"route": route, "days": days}

    def schedules(self):
        """Every route's baseline schedule at once (the calendar view)."""
        return [self.route_schedule(route) for route in self.route_table["route"]]

    def country_lookup(self, name):
        """A country's canonical spelling, hotel nationality, region, and whether it has hotel data and flights."""
        region = region_of(name)
        if region is None:
            raise KeyError(name)
        country = self.canonical_country(name)
        return {"country": country, "nationality": canonical_name(nationality_of(country)), "region": region,
                "market": is_market(name), "has_flights": country.lower() in self.known_countries}

    def countries(self, include_all=False):
        """The 33 countries with flights (cities and airlines from the data); with include_all, every country of the
        world table too (hotel markets without flights, and countries new to everything), with no cities or airlines."""
        flown = self.flights[self.flights["operational"] == 1]
        records = []
        for country, part in flown.groupby("country"):
            records.append({"country": country, "region": region_of(country), "market": is_market(country), "has_flights": True,
                            "cities": sorted(part["city"].unique()), "airlines": sorted(part["airline"].unique())})
        if include_all:
            known = {record["country"].lower() for record in records}
            for name, region in sorted(REGION.items()):
                pretty = self.canonical_country(name)
                if pretty.lower() in known or canonical_name(pretty) in {canonical_name(r["country"]) for r in records}:
                    continue
                records.append({"country": pretty, "region": region, "market": is_market(name), "has_flights": False, "cities": [], "airlines": []})
        return records

    # -----------------------------------------------------------------
    # Scenario
    # -----------------------------------------------------------------

    def scenario_core(self, request, periods=PERIODS):
        """Everything a scenario needs before it is summarised: the canonical edits and settings, the scenario's route
        rows, the extra passengers per route, and per period the error paths and the extra guests (point and paths)."""
        edits = self.canonical_edits([edit.model_dump() for edit in request.edits])
        settings = self.canonical_settings({route: setting.model_dump() for route, setting in request.route_overrides.items()}, edits)
        flight_overrides = self.flight_overrides(settings, edits)
        country_overrides, others_provenance, conversion_provenance = self.country_overrides(settings)
        if not 0 <= request.added_seat_fill <= 2 or not 0 <= request.new_route_factor <= 2:
            raise ValueError("added_seat_fill and new_route_factor must be between 0 and 2")
        rows = self.forecaster.forecast_routes(edits=edits, route_overrides=flight_overrides or None,
                                               added_seat_fill=request.added_seat_fill, new_route_factor=request.new_route_factor)
        extra_routes = self.extra_passengers(rows)
        route_ratios, paths, point, not_tracked, no_range, borrowed = {}, {}, None, 0.0, [], []
        for period in periods:                   # the error paths are calibrated per period, so one set per period
            route_ratios[period], no_range, borrowed = self.route_ratios(extra_routes, period)
            point, paths[period], not_tracked = self.guest_paths(extra_routes, route_ratios[period], country_overrides)
        return {"edits": edits, "settings": settings, "country_overrides": country_overrides, "rows": rows,
                "extra_routes": extra_routes, "route_ratios": route_ratios, "point": point, "paths": paths,
                "no_range": no_range, "borrowed_range": borrowed,
                "not_tracked": not_tracked, "others_provenance": others_provenance, "conversion_provenance": conversion_provenance}

    def scenario(self, request):
        started = time.time()
        core = self.scenario_core(request)
        edits, rows, extra_routes = core["edits"], core["rows"], core["extra_routes"]
        route_ratios, point, paths, not_tracked = core["route_ratios"], core["point"], core["paths"], core["not_tracked"]
        country_overrides, others_provenance, conversion_provenance = core["country_overrides"], core["others_provenance"], core["conversion_provenance"]
        affected = sorted(point.columns)

        warnings = self.seat_warnings(rows) + self.no_range_warnings(core["no_range"])
        views = self.views(point, paths)
        total = self.window_total(point, paths[TOTAL_PERIOD])
        confidence = self.confidence_sentence(total, core["no_range"], conversion_provenance, self.last_borrowed)
        by_route = self.by_route(edits, extra_routes, route_ratios[TOTAL_PERIOD], country_overrides, core["no_range"])
        verdict, visible_from = self.verdict(views)

        if conversion_provenance == "measured" and self.last_borrowed:
            conversion_provenance = "assumed"                      # a borrowed (region median) rate is in the extra
        provenance = {"extra guests": conversion_provenance, "extra passengers": "modelled", "others": others_provenance,
                      "range": "measured",
                      "added seat fill": "measured" if request.added_seat_fill == schedule.ADDED_SEAT_FILL else "planner",
                      "cold start": "measured" if request.new_route_factor == 0.87 else "planner"}
        years = sorted({self.date.year, self.window_start.year, self.window_end.year})
        return {"forecast_date": str(self.date.date()), "window_start": str(self.window_start.date()),
                "window_end": str(self.window_end.date()), "years": years,
                "normal": round(total["forecast"]), "low": round(total["low"]), "high": round(total["high"]),
                "coverage": ranges.COVERAGE, "verdict": verdict, "visible_from": visible_from, "views": views,
                "by_route": by_route, "affected_nationalities": affected, "warnings": warnings, "confidence": confidence,
                "others_not_tracked": round(not_tracked),
                "provenance": provenance, "range_method": ranges.RANGE_METHOD,
                "seconds": round(time.time() - started, 2),
                "hash": hashlib.sha256(json.dumps(request.model_dump(), sort_keys=True).encode()).hexdigest()[:12]}

    def seat_warnings(self, rows):
        """One line per existing route whose scenario seats exceed MAX_SEAT_MULTIPLE x its baseline seats on some day:
        the fill rule (0.93) was measured on increases up to 4x, beyond that it is extrapolation."""
        baseline = self.baseline_rows.set_index(["route", "date"])["seats"]
        scenario = rows.set_index(["route", "date"])["seats"]
        both = pd.concat([baseline.rename("before"), scenario.rename("after")], axis=1, join="inner")
        both = both[both["before"] > 0]
        too_big = both[both["after"] > MAX_SEAT_MULTIPLE * both["before"]]
        warnings = []
        for route in sorted(set(too_big.index.get_level_values("route"))):
            days = too_big.loc[route]
            worst = float((days["after"] / days["before"]).max())
            warnings.append(f"{route.split(' | ')[1]}: seats go up to {worst:.1f}x the route's schedule on {len(days)} days; the fill "
                            f"of added seats was measured on increases up to {MAX_SEAT_MULTIPLE}x, beyond that it is extrapolation")
        return warnings

    def flight_overrides(self, settings, edits):
        """The planner's load factor / P2P share per route, in the form flight_train.apply_route_overrides takes,
        limited to the setting's start / end, else to the span of the route's edits."""
        spans = {}
        for edit in edits:
            route = self.edit_route(edit)
            first, last = spans.get(route, (edit["start"], edit["end"]))
            spans[route] = (min(first, edit["start"]), max(last, edit["end"]))
        overrides = {}
        for route, setting in settings.items():
            override = {}
            for key in ["load_factor", "p2p_share"]:
                if setting.get(key) is not None:
                    override[key] = setting[key]
            if not override:
                continue
            start, end = spans.get(route, (None, None))
            override["start"] = setting.get("start") or start
            override["end"] = setting.get("end") or end
            overrides[route] = override
        return overrides

    def country_overrides(self, settings):
        """
        {country: {...}} for the modelling layer's per-country overrides, plus two provenance words:
          other_rate   "region": the median measured conversion rate of the country's region (assumed);
                       "rate": the planner's number (planner); others_mix with either
          own_k        the planner's conversion_rate for the route's own nationality (planner)
        A country with two routes set differently keeps the last one.
        """
        overrides = {}
        others_provenance, conversion_provenance = "not estimated", "measured"
        for route, setting in settings.items():
            country = route.split(" | ")[0]
            override = overrides.setdefault(country, {})
            if setting.get("conversion_rate") is not None:
                override["own_k"] = float(setting["conversion_rate"])
                conversion_provenance = "planner"
            choice = setting.get("others", "none")
            if choice == "region":
                override["other_rate"] = self.region_rate(country)
                others_provenance = "assumed"
            elif choice == "rate":
                rate = setting.get("other_rate")
                if rate is None:
                    raise ValueError(f"route {route!r}: others = 'rate' needs an other_rate (0-1 per non-own passenger)")
                override["other_rate"] = float(rate)
                others_provenance = "planner"
            if choice != "none" and setting.get("others_mix"):
                override["others_mix"] = {canonical_name(name): float(share) for name, share in setting["others_mix"].items()}
            if not override:
                del overrides[country]
        nationalities = set(self.hotels["series"].unique())
        other_nationalities.check_overrides(overrides, set(self.known_countries.values()) | set(overrides), nationalities)
        return overrides, others_provenance, conversion_provenance

    def region_rate(self, country):
        """The median measured conversion rate (k) of the hotel nationalities in the country's region (the Forecaster's
        rate table holds measured nationalities only; borrowed rows are added per call, never stored)."""
        measured = self.rates
        same_region = measured[measured["region"] == region_of(country)]
        if len(same_region) >= 2:
            return float(same_region["k"].median())
        return float(measured["k"].median())

    def extra_passengers(self, rows):
        """[days x routes] P2P passengers the scenario adds (negative: removes), routes with any change only."""
        scenario = rows.pivot(index="date", columns="route", values="p2p_hat").reindex(self.days).fillna(0.0)
        columns = sorted(set(scenario.columns) | set(self.baseline_route_p2p.columns))
        extra = scenario.reindex(columns=columns).fillna(0.0) - self.baseline_route_p2p.reindex(columns=columns).fillna(0.0)
        changed = extra.columns[extra.abs().sum() > SMALL]
        return extra[changed]

    def route_ratios(self, extra_routes, period):
        """({route: [paths x days] error multipliers of its extra passengers}, [routes with no range], [routes whose
        range is borrowed]) from the flight model's back-tests, calibrated at this period's level for the route's size
        class. A route no back-test date can lend to (too few of its own flying days in any block) gets multipliers
        of 1 (the point) and is listed; a route with no record at all replays the typical route error (borrowed)."""
        if extra_routes.empty:
            return {}, [], []
        routes = list(extra_routes.columns)
        factors = [ranges.factor_for(self.flight_factors, f"route x {period}", self.route_size(route, extra_routes)) for route in routes]
        all_paths = ranges.ratio_paths(self.days_ahead, routes, self.flight_library, factors)
        no_range = [routes[number] for number in ranges.unlent_units(all_paths)]
        borrowed = ranges.without_record(self.flight_library, routes)
        all_paths = np.nan_to_num(all_paths, nan=1.0)
        return {route: all_paths[:, :, number] for number, route in enumerate(routes)}, no_range, borrowed

    @staticmethod
    def no_range_warnings(no_range):
        """One line per route whose flight error could not be replayed (its range is the conversion rate's doubt only)."""
        return [f"{route.split(' | ')[1]}: no range from the flight model (fewer than {ranges.MIN_OWN_DAYS} of its flying days fall "
                f"inside any block of a past forecast); its range shows the conversion rate's doubt only" for route in no_range]

    def route_size(self, route, extra_routes):
        """Passengers a day on the route in the baseline (a new route: its scenario passengers), for the size class."""
        if route in self.baseline_route_p2p.columns:
            flying = self.baseline_route_p2p[route]
            flying = flying[flying > 0]
            if len(flying) > 0:
                return float(flying.mean())
        changed = extra_routes[route].abs()
        changed = changed[changed > 0]
        return float(changed.mean()) if len(changed) > 0 else 0.0

    @staticmethod
    def country_ratios(extra_routes, route_ratios):
        """{country: [paths x days]}: each country's multiplier is its routes' multipliers weighted by their extra
        passengers that day (1 where nothing changes)."""
        countries = {}
        for route in extra_routes.columns:
            country = route.split(" | ")[0]
            countries.setdefault(country, []).append(route)
        result = {}
        for country, routes in countries.items():
            weights = extra_routes[routes].abs().to_numpy()                     # [days x routes]
            weighted = np.zeros_like(route_ratios[routes[0]])
            for number, route in enumerate(routes):
                weighted = weighted + weights[:, number][np.newaxis, :] * route_ratios[route]
            total = weights.sum(axis=1)[np.newaxis, :]
            safe_total = np.where(total > 0, total, 1.0)
            result[country] = np.where(total > 0, weighted / safe_total, 1.0)
        return result

    def guest_paths(self, extra_routes, route_ratios, country_overrides, route_error=True, rate_doubt=True):
        """
        The extra hotel guests of a set of route changes: the normal case `point` [days x nationality] and its replayed
        `paths` [paths x days x nationality]; also the other-nationality guests the hotel data cannot list.
        Own guests: flight part of the extra passengers (k, season, timing) x the route error x the rate's doubt.
        Others (only where asked): the planner's / region rate x the route error x the reference research's doubt.
        """
        n_paths = ranges.N_PATHS
        if extra_routes.empty:
            empty = pd.DataFrame(index=self.days)
            return empty, np.zeros((n_paths, len(self.days), 0)), 0.0

        country_of_route = {route: route.split(" | ")[0] for route in extra_routes.columns}
        extra_country = extra_routes.T.groupby(country_of_route).sum().T
        ratios = self.country_ratios(extra_routes, route_ratios)
        rates = flight_part.rates_with_borrowed_countries(self.forecaster.flight_part_rates, extra_country.columns)
        planner_k = {}
        for country, override in country_overrides.items():
            if "own_k" in override:
                nationality = rates["table"].index[rates["table"]["country"] == country]
                if len(nationality):
                    table = rates["table"].copy()
                    table.loc[nationality, "k"] = override["own_k"]
                    rates = {**rates, "table": table}
                    planner_k[nationality[0]] = True

        own = flight_part.flight_part(extra_country, rates, self.days)
        own = own.loc[:, own.abs().sum() > SMALL]
        sources = rates["table"]["source"] if "source" in rates["table"].columns else pd.Series("measured", index=rates["table"].index)
        self.last_borrowed = sorted(n for n in own.columns if str(sources.get(n, "measured")).startswith("region median"))
        others = other_nationalities.other_part(extra_country, rates, self.days, country_overrides)
        is_not_tracked = others["nationality"] == other_nationalities.NOT_TRACKED
        not_tracked = float(others.loc[is_not_tracked, "others"].sum())
        others = others[~is_not_tracked]

        units = sorted(set(own.columns) | set(others["nationality"]))
        point = pd.DataFrame(0.0, index=self.days, columns=units)
        paths = np.zeros((n_paths, len(self.days), len(units)))
        rng = np.random.default_rng(ranges.SEED)
        borrowed = {}
        for nationality in units:
            if nationality in self.last_borrowed:                      # a borrowed rate: the region's between-market spread
                borrowed[nationality] = ranges.between_market_log_sd(rates["table"], rates["table"].at[nationality, "region"])
        rate_multipliers = ranges.rate_multipliers(self.rate_table, units, rng, borrowed_log_sd=borrowed)
        for nationality in planner_k:                                  # the planner's number carries no measured doubt
            rate_multipliers[:, units.index(nationality)] = 1.0
        others_multipliers = ranges.others_multipliers(rng)
        if not rate_doubt:                                             # the evidence tab splits the range by source
            rate_multipliers[:] = 1.0
            others_multipliers[:] = 1.0
        if not route_error:
            ratios = {country: np.ones_like(value) for country, value in ratios.items()}
        self.last_rates = rates

        for nationality in own.columns:
            column = units.index(nationality)
            country = rates["table"].at[nationality, "country"]
            values = own[nationality].to_numpy()
            point[nationality] += values
            paths[:, :, column] += values[np.newaxis, :] * ratios[country] * rate_multipliers[:, column][:, np.newaxis]

        for (country, nationality), part in others.groupby(["country", "nationality"]):
            column = units.index(nationality)
            values = part.set_index("date")["others"].reindex(self.days).fillna(0.0).to_numpy()
            point[nationality] += values
            paths[:, :, column] += values[np.newaxis, :] * ratios[country] * others_multipliers[:, np.newaxis]
        return point, paths, not_tracked

    def baseline_paths(self, units):
        """The baseline hotel forecast's replayed paths for these nationalities (the normal ups and downs)."""
        base = self.baseline_wide.reindex(columns=units).fillna(0.0)
        base.index = self.days_ahead
        library = ranges.with_typical_errors(self.hotel_library, units)
        paths, _ = uncertainty.replay_paths(base, library)
        base.index = self.days
        return base, paths

    @staticmethod
    def group_of(units, breakdown):
        if breakdown == "all":
            return {unit: "all" for unit in units}
        if breakdown == "nationality":
            return {unit: title_case(unit) for unit in units}
        return {unit: performance.region_of_series(unit) or "Other" for unit in units}

    def views(self, point, paths):
        """Every period x breakdown: one series per group with its points and window total.
        paths: {period: [paths x days x units]} (calibrated per period)."""
        units = list(point.columns)
        base_point, base_paths = self.baseline_paths(units)
        views = []
        for period in PERIODS:
            for breakdown in BREAKDOWNS:
                group_of = self.group_of(units, breakdown)
                series = self.view_series(point, paths[period], paths[TOTAL_PERIOD], base_point, base_paths, group_of, period, breakdown)
                views.append({"period": period, "breakdown": breakdown, "series": series})
        return views

    def view_series(self, point, paths, total_paths, base_point, base_paths, group_of, period, breakdown):
        if point.shape[1] == 0:
            if breakdown == "all":
                return [self.empty_series("all", period)]
            return []
        extra = ranges.summarise(paths, point, self.days, group_of, period)
        hotel_level = f"{breakdown} x {period}"
        noise = ranges.summarise(base_paths, base_point, self.days, group_of, period)
        noise = uncertainty.widen(noise, self.hotel_factors[hotel_level])     # the hotel side's own calibration
        noise["noise"] = (noise["high"] - noise["low"]) / 2
        extra = extra.merge(noise[["group", "start", "noise"]], on=["group", "start"], how="left")
        totals = ranges.totals(total_paths, point, group_of).set_index("group")

        series = []
        for group in totals.index:
            rows = extra[extra["group"] == group].sort_values("start")
            points = self.anchor(period)
            for _, row in rows.iterrows():
                points.append(self.point(row, period))
            series.append({"label": group, "normal": round(float(totals.at[group, "forecast"])),
                           "low": round(float(totals.at[group, "low"])), "high": round(float(totals.at[group, "high"])),
                           "points": points})
        return series

    @staticmethod
    def point(row, period):
        return {"start": str(pd.Timestamp(row["start"]).date()), "label": period_label(row["start"], period),
                "normal": round(float(row["forecast"]), 1), "low": round(float(row["low"]), 1),
                "high": round(float(row["high"]), 1), "noise": round(float(row["noise"]), 1)}

    def anchor(self, period):
        """The leftmost point is the forecast date: a zero point when its period is not already the first one."""
        start = period_start(self.date, period)
        if start == period_start(self.window_start, period):
            return []
        return [{"start": str(start.date()), "label": period_label(start, period),
                 "normal": 0.0, "low": 0.0, "high": 0.0, "noise": 0.0}]

    def empty_series(self, label, period):
        """An all-zero series over the window (the empty chart when a scenario changes nothing)."""
        starts = pd.unique(uncertainty.period_start(self.days, period))
        points = self.anchor(period)
        for start in starts:
            points.append({"start": str(pd.Timestamp(start).date()), "label": period_label(start, period),
                           "normal": 0.0, "low": 0.0, "high": 0.0, "noise": 0.0})
        return {"label": label, "normal": 0, "low": 0, "high": 0, "points": points}

    def window_total(self, point, paths):
        if point.shape[1] == 0:
            return {"forecast": 0.0, "low": 0.0, "high": 0.0}
        group_of = {unit: "all" for unit in point.columns}
        return ranges.totals(paths, point, group_of).iloc[0].to_dict()

    def by_route(self, edits, extra_routes, route_ratios, country_overrides, no_range=()):
        """The window total per changed route (own + others as set), ranges from its own error paths (none for a
        route in no_range)."""
        labels = {}
        for edit in edits:
            route = self.edit_route(edit)
            if edit.get("label"):
                labels[route] = edit["label"]
            elif route not in labels:
                labels[route] = self.edit_label(edit)
        result = []
        for route in extra_routes.columns:
            point, paths, _ = self.guest_paths(extra_routes[[route]], {route: route_ratios[route]}, country_overrides)
            total = self.window_total(point, paths)
            result.append({"route": route, "label": labels.get(route, route.split(" | ")[1]), "normal": round(total["forecast"]),
                           "low": None if route in no_range else round(total["low"]),
                           "high": None if route in no_range else round(total["high"])})
        return result

    @staticmethod
    def verdict(views):
        """Visible from the first week whose extra guests beat the normal ups and downs and stay above them."""
        weekly = [view for view in views if view["period"] == "week" and view["breakdown"] == "all"]
        if not weekly or not weekly[0]["series"]:
            return "within noise", None
        points = weekly[0]["series"][0]["points"]
        above = [abs(point["normal"]) > point["noise"] and point["normal"] != 0 for point in points]
        for number, is_above in enumerate(above):
            if is_above and all(above[number:]):
                return "visible", points[number]["start"]
        if any(above):
            return "can't tell yet", None
        return "within noise", None

    @staticmethod
    def edit_route(edit):
        if edit["type"] == "new_route":
            return schedule.route_name(edit["country"], edit["city"], edit["airline"])
        return edit["route"]

    @staticmethod
    def edit_label(edit):
        if edit["type"] == "new_route":
            return f"{edit['city']} (new route)"
        city = edit["route"].split(" | ")[1]
        if edit["type"] == "remove":
            return f"{city} (switched off)"
        if edit["type"] == "edit_route":
            return f"{city} (edited)"
        return city

    # -----------------------------------------------------------------
    # Evidence: the steps behind the number, per affected market
    # -----------------------------------------------------------------

    def evidence(self, request):
        """
        The Evidence tab: for each affected nationality, the chain of numbers that produced its extra guests, the
        model's reasons for the route's rate, the model's record on the route, where the number can be wrong, the
        caveats this scenario triggered, and the closest real precedents; plus four scenario-level steps (does it
        show, the decision, parts versus whole, the forecast against what happened). Every number carries its source.
        """
        started = time.time()
        result = self.scenario(request)
        edits = self.canonical_edits([edit.model_dump() for edit in request.edits])
        settings = self.canonical_settings({route: s.model_dump() for route, s in request.route_overrides.items()}, edits)
        flight_overrides = self.flight_overrides(settings, edits)
        country_overrides, _, _ = self.country_overrides(settings)
        rows = self.forecaster.forecast_routes(edits=edits, route_overrides=flight_overrides or None,
                                               added_seat_fill=request.added_seat_fill, new_route_factor=request.new_route_factor)
        extra_routes = self.extra_passengers(rows)
        route_ratios, _, _ = self.route_ratios(extra_routes, TOTAL_PERIOD)

        # per route: the normal case per nationality and the path totals with every doubt, flight error only, rate only
        per_route = {}
        for route in extra_routes.columns:
            one = extra_routes[[route]]
            ratios = {route: route_ratios[route]}
            point, paths, _ = self.guest_paths(one, ratios, country_overrides)
            _, flight_only, _ = self.guest_paths(one, ratios, country_overrides, rate_doubt=False)
            _, rate_only, _ = self.guest_paths(one, ratios, country_overrides, route_error=False)
            per_route[route] = {"point": point, "paths": paths, "flight_only": flight_only, "rate_only": rate_only,
                                "rates": self.last_rates, "rows": rows[rows["route"] == route]}

        markets = []
        for nationality in result["affected_nationalities"]:
            routes = [route for route, data in per_route.items() if nationality in data["point"].columns and abs(data["point"][nationality].sum()) > SMALL]
            if not routes:
                continue
            markets.append(self.market_evidence(nationality, routes, per_route, edits, settings, request, result))
        scenario_steps = [self.shows_step(result), self.decision_step(per_route, result), self.parts_step(result), self.reveal_step(result)]
        return {"forecast_date": result["forecast_date"], "normal": result["normal"], "low": result["low"], "high": result["high"],
                "verdict": result["verdict"], "scenario": scenario_steps, "markets": markets, "seconds": round(time.time() - started, 2)}

    def market_evidence(self, nationality, routes, per_route, edits, settings, request, result):
        point_total = sum(float(per_route[r]["point"][nationality].sum()) for r in routes)
        totals = np.zeros(ranges.N_PATHS)
        for route in routes:
            data = per_route[route]
            totals += data["paths"][:, :, list(data["point"].columns).index(nationality)].sum(axis=1)
        low, high = float(np.quantile(totals, 0.1)), float(np.quantile(totals, 0.9))
        steps = [self.chain_step(nationality, routes, per_route, edits, settings, request),
                 self.reasons_step(routes, edits),
                 self.record_step(routes),
                 self.doubt_step(nationality, routes, per_route),
                 self.triggers_step(routes, edits, settings, request, result),
                 self.precedents_step(routes, edits)]
        return {"nationality": title_case(nationality), "region": performance.region_of_series(nationality), "routes": routes,
                "normal": round(point_total), "low": round(low), "high": round(high), "steps": steps}

    def chain_step(self, nationality, routes, per_route, edits, settings, request):
        """Seats -> passengers -> guests for each route feeding the market, with the source of every number."""
        items, lines = [], []
        for route in routes:
            data = per_route[route]
            city = route.split(" | ")[1]
            route_edits = [e for e in edits if self.edit_route(e) == route]
            is_new = any(e["type"] == "new_route" for e in route_edits)
            setting = settings.get(route, {})
            changed_days = data["rows"][data["rows"]["route"] == route]
            baseline = self.baseline_rows[self.baseline_rows["route"] == route].set_index("date")["seats"]
            scenario_seats = changed_days.set_index("date")["seats"]
            both = pd.concat([baseline.rename("before"), scenario_seats.rename("after")], axis=1).fillna(0.0)
            moved = both[(both["after"] - both["before"]).abs() > 0.5]
            extra_seats = float((moved["after"] - moved["before"]).mean()) if len(moved) else 0.0
            on_days = changed_days[changed_days["date"].isin(moved.index)]
            lf = float(on_days["lf_hat"].mean()) if len(on_days) else float("nan")
            share = float(on_days["share_hat"].mean()) if len(on_days) else float("nan")
            table = data["rates"]["table"]
            k = float(table.at[nationality, "k"]) if nationality in table.index else float("nan")
            lam = float(table.at[nationality, "lam"]) if nationality in table.index else float("nan")
            source_k = str(table.at[nationality, "source"]) if "source" in table.columns and nationality in table.index else "measured"
            region = table.at[nationality, "region"] if nationality in table.index else None
            seasons = data["rates"]["seasons"]
            season = float(seasons[region].reindex(pd.DatetimeIndex(moved.index).month).mean()) if region in seasons.columns and len(moved) else 1.0
            guests = float(data["point"][nationality].sum())
            k_source = "planner" if setting.get("conversion_rate") is not None else ("assumed" if source_k.startswith("region median") else "measured")
            items += [
                {"label": f"{city}: seats changed per flying day", "value": f"{extra_seats:+,.0f} on {len(moved)} days", "source": "planner"},
                {"label": f"{city}: seats filled", "value": f"{lf:.0%}", "source": "planner" if setting.get("load_factor") is not None else "modelled"},
                {"label": f"{city}: share staying in Abu Dhabi", "value": f"{share:.0%}", "source": "planner" if setting.get("p2p_share") is not None else "modelled"},
                {"label": f"{city}: fill of the changed seats", "value": "cold-start forecast x 0.87" if is_new else (f"{request.added_seat_fill:.0%} of the route's rate" if extra_seats > 0 else "in proportion to the seats"),
                 "source": "planner" if (request.added_seat_fill != 0.93 or request.new_route_factor != 0.87) else "measured"},
                {"label": f"{city}: conversion rate ({title_case(nationality)})", "value": f"{k:.3f} check-ins per passenger", "source": k_source},
                {"label": f"{city}: season x timing", "value": f"x{season:.2f}; {lam:.0%} check in the next day", "source": "measured"},
                {"label": f"{city}: extra {title_case(nationality)} guests", "value": f"{guests:+,.0f} over the window", "source": k_source},
            ]
            lines.append(f"{city}: {extra_seats:+,.0f} seats a day x {lf:.0%} filled x {share:.0%} staying"
                         + ("" if is_new else f" x {request.added_seat_fill:.0%} fill") + f" x {k:.3f} conversion x {season:.2f} season = {guests:+,.0f} guests")
        return {"kind": "chain", "title": "How the number was built", "text": " · ".join(lines), "items": items}

    def reasons_step(self, routes, edits):
        """The model's reasons for each route's passengers per seat, against the same route a year earlier."""
        bars, items, texts = [], [], []
        for route in routes:
            city = route.split(" | ")[1]
            route_edits = [e for e in edits if self.edit_route(e) == route]
            if any(e["type"] == "new_route" for e in route_edits):
                texts.append(f"{city} is new: the model has no past to compare with, its rate is the cold-start forecast.")
                continue
            start = min(e["start"] for e in route_edits)
            end = max(e["end"] for e in route_edits)
            why = evidence.why_shapley(self.forecaster.flight_model, self.flights, route, start, end, self.date)
            if why is None:
                texts.append(f"{city}: no forecast a year earlier to compare with.")
                continue
            for group, part in sorted(why["parts"].items(), key=lambda kv: -abs(kv[1])):
                bars.append({"label": f"{city}: {group}", "value": round(100 * part, 2), "note": "passengers per 100 seats"})
            items.append({"label": f"{city}: passengers per 100 seats, from last year's inputs", "value": f"{100 * why['before']:.1f}", "source": "modelled"})
            items.append({"label": f"{city}: ... from this year's inputs (the forecast)", "value": f"{100 * why['after']:.1f}", "source": "modelled"})
            main = max(why["parts"].items(), key=lambda kv: abs(kv[1]))
            direction = "up" if why["after"] > why["before"] else "down"
            texts.append(f"{city}: the model's rate is {direction} from last year ({100 * why['before']:.1f} to {100 * why['after']:.1f} per 100 seats), "
                         f"mostly because of {main[0]} ({100 * main[1]:+.1f}).")
        return {"kind": "reasons", "title": "What the model relied on", "items": items, "bars": bars,
                "text": " ".join(texts) + " These are the model's reasons (exact Shapley values over its input groups), not causes."}

    def record_step(self, routes):
        """The flight model's record on these routes at each back-test date, at month level, with the context a reader
        needs: a single route up to seven months ahead is the hardest case, and the market-level errors next to it."""
        scored = self.backtests["scored"]["flights"]
        summary = self.backtests["summary"]
        rows, texts = [], []
        for route in routes:
            city = route.split(" | ")[1]
            record = evidence.route_record(scored, route)
            if not record:
                texts.append(f"{city}: no back-test record (new route); its range uses the typical route error.")
                continue
            for r in record:
                rows.append([city, r["date"], f"{r['actual']:,}", f"{r['forecast']:,}", f"{r['bias_pct']:+.1f}%", f"{r['error_pct']:.1f}%"])
            errors = [r["error_pct"] for r in record]
            latest = record[-2:]
            texts.append(f"{city}: {len(record)} forecasts up to seven months ahead, monthly error {min(errors):.0f}-{max(errors):.0f}% "
                         f"(the two most recent: {', '.join(f"{r['error_pct']:.0f}%" for r in latest)}).")
        context = []
        for model_name, level, label in [("flights", "country x month", "all of a country's routes per month"),
                                         ("flights", "all routes x month", "all routes per month"),
                                         (performance.INTERNATIONAL, "all x month", "all international hotel arrivals per month"),
                                         ("guests", "all x month", "hotel guests in house per month")]:
            if (model_name, level) in summary.index:
                row = summary.loc[(model_name, level)]
                context.append(f"{label} {float(row['WMAPE mean']):.1f}%" + (f" (naive rule {float(row['baseline WMAPE']):.1f}%)" if not pd.isna(row["baseline WMAPE"]) else ""))
        text = (" ".join(texts) + " A single route this far ahead is the hardest case: its mix of staying and connecting passengers "
                "can shift within a year and the model catches up over one to two quarters. At the levels a planner reads: "
                + "; ".join(context) + ". These route errors are what the range replays, and the reveal below shows how the range held.")
        table = {"columns": ["route", "forecast made", "actual passengers", "forecast", "bias", "monthly error"], "rows": rows} if rows else None
        return {"kind": "record", "title": "The model's record on this route", "text": text, "table": table}

    def doubt_step(self, nationality, routes, per_route):
        """The market's range split by its two sources of doubt."""
        widths = {}
        for key in ["paths", "flight_only", "rate_only"]:
            totals = np.zeros(ranges.N_PATHS)
            for route in routes:
                data = per_route[route]
                totals += data[key][:, :, list(data["point"].columns).index(nationality)].sum(axis=1)
            widths[key] = float(np.quantile(totals, 0.9) - np.quantile(totals, 0.1)) / 2
        parts = widths["flight_only"] + widths["rate_only"] or 1e-9
        share_flight, share_rate = widths["flight_only"] / parts, widths["rate_only"] / parts
        bars = [{"label": "flight model error on the route", "value": round(widths["flight_only"]), "note": f"{share_flight:.0%} of the doubt"},
                {"label": "conversion rate's measured spread", "value": round(widths["rate_only"]), "note": f"{share_rate:.0%} of the doubt"},
                {"label": "both together (the range shown)", "value": round(widths["paths"]), "note": "80% range half-width"}]
        bigger = "the flight model's error on the route" if share_flight >= share_rate else "the conversion rate's measured spread"
        return {"kind": "doubt", "title": "Where the number can be wrong", "bars": bars,
                "text": f"Most of the doubt about {title_case(nationality)} comes from {bigger} ({max(share_flight, share_rate):.0%}). "
                        "Not in the range: the fill rule's own spread and the hotel side (that sits in the noise band)."}

    def triggers_step(self, routes, edits, settings, request, result):
        """Only the caveats this scenario set off."""
        items = []
        for warning in result["warnings"]:
            if any(warning.startswith(route.split(" | ")[1]) for route in routes):
                items.append({"label": "seats beyond the measured range", "value": warning, "source": "assumed"})
        for route in routes:
            city = route.split(" | ")[1]
            if any(e["type"] == "new_route" and self.edit_route(e) == route for e in edits):
                items.append({"label": f"{city}: new route", "value": "cold-start forecast x 0.87 (183 real launches, range 0.5-1.6)", "source": "modelled"})
            setting = settings.get(route, {})
            for key, name in [("load_factor", "seats filled"), ("p2p_share", "share staying"), ("conversion_rate", "conversion rate"), ("other_rate", "others' rate")]:
                if setting.get(key) is not None:
                    items.append({"label": f"{city}: {name} set by the planner", "value": f"{setting[key]}", "source": "planner"})
            if setting.get("others") == "region":
                items.append({"label": f"{city}: other nationalities", "value": "region's median rate x the country's resident mix, +-100% doubt", "source": "assumed"})
        for nationality in self.last_borrowed:
            items.append({"label": f"{title_case(nationality)}: conversion rate borrowed", "value": "the region's median: a rough guess (held out, the median miss is 68%); the range carries that spread; the planner can set the rate", "source": "assumed"})
        if request.added_seat_fill != 0.93:
            items.append({"label": "fill of added seats", "value": f"{request.added_seat_fill:.0%} instead of the measured 93%", "source": "planner"})
        if request.new_route_factor != 0.87:
            items.append({"label": "cold-start factor", "value": f"{request.new_route_factor:.2f} instead of the measured 0.87", "source": "planner"})
        text = "Nothing unusual: every number is measured or the model's forecast." if not items else f"{len(items)} caveat(s) apply to this market."
        return {"kind": "triggers", "title": "Caveats this scenario triggered", "text": text, "items": items}

    def precedents_step(self, routes, edits):
        rows, texts = [], []
        pooled = None
        for route in routes:
            route_edits = [e for e in edits if self.edit_route(e) == route]
            if not route_edits:
                continue
            found = self.precedents(route_edits[0])
            pooled = found
            for p in found["precedents"]:
                rows.append([self.edit_label(route_edits[0]), p["country"], p["date"], p["kind"], f"{p['passengers_per_day']:+.0f}", f"{p['arrivals_per_day']:+.0f} +- {p['standard_error']:.0f}", "yes" if p["agrees"] else "not clearly"])
            agree = sum(p["agrees"] for p in found["precedents"])
            texts.append(f"{self.edit_label(route_edits[0])}: {agree} of {len(found['precedents'])} closest real changes moved hotel arrivals the same way.")
        text = " ".join(texts)
        if pooled:
            text += f" Across all 107 real route changes: {pooled['pooled_rate_per_100']} arrivals per 100 passengers ({pooled['pooled_low']}-{pooled['pooled_high']}). This is the causal evidence; the model's reasons above are not."
        return {"kind": "precedents", "title": "What happened the last times", "text": text,
                "table": {"columns": ["change", "country", "date", "kind", "passengers a day", "arrivals a day", "same way?"], "rows": rows} if rows else None}

    def shows_step(self, result):
        weekly = [v for v in result["views"] if v["period"] == "week" and v["breakdown"] == "nationality"]
        bars, texts = [], []
        for series in (weekly[0]["series"] if weekly else []):
            active = [p for p in series["points"] if p["normal"] != 0]
            if not active:
                continue
            extra = float(np.mean([p["normal"] for p in active]))
            noise = float(np.median([p["noise"] for p in active]))
            bars.append({"label": f"{series['label']}: extra per week", "value": round(extra), "note": f"normal ups and downs +-{noise:,.0f}"})
            texts.append(f"{series['label']}: about {extra:+,.0f} a week against swings of +-{noise:,.0f}" + (" (would show)" if abs(extra) > noise else " (within the swings)"))
        return {"kind": "shows", "title": "Would it show in the hotel numbers", "bars": bars,
                "text": "; ".join(texts) + f". Verdict: {result['verdict']}. The swings are the hotel forecast's own calibrated 80% range for that market, i.e. how far its weekly arrivals normally land from the forecast for reasons that have nothing to do with this scenario."}

    def decision_step(self, per_route, result):
        labels = {row["route"]: row["label"] for row in result["by_route"]}
        totals = {route: data["paths"].sum(axis=(1, 2)) for route, data in per_route.items()}
        items, texts = [], []
        for route, t in totals.items():
            p = float((t > 0).mean())
            items.append({"label": f"{labels.get(route, route)}: chance the extra is above zero", "value": f"{p:.0%}", "source": "modelled"})
        routes = list(totals)
        for a in range(len(routes)):
            for b in range(a + 1, len(routes)):
                p = float((totals[routes[a]] > totals[routes[b]]).mean())
                winner, loser = (routes[a], routes[b]) if p >= 0.5 else (routes[b], routes[a])
                texts.append(f"{labels.get(winner, winner)} brings more than {labels.get(loser, loser)} in {max(p, 1 - p):.0%} of the replayed paths")
                items.append({"label": f"{labels.get(winner, winner)} beats {labels.get(loser, loser)}", "value": f"{max(p, 1 - p):.0%} of paths", "source": "modelled"})
        text = ("; ".join(texts) + ". " if texts else "") + "A ranking is a weaker claim than an amount: shared doubts (season, a shared conversion rate) cancel in a comparison."
        return {"kind": "decision", "title": "The decision, not the number", "text": text, "items": items}

    def parts_step(self, result):
        parts = sum(row["normal"] for row in result["by_route"])
        items = [{"label": row["label"], "value": f"{row['normal']:+,.0f} ({row['low']:+,.0f} to {row['high']:+,.0f})", "source": "modelled"} for row in result["by_route"]]
        items.append({"label": "scenario total", "value": f"{result['normal']:+,.0f} ({result['low']:+,.0f} to {result['high']:+,.0f})", "source": "modelled"})
        return {"kind": "parts", "title": "Parts and the whole", "items": items,
                "text": f"The normal cases add up ({parts:+,.0f}); the ranges do not, because routes of one country share the season and the conversion rate's doubt."}

    def reveal_step(self, result):
        items, texts = [], []
        for nationality in result["affected_nationalities"]:
            try:
                r = self.reveal(nationality, "week")
            except KeyError:
                continue
            if r["inside_pct"] is None:
                continue
            items.append({"label": f"{title_case(nationality)}: weeks inside the forecast's range", "value": f"{r['inside_pct']:.0f}% (error {r['error_pct']:.0f}% of the total)", "source": "measured"})
            texts.append(f"{title_case(nationality)} {r['inside_pct']:.0f}% inside")
        return {"kind": "reveal", "title": "The baseline against what actually happened", "items": items,
                "text": f"Weekly hotel arrivals after {result['forecast_date']} for the affected markets, forecast vs published: " + ", ".join(texts) + ". The scenario's extra sits on this baseline."}

    # -----------------------------------------------------------------
    # Guest nights: the house rolled forward before and after
    # -----------------------------------------------------------------

    def guest_nights(self, request):
        """
        Extra guest nights of a scenario: the departure model rolled forward on baseline + extra arrivals minus the
        baseline roll (Backend/guest_nights.py). Views as in the scenario (day / week / month x all / nationality /
        region) of extra guests staying the night per period; ranges = the arrivals' month-level paths x the
        nationality's average stay (an approximation, stated). A nationality new to the hotel data cannot be rolled
        (no house to start from): its nights are its extra arrivals x the region's average stay.
        """
        started = time.time()
        core = self.scenario_core(request, periods=[TOTAL_PERIOD])
        point, paths = core["point"], core["paths"][TOTAL_PERIOD]
        units = list(point.columns)
        rollable = [u for u in units if u in self.hotel_series]
        new_units = [u for u in units if u not in self.hotel_series]

        delta = pd.DataFrame(0.0, index=self.days, columns=units)
        if rollable:
            arrivals = self.baseline_arrivals.copy()
            wide = arrivals.pivot(index="date", columns="series", values="arrivals_hat").reindex(self.days)
            same = arrivals.pivot(index="date", columns="series", values="same_day_hat").reindex(self.days)
            for unit in rollable:
                before = wide[unit].to_numpy()
                after = before + point[unit].to_numpy()
                ratio = np.where(before > 0, after / np.where(before > 0, before, 1.0), 1.0)
                wide[unit] = after
                same[unit] = same[unit].to_numpy() * ratio            # keep the series' same-day share
            scenario_arrivals = pd.DataFrame({"series": np.repeat(wide.columns, len(wide)), "date": np.tile(wide.index, len(wide.columns)),
                                              "arrivals_hat": wide.to_numpy().T.ravel(), "same_day_hat": same.to_numpy().T.ravel()})
            house = guest_nights.roll(self.fast_departure, guest_nights.grid_with_forecast(self.known_hotels, scenario_arrivals),
                                      self.window_start, self.window_end, series=rollable)       # only the touched nationalities
            for unit in rollable:
                delta[unit] = (house["overnight_guests"][unit] - self.baseline_house["overnight_guests"][unit]).reindex(self.days).fillna(0.0).to_numpy()

        # the stay multiplier per unit and day (for the ranges, and for nationalities that cannot be rolled)
        stay = np.zeros((len(self.days), len(units)))
        months = pd.DatetimeIndex(self.days).month
        for column, unit in enumerate(units):
            region = performance.region_of_series(unit)
            fallback = self.regional_stay(region)
            for row, month in enumerate(months):
                stay[row, column] = self.stay_lookup.get((unit, int(month)), self.stay_overall.get(unit, fallback))
            if unit in new_units:
                delta[unit] = point[unit].to_numpy() * stay[:, column]
        night_paths = paths * stay[np.newaxis]

        # the stay chain (the Hotel nights tab): the departure rate the extra guests meet, from the scenario roll
        rate = np.full((len(self.days), len(units)), np.nan)
        for column, unit in enumerate(units):
            if unit in rollable:
                rate[:, column] = house["rate"][unit].reindex(self.days).to_numpy()
            else:
                rate[:, column] = 1.0 / stay[:, column]        # not rolled: its average stay, read as a daily rate
        chain = self.stay_chain(rate, np.abs(delta.to_numpy()))
        guests_total = self.window_total(point, paths) if units else {"forecast": 0.0, "low": 0.0, "high": 0.0}
        nights = chain["nights_per_guest"]
        chain.update({"stay_source": "modelled" if rollable else "assumed",
                      "extra_guests_low": round(float(guests_total["low"])), "extra_guests_high": round(float(guests_total["high"])),
                      "chain_nights": None if nights is None else round(guests_total["forecast"] * nights),
                      "chain_low": None if nights is None else round(guests_total["low"] * nights),
                      "chain_high": None if nights is None else round(guests_total["high"] * nights)})

        views = []
        for period in PERIODS:
            for breakdown in BREAKDOWNS:
                group_of = self.group_of(units, breakdown)
                series = []
                if units:
                    table = ranges.summarise(night_paths, delta, self.days, group_of, period)
                    totals = ranges.totals(night_paths, delta, group_of).set_index("group")
                    for group in totals.index:
                        rows = table[table["group"] == group].sort_values("start")
                        points = self.anchor(period)
                        for _, r in rows.iterrows():
                            points.append({"start": str(pd.Timestamp(r["start"]).date()), "label": period_label(r["start"], period),
                                           "normal": round(float(r["forecast"]), 1), "low": round(float(r["low"]), 1), "high": round(float(r["high"]), 1), "noise": 0.0})
                        series.append({"label": group, "normal": round(float(totals.at[group, "forecast"])), "low": round(float(totals.at[group, "low"])),
                                       "high": round(float(totals.at[group, "high"])), "points": points})
                elif breakdown == "all":
                    series = [self.empty_series("all", period)]
                views.append({"period": period, "breakdown": breakdown, "series": series})
        total = ranges.totals(night_paths, delta, {u: "all" for u in units}).iloc[0].to_dict() if units else {"forecast": 0.0, "low": 0.0, "high": 0.0}
        stays = [{"nationality": title_case(u), "nights_per_guest": round(float(np.nanmean(stay[:, c])), 2),
                  "source": "measured" if u in self.hotel_series else "assumed"} for c, u in enumerate(units)]
        return {"forecast_date": str(self.date.date()), "window_start": str(self.window_start.date()), "window_end": str(self.window_end.date()),
                "normal": round(total["forecast"]), "low": round(total["low"]), "high": round(total["high"]),
                "extra_guests": round(float(point.to_numpy().sum())) if units else 0, "views": views, "average_stay": stays,
                **chain,
                "not_rolled": [title_case(u) for u in new_units],
                "method": "Extra guest nights = the departure model rolled forward on baseline + extra arrivals, minus the baseline roll "
                          "(same model, same days). Nights are counted inside the forecast window only. Range: the extra arrivals' 80% range "
                          "x the nationality's average stay (nights per guest, measured on the two years before the forecast date); the stay "
                          "model's own error (1.9% per month on known arrivals) is not added.",
                "seconds": round(time.time() - started, 2)}

    def stay_chain(self, rate, weight):
        """
        The stay rate the scenario's extra guests meet: 1 - the departure rate of their nationality on each day of the
        window, weighted by the extra guests in house that day (so it follows the scenario's months and mix). Per
        calendar month and over all; the range is the lowest and highest month among those carrying at least
        STAY_MONTH_SHARE of the extra nights. Nights per guest = 1 / departure rate (each night a guest stays with
        the stay rate's probability; the expected number of nights is 1 / (1 - stay rate)).
        """
        empty = {"stay_rate": None, "stay_rate_low": None, "stay_rate_high": None, "stay_months": [], "nights_per_guest": None}
        ok = np.isfinite(rate) & np.isfinite(weight)
        total = float(weight[ok].sum())
        if total <= 0:
            return empty
        departure = float((rate * weight)[ok].sum() / total)
        if not 0 < departure <= 1:
            return empty
        labels = pd.DatetimeIndex(self.days).strftime("%Y-%m")
        months, in_range = [], []
        for label in sorted(set(labels)):
            rows = (labels == label)[:, np.newaxis] & ok
            carried = float(weight[rows].sum())
            if carried <= 0:
                continue
            month_rate = 1 - float((rate * weight)[rows].sum() / carried)
            months.append({"month": label, "stay_rate": round(month_rate, 3)})
            if carried >= STAY_MONTH_SHARE * total:
                in_range.append(month_rate)
        return {"stay_rate": round(1 - departure, 3),
                "stay_rate_low": round(min(in_range), 3) if in_range else None,
                "stay_rate_high": round(max(in_range), 3) if in_range else None,
                "stay_months": months, "nights_per_guest": round(1 / departure, 2)}

    def regional_stay(self, region):
        """The mean of the region's nationalities' average stays (for a nationality the hotel data does not have)."""
        same = [nights for (series, _), nights in self.stay_lookup.items() if performance.region_of_series(series) == region and np.isfinite(nights)]
        if same:
            return float(np.mean(same))
        return float(np.nanmean(list(self.stay_overall.values())))

    def average_stay(self):
        """Nights per guest by nationality and calendar month (Little's law on the published data)."""
        rows = []
        for _, r in self.stay_table.iterrows():
            if pd.isna(r["nights"]):
                continue
            rows.append({"nationality": title_case(r["series"]), "month": int(r["month"]), "nights_per_guest": round(float(r["nights"]), 2),
                         "arrivals_per_day": round(float(r["arrivals"]), 1)})
        return {"end": str(self.date.date()), "years": guest_nights.STAY_YEARS, "rows": rows}

    # -----------------------------------------------------------------
    # Rank and route card
    # -----------------------------------------------------------------

    def rank(self, start=None, end=None):
        """Guests per 100 seats by departure country over [start, end] (months whose first day is inside);
        the range is the conversion rate's measured 80% range."""
        start = pd.Timestamp(start) if start else self.window_start
        end = pd.Timestamp(end) if end else self.window_end
        rows = self.baseline_rows[(self.baseline_rows["date"] >= start) & (self.baseline_rows["date"] <= end)]
        seats_by_country = rows.groupby("country")["seats"].sum()
        monthly = self.forecaster.route_arrivals(period="month")
        inside = (monthly["period"] >= start.to_period("M").start_time) & (monthly["period"] <= end)
        totals = monthly[inside].groupby(["country", "own nationality"])[["own", "P2P"]].sum().reset_index()
        records = []
        for _, row in totals.iterrows():
            country = row["country"]
            seats = float(seats_by_country.get(country, 0.0))
            if seats <= 0:
                continue
            nationality = row["own nationality"]
            per_100 = 100 * float(row["own"]) / seats
            spread = ranges.Z80 * ranges.rate_relative_sd(self.rate_table, nationality)
            source = "measured"
            if nationality in self.rates.index and "source" in self.rates.columns:
                source = str(self.rates.at[nationality, "source"])
            records.append({"country": country, "nationality": nationality, "region": region_of(country),
                            "seats": round(seats), "p2p": round(float(row["P2P"])), "guests": round(float(row["own"])),
                            "guests_per_100_seats": round(per_100, 1),
                            "low_per_100": round(max(0.0, per_100 * (1 - spread)), 1),
                            "high_per_100": round(per_100 * (1 + spread), 1), "source": source})
        records.sort(key=lambda record: -record["guests_per_100_seats"])
        return records

    def route_card(self, route):
        """
        The route in seven numbers, each with a plain verdict (the Study page): schedule, seats filled, share staying,
        conversion, guests per 100 seats, season, and our own record on this route. Plus the monthly history behind
        them (no charts on the page; the history is there for a client that wants it).
        """
        route = self.canonical_route(route)
        facts = self.route_table[self.route_table["route"] == route]
        if facts.empty:
            raise KeyError(route)
        facts = facts.iloc[0]
        history = self.flights[(self.flights["route"] == route) & (self.flights["date"] <= self.date) & (self.flights["operational"] == 1)]
        history = history[history["seats"] > 0]
        by_month = history.groupby(history["date"].dt.to_period("M")).agg(
            days=("date", "nunique"), seats=("seats", "sum"), pax=("pax", "sum"), p2p=("p2p", "sum"))
        by_month = by_month[by_month.index >= (self.date - pd.DateOffset(months=HISTORY_MONTHS)).to_period("M")]
        by_month["seats_per_day"] = by_month["seats"] / by_month["days"]
        by_month["seats_filled"] = by_month["pax"] / by_month["seats"]
        by_month["stay_share"] = by_month["p2p"] / by_month["pax"].where(by_month["pax"] > 0)
        by_month["p2p_per_seat"] = by_month["p2p"] / by_month["seats"]
        last_12 = by_month.iloc[-12:]
        before = by_month.iloc[-24:-12]

        # the two rates now (last 3 months of history) and a year earlier (the same 3 months)
        def rate_now_and_then(column):
            now = by_month[column].iloc[-3:]
            then = by_month[column].iloc[-15:-12]
            now_value = float(now.mean()) if len(now) else float("nan")
            then_value = float(then.mean()) if len(then) == 3 else float("nan")
            return now_value, then_value

        fill_now, fill_then = rate_now_and_then("seats_filled")
        stay_now, stay_then = rate_now_and_then("stay_share")
        seats_now, seats_then = rate_now_and_then("seats_per_day")
        days_now = float(facts["days_per_week"])
        days_then = float(before.days.sum() / (len(before) * 30.4) * 7) if len(before) == 12 else float("nan")

        no_history = "no flying history before the forecast date yet"
        verdicts = {}
        if not np.isfinite(fill_now):
            verdicts["seats_filled"] = no_history
        elif fill_now >= FULL_ABOVE:
            verdicts["seats_filled"] = "planes are full"
        elif fill_now >= ROOM_ABOVE:
            verdicts["seats_filled"] = "room to fill"
        else:
            verdicts["seats_filled"] = "people are not filling the plane"
        if np.isfinite(fill_now) and np.isfinite(fill_then) and abs(fill_now - fill_then) >= CHANGED_POINTS / 100:
            verdicts["seats_filled"] += f" (was {fill_then:.0%} a year ago)"
        if not np.isfinite(stay_now):
            verdicts["stay_share"] = no_history
        elif stay_now >= STAY_MOST_ABOVE:
            verdicts["stay_share"] = "most passengers stay in Abu Dhabi"
        elif stay_now >= STAY_HALF_ABOVE:
            verdicts["stay_share"] = "about half connect onward"
        else:
            verdicts["stay_share"] = "most passengers are not staying in Abu Dhabi, they connect onward"
        if np.isfinite(stay_now) and np.isfinite(stay_then) and abs(stay_now - stay_then) >= CHANGED_POINTS / 100:
            verdicts["stay_share"] += f" (was {stay_then:.0%} a year ago)"

        # the schedule vs a year ago
        if not np.isfinite(seats_then):
            verdicts["schedule"] = "no year-earlier schedule to compare with"
        elif np.isfinite(days_then) and abs(days_now - days_then) >= 0.5:
            verdicts["schedule"] = f"flying days went from {days_then:.0f} to {days_now:.0f} a week"
        elif seats_then > 0 and abs(100 * (seats_now / seats_then - 1)) >= SCHEDULE_CHANGED_PCT:
            verdicts["schedule"] = f"the airline changed seats a day by {100 * (seats_now / seats_then - 1):+.0f}% vs a year ago"
        else:
            verdicts["schedule"] = "schedule much as a year ago"

        # the conversion rate of the route's own nationality
        own = self.rates[self.rates["country"] == facts["country"]]
        conversion = float(own["k"].iloc[0]) if len(own) else None
        source = str(own["source"].iloc[0]) if len(own) and "source" in own.columns else "measured"
        if conversion is None:
            conversion_source, verdicts["conversion"] = "not estimated", "no hotel record for this nationality"
        elif source.startswith("region median"):
            conversion_source, verdicts["conversion"] = "assumed", f"of those who stay, {conversion:.0%} check into a hotel: borrowed from the region, a rough guess"
        else:
            conversion_source, verdicts["conversion"] = "measured", f"of those who stay, {conversion:.0%} check into a hotel: measured on this market"
        verdicts["guests_per_100_seats"] = f"rank {int(facts['rank'])} of {len(self.route_table)} routes"

        # season: the route's own passengers per seat by calendar month over the last 12 months
        season = {"best_month": None, "worst_month": None, "factor": None}
        usable = last_12[last_12["p2p_per_seat"] > 0]
        if len(usable) >= 6:
            best, worst = usable["p2p_per_seat"].idxmax(), usable["p2p_per_seat"].idxmin()
            factor = float(usable["p2p_per_seat"].max() / usable["p2p_per_seat"].min())
            season = {"best_month": best.strftime("%b"), "worst_month": worst.strftime("%b"), "factor": round(factor, 2)}
            if factor > SEASON_SWINGS:
                verdicts["season"] = f"swings: best {season['best_month']}, worst {season['worst_month']}, a factor of {factor:.1f}"
            else:
                verdicts["season"] = "steady all year"
        else:
            verdicts["season"] = "too little history to tell"

        # our own record on this route: monthly error and lean over the past forecasts
        record_rows = evidence.route_record(self.backtests["scored"]["flights"], route)
        if record_rows:
            error = float(np.mean([r["error_pct"] for r in record_rows]))
            bias = float(np.mean([r["bias_pct"] for r in record_rows]))
            lean = "leaning high" if bias > LEAN_PCT else "leaning low" if bias < -LEAN_PCT else "no lean"
            record = {"forecasts": len(record_rows), "error_pct": round(error, 1), "bias_pct": round(bias, 1), "lean": lean}
            verdicts["record"] = (f"our monthly forecasts for this route missed by {error:.0f}% on average over {len(record_rows)} past forecasts, {lean}")
        else:
            record = {"forecasts": 0, "error_pct": None, "bias_pct": None, "lean": None}
            verdicts["record"] = "no past forecast covers this route yet"

        trend = None
        if before["p2p"].sum() > 0 and len(before) == 12:
            trend = round(100 * (last_12["p2p"].sum() / before["p2p"].sum() - 1), 1)
        return {"route": route, "country": facts["country"], "city": facts["city"], "airline": facts["airline"],
                "region": facts["region"], "days_per_week": round(days_now, 2),
                "seats_per_day": round(float(facts["seats_per_day"])), "seats_filled": round(float(facts["seats_filled"]), 3),
                "stay_share": round(float(facts["stay_share"]), 3), "guests_per_100_seats": round(float(facts["guests_per_100_seats"]), 1),
                "rank": int(facts["rank"]), "of_routes": len(self.route_table),
                "conversion": None if conversion is None else round(conversion, 3), "conversion_source": conversion_source,
                "seats_filled_now": None if not np.isfinite(fill_now) else round(fill_now, 3),
                "stay_share_now": None if not np.isfinite(stay_now) else round(stay_now, 3),
                "season": season, "record": record, "verdicts": verdicts,
                "history": [{"month": str(m), "seats_per_day": round(float(r.seats_per_day)), "seats_filled": round(float(r.seats_filled), 3),
                             "stay_share": None if pd.isna(r.stay_share) else round(float(r.stay_share), 3), "passengers": round(float(r.p2p))}
                            for m, r in last_12.iterrows()],
                "passengers_by_month": [{"month": str(m), "value": round(float(v))} for m, v in by_month["p2p"].items()],
                "guests_by_month": [{"month": str(m), "value": round(float(v) * (conversion or 0.0))} for m, v in last_12["p2p"].items()],
                "trend_pct": trend,
                "provenance": {"passengers_by_month": "measured", "guests_by_month": "modelled", "seats_filled": "modelled",
                               "stay_share": "modelled", "guests_per_100_seats": "modelled", "history": "measured"}}

    @staticmethod
    def confidence_sentence(total, no_range, conversion_provenance, borrowed):
        """One sentence a planner can repeat: how far off to expect the real number on this scenario, and why."""
        normal, low, high = total["forecast"], total["low"], total["high"]
        if normal == 0 or not np.isfinite(low) or not np.isfinite(high):
            return "no range for this scenario"
        half = 100 * (high - low) / 2 / abs(normal)
        parts = [f"expect the real number to land within about {half:.0f}% of ours 8 times in 10"]
        if no_range:
            names = ", ".join(r.split(" | ")[1] for r in no_range)
            parts.append(f"{names}: the flight model has no record on its flying days, so only the conversion rate's doubt is counted")
        if borrowed or conversion_provenance == "assumed":
            parts.append("the conversion rate is borrowed from the region, so treat it as a factor of two either way")
        elif conversion_provenance == "measured":
            parts.append("the conversion rate is measured on this market")
        return "; ".join(parts)

    # -----------------------------------------------------------------
    # Trust and reveal
    # -----------------------------------------------------------------

    def trust(self):
        """The back-tests' summary table, quoted as it is (Simulator/evaluation): one row per model and level."""
        summary = self.backtests["summary"]
        coverage = self.backtests["ranges coverage"]
        rows = []
        for (model, level), row in summary.iterrows():
            if model == performance.DOMESTIC:
                continue
            record = {"model": model, "level": level, "wmape_mean": round(float(row["WMAPE mean"]), 1),
                      "wmape_worst": round(float(row["WMAPE worst"]), 1), "bias_pct": round(float(row["bias mean %"]), 1),
                      "baseline": None if pd.isna(row["best baseline"]) else str(row["best baseline"]),
                      "baseline_wmape": None if pd.isna(row["baseline WMAPE"]) else round(float(row["baseline WMAPE"]), 1),
                      "skill_pct": None if pd.isna(row["skill %"]) else round(float(row["skill %"]), 1),
                      "dates": int(row["dates"])}
            if model == performance.INTERNATIONAL and level in coverage.index:
                record["raw_range_inside_pct"] = round(float(coverage.at[level, "raw inside %"]), 1)
                record["widen_factor"] = round(float(coverage.at[level, "widen factor"]), 2)
            rows.append(record)
        return {"rows": rows, "back_test_dates": [str(d.date()) for d in self.backtests["dates"]],
                "not_scored_yet": list(self.backtests["not scored yet"])}

    def evals(self):
        """The Evals page: each challenge question with its test and numbers, the back-test table, ranges coverage,
        lead effect, and the practical headlines."""
        trust = self.trust()
        practical = self.decision_metrics()
        stress = [dict(card, example=self.examples().get({"launch": "held_out", "seats": "seats", "exit": "exit", "top": "top"}[card["key"]]))
                  for card in stress_tests.stress_tests(self)]
        summary = self.backtests["summary"]
        coverage = self.backtests["ranges coverage"]
        lead = self.backtests["lead_effect"]
        fill = self.added_seat_fill
        did, elastic = fill["difference_in_differences"], fill["panel_elasticity"]
        events = self.route_events
        launch, exit_ = events["by kind"]["launch"], events["by kind"]["exit"]
        central, low, high = events["measured"]
        seasons = self.forecaster.flight_part_rates["seasons"]
        season_span = ", ".join(f"{region} {seasons[region].min():.2f}-{seasons[region].max():.2f}" for region in seasons.columns)

        def row(model, level):
            return summary.loc[(model, level)] if (model, level) in summary.index else None
        nat_month, reg_month, all_month = row(performance.INTERNATIONAL, "nationality x month"), row(performance.INTERNATIONAL, "region x month"), row(performance.INTERNATIONAL, "all x month")
        guests_month = row("guests", "all x month")
        flights_country = row("flights", "country x month")

        def item(label, value, source=None):
            return {"label": label, "value": value, "source": source}

        ex = self.examples()
        questions = [
            {"question": "A new route opens from a country that did not fly to Abu Dhabi before",
             "status": "tested",
             "how": "The model forecasts a route it has never seen from its airline, city and schedule (x0.87, measured on real launches); a new country's conversion rate is its region's median.",
             "numbers": [item("cold-start factor", f"x{flight_train.NEW_ROUTE_FACTOR}: on {183} real launches the model ran 15% high; the range over a launch's first 8 weeks is {flight_train.NEW_ROUTE_RANGE[0]}-{flight_train.NEW_ROUTE_RANGE[1]}", "measured"),
                         item("six countries hidden from the model", "passengers: cold-start error 25.6% pooled; lookup rules 46-71%", "measured"),
                         item("a new country's conversion rate", "the region's median, a rough guess: held out one market at a time it misses by 68% (no rule does better); the range carries that spread", "assumed"),
                         item("hotel arrivals after real launches", f"{launch[0]:.1f} per 100 extra passengers ({launch[1]:.1f}-{launch[2]:.1f}; {events['launches']} launches)", "measured")],
             "example": ex["launch"]},
            {"question": "An airline runs fewer flights per week on a route",
             "status": "tested",
             "how": "A removed flying day loses its passengers in proportion to seats; what hotel arrivals did after real exits is measured.",
             "numbers": [item("passengers per seat after a cut", "unchanged (ratio 1.01; routes cut to 0.5-0.8x, 72 route-months)", "measured"),
                         item("hotel arrivals after real exits", f"{exit_[0]:.1f} per 100 lost passengers ({exit_[1]:.1f}-{exit_[2]:.1f}; {events['exits']} exits)", "measured"),
                         item("all 107 route changes, pooled", f"{central:.1f} per 100 passengers ({low:.1f}-{high:.1f})", "measured")],
             "example": ex["exit"]},
            {"question": "Airlines add seats through larger aircraft or extra flights",
             "status": "tested",
             "how": "How extra seats really filled, with the market's own movement removed (two methods); the data cannot tell a bigger aircraft from an extra flight on the same day.",
             "numbers": [item("fill of extra seats, difference in differences", f"{did['fill']:.2f} of the route's rate ({did['route_months']} route-months, up to {fill['end']})", "measured"),
                         item("panel elasticity", f"{elastic['elasticity']:.3f} (se {elastic['se']:.3f}): fill {elastic['fill_at_increase']['10%']:.2f} at +10%, {elastic['fill_at_increase']['100%']:.2f} at +100%", "measured"),
                         item("rule used", f"{schedule.ADDED_SEAT_FILL:.2f} (set from the whole file); warning above 4x a route's seats", "measured")],
             "example": ex["seats"]},
            {"question": "A higher or lower share of seats is filled",
             "status": "partly",
             "how": "Seats filled is forecast by the model or set by the planner; a filled seat is assumed to convert like any passenger of that country.",
             "numbers": [item("passengers per route per month", f"error {row('flights', 'route x month')['WMAPE mean']:.1f}% (naive {row('flights', 'route x month')['baseline WMAPE']:.1f}%)", "measured"),
                         item("conversion per passenger", "measured per nationality (weekday barcode), 80% range from two methods", "measured")],
             "example": ex["route"]},
            {"question": "The mix of source countries shifts with the seasons",
             "status": "partly",
             "how": "Conversion rates carry a measured season multiplier per region; the hotel forecast is scored per nationality per month, where it only ties the seasonal rule.",
             "numbers": [item("hotel arrivals by nationality per month", f"error {nat_month['WMAPE mean']:.1f}% (seasonal naive {nat_month['baseline WMAPE']:.1f}%)", "measured"),
                         item("all international per month", f"{all_month['WMAPE mean']:.1f}% (naive {all_month['baseline WMAPE']:.1f}%)", "measured"),
                         item("season multipliers", "per region, 0.43-1.24 across the year", "measured")],
             "example": ex["season"]},
            {"question": "How many extra hotel nights would a new twice-weekly flight from a given country generate?",
             "status": "partly",
             "how": "Extra guests from the scenario; extra nights from the departure model rolled forward before and after. Tested on known arrivals, not testable on forecast arrivals.",
             "numbers": [item("guests in house from known arrivals", f"error {guests_month['WMAPE mean']:.1f}% per month (benchmark {guests_month['baseline WMAPE']:.1f}%)", "measured"),
                         item("extra guest nights", "the house rolled forward before and after; range = arrivals' range x average stay", "modelled")],
             "example": ex["guests"]},
            {"question": "How much would winter hotel occupancy suffer if an airline reduced its flights?",
             "status": "partly",
             "how": "Lost guests and guest nights for the winter dates, with a range and the market's normal ups and downs; occupancy needs room capacity, which the data lacks.",
             "numbers": [item("lost guests", "scenario: passengers fall in proportion, conversion measured", "modelled"),
                         item("would it show", "verdict against the market's calibrated 80% range", "measured")],
             "example": ex["winter"]},
            {"question": "Which countries bring in the most hotel guests per available seat?",
             "status": "tested",
             "how": "Measured conversion x forecast passengers per seat, per country and season; tested as a decision on held-out back-tests.",
             "numbers": [item("top five markets", f"{practical['top_markets_mean_in_top']:.1f} of 5 really in the top five", "measured"),
                         item("pick the better of two markets", f"{practical['pick_better_markets']['hit_pct']:.0f}% right", "measured"),
                         item("cost of backing the pick", f"{practical['cost_of_a_pick_mean_pct_of_best']:.0f}% of the best market's guests per seat", "measured")],
             "example": ex["top"]},
        ]
        coverage_rows = [{"level": level, "raw_inside_pct": round(float(r["raw inside %"]), 1), "widen_factor": round(float(r["widen factor"]), 2)}
                         for level, r in coverage.iterrows() if not level.startswith("domestic")]
        lead_rows = []
        for (model, predictor), r in lead.iterrows():
            if predictor == "model" and model != performance.DOMESTIC:
                lead_rows.append({"model": model, "growth_per_30_days": round(float(r["growth per 30 days"]), 2),
                                  "short_lead": round(float(r["short lead"]), 1), "long_lead": round(float(r["long lead"]), 1)})
        return {"back_test_dates": trust["back_test_dates"], "questions": questions, "technical": trust["rows"], "stress": stress,
                "coverage": coverage_rows, "lead_effect": lead_rows, "practical": practical["headlines"],
                "rules": practical["rules"] + " Technical errors are WMAPE: the total missed as a share of the total, per level, mean over the dates. "
                         "Every forecast is compared with what was actually published: the hotel files for arrivals and guests, the flight file for passengers. "
                         "At each back-test date every model and rate is refitted on data up to that date only. Three things are not strictly chronological, "
                         "stated here rather than hidden: the range calibration is cross-validated across the dates (each date's range is built from the other "
                         "dates' errors with its own target days blanked, so later dates lend errors to earlier ones; the live scenario uses past errors only); "
                         "the size-class stretch factors and the cold-start factor (0.87, measured on real launches) were measured on the whole data, including "
                         "months the back-tests score; the added-seat fill quoted above is measured on data up to the forecast date."}

    def launch_stats(self):
        """(launches seen by the back-tests, best monthly error, median monthly error), computed once."""
        if not hasattr(self, "launch_stats_cache"):
            self.launch_stats_cache = examples.launch_stats(self.backtests["scored"]["flights"], self.flights)
        return self.launch_stats_cache

    def chain(self, request):
        """The conversion chain per changed route, monthly (Backend/chain.py)."""
        started = time.time()
        core = self.scenario_core(request, periods=[TOTAL_PERIOD])
        point, paths = core["point"], core["paths"][TOTAL_PERIOD]
        total = self.window_total(point, paths)
        routes = []
        for route in core["extra_routes"].columns:
            one = chain.route_chain(self, route, core, request)
            if one is not None:
                routes.append(one)
        legend = {"planner": "a number the planner typed", "modelled": "a model's forecast (with its 80% range)",
                  "measured": "estimated from the data directly, no model (with how it was measured)",
                  "assumed": "borrowed or stated, not measured for this case"}
        return {"forecast_date": str(self.date.date()), "normal": round(total["forecast"]), "low": round(total["low"]), "high": round(total["high"]),
                "routes": routes, "legend": legend, "seconds": round(time.time() - started, 2)}

    def examples(self):
        """One worked example per challenge question (Backend/examples.py), computed once."""
        if not hasattr(self, "examples_cache"):
            scored = self.backtests["scored"]
            self.examples_cache = {
                "launch": examples.launch_example(scored["flights"], self.flights),
                "held_out": examples.held_out_countries_example(),
                "exit": examples.exit_example(self.route_events["table"]),
                "winter": examples.exit_example(self.route_events["table"], winter=True),
                "seats": examples.seat_increase_example(self.flights, self.date),
                "route": examples.big_route_example(scored["flights"]),
                "season": examples.season_example(scored[performance.INTERNATIONAL]),
                "guests": examples.guests_example(scored["guests"]),
                "top": examples.top_markets_example(scored["flights"], self.flights),
            }
        return self.examples_cache

    def decision_metrics(self):
        """The five practical accuracy numbers (Backend/decision_metrics.py) with one plain sentence each."""
        m = decision_metrics_module.decision_metrics(self)
        routes, markets, conf = m["pick_better_routes"], m["pick_better_markets"], m["confidence"]
        clear = [row for row in routes["by_gap"] if row["gap"] == "over 50%"][0]
        sure = conf["at_least_80"]
        headlines = [
            {"title": "Pick the better of two routes", "value": f"{routes['hit_pct']:.0f}%",
             "sentence": f"Shown two routes, the forecast named the one that really carried more passengers per seat {routes['hit_pct']:.0f}% of the time "
                         f"({routes['pairs']:,} pairs over {len(m['dates'])} past forecasts); {clear['hit_pct']:.0f}% when it said the gap was over 50%."},
            {"title": "Pick the better of two markets", "value": f"{markets['hit_pct']:.0f}%",
             "sentence": f"Shown two countries, it named the better one {markets['hit_pct']:.0f}% of the time ({markets['pairs']:,} pairs)."},
            {"title": "When it says it is sure, is it?", "value": f"{sure['observed_pct']:.0f}%" if sure["observed_pct"] is not None else "n/a",
             "sentence": f"Of the pairs it called at least 80% sure, {sure['observed_pct']:.0f}% went the way it said ({sure['pairs']:,} pairs). "
                         "In the 60 to 90% band it is over-confident by 5 to 15 points: read those as 'leaning', not 'sure'."},
            {"title": "The top five markets", "value": f"{m['top_markets']['mean_in_top']:.1f} of 5",
             "sentence": f"Of the five countries it ranked best for the coming seven months, {m['top_markets']['mean_in_top']:.1f} were really in the top five, on average over {len(m['dates'])} forecasts."},
            {"title": "The cost of backing its pick", "value": f"{m['cost_of_a_pick']['mean_pct_of_best']:.0f}% of the best",
             "sentence": f"A planner who backed the forecast's best market got {m['cost_of_a_pick']['mean_pct_of_best']:.0f}% of what the actual best market delivered per seat "
                         f"(worst forecast: {m['cost_of_a_pick']['worst_pct_of_best']:.0f}%)."},
            {"title": "Right to within 20%", "value": f"{m['good_enough_markets']['within_20_pct']:.0f}% / {m['good_enough_hotel']['within_20_pct']:.0f}%",
             "sentence": f"Month by month, a country's passengers were within 20% of the forecast {m['good_enough_markets']['within_20_pct']:.0f}% of the time "
                         f"(within 10%: {m['good_enough_markets']['within_10_pct']:.0f}%); a nationality's hotel arrivals {m['good_enough_hotel']['within_20_pct']:.0f}% "
                         f"(within 10%: {m['good_enough_hotel']['within_10_pct']:.0f}%)."},
        ]
        return {"dates": m["dates"], "headlines": headlines,
                "pick_better_routes": routes, "pick_better_markets": markets,
                "confidence": {"pairs": conf["pairs"], "buckets": conf["buckets"], "at_least_80_pairs": sure["pairs"], "at_least_80_observed_pct": sure["observed_pct"]},
                "top_markets_of": m["top_markets"]["of"], "top_markets_mean_in_top": m["top_markets"]["mean_in_top"],
                "top_markets_per_date": [{"date": t["date"], "value": t["in_top"]} for t in m["top_markets"]["per_date"]],
                "cost_of_a_pick_mean_pct_of_best": m["cost_of_a_pick"]["mean_pct_of_best"],
                "cost_of_a_pick_worst_pct_of_best": m["cost_of_a_pick"]["worst_pct_of_best"],
                "good_enough_markets": m["good_enough_markets"], "good_enough_hotel": m["good_enough_hotel"],
                "rules": f"Held out: each forecast is scored on months it never saw. A route or market counts only if it really carried at least "
                         f"{decision_metrics_module.MIN_PASSENGERS} passengers a day; rates are passengers staying in Abu Dhabi per seat over the forecast's "
                         "seven months; the confidence is the simulator's own replayed-path confidence, built from the other dates' errors. "
                         "Thresholds were fixed before the results were seen."}

    def reveal(self, group="all", period="week"):
        """What actually happened after the forecast date vs the baseline forecast and its calibrated range.
        Memoised per (group, period): the replay behind it takes a few seconds, the data never changes."""
        key = (str(group).lower(), period)
        if key not in self.reveal_cache:
            self.reveal_cache[key] = self.reveal_uncached(group, period)
        return self.reveal_cache[key]

    def reveal_uncached(self, group, period):
        unit = "all" if group == "all" else "nationality"
        table = self.forecaster.arrival_ranges(unit=unit, period=period)
        label = "all" if group == "all" else group.upper()
        table = table[table["group"] == label].sort_values(period)
        if table.empty:
            raise KeyError(group)

        actual = self.hotels[(self.hotels["series"] != "DOMESTIC") & (self.hotels["date"] >= self.window_start)]
        if group != "all":
            actual = actual[actual["series"] == group.upper()]
        actual = actual.assign(start=uncertainty.period_start(actual["date"], period))
        published = actual.groupby("start")["arrivals"].agg(total="sum", count="count", size="size")

        points = []
        misses, actual_total, forecast_total, inside, scored = 0.0, 0.0, 0.0, 0, 0
        for _, row in table.iterrows():
            start = pd.Timestamp(row[period])
            value = None
            if start in published.index and published.at[start, "count"] == published.at[start, "size"]:
                value = float(published.at[start, "total"])
                misses += abs(value - float(row["forecast"]))
                actual_total += value
                forecast_total += float(row["forecast"])
                inside += int(row["low"] <= value <= row["high"])
                scored += 1
            points.append({"start": str(start.date()), "label": period_label(start, period), "forecast": round(float(row["forecast"])),
                           "low": round(float(row["low"])), "high": round(float(row["high"])),
                           "actual": None if value is None else round(value)})
        return {"group": "all international" if group == "all" else group, "period": period, "points": points,
                "forecast_total": round(forecast_total), "actual_total": round(actual_total),
                "inside_pct": None if scored == 0 else round(100 * inside / scored, 1),
                "error_pct": None if actual_total == 0 else round(100 * misses / actual_total, 1)}

    # -----------------------------------------------------------------
    # Why, precedents, plan, money, report
    # -----------------------------------------------------------------

    def why(self, route, versus=None):
        """
        Why one route brings more (or fewer) guests per 100 seats than another, from the model's own numbers:
        guests per 100 seats = 100 x seats filled x share staying x conversion rate (k x season over the window).
        Each factor's share of the gap is its share of the log ratio; the flip test sets one factor to the other
        route's value and asks whether the order changes. No model explanation beyond this arithmetic.
        """
        route = self.canonical_route(route)
        if versus is not None:
            versus = self.canonical_route(versus)
        table = self.route_table.set_index("route")
        if route not in table.index:
            raise KeyError(route)
        if versus is None:
            rank = int(table.at[route, "rank"])
            neighbour_rank = rank + 1 if rank < len(table) else rank - 1
            versus = table[table["rank"] == neighbour_rank].index[0]
        if versus not in table.index:
            raise KeyError(versus)
        factors = {"seats filled": "seats_filled", "stay in Abu Dhabi": "stay_share", "conversion rate": "conversion"}
        this_route, other_route = table.loc[route], table.loc[versus]
        this_per_100, other_per_100 = guests_per_100(this_route), guests_per_100(other_route)
        gap = np.log(max(this_per_100, 1e-9)) - np.log(max(other_per_100, 1e-9))

        rows = []
        for name, column in factors.items():
            own_value, other_value = float(this_route[column]), float(other_route[column])
            effect = np.log(max(own_value, 1e-9)) - np.log(max(other_value, 1e-9))
            swapped = this_route.copy()
            swapped[column] = other_value
            flips = (guests_per_100(swapped) - other_per_100) * (this_per_100 - other_per_100) < 0
            share = 100 * effect / gap if abs(gap) > 1e-9 else 0.0
            rows.append({"factor": name, "route_value": round(own_value, 3), "versus_value": round(other_value, 3),
                         "effect": float(effect), "effect_pct": round(float(share), 1), "flips": bool(flips)})
        total_pull = sum(abs(row["effect"]) for row in rows) or 1e-9
        for row in rows:
            row["share_pct"] = round(100 * abs(row["effect"]) / total_pull, 1)
            row["direction"] = "for" if row["effect"] * gap >= 0 else "against"
            del row["effect"]
        rows.sort(key=lambda row: -row["share_pct"])
        sentence = self.why_sentence(this_route["city"], other_route["city"], this_per_100, other_per_100, rows)
        return {"route": route, "versus": versus, "guests_per_100_seats": round(this_per_100, 1),
                "versus_guests_per_100_seats": round(other_per_100, 1), "sentence": sentence, "factors": rows,
                "provenance": {"seats filled": "modelled", "stay in Abu Dhabi": "modelled", "conversion rate": "measured"}}

    @staticmethod
    def why_sentence(city, other_city, per_100, other_per_100, rows):
        """The factors in words: 'mostly' above half the pull, 'partly' above a fifth, the rest named as small or as
        pulling the other way; no percentages."""
        def weight(share):
            if share >= 50:
                return "mostly"
            if share >= 20:
                return "partly"
            return "a little"
        if abs(per_100 - other_per_100) < 0.05:
            return f"{city} and {other_city} bring about the same hotel guests per 100 seats ({per_100:.1f} vs {other_per_100:.1f})."
        direction = "more" if per_100 > other_per_100 else "fewer"
        for_rows = [row for row in rows if row["direction"] == "for"]
        against_rows = [row for row in rows if row["direction"] == "against" and row["share_pct"] >= 10]
        reasons = ", ".join(f"{weight(row['share_pct'])} its {row['factor']} ({row['route_value']:.2f} vs {row['versus_value']:.2f})" for row in for_rows)
        sentence = f"{city} brings {direction} hotel guests per 100 seats than {other_city} ({per_100:.1f} vs {other_per_100:.1f}): {reasons}"
        if against_rows:
            sentence += "; " + " and ".join(f"its {row['factor']} pulls the other way" for row in against_rows)
        flips = [row for row in rows if row["flips"]]
        if flips:
            sentence += f". With {other_city}'s {flips[0]['factor']} the order would flip."
        else:
            sentence += "."
        return sentence

    def precedents(self, edit):
        """The closest real route changes (stage4_link/route_events, 107 events): same region first, then nearest in
        season and size, same kind (launch for added seats and new routes, exit for a switch-off)."""
        edit = self.canonical_edits([edit])[0]
        route = self.edit_route(edit)
        country = route.split(" | ")[0]
        region = region_of(country)
        cut = edit["type"] == "remove" or (edit["type"] == "edit_route" and (edit.get("seats_change") or 0) < 0)
        kind = "exit" if cut else "launch"
        month = pd.Timestamp(edit["start"]).month
        size = self.edit_passengers_per_day(edit, route)

        events = self.route_events["table"].copy()
        events["region"] = events["country"].map(region_of)
        month_gap = (events["date"].dt.month - month).abs()
        month_gap = np.minimum(month_gap, 12 - month_gap)
        size_gap = (np.log(events["x"].abs().clip(lower=1)) - np.log(max(size, 1))).abs()
        other_region = (events["region"] != region).astype(float)
        other_kind = (events["kind"] != kind).astype(float)
        events["score"] = other_region + month_gap / 6 + size_gap + other_kind
        closest = events.sort_values("score").head(N_PRECEDENTS)

        rows = []
        for _, event in closest.iterrows():
            same_way = np.sign(event["y"]) == np.sign(event["x"])
            rows.append({"country": event["country"], "nationality": event["nationality"], "date": str(event["date"].date()),
                         "kind": event["kind"], "routes": int(event["routes"]), "passengers_per_day": round(float(event["x"]), 1),
                         "arrivals_per_day": round(float(event["y"]), 1), "standard_error": round(float(event["se"]), 1),
                         "agrees": bool(same_way and abs(event["y"]) > event["se"])})
        central, low, high = self.route_events["measured"]
        return {"edit_label": self.edit_label(edit), "precedents": rows, "pooled_rate_per_100": round(central, 1),
                "pooled_low": round(low, 1), "pooled_high": round(high, 1),
                "note": "Each precedent: the country's P2P change per day 8 weeks after vs before (season removed) and "
                        "its own nationality's hotel arrivals change; 'agrees' = moved the same way beyond one standard error."}

    def edit_passengers_per_day(self, edit, route):
        """Roughly how many P2P passengers a day the edit adds (seats x the route's or region's rate)."""
        seats = float(edit.get("seats") or edit.get("seats_change") or 0)
        table = self.route_table.set_index("route")
        if route in table.index:
            return seats * float(table.at[route, "seats_filled"]) * float(table.at[route, "stay_share"])
        region = region_of(route.split(" | ")[0])
        same_region = self.route_table[self.route_table["region"] == region]
        pool = same_region if len(same_region) > 0 else self.route_table
        return seats * float(pool["seats_filled"].median()) * float(pool["stay_share"].median())

    def plan(self, request):
        """
        Greedy seat plan: markets ranked by guests per 100 seats over [start, end]; seats go to the best market up
        to its cap, then the next, until the target or the seat budget is reached. Added seats fill at 93% of the
        market's rate (schedule.ADDED_SEAT_FILL). The chance comes from the conversion rates' measured ranges.
        """
        start, end = pd.Timestamp(request.start), pd.Timestamp(request.end)
        days = (end - start).days + 1
        if days <= 0:
            raise ValueError("end must be after start")
        markets = self.rank(str(start.date()), str(end.date()))
        budget_left = request.seat_budget if request.seat_budget is not None else float("inf")
        cap = request.cap_per_market if request.cap_per_market is not None else float("inf")

        steps = []
        guests_so_far, seats_total = 0.0, 0.0
        seats_by_nationality, per_100_by_nationality = {}, {}
        for number, market in enumerate(markets):
            if guests_so_far >= request.target_guests or budget_left <= 0:
                break
            guests_per_seat = days * market["guests_per_100_seats"] / 100 * schedule.ADDED_SEAT_FILL
            seats_here = 0.0
            while guests_so_far < request.target_guests and budget_left > 0 and seats_here < cap:
                seats = min(request.step_seats, budget_left, cap - seats_here)
                seats_here += seats
                budget_left -= seats
                guests_so_far += seats * guests_per_seat
                seats_total += seats
            if seats_here > 0:
                seats_by_nationality[market["nationality"]] = seats_here
                per_100_by_nationality[market["nationality"]] = market["guests_per_100_seats"]
                steps.append({"country": market["country"], "seats_per_day": round(seats_here),
                              "guests": round(seats_here * guests_per_seat), "guests_so_far": round(guests_so_far),
                              "reason": f"{market['guests_per_100_seats']} guests per 100 seats ({market['source']}), rank {number + 1}"})

        nationalities = list(seats_by_nationality)
        rng = np.random.default_rng(ranges.SEED)
        multipliers = ranges.rate_multipliers(self.rate_table, nationalities, rng)
        totals = np.zeros(ranges.N_PATHS)
        for column, nationality in enumerate(nationalities):
            guests = seats_by_nationality[nationality] * days * per_100_by_nationality[nationality] / 100 * schedule.ADDED_SEAT_FILL
            totals += guests * multipliers[:, column]
        chance = float((totals >= request.target_guests).mean()) if nationalities else 0.0
        low = float(np.quantile(totals, 0.1)) if nationalities else 0.0
        high = float(np.quantile(totals, 0.9)) if nationalities else 0.0
        plans, step_used = self.plan_options(markets, days, request, seats_total)
        return {"target_guests": request.target_guests, "reached": guests_so_far >= request.target_guests,
                "chance_pct": round(100 * chance, 1), "total_seats_per_day": round(seats_total), "total_guests": round(guests_so_far),
                "low": round(low), "high": round(high), "steps": steps, "plans": plans, "search_step_seats": step_used,
                "note": "Own nationality, measured rates, added seats filling at 93% of the market's rate; costs are the "
                        "planner's. Chance: share of conversion-rate draws (their measured 80% ranges) reaching the target. "
                        f"Plans: every split of the seats across the best {PLAN_MARKETS} markets in steps of {step_used:g} seats a day, "
                        "within the limits, ranked by the chance of reaching the target, then by fewer seats."}

    def plan_options(self, markets, days, request, greedy_seats):
        """
        The PLAN_OPTIONS ways to reach the target most likely to work: every split of the seats across the best
        PLAN_MARKETS markets (in steps of step_seats, each market up to its cap, in total up to the seat budget, or
        up to PLAN_SEATS_FACTOR x the greedy plan's seats when there is no budget), scored on the same conversion-rate
        draws as the greedy plan: chance of reaching the target, then fewer seats, then more guests. Expected guests
        are linear in seats, so the greedy plan is the best in expectation; spreading seats can still beat it on
        chance, because the markets' rate ranges partly cancel. Returns (plans, the step used).
        """
        top = [m for m in markets if m["guests_per_100_seats"] > 0][:PLAN_MARKETS]
        if not top:
            return [], request.step_seats
        most_seats = request.seat_budget if request.seat_budget is not None else PLAN_SEATS_FACTOR * max(greedy_seats, request.step_seats)
        step = request.step_seats
        if most_seats / step > PLAN_MAX_UNITS:
            step = most_seats / PLAN_MAX_UNITS                         # coarser steps keep the search small
        total_units = int(np.floor(most_seats / step + 1e-9))
        cap_units = total_units if request.cap_per_market is None else int(np.floor(request.cap_per_market / step + 1e-9))
        if total_units == 0 or cap_units == 0:
            return [], step

        splits = np.array(seat_splits(len(top), total_units, cap_units), dtype=float)      # [splits x markets], in units
        seats = splits * step
        guests_per_seat = np.array([days * m["guests_per_100_seats"] / 100 * schedule.ADDED_SEAT_FILL for m in top])
        expected = seats @ guests_per_seat
        rng = np.random.default_rng(ranges.SEED)
        multipliers = ranges.rate_multipliers(self.rate_table, [m["nationality"] for m in top], rng)   # [paths x markets]
        totals = seats @ (guests_per_seat[:, np.newaxis] * multipliers.T)                            # [splits x paths]
        chance = (totals >= request.target_guests).mean(axis=1)
        low = np.quantile(totals, 0.1, axis=1)
        high = np.quantile(totals, 0.9, axis=1)
        seats_total = seats.sum(axis=1)

        order = np.lexsort((-expected, seats_total, -chance))         # chance first, then fewer seats, then more guests
        plans = []
        for rank, index in enumerate(order[:PLAN_OPTIONS]):
            steps, so_far = [], 0.0
            for column, market in enumerate(top):
                if seats[index, column] <= 0:
                    continue
                guests = seats[index, column] * guests_per_seat[column]
                so_far += guests
                steps.append({"country": market["country"], "seats_per_day": round(seats[index, column]), "guests": round(guests),
                              "guests_so_far": round(so_far),
                              "reason": f"{market['guests_per_100_seats']} guests per 100 seats ({market['source']}), rank {column + 1}"})
            plans.append({"rank": rank + 1, "chance_pct": round(100 * float(chance[index]), 1),
                          "total_seats_per_day": round(float(seats_total[index])), "total_guests": round(float(expected[index])),
                          "low": round(float(low[index])), "high": round(float(high[index])),
                          "reached": bool(expected[index] >= request.target_guests), "steps": steps})
        return plans, step

    @staticmethod
    def money(request):
        """Arithmetic on the planner's inputs: guests -> guest nights -> room nights -> revenue."""
        guest_nights = request.guests * request.nights_per_guest
        room_nights = guest_nights / request.guests_per_room if request.guests_per_room > 0 else 0.0
        revenue = room_nights * request.rate_per_night
        cost_per_room_night = None
        if request.cost and room_nights > 0:
            cost_per_room_night = round(request.cost / room_nights, 2)
        return {"guest_nights": round(guest_nights), "room_nights": round(room_nights), "revenue": round(revenue),
                "cost_per_room_night": cost_per_room_night,
                "provenance": {"guests": "modelled", "nights_per_guest": "planner", "guests_per_room": "planner",
                               "rate_per_night": "planner", "cost": "planner"}}

    def report(self, request):
        """One page in Markdown: the scenario, the numbers with their ranges, the verdict, provenance, assumptions."""
        result = self.scenario(request)
        lines = [f"# Scenario report (forecast date {result['forecast_date']}, window {result['window_start']} to {result['window_end']})", ""]
        lines.append("## Changes")
        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        for edit in request.edits:
            data = edit.model_dump()
            label = edit.label or self.edit_label(self.canonical_edits([data])[0])
            if edit.type == "remove":
                what = "no flights"
            elif edit.seats_change is not None:
                what = f"{edit.seats_change:+g} seats a day"
            else:
                what = f"{edit.seats or 0:g} seats a day"
            line = f"- {label}: {what}, {edit.start} to {edit.end}"
            if edit.weekdays:
                line += ", on " + ", ".join(day_names[day] for day in edit.weekdays)
            lines.append(line)
        for route, setting in request.route_overrides.items():
            chosen = [f"{key} = {value}" for key, value in setting.model_dump().items() if value not in (None, "none")]
            if chosen:
                lines.append(f"- settings for {route}: " + ", ".join(chosen))
        lines += ["", "## Extra hotel guests over the window",
                  f"- normal {result['normal']:+,} (80% range {result['low']:+,} to {result['high']:+,})",
                  f"- verdict: {result['verdict']}" + (f" from the week of {result['visible_from']}" if result["visible_from"] else ""),
                  f"- markets: {', '.join(title_case(n) for n in result['affected_nationalities']) or 'none'}"]
        if result["others_not_tracked"]:
            lines.append(f"- other-nationality guests the hotel data cannot list: {result['others_not_tracked']:,}")
        lines += ["", "## By route"]
        for row in result["by_route"]:
            lines.append(f"- {row['label']}: {row['normal']:+,} ({row['low']:+,} to {row['high']:+,})")
        lines += ["", "## Provenance"]
        for key, value in result["provenance"].items():
            lines.append(f"- {key}: {value}")
        lines += ["", f"Range: {result['range_method']}", "", "## Assumptions"]
        for assumption in ASSUMPTIONS:
            lines.append(f"- {assumption}")
        return {"markdown": "\n".join(lines)}
