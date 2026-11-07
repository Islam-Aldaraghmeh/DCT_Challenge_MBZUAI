import { useScenario } from "../../state/ScenarioContext";
import type { FlightRow } from "../../state/scenario";
import { Switch } from "../../components/ui/Switch";
import { shortDate } from "../../lib/dates";
import { signed } from "../../lib/format";

const TAG: Record<string, string> = { edit_route: "EDIT", add_seats: "EDIT", remove: "OFF", new_route: "NEW" };

/** One change card: on/off, route, its tag, seats per day, days per week, dates. Click the card for all its settings. */
export function RouteRow({ row }: { row: FlightRow }) {
  const { dispatch } = useScenario();
  const seats = row.type === "remove" ? "none" : row.seatsChange !== undefined ? signed(row.seatsChange) : String(row.seats);
  return (
    <div className={`row${!row.on ? " off" : ""}`} onClick={() => dispatch({ type: "editRow", id: row.id })}>
      <span onClick={(event) => event.stopPropagation()}><Switch on={row.on} onChange={(on) => dispatch({ type: "updateRow", id: row.id, patch: { on } })} /></span>
      <span className="name">
        <b>{row.city}<span className="tag">{TAG[row.type]}</span></b>
        <span>{row.country} · {row.airline}</span>
      </span>
      <span className="num">{seats}</span>
      <span className="num">{row.type === "remove" ? "—" : row.weekdays.length}</span>
      <span className="dates-summary">{shortDate(row.start).slice(0, -5)} → {shortDate(row.end).slice(0, -5)}</span>
    </div>
  );
}
