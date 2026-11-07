import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { RouteCard } from "../../api/types";
import { useScenario } from "../../state/ScenarioContext";
import { monthName } from "../../lib/dates";
import { n0, pct } from "../../lib/format";
import { MonthBars } from "./MonthBars";

/** Facts first, then passengers per month and hotel guests per month. Opens over the stage. */
export function RouteCardPanel({ route }: { route: string }) {
  const { dispatch } = useScenario();
  const [card, setCard] = useState<RouteCard | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.routeCard(route).then(setCard).catch((e) => setError(String(e.message ?? e))); }, [route]);
  const close = () => dispatch({ type: "openRoute", route: null });

  return (
    <div className="rcard">
      <div className="rch">
        <div><h2>{card?.city ?? route}</h2><p className="muted">{card ? `${card.country} · ${card.airline} · ${card.region ?? "no region"}` : "loading"}</p></div>
        <button className="x" onClick={close}>✕ Close</button>
      </div>
      {error && <p className="error">{error}</p>}
      {card && (
        <>
          <div className="facts">
            <div><span>Days per week</span><b>{card.days_per_week}</b><em>next 8 weeks</em></div>
            <div><span>Seats per day</span><b>{n0(card.seats_per_day)}</b><em>about {n0(card.seats_per_day * card.days_per_week)} a week</em></div>
            <div><span>Seats filled</span><b>{pct(card.seats_filled)}</b><em className="provenance modelled">modelled</em></div>
            <div><span>Stay in Abu Dhabi</span><b>{pct(card.stay_share)}</b><em className="provenance modelled">modelled</em></div>
            <div><span>Hotel guests per 100 seats</span><b>{card.guests_per_100_seats}</b><em>rank {card.rank} of {card.of_routes}</em></div>
          </div>
          <h3>Passengers staying in Abu Dhabi per month <em className="provenance measured">measured</em></h3>
          <MonthBars points={card.passengers_by_month} />
          <h3>Hotel guests from this route per month, last 12 months <em className="provenance modelled">modelled</em>
            {card.trend_pct !== null && <span className="trend">{card.trend_pct >= 0 ? "Up" : "Down"} {Math.abs(card.trend_pct)}% on the year before (passengers)</span>}</h3>
          <MonthBars points={card.guests_by_month} labelEvery={1} />
          <p className="muted">{card.passengers_by_month.length ? `${monthName(card.passengers_by_month[0].month)} ${card.passengers_by_month[0].month.slice(0, 4)} to ${monthName(card.passengers_by_month.at(-1)!.month)} ${card.passengers_by_month.at(-1)!.month.slice(0, 4)}` : ""}</p>
        </>
      )}
    </div>
  );
}
