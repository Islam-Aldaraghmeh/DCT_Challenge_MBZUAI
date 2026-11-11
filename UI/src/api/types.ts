/** The contract, mirroring Backend/schemas.py field for field. Kept in step by hand. */
export type Provenance = "measured" | "modelled" | "assumed" | "planner" | "not estimated";
export type EditType = "add_seats" | "edit_route" | "new_route" | "remove";
export type Period = "day" | "week" | "month";
export type Breakdown = "all" | "nationality" | "region";
export type Others = "none" | "region" | "rate";

export interface Edit {
  type: EditType;
  route?: string;
  country?: string;
  city?: string;
  airline?: string;
  seats?: number;
  seats_change?: number;
  weekdays?: number[] | null;
  start: string;
  end: string;
  business_seats?: number;
  first_seats?: number;
  label?: string | null;             // shown for the route in by_route (the first label given wins)
}

/** Rates are fractions 0-1; they apply to the days of the route's edits unless start / end say otherwise.
 *  conversion_rate: own check-ins per passenger (replaces the measured k). others_mix: share of each hotel
 *  nationality among non-own passengers (default: the country's UN resident mix). */
export interface RouteOverride {
  load_factor?: number; p2p_share?: number; conversion_rate?: number;
  others?: Others; other_rate?: number; others_mix?: Record<string, number>;
  start?: string; end?: string;
}

export interface ScenarioRequest {
  edits: Edit[];
  route_overrides: Record<string, RouteOverride>;
  added_seat_fill?: number;          // default 0.93 (measured); provenance says "planner" when changed
  new_route_factor?: number;         // default 0.87 (measured)
}

export interface Point { start: string; label: string; normal: number; low: number; high: number; noise: number }
export interface Series { label: string; normal: number; low: number; high: number; points: Point[] }
export interface View { period: Period; breakdown: Breakdown; series: Series[] }
export interface RouteTotal { route: string; label: string; normal: number; low: number | null; high: number | null }

export interface ScenarioResponse {
  forecast_date: string; window_start: string; window_end: string; years: number[];
  normal: number; low: number; high: number; coverage: number;
  verdict: "visible" | "within noise" | "can't tell yet";
  visible_from: string | null;
  views: View[];
  by_route: RouteTotal[];
  affected_nationalities: string[];
  warnings: string[];
  confidence: string;                // one sentence: how far off to expect the real number, and why                // e.g. a seat change beyond what the fill rule was measured on
  others_not_tracked: number;
  provenance: Record<string, Provenance>;
  range_method: string;
  seconds: number;
  hash: string;
}

/** /api/routes?start&end: guests per 100 seats over the range; null (with a note) for a route with no flights in it. */
export interface RouteInfo {
  route: string; country: string; city: string; airline: string; region: string | null; market: boolean;
  days_per_week: number; seats_per_day: number; seats_filled: number; stay_share: number;
  guests_per_100_seats: number | null; rank: number | null; note?: string | null;
}
export interface SchedulePoint { date: string; seats: number; p2p: number }
export interface RouteSchedule { route: string; days: SchedulePoint[] }          // flying days only, forecast window
export interface CountryLookup { country: string; nationality: string; region: string | null; market: boolean; has_flights: boolean }
export interface MonthPoint { month: string; value: number }
export interface RouteHistoryMonth { month: string; seats_per_day: number; seats_filled: number; stay_share: number | null; passengers: number }
export interface RouteSeason { best_month: string | null; worst_month: string | null; factor: number | null }
export interface RouteRecord { forecasts: number; error_pct: number | null; bias_pct: number | null; lean: string | null }
export interface RouteCard {
  route: string; country: string; city: string; airline: string; region: string | null;
  days_per_week: number; seats_per_day: number; seats_filled: number; stay_share: number; guests_per_100_seats: number;
  rank: number; of_routes: number;
  conversion: number | null; conversion_source: string;          // measured / assumed / not estimated
  seats_filled_now: number | null; stay_share_now: number | null; // last 3 months of history
  season: RouteSeason; record: RouteRecord;
  verdicts: Record<string, string>;                              // schedule, seats_filled, stay_share, conversion, guests_per_100_seats, season, record
  history: RouteHistoryMonth[];
  passengers_by_month: MonthPoint[]; guests_by_month: MonthPoint[]; trend_pct: number | null;
  provenance: Record<string, Provenance>;
}
export interface RankRow {
  country: string; nationality: string; region: string | null; seats: number; p2p: number; guests: number;
  guests_per_100_seats: number; low_per_100: number; high_per_100: number; source: string;
}
export interface CountryInfo { country: string; region: string | null; market: boolean; has_flights?: boolean; cities: string[]; airlines: string[] }   // /api/countries?all=true adds every world-table country (has_flights false)
export interface HealthResponse { status: string; forecast_date: string; window_start: string; window_end: string; routes: number; startup_seconds: number }

