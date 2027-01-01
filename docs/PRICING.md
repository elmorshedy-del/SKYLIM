# How Celeste's prices work, and how we got here

The reference for every point-to-point price: the rule, where its numbers come from, how to change it, and each
decision with its reason. What a change did to real prices and how to undo it is in [PRICE-CHANGES.md](PRICE-CHANGES.md);
every trip under every plan is in [PRICE-PLANS.md](PRICE-PLANS.md).

> **Live since December 31, 2026** (12:49 am New York time, commit `9da46b7`).

## 1. The rule in one minute

**Two prices are fixed, and ours is a place between them.**

    3-6 guests  =  Uber + position x (Elite - Uber)      at least $150, up to the next $5
    1-2 guests  =  85% of that                           up to the next $5 (so at least $130)

- **Uber** is Uber Premier SUV's typical price, tolls included, before a tip.
- **Elite** is Elite Rides NJ's sedan price, tolls and tip included, divided by 0.85 to stand beside an SUV's.
- **Position** is one number for each group of trips: 0 is Uber's price, 1 is Elite's, 0.5 halfway.

| Group (first that fits) | Position | Why |
|---|---|---|
| Trips with no Uber readings: New York City to or from Newark, JFK, LaGuardia, and New Jersey to or from LaGuardia | 1 | Our estimate of Uber can't be trusted there: too low from the city ($115 for JFK–Manhattan), above Elite from New Jersey to LaGuardia (Summit $315 against $270) |
| The Jersey Shore: Monmouth, Ocean, Atlantic, Cape May | 1 | Uber adds an extra for the place itself, and the miles don't explain it. Elite charges by the mile everywhere |
| The rest of New Jersey, and Pennsylvania | 0 | Uber is already dear there, close to Elite |
| Long Island, Westchester, the Hudson Valley, Connecticut, and within the city | 0.5 | Uber is about a third below Elite: too cheap for a chauffeured car. Elite is dear for someone comparing with Uber |

A group is a **reason**, never a town. Every price includes tolls and tip, is the same at any hour and is the same both
ways. The struck-through regular price is today's price ÷ 0.9, up to the next $5, until January 31, 2027.

**Worked example, Greenwich to JFK (34 miles):** Uber $172, Elite $275, position 0.5: $223.50, so **$225** for 3–6
guests, and 85% of that, **$195**, for 1–2. See any trip step by step with
`python3 tools/price_plans.py --trip "Greenwich, CT" jfk`.

## 2. What the owner wants from the prices

These have not changed since they were said, and every option below was judged against them.

- Close enough to Uber that people comparing the two choose Celeste, yet not so cheap that it stops looking premium.
- One price, whatever the day, hour or traffic; tolls and tip included; $150 at least.
- One method everywhere. No price is anyone's guess or suggestion.
- Prices for any address to any address, with as few single places written by hand as possible.
- Different places may follow different rules when there is a cause, as long as it stays tidy.

## 3. Where the numbers come from

**Uber: 473 prices on 287 trips**, collected by the owner on December 13 (Sunday morning), 15 (rush hour) and 16
(before dawn), 2026 (`benchmarks/tested_trips.json`). Uber's price moves with the hour and even the exact pickup spot, so each trip gets a
typical price: halfway between a calm Sunday morning and rush hour. A formula by miles, corrected by the readings
nearest to an address, carries those prices to every other address.

- How close our copy is: **8.6% off on average** with the site's own miles, half the trips within 5.5%, 81% within 15%.
- On towns it has never seen: 11.1% off on average (measured with each tested town hidden in turn).

**Elite Rides NJ**, read from their public pages on December 31, 2026 (`benchmarks/elite_rides_nj.json`). Their fares
follow one formula: 1.15 × ($50 + $3.50 a mile + tolls + airport fee of $20 Newark, $25 JFK, $15 LaGuardia). It gives
18 of 18 of their Newark fares to the dollar. To or from Manhattan they set fares: Newark $149, JFK $169, LaGuardia $139.

