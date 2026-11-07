/** React glue for the scenario store: a provider, and the hook the components use. */
import { createContext, useCallback, useContext, useMemo, useReducer, type ReactNode } from "react";
import { api } from "../api/client";
import { initialState, reducer, requestKey, toRequest, type Action, type ScenarioState } from "./scenario";

interface ScenarioContextValue {
  state: ScenarioState;
  dispatch: (action: Action) => void;
  run: () => Promise<void>;
  isStale: boolean;              // the scenario changed since the last result
}

const ScenarioContext = createContext<ScenarioContextValue | null>(null);

export function ScenarioProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, initialState);

  const run = useCallback(async () => {
    const request = toRequest(state);
    const key = requestKey(state);
    dispatch({ type: "runStarted" });
    try {
      const result = await api.scenario(request);
      dispatch({ type: "runFinished", result, hash: key });
    } catch (error) {
      dispatch({ type: "runFailed", error: error instanceof Error ? error.message : String(error) });
    }
  }, [state]);

  const isStale = useMemo(() => state.resultHash !== requestKey(state), [state]);
  const value = useMemo(() => ({ state, dispatch, run, isStale }), [state, run, isStale]);
  return <ScenarioContext.Provider value={value}>{children}</ScenarioContext.Provider>;
}

export function useScenario() {
  const value = useContext(ScenarioContext);
  if (!value) throw new Error("useScenario must be used inside ScenarioProvider");
  return value;
}
