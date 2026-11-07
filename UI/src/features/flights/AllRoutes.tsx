import { useScenario } from "../../state/ScenarioContext";
import { changeRow } from "../../state/scenario";
import { groupByRegion, useRoutes } from "./useRoutes";

/** Every route flying in the window, by region: click the name for its card, + to edit it in the scenario. */
export function AllRoutes({ search }: { search: string }) {
  const { state, dispatch } = useScenario();
  const routes = useRoutes().filter((route) => `${route.city} ${route.country} ${route.airline}`.toLowerCase().includes(search.toLowerCase()));
  const maxDays = 7;
  const changed = new Set(state.rows.map((row) => row.route));

  const add = (name: string) => {
    const route = routes.find((r) => r.route === name)!;
    const row = changeRow("edit_route", route, state.window);
    dispatch({ type: "addRow", row });
    dispatch({ type: "editRow", id: row.id });
  };

  return (
    <div className="allv">
      <p className="allsum"><b>{routes.length} routes</b> · bar = days per week · number = hotel guests per 100 seats</p>
      {groupByRegion(routes).map(([region, items]) => (
        <div key={region} className="rg">
          <div className="rgh">{region}<em>{items.length} routes</em></div>
          <div className="chips">
            {items.map((route) => (
              <div key={route.route} className={`rchip${changed.has(route.route) ? " ch" : ""}`}>
                <button className="link" onClick={() => dispatch({ type: "openRoute", route: route.route })}>{route.city}<small> · {route.airline}</small></button>
                <i><em style={{ width: `${(100 * route.days_per_week) / maxDays}%` }} /></i>
                <span><small>{route.guests_per_100_seats} / 100 seats</small><button className="plus" onClick={() => add(route.route)}>+</button></span>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
