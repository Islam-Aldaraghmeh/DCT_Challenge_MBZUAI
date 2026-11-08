import { useScenario } from "../../state/ScenarioContext";
import { rowProblem, type FlightRow } from "../../state/scenario";
import type { Others } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Stepper } from "../../components/ui/Stepper";
import { PercentInput } from "../../components/ui/PercentInput";
import { Switch } from "../../components/ui/Switch";
import { WEEKDAYS } from "../../lib/dates";
import { pct } from "../../lib/format";
import { countryFacts, noHotelDataNote, useCountries, useRoutes } from "./useRoutes";
import { WeekFlights } from "./WeekFlights";
import { DEFAULT_SEATS_PER_FLIGHT } from "../../state/scenario";

const OTHERS: { key: Others; label: string; text: string }[] = [
  { key: "region", label: "Region estimate", text: "Other nationalities on these flights counted at the region's median conversion rate, spread by the country's resident mix (assumed)." },
  { key: "rate", label: "My own rate", text: "Hotel check-ins per non-own passenger, your number (planner)." },
  { key: "none", label: "Not counted", text: "Own nationality only, measured rates." },
];

/** The pop-up with every setting of one flight: on/off, seats, days, dates, the two rates, other nationalities. */
export function FlightSettings({ row }: { row: FlightRow }) {
  const { state, dispatch } = useScenario();
  const routes = useRoutes();
  const usual = routes.find((route) => route.route === row.route);
  const facts = countryFacts(row.country, useCountries(), row.region);
  const override = state.overrides[row.route] ?? {};
  const others = override.others ?? "none";
  const update = (patch: Partial<FlightRow>) => dispatch({ type: "updateRow", id: row.id, patch });
  const close = () => dispatch({ type: "editRow", id: null });
  const problem = rowProblem(row, state.window);
  const notDaily = usual && usual.days_per_week < 6.9 && row.type === "edit_route";

  const toggleDay = (day: number) => {
    const weekdays = row.weekdays.includes(day) ? row.weekdays.filter((d) => d !== day) : [...row.weekdays, day].sort();
    if (weekdays.length > 0) update({ weekdays });
  };
  const setRate = (key: "load_factor" | "p2p_share", value: string) =>
    dispatch({ type: "setOverride", route: row.route, override: { [key]: value === "" ? undefined : Number(value) / 100 } });

  return (
    <div className="picker" onClick={close}>
      <div className="pbox settings" onClick={(event) => event.stopPropagation()}>
        <div className="pbox-head">
          <div>
            <h2>{row.city}{row.isNew && <span className="new-route">new route</span>}</h2>
            <p className="muted">{row.country} · {row.airline}</p>
            {facts.noHotelData && <p className="no-data-note">{noHotelDataNote(facts.region)}</p>}
          </div>
          <Switch on={row.on} onChange={(on) => update({ on })} />
          <button className="x" onClick={close}>✕ Close</button>
        </div>

        {row.type !== "remove" && row.seatsChange !== undefined && (
          <div className="dl"><span>Change in seats per day</span>
            <span className="slider-row"><Stepper value={row.seatsChange} step={10} min={-(usual?.seats_per_day ?? 0)} onChange={(seatsChange) => update({ seatsChange })} />
              <small>{usual ? `Now ${usual.seats_per_day} seats a day` : ""}</small></span>
          </div>
        )}
        {notDaily && (
          <p className="no-data-note">This route flies about {usual.days_per_week} days a week, but the data does not say which days. A change in seats per
            day is applied to every day, so days it does not fly now would gain flights too. To add flights on chosen days, use Extra flights below.</p>
        )}
        {row.type !== "remove" && row.seatsChange === undefined && !(row.type === "new_route" && row.extraFlights) && (
          <div className="dl"><span>Seats per day</span>
            <span className="slider-row"><Stepper value={row.seats} step={10} min={0} onChange={(seats) => update({ seats })} />
              <small>{row.isNew ? "A new route: its total seats" : usual ? `Now ${usual.seats_per_day} a day; more seats fill at 93% of the route's rate, fewer lose passengers in proportion` : ""}</small></span>
          </div>
        )}
        {row.type === "edit_route" || (row.type === "new_route" && row.extraFlights) ? (
          <>
            <div className="dl top"><span>{row.type === "new_route" ? "Flights" : "Extra flights"}</span>
              <span className="wf-block">
                <WeekFlights row={row} big />
                <small>Right click to subtract</small>
              </span>
            </div>
            <div className="dl"><span>Seats per flight</span>
              <span className="slider-row"><Stepper value={row.seatsPerFlight ?? DEFAULT_SEATS_PER_FLIGHT} step={10} min={10} onChange={(seatsPerFlight) => update({ seatsPerFlight })} />
                <small>Your number: the data has no aircraft sizes. About 180 for a narrow-body, 300 for a wide-body.</small></span>
            </div>
          </>
        ) : (
          <div className="dl"><span>Days</span>
            <span className="days">{WEEKDAYS.map((label, day) => (
              <button key={day} className={row.weekdays.includes(day) ? "on" : ""} onClick={() => toggleDay(day)}>{label}</button>
            ))}</span>
          </div>
        )}
        <div className="dl"><span>Dates</span>
          <span className="dates">
            <input type="date" value={row.start} min={state.window.start} max={state.window.end} onChange={(e) => update({ start: e.target.value })} />
            <span>→</span>
            <input type="date" value={row.end} min={state.window.start} max={state.window.end} onChange={(e) => update({ end: e.target.value })} />
          </span>
        </div>
        {problem && <p className="row-problem">{problem}</p>}

        {row.type !== "remove" && (
          <>
            <div className="dl"><span>Seats filled</span>
              <span className="slider-row">
                <input type="range" min={30} max={100} value={Math.round((override.load_factor ?? usual?.seats_filled ?? 0.8) * 100)} onChange={(e) => setRate("load_factor", e.target.value)} />
                <PercentInput value={override.load_factor ?? usual?.seats_filled ?? 0.8} min={30} max={100} label="Seats filled" onChange={(v) => setRate("load_factor", String(v))} />
                <small>{usual ? `Usual for this route: ${pct(usual.seats_filled)}` : "New route: the model's cold-start forecast"}{override.load_factor !== undefined && <em className="provenance planner">planner</em>}</small>
              </span>
            </div>
            <div className="dl"><span>Stay in Abu Dhabi</span>
              <span className="slider-row">
                <input type="range" min={0} max={100} value={Math.round((override.p2p_share ?? usual?.stay_share ?? 0.5) * 100)} onChange={(e) => setRate("p2p_share", e.target.value)} />
                <PercentInput value={override.p2p_share ?? usual?.stay_share ?? 0.5} min={0} max={100} label="Stay in Abu Dhabi" onChange={(v) => setRate("p2p_share", String(v))} />
                <small>{usual ? `Usual for this route: ${pct(usual.stay_share)}` : "New route: the model's cold-start forecast"}{override.p2p_share !== undefined && <em className="provenance planner">planner</em>}</small>
              </span>
            </div>
            <div className="dl top"><span>Other nationalities</span>
              <span className="choices">
                {OTHERS.map((choice) => (
                  <label key={choice.key} className={others === choice.key ? "on" : ""}>
                    <input type="radio" checked={others === choice.key} onChange={() => dispatch({ type: "setOverride", route: row.route, override: { others: choice.key } })} />
                    <b>{choice.label}</b><small>{choice.text}</small>
                  </label>
                ))}
                {others === "rate" && (
                  <span className="slider-row">
                    <input type="range" min={0} max={50} value={Math.round((override.other_rate ?? 0.1) * 100)} onChange={(e) => dispatch({ type: "setOverride", route: row.route, override: { other_rate: Number(e.target.value) / 100 } })} />
                    <PercentInput value={override.other_rate ?? 0.1} min={0} max={50} label="Other-nationality rate" onChange={(v) => dispatch({ type: "setOverride", route: row.route, override: { other_rate: v / 100 } })} />
                    <small>check-ins per 100 non-own passengers (reference research measured about 10, range 0 to 22)</small>
                  </span>
                )}
              </span>
            </div>
          </>
        )}

        <div className="pfoot">
          <button className="link danger" onClick={() => dispatch({ type: "removeRow", id: row.id })}>Remove this flight</button>
          <span className="spacer" />
          <Button onClick={close}>Done</Button>
        </div>
      </div>
    </div>
  );
}
