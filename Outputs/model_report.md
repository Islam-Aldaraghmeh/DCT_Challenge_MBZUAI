# Model report
Generated 2026-11-01 19:22 by `python build_models.py`. Every number below comes from the cached models and evaluations in `Models/`; rebuild with `--rebuild <artifact>`.

**Metric**, unless stated: WMAPE % (weighted mean absolute percentage error) = 100 x sum |forecast - actual| / sum actual - the total miss as a share of the total actual; each miss counts in proportion to its volume. Lower is better. *Total* = summed over all routes / nationalities before scoring; *nationality x day* = scored per cell; *macro WMAPE* = WMAPE per nationality, then averaged. Bias %: + = over-forecast. Mix error % = share of guests put on the wrong nationality.

## Headline numbers

| model | result |
|---|---|
| Flight P2P (flight/p2p_test) | all-routes weekly total 3.6% (same as last year 5.2%, recent + last year blend 4.4%), monthly 3.5%, route x day 17.4%, bias -3.5% - one forecast from 1 Oct 2025 |
| Hotel guests from known arrivals (hotel/departure) | one 212-day forecast from each of 6 origins (the deliverable's setting): 11.4% per nationality (benchmark 14.8%), total guests 3.0%, bias +0.3%; team protocol 10.9% (team's best 11.61%) |
| Hotel forecast with nothing known (hotel/full_* + seasonal naive) | all guests' arrivals, test period: monthly total 3.9% (HotelGBM alone 4.8%, seasonal naive alone 3.9%), daily total 7.5%; international monthly 6.4% |
| Flight -> hotel bridge (bridge/rates) | international monthly total 6.2% -> 5.7% with actual flights, 5.9% with forecast flights - test period |
| Route changes (third check of the rates) | 107 real launches / exits at country level: 9.5 hotel arrivals per 100 passengers (90%: 5.8 to 16.6); the rate table with the same weights 10.5 (7.6 - 13.9); dates moved +-26 weeks: 6.6 / 5.4 |
| 80% uncertainty bands | on the test period the actual landed inside the band in 92% of hotel-arrival periods and 73% of flight periods (weeks and months; 80% expected) |
| One network-wide rate | 13.6 hotel arrivals per 100 extra passengers; held-out error 766 vs own-country 749 vs none 799 |

## Data

* Flights: 01 Jan 2023 - 28 Feb 2026, 250 routes, 33 countries, daily
* Hotels, train: 01 Jan 2022 - 31 Jul 2025, 45 nationalities + DOMESTIC
* Hotels, test: 01 Aug 2025 - 28 Feb 2026 (arrivals and same-day guests; no guests)

## Inventory

