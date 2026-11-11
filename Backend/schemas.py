"""
Backend - the contract: every request and response of the API as a Pydantic model. The UI's TypeScript types
(UI/src/api/types.ts) mirror this file field for field, so this is the one place a field is defined.
Words follow the screen: normal / low / high (an 80% range), "normal ups and downs" (noise), provenance tags.
"""
from typing import Any, Literal, Optional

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
    label: Optional[str] = None                 # shown for the route in by_route (the first label given wins)


class RouteOverride(BaseModel):
    """The planner's settings for one route. Rates are fractions 0-1 and replace the model's; they apply to the
    days of the route's edits unless start / end say otherwise.
    others: what to do with the other nationalities on the route's flights, which the data cannot measure:
      "none"    not counted (the default: own nationality only)
      "region"  counted at the region's median conversion rate, spread by the country's resident mix (assumed)
      "rate"    counted at the planner's other_rate per non-own passenger (planner)
    others_mix: with "region" or "rate", the share of each hotel nationality among the non-own passengers
    (default: the UN resident mix of the country). conversion_rate: own-nationality check-ins per passenger
    (replaces the measured k of the route's country)."""
    load_factor: Optional[float] = None         # seats filled
    p2p_share: Optional[float] = None           # share staying in Abu Dhabi
    conversion_rate: Optional[float] = None     # own check-ins per passenger, 0-1 (measured k otherwise)
    others: Literal["none", "region", "rate"] = "none"
    other_rate: Optional[float] = None
    others_mix: Optional[dict[str, float]] = None
    start: Optional[str] = None                 # YYYY-MM-DD; default: the span of the route's edits
    end: Optional[str] = None


class ScenarioRequest(BaseModel):
    edits: list[Edit]
    route_overrides: dict[str, RouteOverride] = {}
    added_seat_fill: float = 0.93               # P2P per added seat / the route's rate (measured; planner may change)
    new_route_factor: float = 0.87              # cold-start correction of a new route's forecast (measured; planner may change)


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
    low: float | None = None                    # None: the route's flight error could not be replayed (see warnings)
    high: float | None = None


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
    warnings: list[str] = []                    # e.g. a seat change beyond what the fill rule was measured on
    confidence: str = ""                        # one sentence: how far off to expect the real number, and why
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
    guests_per_100_seats: Optional[float]       # None when the route has no flights in the range (see note)
    rank: Optional[int]
    note: Optional[str] = None


class SchedulePoint(BaseModel):
    date: str
    seats: float
    p2p: float                                  # forecast passengers staying in Abu Dhabi


class RouteSchedule(BaseModel):
    route: str
    days: list[SchedulePoint]                   # flying days only, forecast window


class CountryLookup(BaseModel):
    country: str                                # the spelling the data uses (or a tidy one for a new country)
    nationality: str                            # the hotel series name
    region: Optional[str]
    market: bool                                # has hotel data
    has_flights: bool


class MonthPoint(BaseModel):
    month: str                                  # YYYY-MM
    value: float


class RouteHistoryMonth(BaseModel):
    month: str                                  # YYYY-MM
    seats_per_day: float
    seats_filled: float
    stay_share: Optional[float]
    passengers: float                           # P2P passengers that month


class RouteSeason(BaseModel):
    best_month: Optional[str]                   # "Dec"
    worst_month: Optional[str]
    factor: Optional[float]                     # best over worst, passengers per seat


class RouteRecord(BaseModel):
    forecasts: int                              # past forecasts that covered the route
    error_pct: Optional[float]                  # mean monthly error on this route
    bias_pct: Optional[float]
    lean: Optional[str]                         # "leaning high" / "leaning low" / "no lean"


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
    conversion: Optional[float]                 # check-ins per staying passenger, the route's own nationality
    conversion_source: str                      # measured / assumed / not estimated
    seats_filled_now: Optional[float]           # last 3 months of history (the verdict's number)
    stay_share_now: Optional[float]
    season: RouteSeason
    record: RouteRecord
    verdicts: dict[str, str]                    # schedule, seats_filled, stay_share, conversion, guests_per_100_seats, season, record
    history: list[RouteHistoryMonth]            # last 12 months, measured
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
    market: bool                                # has hotel data
    has_flights: bool = True                    # False for world-table countries listed with ?all=true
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
    factor: str                                 # "seats filled" / "stay in Abu Dhabi" / "conversion rate"
    route_value: float
    versus_value: float
    share_pct: float                            # this factor's share of the total pull, 0-100 (the shares add to 100)
    direction: Literal["for", "against"]        # pulls towards the route being better, or the other way
    effect_pct: float                           # raw log share of the gap (can exceed 100 when factors offset)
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


