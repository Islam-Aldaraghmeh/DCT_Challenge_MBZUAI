import { useState } from "react";
import type { Series } from "../../api/types";
import { signed } from "../../lib/format";

const SLICES = 8;          // the biggest nationalities get their own slice; the rest share one

/** A pie of extra hotel guests by nationality (gains only: a pie cannot show a loss). Losses are listed next to it. */
export function NationalityPie({ series }: { series: Series[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const gains = series.filter((s) => s.normal > 0).sort((a, b) => b.normal - a.normal);
  const losses = series.filter((s) => s.normal < 0).sort((a, b) => a.normal - b.normal);
  const top = gains.slice(0, SLICES);
  const rest = gains.slice(SLICES).reduce((sum, s) => sum + s.normal, 0);
  const slices = [...top.map((s) => ({ label: s.label, value: s.normal })), ...(rest > 0 ? [{ label: "Others", value: rest }] : [])];
  const total = slices.reduce((sum, s) => sum + s.value, 0);

  if (slices.length === 0 && losses.length === 0) return <p className="muted">No change in guests.</p>;
  const size = 220, r = 100, c = size / 2;
  let angle = -Math.PI / 2;
  const arcs = slices.map((slice, index) => {
    const sweep = (2 * Math.PI * slice.value) / total;
    const a0 = angle, a1 = angle + sweep;
    angle = a1;
    const large = sweep > Math.PI ? 1 : 0;
    const path = slices.length === 1
      ? `M ${c} ${c - r} A ${r} ${r} 0 1 1 ${c - 0.01} ${c - r} Z`
      : `M ${c} ${c} L ${c + r * Math.cos(a0)} ${c + r * Math.sin(a0)} A ${r} ${r} 0 ${large} 1 ${c + r * Math.cos(a1)} ${c + r * Math.sin(a1)} Z`;
    return <path key={slice.label} d={path} className={`pie-${index % 8}${hover === index ? " hot" : ""}`} onMouseEnter={() => setHover(index)} onMouseLeave={() => setHover(null)} />;
  });

  return (
    <div className="pie">
      {slices.length > 0 && <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>{arcs}</svg>}
      <ul className="pie-legend">
        {slices.map((slice, index) => (
          <li key={slice.label} className={hover === index ? "hot" : ""} onMouseEnter={() => setHover(index)} onMouseLeave={() => setHover(null)}>
            <i className={`pie-${index % 8}`} /><span>{slice.label}</span><b>{signed(slice.value)}</b><em>{Math.round((100 * slice.value) / total)}%</em>
          </li>
        ))}
        {losses.length > 0 && <li className="pie-loss-head">Fewer guests (not in the pie)</li>}
        {losses.map((loss) => <li key={loss.label} className="loss"><i /><span>{loss.label}</span><b>{signed(loss.normal)}</b><em /></li>)}
      </ul>
    </div>
  );
}
