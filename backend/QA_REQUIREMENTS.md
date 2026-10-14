# QA requirements: every number on screen comes from the models

**For:** the frontend (`ux/`) and whoever builds or reviews it.
**With:** `CONTRACT.md` (the API) and `examples/*.json` (real responses).
**Rule in one line:** the page **displays and asks**; the backend **computes**. The browser never forecasts,
never fills in a number, never applies a rate, never assumes a value stays the same over time.

Every requirement has an id (`R…`), every current problem an id (`V…`), every check an id (`T…`). A release passes
QA when every `T` passes (section 9). Function and section names in `V…` refer to the frontend's own
`FRONTEND_CONTRACT.md` (FC §n).

---

## 1. Why: what the competition asks for

The DCT Abu Dhabi challenge asks for a tool that predicts how flight changes affect hotel visits, judged on:
**technical accuracy and modelling rigour (40%)** (including how well it reproduces historical guest numbers),
creativity (20%), practicality and realism (20%), clarity (20%). Its success criteria, and what each means for the
page:

| # | DCT success criterion | What the page must do | Requirement |
|---|---|---|---|
| 1 | A working simulator: changing aviation and market factors updates hotel guest numbers | Every lever sends the scenario to the backend and redraws from its answer | R4, R5 |
| 2 | A transparent conversion chain (seats → passengers → visitors → guest nights) with **all assumptions visible and adjustable** | Show the chain for any route or scenario from the backend's numbers; show and allow editing of the assumptions the backend exposes | R7, R8 |
| 3 | Back-testing on held-out periods with an honest error metric (WMAPE) | An "About the models" panel with the backend's accuracy numbers | R9 |
| 4 | Sensitivity analysis: which factors move guest numbers most | Show each change's effect on its own (ranked) and the range of each result | R6, R10 |
| 5 | Results by source market and season, not just one figure | Results by nationality, region, month and season | R6 |
| 6 | A short non-technical explanation of what a planner should do differently | Show the backend's explanation sentences | R6 |
| 7 | Stated assumptions, acknowledged limitations | Show assumptions and limitations from the backend | R8, R9 |
| — | "Uncertainty shown as honest ranges" (ground rule) | A band or range on every forecast and every effect | R3 |
| — | Realism (20%) | No placeholder, no constant that is really a forecast, no invented split | R1, R2 |

A planner or judge must be able to point at **any number** on the page and be told which model produced it. A
number the page made up, or a value it held flat when the model forecasts it day by day, costs the realism and
rigour scores and undermines the 40% accuracy claim, because the page would no longer show what was validated.

---

## 2. The rule: what the browser may and may not compute

### Allowed (display only)

| Allowed | Example |
|---|---|
| Show a backend number, formatted | `46,230 guests`, `0.95`, `95%` |
| Sort, filter, group **for display**, using backend fields | Bars sorted by guests; routes grouped by `region` |
| Difference of two backend numbers shown side by side | "Difference" = guests today − guests yesterday; with − without |
| Sum or average of backend values **for a label**, e.g. a weekly total of daily values | Clearly labelled; **never** for bands (a band of a sum is not the sum of bands, see R3) |
| Ratio of sums of backend numbers to show an average | Average load factor = Σ passengers ÷ Σ seats over the visible days, labelled "average" |
| Input validation against the ranges in section 8 | Then send to the backend, which validates again |
| Chart rendering, colours, layout, navigation (window length, selected day) | — |

### Forbidden

| Forbidden | Why |
|---|---|
| Any recursion or forecast (e.g. rerunning the guest equation) | That is the departure model's job; the browser version is not the validated model |
| Multiplying counts by rates or shares (seats × load factor × share, arrivals × rate, ...) | The flight and hotel models do this per day with their own forecasts |
| Holding a forecast value constant across days (a load factor, a share, seats, a rate) | Every forecast term varies day by day; a planner's value is a **period average** (R5) |
| Distributing flights, passengers or guests over days or nationalities | The backend decides flight days, and who the extra guests are |
| Scaling one view's numbers by another's ratio | Nationalities have different stays and rates |
| Placeholder or fake numbers (+20, a fixed "Predicted" default, sample data) | — |
| Hard-coded numbers other than the input ranges of section 8 | Dates, seasons, today, labels of periods all come from the API |
| Computing a band, or summing bands | Use the band the backend gives for exactly that series and period |

