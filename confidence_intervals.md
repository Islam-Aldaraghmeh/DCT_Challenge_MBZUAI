# How the 80% range of a route change is calculated

What the simulator shows for "add 100 seats a day on Etihad Kuwait, Sep–Nov" is a bar (the normal case) and a range
that holds the outcome 80% of the time on past data. This is how the range is built. Code: `Backend/ranges.py`,
`Backend/workspace.py` (`guest_paths`), `src/Simulator/uncertainty.py`.

## 1. The normal case (the bar)

    extra passengers per day  = added seats × seats filled × share staying in Abu Dhabi × 0.93
    extra guests per day      = extra passengers × conversion rate k × season × timing (same day / next day)

Seats filled and share staying are the route's own forecast rates (the flight model); 0.93 is the measured fill of
added seats; k, season and timing are measured per nationality (the weekday barcode). A new route takes the model's
cold-start forecast × 0.87 instead. All of this is a point: one number per day.

## 2. Doubt 1: the flight model can be wrong about the passengers

Every quarter from Jan 2024 to Jul 2025 the models were refitted on data up to that date and run 213 days ahead (7
back-tests). For each back-test, route and days ahead we keep the error the model made:

    error = (actual passengers + 1) / (forecast passengers + 1)

To get a range we do not model these errors, we replay them whole:

- the forecast window is cut into 28-day blocks;
- each of 500 paths picks, for each block, one back-test date at random and multiplies the extra passengers by that
  date's errors for this route, day by day. Because a whole block comes from one date, a bad month stays bad on every
  day of it, which is how real misses behave;
- only errors on days up to the forecast date are used (nothing after it may be known);
- a route a back-test did not have (it did not fly yet) takes the median error of all routes on that day.

Calibration. Seven dates are too few: when each back-test is held out and its range built from the other six, the raw
range holds the actual only 58% of the time for big routes (above 120 passengers a day) and 28% for tiny ones, not
80%. So the replayed error is stretched around its median by the factor that makes the held-out check reach 80%,
per route size class and per period (about 2.0 for big routes, up to 10 for tiny ones). Stretching around the median
keeps the route's bias as it was measured: if the model over-forecast a route in every back-test, its range sits below
the bar, on purpose.

## 3. Doubt 2: the conversion rate is a measured number with a range

k comes from two independent measurements (the bridge and the weekday barcode) pooled with their disagreement; the rate
table gives low / central / high as central ∓ 1.28 sd (an 80% range). Each path draws one multiplier per nationality
from that spread (normal, never below 0) and keeps it for the whole window: the rate is one number we are unsure of,
not a daily noise. Other-nationality guests, when a planner switches them on with the region estimate, draw from a
±100% spread instead (the reference research measured 9.6 per 100 with an 80% range of 0–22).

## 4. Putting it together

    path = extra guests (point) × replayed flight error (calibrated) × conversion-rate draw

500 paths, summed to the level shown (day / week / month, nationality / region / all, or the whole window). The range
is the 10th to 90th percentile of the 500 totals at that level. Ranges are never added up across periods or markets:
each level is summed first, then the percentiles are taken, so shared misses stay shared.

## 5. The grey "normal ups and downs"

A separate question: would the extra even show in the hotel numbers? The baseline hotel forecast of the affected
markets gets the same replay with the hotel-side error library (calibrated at nationality / region / all × period), and
half its range width is the noise band. An extra smaller than that band is "within noise".

## 6. What is not in the range

- the doubt about the 0.93 fill rule and the 0.87 cold-start factor (both measured, used as fixed numbers);
- the hotel-side error (the "rest" of arrivals does not move with the scenario; it sits in the noise band instead);
- edits far outside the data (seat changes above 4× a route were never observed).

## Example (forecast made 31 Jul 2025, +100 seats a day, 1 Sep – 30 Nov)

| Route | Normal | 80% range | Why that width |
|---|---|---|---|
| Etihad Kuwait | +1,391 | +948 to +1,598 | small past errors on the route, Kuwait's rate well measured |
| Etihad Moscow | +1,179 | +534 to +1,941 | the route was over-forecast by 14–52% in the 2024 back-tests; Russia's rate has a wider spread |
| Both | +2,569 | +1,803 to +3,084 | |

## Why the daily view shows no range

At day level a route's passengers swing about ±50% from one day to the next in the back-tests (10% of days carry
less than half the forecast: moved or cancelled flights), and the calibration stretches that further. The daily
range then covers the whole bar (0.08 to 1.77 of it for Etihad Kuwait) while most of that swing is operational
noise, not doubt about whether the planner's added seats fill and convert. So the daily view shows bars only
(decided 7 Nov); ranges are read weekly and monthly, where the noise averages out (0.45–1.47 and 0.55–1.37 of the
bar for the same route).
