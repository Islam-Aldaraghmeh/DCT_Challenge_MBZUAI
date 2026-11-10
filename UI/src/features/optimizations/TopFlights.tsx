import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type { RouteInfo, ScenarioResponse } from "../../api/types";
import { Stepper } from "../../components/ui/Stepper";
import { useScenario } from "../../state/ScenarioContext";
import { DEFAULT_SEATS_PER_FLIGHT, changeRow } from "../../state/scenario";
import { n0, signed } from "../../lib/format";
import { groupByRegion, useCountries, useRoutes } from "../flights/useRoutes";
import { SEASONS } from "./seasons";
import { NationalityPicker } from "./NationalityPicker";

const SHOWN = 6;                      // routes per page of the answer (each is one scenario run, about a second); "Show 6 more" adds a page

interface Tried { route: RouteInfo; result: ScenarioResponse }

/** "Top flights for a goal": which existing routes, given extra flights, bring the most hotel guests in total or of
 *  one nationality. The routes most likely to win (highest guests per 100 seats, from the backend's route table) are
 *  each run as a real scenario with the same extra flights; the answer is ranked by those results. */
export function TopFlights({ onBack, onUse }: { onBack: () => void; onUse: () => void }) {
  const { state, dispatch } = useScenario();
  const routes = useRoutes();
  const countries = useCountries();
  const [picked, setPicked] = useState<Set<string>>(new Set());   // nationalities (by country); empty = all
  const [season, setSeason] = useState("Sep–Nov 2025");
  const [flightsPerDay, setFlightsPerDay] = useState(1);
  const [seatsPerFlight, setSeatsPerFlight] = useState(DEFAULT_SEATS_PER_FLIGHT);
  const [tried, setTried] = useState<Tried[]>([]);
  const [progress, setProgress] = useState<{ done: number; of: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const runId = useRef(0);

  const candidates = routes
    .filter((route) => (picked.size === 0 || picked.has(route.country)) && route.airline !== "Private")   // private / charter flights are not schedulable
    .sort((a, b) => (b.guests_per_100_seats ?? 0) - (a.guests_per_100_seats ?? 0));
  const candidateKey = candidates.map((route) => route.route).join("|");

  // one question = one ordered list of candidates, tried from the top until enough results; "more" carries on
  const list = useRef<RouteInfo[]>([]);
  const cursor = useRef(0);
  const found = useRef<Tried[]>([]);
  const [exhausted, setExhausted] = useState(false);

  const tryUntil = async (id: number, target: number) => {
    const [start, end] = SEASONS[season];
    setProgress({ done: found.current.length, of: target });
    while (found.current.length < target && cursor.current < list.current.length) {
      const route = list.current[cursor.current++];
      try {
        const result = await api.scenario({ edits: [{ type: "add_seats", route: route.route, seats: flightsPerDay * seatsPerFlight, weekdays: null, start, end }], route_overrides: {} });
        if (id !== runId.current) return;
        if (result.normal === 0 && result.high === 0) continue;   // no flights in the season: no rate for extra seats
        found.current = [...found.current, { route, result }];
        setTried([...found.current].sort((a, b) => b.result.normal - a.result.normal));
        setProgress({ done: found.current.length, of: target });
      } catch (e) {
        if (id === runId.current) { setError(e instanceof Error ? e.message : String(e)); setProgress(null); }
        return;
      }
    }
    if (id === runId.current) { setProgress(null); setExhausted(cursor.current >= list.current.length); }
  };

  useEffect(() => {
    const id = ++runId.current;                       // a newer question cancels this one
    list.current = candidates; cursor.current = 0; found.current = [];
    setTried([]); setError(null); setExhausted(false);   // old answers go at once
    if (candidates.length === 0) { setProgress(null); return; }
    setProgress({ done: 0, of: Math.min(SHOWN, candidates.length) });
    const timer = window.setTimeout(() => tryUntil(id, SHOWN), 400);
    return () => window.clearTimeout(timer);
  }, [candidateKey, season, flightsPerDay, seatsPerFlight]);   // candidates are read through candidateKey

  const use = (route: RouteInfo) => {
    const [start, end] = SEASONS[season];
    const open = state.rows.find((row) => row.route === route.route && row.type === "edit_route");
    const extraFlights = Array(7).fill(flightsPerDay);
    if (open) dispatch({ type: "updateRow", id: open.id, patch: { extraFlights, seatsPerFlight, start, end } });
    else dispatch({ type: "addRow", row: { ...changeRow("edit_route", route, state.window), extraFlights, seatsPerFlight, start, end } });
    onUse();
  };

  const best = tried[0];
  const most = Math.max(1, ...tried.map((t) => t.result.high));
  // whose guests: chips by region; a region chip picks (or drops) all its nationalities
  const regions = groupByRegion(countries.filter((c) => c.market).sort((a, b) => a.country.localeCompare(b.country)));
  const toggle = (names: string[]) => setPicked((now) => {
    const next = new Set(now);
    const all = names.every((name) => next.has(name));
    names.forEach((name) => (all ? next.delete(name) : next.add(name)));
    return next;
  });
  const wholeRegion = regions.find(([, items]) => items.length > 1 && items.length === picked.size && items.every((c) => picked.has(c.country)));   // a one-country region reads as the country
  const names = [...picked].sort();
  const goal = picked.size === 0 ? "hotel guests in total" : wholeRegion ? `${wholeRegion[0]} guests`
    : names.length <= 2 ? `${names.join(" and ")} guests` : `guests of ${names.length} nationalities`;
  const who = picked.size === 0 ? "hotel guests" : goal.replace(/ guests$/, " hotel guests").replace(/^guests of/, "hotel guests of");

  return (
    <div className="page">
      <button className="back" onClick={onBack}>← All optimizations</button>
      <div className="q">
        Which flights bring the most
        <NationalityPicker regions={regions} picked={picked} label={goal} onToggle={toggle} onAll={() => setPicked(new Set())} />
        in <select value={season} onChange={(e) => setSeason(e.target.value)}>{Object.keys(SEASONS).map((s) => <option key={s}>{s}</option>)}</select>
        with
        <span className="q-stepper"><Stepper value={flightsPerDay} step={1} min={1} max={5} onChange={setFlightsPerDay} label="Extra flights a day" /></span>
        extra {flightsPerDay === 1 ? "flight" : "flights"} a day of
        <span className="q-stepper"><Stepper value={seatsPerFlight} step={10} min={10} onChange={setSeatsPerFlight} label="Seats per flight" /></span>
        seats?
      </div>

      <div className="out">
        {error && <p className="error">{error}</p>}
        {candidates.length === 0 && routes.length > 0 && <p className="muted">No route flies from these countries in this window.</p>}
        {best && (
          <p className="ans">
            <b>{best.route.city}</b> on {best.route.airline} brings the most: about <b>{signed(best.result.normal)}</b> {who}
            <span className="range"> (80% range {signed(best.result.low)} to {signed(best.result.high)})</span>.
          </p>
        )}
        {progress && <p className="muted">Trying route {Math.min(progress.done + 1, progress.of)} of {progress.of}…</p>}

        <div className="tf-list">
          {tried.length > 0 && <div className="tf-row tf-head"><span>#</span><span>Route</span><span>Extra hotel guests (80% range)</span><span /><span /></div>}
          {tried.map(({ route, result }, index) => (
            <div key={route.route} className="tf-row">
              <span className={`n dot seg-${index % 4}`}>{index + 1}</span>
              <span className="tf-route"><b>{route.city}</b><small>{route.airline} · {route.country} · {route.guests_per_100_seats} hotel guests per 100 seats</small></span>
              <span className="tf-bar">
                <s style={{ left: `${(100 * Math.max(0, result.low)) / most}%`, width: `${(100 * (result.high - Math.max(0, result.low))) / most}%` }} />
                <i className={`seg seg-${index % 4}`} style={{ width: `${(100 * Math.max(0, result.normal)) / most}%` }} />
              </span>
              <span className="tf-guests">{signed(result.normal)}<small>{n0(result.low)} to {n0(result.high)}</small></span>
              <button className="btn btn-outline btn-small" onClick={() => use(route)} title="Add these extra flights to the scenario and open the Simulator">Add to scenario</button>
            </div>
          ))}
        </div>
        {tried.length > 0 && !progress && !exhausted && (
          <button className="btn btn-outline tf-more" onClick={() => tryUntil(runId.current, found.current.length + SHOWN)}>Show {SHOWN} more</button>
        )}
      </div>
    </div>
  );
}
