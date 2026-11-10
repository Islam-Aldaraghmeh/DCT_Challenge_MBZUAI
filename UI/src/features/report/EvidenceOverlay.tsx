import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { ChainMonth, ChainResponse, ChainStep, ScenarioResponse } from "../../api/types";
import { Overlay } from "../../components/Overlay";
import { useScenario } from "../../state/ScenarioContext";
import { toRequest } from "../../state/scenario";
import { n0, signed } from "../../lib/format";
import "./report.css";

/** Steps whose values are shares (shown as a percent) or multipliers (two decimals); every other step is a count. */
const PERCENT = new Set(["seats_filled", "stay_share"]);
const MULTIPLIER = new Set(["fill", "conversion", "season"]);
const show = (key: string, value: number) =>
  PERCENT.has(key) ? `${Math.round(value * 100)}%` : MULTIPLIER.has(key) ? value.toFixed(2) : n0(value);
const monthLabel = (month: string) => new Date(`${month}-01T00:00:00`).toLocaleString("en-GB", { month: "short" });

/** Evidence: how the scenario's number was built. One changed route at a time, its conversion chain from seats to hotel
 *  guests as step cards, monthly: where each step comes from (the source chip), its value per month and, on the
 *  two model steps, what drove it. Asked for once, when the tab opens. */
export function EvidenceOverlay({ result, onClose }: { result: ScenarioResponse; onClose: () => void }) {
  const { state } = useScenario();
  const [chain, setChain] = useState<ChainResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [at, setAt] = useState(0);

  useEffect(() => {
    let alive = true;
    api.chain(toRequest(state)).then((response) => alive && setChain(response))
      .catch((reason) => alive && setError(String(reason instanceof Error ? reason.message : reason)));
    return () => { alive = false; };
    // asked for once, when the tab opens
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const route = chain?.routes[at];
  const total = chain ?? result;
  return (
    <Overlay title="Evidence" onClose={onClose}>
      <div className="chain-total">
        <span>The scenario brings</span>
        <b>{signed(total.normal)}</b>
        <span className="chain-range"><span className="low">{signed(total.low)}</span> to <span className="high">{signed(total.high)}</span></span>
        <span>hotel guests</span>
      </div>

      {error && <p className="error">{/404|Not Found/i.test(error) ? "The backend does not answer /api/chain yet: this tab needs it." : error}</p>}
      {!chain && !error && <p className="chain-wait">Building the chain…</p>}

      {chain && (
        <>
          <div className="chain-legend">
            {Object.entries(chain.legend).map(([word, meaning]) => (
              <span key={word}><em className={`provenance ${word}`}>{word}</em> {meaning}</span>
            ))}
          </div>

          {chain.routes.length > 1 && (
            <div className="chain-tabs">
              <button className="chain-arrow" onClick={() => setAt(Math.max(0, at - 1))} disabled={at === 0} aria-label="Previous route">←</button>
              {chain.routes.map((one, index) => (
                <button key={one.route} className={index === at ? "on" : ""} onClick={() => setAt(index)}>{one.label}</button>
              ))}
              <button className="chain-arrow" onClick={() => setAt(Math.min(chain.routes.length - 1, at + 1))} disabled={at === chain.routes.length - 1} aria-label="Next route">→</button>
            </div>
          )}

          {route && (
            <section className="chain">
              <h3 className="chain-route">{route.label}</h3>
              {route.steps.map((step, index) => (
                <div key={step.key} className="chain-step-wrap">
                  {index > 0 && <span className="chain-link" aria-hidden="true">↓</span>}
                  <StepCard step={step} />
                </div>
              ))}
            </section>
          )}
        </>
      )}
    </Overlay>
  );
}

/** A driver as one precise term (Schedule, Momentum, History, Calendar, Route age), explained by the team when presenting. */
const DRIVERS: [RegExp, string][] = [
  [/^the schedule itself/i, "Schedule"],
  [/^the route's last four weeks/i, "Momentum"],
  [/^what the route did on the same days last year/i, "History"],
  [/^the calendar of these days/i, "Calendar"],
  [/^the route's age/i, "Route age"],
];
/** The driver's size in the unit of the next step: staying passengers a month, signed. */
const driverEffect = (passengers: number) => `${passengers >= 0 ? "+" : "\u2212"}${Math.abs(Math.round(passengers)).toLocaleString()} passengers a month`;
const driverName = (text: string) => DRIVERS.find(([pattern]) => pattern.test(text))?.[1]
  ?? (text.split(":")[0].replace(/\([^)]*\)|[\d.,%]+/g, "").trim().replace(/^./, (c) => c.toUpperCase()));

/** One step of the chain: title and source chip, a small bar per month, and its drivers. */
function StepCard({ step }: { step: ChainStep }) {
  return (
    <article className="chain-step">
      <header>
        <h4>{step.title}</h4>
        <em className={`provenance ${step.source}`}>{step.source}</em>
      </header>
      <MonthBars step={step} />
      {step.drivers.length > 0 && (
        <ul className="chain-drivers">
          {[...step.drivers].sort((a, b) => Math.abs(b.effect) - Math.abs(a.effect)).map((driver, index) => (
            <li key={driver.text}>
              <span className={`driver-rank ${driver.effect >= 0 ? "up" : "down"}`} title={driver.effect >= 0 ? "pushed it up" : "pushed it down"}>{index + 1}</span>
              <span className="driver-text" title={driver.text}>{driver.name || driverName(driver.text)} <span className="driver-effect">{driverEffect(driver.effect)}</span></span>
            </li>
          ))}
        </ul>
      )}
      {step.drivers.length === 0 && step.drivers_note && <p className="driver-text">{step.drivers_note}</p>}
    </article>
  );
}

const BAR = 34, PLOT = 90;

/** One column per month: the value, a bar (with the 80% range as a thin line on modelled steps), and the month. All columns share one scale. */
function MonthBars({ step }: { step: ChainStep }) {
  const ranged = (m: ChainMonth) => step.source === "modelled" && m.low != null && m.high != null;
  const values = step.months.flatMap((m) => (ranged(m) ? [m.value, m.low!, m.high!] : [m.value]));
  const high = Math.max(0, ...values), low = Math.min(0, ...values);
  const span = high - low || 1;
  const y = (value: number) => ((high - value) / span) * PLOT;
  return (
    <div className="chain-bars">
      {step.months.map((m) => (
        <div key={m.month} className="chain-month">
          <span className="val">{show(step.key, m.value)}</span>
          <svg width={BAR + 16} height={PLOT} aria-hidden="true">
            <line x1={0} x2={BAR + 16} y1={y(0)} y2={y(0)} className="base" />
            <rect x={8} y={Math.min(y(m.value), y(0))} width={BAR} height={Math.max(Math.abs(y(m.value) - y(0)), 1)} className={m.value < 0 ? "bar neg" : "bar"} />
            {ranged(m) && <line x1={8 + BAR / 2} x2={8 + BAR / 2} y1={y(m.high!)} y2={y(m.low!)} className="range" />}
          </svg>
          <span className="mon">{monthLabel(m.month)}</span>
          {ranged(m) && <span className="mrange">{show(step.key, m.low!)}–{show(step.key, m.high!)}</span>}
        </div>
      ))}
    </div>
  );
}
