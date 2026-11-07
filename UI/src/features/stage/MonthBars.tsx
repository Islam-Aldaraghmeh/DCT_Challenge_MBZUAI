import type { MonthPoint } from "../../api/types";
import { monthName } from "../../lib/dates";

/** A plain monthly bar chart (route card). */
export function MonthBars({ points, labelEvery = 3 }: { points: MonthPoint[]; labelEvery?: number }) {
  const width = 1100, height = 220, left = 70, bottom = 30, top = 12;
  const max = Math.max(1, ...points.map((p) => p.value));
  const slot = (width - left - 10) / Math.max(1, points.length);
  const y = (value: number) => top + (height - top - bottom) * (1 - value / max);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round((f * max) / 100) * 100);
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="monthbars">
      {ticks.map((tick) => (
        <g key={tick}>
          <line x1={left} x2={width - 10} y1={y(tick)} y2={y(tick)} stroke={tick === 0 ? "var(--grey)" : "#f1eef9"} />
          <text x={left - 8} y={y(tick) + 4} fontSize={12} fill="var(--grey)" textAnchor="end">{tick.toLocaleString()}</text>
        </g>
      ))}
      {points.map((point, index) => (
        <g key={point.month}>
          <rect x={left + slot * index + slot * 0.15} y={y(point.value)} width={slot * 0.7} height={y(0) - y(point.value)} rx={2} fill="var(--blue-soft)" />
          {index % labelEvery === 0 && <text x={left + slot * (index + 0.5)} y={height - 10} fontSize={12} fill="var(--grey)" textAnchor="middle">{monthName(point.month)}{point.month.endsWith("-01") ? ` ${point.month.slice(2, 4)}` : ""}</text>}
        </g>
      ))}
    </svg>
  );
}
