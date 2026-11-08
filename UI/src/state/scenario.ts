/** The scenario a planner builds: a list of flight rows (each becomes one backend edit when switched on),
 *  per-route settings, and what the stage shows. Pure data + a reducer; no React here. */
import type { Breakdown, Edit, EditType, Period, RouteOverride, ScenarioRequest, ScenarioResponse } from "../api/types";
import { dropUndone, goTo, record, startHistory, type History } from "./history";
import { shortDate } from "../lib/dates";

export interface FlightRow {
  id: string;
  type: EditType;
  route: string;                 // "country | city | airline" (for a new route, built from the three)
  country: string;
  city: string;
  airline: string;
  seats: number;                 // seats per flying day (edit_route / new_route: the total)
  seatsChange?: number;          // edit_route stated as a change (+100 / -100 per flying day) instead of a total
  weekdays: number[];            // Monday = 0; all seven = every day
  start: string;
  end: string;
  on: boolean;                   // switched off rows are kept but not sent
  isNew: boolean;                // new_route
  region?: string | null;        // new_route from a country not in the data: the region the planner picked for it
  extraFlights?: number[];       // Mon..Sun. edit_route: extra flights that weekday (0 = as now). new_route: its flights that weekday
  seatsPerFlight?: number;       // the planner's aircraft size for those extra flights (the data has no flight counts)
}

export const NO_FLIGHTS = -1;
export const MAX_EXTRA_FLIGHTS = 5;
export const DEFAULT_SEATS_PER_FLIGHT = 180;

/** The next value of a weekday button: as now → +1 → +2 … → +5 → as now again. Back (right-click) takes one away and
 *  stops at "as now". (NO_FLIGHTS is no longer offered on the buttons; an older saved value still counts as a stop.) */
export function nextFlights(value: number, back = false) {
  if (back) return Math.max(0, value - 1);
  return value <= 0 || value >= MAX_EXTRA_FLIGHTS ? (value <= 0 && value !== NO_FLIGHTS ? 1 : 0) : value + 1;
}

export interface ViewSettings { period: Period; breakdown: Breakdown; showRange: boolean }

export interface ScenarioState {
  rows: FlightRow[];
  overrides: Record<string, RouteOverride>;
  view: ViewSettings;
  result: ScenarioResponse | null;
  resultHash: string | null;     // key of the request the result belongs to
  running: boolean;
  error: string | null;
  openRoute: string | null;      // route card shown over the stage
  editingRow: string | null;     // the flight whose settings pop-up is open
  panelHidden: boolean;          // the flight panel folded away
  window: { start: string; end: string };
  forecastDate: string;
  history: History;              // every change to rows / settings, for undo, redo and restoring a point
}

export const initialState: ScenarioState = {
  rows: [], overrides: {}, view: { period: "week", breakdown: "all", showRange: true }, result: null, resultHash: null,
  running: false, error: null, openRoute: null, editingRow: null, panelHidden: false,
  window: { start: "2025-08-01", end: "2026-02-28" }, forecastDate: "2025-07-31", history: startHistory({ rows: [], overrides: {} }),
};

export type Action =
  | { type: "addRow"; row: FlightRow }
  | { type: "updateRow"; id: string; patch: Partial<FlightRow> }
  | { type: "removeRow"; id: string }
  | { type: "setOverride"; route: string; override: RouteOverride }
  | { type: "setView"; view: Partial<ViewSettings> }
  | { type: "runStarted" }
  | { type: "runFinished"; result: ScenarioResponse; hash: string }
  | { type: "runFailed"; error: string }
  | { type: "openRoute"; route: string | null }
  | { type: "editRow"; id: string | null }
  | { type: "hidePanel"; hidden: boolean }
  | { type: "setWindow"; start: string; end: string; forecastDate: string }
  | { type: "load"; rows: FlightRow[]; overrides: Record<string, RouteOverride>; label: string }
  | { type: "restore"; index: number };              // undo / redo / go back to a point in the history

