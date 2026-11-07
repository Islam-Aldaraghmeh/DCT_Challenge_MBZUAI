import { useState } from "react";
import { useScenario } from "../../state/ScenarioContext";
import { newId, type FlightRow } from "../../state/scenario";
import { Button } from "../../components/ui/Button";
import { useCountries } from "./useRoutes";

/** A route that does not exist yet: country (known or new), city, airline, seats. */
export function NewRouteForm({ onDone, onBack }: { onDone: () => void; onBack: () => void }) {
  const { state, dispatch } = useScenario();
  const countries = useCountries();
  const [country, setCountry] = useState("");
  const [city, setCity] = useState("");
  const [airline, setAirline] = useState("Etihad Airways");
  const [seats, setSeats] = useState(180);
  const known = countries.find((c) => c.country === country);

  const add = () => {
    const row: FlightRow = { id: newId(), type: "new_route", route: `${country} | ${city} | ${airline}`, country, city, airline, seats,
      weekdays: [0, 1, 2, 3, 4, 5, 6], start: state.window.start, end: state.window.end, on: true, isNew: true };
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
        <label>City<input list="cities" value={city} onChange={(e) => setCity(e.target.value)} placeholder="Type a city" />
          <datalist id="cities">{known?.cities.map((c) => <option key={c} value={c} />)}</datalist></label>
        <label>Airline<input list="airlines" value={airline} onChange={(e) => setAirline(e.target.value)} />
          <datalist id="airlines">{[...new Set(countries.flatMap((c) => c.airlines))].sort().map((a) => <option key={a} value={a} />)}</datalist></label>
        <label>Seats per day<input type="number" value={seats} min={10} step={10} onChange={(e) => setSeats(Number(e.target.value))} /></label>
      </div>
      <p className="muted">
        {country && !known ? `No flights from ${country} in our data: the forecast uses the model's cold-start path and the region's conversion rate, with a wider range.`
          : known && !known.market ? `${country} has flights but no hotel data: its conversion rate is borrowed from its region.`
          : "A new route is forecast by the model's cold-start path; it opens at its level from day one."}
      </p>
      <Button onClick={add} disabled={!country || !city || !airline}>Add this route</Button>
    </div>
  );
}