| artifact | description | on disk | size MB | built |
|---|---|---|---:|---|
| data/flight_grid | daily grid of every route (country \| city \| airline), flight_data.xlsx | True | 25.1 | 2026-10-11T22:29:41 |
| data/flight_raw | flight_data.xlsx as given (every column), for the API's flight tables | True | 20.9 | 2026-10-13T19:56:04 |
| data/hotel_train | daily hotel grid per nationality + DOMESTIC, to 31 Jul 2025 (train files) | True | 3.6 | 2026-10-11T22:29:42 |
| data/hotel_test | hotel test period: arrivals and same-day guests (no guests), Aug 2025 - Feb 2026 | True | 0.3 | 2026-11-01T18:50:45 |
| hotel/departure | departure-rate model (3 seeds): guests from known arrivals - the test submission | True | 6.1 | 2026-10-11T22:30:04 |
| hotel/full_international | hotel forecast with nothing known (arrivals, same-day, departure rate), 45 nationalities | True | 3.6 | 2026-10-12T22:58:16 |
| hotel/full_domestic | hotel forecast with nothing known (arrivals, same-day, departure rate), DOMESTIC | True | 3.4 | 2026-10-12T22:58:26 |
| flight/p2p_test | flight P2P model, regular routes, trained to 30 Sep 2025 - the flight test deliverable | True | 2.8 | 2026-10-11T23:00:39 |
| flight/p2p_simulator | flight P2P model, all routes, trained to the hotel data's end (31 Jul 2025) - the simulator's | True | 2.8 | 2026-10-11T23:01:47 |
| bridge/table | out-of-sample hotel errors vs own-country P2P surprise, 5 refits (Mar 2024 - Jul 2025) | True | 5.5 | 2026-10-13T01:38:01 |
| bridge/model | bridge coefficients: extra own-nationality hotel arrivals per extra own-country P2P passenger | True | 0.0 | 2026-10-12T23:17:42 |
| bridge/draws | bridge coefficients re-estimated 200 times on resampled weeks (conversion ranges) | True | 0.1 | 2026-10-13T01:38:05 |
| bridge/weekday | weekday barcode: own-nationality check-ins per passenger from within-week timing, with bootstrap errors (independent of the bridge; hotel data to 31 Jul 2025) | True | 0.0 | 2026-11-01T18:17:36 |
| bridge/season | seasonal multipliers of the conversion rate (weekday barcode by season, regions where it varies) | True | 0.0 | 2026-11-01T18:50:46 |
| bridge/rates | conversion rates per nationality: bridge and weekday measurements combined by precision, 80% range; plus the other-nationality assumption | True | 0.0 | 2026-11-01T18:19:50 |
| simulator/baseline_arrivals | hotel arrivals and same-day guests forecast for the simulation period (no flights): HotelGBM per nationality, totals reconciled with the seasonal naive | True | 0.3 | 2026-11-01T18:52:13 |
| backtest/hotel | hotel forecasts from each month start Jan 2024 - Jan 2025 (models refitted twice) vs what happened: arrivals, guests, and guests from known arrivals | True | 8.7 | 2026-11-01T19:15:03 |
| backtest/flight | flight model trained to 31 Dec 2024, a forecast every week Jan - Sep 2025, vs what flew | True | 33.4 | 2026-10-13T19:12:23 |
| eval/flight_validation | backtest/flight scored: a forecast every week Jan - Sep 2025 | True | 0.0 | 2026-10-13T19:04:38 |
| eval/flight_test | flight/p2p_test: one forecast made 1 Oct 2025 for every scheduled flight to 28 Feb 2026 | True | 0.8 | 2026-10-13T19:04:39 |
| eval/hotel_departure | departure-rate model vs the team's benchmark, refitted for 4 validation windows | True | 0.0 | 2026-10-13T19:06:57 |
| eval/hotel_single_origin | departure-rate model the way the deliverable works: ONE 212-day forecast from each of 6 origins (model refitted before each) vs the team's benchmark | True | 0.0 | 2026-11-01T19:17:45 |
| eval/hotel_full | hotel arrivals with nothing known, test window (Aug 2025 - Feb 2026): HotelGBM alone, the seasonal naive, and the reconciled forecast the simulator uses, vs the arrivals published in the test files | True | 0.6 | 2026-11-01T19:17:59 |
| eval/bridge_test | hotel forecast alone vs + bridge with forecast P2P vs + bridge with actual P2P, test period | True | 0.0 | 2026-11-01T19:18:45 |
| eval/bridge_folds | total daily hotel error: no correction vs own-country bridge vs one network-wide rate, leave-one-refit-out | True | 0.0 | 2026-10-13T19:07:47 |
| eval/route_events | real route launches / exits at country level: the own-nationality hotel response vs the rate table, with the +-26-week placebo | True | 0.0 | 2026-11-01T19:18:47 |
| eval/guest_engine | simulator guests: fixed departure rates vs re-running the departure model, 4 test changes | True | 0.0 | 2026-11-01T19:19:49 |
| eval/uncertainty | 80% bands from the back-tests, checked on the real test period: how often the actual fell inside | True | 0.0 | 2026-11-01T19:19:50 |

## 1. Flight P2P model - `flight/p2p_test`
P2P passengers per route and day = seats x load factor x P2P share; gradient-boosted trees, each predicting the change from the route's last 28 days. Regular routes only (102 routes). Trained to 30 Sep 2025; horizon 220 days. The simulator uses `flight/p2p_simulator`: the same model on all routes, trained to the hotel data's end.

### Validation: trained to 31 Dec 2024, a forecast every week (Wednesdays) to 30 Sep 2025 (39 forecasts, 116 routes)

