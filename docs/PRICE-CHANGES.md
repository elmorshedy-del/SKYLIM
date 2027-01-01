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
| The minimum fare for 3–6 guests, and the one Stars keep to; 1–2 guests pay 85% of it | `"tariff"` → `"minimum_cents"` | `15000` is $150, so $130 for 1–2 guests |
| Where our price sits between Uber's and Elite Rides NJ's, for a group of trips or for all of them | `"plans"` and `"plan"` ([PRICING.md](PRICING.md), section 4) | `"elsewhere": 0.5` is halfway; `"plan": "uber"` is Uber's price everywhere |
| Our copy of Uber's price | `"tariff"` → `"nj"` or `"ny_ct"`: base, per mile, airport amounts; better, add readings to `benchmarks/tested_trips.json` | the comments beside them say what each does |
| Elite's price | `"elite"` | `"per_mile_cents": 350` is $3.50 a mile |
| The price for 1–2 guests (the Solo & Couples Rate): who it is for and its name; its share of the 3–6 guest price | `"small_party"`; `"sedan_share"` | `None` switches it off everywhere: one price for every party |
| The hourly rate | `"hourly_cents"`, `"hourly_min_hours"` | `15000` is $150 an hour |
| The introductory discount | `"introductory"`: `"percent_off"`, `"ends_local"`, `"label"`, `"active"` | `"active": False` ends it at once |
| Whether the formula gives today's price or the regular one | `"introductory"` → `"formula_gives"` | `"today"`: clients pay the formula's price while the offer runs, the regular price is above it; `"regular"`: the offer is taken off the formula's price |
| Which journeys are priced and booked online | `data.OPERATIONS["authority"]` (not in PRICING): one switch per licence | `"nj_intrastate": False` puts every trip within New Jersey, Newark from New Jersey included, back on request |

**Discounts.**
- The introductory offer takes `percent_off` off every regular price, rounded down to $5, until `ends_local` (New
  York time). While it runs, quotes charge it and every page shows today's price with the regular one struck
  through, explaining the offer once. After `ends_local` the pages show the regular price again by themselves, even
  before the next deploy, and quotes stop taking it off.
