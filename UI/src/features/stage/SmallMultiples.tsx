import type { Period, Series } from "../../api/types";
import { signed } from "../../lib/format";
import { EffectChart } from "./EffectChart";

/** One small chart per nationality or region, total on the right. */
export function SmallMultiples({ series, period, showRange }: { series: Series[]; period: Period; showRange: boolean }) {
  if (series.length === 0) return <div className="blank">Nothing to split: the scenario changes no guests.</div>;
  return (
    <div className="multiples">
      {series.map((one) => (
        <div key={one.label} className="multiple">
          <EffectChart points={one.points} period={period} showRange={showRange} height={200} title={one.label} compact />
          <b className={one.normal >= 0 ? "good" : "bad"}>{signed(one.normal)}<small>{signed(one.low)} to {signed(one.high)}</small></b>
        </div>
      ))}
    </div>
  );
}
