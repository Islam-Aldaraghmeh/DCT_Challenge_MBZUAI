# Backend requests

Stuff the UI can't do without backend changes. Most important first.

1. **Route schedules.** API only gives days per week, not which days or dates a route flies. Backend has the full schedule. Need a call that returns each route's seats per date (e.g. `GET /api/route/schedule?route=…`). Then the cards can show current flights in grey with changes on top, and a small calendar for irregular routes (36 of 140 don't keep a weekly pattern). Also stops seat changes landing on days a route doesn't fly.

2. **Extra flights on a new route crash.** `new_route` + `add_seats` on the same new route gives HTTP 500. So new routes need the same number of flights every day for now.

3. **12 countries give 0 guests on a new route.** Australia, Brazil, Czechia, Denmark, Finland, Mexico, Morocco, Norway, Pakistan, Romania, South Africa, Sweden. They have hotel data but no flights, and get no conversion rate.

4. **Region lookup.** No way to get the region of a country that isn't in the flight data. UI makes the planner pick it, which could disagree with the backend.

5. **Country names are case sensitive.** "kuwait" ≠ "Kuwait" (gives 0). UI fixes the spelling, backend should too.

6. **Settings you can't change yet.** Conversion rate and other-nationality mix exist in the model but not in the API. The 93% fill for added seats and 87% for new routes are fixed. "Would have come anyway" isn't built.

7. **Optimizations.**
   - Top flights: guests per 100 seats is for the whole window, not the season. Routes with no flights in the chosen months return 0.
   - Best month: limited to Aug 2025 – Feb 2026 (data ends there).
   - What moves guests most: conversion rate and season can't be tested as levers, and there's no ranking across all routes. Needs a backend function.
   - `/api/why` can say things like "1008% of the gap". Should be in words.
   - Not built: "weeks until 90% sure" and the "why" track record.

8. **Small stuff.**
   - Seats-filled and stay-share settings apply to the whole window, not the edit's dates.
   - When a card sends several edits, the result is labelled by the last one. An optional label on edits would fix it.
   - `/api/report` says "0 seats per day" for seat changes and extra flights.
   - `/api/reveal` takes about 5 seconds. Should be cached.

9. **Report and Evidence sections.** Need more work, both how they look and what's in them. Rework them when the backend is next touched (e.g. faster reveal, clearer "why" wording, report text).
