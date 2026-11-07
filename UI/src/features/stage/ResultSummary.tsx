import type { ScenarioResponse } from "../../api/types";
import { signed } from "../../lib/format";

const title = (name: string) => name.toLowerCase().replace(/(^|\s)\S/g, (c) => c.toUpperCase());

/** The sentence, the total with its range, and one chip per route. */
export function ResultSummary({ result }: { result: ScenarioResponse }) {
  const markets = result.affected_nationalities.map(title).join(", ");
  return (
    <div className="summary">
      <p className="answer">
        Over the window the scenario {result.normal >= 0 ? "brings" : "removes"} <b>{signed(result.normal)}</b> hotel guests
        <span className="range"> (80% range {signed(result.low)} to {signed(result.high)})</span>
        {markets && <span className="muted">; {markets}</span>}.
      </p>
      <div className="cases">
        {result.by_route.map((route) => (
          <span key={route.route} className={`case ${route.normal >= 0 ? "e" : "w"}`}>{route.label} {signed(route.normal)}</span>
        ))}
        {result.provenance.others !== "not estimated" && <span className={`provenance ${result.provenance.others === "planner" ? "planner" : "assumed"}`}>other nationalities: {result.provenance.others}</span>}
        {result.others_not_tracked > 0 && <span className="muted">+{result.others_not_tracked} of nationalities the hotel data does not list</span>}
      </div>
    </div>
  );
}
