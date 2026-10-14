# Backend contract: DCT flight → hotel simulator

This backend replaces the frontend's data server (`ux/app/main.py`) with the trained models. It is written against
the frontend's own contract (`FRONTEND_CONTRACT.md`, cited below as **FC §n**):

- **Every existing endpoint (FC §5.1–5.7) keeps its path, its JSON shape and its invariants (FC §9).** The page keeps
  loading; **`QA_REQUIREMENTS.md` lists what it must change** to show the models instead of its own math. The numbers are now the models' forecasts, and forecast values carry extra `*_low` / `*_high` fields
  (an 80% uncertainty band) that the page can ignore until it draws them.
- **New endpoints** answer FC §10.2 and FC §12: real scenarios (`POST /api/scenario`), regions, P2P and hotel totals
  per period with bands, assumptions, model performance, and a readiness check.

Run: `pip install -r requirements.txt` then `uvicorn api.app:app --port 8000` from this folder (see `README.md`).
Real responses for every endpoint are in `examples/`.

---

## 1. What the frontend must know first

| Topic | Rule |
|---|---|
| Date axis | 243 days, **2025-07-01 to 2026-02-28**, the same in every response (FC §2, I1). |
| Today | **2025-08-01** (`today_date`). Days before it are recorded (July 2025, from the hotel and flight data); today and later are the models' forecast. |
| Start-up | The models load in the background (about 30–40 s). Poll `GET /api/status` until `ready: true`, or just call: requests made before then wait. |
| Views | `ALL`, `INTERNATIONAL`, `DOMESTIC`, or one of the 45 nationalities exactly as in `views` (upper case, e.g. `"UNITED KINGDOM"`). |
| Route ids | `"Country|City|Airline"`, exact strings from the data (FC §2). Added routes: `"Country|City|Airline|added N"`. |
| Units | Guests, arrivals, departures, seats, passengers: counts per day. Rates and shares: 0 to 1. Dates: `YYYY-MM-DD`. |
| Errors | `400` = invalid input, `detail` says which field and why; `404` = unknown view or route; `500` / `503` = the models failed / are still loading (see `/api/status`). |

### The two kinds of uncertainty (draw both)

| Kind | Fields | Meaning (put this in a tooltip) | Where it comes from |
|---|---|---|---|
| **Forecast band** (levels) | `guests_low/high`, `p2p_low/high`, `arrivals_low/high`, `guest_nights_low/high`, `guests_without_low/high`, `guests_with_low/high` | "80% band: in 80% of past forecasts, the actual landed within this range." | The same forecast made at past dates and compared with what happened, for the same selection, period length (day / week / month) and distance ahead. On the real test period, actuals fell inside it in 79% of hotel and 73% of flight periods. |
| **Scenario range** (changes) | `guests_change_low/high`, `arrivals_change_low/high`, `summary.*.low/high` | "Range of the effect: how many hotel guests a passenger brings, at the low and high end of what history supports." | The flight → hotel conversion rate, re-estimated 200 times on resampled history (10th–90th percentile). |

`*_low` / `*_high` are `null` on recorded days (no uncertainty in what already happened). The band is always
around the forecast: `low <= value <= high` for levels; for a change, `low` and `high` are the smaller and larger
end (for a loss, `low` is the bigger loss).

### Which number is a model and which is data

| On recorded days (before today) | On forecast days (today on) |
|---|---|
| Hotel: guests, new arrivals, same-day guests from the data; departures implied by the guest equation. | Hotel: the hotel models (arrivals, same-day guests) and the departure-rate model (departures). |
| Flights: every value from `flight_data.xlsx`. | Flights: the schedule (departures, seats) from the file; passengers from the flight model (seats × load factor × P2P share). The file's own passenger counts for future days are **not** shown (they were not known in advance). |

---

## 2. Endpoints at a glance

