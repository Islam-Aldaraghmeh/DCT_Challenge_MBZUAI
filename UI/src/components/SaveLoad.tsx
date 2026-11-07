import { useRef } from "react";
import { useScenario } from "../state/ScenarioContext";

/** Save downloads the scenario as JSON; Load reads one back. The file is the scenario itself. */
export function SaveLoad() {
  const { state, dispatch } = useScenario();
  const input = useRef<HTMLInputElement>(null);

  const save = () => {
    const blob = new Blob([JSON.stringify({ rows: state.rows, overrides: state.overrides }, null, 2)], { type: "application/json" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "scenario.json";
    link.click();
  };

  const load = async (file: File | undefined) => {
    if (!file) return;
    const data = JSON.parse(await file.text());
    dispatch({ type: "load", rows: data.rows ?? [], overrides: data.overrides ?? {}, label: `Loaded ${file.name}` });
  };

  return (
    <>
      <button className="pill small" onClick={save}>Save</button>
      <button className="pill small" onClick={() => input.current?.click()}>Load</button>
      <input ref={input} type="file" accept="application/json" hidden onChange={(event) => load(event.target.files?.[0])} />
    </>
  );
}
