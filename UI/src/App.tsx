import { useState } from "react";
import { TopBar } from "./components/TopBar";
import { ScenarioProvider } from "./state/ScenarioContext";
import { SimulatorPage } from "./pages/SimulatorPage";
import { OptimizationsPage } from "./pages/OptimizationsPage";
import "./App.css";

export type Page = "simulator" | "optimizations";

/** Top bar + one page at a time. All scenario state lives in the ScenarioProvider so pages share it. */
export default function App() {
  const [page, setPage] = useState<Page>(new URLSearchParams(window.location.search).get("page") === "optimizations" ? "optimizations" : "simulator");
  return (
    <ScenarioProvider>
      <div className="app">
        <TopBar page={page} onPage={setPage} />
        {page === "simulator" ? <SimulatorPage /> : <OptimizationsPage />}
      </div>
    </ScenarioProvider>
  );
}
