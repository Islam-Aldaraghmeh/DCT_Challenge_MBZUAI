import { useScenario } from "../../state/ScenarioContext";
import { emptyPoints } from "../../lib/dates";
import { ViewMenu } from "./ViewMenu";
import { ResultSummary } from "./ResultSummary";
import { EffectChart } from "./EffectChart";
import { SmallMultiples } from "./SmallMultiples";
import { RouteCardPanel } from "./RouteCardPanel";
import "./stage.css";

/** The right panel: the title with the year, the view menu, the summary and the chart. An empty chart before any run. */
export function Stage() {
  const { state, isStale } = useScenario();
  const result = state.result;
  const { period, breakdown } = state.view;
  const showRange = state.view.showRange && period !== "day";     // no range at day level: see ViewMenu
  const view = result?.views.find((v) => v.period === period && v.breakdown === breakdown);
  const years = result?.years ?? [Number(state.forecastDate.slice(0, 4)), Number(state.window.end.slice(0, 4))];
  const yearTitle = [...new Set(years)].join("–");

  return (
    <main className="stage">
      {state.openRoute && <RouteCardPanel route={state.openRoute} />}
      <div className="stage-head">
        <h2>Extra arrivals brought in by the scenario <span className="year">{yearTitle}</span></h2>
      </div>
      <ViewMenu />
      {isStale && result && <p className="stale">Changes not run yet: the chart shows the previous scenario.</p>}
      {state.error && <p className="error">{state.error}</p>}

      {result && <ResultSummary result={result} />}
      {!result || !view ? (
        <EffectChart points={emptyPoints(state.forecastDate, state.window.end, period)} period={period} showRange={showRange} height={420} />
      ) : breakdown === "all" ? (
        <EffectChart points={view.series[0]?.points ?? emptyPoints(state.forecastDate, state.window.end, period)} period={period} showRange={showRange} height={420} />
      ) : (
        <SmallMultiples series={view.series} period={period} showRange={showRange} />
      )}
      {period === "day" && <p className="foot">No range at day level: a route's passengers swing about ±50% from day to day in the back-tests (moved or cancelled flights), which is not doubt about the extra seats. Read the range weekly or monthly.</p>}
      {result && <p className="foot">{result.range_method} Scenario {result.hash} in {result.seconds}s.</p>}
    </main>
  );
}
