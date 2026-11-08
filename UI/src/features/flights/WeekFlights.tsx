import { useScenario } from "../../state/ScenarioContext";
import { NO_FLIGHTS, nextFlights, type FlightRow } from "../../state/scenario";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const LONG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

interface ButtonsProps {
  values: number[];                         // Mon..Sun
  onChange: (values: number[]) => void;
  big?: boolean;
  newRoute?: boolean;                       // a new route has no flights yet: 0 is "no flights", not "as now"
}

/** Seven buttons, Mon–Sun: each click adds a flight that weekday (+1, +2 … +5), then back to none. Right-click (or
 *  shift-click) takes one away. */
export function WeekButtons({ values, onChange, big, newRoute }: ButtonsProps) {
  const step = (day: number, back: boolean) => {
    const next = [...values];
    next[day] = nextFlights(values[day] ?? 0, back);
    onChange(next);
  };
  return (
    <span className={`week-flights${big ? " big" : ""}`} onClick={(event) => event.stopPropagation()}>
      {DAYS.map((name, day) => {
        const value = values[day] ?? 0;
        const flights = `${value} ${value === 1 ? "flight" : "flights"}`;
        const now = value === NO_FLIGHTS ? "no flights" : value === 0 ? (newRoute ? "no flights" : "as now") : newRoute ? flights : `+${flights}`;
        return (
          <button key={name} className={`wf${value > 0 ? " more" : value === NO_FLIGHTS ? " none" : ""}`}
            onClick={(event) => step(day, event.shiftKey)} onContextMenu={(event) => { event.preventDefault(); step(day, true); }}
            title={`${LONG[day]}: ${now}. Click to add a flight; right-click to subtract.`}
            aria-label={`${LONG[day]}: ${now}`}>
            <span className="wf-day">{name}</span>
            <b className="wf-n">{value === 0 ? "·" : value === NO_FLIGHTS ? "✕" : `+${value}`}</b>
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
