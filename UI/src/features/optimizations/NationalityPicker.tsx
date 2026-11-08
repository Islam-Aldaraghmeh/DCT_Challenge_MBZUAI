import { useEffect, useRef, useState } from "react";
import type { CountryInfo } from "../../api/types";

interface Props {
  regions: [string, CountryInfo[]][];      // the nationalities with hotel data, by region
  picked: Set<string>;                     // empty = all
  label: string;                           // what the button says: "hotel guests in total", "India guests"…
  onToggle: (names: string[]) => void;     // pick, or drop, these (all of a region at once)
  onAll: () => void;
}

/** One button in the question; a click opens a small panel: type to find, click a region for all of its countries
 *  or a country on its own. Click outside or press Escape to close. */
export function NationalityPicker({ regions, picked, label, onToggle, onAll }: Props) {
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

  const query = search.trim().toLowerCase();
  const shown = regions
    .map(([region, items]) => [region, region.toLowerCase().includes(query) ? items : items.filter((c) => c.country.toLowerCase().includes(query))] as const)
    .filter(([, items]) => items.length > 0);

  return (
    <span className="np" ref={box}>
      <button className="q-pill np-button" onClick={() => setOpen(!open)} aria-expanded={open}>{label} <span className="np-caret">▾</span></button>
      {open && (
        <div className="np-panel">
          <div className="np-top">
            <input className="find np-find" placeholder="Find a country or region" value={search} onChange={(e) => setSearch(e.target.value)} autoFocus />
            <button className={`chip${picked.size === 0 ? " on" : ""}`} onClick={onAll}>All</button>
            <button className="btn btn-primary btn-small" onClick={() => setOpen(false)}>Done</button>
          </div>
          {shown.map(([region, items]) => {
            const names = items.map((c) => c.country);
            const full = names.every((name) => picked.has(name));
            return (
              <div key={region} className="np-row">
                <button className={`np-region${full ? " on" : ""}`} onClick={() => onToggle(names)}>{region}</button>
                <span className="np-countries">
                  {items.map((c) => (
                    <button key={c.country} className={`np-country${picked.has(c.country) ? " on" : ""}`} onClick={() => onToggle([c.country])}>{c.country}</button>
                  ))}
                </span>
              </div>
            );
          })}
          {shown.length === 0 && <p className="muted">Nothing matches “{search}”.</p>}
        </div>
      )}
    </span>
  );
}
