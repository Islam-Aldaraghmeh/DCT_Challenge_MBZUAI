import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { PlanOption, PlanResponse, RouteInfo } from "../../api/types";
import { n0 } from "../../lib/format";
import { useScenario } from "../../state/ScenarioContext";
import { changeRow, type FlightRow } from "../../state/scenario";
import { useRoutes } from "../flights/useRoutes";
import { SEASONS } from "./seasons";

/** The plan gives seats per country; the simulator edits routes. The country's biggest scheduled route takes the
 *  seats (charter / private flights are not a route to grow). */
function biggestRoute(country: string, routes: RouteInfo[]): RouteInfo | null {
  const candidates = routes.filter((route) => route.country === country && route.airline !== "Private");
  if (candidates.length === 0) return null;
  return candidates.reduce((best, route) => (route.seats_per_day > best.seats_per_day ? route : best));
}

/** "Best plan within limits": a target of extra hotel guests, a season and two limits (seats a day in total, seats a
 *  day per market) in one sentence; the backend's goal-seek returns the seats to add market by market, the guests
 *  they bring and the chance the plan reaches the target. The plan updates as the sentence changes. */
export function BestPlan({ onBack, onSimulator }: { onBack: () => void; onSimulator: () => void }) {
  const { dispatch } = useScenario();
  const routes = useRoutes();
  const [target, setTarget] = useState(2000);
  const [season, setSeason] = useState("Sep–Nov 2025");
  const [budget, setBudget] = useState<number | "">(500);
  const [cap, setCap] = useState<number | "">(200);
  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!(target > 0)) return;
    const [start, end] = SEASONS[season];
    const timer = window.setTimeout(() => {           // wait for typing to pause, then ask
      setBusy(true);
      api.plan({ target_guests: target, start, end, seat_budget: budget === "" ? null : budget, cap_per_market: cap === "" ? null : cap })
        .then((result) => { setPlan(result); setError(null); })
        .catch((e) => setError(e instanceof Error ? e.message : String(e)))
        .finally(() => setBusy(false));
    }, 350);
    return () => window.clearTimeout(timer);
  }, [target, season, budget, cap]);

  // a plan as a scenario: one edit per country on its biggest route, +seats a day over the season; the planner runs it
  const simulate = (option: PlanOption) => {
    const [start, end] = SEASONS[season];
    const rows: FlightRow[] = [];
    for (const step of option.steps) {
      const route = biggestRoute(step.country, routes);
      if (!route) continue;
      rows.push({ ...changeRow("edit_route", route, { start, end }), seatsChange: step.seats_per_day });
    }
    dispatch({ type: "load", rows, overrides: {}, label: `Plan ${option.rank}: ${option.steps.map((step) => `${step.country} +${n0(step.seats_per_day)}`).join(", ")}` });
    onSimulator();
  };

  const number = (value: number | "", set: (value: number | "") => void, label: string) => (
    <input className="qnum" type="number" min={0} step={50} value={value} aria-label={label}
      onChange={(e) => set(e.target.value === "" ? "" : Math.max(0, Number(e.target.value)))} />
  );
  const most = Math.max(1, ...(plan?.steps.map((step) => step.guests_so_far) ?? []), plan?.target_guests ?? 0);   // the progress bar's full width
  const biggest = Math.max(1, ...(plan?.steps.map((step) => step.guests) ?? []));                                     // the longest row bar
  // "30.4 guests per 100 seats (measured), rank 1" (the backend's reason) → "30.4 hotel guests per 100 seats"
  const perSeat = (reason: string) => {
    const match = reason.match(/([\d.]+) guests per 100 seats/);
    return match ? `${match[1]} hotel guests per 100 seats` : reason;
  };

  return (
    <div className="page">
      <button className="back" onClick={onBack}>← All optimizations</button>
      <div className="q">
        Reach {number(target, (v) => setTarget(v === "" ? 0 : v), "Target extra hotel guests")} extra hotel guests in
        <select value={season} onChange={(e) => setSeason(e.target.value)}>{Object.keys(SEASONS).map((s) => <option key={s}>{s}</option>)}</select>
        with at most {number(budget, setBudget, "Seats a day in total")} added seats a day, {number(cap, setCap, "Seats a day per market")} per market
      </div>
      <p className="how">Leave a limit empty for no limit.</p>

      <div className="out">
        {error && <p className="error">{error}</p>}
        {!plan && !error && <p className="muted">{busy ? "Finding the plan…" : "Set a target above 0."}</p>}
        {plan && (
          <>
            <div className="plan-head">
              <div className={`plan-chance${plan.chance_pct >= 50 ? " good" : " bad"}`}>
                <b>{Math.round(plan.chance_pct)}%</b><span>chance of reaching {n0(plan.target_guests)}</span>
              </div>
              <p className="ans">
                {plan.reached
                  ? <>Add <b>{n0(plan.total_seats_per_day)} seats a day</b> from {plan.steps.length} {plan.steps.length === 1 ? "country" : "countries"} for about <b>{n0(plan.total_guests)}</b> extra hotel guests</>
                  : <>The limits stop at <b>{n0(plan.total_seats_per_day)} seats a day</b>: about <b>{n0(plan.total_guests)}</b> of the {n0(plan.target_guests)} guests. Raise a limit to reach the target</>}
                <span className="range"> (80% range {n0(plan.low)} to {n0(plan.high)}).</span>
              </p>
            </div>

            {/* one bar for the whole plan: each country's guests side by side, the target as a line */}
            <div className="plan-progress">
              <div className="plan-progress-head"><b>{n0(plan.total_guests)}</b> of your target of <b>{n0(plan.target_guests)}</b> extra hotel guests</div>
              <div className="plan-track">
                {plan.steps.map((step, index) => (
                  <i key={step.country} className={`seg seg-${index % 4}`} style={{ left: `${(100 * (step.guests_so_far - step.guests)) / most}%`, width: `${(100 * step.guests) / most}%` }}
                    title={`${step.country}: +${n0(step.guests)}`}>{(100 * step.guests) / most > 12 ? step.country : ""}</i>
                ))}
                <u style={{ left: `${(100 * plan.target_guests) / most}%` }}><em>target</em></u>
              </div>
            </div>

            <div className="plan-steps">
              <div className="plan-row plan-col-head"><span>#</span><span>Country</span><span>Seats to add</span><span /><span>Guests it brings</span></div>
              {plan.steps.map((step, index) => (
                <div key={step.country} className="plan-row">
                  <span className={`n dot seg-${index % 4}`}>{index + 1}</span>
                  <span className="plan-market"><b>{step.country}</b><small>{perSeat(step.reason)}</small></span>
                  <span className="plan-seats">+{n0(step.seats_per_day)}<small>a day</small></span>
                  <span className="plan-bar"><i className={`seg seg-${index % 4}`} style={{ width: `${(100 * step.guests) / biggest}%` }} /></span>
                  <span className="plan-guests">+{n0(step.guests)}</span>
                </div>
              ))}
              {plan.steps.length === 0 && <p className="muted">No country can take seats within these limits.</p>}
            </div>

            {/* the five plans most likely to reach the target within the limits: chance, seats, guests, and the split */}
            {plan.plans.length > 0 && (
              <div className="plan-options">
                <h3>Top 5 plans by chance of reaching {n0(plan.target_guests)}</h3>
                <div className="plan-option plan-option-head"><span>#</span><span>Chance</span><span>Seats a day</span><span>Guests</span><span>Split</span><span /></div>
                {plan.plans.map((option) => (
                  <div key={option.rank} className="plan-option">
                    <span className="n">{option.rank}</span>
                    <b className={option.chance_pct >= 50 ? "good" : "bad"}>{Math.round(option.chance_pct)}%</b>
                    <b>{n0(option.total_seats_per_day)}</b>
                    <span><b>{n0(option.total_guests)}</b> <small>{n0(option.low)} to {n0(option.high)}</small></span>
                    <span className="plan-split">{option.steps.map((step) => <em key={step.country}><b>{step.country}</b> +{n0(step.seats_per_day)}</em>)}</span>
                    <button className="btn btn-outline" onClick={() => simulate(option)} title="Put this plan in the simulator as route edits">Simulate</button>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
