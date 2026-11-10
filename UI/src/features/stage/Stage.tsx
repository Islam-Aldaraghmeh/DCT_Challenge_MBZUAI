import { useEffect, useState } from "react";
import type { Period, Point } from "../../api/types";
import { useScenario } from "../../state/ScenarioContext";
import { addDays, emptyPoints, spanText } from "../../lib/dates";
import { ViewMenu } from "./ViewMenu";
import { EffectChart } from "./EffectChart";
import { SmallMultiples, Total } from "./SmallMultiples";
import { RouteCardPanel } from "./RouteCardPanel";
import { EvidenceOverlay } from "../report/EvidenceOverlay";
import { NightsOverlay } from "../report/NightsOverlay";
import "./stage.css";

// the daily and weekly views show a page at a time (so their labels stay big), moved with Earlier / Later
// ?overlay=evidence opens the Evidence tab once, as soon as there is a result (e.g. after a ?demo run)
let evidenceFromAddress = new URLSearchParams(window.location.search).get("overlay") === "evidence";

const PAGE: Record<Period, number> = { day: 7, week: 8, month: Infinity };
const PAGE_WORDS: Record<Period, string> = { day: "7 days", week: "8 weeks", month: "" };

/** The right panel: the title with the year, the view menu, the summary and the chart. An empty chart before any run. */
export function Stage() {
  const { state, isStale } = useScenario();
  const [overlay, setOverlay] = useState<"evidence" | "nights" | null>(null);
  const result = state.result;
  const { period, breakdown } = state.view;
  const showRange = state.view.showRange && period !== "day";     // no range at day level: see ViewMenu
  const view = result?.views.find((v) => v.period === period && v.breakdown === breakdown);
  const years = result?.years ?? [Number(state.forecastDate.slice(0, 4)), Number(state.window.end.slice(0, 4))];
  const yearTitle = [...new Set(years)].join("–");

  // paging: starts at the first period the scenario changes anything; a new result or period starts over
  const [pageStart, setPageStart] = useState<number | null>(null);
  useEffect(() => setPageStart(null), [result?.hash, period]);
  useEffect(() => {
    if (!evidenceFromAddress || !result) return;
    evidenceFromAddress = false;
    setOverlay("evidence");
  }, [result]);
  const size = PAGE[period], paged = Number.isFinite(size);
  const allPoints = view?.series[0]?.points ?? emptyPoints(state.forecastDate, state.window.end, period);
  const firstChanged = Math.min(...(view?.series ?? []).map((s) => s.points.findIndex((p) => p.normal !== 0)).filter((i) => i >= 0), Infinity);
  const lastStart = paged ? Math.max(0, allPoints.length - size) : 0;
  const start = !paged ? 0 : Math.min(Math.max(pageStart ?? (Number.isFinite(firstChanged) ? firstChanged : 0), 0), lastStart);
  const visible = (points: Point[]) => (paged ? points.slice(start, start + size) : points);
  const shown = visible(allPoints);
  const chartProps = { period, showRange, startsAtForecast: start === 0, forecastDate: state.forecastDate };

  return (
    <main className="stage">
      {state.openRoute && <RouteCardPanel route={state.openRoute} />}
      <div className="stage-head">
        <h2>Extra arrivals brought in by the scenario <span className="year">{yearTitle}</span></h2>
        <span className="stage-actions">
          <button className="btn btn-outline" onClick={() => setOverlay("evidence")} disabled={!result} title={result ? "How the model got these numbers" : "Run a simulation first"}>Evidence</button>
          <button className="btn btn-outline" onClick={() => setOverlay("nights")} disabled={!result} title={result ? "Guest nights and revenue" : "Run a simulation first"}>Convert to hotel nights</button>
        </span>
      </div>
      {result && overlay === "evidence" && <EvidenceOverlay result={result} onClose={() => setOverlay(null)} />}
      {result && overlay === "nights" && <NightsOverlay onClose={() => setOverlay(null)} />}
      <ViewMenu />
      {isStale && result && <p className="stale">Changes not run yet: the chart shows the previous scenario.</p>}
      {state.error && <p className="error">{state.error}</p>}

      {paged && shown.length > 0 && (
        <div className="pager">
          <button className="pill small" onClick={() => setPageStart(Math.max(0, start - size))} disabled={start === 0} title={`Show the ${PAGE_WORDS[period]} before`}>← Earlier</button>
          <b>{spanText(shown[0].start, period === "week" ? addDays(shown[shown.length - 1].start, 6) : shown[shown.length - 1].start)}</b>
          <button className="pill small" onClick={() => setPageStart(Math.min(lastStart, start + size))} disabled={start >= lastStart} title={`Show the next ${PAGE_WORDS[period]}`}>Later →</button>
        </div>
      )}
      {!result || !view ? (
        <EffectChart points={shown} height={560} {...chartProps} />
      ) : breakdown === "all" ? (
        <div className="multiple">
          <EffectChart points={shown} height={560} {...chartProps} />
          <Total normal={result.normal} low={result.low} high={result.high} />
        </div>
      ) : (
        <SmallMultiples series={view.series} visible={visible} byRegion={breakdown === "nationality"} {...chartProps} />
      )}
    </main>
  );
}
