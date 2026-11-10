import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { useScenario } from "../../state/ScenarioContext";
import { toRequest, type FlightRow } from "../../state/scenario";

interface Share { name: string; share: number }
const cache = new Map<string, Share[]>();

/** "Region estimate": the other nationalities on this route's flights, as the model spreads them (the country's resident
 *  mix). Read from the backend by running a probe change on the route with the region estimate on and taking its nationality split
 *  without the route's own nationality. */
export function OthersMix({ row }: { row: FlightRow }) {
  const { state } = useScenario();
  const key = `${row.route}|${row.country}`;
  const [mix, setMix] = useState<Share[] | null>(cache.get(key) ?? null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (cache.has(key)) return;
    let alive = true;
    // an existing route: a probe of +100 seats a day over the window (the split does not depend on the size); a new
    // route: its own change
    const request = row.type === "new_route"
      ? toRequest({ ...state, rows: [{ ...row, on: true }], overrides: { ...state.overrides, [row.route]: { others: "region" } } })
      : { edits: [{ type: "add_seats" as const, route: row.route, seats: 100, start: state.window.start, end: state.window.end }], route_overrides: { [row.route]: { others: "region" as const } } };
    api.scenario(request).then((result) => {
      const split = result.views.find((view) => view.breakdown === "nationality")?.series ?? [];
      const own = row.country.toLowerCase();
      const others = split.filter((one) => one.label.toLowerCase() !== own).map((one) => ({ name: one.label, value: Math.abs(one.normal) }));
      const total = others.reduce((sum, one) => sum + one.value, 0);
      const shares = total > 0 ? others.map((one) => ({ name: one.name, share: one.value / total })).filter((one) => one.share >= 0.005).sort((a, b) => b.share - a.share) : [];
      cache.set(key, shares);
      if (alive) setMix(shares);
    }).catch(() => alive && setFailed(true));
    return () => { alive = false; };
    // asked for once per route
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  if (failed) return <p className="error">Could not read the mix from the backend.</p>;
  if (!mix) return <p className="mix-wait">Reading the mix…</p>;
  if (mix.length === 0) return <p className="mix-wait">No other nationalities for this country.</p>;
  const shown = mix.slice(0, 8);
  const rest = mix.slice(8).reduce((sum, one) => sum + one.share, 0);
  const top = shown[0].share;
  return (
    <div className="mix">
      <b className="mix-title">Other nationalities on these flights</b>
      {[...shown, ...(rest > 0 ? [{ name: "The rest", share: rest }] : [])].map((one) => (
        <div key={one.name} className="mix-row">
          <span className="mix-name">{one.name}</span>
          <span className="mix-bar"><i style={{ width: `${(one.share / top) * 100}%` }} /></span>
          <b className="mix-pct">{Math.round(one.share * 100)}%</b>
        </div>
      ))}
    </div>
  );
}
