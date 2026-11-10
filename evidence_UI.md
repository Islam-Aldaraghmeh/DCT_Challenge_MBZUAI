# Evidence tab: the conversion chain

The Evidence button shows one thing: how the scenario's number was built, step by step, monthly, for each changed
route. Nothing else. The Report button goes away.

## The call

`POST /api/chain` with the same body as `/api/scenario` (the UI already builds it: `toRequest(state)`).
About 2 to 4 seconds; call it when the tab opens, not on every run. Types and the client call are given at the end.

```
ChainResponse
  forecast_date, normal, low, high          the scenario's total and its 80% range (header)
  legend                                    {source word: what it means}, print it once
  routes[]                                  one per changed route, in the scenario's order
    route, label, country, nationality      label = "Kuwait (edited)" / "Lima (new route)"
    months[]                                "2025-09", ... only the months the change touches
    steps[]                                 in chain order, see below
      key, title, unit
      source                                "planner" | "modelled" | "measured" | "assumed"
      months[]                              {month, value, low?, high?, note?}
      uncertainty                           one sentence
      drivers[]                             {name, text, effect, points, effect_text}; up to 3, only on the two model steps;
                                            effect = staying passengers a month (the unit of the passengers step), points = the rate
      drivers_note                          on the two model steps when no driver is big enough: "inputs much as a year earlier"
```

The steps, in order (keys): `seats` → `seats_filled` → `stay_share` → `fill` → `passengers` → `conversion` →
`season` → `guests`, plus `others` when the planner switched other nationalities on. A new route has the same
steps; its `fill` step is titled "cold-start correction".

`low` / `high` (an 80% range) are present on the modelled steps (`passengers`, `guests`) and on `conversion` when
the rate is measured or borrowed (not when the planner typed it).

## How to draw it

One route at a time (arrows or tabs to switch routes). Header: the route's label and the scenario total with its
range.

Then the chain as a vertical list of step cards, in order, connected by an arrow. Each card:

1. **Title** and the **source chip** (planner / modelled / measured / assumed), coloured with the existing
   `.provenance` classes. The chip is the most important element on the card: it answers "where did this come from".
2. **The monthly values**: one small bar per month (`months[].value`), the month label under it, the number above it.
   Where `low` / `high` are present, draw the 80% range as a thin line through the bar, as the main chart does. Use
   `note` as a small caption when present (flying days, next-day share).
3. **Uncertainty**: the `uncertainty` sentence as is, in grey. Do not rewrite it; the wording is exact.
4. **Drivers** (only `seats_filled` and `stay_share`): up to three lines, each `effect_text` in bold followed by
   `text`. They are already in words ("the route's last four weeks before the forecast: 84% filled and 60% staying,
   against 88% and 48% a year earlier"). Never show feature names or raw inputs. A small signed bar for `effect`
   next to each line is enough.

Units: `seats_filled`, `stay_share`, `fill`, `conversion`, `season` are fractions or multipliers (2 decimals or a
percent); `seats`, `passengers`, `guests`, `others` are counts (round, thousands separator).

Monthly only: there is no daily or weekly view on this tab.

## What to remove

- The Report button and `ReportOverlay`.
- The old Evidence content (market stepper with six steps). `/api/evidence` still answers for now; do not call it.
- Keep `?overlay=evidence` working: it should open this tab after a `?demo` run.

## Things to know

- `source` is per step and per route: the same step can be "modelled" for one route and "planner" for another
  (the planner set the rate), or "assumed" for a new country (borrowed conversion rate).
- On a new route the model has no past to compare with, so `drivers` is empty and the uncertainty sentence says why.
- The `conversion` value is the measured rate in use (the weekday barcode); its range is the pooled range of the two
  measurement methods applied around it, and the sentence quotes the pooled rate, which differs by a few hundredths.
  That is expected. For a borrowed rate the range is about a factor of two either way.
- The `guests` step's source follows the conversion step: "modelled" with a measured rate, "assumed" with a
  borrowed one, "planner" with a typed one.
- A country absent from the UN resident mix (e.g. Peru) gets 0 other-nationality guests even when switched on.

## The two snippets to add (kept out of the UI folder to avoid merge conflicts)

`src/api/types.ts`:

```ts
export type ChainSource = "planner" | "modelled" | "measured" | "assumed";
export interface ChainMonth { month: string; value: number; low?: number | null; high?: number | null; note?: string | null }
export interface ChainDriver { name: string; text: string; effect: number; points: number; effect_text: string }
export interface ChainStep { key: string; title: string; unit: string; source: ChainSource; months: ChainMonth[]; uncertainty: string; drivers: ChainDriver[]; drivers_note?: string | null }
export interface RouteChain { route: string; label: string; country: string; nationality: string | null; months: string[]; steps: ChainStep[] }
export interface ChainResponse { forecast_date: string; normal: number; low: number; high: number; routes: RouteChain[]; legend: Record<ChainSource, string>; seconds: number }
```

`src/api/client.ts`, inside `api`:

```ts
chain: (request: ScenarioRequest) => post<ChainResponse>("/api/chain", request),
```

Also new on the backend since the last UI commit: `GET /api/countries?all=true` returns every country of the world
table with a `has_flights` flag (the new-route picker can use it to offer the 12 hotel markets that have no flights,
and any new country).
