import { useScenario } from "../../state/ScenarioContext";
import { Segmented } from "../../components/ui/Segmented";
import { Switch } from "../../components/ui/Switch";
import type { Breakdown, Period } from "../../api/types";

const PERIODS: { key: Period; label: string }[] = [{ key: "day", label: "daily" }, { key: "week", label: "weekly" }, { key: "month", label: "monthly" }];
const BREAKDOWNS: Breakdown[] = ["all", "nationality", "region"];

/** First: daily / weekly / monthly. Second: all / nationality / region. Then the range toggle. */
export function ViewMenu() {
  const { state, dispatch } = useScenario();
  const periodLabel = PERIODS.find((p) => p.key === state.view.period)!.label;
  return (
    <div className="viewmenu">
      <Segmented<string> options={PERIODS.map((p) => p.label)} value={periodLabel}
        onChange={(label) => dispatch({ type: "setView", view: { period: PERIODS.find((p) => p.label === label)!.key } })} />
      <Segmented<Breakdown> options={BREAKDOWNS} value={state.view.breakdown} onChange={(breakdown) => dispatch({ type: "setView", view: { breakdown } })} />
      <span className="spacer" />
      {state.view.period === "day" ? (
        <span className="toggle muted">80% range: weekly and monthly only</span>
      ) : (
        <label className="toggle">
          <Switch on={state.view.showRange} onChange={(showRange) => dispatch({ type: "setView", view: { showRange } })} />
          80% range
        </label>
      )}
    </div>
  );
}
