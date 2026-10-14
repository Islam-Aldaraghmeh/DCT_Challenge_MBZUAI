# UI alignment guide: instructions and checklist

**For:** whoever builds the frontend and its server (`ux/`).
**Goal:** every number on screen is a result of the project's trained models, shown with its uncertainty. The UI
computes nothing of its own, invents nothing, and never holds a forecast value constant.
**Proof:** section 10 lists reference values produced by the models. The UI passes when it shows the same
numbers for the same inputs. `reference_values.py` (next to this file) reproduces every one of them.

Read sections 1–2 first (the rule), then 3 (how to get each number), 4 (what each control means), 5–8 (screens,
uncertainty, wording, what to remove), and finish with the checklists (9–11).

---

## 1. What the competition expects

DCT Abu Dhabi asks for a tool that predicts how flight changes affect hotel visits. It is judged on technical
accuracy and modelling rigour (40%, including how well it reproduces historical guest numbers), creativity (20%),
practicality and realism (20%), clarity (20%). The page must deliver:

| DCT success criterion | What the page does |
|---|---|
| A working simulator: changing aviation and market factors updates hotel guest numbers | Every control changes the scenario; the server reruns the models; the page redraws |
| A transparent conversion chain (seats → passengers → visitors → guest nights), **assumptions visible and adjustable** | Show the chain for a route and a scenario from model outputs; show the assumptions and let the planner override the adjustable ones |
| Back-testing on held-out periods, honest error metric (WMAPE) | "About the models" panel with the models' accuracy |
| Sensitivity: which factors move guest numbers most | Each change's effect on its own, ranked, each with its range |
| Results by source market and season, not one headline figure | Results by nationality, region, month and season |
| A short non-technical explanation | The model's one-sentence explanation of the scenario |
| Assumptions stated, limitations acknowledged; uncertainty as honest ranges | Assumptions and limitations panels; a band or range on every forecast and effect |

If a judge points at any number, the team must be able to name the model that produced it.

---

## 2. The rule

**The server gets every number from the model package. The page only displays it.** Nothing is re-implemented,
approximated, filled in or held flat.

### 2.1 The model package is the only source

The UI's server imports the project's model package: the `simulator` package and `model_store.py` (with the
`Models/` folder of trained models, and the `flight_src`, `hotel_src`, `bridge_src` packages they use) from the
model repository. It never re-implements a model, never trains anything, and never reads a model's numbers from
anywhere else. The raw data files may still be read for **recorded** facts (the flight schedule, July 2025 hotel
data), never for forecasts.

### 2.2 Allowed in the server or the page (display only)

- Show a model number, formatted and rounded for display.
- Sort, filter and group model numbers for display (e.g. by region).
- The difference of two model numbers shown side by side ("with" − "without", "today − yesterday").
- A sum or seat-weighted average of model numbers for a **labelled** total or average, e.g. a week's P2P or a
  period's average load factor (Σ passengers ÷ Σ seats).
- Validate inputs against section 4.3, and show the model package's error messages.
- Chart rendering, colours, layout, navigation.

### 2.3 Forbidden anywhere outside the model package

| Forbidden | Instead |
|---|---|
| Rerunning the guest equation (guests = yesterday + arrivals − departures ...) with edited terms | Hotel what-ifs are model levers: events and length of stay (section 4) |
| Multiplying counts by rates or shares (seats × load factor × share, P2P × conversion, arrivals × rate) | Read the model's result |
| Holding any forecast value constant across days (load factor, P2P share, seats, rates, P2P per flight) | The models forecast every day; a planner's load factor or transfer share is a **period average** the model scales its daily forecast to (section 4.2) |
| Spreading flights over days, or guests over nationalities, by any rule | The model decides flight days and who the extra guests are |
| Scaling one group's numbers by another's ratio | Each group's numbers come from the model |
| Placeholders, defaults, sample numbers, "+N" deltas, controls that do nothing | Model numbers, or no control |
| Hard-coded dates, today, seasons, period labels | From the model package (section 3.2) |
| Computing a band, or adding bands up | The model package's band for exactly that series and period length |

If a screen needs a number the model package does not give, ask for it to be added to the model side. Do not
approximate it.

---

## 3. How to get every number (server side, Python)

