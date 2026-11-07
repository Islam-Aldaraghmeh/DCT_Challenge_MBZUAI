# UI

React + TypeScript + Vite, plain CSS. One folder per screen area; every component has its own small file and,
where it needs styles, a CSS file of the same name next to it.

    npm install
    npm run dev          # http://localhost:5173, /api proxied to the backend on :8000
    npm run build        # type-check + production build

    src/main.tsx                 mounts the app
    src/App.tsx                  top bar + page switch
    src/styles/                  tokens.css (colours, font) and base.css (resets, shared classes)
    src/api/                     types.ts (the contract, mirrors Backend/schemas.py) and client.ts (fetch calls)
    src/state/                   the Scenario store: flight rows, per-route settings, view settings, last result
    src/components/              TopBar, SaveLoad, ui/ (Button, Stepper, Switch, Chip, Segmented)
    src/features/flights/        the left panel: flight cards, the settings pop-up, add-a-flight dialog, all routes
    src/features/stage/          the right panel: view menu, summary, chart, small multiples, route card
    src/features/optimizations/  the optimisation questions (Best markets is wired; the rest are placeholders)
    src/pages/                   SimulatorPage, OptimizationsPage
    src/lib/                     formatting and date helpers

URL switches: `?demo` loads and runs the Moscow / Kuwait case; `?open=<route>` opens a route card;
`?page=optimizations&q=markets` opens the ranking.