class PlanOption(BaseModel):
    rank: int
    chance_pct: float                           # share of conversion-rate draws in which the plan reaches the target
    total_seats_per_day: float
    total_guests: float                         # expected
    low: float
    high: float
    reached: bool                               # expected guests at or above the target
    steps: list[PlanStep]


class PlanResponse(BaseModel):
    target_guests: float
    reached: bool
    chance_pct: float                           # share of conversion-rate draws in which the plan reaches the target
    total_seats_per_day: float
    total_guests: float
    low: float
    high: float
    steps: list[PlanStep]                       # the greedy plan (best in expectation)
    plans: list[PlanOption]                     # the plans most likely to reach the target within the limits, best first
    search_step_seats: float                    # the seat step the plan search used (coarser than step_seats when the budget is large)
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


# ---------------------------------------------------------------------
# The conversion chain (Evidence tab): every number between seats and guests, monthly, with its source
# ---------------------------------------------------------------------

class ChainMonth(BaseModel):
    month: str                                  # YYYY-MM
    value: float
    low: Optional[float] = None                 # 80% range, modelled steps only
    high: Optional[float] = None
    note: Optional[str] = None                  # e.g. "13 flying days"


class ChainDriver(BaseModel):
    name: str                                   # short and specific: "Seats +35% vs last year", "Lately 83% full vs 42%"
    text: str                                   # what moved the forecast, in words, against the route a year earlier
    effect: float                               # staying passengers a month this group added (+) or removed (-) from the change
    points: float                               # the same in points of the rate (+ = pushed it up)
    effect_text: str                            # "+210 staying passengers a month"


class ChainStep(BaseModel):
    key: str                                    # seats, seats_filled, stay_share, fill, passengers, conversion, season, guests, others
    title: str
    unit: str
    source: Literal["planner", "modelled", "measured", "assumed"]
    months: list[ChainMonth]
    uncertainty: str                            # one sentence: what the doubt is and how big
    drivers: list[ChainDriver] = []             # top three, model steps only
    drivers_note: str | None = None             # model steps only: set when no driver is big enough to show


class RouteChain(BaseModel):
    route: str
    label: str
    country: str
    nationality: Optional[str]
    months: list[str]
    steps: list[ChainStep]


class ChainResponse(BaseModel):
    forecast_date: str
    normal: float                               # the scenario's total, for the header
    low: float
    high: float
    routes: list[RouteChain]
    legend: dict[str, str]                      # what each source word means
    seconds: float


# ---------------------------------------------------------------------
# Guest nights
# ---------------------------------------------------------------------

class StayRow(BaseModel):
    nationality: str
    nights_per_guest: float
    source: Provenance


class StayMonth(BaseModel):
    month: str                                  # "2025-09"
    stay_rate: float


class GuestNightsResponse(BaseModel):
    forecast_date: str
    window_start: str
    window_end: str
    normal: float                               # extra guest nights over the window (inside it)
    low: float
    high: float
    extra_guests: float                         # the scenario's extra arrivals, for reference
    views: list[View]                           # extra guests staying the night, per period x breakdown (noise = 0)
    average_stay: list[StayRow]
    not_rolled: list[str]                       # nationalities new to the hotel data: nights = arrivals x region's stay
    # the stay chain (the Hotel nights tab): stay rate -> nights per guest -> guest nights, all from the scenario roll
    stay_rate: Optional[float]                  # 1 - departure rate met by the extra guests, weighted by the extra house
    stay_rate_low: Optional[float]              # lowest and highest month of the scenario
    stay_rate_high: Optional[float]
    stay_months: list[StayMonth]
    nights_per_guest: Optional[float]           # 1 / (1 - stay rate)
    stay_source: Provenance                     # modelled (the departure model) / assumed (nationality not in the hotel data)
    extra_guests_low: float                     # the extra guests' 80% range
    extra_guests_high: float
    chain_nights: Optional[float]               # extra guests x nights per guest, with the guests' range
    chain_low: Optional[float]
    chain_high: Optional[float]
    method: str
    seconds: float


class AverageStayRow(BaseModel):
    nationality: str
    month: int                                  # calendar month 1-12
    nights_per_guest: float
    arrivals_per_day: float


class AverageStayResponse(BaseModel):
    end: str                                    # measured on data up to this date
    years: int
    rows: list[AverageStayRow]


# ---------------------------------------------------------------------
# Evals page: the challenge's questions and how each is tested; technical and practical accuracy side by side
# ---------------------------------------------------------------------

class ExampleChart(BaseModel):
    points: list[dict[str, Any]]                # {"label": ..., "<series>": number, ...}
    series: list[str]                           # the series names present in each point, in drawing order


