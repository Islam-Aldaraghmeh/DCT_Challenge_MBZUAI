import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type { ScenarioResponse } from "../../api/types";
import { Stepper } from "../../components/ui/Stepper";
import { useScenario } from "../../state/ScenarioContext";
import { DEFAULT_SEATS_PER_FLIGHT, changeRow } from "../../state/scenario";
import { addDays, periodText } from "../../lib/dates";
import { n0, signed } from "../../lib/format";
import { useRoutes } from "../flights/useRoutes";
import { RoutePicker } from "./RoutePicker";

interface Month { start: string; end: string; days: number; name: string }
interface Tried { month: Month; result: ScenarioResponse }

/** The months of the forecast window, each a whole month (cut at the window's ends). */
function monthsOf(window: { start: string; end: string }): Month[] {
  const months: Month[] = [];
  let start = window.start;
  while (start <= window.end) {
    const next = nextMonth(start);
    const end = addDays(next, -1) < window.end ? addDays(next, -1) : window.end;
    const days = Math.round((Date.parse(end) - Date.parse(start)) / 86400000) + 1;
    months.push({ start, end, days, name: periodText(start, "month") });
    start = next;
  }
  return months;
}
function nextMonth(iso: string) {
  const year = Number(iso.slice(0, 4)), month = Number(iso.slice(5, 7));
  return month === 12 ? `${year + 1}-01-01` : `${year}-${String(month + 1).padStart(2, "0")}-01`;
}

/** "Best month to launch": for one route, the same extra flights tried in each month of the window (one scenario
 *  run per month); the month whose flights bring the most hotel guests wins. */
export function BestMonth({ onBack, onUse }: { onBack: () => void; onUse: () => void }) {
  const { state, dispatch } = useScenario();
  const routes = useRoutes();
  const [routeName, setRouteName] = useState<string | null>(null);
  const [flightsPerDay, setFlightsPerDay] = useState(1);
  const [seatsPerFlight, setSeatsPerFlight] = useState(DEFAULT_SEATS_PER_FLIGHT);
  const [tried, setTried] = useState<Tried[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const runId = useRef(0);

  // default: the route with the most hotel guests per 100 seats
  const route = routes.find((r) => r.route === routeName) ?? [...routes].filter((r) => r.airline !== "Private").sort((a, b) => (b.guests_per_100_seats ?? 0) - (a.guests_per_100_seats ?? 0))[0];
  const months = monthsOf(state.window);
  const monthsKey = months.map((m) => m.start).join("|");

  useEffect(() => {
    if (!route) return;
    const id = ++runId.current;
    setTried([]); setError(null); setBusy(true);
    const timer = window.setTimeout(async () => {
      const results: Tried[] = [];
      for (const month of months) {
        try {
          const result = await api.scenario({ edits: [{ type: "add_seats", route: route.route, seats: flightsPerDay * seatsPerFlight, weekdays: null, start: month.start, end: month.end }], route_overrides: {} });
          if (id !== runId.current) return;
          results.push({ month, result });
          setTried([...results]);
        } catch (e) {
          if (id === runId.current) { setError(e instanceof Error ? e.message : String(e)); setBusy(false); }
          return;
        }
      }
      if (id === runId.current) setBusy(false);
    }, 400);
    return () => window.clearTimeout(timer);
  }, [route?.route, flightsPerDay, seatsPerFlight, monthsKey]);   // months are read through monthsKey

  const use = (month: Month) => {
    if (!route) return;
    const open = state.rows.find((row) => row.route === route.route && row.type === "edit_route");
    const extraFlights = Array(7).fill(flightsPerDay);
    const patch = { extraFlights, seatsPerFlight, start: month.start, end: month.end };
    if (open) dispatch({ type: "updateRow", id: open.id, patch });
    else dispatch({ type: "addRow", row: { ...changeRow("edit_route", route, state.window), ...patch } });
    onUse();
  };

  const ranked = [...tried].sort((a, b) => b.result.normal - a.result.normal);
  const best = !busy && ranked.length > 1 ? ranked[0] : undefined;
  const worst = !busy && ranked.length > 1 ? ranked[ranked.length - 1] : undefined;
  const most = Math.max(1, ...tried.map((t) => t.result.high));

  return (
    <div className="page">
      <button className="back" onClick={onBack}>← All optimizations</button>
      <div className="q">
        Which month is best for
        <RoutePicker routes={routes} value={route} onPick={(r) => setRouteName(r.route)} />
        to get
        <span className="q-stepper"><Stepper value={flightsPerDay} step={1} min={1} max={5} onChange={setFlightsPerDay} label="Extra flights a day" /></span>
        extra {flightsPerDay === 1 ? "flight" : "flights"} a day of
        <span className="q-stepper"><Stepper value={seatsPerFlight} step={10} min={10} onChange={setSeatsPerFlight} label="Seats per flight" /></span>
        seats?
      </div>

      <div className="out">
        {error && <p className="error">{error}</p>}
        {best && worst && route && (
          <p className="ans">
            <b>{best.month.name.split(" ")[0]}</b> is best for {route.city} on {route.airline}: about <b>{signed(best.result.normal)}</b> hotel guests
            <span className="range"> (80% range {signed(best.result.low)} to {signed(best.result.high)})</span>, against {signed(worst.result.normal)} in {worst.month.name.split(" ")[0]}.
          </p>
        )}
        {busy && <p className="muted">Trying {months[Math.min(tried.length, months.length - 1)]?.name ?? "the months"} ({Math.min(tried.length + 1, months.length)} of {months.length})…</p>}

        <div className="tf-list">
          {tried.length > 0 && <div className="tf-row bm-row tf-head"><span /><span>Month</span><span>Extra hotel guests that month (80% range)</span><span /><span /></div>}
          {tried.map(({ month, result }) => {
            const isBest = best?.month.start === month.start;
            return (
              <div key={month.start} className={`tf-row bm-row${isBest ? " best" : ""}`}>
                <span className="bm-star">{isBest ? "★" : ""}</span>
                <span className="tf-route"><b>{month.name}</b><small>{month.days} days</small></span>
                <span className="tf-bar">
                  <s style={{ left: `${(100 * Math.max(0, result.low)) / most}%`, width: `${(100 * (result.high - Math.max(0, result.low))) / most}%` }} />
                  <i className={`seg ${isBest ? "seg-1" : "seg-2"}`} style={{ width: `${(100 * Math.max(0, result.normal)) / most}%` }} />
                </span>
                <span className="tf-guests">{signed(result.normal)}<small>{n0(result.low)} to {n0(result.high)}</small></span>
                <button className="btn btn-outline btn-small" onClick={() => use(month)} title="Add these extra flights in this month to the scenario and open the Simulator">Add to scenario</button>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
