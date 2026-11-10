import { useScenario } from "../../state/ScenarioContext";
import { NO_FLIGHTS, type FlightRow } from "../../state/scenario";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const LONG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

interface ButtonsProps {
  values: number[];                         // Mon..Sun
  onChange: (values: number[]) => void;
  big?: boolean;
  newRoute?: boolean;                       // a new route has no flights yet: 0 is "no flights", not "as now"
}

/** The flight schedule: seven yes / no toggles, Mon–Sun. On a route that flies now, "no" stops it flying that weekday
 *  (yes = as now). On a new route, "yes" is one flight that weekday. */
export function WeekButtons({ values, onChange, big, newRoute }: ButtonsProps) {
  const flies = (value: number) => (newRoute ? value > 0 : value !== NO_FLIGHTS);
  const toggle = (day: number) => {
    const next = [...values];
    next[day] = flies(values[day] ?? 0) ? (newRoute ? 0 : NO_FLIGHTS) : newRoute ? 1 : 0;
    onChange(next);
  };
  return (
    <span className={`week-flights${big ? " big" : ""}`} onClick={(event) => event.stopPropagation()}>
      {DAYS.map((name, day) => {
        const yes = flies(values[day] ?? 0);
        return (
          <button key={name} className={`wf ${yes ? "yes" : "no"}`} onClick={() => toggle(day)} aria-pressed={yes}
            title={`${LONG[day]}: ${yes ? "flies" : "does not fly"}. Click to switch.`} aria-label={`${LONG[day]}: ${yes ? "yes" : "no"}`}>
            <span className="wf-day">{name}</span>
            <b className="wf-n">{yes ? "Yes" : "No"}</b>
          </button>
        );
      })}
    </span>
  );
}

/** The buttons for a change card: an edit's extra flights, or a new route's flights. Only the days touched change. */
export function WeekFlights({ row, big }: { row: FlightRow; big?: boolean }) {
  const { dispatch } = useScenario();
  return (
    <WeekButtons values={row.extraFlights ?? [0, 0, 0, 0, 0, 0, 0]} big={big} newRoute={row.type === "new_route"}
      onChange={(extraFlights) => dispatch({ type: "updateRow", id: row.id, patch: { extraFlights } })} />
  );
}
