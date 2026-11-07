import { useState } from "react";
import { useScenario } from "../../state/ScenarioContext";
import { changeRow } from "../../state/scenario";
import { Chip } from "../../components/ui/Chip";
import { Segmented } from "../../components/ui/Segmented";
import { NewRouteForm } from "./NewRouteForm";
import { REGION_ORDER, useRoutes } from "./useRoutes";

type Kind = "Edit a route" | "Switch a route off" | "New route";
const KINDS: Kind[] = ["Edit a route", "Switch a route off", "New route"];

/** The picker for one change: edit a current route (seats, days, dates), switch one off, or a new route.
 *  One click on a tile adds that change and opens its settings. */
export function AddChange({ onClose }: { onClose: () => void }) {
  const { state, dispatch } = useScenario();
  const routes = useRoutes();
  const [kind, setKind] = useState<Kind>("Edit a route");
  const [region, setRegion] = useState(REGION_ORDER[0]);
  const tiles = routes.filter((route) => route.region === region);

  const add = (name: string) => {
    const route = routes.find((r) => r.route === name)!;
    const row = changeRow(kind === "Switch a route off" ? "remove" : "edit_route", route, state.window);
    dispatch({ type: "addRow", row });
    onClose();
    dispatch({ type: "editRow", id: row.id });
  };

  return (
    <div className="picker" onClick={onClose}>
      <div className="pbox" onClick={(event) => event.stopPropagation()}>
        <div className="pbox-head"><h2>Add a change</h2><Segmented<Kind> options={KINDS} value={kind} onChange={setKind} /><button className="x" onClick={onClose}>✕ Close</button></div>
        {kind === "New route" ? <NewRouteForm onDone={onClose} onBack={() => setKind("Edit a route")} /> : (
          <>
            <div className="regions">{REGION_ORDER.map((name) => <Chip key={name} on={name === region} onClick={() => setRegion(name)}>{name}</Chip>)}</div>
            <div className="grid">
              {tiles.map((route) => (
                <button key={route.route} className="tile" onClick={() => add(route.route)}>
                  {route.city}<span>{route.country} · {route.airline} · {route.seats_per_day} seats/day</span>
                </button>
              ))}
            </div>
            <p className="muted">{kind === "Edit a route" ? "Pick a route: it starts at its current seats and days over the whole window, then its settings open." : "Pick a route: it stops flying over the whole window; narrow the dates in its settings."}</p>
          </>
        )}
      </div>
    </div>
  );
}
