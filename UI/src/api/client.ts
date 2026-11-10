/** Every call to the backend, one function each. Relative URLs: Vite proxies /api to :8000. */
import type { AverageStayResponse, ChainResponse, CountryInfo, DecisionMetricsResponse, Edit, EvalsResponse, EvidenceResponse, GuestNightsResponse, HealthResponse, MoneyRequest, MoneyResponse, Period, PlanRequest, PlanResponse, PrecedentsResponse, RankRow, RevealResponse, TrustResponse, ReportResponse, RouteCard, RouteInfo, ScenarioRequest, ScenarioResponse, WhyResponse } from "./types";

async function get<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(await errorText(response));
  return response.json();
}

async function post<T>(url: string, body: unknown): Promise<T> {
  const response = await fetch(url, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  if (!response.ok) throw new Error(await errorText(response));
  return response.json();
}

async function errorText(response: Response) {
  try {
    const data = await response.json();
    return typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
  } catch {
    return `${response.status} ${response.statusText}`;
  }
}

export const api = {
  health: () => get<HealthResponse>("/api/health"),
  routes: () => get<RouteInfo[]>("/api/routes"),
  countries: (all = false) => get<CountryInfo[]>(all ? "/api/countries?all=true" : "/api/countries"),
  routeCard: (route: string) => get<RouteCard>(`/api/route?route=${encodeURIComponent(route)}`),
  rank: (start?: string, end?: string) => {
    const query = new URLSearchParams();
    if (start) query.set("start", start);
    if (end) query.set("end", end);
    return get<RankRow[]>(`/api/rank?${query}`);
  },
  why: (route: string, versus?: string) => {
    const query = new URLSearchParams({ route });
    if (versus) query.set("versus", versus);
    return get<WhyResponse>(`/api/why?${query}`);
  },
  scenario: (request: ScenarioRequest) => post<ScenarioResponse>("/api/scenario", request),
  chain: (request: ScenarioRequest) => post<ChainResponse>("/api/chain", request),
  report: (request: ScenarioRequest) => post<ReportResponse>("/api/report", request),
  evidence: (request: ScenarioRequest) => post<EvidenceResponse>("/api/evidence", request),
  guestNights: (request: ScenarioRequest) => post<GuestNightsResponse>("/api/guest_nights", request),
  averageStay: () => get<AverageStayResponse>("/api/average_stay"),
  plan: (request: PlanRequest) => post<PlanResponse>("/api/plan", request),
  precedents: (edit: Edit) => post<PrecedentsResponse>("/api/precedents", edit),
  money: (request: MoneyRequest) => post<MoneyResponse>("/api/money", request),
  trust: () => get<TrustResponse>("/api/trust"),
  decisionMetrics: () => get<DecisionMetricsResponse>("/api/decision_metrics"),
  evals: () => get<EvalsResponse>("/api/evals"),
  reveal: (group = "all", period: Period = "week") => get<RevealResponse>(`/api/reveal?${new URLSearchParams({ group, period })}`),
};
