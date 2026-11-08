/** The change history of a scenario: one entry per change (add / edit / remove / load), each with the scenario as it
 *  was right after it, so any point can be restored. Pure data; the reducer in scenario.ts records into it.
 *  Repeated changes to the same setting in quick succession (+ + + on a stepper, a slider drag) become one entry. */
import type { Others, RouteOverride } from "../api/types";
import { shortDate } from "../lib/dates";
import { signed } from "../lib/format";
import type { FlightRow } from "./scenario";

export type ChangeKind = "start" | "add" | "edit" | "remove" | "load";
export interface Snapshot { rows: FlightRow[]; overrides: Record<string, RouteOverride> }
export interface HistoryEntry {
  id: number;
  time: number;
  kind: ChangeKind;
  title: string;                 // the route, "Saudi Arabia, Jeddah, Etihad Airways"
  details: Detail[];             // what changed, "Seats per day: 420 → 200"
  snapshot: Snapshot;            // the scenario right after this change
  mergeKey: string | null;       // same key within MERGE_MS: folded into this entry
}
/** One line of a change: a plain note, or a setting going from one value to another. trend: did the number go up or
 *  down (the smaller value is shown red, the bigger green); undefined where up / down means nothing (dates, choices). */
export interface Detail { label: string; from?: string; to?: string; trend?: "up" | "down" }
export interface History { entries: HistoryEntry[]; at: number; sealed: boolean }   // sealed: the last entry takes no more merges

const MERGE_MS = 4000;
/** A change card added to the scenario is logged by what it does: a new route is an ADD, picking an existing route is
 *  an EDIT, switching one off is a REMOVE. */
const KIND_OF_ROW: Record<FlightRow["type"], ChangeKind> = { new_route: "add", edit_route: "edit", add_seats: "edit", remove: "remove" };
const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const OTHERS: Record<Others, string> = { none: "not counted", region: "region estimate", rate: "my own rate" };

export function startHistory(snapshot: Snapshot): History {
  return { entries: [{ id: 0, time: Date.now(), kind: "start", title: "Empty scenario", details: [], snapshot, mergeKey: null }], at: 0, sealed: true };
}

/** The history after one change from `before` to `after` (unchanged if nothing really changed). */
export function record(history: History, before: Snapshot, after: Snapshot, mergeKey: string | null, loadLabel?: string): History {
  if (same(before, after)) return history;
  const kept = history.entries.slice(0, history.at + 1);          // a new change drops what was undone
  const last = kept[kept.length - 1];
  const merging = mergeKey !== null && !history.sealed && kept.length === history.entries.length && kept.length > 1
    && last.mergeKey === mergeKey && Date.now() - last.time < MERGE_MS;
  const base = merging ? kept[kept.length - 2].snapshot : before;
  if (merging && same(base, after)) return { entries: kept.slice(0, -1), at: kept.length - 2, sealed: true };   // back where it started
  const change = loadLabel ? { kind: "load" as const, title: loadLabel, details: [note(`${after.rows.length} ${after.rows.length === 1 ? "change" : "changes"}`)] }
    : describe(base, after);
  const entry: HistoryEntry = { id: merging ? last.id : Math.max(...kept.map((e) => e.id)) + 1, time: Date.now(), ...change, snapshot: after, mergeKey };
  const entries = merging ? [...kept.slice(0, -1), entry] : [...kept, entry];
  return { entries, at: entries.length - 1, sealed: Boolean(loadLabel) };
}

/** Move to entry `index` (undo, redo or a jump); the next change starts a new entry. */
export const goTo = (history: History, index: number): History => ({ ...history, at: index, sealed: true });

const same = (a: Snapshot, b: Snapshot) => JSON.stringify(a) === JSON.stringify(b);
export const routeLabel = (row: Pick<FlightRow, "country" | "city" | "airline">) => `${row.country}, ${row.city}, ${row.airline}`;
const daysText = (days: number[]) => (days.length === 7 ? "every day" : [...days].sort().map((d) => DAY_NAMES[d]).join(", "));
const percent = (value: number | undefined) => (value === undefined ? "usual" : `${Math.round(value * 100)}%`);
const note = (label: string): Detail => ({ label });
const flightsText = (value: number) => (value < 0 ? "no flights" : value === 0 ? "as now" : `+${value} ${value === 1 ? "flight" : "flights"}`);
const trendOf = (from: number | undefined, to: number | undefined) =>
  from === undefined || to === undefined || from === to ? undefined : to > from ? "up" as const : "down" as const;
const change = (label: string, from: string, to: string, trend?: "up" | "down"): Detail => ({ label, from, to, trend });

