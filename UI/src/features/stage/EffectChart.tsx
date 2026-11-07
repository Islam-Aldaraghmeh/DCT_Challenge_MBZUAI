import type { Period, Point } from "../../api/types";
import { monthName } from "../../lib/dates";

interface Props { points: Point[]; period: Period; showRange: boolean; height: number; title?: string; compact?: boolean }

const LEFT = 64, RIGHT = 24, TOP = 18, BOTTOM = 56;

/** Bars per period (normal case) with the 80% range as a line through each bar when switched on. Pure SVG.
 *  The leftmost point is the forecast date; the year sits in the title above, so labels are day / ISO week / month. */
export function EffectChart({ points, period, showRange, height, title, compact }: Props) {
  const width = 1100;
  const top = title ? TOP + 22 : TOP;                 // a titled (small) chart keeps its title above the plot
  const bottom = compact ? 12 : BOTTOM;
  const plotWidth = width - LEFT - RIGHT;
  const plotHeight = height - top - bottom;
  const values = points.flatMap((p) => (showRange ? [p.high, p.low, p.normal] : [p.normal]));
  const extent = Math.max(10, ...values.map(Math.abs));
  const y = (value: number) => top + plotHeight / 2 - (value / extent) * (plotHeight / 2);
  const slot = plotWidth / Math.max(1, points.length);
  const barWidth = Math.min(40, slot * 0.6);
  const ticks = niceTicks(extent);
  const labelEvery = period === "day" ? 14 : period === "week" ? 2 : 1;

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="effect">
      {title && <text x={LEFT} y={16} fontSize={compact ? 17 : 20} fontWeight={700} fill="var(--ink)">{title}</text>}
      {ticks.map((tick) => (
        <g key={tick}>
          <line x1={LEFT} x2={LEFT + plotWidth} y1={y(tick)} y2={y(tick)} stroke={tick === 0 ? "var(--grey)" : "#f1eef9"} strokeWidth={tick === 0 ? 1.5 : 1} />
          <text x={LEFT - 8} y={y(tick) + 4} fontSize={compact ? 11 : 13} fill="var(--grey)" textAnchor="end">{tick > 0 ? "+" : ""}{tick.toLocaleString()}</text>
        </g>
      ))}
      {points.map((point, index) => {
        const cx = LEFT + slot * (index + 0.5);
        const top = Math.min(y(point.normal), y(0));
        const barHeight = Math.abs(y(point.normal) - y(0));
        const previous = points[index - 1];
        const next = points[index + 1];
        const lonely = index === 0 && next !== undefined && next.start.slice(0, 7) !== point.start.slice(0, 7);   // the forecast-date anchor alone in its month
        const newMonth = period !== "month" && !lonely && (index === 0 || point.start.slice(0, 7) !== previous.start.slice(0, 7));
        const newYear = index > 0 && point.start.slice(0, 4) !== previous.start.slice(0, 4);
        const hasRange = showRange && !(point.low === 0 && point.high === 0);
        return (
          <g key={point.start}>
            {index === 0 && <line x1={cx} x2={cx} y1={top} y2={height - bottom} stroke="var(--violet)" strokeDasharray="4 4" />}
            {index === 0 && !compact && <text x={cx + 6} y={top + 12} fontSize={12} fill="var(--violet)">forecast date</text>}
            <rect x={cx - barWidth / 2} y={top} width={barWidth} height={barHeight} rx={3} fill="var(--blue-soft)" />
            {hasRange && <line x1={cx} x2={cx} y1={y(point.high)} y2={y(point.low)} stroke="var(--ink)" strokeWidth={1.2} />}
            {hasRange && <line x1={cx - 6} x2={cx + 6} y1={y(point.high)} y2={y(point.high)} stroke="var(--ink)" strokeWidth={2} />}
            {hasRange && <line x1={cx - 6} x2={cx + 6} y1={y(point.low)} y2={y(point.low)} stroke="var(--ink)" strokeWidth={2} />}
            {!compact && index % labelEvery === 0 && <text x={cx} y={height - BOTTOM + 20} fontSize={12} fill="var(--grey)" textAnchor="middle">{point.label}</text>}
            {!compact && newMonth && <text x={cx - barWidth / 2} y={height - BOTTOM + 40} fontSize={14} fontWeight={700} fill="var(--ink)">{monthName(point.start)}{newYear ? ` ${point.start.slice(0, 4)}` : ""}</text>}
            {!compact && period === "month" && newYear && <text x={cx} y={height - BOTTOM + 40} fontSize={14} fontWeight={700} fill="var(--ink)" textAnchor="middle">{point.start.slice(0, 4)}</text>}
          </g>
        );
      })}
      {!compact && (
        <text transform={`translate(16,${top + plotHeight / 2}) rotate(-90)`} fontSize={13} fill="var(--ink)" textAnchor="middle">
          Extra hotel guests per {period}
        </text>
      )}
    </svg>
  );
}

function niceTicks(extent: number) {
  const magnitude = Math.pow(10, Math.floor(Math.log10(extent)));
  const ratio = extent / magnitude;
  const step = magnitude * (ratio > 5 ? 2 : ratio > 2 ? 1 : 0.5);
  const ticks: number[] = [];
  for (let value = -Math.floor(extent / step) * step; value <= extent; value += step) ticks.push(Math.round(value));
  return ticks;
}
