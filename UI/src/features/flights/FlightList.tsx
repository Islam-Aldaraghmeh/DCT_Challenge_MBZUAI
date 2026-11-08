import { useState } from "react";
import { useScenario } from "../../state/ScenarioContext";
import { rowProblem } from "../../state/scenario";
import { Button } from "../../components/ui/Button";
import { SaveLoad } from "../../components/SaveLoad";
import { RouteRow } from "./RouteRow";
import { FlightSettings } from "./FlightSettings";
import { AddChange } from "./AddFlights";
import { AllRoutes } from "./AllRoutes";
import { HistoryList } from "./HistoryList";
import { useUndoKeys } from "./UndoRedo";
import { countryFacts, groupByRegion, useCountries, useRoutes } from "./useRoutes";
import "./flights.css";

type Tab = "changed" | "all" | "history";

/** The left panel: the planner's flight changes (one card each, click for its settings), every current route, or the
 *  history of changes (undo / redo / go back to a point).
 *  The list scrolls inside a fixed window; Run simulation stays fixed at the bottom. */
export function FlightList() {
  const { state, run, isStale } = useScenario();
  const routes = useRoutes();
  const countries = useCountries();
  const [tab, setTab] = useState<Tab>("changed");
  const [adding, setAdding] = useState(false);
  const [search, setSearch] = useState("");
  useUndoKeys();

  const shownRows = state.rows.filter((row) => `${row.city} ${row.country} ${row.airline}`.toLowerCase().includes(search.toLowerCase()));
  const groups = groupByRegion(shownRows.map((row) => ({ ...row, region: countryFacts(row.country, countries, row.region).region })));
  const hasEdits = state.rows.some((row) => row.on);
  const broken = state.rows.filter((row) => row.on && rowProblem(row, state.window)).length;
  const editing = state.rows.find((row) => row.id === state.editingRow);

  return (
    <section className="flights">
      <div className="flights-head">
        <h2>Scenario</h2>
        <Button onClick={() => setAdding(true)}>+ Add a change</Button>
      </div>
      <div className="tabs">
        <button className={`tab${tab === "changed" ? " on" : ""}`} onClick={() => setTab("changed")}>Changes ({state.rows.length})</button>
        <button className={`tab${tab === "all" ? " on" : ""}`} onClick={() => setTab("all")}>All routes ({routes.length})</button>
        <button className={`tab${tab === "history" ? " on" : ""}`} onClick={() => setTab("history")}>History ({state.history.entries.length - 1})</button>
        {tab !== "history" && <input className="find" placeholder="Find a route" value={search} onChange={(event) => setSearch(event.target.value)} />}
      </div>

      <div className="scroll">
        {tab === "history" ? (
          <HistoryList />
        ) : tab === "all" ? (
          <AllRoutes search={search} />
        ) : state.rows.length === 0 ? (
          <div className="empty">
            <h1>What if the flights change?</h1>
            <p>Try add a change and find out.</p>
            <Button onClick={() => setAdding(true)}>+ Add a change</Button>
          </div>
        ) : (
          <div className="list">
            <div className="col-head"><span>On</span><span>Change</span><span>Seats / day</span><span>Days / week</span><span>Dates</span></div>
            {groups.map(([region, rows]) => (
              <div key={region}>
                <div className="group">{region}<em>{rows.length} {rows.length === 1 ? "change" : "changes"}</em></div>
                {rows.map((row) => <RouteRow key={row.id} row={state.rows.find((r) => r.id === row.id)!} />)}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="run-bar">
        <SaveLoad />
        <span className="spacer" />
        {broken > 0 ? <span className="row-problem">Fix {broken === 1 ? "1 change" : `${broken} changes`} first</span>
          : isStale && state.result && <span className="muted">changes not run yet</span>}
        <Button onClick={run} disabled={!hasEdits || broken > 0 || state.running}>{state.running ? "Running…" : "Run simulation"}</Button>
      </div>

      {editing && <FlightSettings row={editing} />}
      {adding && <AddChange onClose={() => setAdding(false)} />}
    </section>
  );
}
