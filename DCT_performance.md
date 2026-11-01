> **Superseded on 1 Nov 2026.** The numbers and claims below describe the state on 13 Oct 2026. Several were corrected or replaced by the revision of 1 Nov 2026 (honest single-origin hotel evaluation, baselines for every model, combined conversion rates, measured seasonality and substitution). Use `SOLUTION.md` and `Outputs/model_report.md` instead.

# Model Performance Report

Oct 13, 2026 · @Islam

Every model in the flight-to-hotel simulator, scored out of sample with WMAPE. All numbers come from `python build_models.py` (Outputs/model\_report.md).

## WMAPE: how every model is scored

WMAPE (weighted mean absolute percentage error) is the total absolute miss as a share of the total actual. Lower is better; 10% means the forecast is off by a tenth of the real volume.

```latex
\mathrm{WMAPE} = 100 \times \frac{\sum_i \lvert \hat{y}_i - y_i \rvert}{\sum_i y_i}
```

Here y is the actual value and ŷ the forecast, summed over every cell scored (route-days, nationality-days, weeks). Unlike plain MAPE, a small series cannot dominate: each miss counts in proportion to its volume, and days with zero actual do not break the score.

| Variant | How it is computed | Used for |
| --- | --- | --- |
| WMAPE at a level, e.g. *route × day* | each route-day is one cell | detail accuracy |
| WMAPE of a total, e.g. *all routes × week* | sum all routes per week first, then score the weeks | planning totals |
| Macro WMAPE | WMAPE per nationality, then the average across nationalities | hotel guests (the team's protocol) |
| Bias % | 100 × (Σ forecast − Σ actual) / Σ actual; + means over-forecast | systematic over / under |
| Mix error % | half the sum of gaps between forecast and actual nationality shares | guests put on the wrong nationality |

All scores are out of sample: each model is trained only on data before the period it is scored on.

## Scorecard

Every model beats its simple baseline on held-out data; the headline WMAPE for each is below.

| Model | Predicts | Scored on | Headline WMAPE | Baseline WMAPE |
| --- | --- | --- | --- | --- |
| Flight P2P (`flight/p2p_test`) | passengers ending their trip in Abu Dhabi, per route and day | one forecast from 1 Oct 2025 to 28 Feb 2026 | 3.6% all-routes weekly total; 17.4% route × day | 5.2%; 19.7% (same as last year) |
| Hotel guests from known arrivals (`hotel/departure`) | guests in house per nationality and day | Dec 2024 – Apr 2025, a forecast every day | 10.9% macro WMAPE | 14.1% (benchmark); 11.6% (team's best) |
| Hotel forecast with nothing known (`hotel/full_*`) | arrivals, same-day guests, departures | Aug 2025 – Feb 2026 test files | 4.8% monthly total arrivals | none |
| Flight → hotel bridge (`bridge/model`) | extra hotel arrivals from flight surprises | Aug 2025 – Feb 2026, international arrivals | 8.5% monthly total, with actual flights | 9.9% (hotel model alone) |

The hotel test files carry arrivals but no guests, so the guest models are scored on validation windows before the test period.

## Flight P2P model

On the test, the all-routes weekly total is within 3.6% WMAPE, against 5.2% for "same as last year". The model predicts seats × load factor × P2P share per route and day with gradient-boosted trees.

**Validation:** trained to 31 Dec 2024, then a forecast every Monday to 30 Sep 2025 (39 forecasts, 116 routes). **Test:** trained to 30 Sep 2025, one forecast on 1 Oct 2025 for every scheduled flight to 28 Feb 2026 (102 regular routes).

| Level (WMAPE %) | Validation: model | Validation: same as last year | Test: model | Test: same as last year |
| --- | --- | --- | --- | --- |
| route × day | 21.5 | 24.3 | 17.4 | 19.7 |
| route × week | 17.4 | 19.5 | 13.3 | 14.9 |
| route × month | 15.1 | 16.6 | 11.3 | 12.1 |
| country × month | 9.3 | 10.8 | 8.1 | 8.9 |
| all routes × day | 5.7 | 8.1 | 4.7 | 6.4 |
| all routes × week | 4.6 | 5.7 | 3.6 | 5.2 |
| all routes × month | 3.8 | 4.7 | 3.5 | 4.4 |

- **Bias:** −2.4% in validation, −3.5% on the test. The model runs slightly low, almost entirely through the P2P share.
- **Distance:** route × day WMAPE rises only from 16.7% at 0–29 days ahead to 18.0% at 210–239 days.
- **80% band:** in validation, the weekly total landed between −4.7% and +8.2% of the forecast in 80% of weeks. On the test, 95% of 20 full weeks fell inside that band.
- **Where the error is:** Etihad (home hub) carries 41% of passengers but 62% of the error (26.3% daily WMAPE), because many of its passengers connect onward. Low-cost carriers: 10.1%.

## Hotel guests from known arrivals

The departure-rate model scores 10.9% macro WMAPE on the team protocol, ahead of the benchmark (14.1%) and the team's best model (11.6%). It rolls guests forward day by day (guests carried over − departures + arrivals), with the departure rate from gradient-boosted trees (3 seeds averaged). It is the hotel test submission and the simulator's guest engine.

Each window refits the model on data before it and forecasts every day of the window.

| Window | Macro WMAPE: model | Macro WMAPE: benchmark | Total guests WMAPE | Mix error % | Bias % |
| --- | --- | --- | --- | --- | --- |
| Team protocol, Dec 2024 – Apr 2025 | 10.86 | 14.12 | 2.82 | 3.44 | −0.58 |
| Hold-out, Jul – Nov 2024 | 10.95 | 14.52 | 3.54 | 3.22 | −0.22 |
| Hold-out, May – Jul 2025 | 10.89 | 14.10 | 1.81 | 2.18 | +0.56 |
| Dress rehearsal, Aug 2024 – Mar 2025 (the test's season and length) | 11.46 | 14.71 | 3.06 | 3.64 | +0.68 |

Total guests, mix and bias are the model's. On the team protocol by distance ahead: 9.35% at 1–7 days, 11.48% at 8–30, 11.81% at 31–90, 10.79% at 91–151. The team's other results on that protocol: CatBoost 12.35%, LSTM 12.26%, their average 11.61%.

## Hotel forecast with nothing known

Forecasting 7 months ahead from hotel history alone, total monthly arrivals land within 4.8% WMAPE of the actual test-file arrivals. Gradient-boosted models predict arrivals, same-day guests and the departure rate for every future day directly (213 days from 1 Aug 2025); this is the simulator's baseline.

| Arrivals (WMAPE %) | Nationality × day | Total × day | Total × week | Total × month | Bias % |
| --- | --- | --- | --- | --- | --- |
| International (45 nationalities) | 32.0 | 13.3 | 11.8 | 10.0 | −5.3 |
| Domestic | 12.8 | 12.8 | 8.9 | 6.9 | +5.6 |
| All guests | 23.5 | 9.1 | 6.7 | 4.8 | −0.5 |

International and domestic misses partly cancel in the all-guests total. The largest monthly misses are January 2026 (+9%) and February 2026 (−13%).

## Flight → hotel bridge

Observed flights cut the monthly WMAPE of international arrivals from 9.9% to 8.5%. Forecast flights cut it only to 9.5%, so the bridge works as a nowcast once flights are known, not as a forecast. Per nationality, the bridge learns how many extra hotel arrivals follow each extra passenger from its own country (same day + next day), fitted on the hotel model's out-of-sample errors at 5 refits (Mar 2024 – Jul 2025).

**Test period, Aug 2025 – Feb 2026** (international arrivals):

| Level (WMAPE %) | Hotel model alone | + bridge, forecast flights | + bridge, actual flights |
| --- | --- | --- | --- |
| total × day | 13.33 | 13.52 | 12.65 |
| total × week | 11.78 | 11.47 | 10.74 |
| total × month | 9.95 | 9.46 | 8.51 |
| nationality × day | 32.05 | 31.91 | 30.60 |
| nationality × month | 21.48 | 20.42 | 19.44 |
| bias % | −5.34 | −4.13 | −3.69 |

The flight model forecasts each country's passengers at 11.7% WMAPE per day (7.9% per month), against 28.7% for the "normal" level the bridge compares with. The gap comes from the hotel side, not from flight forecasts.

**Held-out folds:** each refit period is left out in turn and scored by the mean absolute error of the total daily hotel error. Lower is better.

| Correction | Mean absolute error (arrivals/day) |
| --- | --- |
| None | 798.7 |
| Own-country bridge, summed | 749.4 |
| One network-wide rate (13.6 arrivals per 100 passengers) | 766.1 |

**Real route launches and exits:** in 45 events (32 launches, 13 exits, 17 countries), the measured response was −3.2 hotel arrivals per 100 route passengers, with a 90% range of −25.5 to +12.8. The simulator's rates average 9.4 (low 6.1, high 12.8), inside that range.

## Uncertainty bands

Every forecast the simulator shows carries an 80% band. On the real test period, actuals landed inside it in 79% of hotel-arrival periods and 73% of flight periods.

**Method:** the same forecast was re-made at past dates and compared with what happened. Hotels were forecast from each month start, Jan 2024 – Jan 2025; flights every Monday, Jan – Sep 2025.

```latex
\text{band} = \hat{y} \times (1 \pm X), \quad X = \text{80th percentile of past } \left\lvert \tfrac{y}{\hat{y}} - 1 \right\rvert
```

X is measured for the same selection (all guests, a region, a nationality, a route), the same period (day, week, month) and a similar distance ahead (0–30, 31–91, 92+ days). In plain words: in 80% of past forecasts, the miss was within ±X%.

| Forecast | Period | Band (±%) | Test periods inside band |
| --- | --- | --- | --- |
| Hotel arrivals, all guests | week | 13.5 | 90% of 29 |
| Hotel arrivals, all guests | month | 11.3 | 86% of 7 |
| Hotel arrivals, international | week | 15.5 | 72% of 29 |
| Hotel arrivals, domestic | week | 20.7 | 83% of 29 |
| Hotel arrivals, Western Europe | month | 16.0 | 29% of 7 |
| Hotel arrivals, South Asia | week | 43.6 | 93% of 29 |
| Flight P2P, all routes | week | 6.7 | 79% of 29 |
| Flight P2P, all routes | month | 5.6 | 86% of 7 |
| Flight P2P, Western Europe | week | 16.6 | 86% of 29 |
| Flight P2P, South Asia | month | 5.8 | 43% of 7 |

About 80% inside means the band is honest. Two bands proved too narrow on the test period: Western Europe hotel arrivals (monthly) and South Asia flights (monthly). Hotel guest bands use the same back-test, but the test files carry no guests to check them against.

## Simulator guest engine, and limits

Scenarios hold the departure model's daily rates fixed instead of re-running it (instant instead of 24 s). That shortcut stays within 1–3% of a full re-run.

| Test change | Guest nights, full re-run | Guest nights, fixed rates | Difference |
| --- | --- | --- | --- |
| United Kingdom +100 arrivals/day | +95,342 | +98,499 | +3.3% |
| Saudi Arabia −300 arrivals/day | −161,345 | −159,671 | −1.0% |
| China +400 arrivals/day | +183,393 | +181,435 | −1.1% |
| India +50 arrivals/day | +35,463 | +34,606 | −2.4% |

**Not covered here:**

- **Flight-forecast error in scenario ranges.** Those ranges cover the conversion rate only.
- **Guests on the test period.** The test files carry arrivals but no guests, so neither the submission nor the guest bands can be checked on it.
