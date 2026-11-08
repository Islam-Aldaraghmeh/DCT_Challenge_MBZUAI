import { useRef, useState } from "react";
import type { FlightRow } from "../state/scenario";
import { useScenario } from "../state/ScenarioContext";

const TYPES = ["add_seats", "edit_route", "new_route", "remove"];
const DATE = /^\d{4}-\d{2}-\d{2}$/;

/** Why a loaded file is not a scenario saved from this tool, or null when it is. */
function fileProblem(data: unknown): string | null {
  if (typeof data !== "object" || data === null || !Array.isArray((data as { rows?: unknown }).rows)) return "it has no list of changes";
  const rows = (data as { rows: Partial<FlightRow>[] }).rows;
  for (const [number, row] of rows.entries()) {
    const which = `change ${number + 1}`;
    if (typeof row !== "object" || row === null) return `${which} is not a change`;
    if (!row.type || !TYPES.includes(row.type)) return `${which} has no valid type`;
    if (!row.route || !row.country || !row.city || !row.airline) return `${which} has no route`;
    if (!Array.isArray(row.weekdays) || row.weekdays.some((d) => typeof d !== "number" || d < 0 || d > 6)) return `${which} has no valid days`;
    if (!row.start || !DATE.test(row.start) || !row.end || !DATE.test(row.end)) return `${which} has no valid dates`;
    if (typeof row.seats !== "number") return `${which} has no seats`;
  }
  const overrides = (data as { overrides?: unknown }).overrides;
  if (overrides !== undefined && (typeof overrides !== "object" || overrides === null || Array.isArray(overrides))) return "its route settings are not readable";
  return null;
}

/** Save downloads the scenario as JSON; Load reads one back. The file is the scenario itself. A file that is not a
 *  scenario is refused with the reason, and the current scenario stays as it is. */
export function SaveLoad() {
  const { state, dispatch } = useScenario();
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);

  const save = () => {
    const blob = new Blob([JSON.stringify({ rows: state.rows, overrides: state.overrides }, null, 2)], { type: "application/json" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "scenario.json";
    link.click();
  };

  const load = async (file: File | undefined) => {
    if (input.current) input.current.value = "";              // the same file can be picked again
    if (!file) return;
    let data: unknown;
    try {
      data = JSON.parse(await file.text());
    } catch {
      setError(`Could not load ${file.name}: it is not a scenario file (not readable JSON).`);
      return;
    }
    const problem = fileProblem(data);
    if (problem) { setError(`Could not load ${file.name}: ${problem}. Your scenario is unchanged.`); return; }
    const scenario = data as { rows: (Omit<FlightRow, "on" | "isNew"> & Partial<FlightRow>)[]; overrides?: Record<string, object> };
    setError(null);
    dispatch({ type: "load", rows: scenario.rows.map((row) => ({ ...row, on: row.on ?? true, isNew: row.isNew ?? row.type === "new_route" })), overrides: scenario.overrides ?? {}, label: `Loaded ${file.name}` });
  };

  return (
    <>
      <button className="pill small" onClick={save}>Save</button>
      <button className="pill small" onClick={() => input.current?.click()}>Load</button>
      <input ref={input} type="file" accept="application/json,.json" hidden onChange={(event) => load(event.target.files?.[0])} />
      {error && <span className="load-error" role="alert">{error}<button className="x-mini" onClick={() => setError(null)} aria-label="Dismiss">✕</button></span>}
    </>
  );
}