**85% for 1–2 guests**: Uber's sedan beside its SUV on the three trips where both were read (16%, 14% and 14% less).

**Miles**: road miles measured from 2,503 towns to the airports and Manhattan (`benchmarks/road_miles.json`). Any other
trip uses the straight line with a road factor.

**The evidence for the groups**: Uber's typical price ÷ Elite's, on the 276 read trips to an airport or Manhattan.

| Where | Uber ÷ Elite | |
|---|---|---|
| Jersey Shore | **1.32** | Cape May 1.74, Atlantic 1.44, Ocean 1.28, Monmouth 1.23 |
| Rest of New Jersey | **0.92** | from 0.84 (Bergen) to 1.05 (Salem) |
| Long Island, Westchester, Connecticut | **0.66** | Nassau 0.70, Westchester 0.67, Suffolk 0.64, Fairfield 0.63 |

## 4. How to change it

Everything is in `data.PRICING` (data.py). A change needs a deploy.

| To do this | Change |
|---|---|
| Switch the whole site to another plan: Uber everywhere, halfway everywhere, Elite everywhere | `"plan"`: `"uber"`, `"middle"`, `"elite"`; `"celeste"` is ours |
| Move one group nearer Uber or Elite | that group's number in `"plans"` → `"celeste"` |
| Try a new balance and keep the old one | add a line to `"plans"` and name it in `"plan"` |
| Change the 1–2 guest price | `"sedan_share"` (it also puts Elite's price on an SUV's footing) |
| Change the minimum | `"tariff"` → `"minimum_cents"` |
| Add Uber readings | the trip in `benchmarks/tested_trips.json`, then `python3 tools/tested_trips.py`; if it is a kind of trip never read before, take its airport out of `"unread"` |
| Update Elite's prices | `"elite"`, and `benchmarks/elite_rides_nj.json` |

Before switching: `python3 tools/price_plans.py --write` refreshes the side-by-side table. The owner sees the new
prices before they go live. In the code, `rates.plan_group` says which group a trip is in, `rates.position` reads its
number, and `rates.market_cents` is the one place a price is made.

## 5. Problems found, grouped by cause

One fix per cause, so nothing is patched town by town.

| Cause | Where it shows | Fix | State |
|---|---|---|---|
| Uber charges extra for the place | Jersey Shore; probably the Hamptons when leaving them | Elite's price at the Shore | Shore done. Hamptons wait for readings |
| No real Uber prices for that kind of trip | Trips from the city; New Jersey–LaGuardia; airport to airport; the Hamptons; suburb to suburb in New York and Connecticut, and trips there over about 76 miles | City–airport and New Jersey–LaGuardia trips take Elite's price (`"unread"` in data.py). The rest: the agent reads them, and prices adjust by themselves | Readings needed |
| Miles were estimated | 70 of 287 read trips were off by more than 10% (Freehold–Newark: 44 miles instead of 36) | Measured road miles | Done: 16 trips off by more than 10%, error 3.1% instead of 7.0% |
| No bridge over the Sound or the Lower Bay | Long Island–Connecticut came out about $160 too low | Miles go through the bridge everyone takes | Done |
| One odd reading | Croton, read once before dawn at 1.6 times its neighbours | Odd readings count less | Read again in daytime |
| Very short trips | Elizabeth–Newark airport is about $58 on Uber | The $150 minimum for 3–6 guests; 1–2 guests pay 85% of it, $130 | Kept on purpose |

**Two signs that our Uber price is too low on long New York trips:** at rush hour on December 28, Uber showed $570 from
northern Westchester to the Hamptons and $955 for the way back; Manorville to northern Westchester was $447.

## 6. How we got here

Newest last. "Owner" is what was said or decided, "found" is what the data showed.

### Before December 15: prices from our own costs
- **November 22–23.** First $65 an hour of committed time, then another company's structure ($150 + $6.94 a mile), then
  Uber Black SUV + 20% tip + 5% (`eb95fd8`, `bf220e7`, `fa350c5`).