export interface WhyFactor {
  factor: string; route_value: number; versus_value: number;
  share_pct: number;                 // share of the total pull, 0-100 (the shares add to 100)
  direction: "for" | "against";      // towards the route being better, or the other way
  effect_pct: number;                // raw log share of the gap (can exceed 100 when factors offset)
  flips: boolean;
}
export interface WhyResponse {
  route: string; versus: string; guests_per_100_seats: number; versus_guests_per_100_seats: number;
  sentence: string; factors: WhyFactor[]; provenance: Record<string, Provenance>;
}
export interface ReportResponse { markdown: string }

/** Guest nights (Backend/schemas.py GuestNightsResponse): same body as the scenario; views like the scenario's, noise = 0. */
export interface StayRow { nationality: string; nights_per_guest: number; source: Provenance }
export interface GuestNightsResponse {
  forecast_date: string; window_start: string; window_end: string;
  normal: number; low: number; high: number; extra_guests: number;
  views: View[]; average_stay: StayRow[]; not_rolled: string[]; method: string; seconds: number;
  // the stay chain (Hotel nights tab): stay rate -> nights per guest -> guest nights
  stay_rate: number | null; stay_rate_low: number | null; stay_rate_high: number | null; stay_months: StayMonth[];
  nights_per_guest: number | null; stay_source: Provenance;
  extra_guests_low: number; extra_guests_high: number; chain_nights: number | null; chain_low: number | null; chain_high: number | null;
}
export interface StayMonth { month: string; stay_rate: number }
export interface AverageStayRow { nationality: string; month: number; nights_per_guest: number; arrivals_per_day: number }
export interface AverageStayResponse { end: string; years: number; rows: AverageStayRow[] }

/** Evals page (Backend/schemas.py EvalsResponse): the challenge's questions and how each is tested, technical and practical accuracy. */
export interface ExampleChart { points: Record<string, string | number>[]; series: string[] }
export interface Example { title: string; date: string; sentence: string; chart: ExampleChart; table?: EvidenceTable | null; note: string }
export interface QuestionEval {
  question: string; status: "tested" | "partly" | "not yet"; how: string;
  numbers: { label: string; value: string; source?: Provenance | null }[];
  example?: Example | null;
}
export interface CoverageRow { level: string; raw_inside_pct: number; widen_factor: number }
export interface LeadRow { model: string; growth_per_30_days: number; short_lead: number; long_lead: number }
export interface StressNumber { value: string; label: string }
export interface StressPair { ours: StressNumber; baseline: StressNumber }
export interface StressCard { key: string; question: string; pairs: StressPair[]; example?: Example | null }
export interface EvalsResponse {
  back_test_dates: string[]; questions: QuestionEval[]; stress: StressCard[]; technical: TrustRow[]; coverage: CoverageRow[]; lead_effect: LeadRow[];
  practical: Headline[]; rules: string;
}

/** Practical accuracy on held-out back-tests: would the decision have been right (Backend/schemas.py DecisionMetricsResponse). */
export interface Headline { title: string; value: string; sentence: string }
export interface GapRow { gap: string; pairs: number; hit_pct: number }
export interface PickBetter { pairs: number; hit_pct: number; by_gap: GapRow[] }
export interface ConfidenceRow { stated: string; pairs: number; observed_pct: number }
export interface DecisionMetricsResponse {
  dates: string[]; headlines: Headline[];
  pick_better_routes: PickBetter; pick_better_markets: PickBetter;
  confidence: { pairs: number; buckets: ConfidenceRow[]; at_least_80_pairs: number; at_least_80_observed_pct: number | null };
  top_markets_of: number; top_markets_mean_in_top: number; top_markets_per_date: { date: string; value: number }[];
  cost_of_a_pick_mean_pct_of_best: number; cost_of_a_pick_worst_pct_of_best: number;
  good_enough_markets: Record<string, number>; good_enough_hotel: Record<string, number>;
  rules: string;
}

