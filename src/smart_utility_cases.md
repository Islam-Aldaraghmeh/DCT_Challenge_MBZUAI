# Smart utility cases

**Principle: compare, rank, bound. Don't just predict.**
A planner decides between options. Errors that hit every option alike cancel in a comparison, a level bias does not change an order, and a coarse level averages noise away. Each case below is built to stand on what the system does well, not on its weakest number (one nationality on one day, about 25% error).

| # | The planner's question | What we answer | Why it holds up despite model error | How we prove it |
|---|---|---|---|---|
| 1 | Which markets give the most hotel guests per seat added? | A **ranked list** of markets by hotel arrivals per extra seat, by season | Ranks survive level bias. Conversion spreads are huge (UK 0.55, Germany 0.43, India 0.02 arrivals per P2P passenger), so the order is clear even with wide ranges | Rank correlation of predicted vs actual effect on the 107 real route events |
| 2 | Route A or route B? | **Which wins, and by how much**, with the chance A beats B | Same baseline, same hotel model: shared errors cancel; only the difference is uncertain | Pairs of real launches: did the one we rank higher bring more own-nationality guests? |
| 3 | Will demand be up or down? | **Direction** per region and month, only where the change is beyond ±3% | Monthly totals carry 4-7% error (all arrivals 3.9%, international 6.6%), against 20-30% per nationality and day | Direction hit rate on the hotel back-tests, vs "same as last year × trend" |
| 4 | When should a route start? | **Best season** for the same route | The conversion rate itself moves by season (Jun-Aug 0.43 of the yearly average, Nov-Mar 1.24): a seasonal effect, not a forecast | Season multipliers' bootstrap ranges; launch events grouped by season |
| 5 | Will this change even show? | **"No measurable impact expected"** when the effect is below the market's normal noise | Honest by construction: compares the predicted effect with the measured noise | Launch events whose effect we flagged as invisible stayed within noise |
| 6 | How long until we know it worked? | **Days of data needed** to be 90% sure of the effect's direction | Uses the real data as it arrives; no forecast needed | On the route events: the day each effect's direction became 90% certain |
| 7 | What do we lose if a route stops? | **Downside risk** per market, with the passengers the city's other routes absorb | Exits are measured more sharply than launches (12.3 vs 5.2 arrivals per 100 P2P) | Real exits: predicted vs measured loss |
| 8 | Where is our forecast weakest? | A **confidence map**: which region × month cells to trust | Turns the errors themselves into guidance | Coverage of the 80% ranges: about 80% of outcomes must fall inside |

when adding or removing a route ( or doing any scenario really ) show the events or routes most similar in behaviour to the one you want to do to give the planner some reference routes to analyze, which will be an out of the box idea to help planners outside of pure ML

## What the evidence already says
- Totals hold up well: all hotel arrivals by month 3.9% error with nothing known about flights, all routes' P2P by month about 3%. Single cells are noisy, so report regions, months and ranks.
- A new route rarely hurts its city's other routes: on 40 launches the incumbents stayed on forecast (bias −0.4%). The 10% substitution rule made it worse.
- New routes are over-forecast by about 8% in their first 90 days. Say so, or correct for it.
- Weak links, stated not hidden: the "other nationalities" rate is an assumption (0-22 per 100), and 12 markets with no direct flight use their region's median.

## Order of work
Scorecard first (cases 3, 1, 8) on the existing back-tests. Then time to confidence and detectability (6, 5) on the route events. Then comparisons and timing (2, 4, 7), which need the scenario engine.