| Method | Path | What | Status |
|---|---|---|---|
| GET | `/api/total_guests_by_day?view=` | Daily guest equation for a view (FC §5.1) + forecast band | same shape, + `guests_low/high` |
| GET | `/api/flights_by_day?date=` | Flight file rows for a day (FC §5.2) | same shape, outcome columns `null` on forecast days |
| GET | `/api/flight_routes` | Every route and its daily metrics (FC §5.3) | same shape, + `p2p_low`, `p2p_high` metrics, + `region` |
| GET | `/api/flight_route_options` | Countries, cities, airlines for "Add route" (FC §5.4) | unchanged |
| GET | `/api/other_departure_places` | Countries with no route in the data (FC §5.5) | now filled: 12 countries, `cities: []`, + `region` |
| GET | `/api/new_route_placeholder_metrics?country=&city=&airline=` | Defaults for a new route (FC §5.6) | same shape, + `based_on` |
| GET | `/api/guests_by_nationality` | Guests per nationality per day (FC §5.7) | same shape, + `without_flight_changes_low/high` |
| POST | `/api/scenario` | **New.** Flight edits, added routes, hotel changes → hotel demand with and without them | new (answers FC §10.2a) |
| GET | `/api/regions` | **New.** Nationality → region (FC §12 q4, Region toggle) | new |
| GET | `/api/total_p2p_by_day?route=&country=&region=&freq=` | **New.** P2P per day / week / month with band | new |
| GET | `/api/hotel_by_period?view=&freq=` | **New.** Arrivals and guest nights per day / week / month with bands | new |
| GET | `/api/assumptions` | **New.** Conversion rates, seasonal factors, substitution, length of stay | new |
| GET | `/api/model_performance` | **New.** Every model's accuracy (WMAPE), the content of `Outputs/model_report.json` | new |
| GET | `/api/status` | **New.** `{"ready", "error", "seconds_since_start"}` | new |
| GET | `/api/seasons` | **New.** The models' tourism seasons (month → season) and the seasons on the axis | new |

If `static/index.html` exists next to the backend, `GET /` serves it and `/static/*` its files (no-cache, as before).
Responses over 1 kB are gzipped.

---

## 3. Existing endpoints (FC §5.1–5.7)

### 3.1 `GET /api/total_guests_by_day?view=ALL` (FC §5.1)

Unchanged fields (`today_date`, `window_options`, `predicted_variables`, `views`, `view`, `days[]` with `date`,
`is_recorded`, `is_missing`, `guests`, `guests_yesterday`, `new_arrivals`, `same_day_guests`,
`same_day_guests_yesterday`, `departures`, `departure_rate`, `same_day_rate`). **Added per day:**

| Field | Meaning |
|---|---|
| `guests_low`, `guests_high` | 80% forecast band for `guests` on that day; `null` on recorded days. |

```json
{"date": "2025-08-01", "is_recorded": false, "is_missing": false,
 "guests": 46229.677, "guests_yesterday": 44547.0, "new_arrivals": 19019.232, "same_day_guests": 293.105,
 "same_day_guests_yesterday": 339.0, "departures": 16997.555, "departure_rate": 0.38449048, "same_day_rate": 0.01541098,
 "guests_low": 41016.592, "guests_high": 51442.761}
```

Guaranteed: I1, I2, I3 (every identity within 0.0003 for every view), I7, I9, I10. Counts have 3 decimals, rates 8.
`is_missing` is `false` on every day of the axis (July 2025 has no missing nationality-days). Unknown view → `404`.

### 3.2 `GET /api/flights_by_day?date=2025-08-01` (FC §5.2)

Every column of `flight_data.xlsx` under its original name, one row per route on that day, sorted by country,
city, airline. **Change:** on forecast days (today on) the outcome columns are `null` because they were not known
in advance: `Load Factor`, `Total P2P`, `Total PAX`, `Total PAX Excluding Infant`, `Total Transfer`,
`Total Transit` and the class P2P / transfer / transit counts. Schedule columns (`Total Seats`, seat capacities,
`Average Weekly Frequency`) stay. The page only reads the route keys from these rows, so nothing breaks. I4 and I5
hold: every row's route id is in `/api/flight_routes` with that date.

### 3.3 `GET /api/flight_routes` (FC §5.3)

