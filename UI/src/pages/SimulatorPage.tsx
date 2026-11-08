import { useEffect, useState } from "react";
import { FlightList } from "../features/flights/FlightList";
import { Stage } from "../features/stage/Stage";
import { PanelToggle } from "../components/PanelToggle";
import { useScenario } from "../state/ScenarioContext";
import { demoRows } from "../state/demo";
import "./pages.css";

// the address's switches (?demo, ?open, ?period, ?breakdown) apply once per page load, never again on a later visit
let addressApplied = false;
let demoToRun = false;
// the simulator stays gently greyed out until the first run; once lifted it never comes back (until the page reloads)
let simulatorUnlocked = false;

/** Left: the scenario's changes (the arrow on its edge hides and brings it back). Right: the effect, greyed out under
 *  "Add a change to see the simulator" until the first Run simulation, and never again after that. `?demo` in the URL loads and runs the Moscow / Kuwait case. */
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

  const [unlocked, setUnlocked] = useState(simulatorUnlocked);
  const [gateGone, setGateGone] = useState(simulatorUnlocked);
  useEffect(() => {
    if (unlocked || !(state.running || state.result)) return;
    simulatorUnlocked = true;
    setUnlocked(true);
  }, [unlocked, state.running, state.result]);
  useEffect(() => {                                          // once it has faded out, take it away for good
    if (!unlocked || gateGone) return;
    const timer = window.setTimeout(() => setGateGone(true), 500);
    return () => window.clearTimeout(timer);
  }, [unlocked, gateGone]);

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
      {!gateGone && (
        <div className={`stage-gate${unlocked ? " open" : ""}`} aria-hidden={unlocked}>
          <p className="stage-gate-card"><b>Add a change to see the simulator</b><span>then press Run simulation</span></p>
        </div>
      )}
    </div>
  );
}