class Example(BaseModel):
    title: str
    date: str                                   # the forecast date (or the month) the example was made at
    sentence: str                               # how the number was obtained, in words
    chart: ExampleChart
    table: Optional["EvidenceTable"] = None
    note: str                                   # how typical the case is (median over all cases, etc.)


class QuestionEval(BaseModel):
    question: str                               # as the challenge statement asks it
    status: Literal["tested", "partly", "not yet"]
    how: str                                    # one sentence
    numbers: list["EvidenceItem"]               # at most three numbers, with their source
    example: Optional[Example] = None           # a real case scored the same way (the "See example" button)


class CoverageRow(BaseModel):
    level: str
    raw_inside_pct: float
    widen_factor: float


class LeadRow(BaseModel):
    model: str
    growth_per_30_days: float                   # WMAPE points per 30 days of lead, season held fixed
    short_lead: float
    long_lead: float


class StressNumber(BaseModel):
    value: str                                  # "14.4%"
    label: str                                  # what it is, in a few words


class StressPair(BaseModel):
    ours: StressNumber
    baseline: StressNumber


class StressCard(BaseModel):
    """One of the four stress tests: the challenge's question, our number(s) and a simple baseline on the same back-tests."""
    key: str
    question: str
    pairs: list[StressPair]                     # one or two (the market card shows the pairwise pick and the top five)
    example: Optional[Example] = None


class EvalsResponse(BaseModel):
    back_test_dates: list[str]
    questions: list[QuestionEval]
    stress: list[StressCard]                    # the four cards the Evals page shows
    technical: list["TrustRow"]
    coverage: list[CoverageRow]
    lead_effect: list[LeadRow]
    practical: list["Headline"]
    rules: str


# ---------------------------------------------------------------------
# Practical accuracy: would the decision have been right (Backend/decision_metrics.py)
# ---------------------------------------------------------------------

class Headline(BaseModel):
    title: str                                  # "Pick the better of two routes"
    value: str                                  # "86%"
    sentence: str                               # one plain sentence a planner can repeat


class GapRow(BaseModel):
    gap: str                                    # "over 50%"
    pairs: int
    hit_pct: float


class PickBetter(BaseModel):
    pairs: int
    hit_pct: float
    by_gap: list[GapRow]


class ConfidenceRow(BaseModel):
    stated: str                                 # "80-90%"
    pairs: int
    observed_pct: float


class Confidence(BaseModel):
    pairs: int
    buckets: list[ConfidenceRow]
    at_least_80_pairs: int
    at_least_80_observed_pct: Optional[float]


class DatedCount(BaseModel):
    date: str
    value: float


class DecisionMetricsResponse(BaseModel):
    dates: list[str]
    headlines: list[Headline]
    pick_better_routes: PickBetter
    pick_better_markets: PickBetter
    confidence: Confidence
    top_markets_of: int
    top_markets_mean_in_top: float
    top_markets_per_date: list[DatedCount]
    cost_of_a_pick_mean_pct_of_best: float
    cost_of_a_pick_worst_pct_of_best: float
    good_enough_markets: dict[str, float]       # months, within_10_pct, within_20_pct
    good_enough_hotel: dict[str, float]
    rules: str                                  # the fixed rules, in words


# ---------------------------------------------------------------------
# Evidence: the steps behind a scenario's number, per affected market
# ---------------------------------------------------------------------

class EvidenceItem(BaseModel):
    label: str
    value: str                                  # already formatted for the screen
    source: Optional[Provenance] = None


class EvidenceBar(BaseModel):
    label: str
    value: float
    note: Optional[str] = None


class EvidenceTable(BaseModel):
    columns: list[str]
    rows: list[list[str]]


class EvidenceStep(BaseModel):
    kind: Literal["chain", "reasons", "record", "doubt", "triggers", "precedents", "shows", "decision", "parts", "reveal"]
    title: str
    text: str                                   # one or two sentences in words
    items: list[EvidenceItem] = []
    bars: list[EvidenceBar] = []
    table: Optional[EvidenceTable] = None


class MarketEvidence(BaseModel):
    nationality: str                            # hotel series, title case
    region: Optional[str]
    routes: list[str]                           # the changed routes feeding it
    normal: float
    low: float
    high: float
    steps: list[EvidenceStep]                   # chain, reasons, record, doubt, triggers, precedents


class EvidenceResponse(BaseModel):
    forecast_date: str
    normal: float
    low: float
    high: float
    verdict: Literal["visible", "within noise", "can't tell yet"]
    scenario: list[EvidenceStep]                # shows, decision, parts, reveal
    markets: list[MarketEvidence]
    seconds: float