All snippets run as written from the folder that holds `model_store.py` (they are the calls `reference_values.py`
makes). Route ids in the model package are `"Country | City | Airline"` (spaces around `|`); the page may keep
`"Country|City|Airline"` and convert.

### 3.1 Load once

```python
from simulator import (Simulator, add_route, disable_route, enable_route, reset_route, set_pattern, set_seats,
                       set_load_factor, set_transfer_share, add_country, remove_country, add_event, set_length_of_stay)
from simulator import network as N
from simulator.simulation import SEASONS, periods
from simulator.uncertainty import apply_band

sim = Simulator.load()      # once at server start, about 25 s; nothing is trained. Keep one instance.
```

Run scenario calls one at a time (a lock around `sim.simulate`); each takes 1–3 s.

### 3.2 Calendar

| Need | Source |
|---|---|
| First forecast day ("today") | `sim.start` → 2025-08-01 |
| Last day | `sim.end` → 2026-02-28 |
| Recorded hotel days | `sim.hotel` (every series, to 2025-07-31) |
| Date axis shown | 2025-07-01 (recorded July) to `sim.end` |
| Season of a month | `SEASONS[month]`: winter Nov–Mar, spring Apr–May, summer Jun–Aug, autumn Sep–Oct |
| Season label of each date | `periods(dates, "season")` → `"summer 2025"`, `"autumn 2025"`, `"winter 2025/26"` |
| Nationalities / regions | `sim.nationalities()` (45), `"DOMESTIC"` (residents), `sim.region_of(name)`, `sim.regions()` |

### 3.3 Hotel numbers with no changes

| Need | Call | Notes |
|---|---|---|
| Guests in house per day, recorded then forecast, with 80% band | `sim.guests(freq="d", nationality=None, region=None, segment="all", start="2025-07-01")` | Columns `observed` (recorded days), `hotel forecast`, `hotel forecast low`, `hotel forecast high`. `freq="w"` / `"m"` gives the per-day average per week / month with that period's band. `segment`: `"all"`, `"international"`, `"domestic"` |
| Arrivals and guest nights per period, with bands | `sim.baseline("month")`, `sim.baseline("week", "region")`, `sim.baseline("month", "nationality")`, `sim.baseline()` (whole period) | Columns `arrivals`, `arrivals low/high`, `same_day`, `guest_nights`, `guest_nights low/high` |
| The guest equation's terms for one day (read-only display) | `sim.engine.arrivals`, `.same_day`, `.departures`, `.guests`, `.rate` — arrays [day, series], days = `sim.engine.dates`, series = `sim.series` | Forecast days only. Recorded days: `sim.hotel` (`guests`, `arrivals`, `same_day`, `departures`, `dep_rate`). Sum the series of a view for its totals |
| Guests per nationality per day (bars) | forecast: `sim.engine.guests[:, sim.series.index(n)]`; recorded: `sim.hotel` | Band per nationality: `sim.guests(freq="d", nationality=n)` |

### 3.4 Flight numbers with no changes