- **December 12.** One formula with a floor under it, so that no trip cost less than it cost us (`118c50a`).
- **Dropped because:** measured against real Uber prices it was 58% off on average, mostly from the floor.

### December 15: Uber becomes the reference
- **Owner:** as close to Uber as possible, so people comparing choose Celeste; "forget the floor and what costs me".
- **Found:** 63 Sunday prices in 21 New Jersey towns. Tolls sit inside Uber's fares, so they are taken out before
  fitting and added back. Whole counties are too wide to share one price.
- **Decided:** base + miles + airport amount + tolls, for any two points: 10.5% off on average (`30b4c5b`, `7cbc194`).

### December 16: one price at any hour, and neighbours that agree
- **Owner:** the same price whatever the day or time, halfway between calm and congested; within 10% of Uber if
  possible; the gaps between towns around Princeton were "ridiculous".
- **Found:** two towns a few miles apart differ by about 10% on a Sunday and 13–20% at rush hour, because Uber prices
  the pickup spot at that minute. Uber costs about $7.40 a mile to JFK from New Jersey, $6 from Long Island, $5.30 from
  Westchester and $4 from Connecticut.
- **Decided:** two formulas, one for New Jersey and one for New York and Connecticut; each address takes the level of
  the readings around it (`0826ba2`, `592100d`, `c6fadf2`).

### December 16: +25% outside New Jersey, $150 minimum
- **Owner:** Greenwich–JFK at $185 looked "too little, especially for a premium service"; New Jersey already had a good
  premium in it.