| level | model | same as last year | recent + last year blend | model bias % |
|---|---:|---:|---:|---:|
| route x day | 21.5 | 24.3 | 23.5 | -2.4 |
| route x week | 17.4 | 19.5 | 19.1 | -2.4 |
| route x month | 15.1 | 16.6 | 16.3 | -2.4 |
| country x month | 9.3 | 10.8 | 11.9 | -2.4 |
| all routes x day | 5.7 | 8.1 | 9.7 | -2.4 |
| all routes x week | 4.6 | 5.7 | 8.7 | -2.4 |
| all routes x month | 3.8 | 4.7 | 7.4 | -2.4 |

By days ahead (same target dates 2025-08-08 - 2025-09-30):

| days ahead | route x day WMAPE % |
|---|---:|
| 0-29 days | 16.7 |
| 30-59 days | 16.9 |
| 60-89 days | 16.9 |
| 90-119 days | 17.2 |
| 120-149 days | 17.4 |
| 150-179 days | 17.6 |
| 180-209 days | 17.7 |
| 210-239 days | 18.0 |

80% of validation weeks: the all-routes weekly total landed between -4.7% and +8.2% of the forecast.

### Test: one forecast made 01 Oct 2025 to 28 Feb 2026

| level | model | same as last year | recent + last year blend | model bias % |
|---|---:|---:|---:|---:|
| route x day | 17.4 | 19.7 | 18.1 | -3.5 |
| route x week | 13.3 | 14.9 | 13.9 | -3.5 |
| route x month | 11.3 | 12.1 | 11.0 | -3.5 |
| country x month | 8.1 | 8.9 | 7.0 | -3.5 |
| all routes x day | 4.7 | 6.4 | 5.5 | -3.5 |
| all routes x week | 3.6 | 5.2 | 4.4 | -3.5 |
| all routes x month | 3.5 | 4.4 | 2.4 | -3.5 |

| month | actual | forecast | same as last year | forecast vs actual % |
|---|---:|---:|---:|---:|
| 2025-10-01 | 480,364 | 465,577 | 455,534 | -3 |
| 2025-11-01 | 451,552 | 434,944 | 430,565 | -4 |
| 2025-12-01 | 544,423 | 511,810 | 507,719 | -6 |
| 2026-01-01 | 511,359 | 502,123 | 493,508 | -2 |
| 2026-02-01 | 409,899 | 399,156 | 415,620 | -3 |

Validation 80% band coverage on the test: actual weekly total inside the band in 95% of 20 full weeks.

Where the error comes from:

| airline type | share of P2P % | share of error % | daily WMAPE % | bias % |
|---|---:|---:|---:|---:|
| home_hub | 41.3 | 62.3 | 26.3 | -6.8 |
| low_cost | 44.5 | 25.8 | 10.1 | -0.3 |
| full_service | 14.3 | 11.9 | 14.6 | -4.0 |

| forecast flag | share of P2P % | daily WMAPE % |
|---|---:|---:|
| low confidence | 7.4 | 32.6 |
| normal | 92.6 | 16.2 |

## 2. Hotel guests from known arrivals - `hotel/departure`
Guests in house rolled forward day by day: departures = guests carried over x departure rate; the rate from gradient-boosted trees (average of seeds (0, 1, 2), squared error). Used for the hotel test submission and by the simulator. Each window refits the model on data before it. Columns: macro WMAPE (per nationality, then averaged) by days ahead; *average of groups* is the team's protocol metric; total guests WMAPE = level error; mix error = share of guests on the wrong nationality.

