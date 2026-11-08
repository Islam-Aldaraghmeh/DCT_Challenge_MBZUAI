import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { MoneyResponse, ScenarioResponse } from "../../api/types";
import { Overlay } from "../../components/Overlay";
import { Stepper } from "../../components/ui/Stepper";
import { useScenario } from "../../state/ScenarioContext";
import { toRequest, type FlightRow } from "../../state/scenario";
import { shortDate } from "../../lib/dates";
import { n0, signed } from "../../lib/format";
import { EffectChart } from "../stage/EffectChart";
import { NationalityPie } from "./NationalityPie";
import "./report.css";

const VERDICT: Record<ScenarioResponse["verdict"], string> = {
  "visible": "Visible in the hotel numbers",
  "within noise": "Within the normal ups and downs",
  "can't tell yet": "Can't tell yet",
};

function changeText(row: FlightRow) {
  const dates = `${shortDate(row.start)} – ${shortDate(row.end)}`;
  if (row.type === "remove") return `switched off, ${row.weekdays.length === 7 ? "every day" : `${row.weekdays.length} days a week`}, ${dates}`;
  const flights = (row.extraFlights ?? []).reduce((sum, n) => sum + Math.max(0, n), 0);
  const parts: string[] = [];
  if (row.type === "new_route") parts.push("new route");
  if (row.seatsChange) parts.push(`${signed(row.seatsChange)} seats a day`);
  if (flights) parts.push(`${row.type === "new_route" ? "" : "+"}${flights} flights a week of ${row.seatsPerFlight ?? 180} seats`);
  if (row.type === "edit_route" && !row.seatsChange && !flights) parts.push("no change yet");
  return `${parts.join(", ")}, ${dates}`;
}

/** The report of the current result: headline numbers, the effect by month, by nationality (pie), by region and by
 *  route, the changes, the result in money (the planner's prices), and the backend's full report to download. */
export function ReportOverlay({ result, onClose }: { result: ScenarioResponse; onClose: () => void }) {
  const { state, isStale } = useScenario();
  const [nights, setNights] = useState(3);
  const [rate, setRate] = useState(500);
  const [perRoom, setPerRoom] = useState(1.8);          // guests sharing a room
  const [money, setMoney] = useState<MoneyResponse | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      api.money({ guests: result.normal, nights_per_guest: nights, guests_per_room: perRoom, rate_per_night: rate }).then(setMoney).catch(() => setMoney(null));
    }, 250);
    return () => window.clearTimeout(timer);
  }, [result.normal, nights, rate, perRoom]);

  const view = (period: "month", breakdown: "all" | "nationality" | "region") => result.views.find((v) => v.period === period && v.breakdown === breakdown);
  const months = view("month", "all")?.series[0]?.points ?? [];
  const nationalities = view("month", "nationality")?.series ?? [];
  const regions = [...(view("month", "region")?.series ?? [])].sort((a, b) => b.normal - a.normal);
  const most = Math.max(1, ...regions.map((r) => Math.abs(r.high)), ...regions.map((r) => Math.abs(r.low)));
  const rows = state.rows.filter((row) => row.on);

  const download = async () => {
    const report = await api.report(toRequest(state));
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([report.markdown], { type: "text/markdown" }));
    link.download = "scenario-report.md";
    link.click();
  };

  return (
    <Overlay title="Report" subtitle={<>Forecast made {shortDate(result.forecast_date)} · window {shortDate(result.window_start)} – {shortDate(result.window_end)}{isStale && " · the scenario has changed since this run"}</>} onClose={onClose}>
      <div className="tiles">
        <div className="tile big"><span>Extra hotel guests</span><b className={result.normal < 0 ? "bad" : ""}>{signed(result.normal)}</b><em>over the window</em></div>
        <div className="tile"><span>80% range</span><b>{signed(result.low)} to {signed(result.high)}</b><em>held the outcome 80% of the time in back-tests</em></div>
        <div className="tile"><span>Verdict</span><b>{VERDICT[result.verdict]}</b><em>{result.visible_from ? `from the week of ${shortDate(result.visible_from)}` : "compared with the normal ups and downs"}</em></div>
        <div className="tile"><span>Nationalities affected</span><b>{result.affected_nationalities.length}</b><em>{rows.length} {rows.length === 1 ? "change" : "changes"} in the run</em></div>
      </div>

      <section>
        <h3>By month</h3>
        <EffectChart points={months} period="month" showRange height={360} forecastDate={result.forecast_date} />
      </section>

      <div className="report-two">
        <section>
          <h3>By nationality</h3>
          <NationalityPie series={nationalities} />
        </section>
        <section>
          <h3>By region</h3>
          <div className="hbars">
            {regions.map((region) => (
              <div key={region.label} className="hbar">
                <span>{region.label}</span>
                <span className="hbar-track">
                  <i className={region.normal < 0 ? "neg" : ""} style={{ left: `${50 + Math.min(0, (50 * region.normal) / most)}%`, width: `${(50 * Math.abs(region.normal)) / most}%` }} />
                  <s style={{ left: `${50 + (50 * region.low) / most}%`, width: `${(50 * (region.high - region.low)) / most}%` }} />
                </span>
                <b>{signed(region.normal)}</b>
              </div>
            ))}
          </div>
        </section>
      </div>

      <section>
        <h3>By route</h3>
        <table className="report-table">
          <thead><tr><th>Route</th><th>Extra hotel guests</th><th>80% range</th></tr></thead>
          <tbody>{result.by_route.map((route) => (
            <tr key={route.route}><td>{route.label}<small>{route.route.split(" | ").join(" · ")}</small></td><td className={route.normal < 0 ? "bad" : "good"}>{signed(route.normal)}</td><td>{signed(route.low)} to {signed(route.high)}</td></tr>
          ))}</tbody>
        </table>
      </section>

      <section>
        <h3>In money <em className="provenance planner">your prices</em></h3>
        <div className="money-inputs">
          <label>Nights per guest <Stepper value={nights} step={1} min={1} max={60} onChange={setNights} label="Nights per guest" /></label>
          <label>Guests per room <span className="per-room">{[1, 1.5, 1.8, 2, 2.5, 3].map((n) => <button key={n} className={`chip${perRoom === n ? " on" : ""}`} onClick={() => setPerRoom(n)}>{n}</button>)}</span></label>
          <label>Room rate per night (AED) <Stepper value={rate} step={50} min={0} onChange={setRate} label="Room rate per night" /></label>
        </div>
        {money && (
          <div className="tiles">
            <div className="tile"><span>Guest nights</span><b>{n0(money.guest_nights)}</b></div>
            <div className="tile"><span>Room nights</span><b>{n0(money.room_nights)}</b><em>at {perRoom} guests a room</em></div>
            <div className="tile big"><span>Room revenue</span><b>AED {n0(money.revenue)}</b><em>normal case; your prices</em></div>
          </div>
        )}
      </section>

      <section>
        <h3>Changes in this run</h3>
        <ul className="report-list">{rows.map((row) => <li key={row.id}><b>{row.city} · {row.airline}</b> {changeText(row)}</li>)}</ul>
        <p className="muted">Own nationality only unless a change counts other nationalities. Added seats fill at 93% of the route's rate; a new route opens at 87% of a comparable route.</p>
        <button className="btn btn-outline" onClick={download}>Download the full report (.md)</button>
      </section>
    </Overlay>
  );
}
