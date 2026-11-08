import { useState } from "react";
import { TopBar } from "./components/TopBar";
import { ScenarioProvider } from "./state/ScenarioContext";
import { SimulatorPage } from "./pages/SimulatorPage";
import { OptimizationsPage } from "./pages/OptimizationsPage";
import { TitlePage } from "./pages/TitlePage";
import "./App.css";

export type Page = "simulator" | "optimizations";

/** The title page first (a bare address; ?demo and the other switches go straight in), then the top bar + one page at
 *  a time. Both pages stay mounted (the other one hidden), so switching between them keeps everything: the scenario,
 *  the panel's tab and search, the chosen optimisation. The app loads behind the title page. */
export default function App() {
  const [page, setPage] = useState<Page>(new URLSearchParams(window.location.search).get("page") === "optimizations" ? "optimizations" : "simulator");
  const [showTitle, setShowTitle] = useState(window.location.search === "");
  return (
    <ScenarioProvider>
      <div className="app">
        <TopBar page={page} onPage={setPage} onTitle={() => setShowTitle(true)} />
        <div className="page-slot" hidden={page !== "simulator"}><SimulatorPage /></div>
        <div className="page-slot" hidden={page !== "optimizations"}><OptimizationsPage onSimulator={() => setPage("simulator")} /></div>
      </div>
      {showTitle && <TitlePage onExplore={() => { setPage("simulator"); setShowTitle(false); }} />}
    </ScenarioProvider>
  );
}
