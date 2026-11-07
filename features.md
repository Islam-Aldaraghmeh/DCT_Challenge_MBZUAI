# The demo

**One line.** A flight change goes in; hotel guests by market, with a range and a reason, come out — in milliseconds, the same answer every time, for a planner clicking today, or any program (an LLM agent included) calling tomorrow. No LLM is built or shipped.

**The claim we make, and how each word is shown, not said**

| Word | Shown by |
|---|---|
| Reliable | every number carries a provenance tag; every forecast has a range that held 80% of the time on past dates |
| Fast | a scenario answers in under a second (baseline cached once; a scenario is a delta on the flight part) |
| Predictable | run the same scenario twice on stage: same numbers, same hash |
| Honest | replay mode: every demo runs at a past date and reveals what actually happened, including where we were wrong |
| Foundational | the interface is one client of a dozen plain functions with documented inputs, outputs and provenance; any other client (a script, another system, an LLM agent) would get the same numbers. We do not build an LLM; we make the system usable by one. |

**Status tags.** `built` works today · `build` needed for the demo · `cut` not in the demo, one line in "next".

---

## The storyline (7 beats, one case)

Replay date: **31 Jul 2025**. The case: Etihad can grow one route by 100 seats a day for Sep–Nov. **Moscow or Kuwait?** The ranking compares what each route's seats are worth (guests per 100 seats on the route); the scenario adds the seats.