| Need | Call | Notes |
|---|---|---|
| P2P passengers per day, all routes / a country / a region / a route, recorded then forecast, with 80% band | `sim.p2p(freq="d", country=None, region=None, route=None, start="2025-07-01")` | Columns `observed`, `flight forecast`, `flight forecast low/high`; `freq="w"` / `"m"`: per-day average per week / month, that period's band |
| One route per day: seats, load factor, P2P share, P2P | `N.route_detail(sim, sim.network, route_id)` | Forecast days. Load factor and share vary day by day (the model's forecast). Transfer share = 1 − P2P share |
| One route per week / month, with band | `sim.forecast_p2p(route, freq="month")` (or `"week"`, `"day"`) | Columns `operating_days`, `seats`, `p2p`, `p2p low/high`, `load_factor`, `p2p_share` |
| Departures (flights) per day | The flight file schedule: max(1, round(Average Weekly Frequency × days in month ÷ 7)) | A recorded schedule fact, not a forecast |
| Routes flying in the period | `sim.routes()`, `sim.network` (one row per route) | `sim.find_route("london etihad")` → route id |

### 3.5 Scenarios

Build the list of changes from the page's controls (section 4.1), then:

```python
results, combined = sim.simulate(changes, freq="day", conversion=None, passenger_mix=None)
```

`results[i]` is change i **alone**; `combined` is all of them **one after the other**. Both are `ChangeResult`s:

| Need | Read | Notes |
|---|---|---|
| Whole-period effect with range | `combined.total.sum()` → `arrivals`, `arrivals low/high`, `guest nights`, `guest nights low/high` | `low` / `high`: every conversion rate at the low / high end of what history supports |
| Effect per day / week / month / season | `combined.total` (rows = periods of `freq`), `combined.at("week" / "month" / "season").total` | Same columns |
| Effect per nationality / region, with ranges | `combined.summary()`, `combined.summary(by="region")` | Whole period |
| Effect per period × nationality | `combined.arrivals`, `combined.guest_nights` | Central values |
| Daily change per nationality at each end of the range | `combined.daily["low" / "central" / "high"]` = (arrivals change, guests change), arrays [day, column]; columns `combined.daily["columns"]` | For a view: sum its columns; range = min / max of the low and high sums. A country new to the hotel data gets its own column |
| Guests "with" for a view | guests "without" (3.3) + that view's daily guests change | Band: the "without" band's relative width applied to "with" |
| Each change on its own (sensitivity), ranked | `results[i].name`, `results[i].total.sum()`, `repr(results[i])` | Their sum can differ from `combined` when changes interact |
| One-sentence explanation | `repr(combined)` | Show verbatim |
| What each step did | `combined.steps`, `combined.log` | Log: route, before / after, P2P before / after, P2P after substitution, conversion per 100, arrivals change |
| A route before / after, per day | `N.route_detail(sim, combined.before.network, rid)`, `N.route_detail(sim, combined.after.network, rid)` | Seats, load factor, P2P share, P2P. Changed routes = the ones the planner touched + `combined.log["route_id"]` |
| Total P2P "with" | total P2P "without" (3.4) + Σ over changed routes (P2P after − P2P before) | Band: the "without" band's relative width |
| Departures of an edited / added route | Its weekly flights (section 4.1) on the days it flies (P2P > 0) | — |

### 3.6 Preview of a route before adding it

Run the route **alone** as a scenario: `sim.simulate([add_route(...)], freq="month")`. Its `route_detail` on
`combined.after.network` gives the model's seats, load factor, P2P share and P2P per day, and `combined` gives
its hotel effect. Show averages and the month-by-month pattern as the "Predicted" values. Leave load factor and
transfer share **out** of `add_route` unless the planner typed them.

Typical schedule values for the form (weekly flights, seats per flight) may come from similar existing routes in
the flight file (a recorded fact, labelled as such: "typical for this airline here").

### 3.7 Assumptions and overrides

| Need | Source |
|---|---|
| Conversion rate per nationality (hotel arrivals per 100 extra own-country passengers), low / central / high, estimated or region median | `sim.conversion` |
| Seasonal factor (month × region), substitution share, length of stay by region | `sim.seasonal`, `sim.substitution` (0.2), `sim.stay` |
| Planner override of conversion rates | `sim.simulate(..., conversion=30)` (all) or `conversion={"UNITED KINGDOM": 30, "Gulf": 5}`; overridden rates have no range |
| Other nationalities on a country's flights | `sim.simulate(..., passenger_mix={"United Kingdom": {"INDIA": 0.15, "UNITED STATES OF AMERICA": 0.05}})` (shares of passengers, ≤ 1 together, never the country's own nationality); the country's own effect is unchanged, these are added |

### 3.8 Accuracy and limitations

`Outputs/model_report.json` (built by `python build_models.py`): `headlines` (one sentence per model) and every
table of `Outputs/model_report.md`. WMAPE = Σ|forecast − actual| ÷ Σ actual (lower is better). Limitations to
show as they are:

- Who is on each flight is not in the data: extra passengers from a country move that country's own nationality in
  the hotel data (plus any nationalities the planner adds with a passenger mix).
- Conversion rates come from how hotel arrivals moved with each country's passengers in the past; flights and hotels
  share holiday demand, so they may lean high. On 45 real route launches and exits the measured response was lower.
- Visitors arriving through Dubai, by road or on connections are not in the Abu Dhabi flight data.
- Residents (DOMESTIC) are never moved by flights; only events and length of stay move them.
- The test files carry hotel arrivals but no guests, so guest forecasts for Aug 2025 – Feb 2026 cannot be checked
  against actuals; their bands come from back-tests.
