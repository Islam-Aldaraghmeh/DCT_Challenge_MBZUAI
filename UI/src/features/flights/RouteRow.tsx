import { useScenario } from "../../state/ScenarioContext";
import { newRouteSchedule, rowProblem, type FlightRow } from "../../state/scenario";
import { Switch } from "../../components/ui/Switch";
import { shortDate } from "../../lib/dates";
import { signed } from "../../lib/format";
import { countryFacts, noHotelDataNote, useCountries } from "./useRoutes";
import { WeekFlights } from "./WeekFlights";

const TAG: Record<string, string> = { edit_route: "EDIT", add_seats: "EDIT", remove: "OFF" };

/** One change card: on/off, route, its tag, seats per day, days per week, dates. Click the card for all its settings.
 *  A new route carries a small yellow "new route" box; a country without hotel data, a note under the card. */
export function RouteRow({ row }: { row: FlightRow }) {
  const { state, dispatch } = useScenario();
  const problem = rowProblem(row, state.window);
  const facts = countryFacts(row.country, useCountries(), row.region);
  const schedule = row.type === "new_route" ? newRouteSchedule(row) : null;
  const seats = row.type === "remove" ? "none" : schedule ? String(schedule.seats) : row.seatsChange !== undefined ? signed(row.seatsChange) : String(row.seats);
  return (
    <div className={`row${!row.on ? " off" : ""}`} onClick={() => dispatch({ type: "editRow", id: row.id })}>
      <span onClick={(event) => event.stopPropagation()}><Switch on={row.on} onChange={(on) => dispatch({ type: "updateRow", id: row.id, patch: { on } })} /></span>
      <span className="name">
        <b>{row.city}{row.isNew ? <span className="new-route">new route</span> : <span className="tag">{TAG[row.type]}</span>}</b>
        <span>{row.country} · {row.airline}</span>
      </span>
      <span className="num">{seats}</span>
      <span className="num">{schedule ? schedule.days : row.type === "edit_route" || (row.type === "remove" && row.weekdays.length === 7) ? "—" : row.weekdays.length}</span>
      <span className="dates-summary">{row.start ? shortDate(row.start).slice(0, -5) : "?"} → {row.end ? shortDate(row.end).slice(0, -5) : "?"}</span>
      {(row.type === "edit_route" || (row.type === "new_route" && row.extraFlights)) && <WeekFlights row={row} />}
      {facts.noHotelData && <span className="no-data-note">{noHotelDataNote(facts.region)}</span>}
      {problem && <span className="row-problem">{problem}</span>}
    </div>
  );
}
