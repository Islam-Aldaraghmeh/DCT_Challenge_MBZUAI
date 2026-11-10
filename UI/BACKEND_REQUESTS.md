# Backend requests

Stuff the UI can't do without backend changes. Most important first.

*(Backend notes added 8 Nov under each item: "Cause" = where it comes from in the backend, "Suggested" = the fix. **Items 1-8 are built (8 Nov, backend restarted); item 9 is open.** What each one became:*
- *1: `GET /api/route/schedule?route=` and `GET /api/schedules` (seats and forecast P2P per flying day).*
- *2: a seat edit on a new route works; any bad edit now returns 422 with a message, never 500.*
- *3: the 12 markets without flights get their region's median conversion rate, `provenance["extra guests"] = "assumed"`.*
- *4: `GET /api/country?name=` → canonical spelling, nationality, region, market, has_flights (404 if unknown).*
- *5: route and country names are matched without case everywhere; a typo gets "did you mean …".*
- *6: `RouteOverride.conversion_rate`, `others_mix`, `start`/`end`; `ScenarioRequest.added_seat_fill`, `new_route_factor`; provenance says "planner" when changed. "Would have come anyway" is not a control: the measured rate only counts check-ins that move with the flight's weekday.*
- *7: `GET /api/routes?start&end` (guests per 100 seats over the range, `null` + note when no flights), `why` in words with `share_pct` + `direction`. The "what moves guests most" levers were built, then removed (8 Nov): guests are a product of the factors, so "which moves most" has no answer on its own, and the headroom version was distorted by provider-imputed stay shares of 1.0. Drop that card; the comparison (`why`) is the real question.*
- *New: `ScenarioResponse.warnings`, e.g. a seat change above 4x a route's schedule (the fill rule was measured up to 4x); show it under the result.*
- *8: rate settings apply to the edit's dates (or the setting's start/end); `Edit.label`; report shows +/- seats and weekdays; `reveal` cached after the first call.*
- *New (8 Nov pm): `POST /api/evidence` (same body as scenario) returns the Evidence tab as data: per affected market six steps (chain, the model's reasons via exact Shapley over its input groups, the model's record on the route, where the number can be wrong, triggered caveats, precedents) and four scenario-level steps (does it show, the decision, parts vs whole, the baseline against what happened). `EvidenceOverlay.tsx` now renders `EvidenceSteps.tsx` (arrows switch markets); the previous overlay body is in git history if any piece of it is wanted back. `?overlay=evidence` in the URL opens it after a `?demo` run. About 9 s per call for two routes (32 model predictions per route for the Shapley part).*
- *New (8 Nov pm): `GET /api/decision_metrics`: practical accuracy, held out, as six `headlines` (title, value, one sentence a planner can repeat) plus the tables behind them: pick-the-better-of-two by stated gap, confidence stated vs observed, top-5 markets, cost of backing the pick, right-to-within-10/20%. Meant for the Evidence tab's trust part or a "how right is it" card; print the sentences as they are.*
- *New (8 Nov night): `POST /api/guest_nights` (same body as scenario) returns extra guest nights: `normal/low/high` over the window, `views` in the scenario's shape (extra guests staying the night per day/week/month x all/nationality/region; noise is 0), `average_stay` per affected nationality, `not_rolled` for nationalities new to the hotel data. About 13 s per call (the departure model is rolled day by day); call it only when the Guest nights tab is opened. `GET /api/average_stay`: nights per guest by nationality and calendar month. The tab can reuse the scenario chart components as they are.*
- *New (9 Nov): Evals page (`?page=evals`, nav button) built as a first version in `pages/EvalsPage.tsx` + `ExampleOverlay.tsx`: question cards with a "See example" button (each card's `example` in `/api/evals` is a real case scored the same way: title, sentence, chart points + series, table, note), technical table left, practical headlines right. `?page=evals&example=N` opens card N's example. Restyle freely; the data shapes are in `types.ts`.*
- *`types.ts` updated to match (and two sorts in BestMonth / TopFlights now treat a null rate as 0).*

1. **Route schedules.** API only gives days per week, not which days or dates a route flies. Backend has the full schedule. Need a call that returns each route's seats per date (e.g. `GET /api/route/schedule?route=…`). Then the cards can show current flights in grey with changes on top, and a small calendar for irregular routes (36 of 140 don't keep a weekly pattern). Also stops seat changes landing on days a route doesn't fly.

   - *Cause:* the Workspace already holds the per-day baseline (`baseline_rows`: route, date, seats, lf_hat, share_hat, p2p_hat for every forecast day); `/api/routes` only summarises its first 8 weeks into days-per-week and seats-per-day.
   - *Suggested:* new `GET /api/route/schedule?route=…` returning `[{date, seats, p2p}]` straight from `baseline_rows` (no computation, ~200 rows). Optionally `GET /api/schedules` with every route at once for the calendar view (140 × 213 rows, ~1 MB).