- **Considered:** +30% everywhere (refused: New Jersey didn't need it); the owner's calculator, built from the middle of
  known companies' prices, which was 24% above us in New Jersey and 54–66% above elsewhere.
- **Decided:** +25% on Long Island, Westchester, the Hudson Valley and Connecticut, $150 minimum: "Yes finalise that"
  (`af03c48`). One function makes every price on the site (`c7c61c0`).

### December 17–18: live, and the discount turned round
- Newark priced from every state once the licences were confirmed (`a909e78`).
- **Owner:** the formula's price is what clients pay; the crossed-out price sits above it (`d5f6885`).
- **Considered and refused:** keeping every price within 80–100% of the calculator. **Owner:** keep the 25%, "a good
  middle ground", not too cheap for a premium service and not too far from Uber.

### December 28–29: a Hamptons request shows the gaps
- A client asked for a round trip between Southampton and northern Westchester. The site measured it straight across
  the water, far too low. Several prices were worked out by hand before one was settled.
- **Owner:** "I want it based on the system we had. Not a guess." The client found the price too expensive.
- **Found:** no Uber price had ever been read in the Hamptons. Uber asked $955 leaving them and $570 going there.
- **Decided:** the agent only collects prices, the analysis is done here; our price should not copy Uber's extra for the
  Hamptons.

### December 29–30: airport to Manhattan is too low
- **Owner:** $150 is too little; "it should be all based on consistent methodology"; private clients want a fair price.
- **Found:** all readings start in the suburbs. JFK–Manhattan was only the minimum, while other companies charge
  $205–286 and Uber's published Black SUV average is $214.

### December 30–31: a price for 1–2 guests
- **Owner:** one or two people compare us with Uber's sedan, not its SUV.
- **First built:** halfway between Uber's sedan and our own price (`44cafba`). In New Jersey that took off only 7%.
- **Owner:** Uber's own gap is about 15% and it doesn't show. **Decided:** 15% less, everywhere. It is the same
  Escalade, called the Solo & Couples Rate; the word "sedan" is never used.

### December 31: two constants and a dial
- **Found:** Elite Rides NJ is the nearest company to what Celeste does, and its fares follow a formula we could verify.
- **Owner:** liked Elite's prices outside New Jersey, wanted "a good middle ground", then set the principle: "Uber and
  Elite are the constants we have and the room among them is the variables", with plans that can be switched.
- **Decided:** halfway outside New Jersey. This replaces the +25%, which had only Uber as its measure. Elite's set
  fares apply between the airports and Manhattan.

### December 31: causes instead of patches
- **Owner:** flag what is unreasonable; group problems by cause so each is fixed in one way; as little written by hand
  for single places as possible.
- **Tried and dropped:** halfway everywhere, never above Elite. It was a single rule, but it moved inland New Jersey by
  -13% to +15%, and the owner was happy there: "NJ was good".
- **Owner:** "Rules can change based on locations or anomaly cause"; "it doesn't have to be one unified thing. But not
  create a mess either."
- **Decided:** the four groups of section 1. The Shore moves from Uber's price to Elite's, and trips between any borough
  and an airport join Manhattan's (`0c42221`).
- **Also:** estimated miles replaced by measured ones. This moved some prices already agreed, because the old miles
  were wrong: Princeton–JFK is 67 miles, not 61; Southampton–JFK 80, not 88.

### December 31: New Jersey–LaGuardia joins the trips with no Uber readings
- **Found:** our Uber price there assumed LaGuardia costs what JFK does. With real miles, 15 listed towns came out above
  Elite, by up to $45, on no reading at all.
- **Decided (owner's yes):** Elite's price, as for the city's airport trips, because the cause is the same. When readings
  arrive, taking LaGuardia out of `"unread"` puts the trips back at Uber's price.

### December 31, evening: 1–2 guests pay 85% at the minimum too
- **Owner:** Summit–Newark at $150 for 1–2 guests and $150 for 3–6 "doesn't make sense".
- **Found:** the $150 minimum was applied twice, to the 3–6 guest price and again after the 15% came off. On every trip
  whose 3–6 guest price is under $175 it narrowed the gap, and at $150 it removed it: Summit's own figures are $124 and
  $106. Morristown, Ridgewood, Montclair, Jersey City and short city trips had the same fault.
- **Considered:** raising 3–6 guests to $180 and leaving 1–2 at $150. Summit would then cost more than Elite's $156.
- **Decided:** the minimum belongs to the 3–6 guest price; 1–2 guests pay 85% of it, $130. Summit: $130 / $150, still
  above Uber's sedan ($106) and below Elite's ($132). No 3–6 guest price changes.

## 7. The same trips, before and now

3–6 guests unless it says otherwise. "Before" is the December 17 price, charged to any number of guests until
December 31.

| Trip | Before | Uber | Elite | New, 3–6 | New, 1–2 |
|---|---|---|---|---|---|
| Hackensack–JFK | $245 | $240 | $265 | $240 | $205 |
| Montclair–JFK | $290 | $285 | $290 | $285 | $245 |
| Princeton–JFK | $415 | $440 | $450 | $440 | $375 |
| Red Bank–JFK | $555 | $560 | $425 | $425 | $365 |
| Red Bank–Newark | $360 | $325 | $270 | $270 | $230 |
| Manhattan–Newark | $150 | $145 | $180 | $180 | $155 |
| Manhattan–JFK | $150 | $115 | $200 | $200 | $170 |
| Manhattan–LaGuardia | $150 | $95 | $165 | $165 | $145 |
| Huntington–JFK | $185 | $145 | $250 | $195 | $170 |
| White Plains–JFK | $215 | $165 | $265 | $215 | $185 |
| Greenwich–JFK | $220 | $175 | $275 | $225 | $195 |
| Greenwich–Manhattan | $210 | $165 | $235 | $200 | $170 |
| Westport–Manhattan | $260 | $205 | $315 | $260 | $225 |
| New Haven–JFK | $360 | $295 | $490 | $395 | $340 |
| Southampton–JFK | $405 | $300 | $490 | $395 | $340 |

## 8. For the next decision

Add it at the end of section 6, in the same shape:

    ### Date: the decision in a few words
    - Owner: what was asked or said
    - Found: what the data showed, and how many readings it rests on
    - Considered: the other options, and why not
    - Decided: the rule, the numbers changed, the commit
