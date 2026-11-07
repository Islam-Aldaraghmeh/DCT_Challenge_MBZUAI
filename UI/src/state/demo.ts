/** The demo scenario: Etihad Kuwait and Moscow each edited to +100 seats a day, September to November. Loaded with ?demo. */
import { newId, type FlightRow } from "./scenario";

export function demoRows(): FlightRow[] {
  const common = { type: "edit_route" as const, seats: 0, seatsChange: 100, weekdays: [0, 1, 2, 3, 4, 5, 6], start: "2025-09-01", end: "2025-11-30", on: true, isNew: false };
  return [
    { id: newId(), route: "Kuwait | Kuwait | Etihad Airways", country: "Kuwait", city: "Kuwait", airline: "Etihad Airways", ...common },
    { id: newId(), route: "Russian Federation | Moscow | Etihad Airways", country: "Russian Federation", city: "Moscow", airline: "Etihad Airways", ...common },
  ];
}
