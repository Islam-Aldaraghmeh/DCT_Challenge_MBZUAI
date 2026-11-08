import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type { Edit, RouteOverride, ScenarioResponse, WhyResponse } from "../../api/types";
import { useScenario } from "../../state/ScenarioContext";
import { pct, signed, n0 } from "../../lib/format";
import { addDays, periodText } from "../../lib/dates";
import { useRoutes } from "../flights/useRoutes";
import { RoutePicker } from "./RoutePicker";

interface Lever { key: string; name: string; what: string; result?: ScenarioResponse }
interface MonthResult { start: string; name: string; result: ScenarioResponse }

const NEEDS_BACKEND = "Need backend edit for this to work fully";

/** "What moves hotel guests most": for one route, each lever nudged by the same modest step and run as a real
 *  scenario over the whole window (the backend applies seats-filled and stay-share settings to the whole window, so
 *  every lever uses it): +10% seats, +5 points seats filled, +5 points staying in Abu Dhabi. Then season (the same
 *  extra seats in each month) and the factor-by-factor comparison with another route. The conversion rate and a
 *  ranking across all routes need the backend. */
export function WhatMoves({ onBack }: { onBack: () => void }) {
  const { state } = useScenario();
  const routes = useRoutes();
  const [routeName, setRouteName] = useState<string | null>(null);
  const [versusName, setVersusName] = useState<string | null>(null);
  const [levers, setLevers] = useState<Lever[]>([]);
  const [months, setMonths] = useState<MonthResult[]>([]);
  const [why, setWhy] = useState<WhyResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const runId = useRef(0);

  const route = routes.find((r) => r.route === routeName) ?? routes.find((r) => r.route === "Kuwait | Kuwait | Etihad Airways") ?? routes[0];
  const versus = routes.find((r) => r.route === versusName);
  const { start, end } = state.window;

  useEffect(() => {
    if (!route) return;
    const id = ++runId.current;
    setLevers([]); setMonths([]); setError(null); setBusy(true);
    const extra = Math.max(10, Math.round(route.seats_per_day * 0.1 / 10) * 10);
    const noChange: Edit = { type: "edit_route", route: route.route, seats_change: 0, weekdays: null, start, end };
    const fuller = Math.min(1, route.seats_filled + 0.05), stays = Math.min(1, route.stay_share + 0.05);
    const plan: { lever: Lever; edits: Edit[]; overrides: Record<string, RouteOverride> }[] = [
      { lever: { key: "seats", name: "More seats", what: `+10% seats: +${extra} a day on every day (now ${route.seats_per_day})` }, edits: [{ ...noChange, seats_change: extra }], overrides: {} },
      { lever: { key: "filled", name: "Fuller flights", what: `Seats filled +5 points: ${pct(route.seats_filled)} → ${pct(fuller)}` }, edits: [noChange], overrides: { [route.route]: { load_factor: fuller } } },
      { lever: { key: "stay", name: "More passengers staying", what: `Stay in Abu Dhabi +5 points: ${pct(route.stay_share)} → ${pct(stays)}` }, edits: [noChange], overrides: { [route.route]: { p2p_share: stays } } },
    ];
    const timer = window.setTimeout(async () => {
      try {
        const done: Lever[] = [];
        for (const step of plan) {
          const result = await api.scenario({ edits: step.edits, route_overrides: step.overrides });
          if (id !== runId.current) return;
          done.push({ ...step.lever, result });
          setLevers([...done]);
        }
        // season: the same +10% seats in each month on its own
        const found: MonthResult[] = [];
        for (let month = start; month <= end; month = nextMonth(month)) {
          const last = addDays(nextMonth(month), -1) < end ? addDays(nextMonth(month), -1) : end;
          const result = await api.scenario({ edits: [{ ...noChange, seats_change: extra, start: month, end: last }], route_overrides: {} });
          if (id !== runId.current) return;
          found.push({ start: month, name: periodText(month, "month"), result });
          setMonths([...found]);
        }
      } catch (e) {
        if (id === runId.current) setError(e instanceof Error ? e.message : String(e));
      }
      if (id === runId.current) setBusy(false);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [route?.route, start, end]);

  useEffect(() => {
    if (!route) return;
    api.why(route.route, versus?.route).then(setWhy).catch(() => setWhy(null));
  }, [route?.route, versus?.route]);

  const ranked = [...levers].sort((a, b) => (b.result?.normal ?? 0) - (a.result?.normal ?? 0));
  const most = Math.max(1, ...levers.map((l) => l.result?.high ?? 0));
  const best = !busy || levers.length === 3 ? ranked[0] : undefined;
  const byMonth = [...months].sort((a, b) => b.result.normal - a.result.normal);
  const monthMost = Math.max(1, ...months.map((m) => m.result.high));
  const versusLabel = why ? `${why.versus.split(" | ")[1]} · ${why.versus.split(" | ")[2]}` : "";

  return (
    <div className="page">
      <button className="back" onClick={onBack}>← All optimizations</button>
      <div className="q">What moves hotel guests most for <RoutePicker routes={routes} value={route} onPick={(r) => setRouteName(r.route)} />?</div>

      <div className="out">
        {error && <p className="error">{error}</p>}

        <section className="wm-section">
          <h3>Each lever, nudged a little <span className="muted">(whole window, {periodText(start, "month")} – {periodText(end, "month")})</span></h3>
          {best?.result && <p className="ans"><b>{best.name}</b> moves the most: about <b>{signed(best.result.normal)}</b> hotel guests ({best.what.toLowerCase()}).</p>}
          {busy && levers.length < 3 && <p className="muted">Trying lever {levers.length + 1} of 3…</p>}
          <div className="tf-list">
            {ranked.map((lever, index) => lever.result && (
              <div key={lever.key} className="tf-row wm-row">
                <span className={`n dot seg-${index % 4}`}>{index + 1}</span>
                <span className="tf-route"><b>{lever.name}</b><small>{lever.what}</small></span>
                <span className="tf-bar">
                  <s style={{ left: `${(100 * Math.max(0, lever.result.low)) / most}%`, width: `${(100 * (lever.result.high - Math.max(0, lever.result.low))) / most}%` }} />
                  <i className={`seg seg-${index % 4}`} style={{ width: `${(100 * Math.max(0, lever.result.normal)) / most}%` }} />
                </span>
                <span className="tf-guests">{signed(lever.result.normal)}<small>{n0(lever.result.low)} to {n0(lever.result.high)}</small></span>
              </div>
            ))}
            <div className="tf-row wm-row wm-missing">
              <span className="n dot seg-3">?</span>
              <span className="tf-route"><b>Higher conversion rate</b><small>more of the route's passengers staying in a hotel</small></span>
              <span className="needs-backend">{NEEDS_BACKEND}: the API cannot change a nationality's conversion rate yet.</span>
            </div>
          </div>
        </section>

        <section className="wm-section">
          <h3>Season: the same extra seats in each month</h3>
          {byMonth.length > 1 && !busy && (
            <p className="ans"><b>{byMonth[0].name.split(" ")[0]}</b> gives the most ({signed(byMonth[0].result.normal)}), <b>{byMonth[byMonth.length - 1].name.split(" ")[0]}</b> the least ({signed(byMonth[byMonth.length - 1].result.normal)}).</p>
          )}
          {busy && levers.length === 3 && <p className="muted">Trying month {months.length + 1}…</p>}
          <div className="wm-months">
            {months.map((month) => (
              <div key={month.start} className="wm-month">
                <span className="wm-col"><i style={{ height: `${(100 * Math.max(0, month.result.normal)) / monthMost}%` }} className={byMonth[0]?.start === month.start && !busy ? "best" : ""} /></span>
                <b>{signed(month.result.normal)}</b>
                <small>{month.name.split(" ")[0].slice(0, 3)}</small>
              </div>
            ))}
          </div>
        </section>

        <section className="wm-section">
          <h3>Against another route: which factor makes the difference</h3>
          <p className="q-small">Compare with <RoutePicker routes={routes} value={versus ?? routes.find((r) => r.route === why?.versus)} onPick={(r) => setVersusName(r.route)} /></p>
          {why && (
            <table className="report-table">
              <thead><tr><th>Factor</th><th>{route?.city} · {route?.airline}</th><th>{versusLabel}</th><th>Effect</th><th>Would swap the order alone?</th></tr></thead>
              <tbody>
                {why.factors.map((f) => (
                  <tr key={f.factor}><td>{f.factor}</td><td>{f.factor === "conversion rate" ? f.route_value.toFixed(2) : pct(f.route_value)}</td>
                    <td>{f.factor === "conversion rate" ? f.versus_value.toFixed(2) : pct(f.versus_value)}</td>
                    <td className={f.effect_pct >= 0 ? "good" : "bad"}>{effectText(f.effect_pct)}</td><td>{f.flips ? "yes" : "no"}</td></tr>
                ))}
                <tr><td colSpan={2}><b>Hotel guests per 100 seats</b></td><td colSpan={3}><b>{why.guests_per_100_seats}</b> vs <b>{why.versus_guests_per_100_seats}</b></td></tr>
              </tbody>
            </table>
          )}
        </section>

        <section className="wm-section">
          <h3>Across all routes and markets</h3>
          <div className="needs-backend block">{NEEDS_BACKEND}: ranking every lever for every route at once (with season as a lever and the conversion rate included) needs a backend function; running it here would take one scenario per route per lever.</div>
        </section>
      </div>
    </div>
  );
}

function effectText(effect: number) {
  const size = Math.abs(effect) >= 100 ? "strongly" : Math.abs(effect) >= 30 ? "clearly" : "slightly";
  return effect >= 0 ? `${size} favours this route` : `${size} favours the other route`;
}
function nextMonth(iso: string) {
  const year = Number(iso.slice(0, 4)), month = Number(iso.slice(5, 7));
  return month === 12 ? `${year + 1}-01-01` : `${year}-${String(month + 1).padStart(2, "0")}-01`;
}
