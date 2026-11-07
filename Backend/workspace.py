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
import hashlib
import json
import time

import numpy as np
import pandas as pd

from Backend import paths  # noqa: F401  (puts src/ on sys.path)
from Backend import ranges

import config
from Simulator import schedule, uncertainty
from Simulator.evaluation import performance
from Simulator.forecasting import Forecaster
from stage1_load.load_flights import load_flights
from stage1_load.load_hotels import load_test, load_train
from stage4_link import flight_part, other_nationalities
from stage4_link.regions import is_market, region_of
from stage4_link.route_events import load_route_events

WEEKS_FOR_FACTS = 8            # route facts (days per week, seats) are read over the first 8 weeks of the window
HISTORY_MONTHS = 21            # passengers per month shown on a route card
PERIODS = ["day", "week", "month"]
BREAKDOWNS = ["all", "nationality", "region"]
TOTAL_PERIOD = "month"         # whole-window totals use the paths calibrated at the coarsest level
SMALL = 0.5                    # a nationality whose extra guests stay below this over the window is "not affected"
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
        self.route_table = self.build_route_table()

        # the ranges: back-tests (cached) -> error libraries and calibration factors
        self.backtests = performance.run(self.forecaster, mode="full")
        self.forecaster.fit_uncertainty(mode="full")
        self.flight_library = ranges.flight_error_library(self.forecaster, self.backtests)
        self.flight_factors = ranges.flight_widen_factors(self.backtests)
        self.hotel_library = self.forecaster.error_library["hotel arrivals"]
        self.hotel_factors = self.forecaster.error_library["widen factors"].to_dict()
        self.rate_table = ranges.load_rate_table()
        self.route_events = load_route_events()
        self.startup_seconds = time.time() - started

    # -----------------------------------------------------------------
    # Baseline helpers
    # -----------------------------------------------------------------

    def conversion_per_country(self):
        """{country: own-nationality hotel guests per P2P passenger over the window} (measured rates, season in)."""
        report = self.baseline_report.set_index("country")
        conversion = report["own"] / report["P2P"].where(report["P2P"] > 0)
        return conversion.fillna(0.0).to_dict()

    def build_route_table(self):
        """One row per route flying in the window: facts over the first 8 weeks, guests per 100 seats, rank."""
        rows = self.baseline_rows
        facts_end = self.window_start + (7 * WEEKS_FOR_FACTS - 1) * DAY
        early = rows[(rows["date"] <= facts_end) & (rows["seats"] > 0)]
        table = early.groupby(["route", "country", "city", "airline"]).agg(
            flying_days=("date", "size"), seats=("seats", "sum"), p2p=("p2p_hat", "sum"),
            seats_filled=("lf_hat", "mean"), stay_share=("share_hat", "mean")).reset_index()
        table["days_per_week"] = table["flying_days"] / WEEKS_FOR_FACTS
        table["seats_per_day"] = table["seats"] / table["flying_days"]
        table["conversion"] = table["country"].map(self.conversion).fillna(0.0)
        p2p_per_seat = table["p2p"] / table["seats"]
        table["guests_per_100_seats"] = 100 * p2p_per_seat * table["conversion"]
        table["region"] = table["country"].map(region_of)
        table["market"] = table["country"].map(is_market)
        table = table.sort_values("guests_per_100_seats", ascending=False).reset_index(drop=True)
        table["rank"] = range(1, len(table) + 1)
        return table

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

    def routes(self):
        records = []
        for _, row in self.route_table.iterrows():
            records.append({"route": row["route"], "country": row["country"], "city": row["city"], "airline": row["airline"],
                            "region": row["region"], "market": bool(row["market"]),
                            "days_per_week": round(float(row["days_per_week"]), 2),
                            "seats_per_day": round(float(row["seats_per_day"])),
                            "seats_filled": round(float(row["seats_filled"]), 3),
                            "stay_share": round(float(row["stay_share"]), 3),
                            "guests_per_100_seats": round(float(row["guests_per_100_seats"]), 1), "rank": int(row["rank"])})
        return records

    def countries(self):
        flown = self.flights[self.flights["operational"] == 1]
        records = []
        for country, part in flown.groupby("country"):
            records.append({"country": country, "region": region_of(country), "market": is_market(country),
                            "cities": sorted(part["city"].unique()), "airlines": sorted(part["airline"].unique())})
        return records

    # -----------------------------------------------------------------
    # Scenario
    # -----------------------------------------------------------------

    def scenario(self, request):
        started = time.time()
        edits = [edit.model_dump() for edit in request.edits]
        settings = {route: setting.model_dump() for route, setting in request.route_overrides.items()}
        flight_overrides = self.flight_overrides(settings)
        country_overrides, others_provenance = self.others_overrides(settings)

        rows = self.forecaster.forecast_routes(edits=edits, route_overrides=flight_overrides or None)
        extra_routes = self.extra_passengers(rows)

        # the error paths are calibrated per period (day / week / month), so one set of paths per period
        route_ratios, paths, point, not_tracked = {}, {}, None, 0.0
        for period in PERIODS:
            route_ratios[period] = self.route_ratios(extra_routes, period)
            point, paths[period], not_tracked = self.guest_paths(extra_routes, route_ratios[period], country_overrides)
        affected = sorted(point.columns)

        views = self.views(point, paths)
        total = self.window_total(point, paths[TOTAL_PERIOD])
        by_route = self.by_route(edits, extra_routes, route_ratios[TOTAL_PERIOD], country_overrides)
        verdict, visible_from = self.verdict(views)

        provenance = {"extra guests": "measured", "extra passengers": "modelled", "others": others_provenance,
                      "range": "measured"}
        years = sorted({self.date.year, self.window_start.year, self.window_end.year})
        return {"forecast_date": str(self.date.date()), "window_start": str(self.window_start.date()),
                "window_end": str(self.window_end.date()), "years": years,
                "normal": round(total["forecast"]), "low": round(total["low"]), "high": round(total["high"]),
                "coverage": ranges.COVERAGE, "verdict": verdict, "visible_from": visible_from, "views": views,
                "by_route": by_route, "affected_nationalities": affected, "others_not_tracked": round(not_tracked),
                "provenance": provenance, "range_method": ranges.RANGE_METHOD,
                "seconds": round(time.time() - started, 2),
                "hash": hashlib.sha256(json.dumps(request.model_dump(), sort_keys=True).encode()).hexdigest()[:12]}

    @staticmethod
    def flight_overrides(settings):
        """The planner's load factor / P2P share per route, in the form flight_train.apply_route_overrides takes."""
        overrides = {}
        for route, setting in settings.items():
            override = {}
            for key in ["load_factor", "p2p_share"]:
                if setting.get(key) is not None:
                    override[key] = setting[key]
            if override:
                overrides[route] = override
        return overrides

    def others_overrides(self, settings):
        """
        {country: {"other_rate": rate}} for the routes whose setting counts other nationalities, and the provenance
        word for the response. "region": the median measured conversion rate of the country's region (assumed).
        "rate": the planner's number. A country with two routes set differently keeps the last one.
        """
        overrides = {}
        provenance = "not estimated"
        for route, setting in settings.items():
            country = route.split(" | ")[0]
            choice = setting.get("others", "none")
            if choice == "none":
                continue
            if choice == "region":
                overrides[country] = {"other_rate": self.region_rate(country)}
                provenance = "assumed"
            else:
                rate = setting.get("other_rate")
                if rate is None:
                    raise ValueError(f"route {route!r}: others = 'rate' needs an other_rate (0-1 per non-own passenger)")
                overrides[country] = {"other_rate": float(rate)}
                provenance = "planner"
        return overrides, provenance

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
        """{route: [paths x days] error multipliers of its extra passengers} from the flight model's back-tests,
        calibrated at this period's level for the route's size class."""
        if extra_routes.empty:
            return {}
        routes = list(extra_routes.columns)
        factors = [ranges.factor_for(self.flight_factors, f"route x {period}", self.route_size(route, extra_routes)) for route in routes]
        all_paths = ranges.ratio_paths(self.days_ahead, routes, self.flight_library, factors)
        return {route: all_paths[:, :, number] for number, route in enumerate(routes)}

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

    def guest_paths(self, extra_routes, route_ratios, country_overrides):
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

        own = flight_part.flight_part(extra_country, rates, self.days)
        own = own.loc[:, own.abs().sum() > SMALL]
        others = other_nationalities.other_part(extra_country, rates, self.days, country_overrides)
        is_not_tracked = others["nationality"] == other_nationalities.NOT_TRACKED
        not_tracked = float(others.loc[is_not_tracked, "others"].sum())
        others = others[~is_not_tracked]

        units = sorted(set(own.columns) | set(others["nationality"]))
        point = pd.DataFrame(0.0, index=self.days, columns=units)
        paths = np.zeros((n_paths, len(self.days), len(units)))
        rng = np.random.default_rng(ranges.SEED)
        rate_multipliers = ranges.rate_multipliers(self.rate_table, units, rng)
        others_multipliers = ranges.others_multipliers(rng)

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

    def by_route(self, edits, extra_routes, route_ratios, country_overrides):
        """The window total per changed route (own + others as set), ranges from its own error paths."""
        labels = {}
        for edit in edits:
            labels[self.edit_route(edit)] = self.edit_label(edit)
        result = []
        for route in extra_routes.columns:
            point, paths, _ = self.guest_paths(extra_routes[[route]], {route: route_ratios[route]}, country_overrides)
            total = self.window_total(point, paths)
            result.append({"route": route, "label": labels.get(route, route.split(" | ")[1]),
                           "normal": round(total["forecast"]), "low": round(total["low"]), "high": round(total["high"])})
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
        facts = self.route_table[self.route_table["route"] == route]
        if facts.empty:
            raise KeyError(route)
        facts = facts.iloc[0]
        history = self.flights[(self.flights["route"] == route) & (self.flights["date"] <= self.date) & (self.flights["operational"] == 1)]
        monthly = history.groupby(history["date"].dt.to_period("M"))["p2p"].sum()
        monthly = monthly[monthly.index >= (self.date - pd.DateOffset(months=HISTORY_MONTHS)).to_period("M")]
        conversion = self.conversion.get(facts["country"], 0.0)
        last_12 = monthly.iloc[-12:]
        before = monthly.iloc[-24:-12]
        trend = None
        if before.sum() > 0 and len(before) == 12:
            trend = round(100 * (last_12.sum() / before.sum() - 1), 1)
        return {"route": route, "country": facts["country"], "city": facts["city"], "airline": facts["airline"],
                "region": facts["region"], "days_per_week": round(float(facts["days_per_week"]), 2),
                "seats_per_day": round(float(facts["seats_per_day"])), "seats_filled": round(float(facts["seats_filled"]), 3),
                "stay_share": round(float(facts["stay_share"]), 3), "guests_per_100_seats": round(float(facts["guests_per_100_seats"]), 1),
                "rank": int(facts["rank"]), "of_routes": len(self.route_table),
                "passengers_by_month": [{"month": str(month), "value": round(float(value))} for month, value in monthly.items()],
                "guests_by_month": [{"month": str(month), "value": round(float(value) * conversion)} for month, value in last_12.items()],
                "trend_pct": trend,
                "provenance": {"passengers_by_month": "measured", "guests_by_month": "modelled", "seats_filled": "modelled",
                               "stay_share": "modelled", "guests_per_100_seats": "modelled"}}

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

    def reveal(self, group="all", period="week"):
        """What actually happened after the forecast date vs the baseline forecast and its calibrated range."""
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
                         "effect_pct": round(float(share), 1), "flips": bool(flips)})
        rows.sort(key=lambda row: -abs(row["effect_pct"]))
        main = rows[0]
        direction = "more" if gap > 0 else "fewer"
        sentence = (f"{this_route['city']} brings {direction} hotel guests per 100 seats than {other_route['city']} "
                    f"({this_per_100:.1f} vs {other_per_100:.1f}), mostly because of its {main['factor']} "
                    f"({main['route_value']:.2f} vs {main['versus_value']:.2f}, {abs(main['effect_pct']):.0f}% of the gap)")
        if main["flips"]:
            sentence += f"; with {other_route['city']}'s {main['factor']} the order would flip."
        else:
            sentence += "."
        return {"route": route, "versus": versus, "guests_per_100_seats": round(this_per_100, 1),
                "versus_guests_per_100_seats": round(other_per_100, 1), "sentence": sentence, "factors": rows,
                "provenance": {"seats filled": "modelled", "stay in Abu Dhabi": "modelled", "conversion rate": "measured"}}

    def precedents(self, edit):
        """The closest real route changes (stage4_link/route_events, 107 events): same region first, then nearest in
        season and size, same kind (launch for added seats and new routes, exit for a switch-off)."""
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
        return {"target_guests": request.target_guests, "reached": guests_so_far >= request.target_guests,
                "chance_pct": round(100 * chance, 1), "total_seats_per_day": round(seats_total), "total_guests": round(guests_so_far),
                "low": round(low), "high": round(high), "steps": steps,
                "note": "Own nationality, measured rates, added seats filling at 93% of the market's rate; costs are the "
                        "planner's. Chance: share of conversion-rate draws (their measured 80% ranges) reaching the target."}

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
        for edit in request.edits:
            line = f"- {self.edit_label(edit.model_dump())}: {edit.type}, {edit.seats or 0:g} seats per day, {edit.start} to {edit.end}"
            if edit.weekdays:
                line += f", weekdays {edit.weekdays}"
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
