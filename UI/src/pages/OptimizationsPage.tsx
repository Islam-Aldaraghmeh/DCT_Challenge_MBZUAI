import { useState } from "react";
import { BestPlan } from "../features/optimizations/BestPlan";
import "./pages.css";

type Question = "list" | "plan";

/* One question only: the best set of flights within a limit (seats or dates). The other questions
   (best markets, top flights for a goal, best month, levers) are kept in features/optimizations but not shown. */
const CARDS: { key: Question; title: string; text: string }[] = [
  { key: "plan", title: "Best plan within limits", text: "The best set of flights for a limit on seats or dates." },
];

export function OptimizationsPage({ onSimulator }: { onSimulator: () => void }) {
  const [question, setQuestion] = useState<Question>((new URLSearchParams(window.location.search).get("q") as Question) || "list");
  if (question === "plan") return <BestPlan onBack={() => setQuestion("list")} onSimulator={onSimulator} />;
  return (
    <div className="page">
      <h1>Optimizations</h1>
      <div className="cards">
        {CARDS.map((card, index) => (
          <div key={card.key} className="card">
            <div className="ico">{index + 1}</div>
            <h3>{card.title}</h3>
            <button className="btn btn-primary" onClick={() => setQuestion(card.key)}>Open</button>
          </div>
        ))}
      </div>
    </div>
  );
}