- Scenario ranges cover the conversion rate; forecast bands cover forecast error. Neither covers events the data has
  never seen.

---

## 4. What each control means

### 4.1 Controls → model changes

`spf` = seats per flight: the planner's value, else the route's current average (Σ seats ÷ Σ departures from
today, from the flight schedule). `w` = weekly flights. `start`, `end` = the dates the control applies to (default:
2025-08-01 to 2026-02-28). Outside those dates the route is as scheduled.

| Control | Model change |
|---|---|
| Disable a route | `disable_route(rid, start, end)` |
| Enable it again | `enable_route(rid)`; undo everything on a route: `reset_route(rid)` |
| Weekly flights `w` on a route | `set_pattern(rid, "daily" if w > 7 else round(w), start, end)` and `set_seats(rid, seats=spf * max(w / 7, 1), start=start, end=end)` |
| Seats per flight (no frequency change) | `set_seats(rid, pct=100 * (new_spf / current_spf - 1), start=start, end=end)` |
| Average load factor | `set_load_factor(rid, value, start, end)` |
| Average transfer + transit share | `set_transfer_share(rid, transfer + transit, start, end)` |
| Remove a whole country (origin-market mix) | `remove_country(country, start, end)` |
| Bring a country's routes back | `add_country(country)` |
| Add a route | `add_route(country, city, airline, seats=spf * max(w / 7, 1), pattern="daily" if w > 7 else round(w), start=start, end=end, region=region, load_factor=None, transfer_share=None)` — `load_factor` / `transfer_share` only if the planner typed them; `region` only for a country new to the data (from `sim.regions()`) |
| Add a whole new country with routes | `add_country(country, routes=[(city, airline, seats_per_day, pattern), ...], start=..., end=..., region=...)` |
| Event / holiday (more or fewer hotel arrivals) | `add_event(pct, start, end, nationality=None, region=None, name="...")` |
| Longer / shorter stays | `set_length_of_stay(pct, nationality=None, region=None, start=None, end=None)` |
| Conversion rate override, passenger mix | `simulate(..., conversion=..., passenger_mix=...)` (3.7) |

A route that already exists (same country, city and airline) is edited, not added again.

### 4.2 The meaning behind each change (show it in tooltips)

| Change | What the model does |
|---|---|
| Any flight change | The flight model re-forecasts the route's passengers for every day (season, weekday, holidays, the route's history; a new route starts without history) |
| Average load factor / transfer share | A **period average**, not a constant: the model's day-to-day forecast is kept and scaled so that, over the dates given, passengers ÷ seats (or P2P ÷ passengers) equals the value. Days are capped at 1 |
| Weekly flights up to 7 | That many days a week, spread over the week (3 → Mon, Wed, Sat) |
| Weekly flights above 7 | Every day, with weekly ÷ 7 flights a day (more seats per day) |
| Dated changes on the same route | Each applies on its own dates; where they overlap, the latest wins |
| Passengers → hotel arrivals | Extra P2P passengers from a country × that nationality's conversion rate × the region's seasonal factor for the month |
| Substitution | When another route still serves the same city that month, 20% of a schedule change is taken from (or given to) that route |
| Hotel arrivals → guests | The departure model's daily departure rates carry the extra guests forward; guest nights = the sum of guests in house |
| A country new to the hotel data | Becomes its own guest group with its region's typical conversion rate and length of stay |
| Event | ± pct % of the forecast hotel arrivals of the chosen group between the dates |
| Length of stay | Guests of the chosen group stay pct % longer (negative: shorter) |
| Range of an effect | Every conversion rate at the low (10th percentile) and high (90th percentile) end of 200 re-estimates on resampled history |

### 4.3 Input ranges (the only numbers the page may hard-code)

| Input | Range |
|---|---|
| Weekly flights | 1–70 |
| Seats per flight | 1–1000 (new route), 1–2000 (existing route) |
| Average load factor | 0–1 |
| Transfer share, transit share | each 0–1, together ≤ 1 |
| Dates | 2025-08-01 to 2026-02-28, start ≤ end |
| Event, length of stay | %, any sign |
| Conversion rate | ≥ 0 hotel arrivals per 100 passengers |
| Passenger mix | shares ≥ 0, together ≤ 1, not the country's own nationality |

---

## 5. Screens: every element and its source

