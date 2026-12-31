# Pricing plan — Celeste Luxury Limo

Version `2026-12-31-between-uber-and-elite`. **Approved** — prices are firm.

## 1. How every price is set

In the server's quote code (`app/domain/rates.py`), for every route and every exact address. One price at any hour, any day, the same both ways, all-in: a place between two fixed prices, Uber's and those of Elite Rides NJ, the company closest to ours. The reasons, the evidence and every decision: docs/PRICING.md. Every plan side by side: docs/PRICE-PLANS.md.

**Price = Uber + position × (Elite − Uber)**, rounded up to the next $5. The plan in use, `celeste`, sets the position, from 0 (Uber) to 1 (Elite): New York City to or from Newark, JFK and LaGuardia; New Jersey to or from LaGuardia 1; The Jersey Shore 1; The rest of New Jersey, and Pennsylvania 0; Long Island, Westchester, the Hudson Valley, Connecticut, and within the city 0.5. 1–2 guests with up to 2 large bags pay 85% of it, in the same car, as Uber's sedan stands to its SUV.

**Elite's price:** its sedan's, 1.15 × ($50 + $3.50 a road mile + tolls + the airport's fee), or its set fare between an airport and Manhattan, ÷ 0.85 to stand beside an SUV (`benchmarks/elite_rides_nj.json`).

**Uber's price** is its Premier SUV's typical one: its Sunday-morning price (the steadiest) plus the region's average rush-hour uplift, +13% in New Jersey and +15% in New York and Connecticut — halfway between calm and rush on the trips read both ways, on the fare and not the tolls. Where a trip has no Sunday price, its pre-dawn one stands in: the same as Sunday's in New Jersey (against the Sunday prices around them), 8% higher in New York and Connecticut (on 80 trips read both times: few cars are about at 3 am), which comes off. From 473 prices the owner read off the Uber app (Sunday December 13, 2026 in the morning, calm; Tuesday December 15 at 5:30-6 pm, rush; Wednesday December 16 at 3:15-3:30 am, pre-dawn; before promotions and tip): 287 trips from 81 pickups in New Jersey, on Long Island, in Westchester and in Connecticut to Penn Station, JFK, LaGuardia, Newark and Philadelphia airport, and across New Jersey.

**Uber's price = the formula x the area's level + the journey's tolls.**

1. **The formula:** in New Jersey and Pennsylvania (and between two airports) $28 + $6.80 a road mile for the first 15 miles and $3.90 after, + $89 JFK, $89 LaGuardia, $8 Newark (EWR), $8 Westchester (HPN), $7 Philadelphia (PHL) for a trip to or from that airport; in New York, the city included, and Connecticut $56 + $2.65 a road mile, + $22 Newark (EWR), $22 Westchester (HPN) for a trip to or from that airport. Passenger road miles, the journey itself (Google's for an exact address). x 1.1 where any place is in Manhattan and neither end is a commercial airport; x 1.3 where any place of the journey is on the Jersey Shore (Monmouth, Ocean, Atlantic, Cape May), inside the area's level where one applies.
2. **The area's level** (`benchmarks/tested_trips.json`, `tools/tested_trips.py`): between a town in New Jersey, New York outside the city or Connecticut (an exact address, or a whole county at its center) and an airport or Manhattan, either way, the formula is multiplied by the level Uber's typical price sits at around that town for that kind of trip (JFK and LaGuardia together; Newark; Philadelphia airport; Manhattan): the typical price, tolls aside, over the formula, on the trips read nearby. A trip read at the door counts fully, 6 miles away about 61%, 12 miles 14%, past 18 miles not at all; a trip read only at rush hour counts 30%; a trip more than 15% out of line with the trips read around it counts in proportion less. Why: Uber prices each pickup by how busy it is that minute — in the same minute on December 15 it read Princeton Junction $448, Lawrenceville $460 and Plainsboro $317 to JFK. So one area pays about the same per mile and the price moves smoothly from town to town with the miles, never a jump at a town line. The formula corrected by that kind of trip's average level in the region always counts as much as 60% of a trip read at the door, so far from every reading it decides: to JFK or LaGuardia from New Jersey x 0.97; to Newark airport from New Jersey x 1.05; to Philadelphia airport from New Jersey x 1.10; to Manhattan from New Jersey x 0.90; to JFK or LaGuardia from New York and Connecticut x 1.09; to Newark airport from New York and Connecticut x 1.10; to Manhattan from New York and Connecticut x 0.98. Every other journey (between two addresses, within the city, other airports): the formula.
   How close our copy is to Uber's typical price: at the 287 tested trips it is 9% away on average (median 6%), within 10% on 71% and within 15% on 83%; on towns it never saw (each tested town priced with its own readings left out, 264 trips read on a Sunday or before dawn) 11% (median 8%), within 10% on 57% and within 15% on 75%. The formula alone: 13%, within 10% on 52% and within 15% on 72%.
3. **Tolls:** Google's toll estimate for the route at E-ZPass rates where the pickup and drop-off are exact addresses (the Turnpike, the Parkway, the Atlantic City Expressway, every bridge and tunnel); otherwise the crossings the journey makes (the Hudson, an MTA crossing, the Manhattan congestion charge, the Delaware). All-in: tolls, congestion charges, airport parking and gratuity. Never below $150.
4. **No cost floor:** the price is the market's, and a discount takes off what it says.
5. **Introductory rate:** 10% off the regular price (rounded down to $5) until January 31, 2027. Active. The formula gives the price clients pay while it runs; the regular price is that price ÷ 0.90, rounded up to $5, and clients pay it once the offer ends.
6. **A friend's first-ride discount** (Celeste Stars referrals) doesn't stack on the introductory offer (the friend gets only what their discount adds beyond it).
7. **By the hour:** $150/hour all-in during the offer, regular $170/hour, 3-hour minimum.
8. Journeys that commit the car for more than 8 hours are quoted personally, as before.

## 2. Examples

Uber's prices as read (Sunday morning; Tuesday rush hour; Wednesday before dawn), its typical price, and ours from the same address (one price both ways, before the introductory offer). The Princeton area is one area: Uber's prices there jump from pickup to pickup in the same minute; ours move only with the miles.

| Journey | Road miles | Uber Sunday | Uber rush | Uber pre-dawn | Uber typical | Ours |
|---|---|---|---|---|---|---|
| Princeton → JFK | 66 | $415 | - | - | $465 | $435 |
| Princeton → Penn Station | 54 | $322 | $454 | - | $359 | $325 |
| Princeton → Newark airport | 41 | $196 | - | - | $220 | $255 |
| Princeton Junction → JFK | 65 | - | $448 | $375 | $420 | $430 |
| Princeton Junction → Penn Station | 53 | - | $386 | $278 | $309 | $320 |
| Princeton Junction → Newark airport | 40 | - | $262 | $220 | $248 | $255 |
| Plainsboro → JFK | 62 | - | $317 | $274 | $306 | $415 |
| Plainsboro → Penn Station | 50 | - | $281 | $232 | $257 | $305 |
| Plainsboro → Newark airport | 38 | - | $228 | $212 | $239 | $240 |
| Lawrenceville → JFK | 67 | - | $460 | $426 | $478 | $440 |
| Lawrenceville → Penn Station | 55 | - | $420 | $322 | $359 | $335 |
| Lawrenceville → Newark airport | 42 | - | $290 | $238 | $268 | $265 |
| East Brunswick → JFK | 52 | - | $357 | $332 | $372 | $370 |
| Paterson → JFK | 35 | - | $211 | $173 | $192 | $270 |
| Morristown → JFK | 48 | $402 | $416 | - | $451 | $380 |
| Morristown → Newark airport | 22 | $155 | - | - | $175 | $170 |
| White Plains → JFK | 31 | $141 | $189 | - | $160 | $215 |
| White Plains → LaGuardia | 24 | $124 | $154 | - | $141 | $175 |
| Garden City → JFK | 14 | $107 | $121 | - | $123 | $150 |
| Stamford → LaGuardia | 31 | $157 | $185 | - | $179 | $205 |

With no exact address, a county is priced at its center: Mercer County → JFK $510, Middlesex County → JFK $395, Morris County → JFK $435, Westchester County, NY → LaGuardia $200.

## 3. Before and after, on every route booked online

1812 journeys (every route into or out of New York City, each direction on its own). Before = the previous formula (2026-12-08-one-formula): $160 + $2.90 per road mile for the first 25 miles + $4.80 after, or the cost floor where that was higher.

- **Regular prices:** 220 go up, 1573 go down, 19 stay the same; median change -15% (from -72% to +25%).
- **What riders pay during the introductory rate:** median change -24% (from -75% to +15%).

Levers, all in `data.PRICING`: the plan (`plan`, `plans`: where our price sits between Uber's and Elite's), Elite's prices (`elite`), what 1–2 guests pay (`sedan_share`), our copy of Uber's price: the formula (`tariff`: each region's base, rates per mile and airport amounts, the shore and Manhattan factors, the minimum), the area levels (`tested_trips`: `spread_mi`, how far a reading reaches; `formula_weight`, how much the corrected formula counts; `rush_only_weight`, how much a trip read only at rush hour counts; `off_tolerance`, how far out of line a reading may be before it counts less) and the introductory offer (`introductory`).

### Largest decreases

| Journey | Road miles | Tolls | Before | After | Change |
|---|---|---|---|---|---|
| Philadelphia (PHL) → Camden | 15 | $6 | $630 | $175 | -72% |
| Gloucester → Philadelphia | 18 | $6 | $590 | $170 | -71% |
| Philadelphia → Gloucester | 18 | $6 | $590 | $170 | -71% |
| Gloucester → Salem | 25 | $0 | $645 | $190 | -71% |
| Salem → Gloucester | 25 | $0 | $645 | $190 | -71% |
| Philadelphia (PHL) → Gloucester | 21 | $6 | $650 | $195 | -70% |
| Camden → Philadelphia (PHL) | 15 | $6 | $580 | $175 | -70% |
| Cumberland → Salem | 29 | $0 | $690 | $210 | -70% |
| Salem → Cumberland | 29 | $0 | $690 | $210 | -70% |
| Camden → Gloucester | 17 | $0 | $545 | $170 | -69% |

### Largest increases

| Journey | Road miles | Tolls | Before | After | Change |
|---|---|---|---|---|---|
| Atlantic → JFK | 135 | $24 | $690 | $865 | +25% |
| Ocean → JFK | 87 | $24 | $500 | $615 | +23% |
| Atlantic → LaGuardia | 132 | $24 | $690 | $835 | +21% |
| Philadelphia → LaGuardia | 105 | $30 | $590 | $700 | +19% |
| Cape May → JFK | 159 | $24 | $835 | $990 | +19% |
| Cumberland → LaGuardia | 130 | $24 | $700 | $825 | +18% |
| JFK → Atlantic | 135 | $24 | $735 | $865 | +18% |
| Ocean → LaGuardia | 85 | $24 | $500 | $585 | +17% |
| Atlantic → Westchester (HPN) | 155 | $17 | $790 | $920 | +16% |
| Monmouth → JFK | 58 | $24 | $395 | $460 | +16% |

## 4. Popular journeys

| Journey | Before | After | Introductory rate before | Introductory rate after | Tolls |
|---|---|---|---|---|---|
| Manhattan → JFK | $230 | $225 | $230 | $200 | $14 |
| Manhattan → Newark (EWR) | $210 | $200 | $205 | $180 | $23 |
| Teterboro → Manhattan | $220 | $170 | $220 | $150 | $23 |
| Manhattan → LaGuardia | $190 | $185 | $170 | $165 | $14 |
| Bergen → JFK | $290 | $270 | $290 | $240 | $24 |
| Newark (EWR) → Manhattan | $245 | $200 | $245 | $180 | $23 |
| Hudson → Manhattan | $195 | $170 | $175 | $150 | $23 |
| Brooklyn → Newark (EWR) | $235 | $240 | $235 | $215 | $24 |
| Essex → LaGuardia | $260 | $280 | $260 | $250 | $24 |
| Manhattan → Philadelphia | $565 | $580 | $560 | $520 | $29 |

## 5. Every commuter county to and from the city

One price both ways, with the price before in brackets (to the city / from the city). All of these book online. Miles are road miles to Manhattan (Midtown).

### New Jersey

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Hudson County | 9 | $170 ($195 / $195) | $285 ($265 / $310) | $220 ($215 / $255) |
| Bergen County | 14 | $170 ($210 / $210) | $270 ($290 / $340) | $225 ($225 / $275) |
| Essex County | 19 | $190 ($220 / $220) | $345 ($315 / $365) | $280 ($260 / $310) |
| Union County | 24 | $220 ($235 / $245) | $365 ($335 / $385) | $290 ($290 / $340) |
| Passaic County | 18 | $175 ($225 / $225) | $320 ($330 / $375) | $275 ($265 / $315) |
| Morris County | 35 | $285 ($285 / $295) | $435 ($385 / $440) | $375 ($335 / $385) |
| Sussex County | 57 | $325 ($385 / $395) | $540 ($480 / $535) | $485 ($425 / $485) |
| Warren County | 65 | $380 ($415 / $425) | $540 ($505 / $560) | $515 ($460 / $515) |
| Middlesex County | 35 | $250 ($295 / $305) | $395 ($380 / $430) | $370 ($345 / $400) |
| Somerset County | 47 | $300 ($335 / $345) | $460 ($425 / $475) | $420 ($380 / $435) |
| Monmouth County | 47 | $365 ($370 / $370) | $460 ($395 / $435) | $430 ($395 / $415) |
| Mercer County | 57 | $370 ($395 / $405) | $510 ($475 / $525) | $485 ($440 / $495) |
| Hunterdon County | 62 | $345 ($400 / $410) | $510 ($485 / $540) | $495 ($445 / $505) |
| Ocean County | 76 | $515 ($475 / $475) | $615 ($500 / $550) | $585 ($500 / $530) |
| Burlington County | 83 | $440 ($510 / $520) | $635 ($575 / $630) | $625 ($550 / $605) |
| Camden County | 89 | $470 ($540 / $545) | $660 ($605 / $660) | $650 ($575 / $635) |
| Gloucester County | 99 | $525 ($600 / $605) | $695 ($660 / $720) | $710 ($635 / $695) |
| Cumberland County | 121 | $715 ($670 / $675) | $840 ($725 / $785) | $825 ($700 / $765) |
| Salem County | 117 | $680 ($695 / $700) | $800 ($755 / on request) | $800 ($730 / $790) |
| Atlantic County | 124 | $770 ($665 / $665) | $865 ($690 / $735) | $835 ($690 / $720) |
| Cape May County | 148 | $890 ($810 / $810) | $990 ($835 / on request) | $965 ($835 / on request) |

### Long Island

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Nassau County (Long Island), NY | 23 | $190 ($245 / $255) | $170 ($265 / $315) | $175 ($245 / $295) |
| Suffolk County (Long Island), NY | 45 | $285 ($370 / $385) | $270 ($400 / $450) | $260 ($370 / $425) |
| The Hamptons & East End, NY | 90 | $475 ($570 / $580) | $440 ($585 / $645) | $460 ($560 / $620) |

### Westchester & Hudson Valley

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Westchester County, NY | 28 | $200 ($250 / $260) | $240 ($330 / $380) | $200 ($270 / $325) |
| Rockland County, NY | 29 | $220 ($270 / $280) | $285 ($350 / $400) | $230 ($285 / $340) |
| Putnam County, NY | 58 | $330 ($385 / $400) | $370 ($465 / $520) | $335 ($410 / $470) |
| Orange County, NY | 62 | $350 ($400 / $410) | $420 ($475 / $530) | $365 ($415 / $470) |
| Dutchess County, NY | 83 | $430 ($465 / $470) | $495 ($540 / $595) | $450 ($485 / $545) |
| Ulster County, NY | 86 | $460 ($515 / $525) | $525 ($580 / $640) | $470 ($520 / $580) |

### Connecticut

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Fairfield County, CT | 36 | $245 ($315 / $325) | $275 ($365 / $415) | $235 ($315 / $370) |
| New Haven County, CT | 76 | $415 ($495 / $495) | $440 ($525 / $580) | $400 ($485 / $540) |
| Litchfield County, CT | 97 | $500 ($545 / $550) | $535 ($590 / $650) | $495 ($540 / $600) |

## 6. Beside Uber Black SUV (for comparison only)

Uber's published monthly averages (checked 2026-11-23, `benchmarks/uber_routes.json`), the trip starting outside New York City, plus a 20% tip (ours includes gratuity). Not used to set any price. Our regular price is -34% to +17% from it (median -15%).

| Journey | Uber Black SUV + tip | Our regular price | Gap |
|---|---|---|---|
| Newark (EWR) → Manhattan | $270 | $200 | -33% |
| JFK → Manhattan | $257 | $225 | -22% |
| Mercer → JFK | $448 | $510 | +2% |
| Middlesex → JFK | $378 | $395 | -6% |
| Morris → JFK | $422 | $435 | -8% |
| Nassau → JFK | $158 | $170 | -5% |
| New Haven → JFK | $409 | $440 | -4% |
| Rockland → JFK | $352 | $285 | -28% |
| Somerset → JFK | $433 | $460 | -5% |
| Suffolk → JFK | $293 | $270 | -18% |
| Union → JFK | $350 | $365 | -7% |
| Westchester → JFK | $311 | $240 | -31% |
| LaGuardia → Manhattan | $194 | $185 | -15% |
| Fairfield County → JFK | $288 | $275 | -15% |
| Fairfield County → Manhattan | $241 | $245 | -9% |
| Bergen → JFK | $288 | $270 | -17% |
| Bergen → Manhattan | $174 | $170 | -14% |
| Essex → Manhattan | $155 | $190 | +9% |
| Hudson → JFK | $293 | $285 | -13% |
| Hudson → Manhattan | $128 | $170 | +17% |
| Mercer → Manhattan | $389 | $370 | -15% |
| Middlesex → Manhattan | $311 | $250 | -28% |
| Monmouth → Manhattan | $414 | $365 | -22% |
| Morris → Manhattan | $293 | $285 | -13% |
| Nassau → Manhattan | $257 | $190 | -34% |
| New Haven → Manhattan | $409 | $415 | -10% |
| Rockland → Manhattan | $277 | $220 | -30% |
| Suffolk → Manhattan | $365 | $285 | -30% |
| Union → Manhattan | $264 | $220 | -26% |
| Westchester → Manhattan | $228 | $200 | -21% |
| Dutchess → JFK | $555 | $495 | -20% |

## 7. Beside chauffeur services on the same journeys

All-in = what the client pays door to door: fare + tolls + fees + a 20% gratuity where the operator does not include one.

| Journey | Competitor | Their all-in | Our regular price | Gap | Source, checked |
|---|---|---|---|---|---|
| Manhattan → LaGuardia (Midtown) | Detailed Drivers (Escalade ESV) | $210 | $185 | -21% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → JFK (Midtown) | Detailed Drivers (Escalade ESV) | $270 | $225 | -26% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → Newark (EWR) (Midtown) | Detailed Drivers (Escalade ESV) | $260 | $200 | -31% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → Teterboro (Midtown) | Detailed Drivers (Escalade ESV) | $240 | $170 | -38% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → Nassau (Garden City) | Detailed Drivers (Escalade ESV) | $300 | $190 | -43% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| Nassau → JFK (Garden City) | Detailed Drivers (Escalade ESV) | $290 | $170 | -48% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| Nassau → LaGuardia (Garden City) | Detailed Drivers (Escalade ESV) | $300 | $175 | -48% | detaileddrivers.com/locations/long-island/airport-transfer, 2026-11-22 |
| Manhattan → Suffolk (Hauppauge) | Detailed Drivers (Escalade ESV) | $500 | $285 | -49% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| Suffolk → JFK (Hauppauge) | Detailed Drivers (Escalade ESV) | $460 | $270 | -48% | detaileddrivers.com/locations/long-island/airport-transfer, 2026-11-22 |
| Manhattan → The Hamptons (the Hamptons) | Detailed Drivers (Escalade ESV) | $810 | $475 | -48% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| The Hamptons → JFK (Southampton to Montauk, from) | Detailed Drivers (Escalade ESV) | $750 | $440 | -47% | detaileddrivers.com/guides/jfk-car-service-cost, 2026-11-22 |
| Westchester → LaGuardia (White Plains) | Detailed Drivers (Escalade ESV) | $290 | $200 | -38% | detaileddrivers.com/locations/westchester/airport-transfer, 2026-11-22 |
| Westchester → JFK (White Plains) | Detailed Drivers (Escalade ESV) | $360 | $240 | -40% | detaileddrivers.com/locations/westchester/airport-transfer, 2026-11-22 |
| Westchester (HPN) → Manhattan (Midtown) | Detailed Drivers (Escalade ESV) | $380 | $230 | -46% | detaileddrivers.com/locations/new-york/airport-transfer/hpn-westchester-county-airport, 2026-11-22 |
| Fairfield County → JFK (Greenwich, from) | Detailed Drivers (Escalade ESV) | $430 | $275 | -43% | detaileddrivers.com/guides/jfk-car-service-cost, 2026-11-22 |
| New Haven → Manhattan (New Haven) | Detailed Drivers (Escalade ESV) | $700 | $415 | -47% | detaileddrivers.com/locations/connecticut/new-haven, 2026-11-22 |
| New Haven → JFK (New Haven) | Detailed Drivers (Escalade ESV) | $680 | $440 | -42% | detaileddrivers.com/locations/connecticut/new-haven, 2026-11-22 |
| New Haven → LaGuardia (New Haven) | Detailed Drivers (Escalade ESV) | $650 | $400 | -45% | detaileddrivers.com/locations/connecticut/new-haven, 2026-11-22 |
| Hudson → JFK (Jersey City / Newark, from) | Detailed Drivers (Escalade ESV) | $320 | $285 | -20% | detaileddrivers.com/guides/jfk-car-service-cost, 2026-11-22 |
| Manhattan → LaGuardia | NYC Lux Ride (Escalade ESV) | $228 | $185 | -28% | nycluxride.com/rates: $190 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → JFK | NYC Lux Ride (Escalade ESV) | $264 | $225 | -24% | nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → Newark (EWR) | NYC Lux Ride (Escalade ESV) | $264 | $200 | -32% | nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → Teterboro | NYC Lux Ride (Escalade ESV) | $264 | $170 | -43% | nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → LaGuardia | Gotham Ride (Business SUV) | $270 | $185 | -39% | gothamride.com/car-service-rates-nyc: incl. tolls and gratuity, 2026-11-22 |
| Manhattan → JFK | Gotham Ride (Business SUV) | $286 | $225 | -30% | gothamride.com/car-service-rates-nyc: incl. tolls and gratuity, 2026-11-22 |
| Manhattan → Newark (EWR) | Gotham Ride (Business SUV) | $296 | $200 | -39% | gothamride.com/car-service-rates-nyc: incl. tolls and gratuity, 2026-11-22 |
| Manhattan → LaGuardia | Uber Black SUV (average) | $195 | $185 | -15% | gothamride.com/blog/black-car-vs-uber-black-nyc: $162 + 20% tip, 2026-11-22 |
| Manhattan → Newark (EWR) | Uber Black SUV (average) | $262 | $200 | -31% | gothamride.com/blog/black-car-vs-uber-black-nyc: $218 + 20% tip, 2026-11-22 |
| Bergen → JFK (Hackensack) | Air Brook (SUV) | $365 | $270 | -34% | airbrook.com/service-area/jfk-airport-car-service: from $284.40 + 20% + ~$24 tolls, 2026-11-22 |
| Bergen → LaGuardia (Rochelle Park) | Air Brook (SUV) | $350 | $225 | -43% | airbrook.com: from $272.72 + 20% + ~$24 tolls, 2026-11-22 |
| Bergen → Manhattan (Rochelle Park) | Air Brook (SUV) | $310 | $170 | -52% | airbrook.com: from $239.68 + 20% + ~$23 tolls and congestion charge, 2026-11-22 |
| Essex → JFK (Newark) | Air Brook (SUV) | $345 | $345 | -10% | airbrook.com/service-area/jfk-airport-car-service: from $274.80 + 20% + ~$17 tolls, 2026-11-22 |
| Rockland → JFK (Nanuet) | Air Brook (SUV) | $375 | $285 | -32% | airbrook.com/service-area/jfk-airport-car-service: from $302.25 + 20% + ~$13 tolls, 2026-11-22 |
| Mercer → JFK (Princeton) | Princeton Car Service (Luxury SUV, from) | $413 + gratuity if not included | $510 | +10% | princetoncarservice.com/princeton-to-jfk-airport: Escalade / Denali / Suburban from $413, 2026-11-23 |
| Mercer → JFK (Princeton) | Islip Limo (SUV) | $428 + extras marked * | $510 | +6% | isliplimocarservice.com/service-area/princeton-car-service: JFK to Princeton SUV $428*, 2026-11-23 |
| Mercer → JFK (Princeton → JFK only) | Uber Premier (sedan, owner's app check) | $360 | $510 | +26% | Uber app, Princeton to JFK: Premier $300 + 20% tip; Uber shows no Black SUV from Princeton, 2026-11-23 |
| The Hamptons → Manhattan | Wheely (Business SUV) | $700 + tolls, taxes, fees | $475 | -39% | wheely.com/en/essentials/the-hamptons-by-wheely: $700 excl. taxes, regulatory fees, tolls, 2026-11-22 |
| By the hour | Detailed Drivers (Escalade ESV) | $150/h | $150/h | +0% | detaileddrivers.com: $150/h all-in, 3-hour minimum, 2026-11-22 |
| By the hour | Gotham Ride (Business SUV) | $180/h | $150/h | -17% | gothamride.com: from $180/h incl. gratuity, 2-hour minimum, 2026-11-22 |
| By the hour | NYC Executive Car (Escalade ESV) | $144/h | $150/h | +4% | nycexecutivecar.com: $120/h + 20% tip, 2-hour minimum, 2026-11-22 |

**Competitors that publish no prices** (quote or account only):

- **EmpireCLS** — Quote or account only. A flat-rate transfer is billed for the time the vehicle leaves its facility until it returns, plus an $18 airport fee, a fuel surcharge, an administration fee, gratuity, tolls and parking; $20-30 per extra stop; $25 between midnight and 5am. (empirecls.com/faq)
- **Dav El | BostonCoach** — Quote or account only. Flat rates for selected destinations; otherwise billed in 30-minute increments plus a positioning charge at 1.5x the hourly rate, an operating-cost surcharge, an administrative fee, tolls, parking and taxes; waiting $8.25 per 5 minutes. (bostoncoach.com/faq)

## 8. Keeping it current

- Change a lever in `data.PRICING` and run `python3 tools/rate_model.py --write`: this plan, the website and live quotes follow together; the tests check the formula and the offers.
- Add Uber Premier SUV readings to `benchmarks/tested_trips.json` (in a trip's calm, rush or night list, or a new trip with its road miles and tolls) and run `python3 tools/tested_trips.py`: each trip's typical price follows, and the site's prices around it; `--check` shows how close the site sits, on the trips read and on towns it never saw.
- The most useful readings: Sunday mornings (the steadiest), from towns not read yet and from towns read only at rush hour (Summit, Livingston, Little Falls, Hoboken); a few New Jersey trips read both on a Sunday and before dawn, to measure New Jersey's pre-dawn premium (none measured yet: taken as none); and a few trips read both on a Sunday and at rush hour, to keep the uplift current.
- Re-check Uber's route pages (`benchmarks/uber_routes.json`) and the chauffeur competitors in `data.BENCHMARKS` each quarter, to see where we sit.
- Raise prices once a year in January, by a small step tied to real costs, with 30 days' notice. Never change a booked trip. No surge pricing.
