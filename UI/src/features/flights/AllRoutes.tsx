import { useScenario } from "../../state/ScenarioContext";
import { changeRow } from "../../state/scenario";
import { RouteTree } from "./RouteTree";
import { useRoutes } from "./useRoutes";

/** Every route flying in the window as region → country → city → airline: click the airline for the route's card,
 *  + to edit it in the scenario. */
export function AllRoutes({ search }: { search: string }) {
  const { state, dispatch } = useScenario();
  const routes = useRoutes();
  const changed = new Set(state.rows.map((row) => row.route));

  const add = (name: string) => {
    const existing = state.rows.find((r) => r.route === name && r.type === "edit_route");
    if (existing) { dispatch({ type: "editRow", id: existing.id }); return; }      // already in the scenario: open its card
    const route = routes.find((r) => r.route === name)!;
    const row = changeRow("edit_route", route, state.window);
    dispatch({ type: "addRow", row });
    dispatch({ type: "editRow", id: row.id });
  };

  return (
    <div className="allv">
      <RouteTree routes={routes} search={search} marked={changed} leaf={(route) => (
        <>
          <button className="link tree-name" onClick={() => dispatch({ type: "openRoute", route: route.route })} title="Open this route's card">{route.airline}</button>
          <small>{route.seats_per_day} seats/day · {route.guests_per_100_seats} hotel guests per 100 seats</small>
          <button className="plus" onClick={() => add(route.route)} title="Edit this route in the scenario">+</button>
        </>
      )} />
    </div>
  );
}
