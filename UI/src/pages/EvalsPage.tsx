import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { EvalsResponse, Example } from "../api/types";
import { ExampleOverlay } from "./ExampleOverlay";
import "./pages.css";
import "./evals.css";

/** Evals: the four stress tests from the challenge statement, each as our number next to a simple baseline, both
 *  scored on the same held-out back-tests. No text on the cards; "See example" opens one real case. */
export function EvalsPage() {
  const [data, setData] = useState<EvalsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [example, setExample] = useState<Example | null>(null);
  useEffect(() => {
    api.evals().then((d) => {
      setData(d);
      const wanted = new URLSearchParams(window.location.search).get("example");     // ?page=evals&example=0 opens a card's example
      if (wanted !== null && d.stress[Number(wanted)]?.example) setExample(d.stress[Number(wanted)].example!);
    }).catch((e) => setError(String(e.message ?? e)));
  }, []);

  if (error) return <div className="page"><h1>Evals</h1><p className="error">{error}</p></div>;
  if (!data) return <div className="page"><h1>Evals</h1><p className="muted">Loading the back-tests…</p></div>;

  return (
    <div className="page evals">
      {example && <ExampleOverlay example={example} onClose={() => setExample(null)} />}
      <h1>Evals</h1>
      <div className="stress-grid">
        {data.stress.map((card) => (
          <div key={card.key} className="stress-card">
            <h3>{card.question}</h3>
            {card.pairs.map((pair, index) => (
              <div key={index} className="stress-numbers">
                <div className="stress-ours"><b>{pair.ours.value}</b><span>{pair.ours.label}</span></div>
                <div className="stress-base"><b>{pair.baseline.value}</b><span>{pair.baseline.label}</span></div>
              </div>
            ))}
            {card.example && <button className="btn btn-outline btn-small" onClick={() => setExample(card.example!)}>See example</button>}
          </div>
        ))}
      </div>
    </div>
  );
}
