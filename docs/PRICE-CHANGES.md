# Price changes

A record of every deliberate change to how the site prices a journey: what changed, why, what it did to real
prices, and how to undo it. Newest first.

---

## December 16, 2026: +25% outside the city in New York and Connecticut, a $150 minimum, and the fares map

Branch `claude/suburb-premium-fare-map`, three commits on top of `c6fadf2`:

| Commit | What it holds |
|---|---|
| `af03c48` | The pricing change: the +25% and the $150 minimum (data.py, app/domain/rates.py, tools, tests) |
| `2729ca2` | The fares-by-town map on the Pricing page, and every page rebuilt with the new prices |
| this one | These notes and the test request |

Nothing here is live. The live site changes only when this branch is merged and deployed.

### Why

Our prices follow Uber Premier SUV: the Sunday (calm) price plus the region's average rush uplift, so each area
sat about 13–15% above Uber's calm price. That gave New Jersey a healthy price per mile (Uber itself charges
about $7.40 a mile to JFK there), but Long Island (about $6), Westchester (about $5.30) and Connecticut (about $4)
came out cheap for a premium Escalade service from some of the wealthiest towns in the country.

The owner compared this with the "NYC Lux midpoint" formula built from the mid-range of known limousine
companies ($160 + $2.90 a mile for the first 25 miles, $4.80 a mile after). Against it, our prices were:

| Area | Our price vs. the limousine formula, before | After |
|---|---|---|
| New Jersey | 24% under | unchanged (24% under) |
| Westchester and the Hudson Valley | 54% under | about 23–33% under |
| Long Island | 66% under | about 23–33% under |
| Connecticut | 65% under | about 23–33% under |

The owner chose +25% for New York outside the five boroughs and for Connecticut, New Jersey unchanged, which
keeps every area in the same band below the limousine companies. The owner also chose a $150 minimum for any
journey.

### What changed in the pricing

```
price = tariff × area level × suburb premium + the journey's tolls, never below the minimum
```

- **Suburb premium** (`data.PRICING["tariff"]["suburb_premium"]`, `{"factor": 1.25, "states": ["NY", "CT"]}`):
  the price is multiplied by 1.25 when the journey is priced on the New York/Connecticut tariff and either end is
  a place in New York or Connecticut that is not an airport and not in New York City. So:
  - Greenwich → JFK, White Plains → LaGuardia, Huntington → Manhattan: +25%.
  - Manhattan → JFK, Brooklyn → LaGuardia, JFK → Manhattan: unchanged (both ends in the city or at an airport).
  - Anything from New Jersey or Pennsylvania: unchanged.
  - Tolls are added after the multiplier, so they are never marked up.
  - Code: `rates.suburb_premium()`, used by `rates.market_cents()`.
- **Minimum** (`data.PRICING["tariff"]["minimum_cents"]`, now `15000`): no journey is sold for less than $150.
  Before, there was no minimum to speak of.

### What it did to real prices (regular price, before the introductory 10% off)

Measured on the 287 journeys we have Uber readings for (`benchmarks/tested_trips.json`):

| Group | Journeys | Changed | Average change |
|---|---|---|---|
| New Jersey | 155 | 21 (the minimum only) | +9% on those 21 |
| New York | 100 | all | +25% |
| Connecticut | 32 | all | +23% |

39 journeys were raised to the $150 minimum. Some examples:

| Journey | Before | After |
|---|---|---|
| Greenwich → JFK | $175 | $215 |
| Stamford → JFK | $185 | $230 |
| Westport → JFK | $210 | $260 |
| White Plains → JFK | $165 | $205 |
| Scarsdale → JFK | $150 | $185 |
| Huntington → JFK | $150 | $190 |
| Garden City → JFK | $110 | $150 (minimum) |
| Great Neck → JFK | $110 | $150 (minimum) |
| Short Hills → JFK | $345 | $345 (unchanged) |
| Princeton → JFK | $435 | $435 (unchanged) |

**The minimum also raises short trips in the city and in New Jersey.** This is the part to look at twice:

