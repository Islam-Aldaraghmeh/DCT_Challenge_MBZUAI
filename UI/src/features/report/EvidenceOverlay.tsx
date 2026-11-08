import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { Edit, PrecedentsResponse, RevealResponse, RouteInfo, ScenarioResponse, TrustResponse, WhyResponse } from "../../api/types";
import { Overlay } from "../../components/Overlay";
import { useScenario } from "../../state/ScenarioContext";
import { toRequest, type FlightRow } from "../../state/scenario";
import { shortDate } from "../../lib/dates";
import { pct, signed } from "../../lib/format";
import { useRoutes } from "../flights/useRoutes";
import { RevealChart } from "./RevealChart";
import { NationalityPie } from "./NationalityPie";
import "./report.css";

/** The edit that best stands for one change card (for its closest past route changes): its biggest seat addition, else
 *  its switch-off, else the plain edit. */
function mainEdit(row: FlightRow, state: Parameters<typeof toRequest>[0]): Edit | undefined {
  const edits = toRequest({ ...state, rows: [row] }).edits;
  const adds = edits.filter((e) => e.type === "add_seats").sort((a, b) => (b.seats ?? 0) - (a.seats ?? 0));
  return adds[0] ?? edits.find((e) => e.type === "remove") ?? edits[edits.length - 1];
}

/** A factor's part in the gap between two routes, in words: which route it favours and how strongly. */
function effectText(effect: number) {
  const size = Math.abs(effect) >= 100 ? "strongly" : Math.abs(effect) >= 30 ? "clearly" : "slightly";
  return effect >= 0 ? `${size} favours this route` : `${size} favours the other route`;
}
const factorValue = (factor: string, value: number) => (factor === "conversion rate" ? value.toFixed(2) : pct(value));

const MODEL: Record<string, string> = { flights: "Passengers on the flights", guests: "Hotel guests in house", "hotel arrivals (international)": "Hotel arrivals (international)" };
const LEVEL = (level: string) => level.replace(" x ", " per ").replace("all routes", "all routes together").replace(/^all /, "all markets ");

/** Evidence: how the model got its numbers. Per changed route, the inputs it used and the result; why the route
 *  brings more or fewer guests per seat than another; the closest real route changes and what happened; how accurate
 *  the models were in back-tests; and the forecast against what actually happened. */
