# To do

Small plans so they are not forgotten. Details for the backend requests are in `UI/BACKEND_REQUESTS.md`.

## Backend requests from the UI team (approve per item, then build in this order)
- [x] 2. seat edits on a new route crash (500): append new-route rows before the edit loop
- [x] 3. 12 hotel markets with no flights get no conversion rate: borrow the region median, labelled
- [x] 5. country names case-insensitive at the API boundary
- [x] 1. `GET /api/route/schedule` (seats per date from the baseline rows)
- [x] 4. `GET /api/country?name=` (canonical name, region, market, has flights)
- [x] 8. overrides limited to the edit's dates; optional `label` on edits; report shows `seats_change`; cache `reveal`
- [x] 7. per-route seasonal ranking; `why` in words instead of percentages (levers dropped)
- [x] 6. expose conversion rate, others mix, 93% fill, 87% cold-start as planner settings
- [ ] 9. report and evidence sections (open; work on it slowly)
- [x] levers removed (8 Nov): no answer for a product of factors; the comparison (`why`) stays
- [x] warning on seat changes above 4x a route (scenario `warnings`)

## Duration of stay
- [x] average stay per nationality and month (`GET /api/average_stay`)
- [x] `guest_nights`: backend built 8 Nov (`POST /api/guest_nights`, `GET /api/average_stay`); UI tab pending the team; 13 s per call, could be sped up by batching the roll
- [ ] stay-length distribution by deconvolution: only with a held-out test, otherwise skip

## Evidence tab (initial version built 8 Nov)
- [ ] the doubt split's "both together" can read below "flight error only" (quantile half-widths are not additive): decide whether to show shares only
- [ ] Shapley takes ~4 s per route; cache per (route, dates) if the tab feels slow
- [ ] guest nights as a tab next to arrivals (backend ready; team decision pending)

## Practical accuracy (built 8 Nov, `GET /api/decision_metrics`)
- [ ] UI team: show the six headlines (Evidence tab trust part or a card)
- [ ] the 60-90% confidence band is over-confident by 5-15 points: say so on screen (the headline sentence already does)
- [ ] after the judging: competition / network features for the flight model (the Kuwait 2024 miss); tuning gave nothing (8 Nov)

## Leakage audit (8 Nov, after the Evals page)
- [ ] decide: keep ADDED_SEAT_FILL 0.93 (measured on the whole file, conservative) or 0.96 (measured on data up to the forecast date only)
- [ ] NEW_ROUTE_FACTOR 0.87 was measured on launches across the whole file, including months the back-tests score; re-measure per back-test date if time allows
- [ ] range calibration is cross-validated across dates (later dates lend errors to earlier ones); a forward-only version would leave the 2024 dates without a library; stated on the Evals page
- [x] Evals page (`?page=evals`): questions x tests with See-example overlays, technical left, practical right; UI team may restyle
- [ ] decide: show a launch example inside the Simulator too (load the launch as a scenario at its past forecast date, ground truth below, one-click clear) — needs a second Workspace at that date (~5 s, ~1 GB)

## New-country conversion rate (9 Nov finding)
- [x] borrowed-rate doubt widened to the region's between-market spread of k (9 Nov, user decision); card and triggers say 'rough guess, planner can set it'

## Evidence tab v2 (10 Nov)
- [x] backend `POST /api/chain` (conversion chain, monthly, sources, uncertainty, drivers); spec for the UI in `evidence_UI.md`
- [ ] UI team: rebuild the Evidence overlay on `/api/chain`, drop the Report button
- [ ] Peru-type countries (not in the UN resident mix) get 0 other-nationality guests even when switched on: say so in the step

## Wording
- [ ] explain the "normal ups and downs" wording (what the grey band is: the hotel forecast's own calibrated 80% range for the affected markets, and why an extra below it will not show)

## Still mine to review (modelling decisions made 7 Nov)
- [ ] typical-error fill for routes a back-test did not have
- [ ] region estimate for other nationalities (region median k × UN resident mix, ±100% doubt)
- [ ] "why" as arithmetic shares + flip test
- [ ] precedent similarity score weights
- [ ] plan's chance from conversion-rate draws only; rank's range from the conversion rate only
- [ ] verdict rule: extra beats the noise half-width every week from some week on

## Deferred
- [ ] "weeks until 90% sure" (rolling re-forecast on the cached back-tests)
- [ ] "why" track record (direction agreement over the 107 route events)
- [ ] other forecast dates in the Workspace (`?date=`, one Workspace per date)
- [ ] stale cache: forecaster/2025-07-31 flight_part_rates lacks the `source` column (rebuild with force)
