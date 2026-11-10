import { useState } from "react";
import { useScenario } from "../../state/ScenarioContext";
import { DEFAULT_SEATS_PER_FLIGHT, changeRow, newId, newRouteSchedule, rowProblem, type FlightRow } from "../../state/scenario";
import { Button } from "../../components/ui/Button";
import { Stepper } from "../../components/ui/Stepper";
import { WeekButtons } from "./WeekFlights";
import { REGION_ORDER, groupByRegion, knownCountry, noHotelDataNote, useCountries, useRoutes } from "./useRoutes";

/** A route that does not exist yet, in four quick steps: country (one click on a chip, or type a new one), city
 *  (its cities as chips, or type), airline (the ones already flying from there first, or type), and the flights per
 *  weekday with the seats per flight. A country new to the data also needs its region. */
export function NewRouteForm({ onDone, onBack }: { onDone: () => void; onBack: () => void }) {
  const { state, dispatch } = useScenario();
  const countries = useCountries();
  const routes = useRoutes();
  const [search, setSearch] = useState("");
  const [country, setCountry] = useState("");
  const [region, setRegion] = useState("");
  const [city, setCity] = useState("");
  const [airline, setAirline] = useState("Etihad Airways");
  const [flights, setFlights] = useState([1, 1, 1, 1, 1, 1, 1]);
  const [seatsPerFlight, setSeatsPerFlight] = useState(DEFAULT_SEATS_PER_FLIGHT);

  const known = knownCountry(country, countries);
  const isNewCountry = country !== "" && !known;
  const query = search.trim().toLowerCase();
  const matches = countries.filter((c) => c.country.toLowerCase().includes(query));
  const exact = knownCountry(search, countries);

  // airlines: the ones flying from this country first, then the most common in the data
  const popular = Object.entries(countries.flatMap((c) => c.airlines).reduce<Record<string, number>>((count, name) => ({ ...count, [name]: (count[name] ?? 0) + 1 }), {}))
    .sort((a, b) => b[1] - a[1]).map(([name]) => name).filter((name) => name !== "Private");   // private / charter flights are not a suggestion
  const airlines = [...new Set([...(known?.airlines ?? []), ...popular.slice(0, 4)])];

  const name = `${known?.country ?? country} | ${city.trim()} | ${airline.trim()}`;
  const existing = routes.find((route) => route.route === name);
  const draft: FlightRow = { id: "draft", type: "new_route", route: name, country: known?.country ?? country, city: city.trim(), airline: airline.trim(),
    seats: 0, weekdays: [], start: state.window.start, end: state.window.end, on: true, isNew: true, extraFlights: flights, seatsPerFlight };
  const schedule = newRouteSchedule(draft);
  const problem = rowProblem(draft, state.window);

  const pickCountry = (value: string) => { setCountry(value); setSearch(""); setCity(""); setRegion(""); };
  const add = () => {
    const row: FlightRow = { ...draft, id: newId(), seats: schedule.seats, weekdays: schedule.weekdays ?? [0, 1, 2, 3, 4, 5, 6], region: isNewCountry ? region : null };
    dispatch({ type: "addRow", row });
    onDone();
  };
  const editInstead = () => {
    const open = state.rows.find((row) => row.route === existing!.route && row.type === "edit_route");
    const row = open ?? changeRow("edit_route", existing!, state.window);
    if (!open) dispatch({ type: "addRow", row });
    onDone();
    dispatch({ type: "editRow", id: row.id });
  };

  return (
    <div className="newroute">
      <button className="link" onClick={onBack}>← Back to routes</button>

      <section className="nr-step">
        <h4>1 · Country</h4>
        {country ? (
          <p className="nr-picked"><b>{known?.country ?? country}</b>{known?.region && <span className="muted"> · {known.region}</span>}
            <button className="link" onClick={() => pickCountry("")}>change</button></p>
        ) : (
          <>
            <input className="find nr-find" placeholder="Type to find a country, or a new one" value={search} onChange={(e) => setSearch(e.target.value)} autoFocus />
            {groupByRegion(matches).map(([name, items]) => (
              <div key={name} className="nr-group"><span>{name}</span>
                {items.map((c) => <button key={c.country} className="chip nr-country" onClick={() => pickCountry(c.country)}>{c.country}</button>)}
              </div>
            ))}
            {query && !exact && <button className="chip nr-new" onClick={() => pickCountry(search.trim())}>Use “{search.trim()}” (not in our data)</button>}
          </>
        )}
        {isNewCountry && (
          <div className="nr-group"><span>Region it belongs to</span>
            {REGION_ORDER.map((name) => <button key={name} className={`chip${region === name ? " on" : ""}`} onClick={() => setRegion(name)}>{name}</button>)}
          </div>
        )}
        {isNewCountry ? <p className="no-data-note">No flights from {country} in our data. {noHotelDataNote(region || null)}.</p>
          : known && !known.market ? <p className="no-data-note">{noHotelDataNote(known.region)}.</p> : null}
      </section>

      {country && (
        <section className="nr-step">
          <h4>2 · City</h4>
          <div className="nr-group">
            {(known?.cities ?? []).map((c) => <button key={c} className={`chip${city === c ? " on" : ""}`} onClick={() => setCity(c)}>{c}</button>)}
            {/* a city can always be typed: a country without flights has no chips, and a new city on a known country is a new route too */}
            <input className="find nr-other" placeholder={known?.cities.length ? "Another city" : "Type the city"} value={known?.cities.includes(city) ? "" : city} onChange={(e) => setCity(e.target.value)} />
          </div>
        </section>
      )}

      {country && city.trim() && (
        <section className="nr-step">
          <h4>3 · Airline</h4>
          <div className="nr-group">
            {airlines.map((a) => <button key={a} className={`chip${airline === a ? " on" : ""}`} onClick={() => setAirline(a)}>{a}</button>)}
            <input className="find nr-other" placeholder="Another airline" value={airlines.includes(airline) ? "" : airline} onChange={(e) => setAirline(e.target.value)} />
          </div>
          {existing && (
            <p className="no-data-note">{existing.city} on {existing.airline} already flies ({existing.seats_per_day} seats a day).{" "}
              <button className="link" onClick={editInstead}>Edit that route instead</button></p>
          )}
        </section>
      )}

      {country && city.trim() && airline.trim() && !existing && (
        <section className="nr-step">
          <h4>4 · Flights</h4>
          <WeekButtons values={flights} onChange={setFlights} big newRoute />
          <small className="muted">Right click to subtract</small>
          <div className="nr-seats"><span>Seats per flight</span><Stepper value={seatsPerFlight} step={10} min={10} onChange={setSeatsPerFlight} label="Seats per flight" />
            <span className="muted">{schedule.days > 0 && !schedule.uneven ? `${schedule.flightsPerDay * schedule.days} flights a week · ${schedule.seats} seats on each flying day` : ""}</span></div>
          {problem && <p className="row-problem">{problem}</p>}
        </section>
      )}

      <Button onClick={add} disabled={!country || !city.trim() || !airline.trim() || Boolean(existing) || (isNewCountry && !region) || Boolean(problem)}>Add this route</Button>
    </div>
  );
}