2. **Extra flights on a new route crash.** `new_route` + `add_seats` on the same new route gives HTTP 500. So new routes need the same number of flights every day for now.

   - *Cause:* `schedule.scenario_routes` appends the new route's model rows only after the edit loop, so an `add_seats` / `edit_route` on that route finds no rows and `route_rows.iloc[0]` raises IndexError (not a ValueError, hence 500 instead of 422).
   - *Suggested:* append the new-route rows before the loop and let later edits on them run as on any route (the added seats then fill at 93% of the cold-start rate); also map unexpected errors to a 422 with the edit number so a bad edit never 500s.

3. **12 countries give 0 guests on a new route.** Australia, Brazil, Czechia, Denmark, Finland, Mexico, Morocco, Norway, Pakistan, Romania, South Africa, Sweden. They have hotel data but no flights, and get no conversion rate.

   - *Cause:* the conversion rate k is measured by the weekday barcode, which needs the country's own flights; these 12 nationalities have none, so they have no row in the rates table, and `flight_part.rates_with_borrowed_countries` deliberately skips any name that is a hotel market ("a measured market whose flights are new: nothing to borrow"), so no rate at all is used.
   - *Suggested:* in that function, give a hotel market with no measured k the same region-median k and timing as a new country, labelled `source = "region median (own market, no flights to measure)"`, so the UI can show the borrowed tag; their real hotel series then still carries the rest forecast. One modelling choice to approve: region median (as for new countries) rather than the rate table's own fallback (which is the same median, from the bridge+weekday pool).

4. **Region lookup.** No way to get the region of a country that isn't in the flight data. UI makes the planner pick it, which could disagree with the backend.

   - *Cause:* `regions.region_of` covers 200 countries with aliases, but only `/api/countries` (countries with flights) exposes regions.
   - *Suggested:* new `GET /api/country?name=…` returning `{country (canonical spelling), region, market, has_flights}` and a 404 for a name the world table lacks; the UI drops the region picker and shows the backend's answer.

5. **Country names are case sensitive.** "kuwait" ≠ "Kuwait" (gives 0). UI fixes the spelling, backend should too.

   - *Cause:* regions handle case (`canonical_name` upper-cases), but the flight data and the rates table are matched on the exact spelling, so "kuwait" counts as a country new to the data whose nationality is a hotel market, which item 3's skip turns into 0 guests.
   - *Suggested:* canonicalise at the API boundary (Workspace.scenario): map each edit's `country` and each `route` name case-insensitively onto the flight data's spelling (and aliases) before anything runs; unknown names get a 422 naming the closest match.

6. **Settings you can't change yet.** Conversion rate and other-nationality mix exist in the model but not in the API. The 93% fill for added seats and 87% for new routes are fixed. "Would have come anyway" isn't built.

   - *Cause:* `own_k` and `others_mix` overrides exist in the modelling code (`other_nationalities.check_overrides`) but `RouteOverride` exposes only load factor, P2P share, others and other_rate; `ADDED_SEAT_FILL` is a parameter of `scenario_routes` not reached from the API; `NEW_ROUTE_FACTOR` is a constant inside `flight_train.forecast`.
   - *Suggested:* add `conversion_rate` (own k, 0–1) and `others_mix` to `RouteOverride`, and `added_seat_fill` / `new_route_factor` to `ScenarioRequest` with the measured defaults and a `planner` tag when changed. "Would have come anyway" is not a setting: the barcode k already counts only check-ins that move with the flight's weekday, so guests who would have come regardless are excluded by construction; propose stating that in the UI rather than building a control.

