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
}

export interface RouteOverride { load_factor?: number; p2p_share?: number; others?: Others; other_rate?: number }

export interface ScenarioRequest {
  edits: Edit[];
  route_overrides: Record<string, RouteOverride>;
}

export interface Point { start: string; label: string; normal: number; low: number; high: number; noise: number }
export interface Series { label: string; normal: number; low: number; high: number; points: Point[] }
export interface View { period: Period; breakdown: Breakdown; series: Series[] }
export interface RouteTotal { route: string; label: string; normal: number; low: number; high: number }

export interface ScenarioResponse {
  forecast_date: string; window_start: string; window_end: string; years: number[];
  normal: number; low: number; high: number; coverage: number;
  verdict: "visible" | "within noise" | "can't tell yet";
  visible_from: string | null;
  views: View[];
  by_route: RouteTotal[];
  affected_nationalities: string[];
  others_not_tracked: number;
  provenance: Record<string, Provenance>;
  range_method: string;
  seconds: number;
  hash: string;
}

export interface RouteInfo {
  route: string; country: string; city: string; airline: string; region: string | null; market: boolean;
  days_per_week: number; seats_per_day: number; seats_filled: number; stay_share: number;
  guests_per_100_seats: number; rank: number;
}
export interface MonthPoint { month: string; value: number }
export interface RouteCard {
  route: string; country: string; city: string; airline: string; region: string | null;
  days_per_week: number; seats_per_day: number; seats_filled: number; stay_share: number;
  guests_per_100_seats: number; rank: number; of_routes: number;
  passengers_by_month: MonthPoint[]; guests_by_month: MonthPoint[]; trend_pct: number | null;
  provenance: Record<string, Provenance>;
}
export interface RankRow {
  country: string; nationality: string; region: string | null; seats: number; p2p: number; guests: number;
  guests_per_100_seats: number; low_per_100: number; high_per_100: number; source: string;
}
export interface CountryInfo { country: string; region: string | null; market: boolean; cities: string[]; airlines: string[] }
export interface HealthResponse { status: string; forecast_date: string; window_start: string; window_end: string; routes: number; startup_seconds: number }

export interface WhyFactor { factor: string; route_value: number; versus_value: number; effect_pct: number; flips: boolean }
export interface WhyResponse {
  route: string; versus: string; guests_per_100_seats: number; versus_guests_per_100_seats: number;
  sentence: string; factors: WhyFactor[]; provenance: Record<string, Provenance>;
}
export interface ReportResponse { markdown: string }

/** Goal-seek: a seat plan, market by market, until a target of extra hotel guests is reached (Backend/schemas.py PlanRequest / PlanResponse). */
export interface PlanRequest {
  target_guests: number; start: string; end: string;
  seat_budget?: number | null;      // total added seats per day across markets
  cap_per_market?: number | null;   // added seats per day on one market
  step_seats?: number;              // seats per day added per step (backend default 50)
}
export interface PlanStep { country: string; seats_per_day: number; guests: number; guests_so_far: number; reason: string }
export interface PlanResponse {
  target_guests: number; reached: boolean; chance_pct: number; total_seats_per_day: number; total_guests: number;
  low: number; high: number; steps: PlanStep[]; note: string;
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
export interface ChainMonth { month: string; value: number; low?: number; high?: number; note?: string }
export interface ChainDriver { text: string; effect: number; effect_text: string }
export interface ChainStep { key: string; title: string; unit: string; source: ChainSource; months: ChainMonth[]; uncertainty: string; drivers: ChainDriver[] }
export interface RouteChain { route: string; label: string; country: string; nationality: string; months: string[]; steps: ChainStep[] }
export interface ChainResponse { forecast_date: string; normal: number; low: number; high: number; legend: Record<string, string>; routes: RouteChain[] }
