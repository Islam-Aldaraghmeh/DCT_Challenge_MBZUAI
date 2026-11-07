import { useState } from "react";
import { useScenario } from "../../state/ScenarioContext";
import { newId, type FlightRow } from "../../state/scenario";
import { Button } from "../../components/ui/Button";
import { REGION_ORDER, knownCountry, noHotelDataNote, useCountries } from "./useRoutes";

/** A route that does not exist yet: country (known or new), city, airline, seats. A country new to the data
 *  also needs its region, so the card can be grouped there (the data has none to give). */
export function NewRouteForm({ onDone, onBack }: { onDone: () => void; onBack: () => void }) {
  const { state, dispatch } = useScenario();
  const countries = useCountries();
  const [country, setCountry] = useState("");
  const [region, setRegion] = useState("");
  const [city, setCity] = useState("");
  const [airline, setAirline] = useState("Etihad Airways");
  const [seats, setSeats] = useState(180);
  const known = knownCountry(country, countries);
  const isNewCountry = country.trim() !== "" && countries.length > 0 && !known;

  const add = () => {
    const name = known?.country ?? country.trim();          // the data's spelling: "kuwait" would be a new country
    const row: FlightRow = { id: newId(), type: "new_route", route: `${name} | ${city.trim()} | ${airline.trim()}`, country: name,
      city: city.trim(), airline: airline.trim(), seats, weekdays: [0, 1, 2, 3, 4, 5, 6], start: state.window.start,
      end: state.window.end, on: true, isNew: true, region: isNewCountry ? region : null };
    dispatch({ type: "addRow", row });
    onDone();
    dispatch({ type: "editRow", id: row.id });
  };

  return (
    <div className="newroute">
      <button className="link" onClick={onBack}>← Back to routes</button>
      <h3>Any other city</h3>
      <div className="fields">
        <label>Country<input list="countries" value={country} onChange={(e) => setCountry(e.target.value)} placeholder="Type a country" />
          <datalist id="countries">{countries.map((c) => <option key={c.country} value={c.country} />)}</datalist></label>
        {isNewCountry && (
          <label>Region it belongs to<select value={region} onChange={(e) => setRegion(e.target.value)}>
            <option value="" disabled>Pick a region</option>
            {REGION_ORDER.map((name) => <option key={name} value={name}>{name}</option>)}
          </select></label>
        )}
        <label>City<input list="cities" value={city} onChange={(e) => setCity(e.target.value)} placeholder="Type a city" />
          <datalist id="cities">{known?.cities.map((c) => <option key={c} value={c} />)}</datalist></label>
        <label>Airline<input list="airlines" value={airline} onChange={(e) => setAirline(e.target.value)} />
          <datalist id="airlines">{[...new Set(countries.flatMap((c) => c.airlines))].sort().map((a) => <option key={a} value={a} />)}</datalist></label>
        <label>Seats per day<input type="number" value={seats} min={10} step={10} onChange={(e) => setSeats(Number(e.target.value))} /></label>
      </div>
      {isNewCountry ? (
        <p className="no-data-note">No flights from {country.trim()} in our data. {noHotelDataNote(region || null)}.</p>
      ) : known && !known.market ? (
        <p className="no-data-note">{noHotelDataNote(known.region)}.</p>
      ) : null}
      <Button onClick={add} disabled={!country.trim() || !city.trim() || !airline.trim() || (isNewCountry && !region)}>Add this route</Button>
    </div>
  );
}
