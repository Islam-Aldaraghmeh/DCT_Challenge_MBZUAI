import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { RouteCard } from "../api/types";
import { RouteTree } from "../features/flights/RouteTree";
import { useRoutes } from "../features/flights/useRoutes";
import "./pages.css";
import "./study.css";

/** Study the market: every route as region → country → city → airline on the left; the chosen route on the right as
 *  seven plain numbers, each with the verdict the backend attaches to it. No charts: the numbers say what the problem is. */
export function StudyPage() {
  const routes = useRoutes();
  const [search, setSearch] = useState("");
  const [route, setRoute] = useState<string | null>(null);
  const [card, setCard] = useState<RouteCard | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!route) return;
    setCard(null); setError(null);
    api.routeCard(route).then(setCard).catch((e) => setError(String(e.message ?? e)));
  }, [route]);

  return (
    <div className="page study">
      <h1>Study the market</h1>
      <div className="study-split">
        <aside className="study-tree">
          <input className="study-search" placeholder="Search a city, country or airline" value={search} onChange={(e) => setSearch(e.target.value)} />
          <RouteTree routes={routes} search={search} marked={new Set(route ? [route] : [])} leaf={(r) => (
            <button className={`link tree-name${r.route === route ? " on" : ""}`} onClick={() => setRoute(r.route)}>{r.airline}</button>
          )} />
        </aside>
        <section className="study-card">
          {!route && <p className="muted">Pick a route on the left.</p>}
          {error && <p className="error">{error}</p>}
          {route && !card && !error && <p className="muted">loading</p>}
          {card && <StudyCard card={card} />}
        </section>
      </div>
    </div>
  );
}

const pct = (x: number | null | undefined) => (x == null ? "–" : `${Math.round(100 * x)}%`);

function StudyCard({ card }: { card: RouteCard }) {
  const v = card.verdicts;
  const tiles: { label: string; value: string; verdict: string; source?: string }[] = [
    { label: "Seats a day, days a week", value: `${Math.round(card.seats_per_day)}, ${Math.round(card.days_per_week)}`, verdict: v.schedule, source: "planner" },
    { label: "Seats filled", value: pct(card.seats_filled_now ?? card.seats_filled), verdict: v.seats_filled, source: "measured" },
    { label: "Share staying in Abu Dhabi", value: pct(card.stay_share_now ?? card.stay_share), verdict: v.stay_share, source: "measured" },
    { label: "Of those who stay, check into a hotel", value: pct(card.conversion), verdict: v.conversion, source: card.conversion_source },
    { label: "Hotel guests per 100 seats", value: `${card.guests_per_100_seats}`, verdict: v.guests_per_100_seats, source: "modelled" },
    { label: "Season", value: card.season.factor == null ? "–" : card.season.factor > 1.3 ? "swings" : "steady", verdict: v.season, source: "measured" },
    { label: "Our record on this route", value: card.record.error_pct == null ? "–" : `${Math.round(card.record.error_pct)}% off`, verdict: v.record, source: "measured" },
  ];
  return (
    <>
      <header className="study-head">
        <h2>{card.city}</h2>
        <p className="muted">{card.country} · {card.airline} · {card.region ?? "no region"}</p>
      </header>
      <div className="study-tiles">
        {tiles.map((tile) => (
          <div key={tile.label} className="study-tile">
            <span>{tile.label}</span>
            <b>{tile.value}</b>
            <p>{tile.verdict}</p>
            {tile.source && <em className={`provenance ${tile.source === "not estimated" ? "assumed" : tile.source}`}>{tile.source}</em>}
          </div>
        ))}
      </div>
    </>
  );
}