If a screen needs a number the API does not give, the fix is a backend change, not browser math. Ask for it.

---

## 3. Requirements

**R1. One source.** Every displayed number is a backend field, or an allowed display computation (section 2) of
backend fields. Recorded days come from the data via the backend; forecast days come from the models via the
backend.

**R2. No placeholders.** No hard-coded or invented values anywhere: no "+20", no fixed defaults, no empty
dropdowns standing in for data, no controls that do nothing (a control is either connected to the backend or not
shown).

**R3. Uncertainty everywhere.** Every forecast line, bar and number shows its band or range (CONTRACT §1):
forecast bands (`*_low` / `*_high`, "80% band") for levels; scenario ranges (`change_low` / `change_high`,
`summary.*.low/high`) for effects. Recorded days show none. For a total over a period, use the backend's period
endpoint (`/api/hotel_by_period`, `/api/total_p2p_by_day?freq=`), never the sum of daily bands.

**R4. Every lever goes through the backend.** Removing, adding or editing a route, removing a country, changing
frequency, seats, load factor, transfer share, events and length of stay are sent in `POST /api/scenario`, and the
page redraws **only** from its response.

**R5. Planner values are averages over the model's forecast.** A load factor or transfer share the planner types
is the **average** for the route over the edit's dates; the backend keeps the model's day-to-day pattern and
scales it. The page labels these inputs "average" and never shows them as a flat line. Fields the planner has not
typed are left out of the request (the model's own forecast).

**R6. Results by market, season and change.** Show the scenario's `summary` (with ranges), `explanation`,
`by_nationality`, `by_region`, `by_month`, `by_season`, and `changes` (each change on its own, ranked by the size of
its guest-night effect).

**R7. The chain is visible.** For a selected route, show per day (from `routes[id]` or `/api/flight_routes`):
departures, seats, load factor, transfer share, P2P passengers; and for the scenario, from `log`: P2P change, P2P
after substitution, conversion per 100, hotel arrivals change; then guests and guest nights from `views`. Every
step's number comes from the response.

**R8. Assumptions visible and adjustable.** An "Assumptions" panel shows `/api/assumptions`: conversion rate per
nationality (low / central / high and whether estimated or region median), seasonal factors, substitution share,
length of stay by region. The planner can override conversion rates (`conversion` in the scenario request) and
add other nationalities on board (`passenger_mix`); both are sent to the backend, never applied in the browser.

**R9. Accuracy and limitations visible.** An "About the models" panel shows `/api/model_performance` `headlines`
and `limitations` verbatim, with "WMAPE = Σ|forecast − actual| ÷ Σ actual, lower is better".

**R10. Honest wording.** Forecast days are labelled "forecast" (never "data" or "default from data"); bands
"80% band"; ranges "range"; a typed load factor "average load factor". Units on every axis and number
(hotel arrivals, guests in house, guest nights, P2P passengers per day / week / month).

**R11. Calendar from the backend.** The date axis, today, window options and **seasons** (`/api/seasons`: winter
Nov–Mar, spring Apr–May, summer Jun–Aug, autumn Sep–Oct) come from the API, not from the page.

**R12. Failure is visible.** While the models load (`/api/status`), show "Loading models". A `400` shows its
`detail` next to the input that caused it; a `5xx` shows an error, never stale or invented numbers.

---

## 4. Current violations and the required fix

Each row is a defect to close. "Where" names the frontend function or FC section.

| Id | Where | What it does now | Why it is wrong | Required fix | Checked by |
|---|---|---|---|---|---|
| V1 | `rerunGuestEquationForAllDaysWithEdits` (FC §6.1) | Reruns the guest equation in the browser on view totals with typed new arrivals, same-day rate, departure rate | A second, unvalidated model; per-day rates on totals ignore that nationalities differ | Make the "Model equations" drawer **read-only**: it shows the backend's terms for the selected day (`/api/total_guests_by_day`). Remove equation editing. Hotel-side what-ifs go through `hotel_changes` (events: arrivals ± % over dates; length of stay ± %) | T05, T20 |
| V2 | `computeP2pForFlightRouteOnDay` (FC §6.2) | Edited routes' P2P = departures × seats × load factor × (1 − transfer − transit) with **one value for every day** | Holds forecast terms flat; not the flight model | Baseline: `/api/flight_routes` metrics as given. Edited / added / removed routes: `routes[id]` arrays from the scenario response | T06, T07 |
| V3 | `createAddedFlightRoute` (FC §6.3) | Builds an added route in the browser: spreads departures with a `ceil` rule, seats × load factor × shares constant every day | Invents the schedule and holds the load factor flat (the model forecasts it per day) | Send the route in `added_routes`; show its calendar, seats, load factor, transfer share and P2P from `routes[id]` (`departures_with`, `seats_with`, ...) | T08, T09 |
| V4 | `applyEquationEditsToNationalityGuests` (FC §6.4) | Scales nationality bars by a view's edited / unedited ratio | Spreads totals by ratio; goes away with V1 | Bars = `guests_by_nationality` (GET for no scenario, the scenario response's otherwise), as given | T11 |
| V5 | `with_flight_changes` (FC §5.7) | Placeholder = without + 20 | Fake numbers | Scenario response `guests_by_nationality.days[date].with_flight_changes`; with no changes, "with" = "without" | T11 |
| V6 | Flight panel "Default from data" (FC §3.6) | Ratios over the route's days from today, labelled as data | Forecast days are model forecasts, not data | Label "Forecast, average from today" (ratio of sums of the backend's daily numbers is allowed); per-day values from the backend | T07 |
| V7 | Add-route preview (FC §3.7) | "P2P per day" = weekly ÷ 7 × seats × load factor × (1 − transfer − transit) | A flat formula in the browser | Show `by_month[].p2p_per_flight` from `/api/new_route_placeholder_metrics` and, after adding, `routes[id].p2p_with` | T09 |
| V8 | Add-route "Predicted" fields (FC §3.7) | Fills from an endpoint that returned medians of other routes; a typed value then held flat | The placeholder must be the model's forecast for this route; a typed value is an average | Call the placeholder endpoint with country, city, airline, dates, weekly flights and seats; leave "Predicted" fields **out** of the request; label typed values "average" | T09, T10 |
| V9 | Season window (FC §6.5) | Winter Dec–Feb, Spring Mar–May, ... computed in the page | Not the models' seasons | `/api/seasons` | T16 |
| V10 | Region toggle (FC §3.5) | Marks itself pressed; the chart does not change | A control that does nothing | Group by `/api/regions` `nationality_region`, or hide the toggle | T12 |
| V11 | "Other" country / city (FC §3.7) | Empty list, disabled | A placeholder control | `/api/other_departure_places` (with `region`); free-text city | T13 |
| V12 | Total P2P chart (FC §3.3) | Sums all routes in the browser, including browser-built added routes and browser-edited P2P | Depends on V2, V3 | No scenario: `/api/total_p2p_by_day`; with a scenario: `p2p_total.with` (and its band) | T06 |
| V13 | All charts | No uncertainty shown | Ground rule of the challenge | R3 | T03, T04 |
| V14 | All edits (FC §7) | Never sent to the server | The model never sees the scenario | R4: `POST /api/scenario` (debounced) on every change of the scenario state | T05 |
| V15 | Flight edits (FC §3.6) | One value applied to every day from today; no frequency, no dates | Brief levers missing ("more or fewer weekly flights", "reduced winter flights"); flat values | Add **weekly flights** and **start / end dates** to the route editor; send `weekly_flights`, `start_date`, `end_date`; values are averages (R5) | T14 |
| V16 | Origin-market mix | Only route by route | Brief lever "shifts in origin-market mix" | A "Remove country" action (with optional dates) sending `removed_countries` | T15 |
| V17 | Departures in the flight panel ("Weekly flights") | Computed from day counts in the browser | Fine for recorded days; for edited / added routes the schedule is the backend's | Use `departures_with` for edited / added routes | T08 |

