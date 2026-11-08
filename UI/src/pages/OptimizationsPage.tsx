import { useState } from "react";
import { BestMarkets } from "../features/optimizations/BestMarkets";
import { BestPlan } from "../features/optimizations/BestPlan";
import { TopFlights } from "../features/optimizations/TopFlights";
import { BestMonth } from "../features/optimizations/BestMonth";
import { WhatMoves } from "../features/optimizations/WhatMoves";
import { Placeholder } from "../features/optimizations/Placeholder";
import "./pages.css";

type Question = "list" | "markets" | "goal" | "month" | "plan" | "levers";

const CARDS: { key: Question; title: string; text: string }[] = [
  { key: "markets", title: "Best markets per seat", text: "Which countries bring the most hotel guests for each seat, now or in a chosen season." },
  { key: "goal", title: "Top flights for a goal", text: "The flights to add that bring the most guests of one nationality, or in total." },
  { key: "month", title: "Best month to launch", text: "For one route, which start month brings the most hotel guests." },
  { key: "plan", title: "Best plan within limits", text: "The best set of flights for a limit on seats or dates." },
  { key: "levers", title: "What moves hotel guests most", text: "Seats, seats filled, share staying in Abu Dhabi, season: ranked by effect." },
];

/** Pick a question, set one or two things, run. "Best markets per seat" and "Best plan within limits" are connected. */
const CONNECTED: Question[] = ["markets", "plan", "goal", "month", "levers"];

export function OptimizationsPage({ onSimulator }: { onSimulator: () => void }) {
  const [question, setQuestion] = useState<Question>((new URLSearchParams(window.location.search).get("q") as Question) || "list");
  if (question === "markets") return <BestMarkets onBack={() => setQuestion("list")} />;
  if (question === "plan") return <BestPlan onBack={() => setQuestion("list")} />;
  if (question === "goal") return <TopFlights onBack={() => setQuestion("list")} onUse={onSimulator} />;
  if (question === "month") return <BestMonth onBack={() => setQuestion("list")} onUse={onSimulator} />;
  if (question === "levers") return <WhatMoves onBack={() => setQuestion("list")} />;
  if (question !== "list") return <Placeholder title={CARDS.find((c) => c.key === question)!.title} onBack={() => setQuestion("list")} />;
  return (
    <div className="page">
      <h1>Optimizations</h1>
      <p className="sub">Pick a question. Set one or two things. Run.</p>
      <div className="cards">
        {CARDS.map((card, index) => (
          <div key={card.key} className="card">
            <div className="ico">{index + 1}</div>
            <h3>{card.title}</h3>
            <p>{card.text}</p>
            <button className="btn btn-primary" onClick={() => setQuestion(card.key)}>Open{!CONNECTED.includes(card.key) && " (not connected yet)"}</button>
          </div>
        ))}
      </div>
    </div>
  );
}
