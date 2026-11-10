import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { EvalsResponse, Example, TrustRow } from "../api/types";
import { ExampleOverlay } from "./ExampleOverlay";
import { shortDate } from "../lib/dates";
import "./pages.css";
import "./evals.css";

const MODEL: Record<string, string> = { flights: "Passengers on the flights", "hotel arrivals (international)": "Hotel arrivals (international)", guests: "Hotel guests in house" };
const LEVEL = (level: string) => level.replace(" x ", " per ").replace("all routes", "all routes together").replace(/^all /, "all markets ");
const KEY_LEVELS = ["flights|route x month", "flights|country x month", "flights|all routes x month", "hotel arrivals (international)|nationality x month",
  "hotel arrivals (international)|region x month", "hotel arrivals (international)|all x month", "guests|nationality x month", "guests|all x month"];

/** Evals: the challenge's questions and how each is tested (top), then technical accuracy (left) and practical
 *  accuracy (right), all held out on the same back-tests. Everything comes from /api/evals; this file only draws. */
export function EvalsPage() {
  const [data, setData] = useState<EvalsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  const [example, setExample] = useState<Example | null>(null);
  useEffect(() => {
    api.evals().then((d) => {
      setData(d);
      const wanted = new URLSearchParams(window.location.search).get("example");     // ?page=evals&example=0 opens a card's example
      if (wanted !== null && d.questions[Number(wanted)]?.example) setExample(d.questions[Number(wanted)].example!);
    }).catch((e) => setError(String(e.message ?? e)));
  }, []);

  if (error) return <div className="page"><h1>Evals</h1><p className="error">{error}</p></div>;
  if (!data) return <div className="page"><h1>Evals</h1><p className="muted">Loading the back-tests…</p></div>;
  const rows = all ? data.technical : data.technical.filter((r) => KEY_LEVELS.includes(`${r.model}|${r.level}`));
  const first = data.back_test_dates[0], last = data.back_test_dates[data.back_test_dates.length - 1];

  return (
    <div className="page evals">
      {example && <ExampleOverlay example={example} onClose={() => setExample(null)} />}
      <h1>Evals</h1>
      <p className="sub">Every number is held out: the models were refitted at {data.back_test_dates.length} past dates ({shortDate(first)} to {shortDate(last)}) and scored on what happened next.</p>

      <section className="ev-questions">
        <h2>The challenge's questions, and how each one is tested</h2>
        <div className="q-grid">
          {data.questions.map((q) => (
            <div key={q.question} className={`q-card ${q.status.replace(" ", "-")}`}>
              <div className="q-head"><span className={`q-status ${q.status.replace(" ", "-")}`}>{q.status}</span><b>{q.question}</b></div>
              <p>{q.how}</p>
              <ul>{q.numbers.map((n, i) => <li key={i}><span>{n.label}</span><b>{n.value}</b>{n.source && <em className={`provenance ${n.source}`}>{n.source}</em>}</li>)}</ul>
              {q.example && <button className="btn btn-outline btn-small q-example" onClick={() => setExample(q.example!)}>See example</button>}
            </div>
          ))}
        </div>
      </section>

      <div className="ev-two">
        <section>
          <h2>Technical accuracy <small>error = share of the total missed (WMAPE), mean over the dates</small></h2>
          <table className="report-table">
            <thead><tr><th>What</th><th>Level</th><th>Error</th><th>Worst date</th><th>Simple rule</th><th>Better by</th></tr></thead>
            <tbody>{rows.map((r: TrustRow) => (
              <tr key={`${r.model}${r.level}`}><td>{MODEL[r.model] ?? r.model}</td><td>{LEVEL(r.level)}</td><td><b>{r.wmape_mean}%</b></td><td>{r.wmape_worst}%</td>
                <td>{r.baseline_wmape ?? "—"}%{r.baseline && <small>{r.baseline}</small>}</td><td className={(r.skill_pct ?? 0) < 0 ? "bad" : "good"}>{r.skill_pct ?? "—"}%</td></tr>
            ))}</tbody>
          </table>
          <button className="link" onClick={() => setAll(!all)}>{all ? "Key levels only" : "All levels"}</button>

          <h3>Ranges: did the 80% range hold?</h3>
          <table className="report-table">
            <thead><tr><th>Level</th><th>Raw range held the actual</th><th>Widened by</th></tr></thead>
            <tbody>{data.coverage.map((c) => <tr key={c.level}><td>{LEVEL(c.level)}</td><td>{c.raw_inside_pct}%</td><td>x{c.widen_factor}</td></tr>)}</tbody>
          </table>
          <p className="muted">After widening, the range holds the actual 80% of the time on held-out dates; that widened range is the one on screen.</p>

          <h3>Error against how far ahead</h3>
          <table className="report-table">
            <thead><tr><th>Model</th><th>Growth per 30 days of lead</th><th>Short lead</th><th>Long lead</th></tr></thead>
            <tbody>{data.lead_effect.map((l) => <tr key={l.model}><td>{MODEL[l.model] ?? l.model}</td><td>{l.growth_per_30_days > 0 ? "+" : ""}{l.growth_per_30_days} points</td><td>{l.short_lead}%</td><td>{l.long_lead}%</td></tr>)}</tbody>
          </table>
        </section>

        <section>
          <h2>Practical accuracy <small>would the decision have been right</small></h2>
          <div className="headlines">
            {data.practical.map((h) => (
              <div key={h.title} className="headline"><span>{h.title}</span><b>{h.value}</b><p>{h.sentence}</p></div>
            ))}
          </div>
          <p className="muted rules">{data.rules}</p>
        </section>
      </div>
    </div>
  );
}
