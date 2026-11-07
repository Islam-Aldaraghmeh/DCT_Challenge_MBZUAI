import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { RankRow } from "../../api/types";

const SEASONS: Record<string, [string, string]> = {
  "Sep–Nov 2025": ["2025-09-01", "2025-11-30"],
  "Dec 2025–Feb 2026": ["2025-12-01", "2026-02-28"],
  "whole window": ["2025-08-01", "2026-02-28"],
};

/** Hotel guests per 100 seats by departure country, with the conversion rate's 80% range. */
export function BestMarkets({ onBack }: { onBack: () => void }) {
  const [season, setSeason] = useState("Sep–Nov 2025");
  const [rows, setRows] = useState<RankRow[]>([]);
  useEffect(() => { const [start, end] = SEASONS[season]; api.rank(start, end).then(setRows).catch(() => setRows([])); }, [season]);
  const max = Math.max(1, ...rows.map((row) => row.high_per_100));

  return (
    <div className="page">
      <button className="back" onClick={onBack}>← All optimizations</button>
      <div className="q">Best markets per seat in
        <select value={season} onChange={(e) => setSeason(e.target.value)}>{Object.keys(SEASONS).map((s) => <option key={s}>{s}</option>)}</select>
      </div>
      <div className="out">
        {rows.length > 0 && <p className="ans">In {season}, <b>{rows[0].country}</b> brings the most hotel guests per 100 seats ({rows[0].guests_per_100_seats}). Own nationality, measured rates; seats on all its routes.</p>}
        <p className="how"><span className="sq" /> Bar: hotel guests per 100 seats <span className="tk" /> 80% range of the conversion rate</p>
        <div className="rks">
          {rows.slice(0, 15).map((row, index) => (
            <div key={row.country} className="rk">
              <span className="n">{index + 1}</span><b>{row.country}</b>
              <span className="br">
                <i style={{ width: `${(100 * row.guests_per_100_seats) / max}%` }} />
                <s style={{ left: `${(100 * row.low_per_100) / max}%`, width: `${(100 * (row.high_per_100 - row.low_per_100)) / max}%` }} />
              </span>
              <span className="val">{row.guests_per_100_seats}</span>
              <span className={`provenance src ${row.source === "measured" ? "measured" : "assumed"}`}>{row.source}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
