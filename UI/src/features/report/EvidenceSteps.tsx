import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { EvidenceResponse, EvidenceStep, MarketEvidence } from "../../api/types";
import { useScenario } from "../../state/ScenarioContext";
import { toRequest } from "../../state/scenario";
import { signed } from "../../lib/format";

/** The Evidence tab: the scenario's number rebuilt step by step for one affected market at a time (arrows switch
 *  markets), then the scenario-level steps. Everything comes from /api/evidence; this file only draws it. */
export function EvidenceSteps() {
  const { state } = useScenario();
  const [data, setData] = useState<EvidenceResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [index, setIndex] = useState(0);

  useEffect(() => {
    setData(null); setError(null);
    api.evidence(toRequest(state)).then(setData).catch((e) => setError(String(e.message ?? e)));
  }, [state.resultHash]);   // one call per run

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Rebuilding the number step by step…</p>;
  const market: MarketEvidence | undefined = data.markets[index];

  return (
    <div className="ev-steps">
      <section>
        <p className="ev-lead">The scenario brings <b>{signed(data.normal)}</b> hotel guests (80% range {signed(data.low)} to {signed(data.high)}). Below, how that number was built for each affected market, then what it means for the decision.</p>
      </section>

      {market && (
        <section className="ev-market">
          <div className="ev-nav">
            <button className="pill" onClick={() => setIndex((index - 1 + data.markets.length) % data.markets.length)} disabled={data.markets.length < 2}>‹</button>
            <div>
              <h3>{market.nationality} <span className={`ev-total ${market.normal < 0 ? "bad" : "good"}`}>{signed(market.normal)} <small>({signed(market.low)} to {signed(market.high)})</small></span></h3>
              <p className="muted">{market.region ?? ""} · {market.routes.map((r) => r.split(" | ")[1]).join(", ")} · market {index + 1} of {data.markets.length}</p>
            </div>
            <button className="pill" onClick={() => setIndex((index + 1) % data.markets.length)} disabled={data.markets.length < 2}>›</button>
          </div>
          {market.steps.map((step, number) => <Step key={step.kind} step={step} number={number + 1} />)}
        </section>
      )}

      <section className="ev-scenario">
        <h3>The whole scenario</h3>
        {data.scenario.map((step) => <Step key={step.kind} step={step} />)}
      </section>
    </div>
  );
}

function Step({ step, number }: { step: EvidenceStep; number?: number }) {
  const bars = step.bars ?? [];
  const max = Math.max(1, ...bars.map((b) => Math.abs(b.value)));
  return (
    <div className="ev-step">
      <h4>{number !== undefined && <span className="ev-num">{number}</span>}{step.title}</h4>
      <p>{step.text}</p>
      {step.items && step.items.length > 0 && (
        <div className="ev-items">
          {step.items.map((item, i) => (
            <div key={i} className="ev-item"><span>{item.label}</span><b>{item.value}</b>{item.source && <em className={`provenance ${item.source.replace(" ", "-")}`}>{item.source}</em>}</div>
          ))}
        </div>
      )}
      {bars.length > 0 && (
        <div className="ev-bars">
          {bars.map((bar, i) => (
            <div key={i} className="ev-bar">
              <span>{bar.label}</span>
              <i><em className={bar.value < 0 ? "neg" : ""} style={{ width: `${(100 * Math.abs(bar.value)) / max}%` }} /></i>
              <b>{bar.value.toLocaleString("en-GB")}</b>
              <small>{bar.note ?? ""}</small>
            </div>
          ))}
        </div>
      )}
      {step.table && (
        <table className="report-table">
          <thead><tr>{step.table.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>{step.table.rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j}>{cell}</td>)}</tr>)}</tbody>
        </table>
      )}
    </div>
  );
}
