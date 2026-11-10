import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { GuestNightsResponse } from "../../api/types";
import { Overlay } from "../../components/Overlay";
import { useScenario } from "../../state/ScenarioContext";
import { toRequest } from "../../state/scenario";
import { n0, pct, signed } from "../../lib/format";
import "./report.css";

const monthWord = (month: string) => new Date(`${month}-01T00:00:00`).toLocaleString("en-GB", { month: "short", year: "numeric" });

/** Hotel nights: the scenario's extra guests turned into guest nights and revenue, in four lines. The stay rate
 *  (1 - the departure model's rate, over the scenario's months), the nights per guest it implies, the guest nights,
 *  and the revenue at the price the planner types. Asked for once, when the tab opens. */
export function NightsOverlay({ onClose }: { onClose: () => void }) {
  const { state } = useScenario();
  const [nights, setNights] = useState<GuestNightsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [price, setPrice] = useState("");

  useEffect(() => {
    let alive = true;
    api.guestNights(toRequest(state)).then((response) => alive && setNights(response))
      .catch((reason) => alive && setError(String(reason instanceof Error ? reason.message : reason)));
    return () => { alive = false; };
    // asked for once, when the tab opens
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const priceNumber = Number(price);
  const hasPrice = price.trim() !== "" && Number.isFinite(priceNumber) && priceNumber >= 0;
  const months = nights?.stay_months ?? [];
  const span = months.length ? (months.length === 1 ? monthWord(months[0].month) : `${monthWord(months[0].month)} to ${monthWord(months[months.length - 1].month)}`) : "";

  return (
    <Overlay title="Hotel nights" onClose={onClose}>
      {error && <p className="error">{error}</p>}
      {!nights && !error && <p className="chain-wait">Rolling the house forward…</p>}

      {nights && nights.stay_rate !== null && nights.nights_per_guest !== null && nights.chain_nights !== null && (
        <div className="nights">
          <div className="nights-top">
            <em className={`provenance ${nights.stay_source}`}>{nights.stay_source}</em>
            <b>{pct(nights.stay_rate)}</b>
            <span>of the guests in house stay another night</span>
            {nights.stay_rate_low !== null && nights.stay_rate_high !== null && (
              <span className="nights-range">{pct(nights.stay_rate_low)} to {pct(nights.stay_rate_high)} by month, {span}</span>
            )}
          </div>

          <div className="nights-line">
            <span>Nights per guest</span>
            <span className="nights-how">1 ÷ (1 − {pct(nights.stay_rate)})</span>
            <b>{nights.nights_per_guest.toFixed(1)}</b>
          </div>
          <div className="nights-line">
            <span>Guest nights</span>
            <span className="nights-how">{signed(nights.extra_guests)} guests × {nights.nights_per_guest.toFixed(1)}</span>
            <b>{signed(nights.chain_nights)}
              {nights.chain_low !== null && nights.chain_high !== null && (
                <span className="chain-range"> <span className="low">{signed(nights.chain_low)}</span> to <span className="high">{signed(nights.chain_high)}</span></span>
              )}
            </b>
          </div>
          <div className="nights-line">
            <label htmlFor="nights-price">Price of one guest night</label>
            <span className="nights-how">AED</span>
            <input id="nights-price" type="number" min={0} step={10} inputMode="decimal" value={price} onChange={(event) => setPrice(event.target.value)} />
          </div>
          <div className="nights-line nights-revenue">
            <span>Revenue</span>
            <span className="nights-how">{hasPrice ? `${signed(nights.chain_nights)} × ${n0(priceNumber)}` : ""}</span>
            <b>{hasPrice ? `${signed(nights.chain_nights * priceNumber)} AED` : "—"}
              {hasPrice && nights.chain_low !== null && nights.chain_high !== null && (
                <span className="chain-range"> <span className="low">{signed(nights.chain_low * priceNumber)}</span> to <span className="high">{signed(nights.chain_high * priceNumber)}</span></span>
              )}
            </b>
          </div>
        </div>
      )}
      {nights && nights.stay_rate === null && <p className="chain-wait">The scenario brings no extra guests to roll forward.</p>}
    </Overlay>
  );
}
