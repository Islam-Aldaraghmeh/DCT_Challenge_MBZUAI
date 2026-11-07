"""
Backend - the contract: every request and response of the API as a Pydantic model. The UI's TypeScript types
(UI/src/api/types.ts) mirror this file field for field, so this is the one place a field is defined.
Words follow the screen: normal / low / high (an 80% range), "normal ups and downs" (noise), provenance tags.
"""
from typing import Literal, Optional

from pydantic import BaseModel

Provenance = Literal["measured", "modelled", "assumed", "planner", "not estimated"]
Period = Literal["day", "week", "month"]
Breakdown = Literal["all", "nationality", "region"]


# ---------------------------------------------------------------------
# Scenario
# ---------------------------------------------------------------------

class Edit(BaseModel):
    """One schedule edit (Simulator/schedule.py). Dates are YYYY-MM-DD; weekdays Monday = 0, None = every day."""
    type: Literal["add_seats", "edit_route", "new_route", "remove"]
    route: Optional[str] = None                 # add_seats / edit_route / remove
    country: Optional[str] = None               # new_route
    city: Optional[str] = None
    airline: Optional[str] = None
    seats: Optional[float] = None               # seats per flying day (add_seats: added; edit_route / new_route: total)
    seats_change: Optional[float] = None        # edit_route only: +/- seats per flying day instead of a total
    weekdays: Optional[list[int]] = None
    start: str
    end: str
    business_seats: float = 0
    first_seats: float = 0


class RouteOverride(BaseModel):
    """The planner's settings for one route. Rates are fractions 0-1 and replace the model's.
    others: what to do with the other nationalities on the route's flights, which the data cannot measure:
      "none"    not counted (the default: own nationality only)
      "region"  counted at the region's median conversion rate, spread by the country's resident mix (assumed)
      "rate"    counted at the planner's other_rate per non-own passenger (planner)"""
    load_factor: Optional[float] = None         # seats filled
    p2p_share: Optional[float] = None           # share staying in Abu Dhabi
    others: Literal["none", "region", "rate"] = "none"
    other_rate: Optional[float] = None


class ScenarioRequest(BaseModel):
    edits: list[Edit]
    route_overrides: dict[str, RouteOverride] = {}


class Point(BaseModel):
    start: str                                  # first day of the period (the first point is the forecast date)
    label: str                                  # "1 Aug" / "W36" / "Aug 2025"
    normal: float                               # extra hotel guests in the period
    low: float                                  # 80% range
    high: float
    noise: float                                # normal ups and downs of the group's markets in that period (half-width)


class Series(BaseModel):
    label: str                                  # "all" / nationality / region
    normal: float                               # the window's total
    low: float
    high: float
    points: list[Point]


class View(BaseModel):
    period: Period
    breakdown: Breakdown
    series: list[Series]


class RouteTotal(BaseModel):
    route: str
    label: str                                  # city, "(new route)" / "(switched off)" added
    normal: float
    low: float
    high: float


class ScenarioResponse(BaseModel):
    forecast_date: str
    window_start: str
    window_end: str
    years: list[int]                            # the years the window covers (chart title)
    normal: float                               # extra hotel guests over the window
    low: float
    high: float
    coverage: float                             # 0.8: the ranges hold the outcome 80% of the time on back-tests
    verdict: Literal["visible", "within noise", "can't tell yet"]
    visible_from: Optional[str] = None          # first week (YYYY-MM-DD) from which the extra beats the noise
    views: list[View]                           # period x breakdown, affected markets only
    by_route: list[RouteTotal]
    affected_nationalities: list[str]
    others_not_tracked: float                   # other-nationality guests of nationalities the hotel data does not list
    provenance: dict[str, Provenance]
    range_method: str
    seconds: float
    hash: str


# ---------------------------------------------------------------------
# Routes, ranking, countries
# ---------------------------------------------------------------------

class RouteInfo(BaseModel):
    route: str
    country: str
    city: str
    airline: str
    region: Optional[str]
    market: bool                                # the country's nationality has measured hotel data
    days_per_week: float                        # flying days per week over the next 8 weeks
    seats_per_day: float                        # seats per flying day
    seats_filled: float                         # forecast load factor
    stay_share: float                           # forecast P2P share
    guests_per_100_seats: float
    rank: int


class MonthPoint(BaseModel):
    month: str                                  # YYYY-MM
    value: float


class RouteCard(BaseModel):
    route: str
    country: str
    city: str
    airline: str
    region: Optional[str]
    days_per_week: float
    seats_per_day: float
    seats_filled: float
    stay_share: float
    guests_per_100_seats: float
    rank: int
    of_routes: int
    passengers_by_month: list[MonthPoint]       # actual P2P passengers, last 21 months
    guests_by_month: list[MonthPoint]           # actual passengers x measured conversion, last 12 months
    trend_pct: Optional[float]                  # last 12 months vs the 12 before, passengers
    provenance: dict[str, Provenance]


