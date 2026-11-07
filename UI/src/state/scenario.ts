/** The scenario a planner builds: a list of flight rows (each becomes one backend edit when switched on),
 *  per-route settings, and what the stage shows. Pure data + a reducer; no React here. */
import type { Breakdown, Edit, EditType, Period, RouteOverride, ScenarioRequest, ScenarioResponse } from "../api/types";
import { dropUndone, goTo, record, startHistory, type History } from "./history";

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
  const edits: Edit[] = state.rows.filter((row) => row.on).map((row) => {
    const weekdays = row.weekdays.length === 7 ? null : row.weekdays;
    if (row.type === "new_route") {
      return { type: "new_route", country: row.country, city: row.city, airline: row.airline, seats: row.seats, weekdays, start: row.start, end: row.end };
    }
    if (row.type === "remove") return { type: "remove", route: row.route, start: row.start, end: row.end };
    if (row.seatsChange !== undefined) return { type: "edit_route", route: row.route, seats_change: row.seatsChange, weekdays, start: row.start, end: row.end };
    return { type: "edit_route", route: row.route, seats: row.seats, weekdays, start: row.start, end: row.end };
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

/** A stable text of the request, so "changes not run yet" is a string comparison. */
export const requestKey = (state: ScenarioState) => JSON.stringify(toRequest(state));

export const newId = () => Math.random().toString(36).slice(2, 10);

type RouteName = { route: string; country: string; city: string; airline: string; seats_per_day?: number };

/** A fresh change on a current route: an edit starting from its current seats, or a switch-off. */
export function changeRow(kind: "edit_route" | "remove", route: RouteName, window: { start: string; end: string }): FlightRow {
  return { id: newId(), type: kind, route: route.route, country: route.country, city: route.city, airline: route.airline,
    seats: Math.round(route.seats_per_day ?? 180), weekdays: [0, 1, 2, 3, 4, 5, 6], start: window.start, end: window.end, on: true, isNew: false };
}