```json
{"today_date": "2025-08-01",
 "day_metric_names": ["departures", "total_seats", "total_pax", "total_transfer", "total_transit", "total_p2p", "p2p_low", "p2p_high"],
 "routes": [{"id": "United Kingdom|London|Etihad Airways", "country": "United Kingdom", "city": "London",
             "airline": "Etihad Airways", "region": "Western Europe",
             "days": {"2025-08-01": [4, 1684.0, 1689.248, 1318.729, 0.0, 370.519, 261.504, 479.534]}}]}
```

- 176 routes (every route with a flight on the axis). `days` has an entry only for dates the route flies.
- Recorded days: the file's values; `p2p_low` = `p2p_high` = `total_p2p`.
- Forecast days: `departures` and `total_seats` from the schedule; `total_pax` = seats × the model's load factor;
  `total_p2p` = pax × the model's P2P share; `total_transfer` = pax − p2p; **`total_transit` = 0** (the model
  predicts the P2P share; transfer and transit together are `total_transfer`). `p2p_low/high`: the route's 80%
  daily band.
- I6 holds on every day: `total_p2p == total_pax - total_transfer - total_transit` (within 0.01), `departures >= 1`,
  `total_seats > 0`, `total_pax > 0`. The page maps metrics by name, so the two extra names are safe.
- `region`: the route country's region (for grouping and colours).
- About 1.6 MB raw, gzipped on the wire.

### 3.4 `GET /api/flight_route_options` (FC §5.4)

Unchanged: `{"countries": [{"country", "cities"}], "airlines": [...]}`, 33 countries.

### 3.5 `GET /api/other_departure_places` (FC §5.5)

```json
{"countries": [{"country": "Australia", "cities": [], "region": "East Asia & Pacific"},
               {"country": "Brazil", "cities": [], "region": "Americas"}]}
```

The 12 hotel nationalities with no route in the data (a planner can add one). **`cities` is empty: let the user
type the city** (any text is accepted). Send the given `region` with the added route (section 4). A country in
neither list needs a region the user picks from `/api/regions`.

### 3.6 `GET /api/new_route_placeholder_metrics?country=&city=&airline=` (FC §5.6)