/** Applies the action, then records it in the history if it changed the rows or their settings. */
export function reducer(state: ScenarioState, action: Action): ScenarioState {
  if (action.type === "restore") {
    const entry = state.history.entries[action.index];
    if (!entry || action.index === state.history.at) return state;
    const { rows, overrides } = entry.snapshot;
    const editingRow = rows.some((row) => row.id === state.editingRow) ? state.editingRow : null;
    return { ...state, rows, overrides, editingRow, history: goTo(state.history, action.index) };
  }
  const next = apply(state, action);
  if (next.rows === state.rows && next.overrides === state.overrides) return next;
  const mergeKey = action.type === "updateRow" ? `row:${action.id}:${Object.keys(action.patch).sort()}`
    : action.type === "setOverride" ? `settings:${action.route}:${Object.keys(action.override).sort()}` : null;
  const history = record(state.history, { rows: state.rows, overrides: state.overrides }, { rows: next.rows, overrides: next.overrides },
    mergeKey, action.type === "load" ? action.label : undefined);
  return { ...next, history };
}

function apply(state: ScenarioState, action: Exclude<Action, { type: "restore" }>): ScenarioState {
  switch (action.type) {
    case "addRow": return { ...state, rows: [...state.rows, action.row] };
    case "updateRow": return { ...state, rows: state.rows.map((row) => (row.id === action.id ? { ...row, ...action.patch } : row)) };
    case "removeRow": return { ...state, rows: state.rows.filter((row) => row.id !== action.id), editingRow: null };
    case "setOverride": return { ...state, overrides: { ...state.overrides, [action.route]: { ...state.overrides[action.route], ...action.override } } };
    case "setView": return { ...state, view: { ...state.view, ...action.view } };
    case "runStarted": return { ...state, running: true, error: null, history: dropUndone(state.history) };   // a run makes the undone changes final
    case "runFinished": return { ...state, running: false, result: action.result, resultHash: action.hash };
    case "runFailed": return { ...state, running: false, error: action.error };
    case "openRoute": return { ...state, openRoute: action.route };
    case "editRow": return { ...state, editingRow: action.id };
    case "hidePanel": return { ...state, panelHidden: action.hidden };
    case "setWindow": return { ...state, window: { start: action.start, end: action.end }, forecastDate: action.forecastDate };
    case "load": return { ...state, rows: action.rows, overrides: action.overrides, result: null, resultHash: null };
  }
}

/** The request the backend receives: switched-on rows only, as edits; settings only where they say something. */
export function toRequest(state: ScenarioState): ScenarioRequest {
  const edits: Edit[] = state.rows.filter((row) => row.on).flatMap((row): Edit[] => {
    const weekdays = row.weekdays.length === 7 ? null : row.weekdays;
    if (row.type === "new_route") {
      const schedule = newRouteSchedule(row);
      return [{ type: "new_route", country: row.country, city: row.city, airline: row.airline, seats: schedule.seats, weekdays: schedule.weekdays, start: row.start, end: row.end }];
    }
    if (row.type === "remove") return [{ type: "remove", route: row.route, weekdays, start: row.start, end: row.end }];   // only the ticked days stop
    const edit: Edit = row.seatsChange !== undefined
      ? { type: "edit_route", route: row.route, seats_change: row.seatsChange, weekdays, start: row.start, end: row.end }
      : { type: "edit_route", route: row.route, seats: row.seats, weekdays, start: row.start, end: row.end };
    return [...weekdayEdits(row), edit];     // the plain edit last: the backend labels the route by its last edit ("(edited)")
  });
  const sentRoutes = new Set(state.rows.filter((row) => row.on).map((row) => row.route));
  const overrides: Record<string, RouteOverride> = {};
  for (const [route, override] of Object.entries(state.overrides)) {
    if (!sentRoutes.has(route)) continue;
    const says = override.load_factor !== undefined || override.p2p_share !== undefined || (override.others !== undefined && override.others !== "none");
    if (says) overrides[route] = override;
  }
  return { edits, route_overrides: overrides };
}

/** A new route's schedule as the backend takes it: the days it flies and one seat number for all of them (flights a
 *  day x seats per flight). `uneven`: the planner gave different numbers of flights on different days, which the
 *  backend cannot take for a new route yet (see UI/BACKEND_REQUESTS.md, item 2). */