7. **Optimizations.**
   - Top flights: guests per 100 seats is for the whole window, not the season. Routes with no flights in the chosen months return 0.
     - *Cause:* `/api/routes` ranks over the first 8 weeks only; `/api/rank` takes a season but works per country, not per route.
     - *Suggested:* `/api/routes?start&end` (or `/api/routes/rank`) computed per route from `baseline_rows` over the dates × the country's monthly conversion; routes with no flying days in the range return `null` with a "no flights in these months" reason instead of 0.
   - Best month: limited to Aug 2025 – Feb 2026 (data ends there).
     - *Cause:* the Workspace is built for one forecast date (31 Jul 2025) and the flight grid ends 28 Feb 2026; the window is that by construction.
     - *Suggested:* no change for the demo. If wanted later, `?date=` on the Workspace (the cache holds 7 fitted dates) would allow earlier windows at the cost of one Workspace per date in memory (about 5 s and ~1 GB each).
   - What moves guests most: conversion rate and season can't be tested as levers, and there's no ranking across all routes. Needs a backend function.
     - *Cause:* nothing in the backend computes lever effects; the "why" only compares two routes' factors.
     - *Suggested:* `GET /api/levers?route=…` returning the guests a ±10% move of each factor (seats, seats filled, stay share, conversion rate, season) gives over the window, by arithmetic on the route's rows (guests = seats × filled × share × k × season); and `GET /api/levers/rank` with the same over every route, sorted by the biggest lever.
   - `/api/why` can say things like "1008% of the gap". Should be in words.
     - *Cause:* the factor shares are log-ratio shares of the gap; when factors pull in opposite directions a share exceeds 100% and the others go negative.
     - *Suggested:* report each factor's share of the total absolute pull (always 0–100%, summing to 100) plus its direction, and build the sentence from words ("mostly", "partly", "pulls the other way") instead of percentages; keep the raw numbers in the JSON for hover.
   - Not built: "weeks until 90% sure" and the "why" track record.
     - *Cause:* both need a pass over the back-tests that does not exist as a function: re-forecasting the scenario's routes from each later week (flight side), and the direction agreement of past route events with the "why" factor.
     - *Suggested:* defer; if wanted, "weeks until sure" is a rolling re-forecast using the cached back-test models (one pass, cacheable), and the track record is a lookup over the 107 route events already loaded for precedents.

8. **Small stuff.**
   - Seats-filled and stay-share settings apply to the whole window, not the edit's dates.
     - *Cause:* `flight_train.apply_route_overrides` applies a number to every forecast day of the route (a per-month dict exists, but not per date range).
     - *Suggested:* the Workspace turns a route's override into the edit's date range (add `start`/`end` to the override form, or apply it only to the days of that route's edits); one small change in `apply_route_overrides`.
   - When a card sends several edits, the result is labelled by the last one. An optional label on edits would fix it.
     - *Cause:* `by_route` labels a route from `edit_label` of the last edit on it.
     - *Suggested:* optional `label` field on `Edit`; when present it wins, and all edits of one route merge under the first label given.
   - `/api/report` says "0 seats per day" for seat changes and extra flights.
     - *Cause:* the report prints `edit.seats` and ignores `seats_change`.
     - *Suggested:* print `seats_change` as "+100 a day" when set, the total otherwise, and the weekdays in words.
   - `/api/reveal` takes about 5 seconds. Should be cached.
     - *Cause:* every call replays 500 error paths over all 46 series (`Forecaster.arrival_ranges`) before comparing with the actuals.
     - *Suggested:* compute the baseline paths once at startup and memoise `reveal` per (group, period) in the Workspace; first call stays ~2.5 s, repeats are instant.

9. **Report and Evidence sections.** Need more work, both how they look and what's in them. Rework them when the backend is next touched (e.g. faster reveal, clearer "why" wording, report text).

   - *Cause:* the report is a plain Markdown template over the scenario response; evidence pulls `trust`, `reveal`, `precedents`, `why` as they are.
   - *Suggested:* after items 7 (why wording) and 8 (reveal cache, report seats), add to the report: the by-nationality totals, the noise verdict sentence, the precedents, and the settings in words; agree the section list with the UI team first.