| Journey | Before | After |
|---|---|---|
| Manhattan → JFK | $120 | $150 |
| Manhattan → LaGuardia | $100 | $150 |
| Brooklyn → JFK | $100 | $150 |
| Manhattan → Newark, Newark → Manhattan | $145 | $150 |
| Teterboro → Manhattan | $145 | $150 |
| Hudson County → Manhattan | $110 | $150 |
| Nassau County → JFK | $130 | $160 |
| Westchester → JFK | $160 | $200 |
| Hoboken → Newark | $120 | $150 |
| Hoboken → Penn Station | $85 | $150 |
| Maplewood → Newark | $100 | $150 |
| North Elizabeth → Newark | $60 | $150 |
| Hoboken → Exchange Place, Jersey City | $45 | $150 |
| Morristown hotel → Morristown Medical Center | $45 | $150 |

Short hops of a few miles now cost $150. That is the price of the car turning out at all, as the owner decided,
but those journeys will look expensive next to Uber. The airport pages' "from" prices and FAQ answers moved with
them (for example "Manhattan to JFK, from $150").

### The fares map

The Pricing page has a new section, "From Your Town, All-In", right after the opening:

- Pick New Jersey, New York or Connecticut, then Newark, JFK or Midtown. Every major town (15 in New Jersey, 15 in
  New York, 12 in Connecticut) shows its fare, with the regular price struck through while the introductory
  offer runs. A list beside the map shows the same fares.
- Tapping a town opens a card with its fare and a "Reserve this ride" button that opens the reservation form with
  the town and the destination already filled in.
- **On a phone** the map runs edge to edge and is never taller than the screen leaves room for (all of New Jersey,
  down to Cape May, fits between the choices and the Reserve bar, even on an iPhone SE). Smaller towns are left off
  the map there but stay in the list under it. Tapping a town raises its fare card from the bottom of the screen,
  within reach of the thumb, with the town highlighted; tapping outside, the cross or Escape closes it.
- **The fares are not typed in.** `marketing/fare_map.py` asks the site's own pricing for each town's fare when the
  pages are built, so the map always matches what the reservation form charges. Run `build.py` after any price
  change and the map follows.
- Each town is priced from its catalogue area's centre (the same areas the reservation form offers). Hartford and
  Storrs book as Litchfield County's area and Old Saybrook and Mystic as New Haven County's, because those are
  the nearest areas the catalogue has. The exact address the rider types sets the final price.
- **"On request"**: a journey the licence settings do not cover yet, or one too long for an instant price, shows
  "On request" with an "Ask us about it" button that opens the contact form. With today's settings
  (`data.OPERATIONS["authority"]`: New York City pickups and journeys into the city are sold; New Jersey trips
  within the state and trips between states are not), this means:
  - **Newark from every state shows "On request"**, so the map opens on JFK.
  - Cape May → JFK shows "On request" (too long for an instant price).
  - When the licence settings change, the map shows those prices on the next build; nothing in the map changes.
- Files: `marketing/fare_map.py` (towns, frames, prices, the section's markup), `marketing/fare_map_geo.json`
  (state and county outlines from us-atlas, public domain, made once by `tools/make_fare_map_geo.py`),
  `static/fare-map.css` and `static/fare-map.js` (styles and behaviour, all scoped under `.pm`). In
  `static/site.js` the journey links now use one shared click handler so the map's buttons open the reservation
  form too. `marketing/landing.py` places the section.

### How to undo it

Each part can be undone on its own. After any of these, run `python3 build.py` so the pages follow, then commit.

| To undo | Do this |
|---|---|
| The +25% only | In `data.py`, set `"suburb_premium": {"factor": 1.0, ...}` |
| The $150 minimum only | In `data.py`, set `"minimum_cents"` back to its earlier value (`git show c6fadf2:data.py`) |
| The map only | In `marketing/landing.py`, `_pricing`, delete the `{fare_map.section(...)}` line |
| Everything | Don't merge this branch, or after merging run `git revert 2729ca2 af03c48` (and this commit) |

The tests check both rules (`tests/test_pricing_benchmark.py`:
`test_suburb_premium_lifts_new_york_outside_the_city_and_connecticut_only` and
`test_no_journey_costs_less_than_the_minimum`). If you set the factor to 1.0 or the minimum to 0, change or
remove those two tests in the same commit.
