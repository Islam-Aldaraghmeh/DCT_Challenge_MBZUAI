import { useState, type ReactNode } from "react";
import type { RouteInfo } from "../../api/types";
import { groupByRegion } from "./useRoutes";

interface Props {
  routes: RouteInfo[];
  search?: string;                         // while typing, every match is shown open
  marked?: Set<string>;                    // routes already in the scenario: highlighted
  leaf: (route: RouteInfo) => ReactNode;   // what one airline's row shows and does
}

/** Every route as region → country ▾ → city ▾ → airline. Regions are headings; a country opens to its cities and a
 *  city to its airlines. Used by the All routes tab and by Add a change (edit a route / switch a route off). */
export function RouteTree({ routes, search = "", marked = new Set(), leaf }: Props) {
  const [opened, setOpened] = useState<Set<string>>(new Set());
  const query = search.trim().toLowerCase();
  const shown = routes.filter((route) => `${route.city} ${route.country} ${route.airline}`.toLowerCase().includes(query));
  const isOpen = (key: string) => query !== "" || opened.has(key);
  const toggle = (key: string) => setOpened((now) => {
    const next = new Set(now);
    if (next.has(key)) next.delete(key); else next.add(key);
    return next;
  });

  if (shown.length === 0) return <p className="muted tree-none">No route matches “{search}”.</p>;
  return (
    <div className="tree">
      {groupByRegion(shown).map(([region, inRegion]) => (
        <section key={region} className="tree-region">
          <div className="rgh">{region}<em>{inRegion.length} {inRegion.length === 1 ? "route" : "routes"}</em></div>
          {nest(inRegion, (r) => r.country).map(([country, inCountry]) => {
            const countryKey = `c:${country}`;
            const cities = nest(inCountry, (r) => r.city);
            const changes = inCountry.filter((r) => marked.has(r.route)).length;
            return (
              <div key={country} className="tree-country">
                <button className="tree-row country" onClick={() => toggle(countryKey)} aria-expanded={isOpen(countryKey)}>
                  <span className={`chev${isOpen(countryKey) ? " open" : ""}`}>▸</span>
                  <b>{country}</b>
                  {changes > 0 && <span className="tree-changed">{changes} in scenario</span>}
                  <em>{cities.length} {cities.length === 1 ? "city" : "cities"} · {inCountry.length} {inCountry.length === 1 ? "route" : "routes"}</em>
                </button>
                {isOpen(countryKey) && cities.map(([city, inCity]) => {
                  const cityKey = `t:${country}|${city}`;
                  return (
                    <div key={city} className="tree-city">
                      <button className="tree-row city" onClick={() => toggle(cityKey)} aria-expanded={isOpen(cityKey)}>
                        <span className={`chev${isOpen(cityKey) ? " open" : ""}`}>▸</span>
                        <b>{city}</b>
                        <em>{inCity.length} {inCity.length === 1 ? "airline" : "airlines"}</em>
                      </button>
                      {isOpen(cityKey) && (
                        <div className="tree-leaves">
                          {inCity.map((route) => <div key={route.route} className={`tree-leaf${marked.has(route.route) ? " ch" : ""}`}>{leaf(route)}</div>)}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })}
        </section>
      ))}
    </div>
  );
}

/** Items grouped by a key, keys A–Z, items A–Z by airline. */
function nest(routes: RouteInfo[], key: (route: RouteInfo) => string): [string, RouteInfo[]][] {
  const groups = new Map<string, RouteInfo[]>();
  for (const route of routes) {
    if (!groups.has(key(route))) groups.set(key(route), []);
    groups.get(key(route))!.push(route);
  }
  return [...groups.entries()].sort((a, b) => a[0].localeCompare(b[0]))
    .map(([name, items]) => [name, items.sort((a, b) => a.airline.localeCompare(b.airline))]);
}
