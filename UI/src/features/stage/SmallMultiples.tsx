import type { Period, Point, Series } from "../../api/types";
import { signed } from "../../lib/format";
import { EffectChart } from "./EffectChart";

interface Props {
  series: Series[];
  period: Period;
  showRange: boolean;
  visible: (points: Point[]) => Point[];      // the daily view shows one week at a time
  startsAtForecast: boolean;
  forecastDate: string;
}

/** One small chart per nationality or region, total on the right. */
export function SmallMultiples({ series, period, showRange, visible, startsAtForecast, forecastDate }: Props) {
  if (series.length === 0) return <div className="blank">Nothing to split: the scenario changes no guests.</div>;
  return (
    <div className="multiples">
      {series.map((one) => (
        <div key={one.label} className="multiple">
          <EffectChart points={visible(one.points)} period={period} showRange={showRange} height={500} title={one.label}
            startsAtForecast={startsAtForecast} forecastDate={forecastDate} />
          <b className={one.normal >= 0 ? "good" : "bad"}>{signed(one.normal)}<small>{signed(one.low)} to {signed(one.high)}</small></b>
        </div>
      ))}
    </div>
  );
}
