# Front-end guide

How to work on the UI without touching the modelling. Everything you need is in this folder; the backend is a
black box you run once.

## 1. Run it

1. Start the backend once (repo root, steps 1–8 of `../README.md`): `.venv/bin/uvicorn Backend.app:app --port 8000`.
   Its live docs are at http://localhost:8000/docs, where every endpoint can be tried in the browser.
2. `cd UI && npm install && npm run dev` → http://localhost:5173 (the dev server proxies `/api` to :8000).
3. `?demo` loads and runs the Moscow / Kuwait case. `?period=month&breakdown=nationality` opens a view directly.
   `?page=optimizations&q=markets` opens the ranking. `?open=<route name>` opens a route card. `?demo&overlay=evidence` opens the Evidence tab after the demo run.
4. `npm run build` type-checks and builds `dist/`. Keep it green.

## 2. Where things are

    src/api/client.ts            every call to the backend, one function each (the only place fetch is used)
    src/api/types.ts             the contract, mirrors Backend/schemas.py field for field — do not edit (see 4)
    src/state/scenario.ts        the scenario: flight-change rows, per-route settings, view settings; a reducer
    src/state/ScenarioContext.tsx  the React provider and the `useScenario()` hook; `run()` posts the scenario
    src/features/flights/        the left panel: cards, the settings pop-up, "Add a change", all routes
    src/features/stage/          the right panel: view menu, summary, chart (pure SVG), small multiples, route card
    src/features/optimizations/  the optimisation questions (Best markets is wired; the rest are placeholders)
    src/components/              TopBar, SaveLoad, ui/ (Button, Stepper, Switch, Chip, Segmented)
    src/styles/tokens.css        colours, font, radius: change a value here and it changes everywhere
    src/lib/                     number and date formatting

One component per file, a CSS file of the same name next to it where it needs styles, no CSS framework.

## 3. How data flows

1. The planner builds rows in the left panel (`addRow` / `updateRow` / `setOverride` actions).
2. "Run simulation" calls `run()`, which turns the rows into a `ScenarioRequest` (`toRequest` in scenario.ts) and
   posts it to `/api/scenario`.
3. The response (`ScenarioResponse`) is stored whole in `state.result`. The stage reads the view it needs from
   `result.views` (period × breakdown) and draws it. Nothing is computed in the browser: every number on screen
   comes from the response.
4. `isStale` is true when the rows changed after the last run; the stage says so until Run is pressed again.

To add a screen: add a fetch function in client.ts (the types already exist for every endpoint), a component that
calls it, and a route to it from a page. Endpoints the backend offers beyond the scenario: `routes?start&end`, `route/schedule`, `schedules`,
`country`, `evidence`, `guest_nights`, `average_stay`, `decision_metrics`, `evals`, `why`, `precedents`, `plan`, `money`, `report`, `trust`, `reveal`; try them on
/docs to see their shapes. Requests for more go in `BACKEND_REQUESTS.md`.

## 4. The rules

- **Do not edit `types.ts` or invent fields.** It mirrors the backend contract. If you need something the response
  does not carry, ask for it; it is a backend change first.
- **Keep the words.** "normal / low / high", "80% range", the provenance tags (measured / modelled / assumed /
  planner / not estimated) and the three verdicts are part of the contract and are explained to the judges in those
  words. Restyle freely; renaming goes through the modelling side.
- **The daily view shows no range on purpose** (the note under the chart says why). Do not "fix" it.
- **The first point of every chart is the forecast date** (dashed line) and the title carries the year(s); keep both.
- **Do not compute numbers in the browser.** Totals, ranges, per-route splits all come from the response; if a view
  needs a different cut, it needs a different view in the response.
- Styling lives in the component's CSS file or `tokens.css`; no inline numbers for colours.

## 5. Checking your work

- `npm run build` must pass (TypeScript strict).
- Load `?demo`: the total must read +2,569 with 80% range +1,803 to +3,084 (Kuwait +1,391, Moscow +1,179). If it
  does not, the backend changed, not your code.
- Open a card's settings, change seats, press Run: the stale note must appear before the run and disappear after.
