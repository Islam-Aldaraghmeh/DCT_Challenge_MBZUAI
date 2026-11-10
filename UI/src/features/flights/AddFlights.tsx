import { useState } from "react";
import { useScenario } from "../../state/ScenarioContext";
import { changeRow } from "../../state/scenario";
import { Segmented } from "../../components/ui/Segmented";
import { NewRouteForm } from "./NewRouteForm";
import { RouteTree } from "./RouteTree";
import { useRoutes } from "./useRoutes";

type Kind = "Edit a route" | "Switch a route off" | "New route";
const KINDS: Kind[] = ["Edit a route", "Switch a route off", "New route"];

/** The picker for one change: edit a current route (seats, days, dates), switch one off, or a new route.
 *  Routes are listed region → country → city → airline (as in All routes); one click on an airline adds that change
 *  and opens its settings. */
export function AddChange({ onClose }: { onClose: () => void }) {
  const { state, dispatch } = useScenario();
  const routes = useRoutes();
  const [kind, setKind] = useState<Kind>("Edit a route");
  const [search, setSearch] = useState("");

  const add = (name: string) => {
    const type = kind === "Switch a route off" ? "remove" : "edit_route";
    const existing = state.rows.find((r) => r.route === name && r.type === type);
    if (existing) { onClose(); dispatch({ type: "editRow", id: existing.id }); return; }   // already in the scenario: open its card
    const route = routes.find((r) => r.route === name)!;
    const row = changeRow(type, route, state.window);
    dispatch({ type: "addRow", row });
    onClose();
    dispatch({ type: "editRow", id: row.id });
  };

  return (
    <div className="picker" onClick={onClose}>
      <div className="pbox add-box" onClick={(event) => event.stopPropagation()}>
        <div className="pbox-head"><h2>Add a change</h2><Segmented<Kind> options={KINDS} value={kind} onChange={setKind} /><button className="x" onClick={onClose}>✕ Close</button></div>
        {kind === "New route" ? <NewRouteForm onDone={onClose} onBack={() => setKind("Edit a route")} /> : (
          <>
            <input className="find picker-find" placeholder="Find a country, city or airline" value={search} onChange={(e) => setSearch(e.target.value)} autoFocus />
            <RouteTree routes={routes} search={search} marked={new Set(state.rows.map((row) => row.route))} leaf={(route) => (
              <button className="tree-pick" onClick={() => add(route.route)} title={kind === "Edit a route" ? "Edit this route" : "Switch this route off"}>
                <b>{route.airline}</b><small>{route.seats_per_day} seats/day · {route.days_per_week} days a week</small>
              </button>
            )} />
            <p className="muted">{kind === "Edit a route" ? "Open a country, then a city, and pick the airline: its settings open next." : "Open a country, then a city, and pick the airline: it stops flying over the whole window; narrow the dates in its settings."}</p>
          </>
        )}
      </div>
    </div>
  );
}