---

## 5. Screens: where every number comes from

| Screen element | Source (no scenario) | Source (scenario active) |
|---|---|---|
| Hotel chart, "Without flight changes" line + band | `/api/total_guests_by_day?view=` `guests`, `guests_low/high` | `views[view].guests_without(_low/_high)` |
| Hotel chart, "With flight changes" line + band | (not shown) | `views[view].guests_with(_low/_high)` |
| Effect chart / tooltip (guests change, arrivals change) + range | — | `views[view].guests_change(_low/_high)`, `arrivals_change(_low/_high)` |
| Guest total, Difference, equation drawer terms (read-only) | `/api/total_guests_by_day` day fields | same (equation terms are the no-scenario model; the with-scenario guests are `guests_with`) |
| P2P chart, no route selected | `/api/total_p2p_by_day?freq=day` `p2p`, `p2p_low/high` | `p2p_total.without`, `.with` + bands |
| P2P chart, route selected | `/api/flight_routes` `total_p2p`, `p2p_low/high` | `routes[id].p2p_without`, `p2p_with` (if the route is in `routes`; else as no scenario) |
| Flight list (routes on a day) | `/api/flights_by_day` (route keys) + `/api/flight_routes` | + added routes from `routes` (days where `departures_with > 0`) |
| Flight panel: departures, seats, load factor, transfer share per day | `/api/flight_routes` metrics (load factor = `total_pax` ÷ `total_seats`, transfer share = (`total_transfer` + `total_transit`) ÷ `total_pax`) | `routes[id].departures_with`, `seats_with`, `load_factor_with`, `transfer_share_with` |
| Flight calendar | `/api/flight_routes` days | `routes[id].departures_with > 0` |
| Nationality bars + region grouping | `/api/guests_by_nationality` (+ `_low/_high`), `/api/regions` | scenario `guests_by_nationality` |
| Add-route "Predicted" values and month preview | `/api/new_route_placeholder_metrics` | — |
| Results: summary cards, explanation, by nationality / region / month / season, each change alone | — | `summary`, `explanation`, `by_nationality`, `by_region`, `by_month`, `by_season`, `changes` |
| The chain for a route (R7) | `/api/flight_routes` | `log` rows of that route + `routes[id]` |
| Weekly / monthly tables | `/api/hotel_by_period`, `/api/total_p2p_by_day?freq=` | `by_month`, `by_season` (effects) |
| Assumptions panel | `/api/assumptions` | same, plus the request's `conversion` / `passenger_mix` |
| About the models | `/api/model_performance` `headlines`, `limitations` | same |
| Season window | `/api/seasons` | same |