| window / model | WMAPE 1-7 days | WMAPE 8-30 days | WMAPE 31-90 days | WMAPE 91-151 days | average of groups | total guests WMAPE | mix error % | bias % | DOMESTIC WMAPE | WMAPE 152-245 days |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| team protocol (Dec 2024 - Apr 2025, a forecast every day) / departure-rate model | 9.35 | 11.48 | 11.81 | 10.79 | 10.86 | 2.82 | 3.44 | -0.58 | 3.89 |  |
| team protocol (Dec 2024 - Apr 2025, a forecast every day) / benchmark (month x weekday rate) | 12.47 | 14.86 | 14.86 | 14.27 | 14.12 | 5.11 | 4.48 | 3.84 | 8.11 |  |
| hold-out (Jul - Nov 2024, a forecast every day) / departure-rate model | 8.60 | 11.20 | 12.12 | 11.88 | 10.95 | 3.54 | 3.22 | -0.22 | 3.41 | 11.92 |
| hold-out (Jul - Nov 2024, a forecast every day) / benchmark (month x weekday rate) | 11.73 | 14.97 | 15.57 | 15.82 | 14.52 | 4.56 | 4.20 | 2.28 | 5.13 | 18.38 |
| hold-out (May - Jul 2025, a forecast every day) / departure-rate model | 8.62 | 10.99 | 11.47 | 12.47 | 10.89 | 1.81 | 2.18 | 0.56 | 3.70 |  |
| hold-out (May - Jul 2025, a forecast every day) / benchmark (month x weekday rate) | 11.26 | 14.59 | 14.12 | 16.43 | 14.10 | 3.11 | 2.78 | -0.24 | 4.16 |  |
| dress rehearsal (Aug 2024 - Mar 2025, the test's season and length, a forecast every day) / departure-rate model | 9.13 | 11.72 | 12.45 | 12.52 | 11.46 | 3.06 | 3.64 | 0.68 | 4.60 | 12.60 |
| dress rehearsal (Aug 2024 - Mar 2025, the test's season and length, a forecast every day) / benchmark (month x weekday rate) | 12.25 | 15.41 | 15.76 | 15.43 | 14.71 | 4.83 | 4.38 | 2.80 | 5.70 | 14.67 |

Team's results on the team protocol (average of groups): team: CatBoost + LSTM average 11.61%, team: CatBoost 12.35%, team: LSTM 12.26%.

### The deliverable's setting: one 212-day forecast per origin
The test submission is a single forecast from 1 Aug 2025 rolled for 212 days. The same thing from 6 past origins (2024-02-01 .. 2025-05-01, the model refitted on the data before each; windows cut at the data's end), scored on published cells. Mean over the origins:

| model | nationalities scored | days | WMAPE 1-7 | WMAPE 8-30 | WMAPE 31-90 | WMAPE 91-151 | WMAPE 152-245 | average of groups | macro all days | total guests WMAPE | bias % | DOMESTIC WMAPE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| benchmark (month x weekday rate) | 46.00 | 186.83 | 12.94 | 14.84 | 15.65 | 15.80 | 15.26 | 14.81 | 15.00 | 4.24 | 2.43 | 5.78 |
| departure-rate model | 46.00 | 186.83 | 9.10 | 11.54 | 12.17 | 12.87 | 12.64 | 11.42 | 12.09 | 2.97 | 0.29 | 4.82 |

Per origin (departure-rate model):

| forecast from | average of groups | macro all days | total guests WMAPE | bias % | DOMESTIC WMAPE |
|---|---:|---:|---:|---:|---:|
| 2024-02-01 | 10.19 | 11.76 | 2.72 | 0.15 | 4.60 |
| 2024-05-01 | 11.99 | 12.62 | 3.40 | 2.79 | 7.53 |
| 2024-08-01 | 11.01 | 12.10 | 3.54 | -2.26 | 4.57 |
| 2024-11-01 | 12.45 | 12.23 | 2.94 | 0.91 | 4.27 |
| 2025-02-01 | 11.93 | 12.25 | 2.78 | -0.61 | 3.94 |
| 2025-05-01 | 10.94 | 11.58 | 2.44 | 0.78 | 4.02 |

The test period has no actual guests, so the submission itself cannot be scored here.

## 3. Hotel forecast with nothing known - `hotel/full_international`, `hotel/full_domestic` + the seasonal naive
Arrivals, same-day guests and departure rate for every future day directly (213 days), anchored on the same weekday recently and last year (HotelGBM). Its totals drift, so the simulator's baseline (`simulator/baseline_arrivals`) keeps its nationality mix but reconciles each segment's daily total with the seasonal naive (the same weekday last year x each series' recent year-on-year trend): the total becomes the average of the two (`hotel_src/reconcile.py`). Scored on the arrivals published in the test files (one forecast from 1 Aug 2025; weeks = complete Monday-Sunday weeks).

| segment / forecast | nationality x day | total x day | total x week | total x month | bias % |
|---|---:|---:|---:|---:|---:|
| international / HotelGBM | 31.7 | 13.4 | 11.6 | 10.1 | -5.7 |
| international / seasonal naive | 34.1 | 10.5 | 7.3 | 3.8 | 0.7 |
| international / reconciled (simulator) | 31.2 | 10.5 | 8.6 | 6.4 | -2.5 |
| domestic / HotelGBM | 12.8 | 12.8 | 8.9 | 6.9 | 5.6 |
| domestic / seasonal naive | 12.0 | 12.0 | 7.6 | 6.7 | 5.4 |
| domestic / reconciled (simulator) | 11.6 | 11.6 | 8.1 | 6.7 | 5.5 |
| all guests / HotelGBM | 23.3 | 9.1 | 6.4 | 4.8 | -0.7 |
| all guests / seasonal naive | 24.3 | 8.4 | 5.4 | 3.9 | 2.8 |
| all guests / reconciled (simulator) | 22.5 | 7.5 | 5.3 | 3.9 | 1.0 |

| month (all guests) | actual | HotelGBM | seasonal naive | reconciled (simulator) | reconciled vs actual % |
|---|---:|---:|---:|---:|---:|
| 2025-08-01 | 486,509 | 466,685 | 472,377 | 469,539 | -3 |
| 2025-09-01 | 395,754 | 390,575 | 392,001 | 391,279 | -1 |
| 2025-10-01 | 438,064 | 440,695 | 453,556 | 447,172 | 2 |
| 2025-11-01 | 401,185 | 420,206 | 436,755 | 428,453 | 7 |
| 2025-12-01 | 475,509 | 471,042 | 494,905 | 482,812 | 2 |
| 2026-01-01 | 462,145 | 503,752 | 485,554 | 494,633 | 7 |
| 2026-02-01 | 406,233 | 351,551 | 414,743 | 383,338 | -6 |

## 4. Flight -> hotel link - `bridge/rates`
Per nationality: extra own-nationality hotel arrivals per extra own-country P2P passenger, from two independent measurements combined (table below), checked a third way on real route launches and exits. *bridge* (`bridge/model`): the hotel model's out-of-sample arrival errors vs the country's P2P surprise (same day + day before) at 5 refits (2024-03-31 - 2025-03-31). *weekday* (`bridge/weekday`): the nationality's within-week check-in shape vs the weekdays its flights land, which demand cannot fake.

### Real test period (Aug 2025 - Feb 2026), international arrivals
*forecast P2P*: the flight model's passengers, known in advance; *actual P2P*: the passengers that flew (the ceiling).

| level | hotel only | + bridge (forecast P2P) | + bridge (actual P2P) | gain from bridge, forecast P2P | gain from bridge, actual P2P |
|---|---:|---:|---:|---:|---:|
| total per day | 10.48 | 11.05 | 10.42 | -0.57 | 0.06 |
| nationality x day | 31.49 | 31.43 | 30.10 | 0.07 | 1.39 |
| total per week | 8.54 | 8.88 | 8.49 | -0.34 | 0.04 |
| nationality x week | 25.01 | 24.88 | 23.87 | 0.13 | 1.14 |
| total per month | 6.21 | 5.88 | 5.72 | 0.33 | 0.49 |
| nationality x month | 20.23 | 19.33 | 18.90 | 0.90 | 1.33 |
| bias (whole period) | -2.15 | -0.95 | -0.20 |  |  |

Own-country P2P forecast vs the bridge's normal level (WMAPE % against actual P2P):

| level | flight model | normal (last year x trend) |
|---|---:|---:|
| country x day | 11.67 | 28.73 |
| country x week | 9.34 | 25.32 |
| country x month | 7.92 | 24.42 |

### Held-out folds: does a correction predict the total daily hotel error? (mean absolute error, arrivals/day)

| fold | no correction | own-country bridge, summed | one network-wide rate | network rate per 100 |
|---|---:|---:|---:|---:|
| held out: from 2024-03-31 | 545.1 | 488.4 | 496.3 | 13.7 |
| held out: from 2024-06-30 | 545.3 | 510.7 | 503.6 | 13.9 |
| held out: from 2024-09-30 | 1,086.1 | 1,036.8 | 1,061.3 | 12.2 |
| held out: from 2024-12-31 | 1,168.8 | 1,101.0 | 1,149.9 | 13.1 |
| held out: from 2025-03-31 | 648.2 | 610.2 | 619.4 | 15.2 |
| mean | 798.7 | 749.4 | 766.1 | 13.6 |

### Conversion rates (own-nationality hotel arrivals per 100 extra own-country passengers)
Two independent measurements combined by precision (`bridge/rates`): *bridge* = the hotel model's out-of-sample error vs the country's P2P surprise (200 re-estimates on resampled weeks for its error); *weekday* = the nationality's within-week check-in shape vs the weekdays its flights land (week-block bootstrap for its error). low / high = an 80% range, widened where the two disagree (*methods agree* = False); *region median* = no own routes.

| nationality | region | source | bridge | weekday | low | central | high | methods agree |
|---|---|---|---:|---:|---:|---:|---:|---|
| CHINA | East Asia & Pacific | measured (bridge + weekday) | 90.3 | 62.1 | 48.8 | 68.1 | 87.4 | True |
| UNITED KINGDOM | Western Europe | measured (bridge + weekday) | 60.4 | 53.8 | 47.5 | 57.3 | 67.1 | True |
| UNITED STATES OF AMERICA | Americas | measured (bridge + weekday) | 53.0 | 45.4 | 33.6 | 47.5 | 61.4 | True |
| KUWAIT | Gulf | measured (bridge + weekday) | 41.0 | 47.5 | 41.3 | 45.3 | 49.2 | True |
| RUSSIAN FEDERATION | Russia & CIS | measured (bridge + weekday) | 37.0 | 55.8 | 32.6 | 44.3 | 56.0 | True |
| GERMANY | Western Europe | measured (bridge + weekday) | 50.0 | 38.5 | 36.2 | 43.5 | 50.8 | True |
| BELGIUM | Western Europe | measured (bridge + weekday) | 30.0 | 39.0 | 29.6 | 36.4 | 43.2 | True |
| IRELAND | Western Europe | measured (bridge + weekday) | 36.3 | 33.6 | 27.5 | 34.6 | 41.8 | True |
| ISRAEL | Middle East & Africa | measured (bridge + weekday) | 33.3 | 31.2 | 28.2 | 32.0 | 35.9 | True |
| MEXICO | Americas | region median |  |  | 19.6 | 31.5 | 43.3 |  |
| BRAZIL | Americas | region median |  |  | 19.6 | 31.5 | 43.3 |  |
| NETHERLANDS | Western Europe | measured (bridge + weekday) | 32.9 | 25.4 | 21.9 | 30.4 | 38.8 | True |
| DENMARK | Western Europe | region median |  |  | 23.8 | 30.4 | 36.9 |  |
| SWEDEN | Western Europe | region median |  |  | 23.8 | 30.4 | 36.9 |  |
| NORWAY | Western Europe | region median |  |  | 23.8 | 30.4 | 36.9 |  |
| FINLAND | Western Europe | region median |  |  | 23.8 | 30.4 | 36.9 |  |
| ITALY | Western Europe | measured (bridge + weekday) | 30.1 | 30.6 | 25.8 | 30.4 | 34.9 | True |
| SOUTH KOREA | East Asia & Pacific | measured (bridge + weekday) | 36.2 | 26.7 | 23.2 | 29.9 | 36.5 | True |
| SAUDI ARABIA | Gulf | measured (bridge + weekday) | 34.6 | 19.9 | 17.7 | 27.1 | 36.5 | True |
| AUSTRALIA | East Asia & Pacific | region median |  |  | 11.6 | 20.8 | 30.4 |  |
| FRANCE | Western Europe | measured (bridge + weekday) | 21.0 | 18.3 | 17.2 | 20.5 | 23.8 | True |
| CANADA | Americas | measured (bridge + weekday) | 19.0 | 10.5 | 5.6 | 15.4 | 25.2 | True |
| BAHRAIN | Gulf | measured (bridge + weekday) | 14.0 | 15.0 | 12.4 | 14.4 | 16.3 | True |
| SPAIN | Western Europe | measured (bridge + weekday) | 13.3 | 12.1 | 9.5 | 12.9 | 16.3 | True |
| PAKISTAN | South Asia | region median |  |  | 9.5 | 12.9 | 20.3 |  |
| ARMENIA | Russia & CIS | measured (bridge + weekday) | 14.8 | 10.6 | 9.9 | 12.6 | 15.3 | True |
| SWITZERLAND | Western Europe | measured (bridge + weekday) | 11.1 | 14.6 | 8.2 | 12.5 | 16.9 | True |
| JAPAN | East Asia & Pacific | measured (bridge + weekday) | 21.3 | 1.7 | 0.0 | 11.7 | 24.3 | False |
| QATAR | Gulf | measured (bridge + weekday) | 18.9 | 3.5 | 0.6 | 10.5 | 20.3 | False |
| POLAND | Eastern Europe & Turkey | measured (bridge + weekday) | 10.9 | 8.0 | 6.7 | 9.7 | 12.7 | True |
| CZECHIA | Eastern Europe & Turkey | region median |  |  | 6.2 | 8.6 | 11.0 |  |
| ROMANIA | Eastern Europe & Turkey | region median |  |  | 6.2 | 8.6 | 11.0 |  |
| AUSTRIA | Western Europe | measured (bridge + weekday) | 8.5 | 7.4 | 5.8 | 8.1 | 10.3 | True |
| OMAN | Gulf | measured (bridge + weekday) | 0.0 | 17.4 | 0.0 | 7.9 | 19.0 | False |
| TURKEY | Eastern Europe & Turkey | measured (bridge + weekday) | 7.2 | 8.1 | 5.6 | 7.5 | 9.4 | True |
| KAZAKHSTAN | Russia & CIS | measured (bridge + weekday) | 10.9 | 2.3 | 1.3 | 6.9 | 12.4 | True |
| AZERBAIJAN | Russia & CIS | measured (bridge + weekday) | 4.9 | 4.6 | 2.6 | 4.7 | 6.8 | True |
| UZBEKISTAN | Russia & CIS | measured (bridge + weekday) | 6.0 | 1.9 | 1.8 | 4.3 | 6.9 | True |
| LEBANON | Middle East & Africa | measured (bridge + weekday) | 3.1 | 2.9 | 1.3 | 3.0 | 4.6 | True |
| SOUTH AFRICA | Middle East & Africa | region median |  |  | 1.6 | 3.0 | 4.3 |  |
| MOROCCO | Middle East & Africa | region median |  |  | 1.6 | 3.0 | 4.3 |  |
| JORDAN | Middle East & Africa | measured (bridge + weekday) | 3.4 | 2.1 | 1.9 | 2.9 | 4.0 | True |
| INDIA | South Asia | measured (bridge + weekday) | 1.3 | 1.7 | 0.0 | 1.4 | 3.3 | True |
| EGYPT | Middle East & Africa | measured (bridge + weekday) | 1.8 | -2.3 | 0.0 | 0.0 | 2.6 | False |
| PHILIPPINES | East Asia & Pacific | measured (bridge + weekday) | 3.1 | -10.9 | 0.0 | 0.0 | 8.9 | False |

### Seasonal multipliers of the rate (`bridge/season`)
The weekday barcode by season, pooled over the regions where the rate measurably varies (Western Europe, Russia & CIS, Eastern Europe & Turkey, the Americas, Middle East & Africa); the Gulf, East Asia & Pacific and South Asia show no measurable variation and get 1. Normalised to a day-weighted mean of 1 over the year; 90% week-block bootstrap range.

| season | multiplier | low | high | weeks |
|---|---:|---:|---:|---:|
| Nov-Mar | 1.24 | 0.90 | 1.50 | 48.00 |
| Apr-May | 1.22 | 0.86 | 1.66 | 28.00 |
| Jun-Aug | 0.43 | 0.21 | 0.67 | 32.00 |
| Sep-Oct | 1.04 | 0.70 | 1.41 | 20.00 |

### Third check: real route launches / exits
107 events (49 launches, 51 exits, 23 countries), merged by country within 14 days: the own nationality's hotel arrivals 8 weeks after vs before (last year's seasonality removed) against the COUNTRY's net P2P change, each event weighted by the noise of its hotel series at ordinary dates. The rate table's prediction is pooled with the same weights. Placebo: every event date moved by +-26 weeks (flights and hotels move together at ordinary dates, so this is the co-movement floor, not zero).

|  | hotel arrivals per 100 passengers |
|---|---:|
| measured | 9.5 |
| measured, 5th percentile | 5.8 |
| measured, 95th percentile | 16.6 |
| measured, exits only | 12.3 |
| measured, launchs only | 5.2 |
| rate table, low | 7.6 |
| rate table, central | 10.5 |
| rate table, high | 13.9 |
| bridge alone | 10.5 |
| weekday alone | 10.5 |
| placebo, dates moved +26 weeks | 6.6 |
| placebo, dates moved -26 weeks | 5.4 |

## 5. Uncertainty bands
Every forecast the simulator shows carries an 80% band, from back-tests: the same forecast made at past dates (hotels: from each month start Jan 2024 - Jan 2025, `backtest/hotel`; flights: every week Jan - Sep 2025, `backtest/flight`) and compared with what happened. Band = forecast +/- X%, X = the miss |actual / forecast - 1| that 80% of past forecasts stayed within, for the same selection, period length and distance ahead (0-30, 31-91, 92+ days): *in 80% of past forecasts the miss was within +/- X%.* Checked on the real test period (Aug 2025 - Feb 2026): about 80% inside means the band is honest; much less means too narrow.

| forecast / period | periods | inside band % | band ± % |
|---|---:|---:|---:|
| hotel arrivals, all guests / week | 29.0 | 89.7 | 12.4 |
| hotel arrivals, all guests / month | 7.0 | 100.0 | 9.6 |
| hotel arrivals, international / week | 29.0 | 79.3 | 14.7 |
| hotel arrivals, international / month | 7.0 | 85.7 | 12.5 |
| hotel arrivals, domestic / week | 29.0 | 96.6 | 19.4 |
| hotel arrivals, domestic / month | 7.0 | 85.7 | 15.4 |
| hotel arrivals, Western Europe / week | 29.0 | 93.1 | 25.4 |
| hotel arrivals, Western Europe / month | 7.0 | 100.0 | 21.5 |
| hotel arrivals, South Asia / week | 29.0 | 93.1 | 43.4 |
| hotel arrivals, South Asia / month | 7.0 | 100.0 | 41.8 |
| flight P2P, all routes / week | 29.0 | 79.3 | 6.7 |
| flight P2P, all routes / month | 7.0 | 85.7 | 5.6 |
| flight P2P, Western Europe / week | 29.0 | 86.2 | 16.6 |
| flight P2P, Western Europe / month | 7.0 | 85.7 | 9.0 |
| flight P2P, South Asia / week | 29.0 | 58.6 | 7.1 |
| flight P2P, South Asia / month | 7.0 | 42.9 | 5.8 |

Hotel guests have no actuals in the test period; their bands come from the same back-test (`guests` columns).
Scenario results carry the conversion-rate range instead (section 4).

## 6. Simulator guest engine
Scenario guests use the departure model's baseline rates held fixed (fast, linear); check against re-running the model:

| change | guest nights, model re-run | guest nights, fixed rates | difference % |
|---|---:|---:|---:|
| United Kingdom +100 arrivals/day | 95,919.6 | 98,228.9 | 2.4 |
| Saudi Arabia -300 arrivals/day | -160,557.9 | -159,947.1 | -0.4 |
| China +400 arrivals/day | 179,171.5 | 182,778.9 | 2.0 |
| India +50 arrivals/day | 32,068.2 | 34,344.1 | 7.1 |

## Not covered
* Scenario ranges cover the conversion rate only (not flight-forecast error); see the simulator notebook.
