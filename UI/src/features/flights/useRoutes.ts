/** The current routes and countries from the backend, fetched once and shared. */
import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { CountryInfo, RouteInfo } from "../../api/types";

let routesCache: RouteInfo[] | null = null;
let countriesCache: CountryInfo[] | null = null;

export function useRoutes() {
  const [routes, setRoutes] = useState<RouteInfo[]>(routesCache ?? []);
  useEffect(() => {
    if (routesCache) return;
    api.routes().then((data) => { routesCache = data; setRoutes(data); }).catch(() => setRoutes([]));
  }, []);
  return routes;
}

export function useCountries() {
  const [countries, setCountries] = useState<CountryInfo[]>(countriesCache ?? []);
  useEffect(() => {
    if (countriesCache) return;
    api.countries().then((data) => { countriesCache = data; setCountries(data); }).catch(() => setCountries([]));
  }, []);
  return countries;
}

/** Routes grouped by region, regions in a fixed order. */
export const REGION_ORDER = ["Gulf", "Middle East & Africa", "South Asia", "Western Europe", "Eastern Europe & Turkey", "Russia & CIS", "East Asia & Pacific", "Americas"];

export function groupByRegion<T extends { region: string | null }>(items: T[]): [string, T[]][] {
  const groups = new Map<string, T[]>();
  for (const item of items) {
    const region = item.region ?? "Other";
    if (!groups.has(region)) groups.set(region, []);
    groups.get(region)!.push(item);
  }
  const order = [...REGION_ORDER, "Other"];
  return [...groups.entries()].sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
}
