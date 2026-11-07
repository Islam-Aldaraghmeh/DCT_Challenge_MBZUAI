import { useEffect, useRef } from "react";
import { FlightList } from "../features/flights/FlightList";
import { Stage } from "../features/stage/Stage";
import { useScenario } from "../state/ScenarioContext";
import { demoRows } from "../state/demo";
import "./pages.css";

/** Left: the scenario's changes (can be hidden). Right: the effect. `?demo` in the URL loads and runs the Moscow / Kuwait case. */
export function SimulatorPage() {
  const { state, dispatch, run } = useScenario();
  const demoLoaded = useRef(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const open = params.get("open");
    if (open) dispatch({ type: "openRoute", route: open });
    const period = params.get("period"), breakdown = params.get("breakdown");       // ?period=month&breakdown=nationality
    if (period === "day" || period === "week" || period === "month") dispatch({ type: "setView", view: { period } });
    if (breakdown === "all" || breakdown === "nationality" || breakdown === "region") dispatch({ type: "setView", view: { breakdown } });
    if (demoLoaded.current || !params.has("demo")) return;
    demoLoaded.current = true;
    dispatch({ type: "load", rows: demoRows(), overrides: {} });
  }, [dispatch]);

  useEffect(() => {
    if (demoLoaded.current && state.rows.length > 0 && !state.result && !state.running) run();
  }, [state.rows, state.result, state.running, run]);

  return (
    <div className={`simulator${state.panelHidden ? " folded" : ""}`}>
      {state.panelHidden ? (
        <button className="show-panel" onClick={() => dispatch({ type: "hidePanel", hidden: false })}>Show scenario ({state.rows.length})</button>
      ) : (
        <FlightList />
      )}
      <Stage />
    </div>
  );
}
