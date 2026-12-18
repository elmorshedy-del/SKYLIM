# Price changes

How to change a price or a discount, then a record of every deliberate change to how the site prices a journey:
what changed, why, what it did to real prices, and how to undo it, newest first.

## How to change a price or a discount

Every price the site shows or charges is worked out by one function from the numbers in `data.PRICING` (data.py):
the reservation form's quote, the Pricing page and its fares map, the landing pages' "from" prices and the prices
written into their text and questions, `pricing.md`, and the rates given to search engines. No price is typed in
anywhere else. So a change is one edit in data.py, then a deploy: the deploy rebuilds every page (`build.py`).

| To change | Edit, in `data.PRICING` | For example |
|---|---|---|
| The minimum fare, for prices and Stars alike | `"tariff"` → `"minimum_cents"` | `15000` is $150 |
| The premium for New York outside the city and Connecticut | `"tariff"` → `"suburb_premium"` → `"factor"` | `1.25` is +25%, `1.0` none |
| Point-to-point prices | `"tariff"` → `"nj"` or `"ny_ct"`: base, per mile, airport amounts | the comments beside them say what each does |
| The hourly rate | `"hourly_cents"`, `"hourly_min_hours"` | `15000` is $150 an hour |
| The introductory discount | `"introductory"`: `"percent_off"`, `"ends_local"`, `"label"`, `"active"` | `"active": False` ends it at once |
| Keep every price near the owner's calculator | `"calculator"` → `"band"` (the calculator's own numbers beside it) | `(0.80, 1.00)`: never more than 20% under the calculator, never above it; `None` switches the band off |
| Whether the formula gives today's price or the regular one | `"introductory"` → `"formula_gives"` | `"today"`: clients pay the formula's price while the offer runs, the regular price is above it; `"regular"`: the offer is taken off the formula's price |
| Which journeys are priced and booked online | `data.OPERATIONS["authority"]` (not in PRICING): one switch per licence | `"nj_intrastate": False` puts every trip within New Jersey, Newark from New Jersey included, back on request |

**Discounts.**
- The introductory offer takes `percent_off` off every regular price, rounded down to $5, until `ends_local` (New
  York time). While it runs, quotes charge it and every page shows today's price with the regular one struck
  through, explaining the offer once. After `ends_local` the pages show the regular price again by themselves, even
  before the next deploy, and quotes stop taking it off.