/** Evidence: the steps behind a scenario's number, per affected market (Backend/schemas.py EvidenceResponse). */
export interface EvidenceItem { label: string; value: string; source?: Provenance | null }
export interface EvidenceBar { label: string; value: number; note?: string | null }
export interface EvidenceTable { columns: string[]; rows: string[][] }
export type EvidenceKind = "chain" | "reasons" | "record" | "doubt" | "triggers" | "precedents" | "shows" | "decision" | "parts" | "reveal";
export interface EvidenceStep { kind: EvidenceKind; title: string; text: string; items?: EvidenceItem[]; bars?: EvidenceBar[]; table?: EvidenceTable | null }
export interface MarketEvidence { nationality: string; region: string | null; routes: string[]; normal: number; low: number; high: number; steps: EvidenceStep[] }
export interface EvidenceResponse {
  forecast_date: string; normal: number; low: number; high: number; verdict: "visible" | "within noise" | "can't tell yet";
  scenario: EvidenceStep[]; markets: MarketEvidence[]; seconds: number;
}

/** Goal-seek: a seat plan, market by market, until a target of extra hotel guests is reached (Backend/schemas.py PlanRequest / PlanResponse). */
export interface PlanRequest {
  target_guests: number; start: string; end: string;
  seat_budget?: number | null;      // total added seats per day across markets
  cap_per_market?: number | null;   // added seats per day on one market
  step_seats?: number;              // seats per day added per step (backend default 50)
}
export interface PlanStep { country: string; seats_per_day: number; guests: number; guests_so_far: number; reason: string }
export interface PlanOption { rank: number; chance_pct: number; total_seats_per_day: number; total_guests: number; low: number; high: number; reached: boolean; steps: PlanStep[] }
export interface PlanResponse {
  target_guests: number; reached: boolean; chance_pct: number; total_seats_per_day: number; total_guests: number;
  low: number; high: number; steps: PlanStep[]; plans: PlanOption[]; search_step_seats: number; note: string;
}

/** Trust, reveal, precedents and money (Backend/schemas.py TrustResponse, RevealResponse, PrecedentsResponse, MoneyRequest / MoneyResponse). */
export interface TrustRow {
  model: string; level: string; wmape_mean: number; wmape_worst: number; bias_pct: number;
  baseline: string | null; baseline_wmape: number | null; skill_pct: number | null; dates: number;
  raw_range_inside_pct?: number | null; widen_factor?: number | null;
}
export interface TrustResponse { rows: TrustRow[]; back_test_dates: string[]; not_scored_yet: string[] }
export interface RevealPoint { start: string; label: string; forecast: number; low: number; high: number; actual: number | null }
export interface RevealResponse {
  group: string; period: Period; points: RevealPoint[]; forecast_total: number; actual_total: number;
  inside_pct: number | null; error_pct: number | null;
}
export interface Precedent {
  country: string; nationality: string; date: string; kind: string; routes: number;
  passengers_per_day: number; arrivals_per_day: number; standard_error: number; agrees: boolean;
}
export interface PrecedentsResponse {
  edit_label: string; precedents: Precedent[]; pooled_rate_per_100: number; pooled_low: number; pooled_high: number; note: string;
}
export interface MoneyRequest { guests: number; nights_per_guest: number; guests_per_room?: number; rate_per_night: number; cost?: number }
export interface MoneyResponse { guest_nights: number; room_nights: number; revenue: number; cost_per_room_night: number | null; provenance: Record<string, Provenance> }

/* /api/chain: how the scenario's number was built, step by step, monthly, for each changed route (Evidence tab) */
export type ChainSource = "planner" | "modelled" | "measured" | "assumed";
export interface ChainMonth { month: string; value: number; low?: number | null; high?: number | null; note?: string | null }
export interface ChainDriver { name: string; text: string; effect: number; points: number; effect_text: string }
export interface ChainStep { key: string; title: string; unit: string; source: ChainSource; months: ChainMonth[]; uncertainty: string; drivers: ChainDriver[]; drivers_note?: string | null }
export interface RouteChain { route: string; label: string; country: string; nationality: string; months: string[]; steps: ChainStep[] }
export interface ChainResponse { forecast_date: string; normal: number; low: number; high: number; legend: Record<string, string>; routes: RouteChain[] }