Optional parameters: `weekly_flights`, `seats_per_flight` (once the user typed them), `start_date`, `end_date`
(the route's dates; default today to 2026-02-28). Pass them all when known, and call again when any changes.

```json
{"weekly_flights": 3, "seats_per_flight": 230, "load_factor": 0.936, "transfer_share": 0.062, "transit_share": 0.0,
 "based_on": "schedule: median of 1 route(s) (the airline in this country, last 90 days); load factor and transfer share: the flight model's forecast for this route, 2025-10-01 to 2026-02-28",
 "by_month": [{"month": "2025-10-01", "load_factor": 0.93, "transfer_share": 0.062, "p2p_per_flight": 208.4},
              {"month": "2026-01-01", "load_factor": 0.966, "transfer_share": 0.062, "p2p_per_flight": 216.4}]}
```

- `weekly_flights`, `seats_per_flight` (the schedule, the planner's choice): the values given, else medians of
  similar routes in the 90 days before today (the same route, else the airline in this country, the airline
  anywhere, the city, the country, every route).
- `load_factor`, `transfer_share`: **the flight model's forecast for this exact route** (as a new route, with that
  schedule), averaged over its dates. The model forecasts every flight-day separately; these are the averages to
  show in the form. `transit_share` is 0 (transfer covers both).
- `by_month`: how the model expects load factor, transfer share and P2P per flight to move month by month (a small
  table or sparkline under the "Predicted" fields).
- `based_on`: show it under the "Predicted" mark. Accepts any strings; values are within the FC §8 ranges.

### 3.7 `GET /api/guests_by_nationality` (FC §5.7)

Same shape (`nationalities`: the 45 international nationalities, alphabetical; `days[date]` with both lists in that
order; I8 holds). `without_flight_changes`: recorded guests before today, the model from today.
**`with_flight_changes` equals `without_flight_changes` here** (no flight changes in a GET); the real values come
from `POST /api/scenario` (`guests_by_nationality` in its response, same shape). **Added per day:**
`without_flight_changes_low`, `without_flight_changes_high` (80% band, `null` on recorded days). The sum over
nationalities equals view `INTERNATIONAL` (25,843 on 2025-08-01).

---

## 4. `POST /api/scenario` (new, answers FC §10.2a)

Sends the page's flight edits, disables and added routes (the body FC §10.2 proposes) and returns hotel demand
without and with them. About 1–2 s. **Debounce** calls (e.g. 400 ms after the last edit). Recompute only when flight
edits, removed countries, added routes or hotel changes change. **The page computes nothing itself: see `QA_REQUIREMENTS.md`.**

### Request

```json
{
  "flight_edits": {
    "United Kingdom|London|Etihad Airways": {"removed": true},
    "India|Mumbai|IndiGo": {"seats_per_flight": 300, "load_factor": 0.9}
  },
  "added_routes": [
    {"id": "Poland|Gdansk|Wizz Air|added 1", "country": "Poland", "city": "Gdansk", "airline": "Wizz Air",
     "start_date": "2025-10-01", "end_date": "2026-02-28", "weekly_flights": 3, "seats_per_flight": 230}
  ],
  "hotel_changes": [
    {"type": "event", "pct": 20, "start_date": "2025-12-20", "end_date": "2026-01-03", "region": "Western Europe", "name": "winter holidays"}
  ],
  "conversion": null,
  "passenger_mix": {},
  "views": null,
}
```

Every field is optional; `{}` is a valid scenario (no change). This is the request in `examples/scenario.json`; the
response below is its real output (arrays shortened). A length-of-stay change looks like
`{"type": "length_of_stay", "pct": 10, "nationality": "UNITED KINGDOM"}`.

| Field | How the model uses it |
|---|---|
| `flight_edits[routeId]` | Every field below applies from `start_date` to `end_date` (optional; default today to 2026-02-28), e.g. "fewer flights in winter". Outside those dates the route is as scheduled. |
| `.removed` | The route stops (`p2p` 0) on those dates. |
| `.weekly_flights` | Weekly frequency, 1–70: up to 7 = that many days a week (spread over the week), above 7 = every day with weekly ÷ 7 flights a day. |
| `.seats_per_flight` | Seats per flight. Default = the route's seats ÷ departures from today. Range 1–2000. The model re-forecasts passengers with the new seats. |
| `.load_factor` | The route's **average** load factor from today, 0–1. |
| `.transfer_share` + `.transit_share` | The route's **average** share of passengers connecting onward, together 0–1 (the rest are P2P). |
| `removed_countries[]` | `{"country", "start_date"?, "end_date"?}`: every route from that country stops on those dates (the origin-market mix lever). |
| `added_routes[]` | A new route from `start_date` to `end_date` (within the axis, from today). `weekly_flights` 1–70: up to 7 = that many days a week, above 7 = daily with more seats a day. `seats_per_flight` 1–1000. `load_factor`, `transfer_share` + `transit_share`: optional **averages**; leave them out (or `null`) for the flight model's own forecast, or send the placeholder values back (same result). `region` needed only for a country not in `/api/regions` (`/api/other_departure_places` gives it). `id` is echoed back as the route's key in `routes`. A route on a country\|city\|airline that already exists is added as a second route. |
| `hotel_changes[]` | `type: "event"`: `pct` % more (negative: fewer) hotel arrivals between `start_date` and `end_date` (both required). `type: "length_of_stay"`: guests stay `pct` % longer (negative: shorter), optional dates. Who: `nationality` (e.g. `"INDIA"`) or `region`; default every international nationality; DOMESTIC only if named (`"DOMESTIC"` / region `"Domestic"`). |
| `conversion` | Optional override of the conversion rate (hotel arrivals per 100 extra passengers from the nationality's own country): one number for every nationality, or `{"UNITED KINGDOM": 30, "Gulf": 5}` by nationality or region. Overridden rates have no range. |
| `passenger_mix` | Optional: other nationalities on a country's flights, added on top of the country's own nationality: `{"United Kingdom": {"INDIA": 0.15, "UNITED STATES OF AMERICA": 0.05}}` (shares of passengers, together ≤ 1, never the country's own nationality). |
| `views` | Which views to return in `views` (default: `ALL`, `INTERNATIONAL`, `DOMESTIC` and every nationality that changed). |
| `equation_edits` | Accepted for compatibility and **ignored**; a note in `notes` says so. Per-day equation editing is removed from the page (QA V1); hotel what-ifs are `hotel_changes`. |

**No number is held fixed over time.** Every route's passengers come from the flight model, day by day (season,
weekday, holidays, the route's history; a new route starts without history). A load factor or transfer share
the planner gives is a **period average**: the model's day-to-day forecast is kept and scaled so that, over all
the route's flight-days, passengers ÷ seats (load factor) and P2P ÷ passengers equal the value given (single days
are capped at 1). Example, Gdansk–Wizz Air, 3 flights a week, 230 seats: P2P per flight-day ranges from 179 to 210
(model), or 183 to 215 with an average load factor of 0.95.

### Response

```json
{
  "today_date": "2025-08-01",
  "dates": ["2025-07-01", "...243 dates"],
  "summary": {"arrivals": {"change": -36114.2, "low": -44809.4, "high": -27553.4},
              "guest_nights": {"change": -175095.0, "low": -218373.4, "high": -133485.7}},
  "changes": [{"change": "disable United Kingdom | London | Etihad Airways", "arrivals": -46121.9, "arrivals low": -56523.3,
               "arrivals high": -36548.2, "guest nights": -215966.1, "guest nights low": -264670.4, "guest nights high": -171136.9}],
  "by_month": [{"month": "2025-08-01T00:00:00.000", "arrivals": -6566.4, "arrivals low": -7977.6, "arrivals high": -5235.0, "guest nights": -29078.1, "guest nights low": -35377.3, "guest nights high": -23159.6}],
  "by_nationality": [{"nationality": "UNITED KINGDOM", "arrivals": -43541.0, "arrivals low": -53943.0, "arrivals high": -33967.0, "guest nights": -203521.0, "guest nights low": -252225.0, "guest nights high": -158691.0}],
  "by_region": [{"region": "Western Europe", "arrivals": "...same columns"}],
  "views": {
    "ALL": {"guests_without": [243 values], "guests_without_low": [...], "guests_without_high": [...],
            "guests_with": [...], "guests_with_low": [...], "guests_with_high": [...],
            "guests_change": [...], "guests_change_low": [...], "guests_change_high": [...],
            "arrivals_change": [...], "arrivals_change_low": [...], "arrivals_change_high": [...]}
  },
  "guests_by_nationality": {"nationalities": ["ARMENIA", "..."],
                            "days": {"2025-08-01": {"without_flight_changes": [...], "with_flight_changes": [...]}}},
  "routes": {"United Kingdom|London|Etihad Airways": {"p2p_without": [243 values], "p2p_with": [243 values],
             "seats_without": [...], "seats_with": [...], "load_factor_without": [...], "load_factor_with": [...],
             "transfer_share_without": [...], "transfer_share_with": [...], "departures_without": [...], "departures_with": [...]},
             "Poland|Gdansk|Wizz Air|added 1": {"p2p_without": [...], "p2p_with": [...]}},
  "p2p_total": {"without": [243 values], "without_low": [...], "without_high": [...], "with": [...], "with_low": [...], "with_high": [...]},
  "explanation": "all 3 changes: arrivals -36,114 (-44,809 to -27,553), guest nights -175,095 (...) over 7 months; most affected: United Kingdom -203,521, ...",
  "by_season": [{"season": "summer 2025", "arrivals": "...same columns as by_month"}],
  "steps": [{"step": 1, "change": "disable United Kingdom | London | Etihad Airways", "arrivals change": -46121.9, "guest nights change": -215966.1}],
  "log": [{"step": 1, "change": "disable United Kingdom | London | Etihad Airways", "route_id": "United Kingdom | London | Etihad Airways", "nationality": "UNITED KINGDOM",
           "before": "as scheduled, 1627 seats/day", "after": "disabled", "P2P before": 87394.7, "P2P after": 0.0,
           "P2P change": -87394.7, "P2P change after substitution": -75086.3, "conversion per 100 (all nationalities)": 60.4,
           "arrivals change": -46121.9}],
  "notes": []
}
```

| Field | Meaning |
|---|---|
| `dates` | The 243-day axis; every array in `views` and `routes` follows it. |
| `summary` | Whole period: change in hotel arrivals and guest nights (`change`, `low`, `high` = scenario range). Show as cards ("−36,767 arrivals (−45,399 to −28,240)"). |
| `changes` | Each change **on its own** against the data (what each lever is worth; their sum can differ from `summary` when changes interact). |
| `by_month`, `by_nationality`, `by_region` | The scenario's change per month, per nationality (source market; DOMESTIC included when it moved, new countries such as KENYA included) and per region, each with range. Sorted by size of the guest-night change. |
| `views[v].guests_without(_low/_high)` | The view's guests with no changes and its forecast band (= `/api/total_guests_by_day`). |
| `views[v].guests_with(_low/_high)` | Guests with the scenario; band = the same relative forecast band. |
| `views[v].guests_change(_low/_high)`, `arrivals_change(_low/_high)` | Daily change and its scenario range. 0 on recorded days. |
| `guests_by_nationality` | Same shape as `/api/guests_by_nationality`: the bar chart's "With flight changes" from the model. |
| `routes[id].*_without / *_with` | Every edited, added or removed route (and routes whose passengers shifted), per day, before and after: `p2p`, `seats`, `load_factor`, `transfer_share` (connecting onward, transfer + transit), `departures`. Recorded days from the flight file, forecast days from the flight model. Rates are `null` on days the route does not fly; `departures` 0. **These are the numbers to show for a route: never recompute them in the browser.** |
| `p2p_total` | All routes' P2P per day without and with the scenario, with the 80% forecast band (`null` on recorded days). The P2P chart with no route selected. |
| `explanation` | One sentence summing up the scenario (also per change in `changes[].explanation`). Show it verbatim. |
| `by_season` | The change per tourism season (seasons from `/api/seasons`). |
| `steps`, `log` | What each step did, in total and route by route (substitution: when another route serves the same city, 20% of the change moves to it). |
| `notes` | Plain sentences to show under the results (e.g. a nationality new to the hotel data). |

The guests in `views` are the model's, per nationality and summed; the page shows them as they are.

---

## 5. Other new endpoints

| Call | Response |
|---|---|
| `GET /api/regions` | `{"regions": ["Americas", ..., "Domestic"], "nationality_region": {"INDIA": "South Asia", ..., "DOMESTIC": "Domestic"}}` |
| `GET /api/total_p2p_by_day?freq=day\|week\|month&route=&country=&region=` | `{"freq", "today_date", "periods": [{"start", "is_recorded", "p2p", "p2p_low", "p2p_high"}]}`. All routes by default, or one route (`route` = route id), country or region. **Use this for the P2P chart's band**: a band for a sum of routes is not the sum of route bands. Weeks start on Monday; periods are calendar periods (the first and last can be partial). |
| `GET /api/hotel_by_period?view=ALL&freq=day\|week\|month` | `{"view", "freq", "today_date", "periods": [{"start", "is_recorded", "arrivals", "arrivals_low", "arrivals_high", "guest_nights", "guest_nights_low", "guest_nights_high"}]}`. Guest nights = guests in house summed over the period. For weekly / monthly charts and tables. |
| `GET /api/assumptions` | `conversion_per_100_passengers` (per nationality: region, source `estimated` / `region median`, low, central, high), `seasonal_factor_by_month_and_region`, `substitution_share` (0.2), `length_of_stay_nights_by_region`. For an "Assumptions" panel; all of these are what the scenario uses. |
| `GET /api/model_performance` | `headlines` (one sentence per model, ready to show), every table of `Outputs/model_report.md` (WMAPE = Σ\|forecast − actual\| ÷ Σ actual), and `limitations` (sentences to show as they are). For an "About the models" panel. |
| `GET /api/status` | `{"ready": true, "error": null, "seconds_since_start": 26.2}` |
| `GET /api/seasons` | `{"by_month": {"11": "winter", ..., "4": "spring", "6": "summer", "9": "autumn"}, "periods": [{"season": "summer 2025", "start": "2025-07-01", "end": "2025-08-31"}, ...]}`. Abu Dhabi's tourism seasons as the models use them: winter Nov–Mar (peak), spring Apr–May, summer Jun–Aug (low), autumn Sep–Oct. The page's Season window must use these. |

---

## 6. Integration tasks for the frontend

**`QA_REQUIREMENTS.md` is the acceptance standard:** the rule (the page displays, the backend computes), the
current defects V1–V17 with their fixes, where every number comes from, and test cases T01–T25. In short:

1. Point the page at this backend (or copy `ux/app/static/*` into `backend/static/`).
2. Loading state from `/api/status`.
3. Bands on every forecast (`*_low` / `*_high`) and ranges on every effect.
4. Every lever (route remove / add / frequency / seats / load factor / transfer share with dates, remove country,
   events, length of stay, conversion, passenger mix) is sent in `POST /api/scenario`; the page redraws from its
   response only: `views`, `guests_by_nationality`, `routes`, `p2p_total`, `summary`, `explanation`, `by_*`, `changes`.
5. The "Model equations" drawer becomes read-only; the browser recursion, browser P2P formula, browser-built added
   routes, ratio-scaled bars and the +20 placeholder are removed.
6. Region toggle (`/api/regions`), seasons (`/api/seasons`), "Other" countries (`/api/other_departure_places`, free-text city).
7. "Predicted" add-route values from `/api/new_route_placeholder_metrics` (called with the dialog's schedule and
   dates); fields still "Predicted" are left out of the request.
8. "Assumptions" (`/api/assumptions`) and "About the models" (`/api/model_performance`) panels.

Unit words for the screen: "hotel arrivals", "guests in house", "guest nights", "P2P passengers", "80% band",
"range", "average load factor". Guest nights over a period = the sum of daily guests in house.

---

## 7. Invariants this backend guarantees

| FC invariant | Status |
|---|---|
| I1 one shared date axis (243 days, every view) | holds |
| I2 `today_date` inside `days`, `is_recorded` = `date < today_date` | holds |
| I3 recursion consistency | holds within 0.0003 for every view; recorded days reproduce the data exactly |
| I4 route keys match | holds (every row of `/api/flights_by_day` is in `/api/flight_routes` with that date) |
| I5 same ISO date strings | holds |
| I6 day metrics | holds; `total_transit` is 0 on forecast days |
| I7 views accepted back; nationality names match | holds |
| I8 `guests_by_nationality` covers every date, lists aligned | holds (also in the scenario response) |
| I9 `window_options` | unchanged |
| I10 `predicted_variables` | unchanged |
| New: bands | `low <= value <= high` on forecast days; `null` on recorded days |
| New: scenario arrays | every array in `views` / `routes` has 243 values in `dates` order |

---

## 8. Answers to FC §12

1. **Date axis and today:** unchanged, 2025-07-01 to 2026-02-28, today 2025-08-01.
2. **I3 totals:** every view satisfies I3 (the equation drawer shows consistent terms). Edits are not computed in
   the browser any more: hotel what-ifs go through `hotel_changes` in `POST /api/scenario`.
3. **Bridge:** runs in Python (option 10.2a): `POST /api/scenario`. Model: extra hotel arrivals of a nationality =
   extra P2P passengers from its own country × that nationality's conversion rate (`/api/assumptions`) × a seasonal
   factor; a planner can add other nationalities on board with `passenger_mix`.
4. **Regions:** `/api/regions`.
5. **Routes:** still country + city + airline. Extra countries: `/api/other_departure_places` (cities typed by the user).
6. **Saving:** not on the server. The scenario request is plain JSON: the page can keep it (e.g. `localStorage`)
   and resend it after a reload.
