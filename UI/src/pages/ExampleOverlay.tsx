import type { Example } from "../api/types";
import { Overlay } from "../components/Overlay";

const COLOURS = ["var(--blue-soft)", "var(--violet)", "var(--lav)"];

/** One worked example behind an Evals card: the case, a grouped bar chart of its series, the table and the honest note. */
export function ExampleOverlay({ example, onClose }: { example: Example; onClose: () => void }) {
  return (
    <Overlay title={example.title} subtitle={`A real case, scored the same way as the number on the card · ${example.date}`} onClose={onClose}>
      <section>
        <p className="ex-sentence">{example.sentence}</p>
        <ExampleChart example={example} />
        {example.table && (
          <table className="report-table">
            <thead><tr>{example.table.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>{example.table.rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j}>{cell}</td>)}</tr>)}</tbody>
          </table>
        )}
        <p className="muted ex-note">{example.note}</p>
      </section>
    </Overlay>
  );
}

/** Grouped bars: one group per point (a month, a country, a step), one bar per series. Negative values hang below zero. */
function ExampleChart({ example }: { example: Example }) {
  const { points, series } = example.chart;
  const width = 1000, height = 320, left = 70, right = 20, top = 52, bottom = 50;
  const values = points.flatMap((p) => series.map((s) => Number(p[s] ?? 0)));
  const max = Math.max(1, ...values.map((v) => Math.abs(v)));
  const hasNegative = values.some((v) => v < 0);
  const zero = hasNegative ? top + (height - top - bottom) / 2 : height - bottom;
  const scale = (hasNegative ? (height - top - bottom) / 2 : height - top - bottom) / max;
  const slot = (width - left - right) / Math.max(1, points.length);
  const bar = Math.min(42, (slot * 0.7) / series.length);
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="ex-chart">
      <line x1={left} x2={width - right} y1={zero} y2={zero} stroke="var(--grey)" />
      {points.map((p, i) => (
        <g key={i}>
          {series.map((s, j) => {
            const v = Number(p[s] ?? 0);
            const x = left + slot * i + (slot - bar * series.length) / 2 + bar * j;
            const h = Math.abs(v) * scale;
            return (
              <g key={s}>
                <rect x={x} y={v >= 0 ? zero - h : zero} width={bar - 3} height={h} rx={3} fill={COLOURS[j % COLOURS.length]} />
                <text x={x + (bar - 3) / 2} y={v >= 0 ? zero - h - 5 : zero + h + 14} fontSize={11} textAnchor="middle" fill="var(--grey)">{v.toLocaleString("en-GB")}</text>
              </g>
            );
          })}
          <text x={left + slot * (i + 0.5)} y={height - bottom + 20} fontSize={12} textAnchor="middle" fill="var(--ink)">{String(p.label)}</text>
        </g>
      ))}
      {series.map((s, j) => (
        <g key={s} transform={`translate(${left + j * 200}, 10)`}>
          <rect width={12} height={12} rx={3} fill={COLOURS[j % COLOURS.length]} /><text x={18} y={11} fontSize={13} fill="var(--grey)">{s}</text>
        </g>
      ))}
    </svg>
  );
}
