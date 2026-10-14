# Model report
Generated 2026-10-13 19:20 by `python build_models.py`. Every number below comes from the cached models and evaluations in `Models/`; rebuild with `--rebuild <artifact>`.

**Metric**, unless stated: WMAPE % (weighted mean absolute percentage error) = 100 x sum |forecast - actual| / sum actual - the total miss as a share of the total actual; each miss counts in proportion to its volume. Lower is better. *Total* = summed over all routes / nationalities before scoring; *nationality x day* = scored per cell; *macro WMAPE* = WMAPE per nationality, then averaged. Bias %: + = over-forecast. Mix error % = share of guests put on the wrong nationality.

## Headline numbers

| model | result |
|---|---|
| Flight P2P (flight/p2p_test) | all-routes weekly total 3.6% (same as last year 5.2%), monthly 3.5%, route x day 17.4%, bias -3.5% - one forecast from 1 Oct 2025 |
| Hotel guests from known arrivals (hotel/departure) | 10.9% per nationality (benchmark 14.1%, team's best 11.61%); Aug 2024 - Mar 2025: total guests 3.1%, bias +0.7% |
| Hotel forecast with nothing known (hotel/full_*) | all guests' arrivals: monthly total 4.8%, daily total 9.1%; international monthly 10.0% - test period |
| Flight -> hotel bridge (bridge/model) | international monthly total 9.9% -> 8.5% with actual flights, 9.5% with forecast flights - test period |
| Route changes (simulator rates) | measured on 45 real launches / exits: -3.2 per 100 passengers (90%: -25.5 to +12.8); simulator 9.4 (6.1 - 12.8) |
| 80% uncertainty bands | on the test period the actual landed inside the band in 79% of hotel-arrival periods and 73% of flight periods (weeks and months; 80% expected) |
| One network-wide rate | 13.6 hotel arrivals per 100 extra passengers; held-out error 766 vs own-country 749 vs none 799 |

## Data

* Flights: 01 Jan 2023 - 28 Feb 2026, 250 routes, 33 countries, daily
* Hotels, train: 01 Jan 2022 - 31 Jul 2025, 45 nationalities + DOMESTIC
* Hotels, test: 01 Aug 2025 - 28 Feb 2026 (arrivals and same-day guests; no guests)

## Inventory

| artifact | description | on disk | size MB | built |
|---|---|---|---:|---|
| data/flight_grid | daily grid of every route (country \| city \| airline), flight_data.xlsx | True | 25.1 | 2026-10-11T22:29:41 |
| data/hotel_train | daily hotel grid per nationality + DOMESTIC, to 31 Jul 2025 (train files) | True | 3.6 | 2026-10-11T22:29:42 |
| data/hotel_test | hotel test period: arrivals and same-day guests (no guests), Aug 2025 - Feb 2026 | True | 0.3 | 2026-10-11T22:29:42 |
| hotel/departure | departure-rate model (3 seeds): guests from known arrivals - the test submission | True | 6.1 | 2026-10-11T22:30:04 |
| hotel/full_international | hotel forecast with nothing known (arrivals, same-day, departure rate), 45 nationalities | True | 3.6 | 2026-10-12T22:58:16 |
| hotel/full_domestic | hotel forecast with nothing known (arrivals, same-day, departure rate), DOMESTIC | True | 3.4 | 2026-10-12T22:58:26 |
| flight/p2p_test | flight P2P model, regular routes, trained to 30 Sep 2025 - the flight test deliverable | True | 2.8 | 2026-10-11T23:00:39 |
| flight/p2p_simulator | flight P2P model, all routes, trained to the hotel data's end (31 Jul 2025) - the simulator's | True | 2.8 | 2026-10-11T23:01:47 |
| bridge/table | out-of-sample hotel errors vs own-country P2P surprise, 5 refits (Mar 2024 - Jul 2025) | True | 5.5 | 2026-10-13T01:38:01 |
| bridge/model | bridge coefficients: extra own-nationality hotel arrivals per extra own-country P2P passenger | True | 0.0 | 2026-10-12T23:17:42 |
| bridge/draws | bridge coefficients re-estimated 200 times on resampled weeks (conversion ranges) | True | 0.1 | 2026-10-13T01:38:05 |
| simulator/baseline_arrivals | hotel arrivals and same-day guests forecast for the simulation period (no flights) | True | 0.3 | 2026-10-12T22:58:26 |
| backtest/hotel | hotel forecasts from each month start Jan 2024 - Jan 2025 (models refitted twice) vs what happened: arrivals, guests, and guests from known arrivals | True | 8.7 | 2026-10-13T19:19:01 |
| backtest/flight | flight model trained to 31 Dec 2024, a forecast every Monday Jan - Sep 2025, vs what flew | True | 33.4 | 2026-10-13T19:12:23 |
| eval/flight_validation | backtest/flight scored: a forecast every Monday Jan - Sep 2025 | True | 0.0 | 2026-10-13T19:04:38 |
| eval/flight_test | flight/p2p_test: one forecast made 1 Oct 2025 for every scheduled flight to 28 Feb 2026 | True | 0.8 | 2026-10-13T19:04:39 |
| eval/hotel_departure | departure-rate model vs the team's benchmark, refitted for 4 validation windows | True | 0.0 | 2026-10-13T19:06:57 |
| eval/hotel_full | hotel forecast with nothing known vs the actual arrivals in the test files (Aug 2025 - Feb 2026) | True | 0.6 | 2026-10-13T19:06:57 |
| eval/bridge_test | hotel forecast alone vs + bridge with forecast P2P vs + bridge with actual P2P, test period | True | 0.0 | 2026-10-13T19:07:47 |
| eval/bridge_folds | total daily hotel error: no correction vs own-country bridge vs one network-wide rate, leave-one-refit-out | True | 0.0 | 2026-10-13T19:07:47 |
| eval/route_events | real route launches / exits: measured hotel response vs the simulator's conversion rates | True | 0.0 | 2026-10-13T19:07:47 |
| eval/guest_engine | simulator guests: fixed departure rates vs re-running the departure model, 4 test changes | True | 0.0 | 2026-10-13T19:08:41 |
| eval/uncertainty | 80% bands from the back-tests, checked on the real test period: how often the actual fell inside | True | 0.0 | 2026-10-13T19:20:35 |

## 1. Flight P2P model - `flight/p2p_test`
P2P passengers per route and day = seats x load factor x P2P share; gradient-boosted trees, each predicting the change from the route's last 28 days. Regular routes only (102 routes). Trained to 30 Sep 2025; horizon 220 days. The simulator uses `flight/p2p_simulator`: the same model on all routes, trained to the hotel data's end.

### Validation: trained to 31 Dec 2024, a forecast every Monday to 30 Sep 2025 (39 forecasts, 116 routes)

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

The test period has no actual guests, so the submission itself cannot be scored here.

## 3. Hotel forecast with nothing known - `hotel/full_international`, `hotel/full_domestic`
Arrivals, same-day guests and departure rate for every future day directly (213 days), anchored on the same weekday recently and last year. The simulator's baseline (`simulator/baseline_arrivals`). Scored on arrivals in the test files (one forecast from 1 Aug 2025).

| arrivals | nationality x day | total x day | total x week | total x month | bias % |
|---|---:|---:|---:|---:|---:|
| international | 32.0 | 13.3 | 11.8 | 10.0 | -5.3 |
| domestic | 12.8 | 12.8 | 8.9 | 6.9 | 5.6 |
| all guests | 23.5 | 9.1 | 6.7 | 4.8 | -0.5 |

| month (all guests) | actual | forecast | forecast vs actual % |
|---|---:|---:|---:|
| 2025-08-01 | 486,509 | 467,481 | -4 |
| 2025-09-01 | 395,754 | 391,536 | -1 |
| 2025-10-01 | 438,064 | 441,403 | 1 |
| 2025-11-01 | 401,185 | 421,302 | 5 |
| 2025-12-01 | 475,509 | 472,039 | -1 |
| 2026-01-01 | 462,145 | 504,137 | 9 |
| 2026-02-01 | 406,233 | 352,276 | -13 |

## 4. Flight -> hotel bridge - `bridge/model`
Per nationality: extra hotel arrivals per extra own-country P2P passenger above normal (same day + day before), fitted on the hotel model's out-of-sample errors at 5 refits (2024-03-31 - 2025-03-31).

### Real test period (Aug 2025 - Feb 2026), international arrivals
*forecast P2P*: the flight model's passengers, known in advance; *actual P2P*: the passengers that flew (the ceiling).

| level | hotel only | + bridge (forecast P2P) | + bridge (actual P2P) | gain from bridge, forecast P2P | gain from bridge, actual P2P |
|---|---:|---:|---:|---:|---:|
| total per day | 13.33 | 13.52 | 12.65 | -0.19 | 0.68 |
| nationality x day | 32.05 | 31.91 | 30.60 | 0.14 | 1.44 |
| total per week | 11.78 | 11.47 | 10.74 | 0.32 | 1.04 |
| nationality x week | 25.85 | 25.48 | 24.31 | 0.37 | 1.54 |
| total per month | 9.95 | 9.46 | 8.51 | 0.49 | 1.45 |
| nationality x month | 21.48 | 20.42 | 19.44 | 1.07 | 2.04 |
| bias (whole period) | -5.34 | -4.13 | -3.69 |  |  |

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

### Conversion rates (hotel arrivals per 100 extra own-country passengers)
central = bridge estimate; low / high = 10th / 90th percentile of 200 re-estimates on resampled weeks; *region median* = no own routes in the history.

| nationality | region | source | low | central | high |
|---|---|---|---:|---:|---:|
| CHINA | East Asia & Pacific | estimated | 21.5 | 90.3 | 100.0 |
| UNITED KINGDOM | Western Europe | estimated | 47.8 | 60.4 | 74.0 |
| UNITED STATES OF AMERICA | Americas | estimated | 26.0 | 53.0 | 82.7 |
| GERMANY | Western Europe | estimated | 41.9 | 50.0 | 56.8 |
| KUWAIT | Gulf | estimated | 34.2 | 41.0 | 47.1 |
| RUSSIAN FEDERATION | Russia & CIS | estimated | 25.7 | 37.0 | 49.4 |
| IRELAND | Western Europe | estimated | 26.5 | 36.3 | 49.0 |
| SOUTH KOREA | East Asia & Pacific | estimated | 23.8 | 36.2 | 47.5 |
| MEXICO | Americas | region median | 17.1 | 36.0 | 58.2 |
| BRAZIL | Americas | region median | 17.1 | 36.0 | 58.2 |
| SAUDI ARABIA | Gulf | estimated | 24.7 | 34.6 | 44.3 |
| ISRAEL | Middle East & Africa | estimated | 26.4 | 33.3 | 39.0 |
| NETHERLANDS | Western Europe | estimated | 24.0 | 32.9 | 44.0 |
| ITALY | Western Europe | estimated | 23.5 | 30.1 | 36.7 |
| DENMARK | Western Europe | region median | 20.6 | 30.1 | 39.9 |
| SWEDEN | Western Europe | region median | 20.6 | 30.1 | 39.9 |
| NORWAY | Western Europe | region median | 20.6 | 30.1 | 39.9 |
| FINLAND | Western Europe | region median | 20.6 | 30.1 | 39.9 |
| BELGIUM | Western Europe | estimated | 17.6 | 30.0 | 43.0 |
| AUSTRALIA | East Asia & Pacific | region median | 18.6 | 28.8 | 37.4 |
| JAPAN | East Asia & Pacific | estimated | 15.7 | 21.3 | 27.4 |
| FRANCE | Western Europe | estimated | 17.2 | 21.0 | 24.6 |
| CANADA | Americas | estimated | 8.3 | 19.0 | 33.6 |
| QATAR | Gulf | estimated | 12.6 | 18.9 | 26.4 |
| PAKISTAN | South Asia | region median | 12.0 | 18.9 | 24.6 |
| ARMENIA | Russia & CIS | estimated | 12.0 | 14.8 | 18.7 |
| BAHRAIN | Gulf | estimated | 11.5 | 14.0 | 16.5 |
| SPAIN | Western Europe | estimated | 9.1 | 13.3 | 17.2 |
| SWITZERLAND | Western Europe | estimated | 6.7 | 11.1 | 17.3 |
| KAZAKHSTAN | Russia & CIS | estimated | 6.6 | 10.9 | 14.8 |
| POLAND | Eastern Europe & Turkey | estimated | 7.6 | 10.9 | 15.5 |
| ROMANIA | Eastern Europe & Turkey | region median | 6.6 | 9.1 | 12.6 |
| CZECHIA | Eastern Europe & Turkey | region median | 6.6 | 9.1 | 12.6 |
| AUSTRIA | Western Europe | estimated | 5.2 | 8.5 | 11.6 |
| TURKEY | Eastern Europe & Turkey | estimated | 5.6 | 7.2 | 9.6 |
| UZBEKISTAN | Russia & CIS | estimated | 4.0 | 6.0 | 8.4 |
| AZERBAIJAN | Russia & CIS | estimated | 2.3 | 4.9 | 9.2 |
| JORDAN | Middle East & Africa | estimated | 2.3 | 3.4 | 4.8 |
| MOROCCO | Middle East & Africa | region median | 1.6 | 3.2 | 5.5 |
| SOUTH AFRICA | Middle East & Africa | region median | 1.6 | 3.2 | 5.5 |
| PHILIPPINES | East Asia & Pacific | estimated | 0.0 | 3.1 | 7.9 |
| LEBANON | Middle East & Africa | estimated | 0.6 | 3.1 | 6.2 |
| EGYPT | Middle East & Africa | estimated | 0.9 | 1.8 | 3.0 |
| INDIA | South Asia | estimated | 0.0 | 1.3 | 3.9 |
| OMAN | Gulf | estimated | 0.0 | 0.0 | 3.5 |

### Real route launches / exits
45 events (32 launches, 13 exits, 17 countries): change in the nationality's hotel arrivals, 8 weeks after vs before, last year's seasonality removed.

|  | hotel arrivals per 100 route passengers |
|---|---:|
| measured | -3.2 |
| measured, 5th percentile | -25.5 |
| measured, 95th percentile | 12.8 |
| simulator, low | 6.1 |
| simulator, central | 9.4 |
| simulator, high | 12.8 |

## 5. Uncertainty bands
Every forecast the simulator shows carries an 80% band, from back-tests: the same forecast made at past dates (hotels: from each month start Jan 2024 - Jan 2025, `backtest/hotel`; flights: every Monday Jan - Sep 2025, `backtest/flight`) and compared with what happened. Band = forecast +/- X%, X = the miss |actual / forecast - 1| that 80% of past forecasts stayed within, for the same selection, period length and distance ahead (0-30, 31-91, 92+ days): *in 80% of past forecasts the miss was within +/- X%.* Checked on the real test period (Aug 2025 - Feb 2026): about 80% inside means the band is honest; much less means too narrow.

| forecast / period | periods | inside band % | band ± % |
|---|---:|---:|---:|
| hotel arrivals, all guests / week | 29.0 | 89.7 | 13.5 |
| hotel arrivals, all guests / month | 7.0 | 85.7 | 11.3 |
| hotel arrivals, international / week | 29.0 | 72.4 | 15.5 |
| hotel arrivals, international / month | 7.0 | 85.7 | 13.3 |
| hotel arrivals, domestic / week | 29.0 | 82.8 | 20.7 |
| hotel arrivals, domestic / month | 7.0 | 85.7 | 18.2 |
| hotel arrivals, Western Europe / week | 29.0 | 65.5 | 20.3 |
| hotel arrivals, Western Europe / month | 7.0 | 28.6 | 16.0 |
| hotel arrivals, South Asia / week | 29.0 | 93.1 | 43.6 |
| hotel arrivals, South Asia / month | 7.0 | 100.0 | 42.7 |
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
| United Kingdom +100 arrivals/day | 95,342.0 | 98,499.2 | 3.3 |
| Saudi Arabia -300 arrivals/day | -161,344.5 | -159,670.6 | -1.0 |
| China +400 arrivals/day | 183,392.8 | 181,434.7 | -1.1 |
| India +50 arrivals/day | 35,462.7 | 34,606.2 | -2.4 |

## Not covered
* Scenario ranges cover the conversion rate only (not flight-forecast error); see the simulator notebook.