- Since December 17, 2026 (`"formula_gives": "today"`) the formula gives the price clients pay while the offer runs;
  the regular price is that price ÷ (1 − `percent_off`), rounded up to $5 (East Hampton → JFK: $455 today, regular
  $510). Once the offer ends, clients pay the regular price: New York City's rule for an introductory price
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
- `app/domain/rates.py`: Uber's typical price (`uber_cents`), Elite's (`elite_cents`), the trip's group and its place
  between them (`plan_group`, `position`), our standard price (`market_cents`), a small party's (`small_party_cents`), both on a `journey`, `minimum_cents`, `current_offer`, `introductory`,
  `regular_cents` (the regular price from the formula's).
- `app/domain/pricing.py`: the price a client sees, `journey_fare`, `hourly_fare`, and a reservation's quote,
  `decide_quote`, on the same rules: `licensed` (a licence switched on in `data.OPERATIONS["authority"]` covers the
  route), `quoted_personally` (too long to price instantly), `with_offer` (the regular price and the introductory
  offer), `hours_fare` (a ride by the hour: its hours times the hourly rate, regular and today's).
- The Solo & Couples Rate is one fact: a fare at that rate always has the ride's standard fare beside it
  (`standard_cents`, on the quote and in `bookings`; empty on every other fare). `pricing.fits_small_party` says who
  travels at it; `pricing.small_party_note` turns the two fares into the words the booking card, the emails, the trip
  page and the dashboard show; `ride_changes.price` keeps a ride at the rate it was booked at.
- `marketing/prices.py`: the only place the built pages get a price or the offer from; it adds the moment the pages
  are built and the offer's wording.
- `tests/test_one_price.py` keeps it that way: a page shows what a quote charges, a town's fare on the map is the
  quote from that town, one minimum serves prices and Stars, a route no licence covers is on request everywhere, a
  price or a discount changed in data.PRICING reaches every page, and no page works a price out on its own.
- `tests/test_small_party.py` holds the Solo & Couples Rate, from the rule to a changed ride, and switched off.

---

## December 31, 2026, evening: 1–2 guests pay 15% less on the shortest trips too (not live yet)

- **What:** the $150 minimum now holds for 3–6 guests only; 1–2 guests pay 85% of it, $130. It used to be applied
  again after the 15% came off, so Summit–Newark was $150 for everyone. One line: `rates.small_party_cents`.
- **Prices that move**, 1–2 guests only: every trip whose 3–6 guest price is $150 to $170. At $150: $150 → $130
  (Summit, Montclair and Jersey City to Newark; Montclair and Jersey City to Midtown). At $165: $150 → $145 (Morristown–
  Newark, Ridgewood–Midtown, LaGuardia–Midtown).
- **Nothing else moves:** no 3–6 guest price, no trip by the hour, and Stars keep to the same $150 when told to.
- **Undo:** revert this commit, then deploy.

## December 31, 2026: prices between Uber's and Elite's, by group of trips (live)

- **What:** every price is a place between Uber Premier SUV's and Elite Rides NJ's, one number for each of four groups:
  trips with no Uber readings (New York City to or from the three airports, New Jersey to or from LaGuardia: Elite's
  price), the Jersey Shore (Elite's), the rest of New Jersey
  (Uber's, as before), everything else (halfway, in place of Uber + 25%). 1–2 guests pay 15% less than 3–6. Why, and
  every step on the way: [PRICING.md](PRICING.md).
- **Miles:** to and from the airports and Manhattan they are measured road miles, no longer a straight line x a factor.
  Trips between Long Island and Connecticut or Westchester go over the bridge instead of straight across the water.
- **3–6 guests against the price before:** examples in PRICING.md, section 7. Inland New Jersey moves by -6% to +7%, from
  the miles alone; the Shore falls (Red Bank–JFK $555 → $425); Manhattan–JFK goes from $150 to $200.
- **Live:** 12:49 am New York time, commit 9da46b7, deploy dep-dcqupojrjlhs739ja8vg.
- **Undo:** revert the commits 9da46b7, 0c42221 and c7909ff, then deploy; the old Uber + 25% isn't one of the plans.

## December 30, 2026: a lower price for 1–2 guests (the Solo & Couples Rate)

*Never live in this form: the halfway rule below became a flat 15% less on December 31.*

- **Why:** every price was measured against Uber's SUV, while one or two riders compare with Uber's sedan. They get a
  price between the two for the same Escalade: above Uber's sedan, because the car is better, and below the SUV price
  they didn't ask for.
- **The rule, the same everywhere:** halfway between Uber's sedan price and our own price, up to the next $5; never
  under the $150 minimum, never above our own price. Uber's sedan is taken as 85% of Uber's SUV (three trips the
  owner read both cars on: 84%, 86% and 86%); Uber's SUV is the formula, tolls included, without our
  25% for Long Island, Westchester, the Hudson Valley and Connecticut.
- **Who:** point to point, 1–2 guests with up to 2 large bags (carry-ons don't count). 3–6 guests, or more large bags,
  pay exactly what they did. Rides by the hour are unchanged: one rate for up to 6.
- **What it does to prices** (before → 1–2 guests; 3–6 guests keep the first): Hackensack–JFK $245 → $230,
  Montclair–JFK $290 → $270, Princeton–JFK $415 → $385, Huntington–JFK $185 → $160, Greenwich–JFK $220 → $185,
  Westport–Midtown $260 → $220. About 7% less in New Jersey, 15% on Long Island, in Westchester and in Connecticut.
  Trips at the $150 minimum are the same for everyone, and nothing is said about a rate on them.
- **On the site:** the Pricing page's map has a choice, 1–2 guests or 3–6, and its list a column for each. "From" prices
  on the other pages are the 1–2 guest price, and each page says so once. The booking card, the emails, the trip page
  and the dashboard name the rate, whom it covers and what a larger party pays. The Terms say the difference is due if
  more guests or large bags travel; the FAQ has a question on it.
- **Changing a ride** keeps it at the rate it was booked at. Rides booked before this are at the standard fare.
- **Database:** `migrations/015_standard_fare.sql` adds `bookings.standard_cents` (empty for every ride until now).
- **To undo:** `"small_party": None` in `data.PRICING`, then deploy: one price, and every mention of the rate goes.
  Rides already booked at it keep their fare.

## December 29, 2026: the New York City page says today's hourly price in its text

- **No price changed.** `/nyc-chauffeur-service` wrote only the regular rate in its sentences ("$170 per hour") while
  the form charged today's. It now reads "$150 per hour until January 31, 2027 (regularly $170)", and its answer about
  airport fares ends with the introductory offer. Both name the offer's last day, so they stay true once it is over.
- In copy (landing_pages.py): `{hourly_today}` and `{offer_line}`, worked out in marketing/prices.py like every price.
- **To undo:** put `{hourly} per hour` back in landing_pages.py, then deploy.

## December 28, 2026: riders type an address instead of choosing a county

- **What a rider sees:** Pickup and Destination are now a box that takes an address, a town, a ZIP code or an airport
  ("12 Prospect Ave, Montclair", "10583", "soho", "JFK terminal 4"). Before, they were a list of counties and
  airports. A street without its town is asked for the town; a name two places share is a choice; a place outside the
  area served says so, with the phone number.
- **The formula did not change**, only the point it starts from: the rider's own town instead of the middle of the
  county. So a town costs exactly what the price map on the Pricing page shows, which wasn't always so before: for
  JFK, Montclair is $290 (Essex County was $300), Hackensack $245 and Toms River $695 (the same as their counties).
- **No Google key is needed.** The site knows every town and ZIP code it serves (`app/domain/towns.tsv`, 2,507 names
  and 2,326 ZIP codes, from GeoNames and the Census Bureau). With `GOOGLE_MAPS_API_KEY` set, Google completes street
  addresses and the quote is measured from the exact door (INTEGRATION-GUIDE.md, 6a). At most $5 a day is spent with
  Google, and nothing of its answers is kept but the point of a booked address, which gives way to its town's after four
  weeks, as Google's terms ask.
- Links and pages that name a county ("Bergen County to JFK") still show that county's price; the reservation then
  asks for the address or town, offers the county's own towns, and prices from the one chosen.
- The address typed is carried into the reservation, and a terminal typed with an airport is chosen there already.
- If the lookup is ever down, the old list of areas shows by itself.
- **To undo:** revert the merge of `claude/address-box` on the live branch and deploy. Nothing in the database changes
  with it; reservations already made keep their addresses.

## December 28, 2026: clients can pay online, and get two emails: Celeste's confirmation and Stripe's receipt

- **Online payment is on.** Render has the Stripe live key, the Postmark token, `EMAIL_FROM=reserve@celesteluxurylimo.com`,
  `PUBLIC_BASE_URL=https://celesteluxurylimo.com` (corrects the domain written below) and the owner's password. The
  owner's $1 tests proved booking, paying, the return to the trip page, cancelling and refunding.
- **Postmark** refused every email until it approved the account (error 412, "pending approval"); approved the same
  day, and the next confirmation was delivered.
- **Slow page after paying:** the webhook for the old onrender.com address was still in Stripe; the site refused its
  copy, so Stripe held the page. The owner had it deleted. If `PUBLIC_BASE_URL` changes again, delete the old one.
- **Both emails stay** (the owner's choice): Celeste's confirmation and Stripe's receipt (`receipt_email`,
  app/services/payments.py). Dropping Stripe's was tried and undone before it went live; to drop it later, apply
  e9b0555 again and keep "Successful payments" off in Stripe > Settings > Customer emails.
- **Junk folder:** iCloud accepted the first confirmation but the owner didn't see it at first. SpamAssassin scored 18
  of the 27 emails 0.7 (5 is spam) because the white button text took its background from the cell around it, which
  reads as hidden text, and the request email 1.7 for that and "you are approved". The button now carries its own
  `background-color` and the sentence is reworded; all 27 score 0.0. That covers the content only: the domain is
  weeks old, and its reputation has to build. The owner added the DMARC record in Cloudflare the same day
  (`_dmarc.celesteluxurylimo.com`, `v=DMARC1; p=none;`, seen in public DNS). SPF, DKIM and Return-Path are in place.
- **The confirmation page says the emails were sent** (trip.html, `emailed_to` in app/web/trips.py): for a day after
  payment, where the confirmation and receipt went (address masked) and to check junk. It isn't shown if Postmark
  refused the email. Requests say the same on the trip page and in the booking window (static/site.js).
- **One email per cancellation:** "Refund issued" repeated what the cancellation email had just said, so
  `payments.settle_cancellation` marks it `withdrawn` ("said in another email"). It is still sent when the refund goes
  through later than the cancellation, and for refunds without one.
- **Emails come from "Celeste Luxury Limo"**: Render's `EMAIL_FROM` is `Celeste Luxury Limo <reserve@celesteluxurylimo.com>`.
  With the bare address Postmark filled in the name on its sender record, the owner's own.
- **Emails are set in the website's type** (app/templates/email/_layout.html, shared by all 27): the headings use the
  settings of the site's "booking confirmed" heading, with the cut of Bodoni Moda whose hairlines show, and the text
  uses the site's font lists. tests/test_brand.py::test_emails_are_set_in_the_sites_type keeps them together.
- Still to do: `TEST_TRIP["enabled"] = False` once the owner has finished testing.

## December 28, 2026: payments switched on in the code (live: deploy dep-dcpb8f4s728c73blgc70, live check 14/14; Render settings still needed)

**Why:** the owner asked for direct payment and confirmed, in writing in the session:
- the NYC TLC vehicle and driver licences, the base affiliation and the insurance (with the NJ limousine licence and
  the USDOT/MC authority confirmed on December 17): `OPERATIONS["authority_confirmed"] = True`;
- today's prices as final (Connecticut kept at today's level, option 1): `PRICING["approved"] = True`. Pages no
  longer say "estimates, confirmed before payment"; a quote is "firm";
- the cancellation policy, a full refund up to 24 hours before pickup and none after: `POLICY["approved"] = True`
  (a save in /admin → Cancellation & Refunds still versions it as before);
- the luggage guide, checked in the car: `VEHICLE["capacity_tested"] = True`.

**Still needed before a client can pay (Render → Environment; the owner, since they hold secrets):**
`PAYMENTS_ENABLED=true`, `STRIPE_SECRET_KEY` (live key), `LEGAL_PAGES_APPROVED=true`, `POSTMARK_SERVER_TOKEN` and
`EMAIL_FROM`, `PUBLIC_BASE_URL=https://celesteluxurylimousine.com` (the booking domain, connected to the service),
`ADMIN_PASSWORD_HASH`, `SECRET_KEY`. /admin lists what is still missing. Until then a reservation stays a request
the owner approves, as before. The $1 owner test trip (`TEST_TRIP["enabled"]`) stays on until one real $1 test
payment has passed, then goes off.

**To undo:** set any of the four back to False (or revert the commit "Switch on payments in the code").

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
