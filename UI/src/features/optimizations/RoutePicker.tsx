import { useEffect, useRef, useState } from "react";
import type { RouteInfo } from "../../api/types";
import { RouteTree } from "../flights/RouteTree";

/** One button in a question that names a route; a click opens a panel with a search box and the routes as
 *  region → country → city → airline. Picking an airline closes it. */
export function RoutePicker({ routes, value, onPick }: { routes: RouteInfo[]; value: RouteInfo | undefined; onPick: (route: RouteInfo) => void }) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const box = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent | KeyboardEvent) => {
      if (event instanceof KeyboardEvent ? event.key === "Escape" : !box.current?.contains(event.target as Node)) setOpen(false);
    };
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", close);
    return () => { window.removeEventListener("mousedown", close); window.removeEventListener("keydown", close); };
  }, [open]);

  return (
    <span className="np" ref={box}>
      <button className="q-pill np-button" onClick={() => setOpen(!open)} aria-expanded={open}>
        {value ? `${value.city} · ${value.airline}` : "pick a route"} <span className="np-caret">▾</span>
      </button>
      {open && (
        <div className="np-panel">
          <div className="np-top"><input className="find np-find" placeholder="Find a country, city or airline" value={search} onChange={(e) => setSearch(e.target.value)} autoFocus /></div>
          <RouteTree routes={routes} search={search} marked={new Set(value ? [value.route] : [])} leaf={(route) => (
            <button className="tree-pick" onClick={() => { onPick(route); setOpen(false); setSearch(""); }}>
              <b>{route.airline}</b><small>{route.seats_per_day} seats/day · {route.days_per_week} days a week</small>
            </button>
          )} />
        </div>
      )}
    </span>
  );
}