class RankRow(BaseModel):
    country: str
    nationality: str
    region: Optional[str]
    seats: float
    p2p: float
    guests: float
    guests_per_100_seats: float
    low_per_100: float                          # the conversion rate's 80% range
    high_per_100: float
    source: str                                 # "measured" or "region median"


class CountryInfo(BaseModel):
    country: str
    region: Optional[str]
    market: bool
    cities: list[str]
    airlines: list[str]


class DatesResponse(BaseModel):
    default: str
    available: list[str]


class HealthResponse(BaseModel):
    status: str
    forecast_date: str
    window_start: str
    window_end: str
    routes: int
    startup_seconds: float


# ---------------------------------------------------------------------
# Trust, reveal, why, precedents, plan, money, report
# ---------------------------------------------------------------------

class TrustRow(BaseModel):
    model: str                                  # "flights" / "hotel arrivals (international)" / "guests"
    level: str                                  # "route x week", "nationality x month", ...
    wmape_mean: float                           # % of the total missed, mean over back-test dates
    wmape_worst: float
    bias_pct: float                             # + = over-forecast
    baseline: Optional[str]                     # the best simple forecast it is compared with
    baseline_wmape: Optional[float]
    skill_pct: Optional[float]                  # how much better than the baseline (100 = perfect)
    dates: int
    raw_range_inside_pct: Optional[float] = None  # hotel arrivals only: how often the raw 80% range held the actual
    widen_factor: Optional[float] = None          # ... and the widening that makes it 80% on held-out back-tests


class TrustResponse(BaseModel):
    rows: list[TrustRow]
    back_test_dates: list[str]
    not_scored_yet: list[str]


class RevealPoint(BaseModel):
    start: str
    label: str
    forecast: float
    low: float
    high: float
    actual: Optional[float]                     # None where nothing is published yet


class RevealResponse(BaseModel):
    group: str                                  # "all international" or a nationality
    period: Period
    points: list[RevealPoint]
    forecast_total: float
    actual_total: float
    inside_pct: Optional[float]                 # share of periods whose actual fell inside the range
    error_pct: Optional[float]                  # total miss as a share of the actual total


class WhyFactor(BaseModel):
    factor: str                                 # "seats filled" / "stay in Abu Dhabi" / "conversion rate" / "season"
    route_value: float
    versus_value: float
    effect_pct: float                           # how much of the gap this factor explains (log share)
    flips: bool                                 # would the ranking flip if this factor took the other route's value


class WhyResponse(BaseModel):
    route: str
    versus: str
    guests_per_100_seats: float
    versus_guests_per_100_seats: float
    sentence: str
    factors: list[WhyFactor]
    provenance: dict[str, Provenance]


class Precedent(BaseModel):
    country: str
    nationality: str
    date: str
    kind: str                                   # launch / exit / swap
    routes: int
    passengers_per_day: float                   # the country's net P2P change per day, 8 weeks after vs before
    arrivals_per_day: float                     # the own nationality's hotel arrivals change per day
    standard_error: float
    agrees: bool                                # the arrivals moved the same way as the passengers, beyond 1 se


class PrecedentsResponse(BaseModel):
    edit_label: str
    precedents: list[Precedent]
    pooled_rate_per_100: float                  # all 107 events: arrivals per 100 passengers (low, central, high)
    pooled_low: float
    pooled_high: float
    note: str


class PlanRequest(BaseModel):
    target_guests: float
    start: str
    end: str
    seat_budget: Optional[float] = None         # total added seats per day across markets
    cap_per_market: Optional[float] = None      # added seats per day on one market
    step_seats: float = 50                      # seats per day added per step


class PlanStep(BaseModel):
    country: str
    seats_per_day: float
    guests: float
    guests_so_far: float
    reason: str


class PlanResponse(BaseModel):
    target_guests: float
    reached: bool
    chance_pct: float                           # share of conversion-rate draws in which the plan reaches the target
    total_seats_per_day: float
    total_guests: float
    low: float
    high: float
    steps: list[PlanStep]
    note: str


class MoneyRequest(BaseModel):
    guests: float
    nights_per_guest: float
    guests_per_room: float = 1.8
    rate_per_night: float
    cost: float = 0                             # the planner's cost of the scenario (e.g. seat subsidy)


class MoneyResponse(BaseModel):
    guest_nights: float
    room_nights: float
    revenue: float
    cost_per_room_night: Optional[float]
    provenance: dict[str, Provenance]


class ReportResponse(BaseModel):
    markdown: str