1. **Last year says Moscow.** Sep–Nov 2024, per 100 seats on the route: Moscow's seats brought 1,673 Russian hotel guests, Kuwait's 1,320 Kuwaitis.
2. **The system says Kuwait.** Ranking screen, per 100 seats: Kuwait 1,492 (range 1,103–1,832) vs Moscow 1,266 (795–1,722). Kuwait first in 69% of simulations. Scenario screen, +100 seats a day on each: the same order (added seats fill at 93% of the route's rate, measured on 1,153 capacity increases). The rest of the market table sits underneath (where would the seats do best overall).
3. **Why, and precedent.** In words, not numbers: "Moscow ranks lower mostly because Etihad is adding seats faster than demand, partly because fewer recent passengers stay in Abu Dhabi. Kuwait stays first unless that seat increase were cancelled. When this was the model's main reason before, it was right N of M times." Under it, the three closest past route changes and what happened next.
4. **How far to trust it.** The range, the verdict (*visible / within noise / can't tell yet*), and "with daily data, 90% sure on the flight side by 18 September".
5. **What happened.** Reveal Sep–Nov 2025: Kuwait 1,712, Moscow 1,443. Both inside their ranges.
6. **The same questions, as function calls.** The API docs page: the Moscow/Kuwait scenario as one JSON request, the same numbers as the screen, each tagged with its provenance; the point is that any client gets this. Then the inverse question: "I need 5,000 extra room nights in September, cheapest way?" → a seat plan, market by market, with the chance of reaching the target. A request outside the data is refused with a reason.
7. **In money.** Planner types a room rate and nights per room; the screen turns guests into room nights and revenue, tagged *planner-supplied*.

Two minutes if rehearsed. Everything on screen is produced live from the backend; nothing is a slide.

---

## Three screens

**1 · Scenario.** Pick a route (or create one: country, city, airline, seats, weekdays, start and end). Set seats, weekdays, dates, or switch a route off. Existing routes keep the baseline forecast; added seats fill at 93% of the route's forecast rate (shown, overridable); a new route is forecast by the model's cold-start path × 0.87 with a 0.5–1.6 range. Optional overrides, each shown with its default and provenance: seats filled and share staying in Abu Dhabi (load factor, P2P share), own conversion rate, other-nationality rate and passenger mix (no default: blank until the planner types one), share who would have come anyway. Output: extra hotel guests by nationality and week (own nationality, measured; others only if the planner gave a rate), range, verdict, and the three closest past changes with what happened. Two scenarios side by side.

**2 · Ranking and goal-seek.** For a window (season or custom dates): every market's hotel guests per 100 seats, with "top 3 in x% of simulations". Toggle the metric: guests · guest nights. Toggle the view: by region (tighter ranges) · by nationality. Flip it around: type a target (room nights or guests), a priority (fewest seats · lowest cost · soonest) and limits (seat budget, cap per market, dates); get the plan that reaches it and the chance it does. This is the fill-hotels screen.

**3 · Trust.** For the chosen level (nationality / region / all × day / week / month): past error vs the simple rule, range coverage, and the forecast-vs-actual replay at any past date. 

Every number on every screen has a colour by provenance: **measured** (weekday timing) · **modelled** (trained, back-tested) · **assumed** (stated range) · **planner** (typed in).

---

## The backend contract (what the UI, and any other client, calls)

Pure functions, JSON in, JSON out, docstring written as a tool description. The `Forecaster` holds the state; this layer holds the contract.

| Function | In | Out | Status |
|---|---|---|---|
| `baseline(date)` | replay date | arrivals by nationality × day (rest, flight part), ranges, cached | `built` |
| `scenario(date, edits, overrides)` | schedule edits (add_seats · new_route · remove) + planner overrides | extra arrivals by nationality × week (own; others only from a planner rate), range, verdict, P(A > B) if two | `built` (edits: `Simulator/schedule.py`, `Forecaster.forecast_routes(edits=…)`, 0.5 s) → contract function; overrides must apply to the change only |
| `rank(date, window, metric)` | season or dates; guests or guest nights | market table with ranges and top-3 probability | `built` (guests, range = the conversion rate's 80% range); guest nights and top-3 probability not built |
| `guest_nights(arrivals)` | extra arrivals by nationality | extra guest nights and guests in house, via the departure model | `build` |
| `why(date, route)` | route, window | grouped Shapley values turned into words: (a) a reasons sentence with magnitude words, drivers below noise dropped, hotel-side formula joined in; (b) the flip test: which single factor, set back to its reference, would change the ranking; (c) the track record: how often the direction was right in past cases with the same main reason. Numbers on hover only | `built` 7 Nov as arithmetic (factor shares of the gap + flip test), not Shapley; (c) not built |
| `confidence(date, scenario)` | | range, verdict, weeks to 90% sure (flight side; hotel side stated as "needs hotel data") | range + verdict inside `scenario`; weeks-to-sure not built |
| `reveal(date, scenario)` | | what actually happened vs the forecast | `built` (baseline vs published actuals, calibrated range, inside %) |
| `trust(level)` | nationality/region/all × day/week/month | error vs baseline rule, coverage, per back-test date | `built` (quotes the eval summary and ranges coverage) |
| `report(scenario)` | | one page: scenario, numbers, provenance, ranges, why, what we assumed | `built` (Markdown) |
| `money(arrivals, inputs)` | room rate, nights per room, fee, cost | room nights, revenue, cost per room night | `built` |
| `precedents(edit)` | the scenario's route change | the 3 closest of 107 real route changes (region, season, size, type, carrier), each with passengers and hotel arrivals before/after; flags when they disagree | `built` (nearest by region, season, size, kind; weights are a first guess) |
| `plan(date, target, priority, limits)` | target (guests or room nights), priority (seats · cost · time), seat budget, cap per market, dates | ordered seat additions until the target is met, P(target reached), one-line reason per step | `built` (greedy over `rank`, chance from conversion-rate draws) |

No LLM is built. The contract is what makes the system usable by one: documented JSON functions, provenance on every number, refusals with reasons.

---

## Build order

1. ~~Feature-table fix~~ done (7 Nov) → `scenario` as a contract function: baseline frozen, delta on the flight part, overrides on the delta, range from the Monte Carlo moved into `uncertainty.py`.
2. `guest_nights` through the departure model, then `rank` with both metrics.
3. `why`, `confidence`, `trust`, `reveal` lifted from notebooks into functions.
4. `money`, `precedents`, `plan` (greedy over `rank`), `report`.
5. API docs page polished (the OpenAPI spec is the 'any client' demo).
6. UI: three screens, in that order. Then rehearse the seven beats with a stopwatch.

**Status 7 Nov (evening):** ranges are no longer provisional: `Backend/ranges.py` replays the flight model's route errors (calibrated per route size class, stretched around the median error so a route's bias is kept, not doubled) times the conversion rate's measured range; demo: +2,569, 80% range +1,803 to +3,084; the noise band is the hotel forecast's calibrated range. Scenario response = day/week/month × all/nationality/region views; per-route settings include other nationalities (region estimate / planner rate / not counted). Edits are `edit_route` (seats total or +/- change, weekdays, dates; cuts lose passengers in proportion, decided 7 Nov), `remove`, `new_route`; the UI panel is the Scenario with "Add a change" (edit / switch off / new). UI follows the 7 Nov meeting notes (year title, range toggle, settings pop-up, fixed Run button, hide panel, empty chart, forecast date as the first point). Modelling choices made that day are listed in the session notes and await review.

**Status 7 Nov (morning):** `Backend/` (FastAPI: health, dates, routes, countries, route card, scenario, rank; baseline computed once; a scenario is the flight-part delta, 0.5–1.5 s) and `UI/` (Vite + React + TS, plain CSS: flight list with rows/detail/bulk bar/add-flights/new route/all routes, stage with result sentence, worst/normal/best, verdict, weekly SVG chart, split by route/nationality, cumulative, route card; Optimizations with Best markets wired, the other four as honest placeholders) run end to end. Ranges and the noise floor on screen are the PROVISIONAL constants of `Backend/ranges.py` until `uncertainty.py` is wired in. `?demo` loads and runs the Moscow/Kuwait case.

Verify as we go: `scenario` on the Moscow/Kuwait case must reproduce the poster numbers; `rank` on Jun–Aug 2025 must put Gulf markets above Europe (as the data does); `trust` must quote the eval tables exactly.

---

## Cut, and the one line we say instead

- **Multi-objective optimisation (Pareto, MILP).** "Goal-seek is a greedy fill over the ranking table; that is the whole optimiser, and the planner can read every step."
- **New-country similarity vectors / launch ramp curves.** "A new country gets its region's median conversion rate and is flagged borrowed and untested; a new route opens at its level from day one (the data shows no ramp)." Tested 7 Nov on six held-out countries: on the flight side the model's cold-start path (WMAPE 25.6) beat every lookup (region median 46, similarity 71, airline 65); adding the four country attributes to the model gained two points (23.6), not worth the dependency. For conversion, the region median beat attribute-similarity weighting (cosine or Gaussian, within or across regions). Rule in code: `regions.py` covers every country; `flight_part.rates_with_borrowed_countries`. Confident and robust beats fancy here.
- **Schedule designer, Pareto view, forks, share links, model toggles.** Next.
- **Raw SHAP charts.** Technical report only; on screen the Shapley values appear as sentences, a flip test and a track record.
- **Decomposed bands (model / mapping / diversion).** One split only: flight side vs hotel side.

---

## Keep honest on stage

- The "why" bars are the model's reasoning. In reality Kuwait's surge drove the flip more than Moscow's seat increase did; say so if asked.
- Other-nationality guests are not estimated: the data cannot measure them, so the system shows own nationality only and leaves a blank for the planner's rate (split by the UN resident mix if they give one).
- A new route gets the flight model's cold-start forecast × 0.87 (it ran 15% high on 183 real launches) with a 0.5–1.6 range; it beat a reference-level lookup by half the error. No ramp exists in the data: launches open at their mature level.
- Added seats on an existing route fill at 93% of the route's forecast rate: measured (1,153 route-months with more seats than a year earlier: 0.88–1.08 by size; day-level additions 0.96), not modelled. The model is not re-run on an enlarged flight: its answer to that is a step, not a dose-response.
- "Per 100 seats" on the ranking is yield (the seats that flew); "+100 seats" on the scenario is the addition. They differ by the 0.93 and nothing else.
- "Would have come anyway" (diversion) is an assumption with a default of about 45% from real launches; overridable.
- Hotel-side certainty needs hotel data, not flight data. Time-to-confidence on the hotel side is "next".
- Precedents are a lookup, not a forecast: when the three closest cases disagree, the panel says so.
- Goal-seek assumes the per-seat rates hold for moderate additions (capped per market); costs and diversion are the planner's numbers.
- Sep–Nov is the shoulder season, not summer. Title accordingly.
