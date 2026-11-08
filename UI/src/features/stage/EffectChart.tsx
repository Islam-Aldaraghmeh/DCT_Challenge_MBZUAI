import { useRef, useState } from "react";
import type { Period, Point } from "../../api/types";
import { dayName, monthName, periodText, shortDate } from "../../lib/dates";
import { signed } from "../../lib/format";
import { useWidth } from "../../lib/useWidth";

interface Props {
  points: Point[];
  period: Period;
  showRange: boolean;
  height: number;
  title?: string;                // a small chart's group (nationality / region), drawn above it
  compact?: boolean;
  startsAtForecast?: boolean;    // the first point is the forecast date (false on a later page of the daily view)
  forecastDate?: string;
}

const WHERE: Record<Period, string> = { day: "on this day", week: "in this week", month: "in this month" };

/** Bars per period (normal case) with the 80% range as a line through each bar when switched on. Pure SVG drawn at
 *  the container's real width, so text keeps its size. The y axis spans only the values shown (no empty half when
 *  nothing is negative). Hovering a bar shows its period, extra guests and range. */
export function EffectChart({ points, period, showRange, height, title, compact, startsAtForecast = true, forecastDate }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box, 800);
  const [hover, setHover] = useState<number | null>(null);

  // the full-size chart's words are big on purpose: the axis title, the group, the week / day / month names
  const axisText = `Extra hotel guests per ${period}`;
  const right = 12;
  const top = compact ? (title ? 34 : 16) : title ? 88 : 40;            // room above the plot for the "forecast date" label
  const bottom = compact ? 8 : period === "day" ? 96 : 104;
  const plotHeight = height - top - bottom;
  const axisFont = Math.min(34, Math.floor(plotHeight / (axisText.length * 0.5)));   // the side title fits the plot's height
  const left = compact ? 70 : axisFont + 100;
  const plotWidth = Math.max(50, width - left - right);
  const hasRange = (point: Point) => showRange && !(point.low === 0 && point.high === 0);
  const values = points.flatMap((p) => (hasRange(p) ? [p.normal, p.low, p.high] : [p.normal]));
  const { low, high, ticks } = niceScale(Math.min(0, ...values), Math.max(0, ...values), compact ? 3 : 5);
  const y = (value: number) => top + (plotHeight * (high - value)) / (high - low);
  const slot = plotWidth / Math.max(1, points.length);
  const barWidth = Math.min(period === "day" ? 64 : 48, slot * 0.6);
  const labelFont = Math.min(34, Math.max(20, Math.floor(slot / 1.9))), monthFont = 38;
  const labelEvery = Math.max(1, Math.ceil((labelFont * (period === "month" ? 2.2 : 1.6)) / slot));   // keep x labels from touching
  const tickFont = compact ? 15 : 22;

  // month names under the weekly axis ("Sep", "Jan 2026"), skipping one that would run into the one before
  const monthText = (index: number) => {
    const point = points[index], previous = points[index - 1], next = points[index + 1];
    const lonely = index === 0 && next !== undefined && next.start.slice(0, 7) !== point.start.slice(0, 7);   // the forecast-date anchor alone in its month
    if (period !== "week" || lonely || (index > 0 && point.start.slice(0, 7) === previous.start.slice(0, 7))) return null;
    const newYear = index > 0 && point.start.slice(0, 4) !== previous.start.slice(0, 4);
    return `${monthName(point.start)}${newYear ? ` ${point.start.slice(0, 4)}` : ""}`;
  };
  const monthLabels = new Map<number, string>();
  let monthEnd = -Infinity;
  points.forEach((_, index) => {
    const text = monthText(index);
    const x = left + slot * (index + 0.5) - barWidth / 2;
    if (text && x >= monthEnd + 16) { monthLabels.set(index, text); monthEnd = x + text.length * monthFont * 0.5; }
  });

  const hovered = hover === null ? null : points[hover];
  const hoverX = hover === null ? 0 : left + slot * (hover + 0.5);
  const hoverTop = hovered ? Math.min(y(hovered.normal), y(0), hasRange(hovered) ? y(hovered.high) : Infinity) : 0;

  return (
    <div className="effect-box" ref={box}>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="effect" onMouseLeave={() => setHover(null)}>
        {title && <text x={compact ? left : 0} y={compact ? 20 : 40} fontSize={compact ? 17 : 34} fontWeight={700} fill="var(--violet)">{title}</text>}
        {hover !== null && <rect className="col-hot" x={left + slot * hover} y={top} width={slot} height={plotHeight} />}
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={left} x2={left + plotWidth} y1={y(tick)} y2={y(tick)} className={tick === 0 ? "zero" : "grid"} />
            <text x={left - 10} y={y(tick) + tickFont / 3} fontSize={tickFont} fill="var(--ink)" textAnchor="end">{signed(tick)}</text>
          </g>
        ))}
        {points.map((point, index) => {
          const cx = left + slot * (index + 0.5);
          const barTop = Math.min(y(point.normal), y(0));
          const anchor = index === 0 && startsAtForecast;
          return (
            <g key={point.start}>
              {anchor && <line x1={cx} x2={cx} y1={compact ? top : top - 6} y2={top + plotHeight} stroke="var(--violet)" strokeDasharray="4 4" />}
              {anchor && !compact && <text x={cx} y={top - 12} fontSize={18} fontWeight={700} fill="var(--violet)" textAnchor="middle">forecast date</text>}
              <rect className={`bar${hover === index ? " hot" : ""}`} x={cx - barWidth / 2} y={barTop} width={barWidth} height={Math.abs(y(point.normal) - y(0))} rx={3} />
              {hasRange(point) && (
                <g stroke="var(--ink)">
                  <line x1={cx} x2={cx} y1={y(point.high)} y2={y(point.low)} strokeWidth={1.2} />
                  <line x1={cx - 6} x2={cx + 6} y1={y(point.high)} y2={y(point.high)} strokeWidth={2} />
                  <line x1={cx - 6} x2={cx + 6} y1={y(point.low)} y2={y(point.low)} strokeWidth={2} />
                </g>
              )}
              {!compact && period === "day" && (
                <>
                  <text x={cx} y={height - bottom + 40} fontSize={labelFont} fontWeight={700} fill="var(--ink)" textAnchor="middle">{dayName(point.start)}</text>
                  <text x={cx} y={height - bottom + 80} fontSize={Math.min(26, Math.floor(slot / 3.6))} fill="var(--grey)" textAnchor="middle">{Number(point.start.slice(8))} {monthName(point.start)}</text>
                </>
              )}
              {!compact && period !== "day" && index % labelEvery === 0 && <text x={cx} y={height - bottom + 40} fontSize={labelFont} fontWeight={700} fill="var(--ink)" textAnchor="middle">{period === "month" ? monthName(point.start) : point.label}</text>}
              {!compact && period === "month" && (index === 0 || point.start.slice(5, 7) === "01") && <text x={cx} y={height - bottom + 90} fontSize={monthFont} fontWeight={700} fill="var(--violet)" textAnchor="middle">{point.start.slice(0, 4)}</text>}
              {!compact && monthLabels.has(index) && <text x={cx - barWidth / 2} y={height - bottom + 90} fontSize={monthFont} fontWeight={700} fill="var(--violet)">{monthLabels.get(index)}</text>}
            </g>
          );
        })}
        {!compact && (
          <text transform={`translate(${axisFont},${top + plotHeight / 2}) rotate(-90)`} fontSize={axisFont} fontWeight={700} fill="var(--ink)" textAnchor="middle">{axisText}</text>
        )}
        {points.map((point, index) => (
          <rect key={point.start} className="hit" x={left + slot * index} y={top} width={slot} height={plotHeight} onMouseEnter={() => setHover(index)} />
        ))}
      </svg>
      {hovered && (
        <div className="chart-tip" style={{ left: Math.min(Math.max(hoverX, 120), width - 120), top: Math.max(hoverTop - 10, 0) }}>
          {title && <span className="tip-group">{title}</span>}
          <span className="tip-head">{periodText(hovered.start, period)}</span>
          {/* the number is what matters: big and bold; the date is already clear from the axis */}
          <b className={`tip-number${hovered.normal < 0 ? " neg" : ""}`}>{Math.round(hovered.normal) === 0 ? "0" : signed(hovered.normal)}</b>
          <span className="tip-words">{Math.round(hovered.normal) === 0 ? `no change ${WHERE[period]}` : `extra hotel guests ${WHERE[period]}`}</span>
          {hasRange(hovered) && <span className="tip-range">80% range: {signed(hovered.low)} to {signed(hovered.high)}</span>}
          {period === "day" && hovered.normal !== 0 && <span className="tip-range">No range at day level</span>}
          {hover === 0 && startsAtForecast && forecastDate && <span className="tip-range">Forecast date: {shortDate(forecastDate)}</span>}
        </div>
      )}
    </div>
  );
}

/** Axis limits hugging [min, max] (0 always inside, 5% headroom, no rounding up to the next tick) and round ticks
 *  inside them, about `count` of them. */
function niceScale(min: number, max: number, count: number) {
  if (max - min < 1e-9) max = min + 10;                       // nothing to show yet: a small positive axis
  const raw = (max - min) / count;
  const magnitude = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= raw) ?? 10 * magnitude;
  const low = min < 0 ? min * 1.05 : 0;
  const high = max > 0 ? max * 1.05 : 0;
  const ticks: number[] = [];
  for (let value = Math.ceil(low / step) * step; value <= high; value += step) ticks.push(Math.round(value * 100) / 100);
  return { low, high, ticks };
}
