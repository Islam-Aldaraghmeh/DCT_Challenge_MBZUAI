# What the UI needs from the backend

Everything the UI cannot do on its own, found while working on the UI (Nov 2026). The UI is built around each
gap: it does the UI-only part and says what it cannot know. Nothing here has been changed in `Backend/` or `src/`.
Numbers were checked against the running API and the stage-1 flight grid (read-only).

Order: what matters most for the demo first.

---

## 1. Each route's real schedule (dates, not just "days per week")

**The gap.** `/api/routes` and `/api/route` give `days_per_week` and `seats_per_day` (averages over the next 8 weeks).
They do not say which days a route flies. The backend has it: the stage-1 grid holds every route's seats on every
date up to 28 Feb 2026 (the planner's schedule is an input, not a forecast).

**Why it matters.**
- An edit can only say "these weekdays": a seat change applied to "every day" also puts flights on days a route
  does not fly. 81 of the 140 routes do not fly daily (Etihad Sochi, 3 days a week: an untouched "every day" edit
  gave +2,833 guests before the UI started edits at "no change").
- The card cannot show the current schedule, so the weekday flight buttons can only show changes (+1, +2, ✕), not
  "Mon 1 flight, Tue none…".
- Schedules are often not weekly. Over Aug 2025 – Feb 2026, of the 140 routes: 51 fly daily; 61 keep one weekly
  pattern in at least 90% of weeks; 43 in 60–90%; **36 have no pattern that holds even 60% of weeks** (IndiGo
  Lucknow: 17 different weekly patterns; Air Arabia Moscow: 16); 32 start or stop inside the window; 32 have seats
  differing by more than 25% between weekdays.

**The idea.**
1. A read-only call, e.g. `GET /api/route/schedule?route=…` → `[{date, seats, flies}]` for the forecast window
   (or add it to the route card). Optional summary fields: `seats_by_weekday` (7 numbers) and `regular` (true when
   one weekly pattern holds in ≥90% of weeks).
2. The UI then shows on each card a week strip with the **current flights in grey** and the planner's changes on top
   (Mon 1 → 2). For the 36 irregular routes it shows a small calendar of the window (weeks × days) instead, because a
   weekly pattern would misrepresent them.
3. Edits stay as they are (`add_seats`, `remove`, `edit_route` with weekdays and dates): the UI can then send the
   route's own flying weekdays, so a seat change lands only on days the route flies.

**Not in the data:** flight counts and aircraft. "One flight" stays a planner-supplied seats-per-flight number (the
UI asks for it and labels it as the planner's).

## 2. Extra flights on a new route (crash)

Sending `new_route` and then `add_seats` on that same new route returns **HTTP 500**
(`Simulator/schedule.scenario_routes`: the new route has no rows yet when `add_seats` runs, so `route_rows.iloc[0]`
fails). So a new route can only have one seat number for all its days; "+1 extra flight on Thursdays" works on
existing routes only. Fix: apply `add_seats` to new-route rows after they are built, or let `new_route` take seats per
weekday.

## 3. New routes from 12 hotel markets give 0 guests

A new route from Australia, Brazil, Czechia, Denmark, Finland, Mexico, Morocco, Norway, Pakistan, Romania, South
Africa or Sweden returns 0 guests. These have hotel data but no flights, and
`stage4_link/flight_part.rates_with_borrowed_countries` skips hotel markets ("nothing to borrow") although they have no
rate row. The UI also cannot tell them from countries with no hotel data, so it shows "No hotel data" for them.

## 4. Region of any country

`/api/countries` lists only the 33 countries with flights. For a country new to the data the UI asks the planner to
pick its region, which may disagree with `stage4_link/regions.py` (the region the backend actually uses for the
borrowed rate). Ask: `GET /api/region?country=…` (or the full country → region table).

## 5. Country names are case-sensitive

`new_route` with "kuwait" is a different country from "Kuwait" and gives 0 guests. The UI now corrects the spelling to
`/api/countries`, but the backend could match names the way `regions.canonical_name` does.

## 6. Settings the planner cannot change yet

The modelling code supports more than the API exposes:
- **Own conversion rate** per route (`own_k`) and **the passenger mix** of other nationalities (`others_mix`) exist in
  `stage4_link/other_nationalities.py` / `Forecaster.rates_with_own_k`, but `RouteOverride` in `Backend/schemas.py`
  has neither.
- Fixed rules with no override: added seats fill at 93% (`schedule.ADDED_SEAT_FILL`), a new route opens at 87%, and
  "share who would have come anyway" (diversion, about 45%) is not built.

## 7. Optimizations

Checked against the API: most of the Optimizations page can be built in the UI with what exists.

| Question | Backend needed? |
|---|---|
| Best markets per seat | No: `/api/rank` (already connected). |
| Best plan within limits | No: `/api/plan` takes a target, dates, seat budget and cap per market (tested). |
| Top flights for a goal | No for "in total" (`/api/plan`, answers by country) and for "one nationality" (that country's routes ranked by guests per 100 seats, `/api/routes`). A plan **per route** rather than per country would need the backend. Now built in the UI: it runs the scenario for the routes with the most guests per 100 seats. Two gaps: that figure is for the whole window (a per-season figure would pick better candidates), and `add_seats` on a route with no flights in the chosen months returns 0 (no rate to fill the seats at; Wizz Air Tel Aviv flies only in August), so the UI skips those routes. |
| Best month to launch | No: the UI can run the scenario once per start month (7 calls, about 1 s each) and compare. A backend function would be faster and could use equal-length windows past Feb 2026 (the data ends there). |
| What moves hotel guests most | **Partly.** The UI can explain one route against another with `/api/why` (seats filled, stay share, conversion rate) and run "+10% seats / +5 points seats filled / +5 points stay share" as scenarios. A real ranking of levers needs the backend: the conversion rate cannot be changed through the API (item 6), season is not a lever a scenario can move, and the step sizes are a modelling choice. Also `/api/why` can report shares above 100% ("1008% of the gap" for Kuwait vs Riyadh) when factors pull in opposite directions; the sentence should say so in words. |

Not built at all (from `features.md`): "weeks until 90% sure" (`confidence`) and the "why" track record.

## 8. Small things

- A card that sends several edits (extra flights on some days, a day switched off) comes back in `by_route` under one
  label: the label of the **last** edit sent. The UI sends the plain edit last so the chip reads "Kuwait (edited)". An
  optional `label` on an edit would remove the trick.
- `/api/report`'s "Changes" lines print `edit.seats or 0`, so a change in seats or extra flights reads "0 seats per day". The
  UI's Report screen lists the changes itself and offers the backend's Markdown only as a download.
- `/api/reveal` takes about 5 seconds (the Evidence screen shows a loading line); caching it per group and period would make
  it instant.
- `UI/src/api/types.ts` now has the response types of `trust`, `reveal`, `precedents`, `plan` and `money`, copied field for field from
  `Backend/schemas.py` (no field invented).