---

## 6. The scenario workflow

1. **State in the page** = the scenario request (CONTRACT §4): `flight_edits`, `removed_countries`,
   `added_routes`, `hotel_changes`, and optionally `conversion`, `passenger_mix`. Nothing else is "edited".
2. **On every change of that state**, after 400 ms without another change, `POST /api/scenario`. Show a busy
   state on the results and the "with" lines (about 1–2 s). If a newer request is sent, ignore older responses.
3. **Empty state** (`{}` or no changes): do not call; show the no-scenario numbers; hide "with" lines and the
   results panel.
4. **Draw only from the response** (section 5). Keep the last good response on screen while a new one loads.
5. **Errors:** `400` → show `detail` next to the offending input and keep the last good response; `5xx` → an
   error banner.
6. **Reset all changes** clears the request state (and the "with" lines); added routes are removed with it.
7. **Persisting** (optional): save the request JSON (e.g. `localStorage`) and resend it on reload.

---

## 7. Displaying uncertainty

| What | Field | Draw | Tooltip / label |
|---|---|---|---|
| Hotel guests forecast | `guests_low/high` | Shaded band around the pink line, 20% opacity | "80% band: in 80% of past forecasts, the actual landed within this range" |
| Guests with flight changes | `guests_with_low/high` | Shaded band around the blue line | same |
| P2P forecast (total or route) | `p2p_low/high`, `p2p_total.*_low/high` | Shaded band around the blue line | same |
| Effect of a scenario (daily) | `guests_change_low/high`, `arrivals_change_low/high` | Band or error bars on the effect chart | "Range of the effect: how many hotel guests a passenger brings, low to high end of what history supports" |
| Effect totals | `summary.*.low/high`, `by_*` `low` / `high` columns | "−36,114 (−44,809 to −27,553)" | same |
| Nationality bars | `without_flight_changes_low/high` | Error bars | 80% band |
| Recorded days | `null` | No band | — |

