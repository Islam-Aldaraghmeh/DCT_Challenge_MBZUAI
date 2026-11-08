import { useEffect } from "react";
import { FlightList } from "../features/flights/FlightList";
import { Stage } from "../features/stage/Stage";
import { PanelToggle } from "../components/PanelToggle";
import { useScenario } from "../state/ScenarioContext";
import { demoRows } from "../state/demo";
import "./pages.css";

// the address's switches (?demo, ?open, ?period, ?breakdown) apply once per page load, never again on a later visit
let addressApplied = false;
let demoToRun = false;

/** Left: the scenario's changes (the arrow on its edge hides and brings it back). Right: the effect. `?demo` in the URL loads and runs the Moscow / Kuwait case. */
export function SimulatorPage() {
  const { state, dispatch, run } = useScenario();
  useEffect(() => {
    if (addressApplied) return;
    addressApplied = true;
    const params = new URLSearchParams(window.location.search);
    const open = params.get("open");
    if (open) dispatch({ type: "openRoute", route: open });
    const period = params.get("period"), breakdown = params.get("breakdown");       // ?period=month&breakdown=nationality
    if (period === "day" || period === "week" || period === "month") dispatch({ type: "setView", view: { period } });
    if (breakdown === "all" || breakdown === "nationality" || breakdown === "region") dispatch({ type: "setView", view: { breakdown } });
    if (!params.has("demo")) return;
    demoToRun = true;
    dispatch({ type: "load", rows: demoRows(), overrides: {}, label: "Loaded the demo: Kuwait and Moscow, +100 seats a day" });
  }, [dispatch]);

  useEffect(() => {
    if (demoToRun && state.rows.length > 0 && !state.result && !state.running) { demoToRun = false; run(); }
  }, [state.rows, state.result, state.running, run]);

  const changes = `${state.rows.length} ${state.rows.length === 1 ? "change" : "changes"}`;
  return (
    <div className={`simulator${state.panelHidden ? " folded" : ""}`}>
      {/* stays mounted while hidden, so its tab and search survive a hide / show */}
      <div className="panel-slot" id="scenario-panel" aria-hidden={state.panelHidden}>
        <FlightList />
      </div>
      <PanelToggle hidden={state.panelHidden} onToggle={() => dispatch({ type: "hidePanel", hidden: !state.panelHidden })}
        controls="scenario-panel" hideLabel="Hide the scenario panel" showLabel={`Show the scenario panel (${changes})`} />
      <Stage />
    </div>
  );
}
