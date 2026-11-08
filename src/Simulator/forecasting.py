"""
The Forecaster: the central class for forecasts, scenarios and case studies.

It holds the data and one point in time - the forecasting date, the last day whose data counts as observed - so
anything built on it can only use what was known on that day. Methods are added one at a time.

    from stage1_load.load_flights import load_flights
    from stage1_load.load_hotels import load_train, load_test

    hotels = pd.concat([load_train(), load_test()], ignore_index=True)
    forecaster = Forecaster(hotels=hotels, flights=load_flights(), forecast_date="2025-07-31",
                            train_horizon=213, history_length=367)
    forecaster.fit("2025-07-31")        # trains (or loads) every model for that forecasting date

Inputs:
    hotels          stage 1 hotel table: one row per series (nationality or DOMESTIC) and day
    flights         stage 1 flight table: one row per route and day
    forecast_date   the last observed day; forecasts start the day after
    train_horizon   how many days ahead the models are trained to predict
    history_length  how many days before the forecasting date the history features may look back

fit(forecast_date) trains everything that depends on the forecasting date, on data up to that day only:
    flight_model       P2P per route and day (stage 2, all routes)
    arrivals_models    hotel arrivals and same-day guests with nothing known, international + domestic (stage 3)
    departure_model    guests in house from arrivals (stage 3)
    flight_part_rates  the additive structure's k, next-day share and seasons (stage4_link/flight_part.py)
    rest_model         the hotel arrivals model (international) trained on arrivals minus the flight part

forecast_arrivals() gives, from the first forecast day, every series' rest, flight part and total arrivals:
    arrivals = rest forecast + flight part (k x season x timed forecast P2P of the own country, measured)
    (DOMESTIC: no flight part)
flight_contribution() says how much of hotel arrivals the flight part is.
route_arrivals() reports per departure country the arrivals its routes bring: its own nationality (measured), plus
other nationalities only where the planner states a rate (nothing is assumed for them otherwise).
Every piece is cached per forecasting date and horizon (cache/forecaster/...), so a date used before only reloads.
models_at(date) gives the same pieces for any date without moving the Forecaster (used by the back-tests).

Ranges (Simulator/uncertainty.py) are set up separately, after fit, because they come from the back-tests (eval):
    forecaster.fit_uncertainty(mode="quick")             # the library of past error patterns
    forecaster.arrival_ranges("region", "month")         # forecast, low, median, high per region and month

eval(performance=True, utility=False) runs the evaluations (Simulator/evaluation/) and returns DataFrames.
"""
import pandas as pd

import cache
from Simulator import schedule, uncertainty
from Simulator.evaluation import performance as performance_evaluation
from stage2_flights import flight_train
from stage3_hotels import hotel_arrivals_model
from stage3_hotels.departure_model import DepartureEnsemble
from stage3_hotels.hotel_tables import HotelTables
from stage4_link import flight_part, other_nationalities
from stage4_link.country_p2p import country_daily_p2p

HOTEL_COLUMNS = ["series", "date", "guests", "arrivals", "same_day", "observed"]
FLIGHT_COLUMNS = ["route", "country", "city", "airline", "date", "seats", "pax", "p2p", "operational"]
MIN_TRAINING_DAYS = 180         # a forecasting date needs ~6 months of data before it (history windows + rows)
DAY = pd.Timedelta(days=1)