/** What changed between two snapshots, in the planner's words. */
function describe(before: Snapshot, after: Snapshot): { kind: ChangeKind; title: string; details: Detail[] } {
  const was = new Map(before.rows.map((row) => [row.id, row]));
  const now = new Map(after.rows.map((row) => [row.id, row]));
  const added = after.rows.find((row) => !was.has(row.id));
  if (added) return { kind: KIND_OF_ROW[added.type], title: routeLabel(added), details: addedDetails(added) };
  const removed = before.rows.find((row) => !now.has(row.id));
  if (removed) return { kind: "remove", title: routeLabel(removed), details: [note("Change deleted from the scenario")] };

  for (const row of after.rows) {
    const old = was.get(row.id)!;
    if (JSON.stringify(old) !== JSON.stringify(row)) return { kind: "edit", title: routeLabel(row), details: rowDetails(old, row) };
  }
  const routes = new Set([...Object.keys(before.overrides), ...Object.keys(after.overrides)]);
  for (const route of routes) {
    const old = before.overrides[route] ?? {}, next = after.overrides[route] ?? {};
    if (JSON.stringify(old) === JSON.stringify(next)) continue;
    const row = after.rows.find((r) => r.route === route);
    const [country, city, airline] = route.split(" | ");
    return { kind: "edit", title: row ? routeLabel(row) : routeLabel({ country, city, airline }), details: overrideDetails(old, next) };
  }
  return { kind: "edit", title: "Scenario", details: [note("Changed")] };
}

function addedDetails(row: FlightRow): Detail[] {
  const dates = note(`Dates: ${shortDate(row.start)} to ${shortDate(row.end)}`);
  if (row.type === "remove") return [note("Route switched off"), dates];
  const seats = note(row.seatsChange !== undefined ? `Change in seats per day: ${signed(row.seatsChange)}` : `Seats per day: ${row.seats}`);
  return [note(row.type === "new_route" ? "New route added" : "Route picked to edit, starting from its current seats"), seats, note(`Days: ${daysText(row.weekdays)}`), dates];
}

function rowDetails(old: FlightRow, row: FlightRow): Detail[] {
  const lines: Detail[] = [];
  if (old.on !== row.on) lines.push(note(row.on ? "Switched back on (in the run)" : "Switched off (left out of the run)"));
  if (old.seats !== row.seats && row.seatsChange === undefined) lines.push(change("Seats per day", String(old.seats), String(row.seats), trendOf(old.seats, row.seats)));
  if (old.seatsChange !== row.seatsChange) lines.push(change("Change in seats per day", signed(old.seatsChange ?? 0), signed(row.seatsChange ?? 0), trendOf(old.seatsChange ?? 0, row.seatsChange ?? 0)));
  if (daysText(old.weekdays) !== daysText(row.weekdays)) lines.push(change("Days", daysText(old.weekdays), daysText(row.weekdays), trendOf(old.weekdays.length, row.weekdays.length)));
  for (let day = 0; day < 7; day++) {
    const was = old.extraFlights?.[day] ?? 0, now = row.extraFlights?.[day] ?? 0;
    if (was !== now) lines.push(change(`${DAY_NAMES[day]} flights`, flightsText(was), flightsText(now), trendOf(was, now)));
  }
  if ((old.seatsPerFlight ?? 0) !== (row.seatsPerFlight ?? 0) && old.seatsPerFlight !== undefined)
    lines.push(change("Seats per flight", String(old.seatsPerFlight), String(row.seatsPerFlight ?? 0), trendOf(old.seatsPerFlight, row.seatsPerFlight)));
  if (old.start !== row.start) lines.push(change("Start date", shortDate(old.start), shortDate(row.start)));
  if (old.end !== row.end) lines.push(change("End date", shortDate(old.end), shortDate(row.end)));
  return lines.length ? lines : [note("Details changed")];
}

function overrideDetails(old: RouteOverride, next: RouteOverride): Detail[] {
  const lines: Detail[] = [];
  if (old.load_factor !== next.load_factor) lines.push(change("Seats filled", percent(old.load_factor), percent(next.load_factor), trendOf(old.load_factor, next.load_factor)));
  if (old.p2p_share !== next.p2p_share) lines.push(change("Stay in Abu Dhabi", percent(old.p2p_share), percent(next.p2p_share), trendOf(old.p2p_share, next.p2p_share)));
  if ((old.others ?? "none") !== (next.others ?? "none")) lines.push(change("Other nationalities", OTHERS[old.others ?? "none"], OTHERS[next.others ?? "none"]));
  if (old.other_rate !== next.other_rate) lines.push(change("Other-nationality rate", old.other_rate === undefined ? "not set" : percent(old.other_rate), percent(next.other_rate), trendOf(old.other_rate, next.other_rate)));
  return lines.length ? lines : [note("Settings changed")];
}

/** Drop the undone entries (after a run: what was undone is no longer offered for redo). */
export const dropUndone = (history: History): History =>
  history.at === history.entries.length - 1 ? history : { entries: history.entries.slice(0, history.at + 1), at: history.at, sealed: true };