| Element | No scenario | Scenario active |
|---|---|---|
| Hotel guests chart (view: all / international / nationality) + 80% band | 3.3 `sim.guests` | "Without" as before; "With" = 3.5 guests with + band |
| Guest total and "Difference" for the selected day | 3.3 | 3.5 "with" |
| "Model equations" drawer (read-only) | 3.3 equation terms for the day | same (the scenario's guests are its "with" line) |
| P2P chart, all routes + band | 3.4 `sim.p2p` | 3.5 total P2P "with" + band |
| P2P chart, one route + band | 3.4 `route_detail` / `sim.p2p(route=...)` | 3.5 route before / after |
| Flight list for a day | Flight schedule (routes flying that day) | + added routes on days they fly; disabled routes marked |
| Flight panel: departures, seats, load factor, transfer share, P2P per day | 3.4 | 3.5 route after |
| Flight calendar | Flight schedule | Days the route flies after the change |
| Nationality bars ("without" / "with") + region grouping | 3.3 per nationality, `sim.region_of` | "With" = 3.5 per nationality |
| Add-route "Predicted" values and month pattern | 3.6 | — |
| Results: summary (with ranges), explanation, by nationality / region / month / season, each change alone | — | 3.5 |
| The chain for a route: seats → load factor → P2P → (after substitution) → conversion → arrivals → guest nights | 3.4 | 3.5 `combined.log` + route after + effects |
| Weekly / monthly tables with bands | `sim.baseline("week"/"month")`, `sim.p2p(freq="w"/"m")` | `combined.at(...)` (effects) |
| Assumptions panel (with overrides) | 3.7 | same + the overrides in use |
| About the models (accuracy, limitations) | 3.8 | same |
| Season window | 3.2 | same |

---

## 6. Showing uncertainty

| What | Band / range | How | Tooltip |
|---|---|---|---|
| Any forecast level (guests, arrivals, guest nights, P2P) | 80% forecast band (`... low` / `... high`) | Shaded band around the line, about 20% opacity, same colour | "80% band: in 80% of past forecasts, the actual landed within this range" |
| Any effect of a scenario (daily, per period, per nationality, total) | Conversion range | Band or error bars; numbers as "−46,122 (−56,523 to −36,548)" | "Range of the effect: how many hotel guests a passenger brings, at the low and high end of what history supports" |
| Recorded days | none | no band | — |
| Overridden conversion rate | none (the planner fixed it) | single value | "Rate set by the planner" |

Never draw a band the model package did not give, never sum daily bands into a weekly band (use the weekly
call), never show a forecast without its band.

---

## 7. Wording

- Forecast days are "forecast", never "data" or "default from data". Recorded days are "recorded".
- A typed load factor / transfer share is "average load factor" / "average transfer share".
- "80% band" for forecasts, "range" for effects. "Hotel arrivals", "guests in house", "guest nights",
  "P2P passengers" (passengers ending their trip in Abu Dhabi), with "per day / week / month".
- "Predicted" fields are the model's forecast for that route; "typical" values are from similar routes in the
  flight schedule.
- Seasons are named as the model package names them ("winter 2025/26").

---

## 8. What to remove from the current UI

From the frontend's own handoff (`FRONTEND_CONTRACT.md`):

| Remove | Replace with |
|---|---|
| `rerunGuestEquationForAllDaysWithEdits` and editable equation boxes (FC §6.1, §3.8) | A read-only equation drawer (3.3); hotel what-ifs as events / length of stay (4.1) |
| `computeP2pForFlightRouteOnDay` (FC §6.2): P2P from one flat value per metric | 3.4 / 3.5 route numbers |
| `createAddedFlightRoute` math (FC §6.3): `ceil` spreading of departures, constant seats × load factor × shares | `add_route` (4.1) and 3.5 route numbers |
| `applyEquationEditsToNationalityGuests` (FC §6.4): ratio scaling of bars | Bars from 3.3 / 3.5 |
| `with_flight_changes` placeholder (+20) (FC §5.7) | 3.5 per nationality |
| "Default from data" on forecast days (FC §3.6) | "Forecast, average from today" from 3.4 |
| Add-route preview formula weekly ÷ 7 × seats × load factor × (1 − transfer − transit) (FC §3.7) | 3.6 |
| Season rule Dec–Feb / Mar–May / Jun–Aug / Sep–Nov in the page (FC §6.5) | 3.2 seasons |
| Region toggle that does nothing (FC §3.5) | Grouping by `sim.region_of` |
| Empty "Other" country list (FC §5.5) | Hotel nationalities with no route in the flight file (`sim.nationalities()` minus flight countries), with `sim.region_of`; free-text city |
| Flight edits applied as one value to every day, with no frequency and no dates (FC §3.6) | Weekly flights, seats, average load factor, average transfer share, each with dates (4.1) |
| Edits that never reach the server (FC §7) | Every change goes into `sim.simulate` (3.5) |
| Charts with no band | Section 6 |

---

## 9. Checklist A: implementation

**Source of numbers**
- [ ] The server imports the model package and calls only what section 3 lists; no model is re-implemented.
- [ ] Every forecast number on screen comes from a section 3 call; recorded numbers from the data via the server.
- [ ] No placeholder, default, sample or hard-coded number except section 4.3's ranges.
- [ ] Today, the axis, seasons, nationalities and regions come from section 3.2.

**No browser math (section 2.3)**
- [ ] Guest equation recursion removed; equation drawer read-only.
- [ ] No count × rate or share anywhere in the page or server outside the model package.
- [ ] No forecast value held constant across days; typed load factor / transfer share sent as averages.
- [ ] No spreading of flights or guests; no ratio scaling; no band arithmetic.

**Controls (section 4.1)**
- [ ] Disable / enable a route, with dates.
- [ ] Weekly flights on an existing route, with dates.
- [ ] Seats per flight, average load factor, average transfer + transit share, with dates.
- [ ] Remove / restore a whole country, with dates.
- [ ] Add a route (any country, city typed freely, region for a new country), "Predicted" values from 3.6.
- [ ] Events and length of stay (by nationality or region, with dates).
- [ ] Conversion-rate override and passenger mix in the Assumptions panel.
- [ ] Reset all changes.

**Outputs (section 5)**
- [ ] Hotel chart: without / with lines, both with bands; per view.
- [ ] P2P chart: all routes and one route, without / with, with bands.
- [ ] Flight panel and calendar from model numbers (before / after).
- [ ] Nationality bars without / with, grouped by nationality or region.
- [ ] Results: summary with ranges, explanation, by nationality, region, month, season, each change alone (ranked).
- [ ] The chain for a route.
- [ ] Assumptions panel; About the models panel (accuracy, WMAPE definition, limitations).

**Uncertainty and wording (sections 6–7)**
- [ ] Every forecast has its 80% band; every effect its range; recorded days none.
- [ ] Labels: forecast / recorded, average, 80% band, range, units everywhere.

**Behaviour**
- [ ] Loading state until `Simulator.load()` finishes; errors from the model package shown next to the input.
- [ ] Scenario recomputed (debounced, one at a time) whenever a control changes; stale responses ignored.

---

## 10. Checklist B: acceptance against the models' own numbers

Run each case in the UI and compare with the value shown. Values are the model package's output
(`python handoff/reference_values.py` prints them all). They must match to the displayed precision; a mismatch
means the UI is not showing the model.

### Calendar and no-change numbers

- [ ] First forecast day 2025-08-01; last day 2026-02-28; recorded hotel days to 2025-07-31.
- [ ] Seasons on the axis: summer 2025 (2025-07-01 – 2025-08-31), autumn 2025 (2025-09-01 – 2025-10-31),
      winter 2025/26 (2025-11-01 – 2026-02-28).
- [ ] All guests, 2025-07-31 (recorded): **44,547**.
- [ ] All guests, 2025-08-01 forecast: **46,229.7**, 80% band **41,016.6 – 51,442.8**.
- [ ] International guests, 2025-08-01 forecast: **25,843.0** (= the sum of the 45 nationality bars that day).
- [ ] India, guests in house per day, December 2025 average: **4,617.8** (band **2,424.5 – 6,811.2**).
- [ ] All hotel arrivals, August 2025: **467,481** (band **418,341 – 516,622**); guest nights **1,335,293**
      (band **1,202,748 – 1,467,839**).
- [ ] United Kingdom, 2025-08-01 equation terms (read-only): arrivals **505.093**, same-day guests **12.182**,
      departures **474.943**, guests **2,220.15** (yesterday **2,201**).
- [ ] All routes, P2P per day, August 2025 average: **19,862.0** (band **18,717.7 – 21,006.3**).
- [ ] London–Etihad, 2025-08-01: seats **1,684**, load factor **1.0031**, P2P share **0.2193**, P2P **370.5**.
- [ ] London–Etihad load factor varies by day: **0.846 – 1.024**, 191 distinct values (never one flat value).

### Scenarios (each starting from the schedule in the data; whole period Aug 2025 – Feb 2026)

| # | Scenario | Hotel arrivals (range) | Guest nights (range) | Also check |
|---|---|---|---|---|
| S1 | Disable London–Etihad | **−46,121.9** (−56,523.3 to −36,548.2) | **−215,966.1** (−264,670.4 to −171,136.9) | — |
| S2 | Add Gdansk–Wizz Air, 3 flights a week, 230 seats, 2025-10-01 to 2026-02-28, load factor and transfer **left to the model** | **+1,741.8** (+1,219.3 to +2,481.8) | **+5,523.0** (+3,866.2 to +7,869.3) | 65 flight-days on Mon, Wed, Sat; P2P per flight-day **179.4 – 210.3** (median 200.4), not one value; load factor 0.832 – 0.975 |
| S3 | London–Etihad, average load factor 0.95 | **−529.3** (−648.7 to −419.5) | **−2,486.3** (−3,047.0 to −1,970.2) | Seat-weighted average load factor over the period **0.95**; 176 distinct daily values |
| S4 | London–Etihad, 14 flights a week from 2025-11-01 (407 seats per flight) | **−11,520.0** (−14,118.0 to −9,128.7) | **−52,789.4** (−64,694.4 to −41,831.7) | Seats per day 2025-10-15 **1,372** (unchanged), 2025-11-15 **814** |
| S5 | Remove Saudi Arabia, January 2026 only | **−13,181.2** (−15,139.2 to −10,168.0) | **−31,414.4** (−35,864.6 to −24,491.9) | All 11 Saudi routes: P2P 0 in January, unchanged outside it |
| S6 | Event +20% hotel arrivals, Western Europe, 2025-12-20 to 2026-01-03 | **+7,775.4** (no range) | **+33,784.9** (no range) | — |
| S7 | Disable London–Etihad, UK conversion rate overridden to 30 per 100 | **−22,915.4** (no range) | **−107,301.5** (no range) | — |
| S8 | Disable London–Etihad, passenger mix on UK flights: 15% Indian, 5% US | **−48,293.5** (−60,124.7 to −37,542.8) | **−224,104.0** (−278,065.2 to −174,899.6) | By nationality: UK −46,122, US −2,023, India −149 |
| S9 | S1 + S2 + S6 together | **−36,604.7** (−46,266.1 to −27,553.4) | **−176,658.1** (−223,016.1 to −133,485.7) | Each alone: −46,121.9, +1,741.8, +7,775.4. By season (arrivals / guest nights): summer 2025 −6,606.3 / −29,226.2; autumn 2025 −12,931.7 / −61,755.3; winter 2025/26 −17,066.7 / −85,676.6. Explanation sentence starts "all 3 changes: arrivals -36,605 (-46,266 to -27,553), guest nights -176,658 ..." |

### Assumptions

- [ ] Conversion per 100 passengers (low / central / high): United Kingdom **47.8 / 60.4 / 74.0**, India
      **0.0 / 1.3 / 3.9**, Australia (region median) **18.6 / 28.8 / 37.4**.
- [ ] Seasonal factor, Western Europe, December: **1.09**. Substitution: **0.2**.

### Behaviour checks

- [ ] S2 sends no load factor and no transfer share for the route (the model forecasts them).
- [ ] S3's typed 0.95 is labelled "average" and the route's daily load factor still moves.
- [ ] Changing a control reruns the scenario; the numbers above appear only from the model's answer.
- [ ] With no changes, "with" equals "without" everywhere and no results panel is shown.
- [ ] An invalid input (seats 5000 on an existing route) shows the model package's message and changes nothing.

---

## 11. Definition of done

- [ ] Checklist A complete.
- [ ] Every value in checklist B matches.
- [ ] Every number on screen can be traced to a section 3 call.
- [ ] Section 8 items removed.
- [ ] No placeholder text, value or inactive control anywhere.
