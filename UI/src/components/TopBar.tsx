import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Page } from "../App";
import { useScenario } from "../state/ScenarioContext";
import { shortDate } from "../lib/dates";
import "./TopBar.css";

/** Brand, the two pages, the forecast date. Nothing else up here. */
export function TopBar({ page, onPage, onTitle }: { page: Page; onPage: (page: Page) => void; onTitle: () => void }) {
  const [forecastDate, setForecastDate] = useState<string | null>(null);
  const { dispatch } = useScenario();

  useEffect(() => {
    api.health().then((health) => {
      setForecastDate(health.forecast_date);
      dispatch({ type: "setWindow", start: health.window_start, end: health.window_end, forecastDate: health.forecast_date });
    }).catch(() => setForecastDate(null));
  }, [dispatch]);

  return (
    <header className="topbar">
      <button className="brand" onClick={onTitle} title="Back to the title page">MBZUAI Analytics</button>
      <nav className="nav">
        <button className={page === "study" ? "on" : ""} onClick={() => onPage("study")}>Study the market</button>
        <button className={page === "simulator" ? "on" : ""} onClick={() => onPage("simulator")}>Simulator</button>
        <button className={page === "optimizations" ? "on" : ""} onClick={() => onPage("optimizations")}>Optimizations</button>
        <button className={page === "evals" ? "on" : ""} onClick={() => onPage("evals")}>Evals</button>
      </nav>
      <div className="spacer" />
      <span className="pill">Forecast date <b>{forecastDate ? shortDate(forecastDate) : "backend offline"}</b></span>
      <span className="topbar-stripes" aria-hidden="true"><i /><i /><i /></span>
    </header>
  );
}