export function newRouteSchedule(row: FlightRow) {
  if (!row.extraFlights) return { weekdays: row.weekdays.length === 7 ? null : row.weekdays, days: row.weekdays.length, seats: row.seats, flightsPerDay: 0, uneven: false };
  const flying = row.extraFlights.map((count, day) => (count > 0 ? day : -1)).filter((day) => day >= 0);
  const counts = [...new Set(row.extraFlights.filter((count) => count > 0))];
  const flightsPerDay = Math.max(0, ...counts);
  return { weekdays: flying.length === 7 ? null : flying, days: flying.length, seats: flightsPerDay * (row.seatsPerFlight ?? DEFAULT_SEATS_PER_FLIGHT),
    flightsPerDay, uneven: counts.length > 1 };
}

/** The weekday buttons as edits: "no flights" days switched off, extra flights added as seats on their weekdays
 *  (one add per count, so +1 on Mon and Thu and +2 on Fri is two edits). Only days the planner touched move. */
function weekdayEdits(row: FlightRow): Edit[] {
  const extra = row.extraFlights ?? [];
  const days = (test: (value: number) => boolean) => extra.map((value, day) => (test(value) ? day : -1)).filter((day) => day >= 0);
  const edits: Edit[] = [];
  const off = days((value) => value === NO_FLIGHTS);
  if (off.length) edits.push({ type: "remove", route: row.route, weekdays: off, start: row.start, end: row.end });
  for (const count of [...new Set(extra.filter((value) => value > 0))].sort()) {
    edits.push({ type: "add_seats", route: row.route, seats: count * (row.seatsPerFlight ?? DEFAULT_SEATS_PER_FLIGHT),
      weekdays: days((value) => value === count), start: row.start, end: row.end });
  }
  return edits;
}

/** A stable text of the request, so "changes not run yet" is a string comparison. */
export const requestKey = (state: ScenarioState) => JSON.stringify(toRequest(state));

export const newId = () => Math.random().toString(36).slice(2, 10);

type RouteName = { route: string; country: string; city: string; airline: string; seats_per_day?: number };

/** A fresh change on a current route: an edit that starts as "no change" (a change in seats of 0, so running it adds
 *  nothing until the planner changes something), or a switch-off. */
export function changeRow(kind: "edit_route" | "remove", route: RouteName, window: { start: string; end: string }): FlightRow {
  return { id: newId(), type: kind, route: route.route, country: route.country, city: route.city, airline: route.airline,
    seats: Math.round(route.seats_per_day ?? 180), seatsChange: kind === "edit_route" ? 0 : undefined,
    extraFlights: kind === "edit_route" ? [0, 0, 0, 0, 0, 0, 0] : undefined, seatsPerFlight: kind === "edit_route" ? DEFAULT_SEATS_PER_FLIGHT : undefined,
    weekdays: [0, 1, 2, 3, 4, 5, 6], start: window.start, end: window.end, on: true, isNew: false };
}

/** What would make the backend refuse this change, in plain words; null when it is fine. The window is the
 *  forecast window: the day after the forecast date to the last day of flight data. */
export function rowProblem(row: FlightRow, window: { start: string; end: string }): string | null {
  if (!row.start || !row.end) return "Pick both a start and an end date.";
  if (row.start < window.start) return `Starts before ${shortDate(window.start)}: the past cannot be changed.`;
  if (row.end > window.end) return `Ends after ${shortDate(window.end)}, the last day with flight data.`;
  if (row.end < row.start) return "The end date is before the start date.";
  if (row.type === "new_route") {
    const schedule = newRouteSchedule(row);
    if (schedule.days === 0) return "Pick at least one day for the new route to fly.";
    if (schedule.uneven) return "A new route needs the same number of flights on every day it flies, for now.";
    if (!(schedule.seats > 0)) return "A new route needs at least 1 seat a day.";
  }
  if ((row.extraFlights ?? []).some((value) => value > 0) && !((row.seatsPerFlight ?? 0) > 0)) return "Set the seats per flight for the extra flights.";
  return null;
}