class Forecaster:

    def __init__(self, hotels, flights, forecast_date, train_horizon, history_length):
        self.hotels = hotels
        self.flights = flights
        self.train_horizon = int(train_horizon)
        self.history_length = int(history_length)
        self.check_inputs()
        self.set_forecast_date(forecast_date)

        # filled by fit()
        self.fitted_date = None
        self.flight_model = None
        self.arrivals_models = None
        self.departure_model = None
        self.flight_part_rates = None
        self.rest_model = None

        # filled by fit_uncertainty()
        self.error_library = None

    # -----------------------------------------------------------------
    # The forecasting date
    # -----------------------------------------------------------------

    def check_inputs(self):
        """Clear errors for inputs that would make every later step wrong."""
        missing = [column for column in HOTEL_COLUMNS if column not in self.hotels.columns]
        if missing:
            raise ValueError(f"hotels is missing the columns {missing} (use the stage 1 hotel table)")
        missing = [column for column in FLIGHT_COLUMNS if column not in self.flights.columns]
        if missing:
            raise ValueError(f"flights is missing the columns {missing} (use the stage 1 flight table)")
        if self.train_horizon < 1:
            raise ValueError("train_horizon must be at least 1 day")
        if self.history_length < 1:
            raise ValueError("history_length must be at least 1 day")

    def set_forecast_date(self, forecast_date):
        """Move the forecasting date: the dates derived from it and what was known on it."""
        forecast_date = pd.Timestamp(forecast_date)
        for name, table in [("hotels", self.hotels), ("flights", self.flights)]:
            first, last = table["date"].min(), table["date"].max()
            if not first <= forecast_date <= last:
                raise ValueError(f"forecast_date {forecast_date.date()} is outside the {name} data "
                                 f"({first.date()} to {last.date()})")

        self.forecast_date = forecast_date
        self.first_forecast_day = forecast_date + DAY
        self.history_start = forecast_date - (self.history_length - 1) * DAY
        self.known_hotels = self.hotels[self.hotels["date"] <= forecast_date]
        self.known_flights = self.flights[self.flights["date"] <= forecast_date]

    def known_hotels_at(self, date):
        """The hotel rows known on `date` (up to and including it)."""
        return self.hotels[self.hotels["date"] <= pd.Timestamp(date)]

    def last_guests_day(self):
        """The last day with published guest counts (the models need guests to train)."""
        published = self.hotels["guests"].notna() & (self.hotels["observed"] == 1)
        return self.hotels.loc[published, "date"].max()

    # -----------------------------------------------------------------
    # Training everything that depends on the forecasting date
    # -----------------------------------------------------------------

    def fit(self, forecast_date, force=False):
        """
        Train (or load from the cache) every model for this forecasting date, on data up to that day only.
        Does nothing if the Forecaster is already fitted at this date (force=True retrains anyway).
        """
        forecast_date = pd.Timestamp(forecast_date)
        if self.fitted_date == forecast_date and not force:
            print(f"Already fitted at {forecast_date.date()}: nothing to do (fit(..., force=True) retrains).")
            return self

        if forecast_date > self.last_guests_day():
            raise ValueError(f"{forecast_date.date()} is after the last day with guest counts "
                             f"({self.last_guests_day().date()}); training needs guests (estimated guests: not built yet)")
        earliest = max(self.hotels["date"].min(), self.flights["date"].min()) + MIN_TRAINING_DAYS * DAY
        if forecast_date < earliest:
            raise ValueError(f"{forecast_date.date()} is too early: the models need data from at least "
                             f"{MIN_TRAINING_DAYS} days before it (earliest {earliest.date()})")

        self.set_forecast_date(forecast_date)
        print(f"Fitting at {forecast_date.date()} (horizon {self.train_horizon} days):")
        models = self.models_at(forecast_date, force=force)
        self.flight_model = models["flight_model"]
        self.arrivals_models = models["arrivals_models"]
        self.departure_model = models["departure_model"]
        self.flight_part_rates = models["flight_part_rates"]
        self.rest_model = models["rest_model"]
        self.fitted_date = forecast_date
        print("Done.")
        return self

    def models_at(self, date, force=False):
        """Every piece trained on data up to `date` (cached), without moving the Forecaster's own date."""
        date = pd.Timestamp(date)
        models = {"flight_model": self.fit_flight_model(date, force),
                  "arrivals_models": self.fit_arrivals_models(date, force),
                  "departure_model": self.fit_departure_model(date, force),
                  "flight_part_rates": self.fit_flight_part_rates(date, force),
                  "rest_model": self.fit_rest_model(date, force)}
        return models

    def forecast_days(self, date):
        """
        The forecast window after `date`: train_horizon days, cut at the last day with flight data. (213 days from
        1 Aug 2025 reach 1 Mar 2026, one day past the flights: the flight part would drop to ~0 there.)
        """
        days = pd.date_range(pd.Timestamp(date) + DAY, periods=self.train_horizon)
        return days[days <= self.flights["date"].max()]

    def cache_name(self, date, piece):
        return f"forecaster/{pd.Timestamp(date).date()}_{self.train_horizon}d/{piece}"

    def fit_flight_model(self, date, force=False):
        """Stage 2 flight model on every route, targets up to `date`."""
        def build():
            return flight_train.train_flight_model(self.flights, date, self.train_horizon, routes=None)
        return cache.cached(self.cache_name(date, "flight_model"), build, force=force)

    def fit_arrivals_models(self, date, force=False):
        """Stage 3 arrivals models (international, domestic): arrivals and same-day guests with nothing known."""
        def build():
            known = self.known_hotels_at(date)
            trained = {}
            for segment in hotel_arrivals_model.SEGMENTS:
                grid = hotel_arrivals_model.segment_of(known, segment)
                trained[segment] = hotel_arrivals_model.train_arrivals_model(grid, date, self.train_horizon)
            return trained
        return cache.cached(self.cache_name(date, "arrivals_models"), build, force=force)

    def fit_departure_model(self, date, force=False):
        """Stage 3 departure-rate model: guests in house from arrivals."""
        def build():
            tables = HotelTables(self.known_hotels_at(date))
            return DepartureEnsemble().fit(tables, date)
        return cache.cached(self.cache_name(date, "departure_model"), build, force=force)

    def fit_flight_part_rates(self, date, force=False):
        """The additive structure's k, next-day share and season table, from the weekday barcode up to `date`."""
        def build():
            return flight_part.flight_part_rates(self.flights, self.known_hotels_at(date), end=date)
        return cache.cached(self.cache_name(date, "flight_part_rates"), build, force=force)

    def international_rest_grid(self, date, rates):
        """The international hotel grid up to `date` with arrivals replaced by the rest (actual flights: history;
        2022 from the monthly flight totals)."""
        known = hotel_arrivals_model.segment_of(self.known_hotels_at(date), "international")
        return flight_part.rest_grid(known, flight_part.p2p_history(self.flights), rates)

    def fit_rest_model(self, date, force=False):
        """The hotel arrivals model (international) trained on the rest: arrivals minus the flight part."""
        def build():
            rates = self.fit_flight_part_rates(date)
            grid, report = self.international_rest_grid(date, rates)
            trained = hotel_arrivals_model.train_arrivals_model(grid.drop(columns="flight_part_removed"), date,
                                                                self.train_horizon)
            return {"trained": trained, "report": report}
        return cache.cached(self.cache_name(date, "rest_model"), build, force=force)

    # -----------------------------------------------------------------
    # Forecasting hotel arrivals with the additive structure
    # -----------------------------------------------------------------

    def forecast_routes(self, date=None, flight_model=None, route_overrides=None, edits=None,
                        added_seat_fill=schedule.ADDED_SEAT_FILL, new_route_factor=flight_train.NEW_ROUTE_FACTOR):
        """
        The flight model's forecast per route and day after the forecasting date (from the known schedule): seats,
        lf_hat (load factor), share_hat (P2P share), p2p_hat. Default: the Forecaster's own date and flight model.
        edits: the planner's schedule edits (Simulator/schedule.py). Existing routes keep this baseline forecast and
               the edits are arithmetic on it (added seats fill at schedule.ADDED_SEAT_FILL of the route's rate);
               a new route is forecast by the model's cold-start path on the edited grid.
        route_overrides: the planner's load factor / P2P share for some routes, mostly new ones, as a number or per
        month (a ramp-up), e.g. {"Kuwait | Kuwait | Jazeera Airways": {"load_factor": {"2025-10": 0.6}}}
        (stage2_flights/flight_train.apply_route_overrides); applied after the edits.
        added_seat_fill / new_route_factor: the measured 0.93 and 0.87, replaceable by a planner (labelled by the API).
        """
        if date is None:
            date, flight_model = self.forecast_date, self.flight_model
        date = pd.Timestamp(date)
        last_day = min(date + self.train_horizon * DAY, self.flights["date"].max())
        columns = ["route", "country", "city", "airline", "date", "seats", "lf_hat", "share_hat", "p2p_hat"]
        rows = flight_train.forecast(flight_model, self.flights, [date + DAY], end=last_day)[columns]
        if edits:
            new_routes = [schedule.route_name(e["country"], e["city"], e["airline"]) for e in edits if e["type"] == "new_route"]
            new_route_rows = None
            if new_routes:
                flights, edited_routes = schedule.apply_edits(self.flights, edits, date)
                tables = schedule.patched_tables(self.flights, flights, edited_routes)
                new_route_rows = flight_train.forecast(flight_model, flights, [date + DAY], end=last_day,
                                                       routes=new_routes, tables=tables,
                                                       new_route_factor=new_route_factor)[columns]
            else:
                schedule.apply_edits(self.flights, edits, date)        # the same checks and errors
            rows = schedule.scenario_routes(rows, edits, date, new_route_rows, added_seat_fill=added_seat_fill)
        if route_overrides:
            rows = flight_train.apply_route_overrides(rows, route_overrides)
        return rows

    def forecast_p2p(self, date=None, flight_model=None, route_overrides=None, edits=None):
        """[days x countries] P2P per country: actual up to the forecasting date, the flight model's forecast after
        it (forecast_routes, with the planner's edits and route_overrides if given). Default: the Forecaster's own
        date. A new country (new_route) gets its own column."""
        if date is None:
            date, flight_model = self.forecast_date, self.flight_model
        date = pd.Timestamp(date)
        actual = country_daily_p2p(self.flights)
        rows = self.forecast_routes(date, flight_model, route_overrides, edits)
        forecast = rows.groupby(["date", "country"])["p2p_hat"].sum().unstack()
        columns = list(actual.columns) + [c for c in forecast.columns if c not in actual.columns]
        forecast = forecast.reindex(columns=columns).fillna(0.0)
        history = actual.reindex(columns=columns).fillna(0.0).loc[:date]
        return pd.concat([history, forecast]).sort_index()

    def forecast_arrivals(self, p2p_daily=None):
        """
        Hotel arrivals per series and day from the first forecast day, for train_horizon days:
            rest          the rest model's forecast (international) / the arrivals model's (DOMESTIC)
            flight_part   k x season x timed P2P of the nationality's own country (measured); 0 for DOMESTIC
            arrivals_hat  rest + flight part
            same_day_hat  same-day guests
        p2p_daily: [days x countries] P2P to use (default: forecast_p2p(); a scenario passes its own).
        No reconciliation. International arrivals are unbiased on the back-tests (-0.6%); DOMESTIC is over-forecast
        (+6.6%, 7 dates) - a domestic model issue, flights do not touch it.
        """
        if self.fitted_date is None:
            raise ValueError("fit(...) first")
        models = {"rest_model": self.rest_model, "flight_part_rates": self.flight_part_rates,
                  "arrivals_models": self.arrivals_models, "flight_model": self.flight_model}
        return self.arrivals_at(self.forecast_date, models, p2p_daily)

    def arrivals_at(self, date, models, p2p_daily=None):
        """forecast_arrivals for any forecasting date and its models (models_at), without moving the Forecaster."""
        date = pd.Timestamp(date)
        first_day = date + DAY
        if p2p_daily is None:
            p2p_daily = self.forecast_p2p(date, models["flight_model"])
        rates = flight_part.rates_with_borrowed_countries(models["flight_part_rates"], p2p_daily.columns)

        rest_grid, _ = self.international_rest_grid(date, rates)
        rest_grid = rest_grid.drop(columns="flight_part_removed")
        international = hotel_arrivals_model.forecast_from(models["rest_model"]["trained"], rest_grid, first_day,
                                                           self.train_horizon)
        dates = pd.DatetimeIndex(sorted(international["date"].unique()))
        own = flight_part.as_long(flight_part.flight_part(p2p_daily, rates, dates), "flight_part")
        international = international.merge(own, on=["series", "date"], how="left")
        international["flight_part"] = international["flight_part"].fillna(0.0)

        # a nationality new to the hotel data (a new country's flights): its arrivals are its flight part alone
        new_series = sorted(set(own["series"]) - set(international["series"]))
        if new_series:
            new_rows = own[own["series"].isin(new_series)].copy()
            new_rows["h"] = (new_rows["date"] - first_day).dt.days + 1
            new_rows["arrivals_hat"] = 0.0
            new_rows["same_day_hat"] = 0.0
            international = pd.concat([international, new_rows], ignore_index=True)

        domestic_grid = hotel_arrivals_model.segment_of(self.known_hotels_at(date), "domestic")
        domestic = hotel_arrivals_model.forecast_from(models["arrivals_models"]["domestic"], domestic_grid,
                                                      first_day, self.train_horizon)
        domestic["flight_part"] = 0.0

        forecast = pd.concat([international, domestic], ignore_index=True)
        forecast = forecast[forecast["date"].isin(self.forecast_days(date))]
        forecast = forecast.rename(columns={"arrivals_hat": "rest"})
        forecast["arrivals_hat"] = forecast["rest"] + forecast["flight_part"]
        return forecast[["series", "date", "h", "rest", "flight_part", "arrivals_hat", "same_day_hat"]]

    def flight_contribution(self, period="forecast", forecast=None):
        """
        How much of hotel arrivals the flight part is, per nationality, region, all international, all arrivals.
        period "forecast": the forecast window (from forecast_arrivals, or the table passed in);
        period "history":  the 365 days up to the forecasting date (actual flights, published days only).
        """
        if period == "forecast":
            if forecast is None:
                forecast = self.forecast_arrivals()
            return flight_part.contribution(forecast["arrivals_hat"], forecast["flight_part"], forecast["series"],
                                            forecast["series"].map(flight_part.region_of))
        grid, _ = self.international_rest_grid(self.forecast_date, self.flight_part_rates)
        domestic = hotel_arrivals_model.segment_of(self.known_hotels, "domestic").assign(flight_part_removed=0.0)
        grid = pd.concat([grid, domestic], ignore_index=True)
        recent = grid[(grid["date"] > self.forecast_date - 365 * DAY) & (grid["observed"] == 1)]
        arrivals = recent["arrivals"] + recent["flight_part_removed"]        # the rest + what was removed
        return flight_part.contribution(arrivals, recent["flight_part_removed"], recent["series"],
                                        recent["series"].map(flight_part.region_of))

    def route_arrivals(self, period="window", detail=False, p2p_daily=None, overrides=None):
        """
        Hotel arrivals brought by each departure country's routes over the forecast window:
            own        its own nationality: k x season x timed P2P - MEASURED (the flight part, weekday barcode)
            others     other nationalities on its flights - only where the planner gives an other_rate (and, if they
                       want, an others_mix); otherwise 0 and "not estimated" (other_nationalities.py)
            all        own + others
        Without overrides, own is exactly the flight_part of forecast_arrivals summed per departure country. For a
        scenario, pass its P2P: the change in each column is what the change brings.
        period: "window" (the whole forecast) or "month". detail=True: one row per (country, nationality).
        overrides: the planner's own numbers per departure country, e.g.
                   {"Kuwait": {"other_rate": 0.10, "others_mix": {"INDIA": 0.4}}, "United Kingdom": {"own_k": 0.5}};
                   the "assumptions" column says which numbers came from the planner.
        """
        if self.fitted_date is None:
            raise ValueError("fit(...) first")
        if p2p_daily is None:
            p2p_daily = self.forecast_p2p()
        if overrides is None:
            overrides = {}
        nationalities = set(self.hotels["series"].unique()) - {"DOMESTIC"}
        other_nationalities.check_overrides(overrides, p2p_daily.columns, nationalities)
        rates = self.rates_with_own_k(overrides)
        rates = flight_part.rates_with_borrowed_countries(rates, p2p_daily.columns)
        dates = self.forecast_days(self.forecast_date)

        own = flight_part.as_long(flight_part.flight_part(p2p_daily, rates, dates), "own")
        own = own.rename(columns={"series": "nationality"})
        own["country"] = own["nationality"].map(rates["table"]["country"])
        rows = own.dropna(subset=["country"])
        others = other_nationalities.other_part(p2p_daily, rates, dates, overrides)
        rows = rows.merge(others, on=["date", "country", "nationality"], how="outer")
        rows = rows.fillna({"own": 0.0, "others": 0.0})

        rows["period"] = self.period_labels(rows["date"], period, dates)
        if detail:
            return rows.groupby(["country", "nationality", "period"])[["own", "others"]].sum().reset_index()

        # residents of nationalities the hotel data does not list cannot be in its arrivals: shown apart, not in "all"
        not_tracked = rows["nationality"] == other_nationalities.NOT_TRACKED
        table = rows[~not_tracked].groupby(["country", "period"])[["own", "others"]].sum()
        table["not in hotel data"] = rows[not_tracked].groupby(["country", "period"])["others"].sum()
        table = table.reset_index().fillna({"not in hotel data": 0.0})

        passengers = flight_part.as_long(p2p_daily.reindex(dates).fillna(0.0), "P2P")
        passengers = passengers.rename(columns={"series": "country"})
        passengers["period"] = self.period_labels(passengers["date"], period, dates)
        passengers = passengers.groupby(["country", "period"])["P2P"].sum().reset_index()
        table = passengers.merge(table, on=["country", "period"], how="right")

        table["all"] = table["own"] + table["others"]
        nationality_of_country = rates["table"].reset_index().set_index("country")["series"]
        table["own nationality"] = table["country"].map(nationality_of_country)
        source_of_country = rates["table"].dropna(subset=["country"]).set_index("country")["source"]
        table["assumptions"] = [self.assumption_label(country, overrides, source_of_country.get(country, "measured"))
                                for country in table["country"]]
        columns = ["country", "period", "P2P", "all", "own nationality", "own", "others", "not in hotel data",
                   "assumptions"]
        table = table[columns].sort_values(["period", "all"], ascending=[True, False])
        return table.reset_index(drop=True)

    def rates_with_own_k(self, overrides):
        """The flight part rates with the planner's own_k in place of the measured k, where given."""
        if not any("own_k" in override for override in overrides.values()):
            return self.flight_part_rates
        table = self.flight_part_rates["table"].copy()
        for country, override in overrides.items():
            if "own_k" in override:
                table.loc[table["country"] == country, "k"] = float(override["own_k"])
        return {**self.flight_part_rates, "table": table}

    @staticmethod
    def assumption_label(country, overrides, source="measured"):
        """What the numbers rest on for one departure country: own measured (or borrowed from its region for a
        country new to the data); others not estimated; or the planner's inputs by name."""
        override = overrides.get(country, {})
        if override:
            return "planner: " + ", ".join(key for key in other_nationalities.OVERRIDE_KEYS if key in override)
        if source.startswith("region median"):
            return "own borrowed (region median, untested); others not estimated"
        return "own measured; others not estimated"

    @staticmethod
    def period_labels(day_column, period, dates):
        """"window": one label for the whole forecast window; "month": the month's first day."""
        if period == "window":
            return f"{dates[0].date()} to {dates[-1].date()}"
        if period == "month":
            return day_column.dt.to_period("M").dt.start_time
        raise ValueError(f"period must be window or month, not {period}")

    # -----------------------------------------------------------------
    # Ranges
    # -----------------------------------------------------------------

    def fit_uncertainty(self, mode="quick", dates=None):
        """
        The library of past error patterns the ranges replay (Simulator/uncertainty.py): every back-test forecast of
        hotel arrivals, from the cached back-tests (the same as eval's; "full" gives more patterns and better ranges).
        Only errors on days up to the forecasting date are kept: nothing after it may be used.
        Also keeps the widen factor per level from the back-tests' coverage check (the calibration).
        """
        backtests = performance_evaluation.run(self, mode=mode, dates=dates)
        scored = backtests["scored"]
        both = pd.concat([scored[performance_evaluation.INTERNATIONAL], scored[performance_evaluation.DOMESTIC]])
        ratios = uncertainty.error_ratios(both, "series")
        ratios = uncertainty.blank_days(ratios, self.first_forecast_day, pd.Timestamp.max)
        widen_factors = backtests["ranges coverage"]["widen factor"]
        if (widen_factors >= uncertainty.MAX_WIDEN).any():
            # with 3 dates, holding one out leaves 1-2 patterns per block: ranges of ~zero width that cannot be fixed
            print(f"mode={mode!r} has too few back-test dates to calibrate ranges: use mode='full' for ranges")
        self.error_library = {"hotel arrivals": ratios, "widen factors": widen_factors,
                              "forecast_date": self.forecast_date, "mode": mode}

    def arrival_ranges(self, unit="nationality", period="month", forecast=None, calibrated=True):
        """
        80% ranges for hotel arrivals per unit and period ("day", "week", "month"): the forecast, the median replayed
        path, low and high. Units: "nationality", "region", "all" (all INTERNATIONAL) or "domestic" - never mixed,
        flights only touch international arrivals.
        calibrated: widened by the level's factor so that 80% of actuals fell inside on the held-out back-tests
                    (False: the raw 10th-90th percentile of the replayed paths, too narrow with few back-test dates).
        forecast: a forecast_arrivals() table (default: the baseline). A scenario passes its own; its ranges then hold
        the baseline's errors only (not yet the doubt about k).
        """
        if self.error_library is None or self.error_library["forecast_date"] != self.forecast_date:
            raise ValueError("fit_uncertainty(...) first (for this forecasting date)")
        if forecast is None:
            forecast = self.forecast_arrivals()
        days_ahead = (forecast["date"] - self.forecast_date).dt.days
        forecast_wide = forecast.assign(days_ahead=days_ahead).pivot(index="days_ahead", columns="series",
                                                                     values="arrivals_hat")
        dates = self.forecast_date + pd.to_timedelta(forecast_wide.index, unit="D")

        paths, report = uncertainty.replay_paths(forecast_wide.fillna(0.0), self.error_library["hotel arrivals"])
        thin = report[report["back-test dates"] < 2]
        if len(thin) > 0:
            print(f"ranges for days ahead {', '.join(thin['days ahead'])} come from fewer than 2 back-test dates "
                  f"(mode={self.error_library['mode']!r}): too narrow there")
        groups = performance_evaluation.hotel_groups(forecast_wide.columns, unit)
        table = uncertainty.summarise(paths, forecast_wide.fillna(0.0), dates, groups, period,
                                      performance_evaluation.RANGE_COVERAGE)
        if calibrated:
            factor = self.error_library["widen factors"][f"{unit} x {period}"]
            table = uncertainty.widen(table, factor)
        return table

    # -----------------------------------------------------------------
    # Evaluation
    # -----------------------------------------------------------------

    def eval(self, performance=True, utility=False, mode="quick", dates=None, force=False):
        """
        performance: back-test every model at past forecast dates -> DataFrames (Simulator/evaluation/performance.py)
        mode:        "quick" = 3 dates (development), "full" = every quarter Jan 2024 - Jul 2025 (7 dates, for reporting)
        dates:       your own list of forecast dates instead (overrides mode)
                     ~3 minutes per new date the first time (training), then cached
        utility:     decision-support evaluations - not built yet
        """
        results = {}
        if performance:
            results["performance"] = performance_evaluation.run(self, mode=mode, dates=dates, force=force)
        if utility:
            raise NotImplementedError("the utility evaluation is not built yet")
        return results

    def __repr__(self):
        fitted = self.fitted_date.date() if self.fitted_date is not None else "not fitted"
        return (f"Forecaster(forecast_date={self.forecast_date.date()}, train_horizon={self.train_horizon}, "
                f"history_length={self.history_length}, fitted={fitted})")