export function EvidenceOverlay({ result, onClose }: { result: ScenarioResponse; onClose: () => void }) {
  const { state } = useScenario();
  const routes = useRoutes();
  const [why, setWhy] = useState<Record<string, WhyResponse | string>>({});
  const [precedents, setPrecedents] = useState<Record<string, PrecedentsResponse>>({});
  const [trust, setTrust] = useState<TrustResponse | null>(null);
  const [reveal, setReveal] = useState<RevealResponse | null>(null);

  const rows = state.rows.filter((row) => row.on);
  const existing = rows.filter((row) => row.type !== "new_route" && routes.some((r) => r.route === row.route));
  const rowsKey = rows.map((r) => r.id).join("|");

  useEffect(() => {
    api.trust().then(setTrust).catch(() => setTrust(null));
    api.reveal("all", "week").then(setReveal).catch(() => setReveal(null));
  }, []);
  useEffect(() => {
    for (const row of existing) {
      const versus = existing.length === 2 ? existing.find((other) => other.route !== row.route)?.route : undefined;
      api.why(row.route, versus).then((w) => setWhy((now) => ({ ...now, [row.route]: w }))).catch((e) => setWhy((now) => ({ ...now, [row.route]: String(e.message ?? e) })));
    }
    for (const row of rows) {
      const edit = mainEdit(row, state);
      if (edit) api.precedents(edit).then((p) => setPrecedents((now) => ({ ...now, [row.id]: p }))).catch(() => undefined);
    }
  }, [rowsKey, routes.length]);   // rows are read through rowsKey

  const facts = (route: string): RouteInfo | undefined => routes.find((r) => r.route === route);
  const keyTrust = trust?.rows.filter((r) => ["flights|route x week", "guests|all x month", "hotel arrivals (international)|nationality x month"].includes(`${r.model}|${r.level}`)) ?? [];

  return (
    <Overlay title="Evidence" subtitle="How the model got these numbers, and how far to trust them" onClose={onClose}>
      <section>
        <h3>How a change becomes hotel guests</h3>
        <div className="chain">
          <div><b>Seats you add</b><span>per flying day, on the days and dates you chose</span></div>
          <i>→</i>
          <div><b>Passengers staying in Abu Dhabi</b><span>seats × seats filled × share staying (the route's own forecast); added seats fill at 93% of that</span></div>
          <i>→</i>
          <div><b>Hotel guests</b><span>passengers × the conversion rate of their nationality × the season, checking in that day or the next</span></div>
        </div>
      </section>

      <section>
        <h3>Whose guests they are</h3>
        <p className="muted">Each route brings guests of its own country's nationality (others only where a change counts them), so the split follows the routes you changed.</p>
        <NationalityPie series={result.views.find((v) => v.period === "month" && v.breakdown === "nationality")?.series ?? []} />
      </section>

      {rows.map((row) => {
        const info = facts(row.route);
        const total = result.by_route.find((r) => r.route === row.route);
        const w = why[row.route];
        const p = precedents[row.id];
        const override = state.overrides[row.route] ?? {};
        return (
          <section key={row.id} className="ev-route">
            <h3>{row.city} · {row.airline}{total && <span className={`ev-total ${total.normal < 0 ? "bad" : "good"}`}>{signed(total.normal)} <small>({signed(total.low)} to {signed(total.high)})</small></span>}</h3>

            {info ? (
              <div className="tiles">
                <div className="tile"><span>Seats filled</span><b>{pct(override.load_factor ?? info.seats_filled)}</b><em className={`provenance ${override.load_factor !== undefined ? "planner" : "modelled"}`}>{override.load_factor !== undefined ? "planner" : "modelled"}</em></div>
                <div className="tile"><span>Stay in Abu Dhabi</span><b>{pct(override.p2p_share ?? info.stay_share)}</b><em className={`provenance ${override.p2p_share !== undefined ? "planner" : "modelled"}`}>{override.p2p_share !== undefined ? "planner" : "modelled"}</em></div>
                <div className="tile"><span>Hotel guests per 100 seats</span><b>{info.guests_per_100_seats}</b><em>rank {info.rank} of {routes.length} routes</em></div>
                <div className="tile"><span>Flies now</span><b>{info.days_per_week} days a week</b><em>{info.seats_per_day} seats a day</em></div>
              </div>
            ) : (
              <p className="muted">A new route: forecast by the model's path for routes it has never seen, at 87% of a comparable route (183 real launches), range 0.5–1.6x.</p>
            )}

            {typeof w === "object" && (
              <div className="ev-why">
                <p><b>Why:</b> {w.sentence}</p>
                <table className="report-table">
                  <thead><tr><th>Factor</th><th>This route</th><th>{w.versus.split(" | ")[1]} · {w.versus.split(" | ")[2]}</th><th>Effect</th><th>Would swap the order alone?</th></tr></thead>
                  <tbody>{w.factors.map((f) => (
                    <tr key={f.factor}><td>{f.factor}</td><td>{factorValue(f.factor, f.route_value)}</td><td>{factorValue(f.factor, f.versus_value)}</td>
                      <td className={f.effect_pct >= 0 ? "good" : "bad"}>{effectText(f.effect_pct)}</td><td>{f.flips ? "yes" : "no"}</td></tr>
                  ))}</tbody>
                </table>
              </div>
            )}

            {p && (
              <div>
                <p><b>Closest real route changes</b> <span className="muted">(8 weeks after vs before, season removed)</span></p>
                <table className="report-table">
                  <thead><tr><th>Country</th><th>Date</th><th>Change</th><th>Passengers a day</th><th>Hotel arrivals a day</th><th>Moved the same way?</th></tr></thead>
                  <tbody>{p.precedents.map((e) => (
                    <tr key={`${e.country}-${e.date}`}><td>{e.country}</td><td>{shortDate(e.date)}</td><td>{e.kind}</td><td>{signed(e.passengers_per_day)}</td><td>{signed(e.arrivals_per_day)} <small>± {e.standard_error}</small></td><td className={e.agrees ? "good" : "muted"}>{e.agrees ? "yes" : "not clearly"}</td></tr>
                  ))}</tbody>
                </table>
                <p className="muted">Across all 107 real route changes: about {p.pooled_rate_per_100} hotel arrivals per 100 passengers (range {p.pooled_low}–{p.pooled_high}).</p>
              </div>
            )}
          </section>
        );
      })}

      <section>
        <h3>Why a result can look unexpected</h3>
        <ul className="report-list">
          <li><b>Season.</b> A winter passenger from Europe or Russia brings 2–3 times the hotel guests of a summer one; Gulf and Asian markets barely change.</li>
          <li><b>Who stays.</b> Most Etihad passengers connect onward (about a quarter stay in Abu Dhabi); most low-cost passengers stay.</li>
          <li><b>Own nationality only.</b> A London flight counts British guests; an Indian resident of London is not counted unless you switch on other nationalities.</li>
          <li><b>Months a route does not fly.</b> Extra seats in a month with no flights have no rate to fill at, so they add nothing.</li>
          <li><b>Cuts.</b> Fewer seats lose passengers in proportion; a switched-off route loses all of its guests.</li>
          <li><b>Wide ranges.</b> Small routes and routes the model often missed in back-tests get wide, sometimes lopsided ranges, on purpose.</li>
        </ul>
      </section>

      {trust && (
        <section>
          <h3>How accurate the models were</h3>
          <p className="muted">Refitted at {trust.back_test_dates.length} past dates ({shortDate(trust.back_test_dates[0])} – {shortDate(trust.back_test_dates[trust.back_test_dates.length - 1])}) and scored on what happened next. Error = the share of the total missed.</p>
          <div className="tiles">
            {keyTrust.map((r) => (
              <div key={`${r.model}${r.level}`} className="tile"><span>{MODEL[r.model] ?? r.model}, {LEVEL(r.level)}</span><b>{r.wmape_mean}% off</b>
                <em>{r.baseline ? `simple rule: ${r.baseline_wmape}% (${r.baseline})` : ""}</em></div>
            ))}
          </div>
          <details>
            <summary>All levels</summary>
            <table className="report-table">
              <thead><tr><th>What</th><th>Level</th><th>Error</th><th>Worst date</th><th>Simple rule</th><th>Better by</th></tr></thead>
              <tbody>{trust.rows.map((r) => (
                <tr key={`${r.model}${r.level}`}><td>{MODEL[r.model] ?? r.model}</td><td>{LEVEL(r.level)}</td><td>{r.wmape_mean}%</td><td>{r.wmape_worst}%</td><td>{r.baseline_wmape ?? "—"}%</td><td className={(r.skill_pct ?? 0) < 0 ? "bad" : ""}>{r.skill_pct ?? "—"}%</td></tr>
              ))}</tbody>
            </table>
          </details>
        </section>
      )}

      {!reveal && <p className="muted">Loading the forecast against what actually happened…</p>}
      {reveal && (
        <section>
          <h3>Forecast against what happened</h3>
          <p className="muted">All international hotel arrivals, week by week after {shortDate(result.forecast_date)}: the band is the forecast's 80% range, the line its normal case, the dots what actually happened.
            {reveal.inside_pct !== null && <> The actual was inside the range in <b>{reveal.inside_pct}%</b> of weeks</>}{reveal.error_pct !== null && <>; the weeks missed by {reveal.error_pct}% of the total on average</>}.</p>
          <RevealChart points={reveal.points} />
        </section>
      )}
    </Overlay>
  );
}
