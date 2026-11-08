import { useRef } from "react";
import type { RevealPoint } from "../../api/types";
import { n0 } from "../../lib/format";
import { useWidth } from "../../lib/useWidth";

/** The baseline forecast's 80% range (band) and normal case (line) against what actually happened (dots), week by
 *  week after the forecast date. */
export function RevealChart({ points }: { points: RevealPoint[] }) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box, 800);
  const height = 300, left = 80, right = 12, top = 12, bottom = 34;
  const plotWidth = Math.max(50, width - left - right), plotHeight = height - top - bottom;
  const most = Math.max(1, ...points.flatMap((p) => [p.high, p.actual ?? 0])) * 1.05;
  const x = (index: number) => left + (plotWidth * (index + 0.5)) / Math.max(1, points.length);
  const y = (value: number) => top + plotHeight * (1 - value / most);
  const step = Math.pow(10, Math.floor(Math.log10(most / 4)));
  const tick = [1, 2, 5, 10].map((m) => m * step).find((s) => most / s <= 5) ?? step * 10;
  const ticks = Array.from({ length: Math.floor(most / tick) + 1 }, (_, i) => i * tick);
  const band = [...points.map((p, i) => `${x(i)},${y(p.high)}`), ...[...points].reverse().map((p, i) => `${x(points.length - 1 - i)},${y(p.low)}`)].join(" ");

  return (
    <div className="effect-box" ref={box}>
      <svg width={width} height={height} className="effect reveal">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={left} x2={left + plotWidth} y1={y(t)} y2={y(t)} className={t === 0 ? "zero" : "grid"} />
            <text x={left - 8} y={y(t) + 5} fontSize={14} textAnchor="end" fill="var(--ink)">{n0(t)}</text>
          </g>
        ))}
        <polygon points={band} className="reveal-band" />
        <polyline points={points.map((p, i) => `${x(i)},${y(p.forecast)}`).join(" ")} className="reveal-line" />
        {points.map((p, i) => p.actual !== null && (
          <circle key={p.start} cx={x(i)} cy={y(p.actual)} r={4.5} className={p.actual >= p.low && p.actual <= p.high ? "reveal-dot" : "reveal-dot out"}>
            <title>{`${p.label}: forecast ${n0(p.forecast)} (${n0(p.low)} to ${n0(p.high)}), actual ${n0(p.actual)}`}</title>
          </circle>
        ))}
        {points.map((p, i) => i % 4 === 0 && <text key={p.start} x={x(i)} y={height - 10} fontSize={14} textAnchor="middle" fill="var(--grey)">{p.label}</text>)}
      </svg>
    </div>
  );
}