- Since December 17, 2026 (`"formula_gives": "today"`) the formula gives the price clients pay while the offer runs;
  the regular price is that price ÷ (1 − `percent_off`), rounded up to $5 (East Hampton → JFK, within the
  calculator's band: $480 today, regular $535). Once the offer ends, clients pay the regular price: New York City's rule for an introductory price
  (6 RCNY 5-95, noted in data.py) asks that the regular price then be charged for at least 30 days.
- Stars and the referral discount are the owner's to set in `/admin` → Celeste Stars, not in data.py; they take
  effect at once, with no deploy. Offers never add up: a friend's discount gives only what it adds beyond the
  introductory offer. While "Stars may take a fare below the minimum fare" is off, Stars stop at the same minimum
  fare as prices.

**After a change.** Push it to a branch and have the test agent check it (docs/TEST-AGENT.md) before it goes live.
Some tests hold today's prices on purpose, so that no price changes unnoticed: the test agent's report names any
that fail, and they are updated in the same change. Pictures and emails that show prices are approved again through
the test request's `Approve:` line.

**Where the code is** (for a developer):
- `app/domain/rates.py`: the formula (`journey`, `market_cents`), the band around the owner's calculator
  (`calculator_cents`, `in_band`), `minimum_cents`, `current_offer`, `introductory`, `regular_cents` (the regular
  price from the formula's).
- `app/domain/pricing.py`: the price a client sees, `journey_fare`, `hourly_fare`, and a reservation's quote,
  `decide_quote`, on the same rules: `licensed` (a licence switched on in `data.OPERATIONS["authority"]` covers the
  route), `quoted_personally` (too long to price instantly), `with_offer` (the regular price and the introductory
  offer), `hours_fare` (a ride by the hour: its hours times the hourly rate, regular and today's).
- `marketing/prices.py`: the only place the built pages get a price or the offer from; it adds the moment the pages
  are built and the offer's wording.
- `tests/test_one_price.py` keeps it that way: a page shows what a quote charges, a town's fare on the map is the
  quote from that town, one minimum serves prices and Stars, a route no licence covers is on request everywhere, a
  price or a discount changed in data.PRICING reaches every page, and no page works a price out on its own.

---

## December 18, 2026: every price within 80–100% of the owner's calculator (not live)

Branch `claude/calculator-band`, from the live branch's `7c0495c` (the code the site runs, with the owner's new
reservations inbox, and the notes). **Not live**: it waits for the owner's word. Prices stay estimates and payments
stay off (`PRICING["approved"]` is False).

### Why

The owner's County Midpoint calculator (December 2026) is the midpoint of a known limousine company's published SUV
and Escalade prices (NYC Lux), fitted on 39 trips from Manhattan to every county the site serves (3.4% mean error):
$160 + $2.90 a passenger road mile for the first 25 miles + $4.80 a mile after, rounded to the nearest $5. Against
it the formula (close to Uber's Premier SUV, with the owner's markups) was uneven: New Jersey to JFK and the Jersey
Shore sat above the market (Summit → JFK 15% over, Red Bank → JFK 39% over), while Long Island, Westchester, the
Hudson Valley, Connecticut and North Jersey into Manhattan sat 20–30% under it (Huntington → JFK 30% under). The
owner judges prices "per our calculator" and agreed to keep every price between 20% under it and level with it
(December 16–18, 2026).

### What changed

- `data.PRICING["calculator"]`: the calculator's numbers and `"band": (0.80, 1.00)`. A journey's price, the
  formula's (what clients pay while the introductory offer runs), is raised to 80% of the calculator where it falls
  below and lowered to the calculator where it rises above, on the journey's passenger road miles
  (`rates.calculator_cents`, `rates.in_band`). Inside the band the formula decides, as before. The tolls are inside
  the price the band compares, and the $150 minimum still applies after it. The regular price is still today's
  ÷ 0.9, rounded up to $5, so the struck-through price can sit up to 11% above the calculator.
- One place: `rates.market_cents` applies the band, so every page, the fares map, quotes, ride changes and Stars
  follow. By the hour is not a journey and doesn't change ($150 an hour, regular $170).
- Pricing version `2026-12-18-calculator-band`. Pages rebuilt; `pricing-proposal.md` regenerated with a rule for the
  band. Its "how close to Uber" line now reads 28% away on average (22% before): the band moves prices toward the
  limousine market and away from Uber, on purpose.
- Tests: the tests that work a price out from the formula keep it within the band (`tests/test_pricing_benchmark.py`,
  `tests/test_maps.py`); two new ones: `test_the_calculator_gives_the_owners_own_targets` (the owner's audit: Bergen
  16.3 miles $205, Cape May 160.3 miles $880, …) and `test_every_price_stays_within_the_band_around_the_owners_calculator`.
  The closeness-to-Uber test measures with the band off, as it already did with the other markups
  (`tools/tested_trips.py` follows the band).

### What clients see

On the fares map, 84 of 126 fares change: 63 go up, 21 go down. Of the site's 1,035 journeys between counties,
boroughs and airports, 585 change: 417 go up, 168 go down.

| Journey | Before (live) | Now | Calculator |
|---|---|---|---|
| Manhattan → JFK | $150 (regular $170) | $170 (regular $190) | $210 |
| Manhattan → Newark | $150 (regular $170) | $170 (regular $190) | $210 |
| Manhattan → LaGuardia | $150 (regular $170) | $155 (regular $175) | $190 |
| Bergen → JFK | $245 (regular $275) | $245 (regular $275) | $250 |
| Essex → LaGuardia | $275 (regular $310) | $235 (regular $265) | $235 |
| Manhattan → Philadelphia | $535 (regular $595) | $535 (regular $595) | $585 |
| Summit → JFK | $345 (regular $385) | $300 (regular $335) | $300 |
| Morristown → JFK | $385 (regular $430) | $340 (regular $380) | $340 |
| Princeton → JFK | $415 (regular $465) | $405 (regular $450) | $405 |
| Red Bank → JFK | $555 (regular $620) | $400 (regular $445) | $400 |
| Toms River → JFK | $695 (regular $775) | $520 (regular $580) | $520 |
| Atlantic City → JFK | $985 (regular $1,095) | $740 (regular $825) | $740 |
| Ridgewood → Manhattan | $165 (regular $185) | $185 (regular $210) | $230 |
| Montclair → Newark | $150 (regular $170) | $160 (regular $180) | $200 |
| Summit → Newark | $150 (regular $170) | $160 (regular $180) | $200 |
| White Plains → JFK | $215 (regular $240) | $225 (regular $250) | $280 |
| Great Neck → JFK | $150 (regular $170) | $170 (regular $190) | $210 |
| Huntington → JFK | $185 (regular $210) | $215 (regular $240) | $265 |
| East Hampton → JFK | $455 (regular $510) | $480 (regular $535) | $600 |
| Greenwich → JFK | $220 (regular $245) | $225 (regular $250) | $280 |
| Stamford → JFK | $230 (regular $260) | $240 (regular $270) | $300 |
| Norwalk → Manhattan | $250 (regular $280) | $275 (regular $310) | $340 |

### How to undo it

| To undo | Do this |
|---|---|
| Everything | Revert this branch's commit ("Keep every price within…"). |
| Only the band | In `data.py`, set `"band": None` in `PRICING["calculator"]`: prices are the formula's again. Or move an edge: `(0.85, 1.00)` lifts the floor to 85% of the calculator. |

---

## December 17, 2026: clients pay the formula's price, the regular price above it (live)

Branch `claude/higher-regular-price`, from the live commit `a909e78` (Newark priced from every state). **Live** since
6:00 am New York time on December 17, 2026 (11:00 UTC), at the owner's word: Render deploy `dep-dchs1bqvcj2c73d2gi90`,
commit `d5f6885` on the live branch `claude/focused-ride-wdxju1`. `tools/live_check.py`, run from that commit against
the live site, passed 14 of 14. The owner's own change of the reservations inbox (`cb1cd39`, Render deploy
`dep-dci6958m7kps738d8vcg`, 5:39 pm New York time) went live on top of it. Prices stay estimates and payments stay
off (`PRICING["approved"]` is False).

### Why

The owner looked at the fares map: East Hampton → JFK showed $405, with the regular price $455 struck through. The
owner wants the formula's price to be the price clients pay, shown as the discounted price, and a higher price
shown as the original: "the original price the discounted price and the higher price the original". So the formula
now gives today's price, and the regular price is above it: $455 today, regular $510.

### What changed

- `data.PRICING["introductory"]["formula_gives"]: "today"`. The regular price is the formula's price ÷ 0.9 (the
  offer's 10%), rounded up to $5: the least regular price the 10% off brings back down to the formula's price, so the
  discount is never less than the 10% the page states. `rates.regular_cents` works it out; `pricing.with_offer`
  gives both prices, so every page, the map, the quotes and the ride changes follow. Pricing version
  `2026-12-17-formula-is-today`.
- **By the hour** follows the same rule: $150 an hour today, regular $170. A ride by the hour costs its hours times
  the hourly rate, regular and today's alike (`pricing.hours_fare`): 4 hours $600, regular $680.
- **After January 31, 2027**, when the offer ends, clients pay the regular price, about 11% above today's, unless
  the owner extends the offer (`"ends_local"`). That is what makes the struck-through price true: New York City's
  rule for an introductory price (6 RCNY 5-95) asks that the regular price then be charged for at least 30 days.
- **Copy** ("from" prices in the pages' text and questions), `pricing.md` and the rates given to search engines
  quote the regular price, as before, so they stay true once the offer ends: Morris County → Newark now reads "from
  $195".
- `pricing-proposal.md` (the owner's plan, `tools/rate_model.py --write`) rebuilt: the regular price beside today's,
  and the journeys the Newark licences opened.
- Tests: the regular price is `rates.regular_cents` of the formula's wherever a test worked it out from the formula
  (`tests/test_booking.py`, `test_api.py`, `test_one_price.py`, `test_pricing_benchmark.py`, `e2e/fares.py`); a new
  test, `tests/test_one_price.py::test_clients_pay_the_formulas_price_and_the_regular_price_is_above_it`. A change
  to a ride is still never dearer than reserving it new, which now costs the formula's price, so the two agree
  (`tests/test_ride_changes.py`).

### What clients see

| Journey | Before (`a909e78`) | Now (`d5f6885`) |
|---|---|---|
| Manhattan → JFK | $135 (regular $150) | $150 (regular $170) |
| Manhattan → Newark | $135 (regular $150) | $150 (regular $170) |
| Bergen → JFK | $220 (regular $245) | $245 (regular $275) |
| Morris → Newark | $155 (regular $175) | $175 (regular $195) |
| Westchester → JFK | $180 (regular $200) | $200 (regular $225) |
| Nassau → JFK | $140 (regular $160) | $160 (regular $180) |
| Fairfield County → JFK | $205 (regular $230) | $230 (regular $260) |
| Mercer → JFK | $380 (regular $425) | $425 (regular $475) |
| Ocean → JFK | $625 (regular $695) | $695 (regular $775) |
| East Hampton → JFK (the map) | $405 (regular $455) | $455 (regular $510) |
| By the hour | $135 (regular $150) | $150 (regular $170) |

Today's prices are the formula's prices, about 11% above what the site charged before; the regular prices are about
11% above its regular prices before.

### How to undo it

| To undo | Do this |
|---|---|
| Everything, at once | In Render (service `meridian-chauffeur-skylim-3wd4`, Events), roll back to deploy `dep-dchrokqjnfac73btp9v0` (commit `a909e78`: Newark priced, the formula's price the regular one). It also takes away what went live after it, such as the reservations inbox (`cb1cd39`), and the live branch still holds this change: do the next row as well, and deploy. |
| Everything, for good | On the live branch, `git revert d5f6885` ("Clients pay the formula's price…"), then push and deploy. |
| Only the rule | In `data.py`, set `"formula_gives": "regular"` in `PRICING["introductory"]`: the formula gives the regular price again and the offer takes 10% off it. |

---

## December 17, 2026: Newark priced from every state (live)

Branch `claude/newark-prices`, from the live commit `0bb6b17`. The owner confirmed holding both licences below on
December 17, 2026, so it went onto the live branch `claude/focused-ride-wdxju1`: **live** since 5:41 am New York time
(10:41 UTC), Render deploy `dep-dchrokqjnfac73btp9v0`, commit `a909e78`. The next deploy (above) carries it; that
deploy's live check passed 14 of 14, the fares map's Newark prices among them. Prices stay estimates and payments
stay off (`PRICING["approved"]` is False).

### Why

The owner saw that the Pricing page's fares map gave no price to Newark from any state: every town showed "On
request". The prices were never the problem: the formula prices those journeys like any other. Two licence switches
in `data.OPERATIONS["authority"]` kept them off the site:

- **New Jersey → Newark** (e.g. Summit → Newark) is a trip within New Jersey: class `nj_intrastate`, which needs a New
  Jersey municipal limousine licence. It was off, marked "not held".
- **New York's suburbs and Connecticut → Newark** (e.g. Stamford → Newark) cross a state line without touching New
  York City: class `interstate`, which needs FMCSA interstate authority (a USDOT number with MC operating authority).
  It was off.

New York City → Newark was always priced: the TLC licence covers it. The owner confirmed holding both licences on
December 17, 2026.

### What changed

- `data.py`: `nj_intrastate` and `interstate` switched on, with notes on what each needs; the launch checklist's
  wording in `app/config.py` names both.
- **What else this opens** (the licences cover trips, not airports): every trip within New Jersey (e.g. Morristown →
  Princeton, Essex → Teterboro) and every trip that crosses a state line without New York City (e.g. Bergen →
  Westchester, Philadelphia → Newark) is now priced and booked online too, at the same formula's price. Trips within
  New York outside the city, or within Connecticut (`other_intrastate`), stay on request.
- **The fares map** prices Newark from all 42 towns, and New Jersey's map now opens on Newark (it always meant to: it
  opened on JFK only because Newark had no prices). Cape May → JFK stays "On request": it is long enough to be priced
  by hand.
- **The map on phones** (`static/fare-map.js`): a destination beyond the view waits at the map's edge (Newark, in
  Connecticut's view on a phone); its name now keeps clear of the other destinations' names, where "EWR" sat on
  "Midtown". A quieter destination name that a mark covers waits for a hover (New York's view with Midtown chosen hid
  the end of "Newark" under Midtown's mark; that one was on the live site too).
- **Copy that said New Jersey → Newark is "arranged personally"** now says it is priced: the New Jersey page (its
  description, opening line, points, "Car Service Across New Jersey" and the question "Do you serve all of New
  Jersey?", now with Morris County → Newark's price) and the Newark page (the question about Brooklyn and Queens, now
  with Morris and Mercer County's prices). The prices in them come from the price function, like every other.
- **Tests** no longer rely on Newark being off. The tests that a route no licence covers is on request everywhere
  switch the New Jersey licence off themselves: `licences` in `tests/conftest.py` (`tests/test_one_price.py`,
  `tests/test_booking.py`, `tests/test_slots.py`), and `stage.licences` for the browser story "a journey we arrange
  personally" (`e2e/test_admin.py`), which is otherwise unchanged. The explorer (`e2e/test_explore.py`) now books
  Essex → Newark online and keeps Westchester → Westchester Airport as the trip it must be told no to.

### Newark prices

The fare from each town's centre, as the map shows it. Against the owner's calculator ($160 + $2.90 a mile for the
first 25 road miles, then $4.80 a mile): New Jersey sits 9–25% under it, except the Jersey Shore (8–17% over: the
formula's shore factor); New York from 2% over to 18% under; Connecticut 14–22% under. The 20%-under-to-level
band proposed on December 16 (not built yet) would lift Summit, Montclair and Morristown to $160–$185 and bring Red
Bank and Toms River down to $315 and $435.

**From New Jersey**

| Town | Regular | Today (10% off) | Owner's calculator | Regular vs calculator |
|---|---|---|---|---|
| Montclair | $150 | $135 | $200 | -25% |
| Summit | $150 | $135 | $200 | -25% |
| Morristown | $175 | $155 | $230 | -24% |
| New Brunswick | $190 | $170 | $240 | -21% |
| Ridgewood | $195 | $175 | $240 | -19% |
| Bridgewater | $210 | $185 | $260 | -19% |
| Princeton | $255 | $225 | $320 | -20% |
| Flemington | $300 | $270 | $335 | -10% |
| Newton | $315 | $280 | $345 | -9% |
| Trenton | $320 | $285 | $370 | -14% |
| Red Bank | $360 | $320 | $315 | +14% |
| Cherry Hill | $420 | $375 | $505 | -17% |
| Toms River | $510 | $455 | $435 | +17% |
| Atlantic City | $715 | $640 | $660 | +8% |
| Cape May | $925 | $830 | $850 | +9% |

**From New York**

| Town | Regular | Today (10% off) | Owner's calculator | Regular vs calculator |
|---|---|---|---|---|
| White Plains | $260 | $230 | $305 | -15% |
| Great Neck | $265 | $235 | $265 | +0% |
| Port Washington | $270 | $240 | $275 | -2% |
| New City | $290 | $260 | $310 | -6% |
| Garden City | $290 | $260 | $285 | +2% |
| Huntington | $320 | $285 | $355 | -10% |
| Mount Kisco | $325 | $290 | $360 | -10% |
| Middletown | $370 | $330 | $420 | -12% |
| Brewster | $375 | $335 | $440 | -15% |
| Newburgh | $380 | $340 | $440 | -14% |
| Stony Brook | $380 | $340 | $435 | -13% |
| Poughkeepsie | $430 | $385 | $515 | -17% |
| Kingston | $505 | $450 | $600 | -16% |
| Southampton | $540 | $485 | $645 | -16% |
| East Hampton | $585 | $525 | $710 | -18% |
| Montauk | $640 | $575 | $785 | -18% |

**From Connecticut**

| Town | Regular | Today (10% off) | Owner's calculator | Regular vs calculator |
|---|---|---|---|---|
| Greenwich | $285 | $255 | $330 | -14% |
| Stamford | $295 | $265 | $355 | -17% |
| Darien | $300 | $270 | $375 | -20% |
| Norwalk | $310 | $275 | $400 | -22% |
| Westport | $325 | $290 | $415 | -22% |
| Bridgeport | $380 | $340 | $465 | -18% |
| Danbury | $400 | $360 | $465 | -14% |
| New Haven | $465 | $415 | $555 | -16% |
| Waterbury | $495 | $445 | $590 | -16% |
| Litchfield | $515 | $460 | $620 | -17% |
| Hartford | $595 | $535 | $725 | -18% |

### How to undo it

| To undo | Do this |
|---|---|
| Everything, at once | In Render, roll back to deploy `dep-dchg7fhksfps73a34n5g` (commit `ec57cf4`; `0bb6b17` after it only added notes). That also takes away what came later: the change above and the reservations inbox (`cb1cd39`). The live branch still holds both, so revert them there too, newest first, or the next deploy brings them back. |
| Everything | Revert this branch's commit ("Price Newark from every state…"): the switches, the copy, the tests and the map script go back together. |
| Only the licences | In `data.py`, set `"nj_intrastate"` and/or `"interstate"` back to False. Then return the copy that names a New Jersey → Newark price (`{morris>ewr}`, `{mercer>ewr}` in `landing_pages.py`) to its words before this change, or `tests/test_seo.py::test_every_advertised_journey_can_be_sold_online` fails, as it should: a page would be promising a price the site no longer gives. |

---

## December 16, 2026, evening: live

The two changes below went live together at 4:36 pm New York time (21:36 UTC): Render deploy
`dep-dchg7fhksfps73a34n5g`, commit `ec57cf4` on the live branch `claude/focused-ride-wdxju1`. The live branch's own
work from that day (#7–#27: the home page, the payment marks, the centred headings) was merged in first, so none of
it was lost. Before this, the site ran commit `7b5340d`: pricing version `2026-12-08-one-formula`, with the cost floor.
Prices are still marked as estimates and payments are still off (`PRICING["approved"]` is False): no client pays
these prices until the owner approves them.

### What clients see on the Pricing page

Today's price, then the regular price shown struck through while the introductory 10% runs. Where the old page shows
one figure, the old cost floor left no room for the offer.

| Journey | Before (`7b5340d`) | Now (`ec57cf4`) |
|---|---|---|
| Manhattan → JFK | $230 | $135, regular $150 |
| Manhattan → Newark | $205, regular $210 | $135, regular $150 |
| Teterboro → Manhattan | $220 | $135, regular $150 |
| Manhattan → LaGuardia | $170, regular $190 | $135, regular $150 |
| Bergen → JFK | $290 | $220, regular $245 |
| Newark → Manhattan | $245 | $135, regular $150 |
| Hudson → Manhattan | $175, regular $195 | $135, regular $150 |
| Brooklyn → Newark | $235 | $135, regular $150 |
| Essex → LaGuardia | $260 | $245, regular $275 |
| Manhattan → Philadelphia | $560, regular $565 | $480, regular $535 |
| By the hour | $135, regular $150 | unchanged |

Seven of the ten sit at the $150 minimum: the formula, close to Uber's Premier SUV, prices them below it.

### How to undo it

| To undo | Do this |
|---|---|
| Everything, at once | In Render (service `meridian-chauffeur-skylim-3wd4`, Events), roll back to deploy `dep-dchenbmq1p3s73ahvik0` (commit `7b5340d`). The live branch still holds the new code, so do the next row as well, or the next deploy brings it back. |
| Everything, for good | On the live branch: `git restore --source=7b5340d --staged --worktree . && git commit -m "Put the site back as it was at 7b5340d"`, then push and deploy. Every file goes back to `7b5340d`, so anything merged after it goes too: read `git log 7b5340d..HEAD` first. |
| One part | The tables in the two entries below (the +25%, the $150 minimum, the map, the one price function). |

`python3 tools/live_check.py` checks the live site afterwards: its price checks expect what the checkout it runs from
computes, so run it from the commit that is deployed.

---

## December 16, 2026, later that day: one price function for every page, one minimum fare

Branch `claude/fare-map-polish`, on top of `claude/suburb-premium-fare-map`. **No price changed**: every page was
rebuilt and every price on it came out the same (the fares map's data is identical, town by town).

### Why

The owner asked for the prices, discounts included, to sit in one place, so they can be changed everywhere, the map
included. The numbers already did (data.PRICING), but the rules deciding which price a page shows had been copied
into five places, and the copies had drifted apart:

- The landing pages, `pricing.md` and the Pricing page's journey list priced any journey, even one no licence
  switched on covers, which the reservation form and the map offer only on request. No page names such a journey
  today, so nothing showed wrong, but the next one would have.
- Stars kept to a second, older minimum fare: $125 (`PRICING["min_fare_cents"]`), while prices kept to $150. The
  owner's Stars page said "The minimum fare is $125."
- The fares map read the offer through a made-up $1,000 price and wrote its own sentence about it, so the Pricing
  page explained the offer twice (a site rule, checked by `tests/test_seo.py`, says once).

### What changed

- `app/domain/pricing.py`: `journey_fare` and `hourly_fare` give the price a client sees (a `Fare`: the regular price,
  today's price and the offer). The reservation quote, `decide_quote`, uses the same rules, now written once:
  `licensed`, `quoted_personally`, `with_offer`.
- `app/domain/rates.py`: `minimum_cents`, the one minimum fare, and `current_offer`, the one place the offer is read.
- `marketing/prices.py` (new): the only place the pages get a price from (`journey`, `hourly`, `offer`, `money`,
  `offer_sentence`). `marketing/seo.py`, `sections.py` and `fare_map.py` use it; their own copies of the rules are gone.
- One minimum fare: `PRICING["min_fare_cents"]` is removed. Whenever the owner switches off "Stars may take a fare
  below the minimum fare" (`/admin` → Celeste Stars), Stars now stop at `rates.minimum_cents`, $150, where they
  stopped at $125. That setting is on by default (data.STARS), so riders see no change unless the owner has switched
  it off. The owner's Stars page now says "The minimum fare is $150."
- The fares map no longer repeats the offer sentence: the Pricing page states it once, at the top.
- Ride changes (`app/services/ride_changes.py`) and the owner's tools (`tools/rate_model.py`,
  `tools/tested_trips.py`) use the shared rules too.
- `tests/test_one_price.py` (new) holds it together; data.py's pricing section points here.

### How to undo it

Revert the commit "One price function for every page; one minimum fare" (`git revert <its id>`): the copies come
back, and so does Stars' $125 minimum. Nothing else depends on it.

---

## December 16, 2026: +25% outside the city in New York and Connecticut, a $150 minimum, and the fares map

Branch `claude/suburb-premium-fare-map`, three commits on top of `c6fadf2`:

| Commit | What it holds |
|---|---|
| `af03c48` | The pricing change: the +25% and the $150 minimum (data.py, app/domain/rates.py, tools, tests) |
| `2729ca2` | The fares-by-town map on the Pricing page, and every page rebuilt with the new prices |
| this one | These notes and the test request |

Nothing here is live. The live site changes only when this branch is merged and deployed. (It went live that
evening: see "December 16, 2026, evening: live" above.)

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
