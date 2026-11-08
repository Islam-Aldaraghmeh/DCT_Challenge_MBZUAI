import type { Period, Point, Series } from "../../api/types";
import { signed } from "../../lib/format";
import { REGION_ORDER, knownCountry, useCountries } from "../flights/useRoutes";
import { EffectChart } from "./EffectChart";

interface Props {
  series: Series[];
  period: Period;
  showRange: boolean;
  visible: (points: Point[]) => Point[];      // the daily and weekly views show one page at a time
  startsAtForecast: boolean;
  forecastDate: string;
  byRegion?: boolean;                         // nationality view: the charts sit under their region's heading
}

/** One chart per nationality or region, total on the right. In the nationality view the charts are grouped under
 *  region headings, regions in the usual order (a nationality with no flights in the data goes under "Other"). */
export function SmallMultiples({ series, period, showRange, visible, startsAtForecast, forecastDate, byRegion }: Props) {
  const countries = useCountries();
  if (series.length === 0) return <div className="blank">Nothing to split: the scenario changes no guests.</div>;

  const chart = (one: Series) => (
    <div key={one.label} className="multiple">
      <EffectChart points={visible(one.points)} period={period} showRange={showRange} height={500} title={one.label}
        startsAtForecast={startsAtForecast} forecastDate={forecastDate} />
      <b className={one.normal >= 0 ? "good" : "bad"}>{signed(one.normal)}<small>{signed(one.low)} to {signed(one.high)}</small></b>
    </div>
  );
  if (!byRegion) return <div className="multiples">{series.map(chart)}</div>;

  const groups = new Map<string, Series[]>();
  for (const one of series) {
    const region = knownCountry(one.label, countries)?.region ?? "Other";
    if (!groups.has(region)) groups.set(region, []);
    groups.get(region)!.push(one);
  }
  const order = [...REGION_ORDER, "Other"];
  const regions = [...groups.entries()].sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
  return (
    <div className="multiples">
      {regions.map(([region, items]) => (
        <section key={region} className="multiples-region">
          <h3 className="region-head">{region}<em>{items.length} {items.length === 1 ? "nationality" : "nationalities"}</em></h3>
          {items.map(chart)}
        </section>
      ))}
    </div>
  );
}