Never draw a band the backend did not give, never sum bands, never show a forecast without its band.

---

## 8. Input ranges (the only numbers the page may hard-code)

The backend validates the same ranges and answers `400` with a message.

| Input | Range |
|---|---|
| Weekly flights (added or edited route) | 1–70 |
| Seats per flight | added: 1–1000; edited: 1–2000 |
| Load factor (average) | 0–1 |
| Transfer share + transit share (average) | each 0–1, together ≤ 1 |
| Dates | within 2025-08-01 … 2026-02-28 (today on), start ≤ end |
| Event | % of arrivals, any sign; start and end dates required |
| Length of stay | % longer (negative: shorter) |
| Conversion override | hotel arrivals per 100 extra passengers, ≥ 0 |
| Passenger mix | shares ≥ 0, together ≤ 1, never the route country's own nationality |

---

## 9. Test cases

Run against the running backend. "Equals" means to the displayed precision. A test passes only if every step
passes.

| Id | Test | Steps | Expected |
|---|---|---|---|
| T01 | Single source, no scenario | Load the page. For 5 random forecast days, compare every number shown (hotel chart, guest total, P2P chart, bars) with the API responses. | All equal. |
| T02 | No hard-coded data | Search the page code for numeric literals and fixed lists. | Only section 8's ranges, colours and layout sizes. No dates, seasons, today, sample values, "+20". |
| T03 | Bands on forecasts | Load the page; look at the hotel chart, P2P chart and bars. | Every forecast series shows its band; recorded days show none; band values equal the API's `*_low/high`. |
| T04 | Bands on effects | Disable London–Etihad. | Summary cards show ranges equal to `summary`; the "with" line has its band; effect values show their range. |
| T05 | Levers go through the backend | Make one change of each lever (remove route, add route, frequency, seats, load factor, transfer share, remove country, event, length of stay). | Each triggers one `POST /api/scenario` (debounced) whose body contains it; the page redraws from the response only. |
| T06 | Total P2P | With a scenario (e.g. disable London–Etihad from 2025-11-01), deselect routes. | The P2P chart shows `p2p_total.without` and `.with` with bands; no browser sum. |
| T07 | Edited route is model-driven | Set London–Etihad average load factor 0.95. | `routes[id].load_factor_with` varies from day to day (at least 20 distinct values over the period); its seat-weighted average over the edited days equals 0.95 (±0.005); the panel shows the backend's per-day values and labels 0.95 "average". |
| T08 | Added route schedule from the backend | Add Gdansk–Wizz Air, 3 flights a week, 230 seats, 2025-10-01 to 2026-02-28. | The calendar shows flights exactly on days with `departures_with > 0` (3 in every full week; the first and last weeks can have fewer); seats per day equal `seats_with`. |
| T09 | Added route P2P is the model's | Same route, "Predicted" fields untouched. | The request has no `load_factor` / `transfer_share`; `routes[id].p2p_with` on flight days varies (not one value); the preview shows `by_month` from the placeholder endpoint, not a formula. |
| T10 | Placeholder is the model for this route | Open Add route; choose Poland / Gdansk / Wizz Air; set dates and weekly flights. | The page calls `/api/new_route_placeholder_metrics` with country, city, airline, weekly flights, seats and dates; the fields show its values and `based_on`. |
| T11 | Bars | No scenario, then a scenario. | Bars equal `/api/guests_by_nationality`, then the response's `guests_by_nationality`; "with" equals "without" when there is no scenario; nothing scaled in the browser. |
| T12 | Region toggle | Click Region. | Bars grouped by `/api/regions`; the sums per region equal the sum of the nationalities' bars. |
| T13 | Other countries | Open Add route, choose Other. | The 12 countries from `/api/other_departure_places`; the city is free text; the request carries `region`; the response's `notes` mention a country new to the hotel data if applicable. |
| T14 | Frequency and dates on a route | London–Etihad: weekly flights 14 from 2025-11-01 to 2026-03-31. | Request has `weekly_flights`, `start_date`, `end_date`; `departures_with` is 2 on days in the window and unchanged before it; P2P before 2025-11-01 unchanged. |
| T15 | Remove a country | Remove Saudi Arabia for January 2026. | Request has `removed_countries`; every Saudi route in `routes` has `p2p_with` 0 in January and unchanged outside; Saudi Arabia appears in `by_nationality`. |
| T16 | Seasons | Use the Season window. | Its boundaries equal `/api/seasons` periods (winter 2025/26 = 2025-11-01 to 2026-02-28 on the axis). |
| T17 | Results by market and season | Any scenario. | `by_nationality`, `by_region`, `by_month`, `by_season` shown with ranges; values equal the response. |
| T18 | Sensitivity | A scenario with 3+ changes. | `changes` shown, each with its range, ranked by size of guest-night effect; the note that their sum can differ from the total when changes interact. |
| T19 | Explanation | Any scenario. | `explanation` shown verbatim (and per change). |
| T20 | Equation drawer read-only | Open "Model equations". | Terms for the selected day equal `/api/total_guests_by_day`; no editable inputs; no browser recursion code left (`rerunGuestEquationForAllDaysWithEdits` removed). |
| T21 | Assumptions | Open Assumptions; set the UK conversion rate to 30. | Panel equals `/api/assumptions`; the request carries `"conversion": {"UNITED KINGDOM": 30}`; the UK effect changes, its range collapses (overridden rate). |
| T22 | About the models | Open About the models. | `headlines` and `limitations` shown verbatim; WMAPE defined. |
| T23 | Loading and errors | Start the backend and the page together; then send seats 5000. | "Loading models" until `/api/status` is ready; the `400` `detail` appears next to the seats input; nothing else changes. |
| T24 | Wording | Review every label. | No "data" on forecast days; "average" on typed load factor / transfer share; "80% band" and "range" as in section 7; units on every axis. |
| T25 | Removed browser math | Search the page code. | `computeP2pForFlightRouteOnDay`, `createAddedFlightRoute` (math part), `applyEquationEditsToNationalityGuests`, `rerunGuestEquationForAllDaysWithEdits` and every multiplication of a count by a rate or share are gone. |

---

## 10. Definition of done

- [ ] V1–V17 fixed.
- [ ] T01–T25 pass, with screenshots of T03, T04, T07, T08, T14 kept for the submission.
- [ ] Every number on screen can be traced to a field in `CONTRACT.md`.
- [ ] No placeholder text, value or inactive control anywhere.
- [ ] The "About the models" and "Assumptions" panels exist and match the API.
