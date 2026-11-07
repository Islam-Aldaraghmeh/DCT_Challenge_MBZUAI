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
