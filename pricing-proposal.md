# Pricing plan — Celeste Luxury Limo

Version `2026-12-18-calculator-band`. **Awaiting owner approval** — the site shows prices as estimates until `PRICING['approved']` is True.

## 1. How every price is set

In the server's quote code (`app/domain/rates.py`), for every route and every exact address. One price at any hour, any day, aimed at Uber Premier SUV's typical price: its Sunday-morning price (the steadiest) plus the region's average rush-hour uplift, +13% in New Jersey and +15% in New York and Connecticut — halfway between calm and rush on the trips read both ways, on the fare and not the tolls. Where a trip has no Sunday price, its pre-dawn one stands in: the same as Sunday's in New Jersey (against the Sunday prices around them), 8% higher in New York and Connecticut (on 80 trips read both times: few cars are about at 3 am), which comes off. From 473 prices the owner read off the Uber app (Sunday December 13, 2026 in the morning, calm; Tuesday December 15 at 5:30-6 pm, rush; Wednesday December 16 at 3:15-3:30 am, pre-dawn; before promotions and tip): 287 trips from 81 pickups in New Jersey, on Long Island, in Westchester and in Connecticut to Penn Station, JFK, LaGuardia, Newark and Philadelphia airport, and across New Jersey.

**Price = the formula x the area's level + the journey's tolls**, rounded up to the next $5, the same both ways.

1. **The formula:** in New Jersey and Pennsylvania (and between two airports) $28 + $6.80 a road mile for the first 15 miles and $3.90 after, + $89 JFK, $89 LaGuardia, $8 Newark (EWR), $8 Westchester (HPN), $7 Philadelphia (PHL) for a trip to or from that airport; in New York, the city included, and Connecticut $56 + $2.65 a road mile, + $22 Newark (EWR), $22 Westchester (HPN) for a trip to or from that airport. Passenger road miles, the journey itself (Google's for an exact address). x 1.1 where any place is in Manhattan and neither end is a commercial airport; x 1.3 where any place of the journey is on the Jersey Shore (Monmouth, Ocean, Atlantic, Cape May), inside the area's level where one applies.
2. **The area's level** (`benchmarks/tested_trips.json`, `tools/tested_trips.py`): between a town in New Jersey, New York outside the city or Connecticut (an exact address, or a whole county at its center) and an airport or Manhattan, either way, the formula is multiplied by the level Uber's typical price sits at around that town for that kind of trip (JFK and LaGuardia together; Newark; Philadelphia airport; Manhattan): the typical price, tolls aside, over the formula, on the trips read nearby. A trip read at the door counts fully, 6 miles away about 61%, 12 miles 14%, past 18 miles not at all; a trip read only at rush hour counts 30%; a trip more than 15% out of line with the trips read around it counts in proportion less. Why: Uber prices each pickup by how busy it is that minute — in the same minute on December 15 it read Princeton Junction $448, Lawrenceville $460 and Plainsboro $317 to JFK. So one area pays about the same per mile and the price moves smoothly from town to town with the miles, never a jump at a town line. The formula corrected by that kind of trip's average level in the region always counts as much as 60% of a trip read at the door, so far from every reading it decides: to JFK or LaGuardia from New Jersey x 0.97; to Newark airport from New Jersey x 1.05; to Philadelphia airport from New Jersey x 1.10; to Manhattan from New Jersey x 0.90; to JFK or LaGuardia from New York and Connecticut x 1.09; to Newark airport from New York and Connecticut x 1.10; to Manhattan from New York and Connecticut x 0.98. Every other journey (between two addresses, within the city, other airports): the formula.
   How close, against Uber's typical price: at the 287 tested trips the site is 28% away on average (median 24%), within 10% on 29% and within 15% on 36%; on towns it never saw (each tested town priced with its own readings left out, 264 trips read on a Sunday or before dawn) 26% (median 24%), within 10% on 26% and within 15% on 33%. The formula alone: 13%, within 10% on 52% and within 15% on 72%.
3. **Tolls:** Google's toll estimate for the route at E-ZPass rates where the pickup and drop-off are exact addresses (the Turnpike, the Parkway, the Atlantic City Expressway, every bridge and tunnel); otherwise the crossings the journey makes (the Hudson, an MTA crossing, the Manhattan congestion charge, the Delaware). All-in: tolls, congestion charges, airport parking and gratuity. Never below $150.
4. **Within the owner's calculator:** every journey's price, what clients pay while the offer runs, stays between 80% and 100% of the owner's County Midpoint calculator ($160 + $2.90 a road mile for the first 25 miles + $4.80 a mile after, rounded to $5): raised to the band where the formula falls below it, lowered to it where the formula rises above. Inside the band the formula decides.
5. **No cost floor:** the price is the market's, and a discount takes off what it says.
6. **Introductory rate:** 10% off the regular price (rounded down to $5) until January 31, 2027. Active. The formula gives the price clients pay while it runs; the regular price is that price ÷ 0.90, rounded up to $5, and clients pay it once the offer ends.
7. **A friend's first-ride discount** (Celeste Stars referrals) doesn't stack on the introductory offer (the friend gets only what their discount adds beyond it).
8. **By the hour:** $150/hour all-in during the offer, regular $170/hour, 3-hour minimum.
9. Journeys that commit the car for more than 8 hours are quoted personally, as before.

## 2. Examples

Uber's prices as read (Sunday morning; Tuesday rush hour; Wednesday before dawn), its typical price, and ours from the same address (one price both ways, before the introductory offer). The Princeton area is one area: Uber's prices there jump from pickup to pickup in the same minute; ours move only with the miles.

| Journey | Road miles | Uber Sunday | Uber rush | Uber pre-dawn | Uber typical | Ours |
|---|---|---|---|---|---|---|
| Princeton → JFK | 66 | $415 | - | - | $465 | $430 |
| Princeton → Penn Station | 54 | $322 | $454 | - | $359 | $325 |
| Princeton → Newark airport | 41 | $196 | - | - | $220 | $255 |
| Princeton Junction → JFK | 65 | - | $448 | $375 | $420 | $425 |
| Princeton Junction → Penn Station | 53 | - | $386 | $278 | $309 | $320 |
| Princeton Junction → Newark airport | 40 | - | $262 | $220 | $248 | $255 |
| Plainsboro → JFK | 62 | - | $317 | $274 | $306 | $415 |
| Plainsboro → Penn Station | 50 | - | $281 | $232 | $257 | $305 |
| Plainsboro → Newark airport | 38 | - | $228 | $212 | $239 | $240 |
| Lawrenceville → JFK | 67 | - | $460 | $426 | $478 | $435 |
| Lawrenceville → Penn Station | 55 | - | $420 | $322 | $359 | $335 |
| Lawrenceville → Newark airport | 42 | - | $290 | $238 | $268 | $265 |
| East Brunswick → JFK | 52 | - | $357 | $332 | $372 | $360 |
| Paterson → JFK | 35 | - | $211 | $173 | $192 | $270 |
| Morristown → JFK | 48 | $402 | $416 | - | $451 | $345 |
| Morristown → Newark airport | 22 | $155 | - | - | $175 | $180 |
| White Plains → JFK | 31 | $141 | $189 | - | $160 | $210 |
| White Plains → LaGuardia | 24 | $124 | $154 | - | $141 | $185 |
| Garden City → JFK | 14 | $107 | $121 | - | $123 | $160 |
| Stamford → LaGuardia | 31 | $157 | $185 | - | $179 | $215 |

With no exact address, a county is priced at its center: Mercer County → JFK $465, Middlesex County → JFK $350, Morris County → JFK $380, Westchester County, NY → LaGuardia $200.

## 3. Before and after, on every route booked online

1816 journeys (every route into or out of New York City, each direction on its own). Before = the previous formula (2026-12-08-one-formula): $160 + $2.90 per road mile for the first 25 miles + $4.80 after, or the cost floor where that was higher.

- **Regular prices:** 235 go up, 1577 go down, 4 stay the same; median change -13% (from -72% to +17%).
- **What riders pay during the introductory rate:** median change -22% (from -75% to +16%).

Levers, all in `data.PRICING`: the formula (`tariff`: each region's base, rates per mile and airport amounts, the shore and Manhattan factors, the minimum), the area levels (`tested_trips`: `spread_mi`, how far a reading reaches; `formula_weight`, how much the corrected formula counts; `rush_only_weight`, how much a trip read only at rush hour counts; `off_tolerance`, how far out of line a reading may be before it counts less), the band around the owner's calculator (`calculator`: its rates and `band`) and the introductory offer (`introductory`).

### Largest decreases

| Journey | Road miles | Tolls | Before | After | Change |
|---|---|---|---|---|---|
| Philadelphia (PHL) → Gloucester | 14 | $6 | $650 | $180 | -72% |
| Gloucester → Philadelphia (PHL) | 14 | $6 | $600 | $180 | -70% |
| Philadelphia (PHL) → Camden | 17 | $6 | $630 | $190 | -70% |
| Gloucester → Philadelphia | 18 | $6 | $590 | $190 | -68% |
| Philadelphia → Gloucester | 18 | $6 | $590 | $190 | -68% |
| Cumberland → Salem | 29 | $0 | $690 | $225 | -67% |
| Salem → Cumberland | 29 | $0 | $690 | $225 | -67% |
| Camden → Philadelphia (PHL) | 17 | $6 | $580 | $190 | -67% |
| Camden → Philadelphia | 11 | $6 | $545 | $180 | -67% |
| Philadelphia → Camden | 11 | $6 | $545 | $180 | -67% |

### Largest increases

| Journey | Road miles | Tolls | Before | After | Change |
|---|---|---|---|---|---|
| Westchester → Ocean | 103 | $17 | $580 | $680 | +17% |
| Ocean → Westchester | 103 | $17 | $580 | $680 | +17% |
| Atlantic → Rockland | 142 | $24 | $755 | $885 | +17% |
| Atlantic → Westchester (HPN) | 149 | $17 | $790 | $925 | +17% |
| Fairfield County → Atlantic | 155 | $24 | $820 | $960 | +17% |
| Atlantic → Fairfield County | 155 | $24 | $820 | $960 | +17% |
| Atlantic → Bronx | 130 | $17 | $705 | $825 | +17% |
| Bronx → Atlantic | 130 | $17 | $705 | $825 | +17% |
| Nassau → Atlantic | 137 | $24 | $735 | $860 | +17% |
| Atlantic → Nassau | 137 | $24 | $735 | $860 | +17% |

## 4. Popular journeys

| Journey | Before | After | Introductory rate before | Introductory rate after | Tolls |
|---|---|---|---|---|---|
| Manhattan → JFK | $230 | $190 | $230 | $170 | $14 |
| Manhattan → Newark (EWR) | $210 | $190 | $205 | $170 | $23 |
| Teterboro → Manhattan | $220 | $180 | $220 | $160 | $23 |
| Manhattan → LaGuardia | $190 | $175 | $170 | $155 | $14 |
| Bergen → JFK | $290 | $275 | $290 | $245 | $24 |
| Newark (EWR) → Manhattan | $245 | $190 | $245 | $170 | $23 |
| Hudson → Manhattan | $195 | $170 | $175 | $150 | $23 |
| Brooklyn → Newark (EWR) | $235 | $190 | $235 | $170 | $24 |
| Essex → LaGuardia | $260 | $265 | $260 | $235 | $24 |
| Manhattan → Philadelphia | $565 | $595 | $560 | $535 | $29 |

## 5. Every commuter county to and from the city

One price both ways, with the price before in brackets (to the city / from the city). All of these book online. Miles are road miles to Manhattan (Midtown).

### New Jersey

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Hudson County | 8 | $170 ($195 / $195) | $250 ($265 / $310) | $235 ($215 / $255) |
| Bergen County | 14 | $180 ($210 / $210) | $275 ($290 / $340) | $235 ($225 / $275) |
| Essex County | 19 | $195 ($220 / $220) | $300 ($315 / $365) | $265 ($260 / $310) |
| Union County | 24 | $225 ($235 / $245) | $315 ($335 / $385) | $290 ($290 / $340) |
| Passaic County | 21 | $200 ($225 / $225) | $320 ($330 / $375) | $265 ($265 / $315) |
| Morris County | 34 | $280 ($285 / $295) | $380 ($385 / $440) | $340 ($335 / $385) |
| Sussex County | 55 | $335 ($385 / $395) | $495 ($480 / $535) | $445 ($425 / $485) |
| Warren County | 62 | $370 ($415 / $425) | $525 ($505 / $560) | $495 ($460 / $515) |
| Middlesex County | 36 | $260 ($295 / $305) | $350 ($380 / $430) | $350 ($345 / $400) |
| Somerset County | 44 | $290 ($335 / $345) | $415 ($425 / $475) | $395 ($380 / $435) |
| Monmouth County | 54 | $415 ($370 / $370) | $445 ($395 / $435) | $445 ($395 / $415) |
| Mercer County | 58 | $375 ($395 / $405) | $465 ($475 / $525) | $470 ($440 / $495) |
| Hunterdon County | 59 | $360 ($400 / $410) | $485 ($485 / $540) | $475 ($445 / $505) |
| Ocean County | 79 | $545 ($475 / $475) | $580 ($500 / $550) | $580 ($500 / $530) |
| Burlington County | 87 | $475 ($510 / $520) | $610 ($575 / $630) | $625 ($550 / $605) |
| Camden County | 94 | $510 ($540 / $545) | $640 ($605 / $660) | $650 ($575 / $635) |
| Gloucester County | 106 | $560 ($600 / $605) | $685 ($660 / $720) | $700 ($635 / $695) |
| Cumberland County | 122 | $720 ($670 / $675) | $780 ($725 / $785) | $810 ($700 / $765) |
| Salem County | 128 | $730 ($695 / $700) | $815 ($755 / on request) | $825 ($730 / $790) |
| Atlantic County | 121 | $775 ($665 / $665) | $800 ($690 / $735) | $800 ($690 / $720) |
| Cape May County | 152 | $940 ($810 / $810) | $970 ($835 / on request) | $970 ($835 / on request) |

### Long Island

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Nassau County (Long Island), NY | 22 | $200 ($245 / $255) | $200 ($265 / $315) | $200 ($245 / $295) |
| Suffolk County (Long Island), NY | 50 | $320 ($370 / $385) | $295 ($400 / $450) | $290 ($370 / $425) |
| The Hamptons & East End, NY | 95 | $515 ($570 / $580) | $480 ($585 / $645) | $495 ($560 / $620) |

### Westchester & Hudson Valley

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Westchester County, NY | 30 | $230 ($250 / $260) | $230 ($330 / $380) | $200 ($270 / $325) |
| Rockland County, NY | 30 | $235 ($270 / $280) | $280 ($350 / $400) | $230 ($285 / $340) |
| Putnam County, NY | 59 | $360 ($385 / $400) | $380 ($465 / $520) | $340 ($410 / $470) |
| Orange County, NY | 58 | $350 ($400 / $410) | $410 ($475 / $530) | $360 ($415 / $470) |
| Dutchess County, NY | 78 | $435 ($465 / $470) | $475 ($540 / $595) | $425 ($485 / $545) |
| Ulster County, NY | 88 | $480 ($515 / $525) | $525 ($580 / $640) | $475 ($520 / $580) |

### Connecticut

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Fairfield County, CT | 39 | $270 ($315 / $325) | $270 ($365 / $415) | $245 ($315 / $370) |
| New Haven County, CT | 79 | $440 ($495 / $495) | $425 ($525 / $580) | $420 ($485 / $540) |
| Litchfield County, CT | 95 | $510 ($545 / $550) | $520 ($590 / $650) | $490 ($540 / $600) |

## 6. Beside Uber Black SUV (for comparison only)

Uber's published monthly averages (checked 2026-11-23, `benchmarks/uber_routes.json`), the trip starting outside New York City, plus a 20% tip (ours includes gratuity). Not used to set any price. Our regular price is -37% to +17% from it (median -17%).

| Journey | Uber Black SUV + tip | Our regular price | Gap |
|---|---|---|---|
| Newark (EWR) → Manhattan | $270 | $190 | -37% |
| JFK → Manhattan | $257 | $190 | -34% |
| Mercer → JFK | $448 | $465 | -7% |
| Middlesex → JFK | $378 | $350 | -17% |
| Morris → JFK | $422 | $380 | -19% |
| Nassau → JFK | $158 | $200 | +14% |
| New Haven → JFK | $409 | $425 | -7% |
| Rockland → JFK | $352 | $280 | -29% |
| Somerset → JFK | $433 | $415 | -14% |
| Suffolk → JFK | $293 | $295 | -10% |
| Union → JFK | $350 | $315 | -20% |
| Westchester → JFK | $311 | $230 | -34% |
| LaGuardia → Manhattan | $194 | $175 | -20% |
| Fairfield County → JFK | $288 | $270 | -17% |
| Fairfield County → Manhattan | $241 | $270 | -0% |
| Bergen → JFK | $288 | $275 | -15% |
| Bergen → Manhattan | $174 | $180 | -8% |
| Essex → Manhattan | $155 | $195 | +13% |
| Hudson → JFK | $293 | $250 | -23% |
| Hudson → Manhattan | $128 | $170 | +17% |
| Mercer → Manhattan | $389 | $375 | -14% |
| Middlesex → Manhattan | $311 | $260 | -26% |
| Monmouth → Manhattan | $414 | $415 | -11% |
| Morris → Manhattan | $293 | $280 | -15% |
| Nassau → Manhattan | $257 | $200 | -30% |
| New Haven → Manhattan | $409 | $440 | -4% |
| Rockland → Manhattan | $277 | $235 | -24% |
| Suffolk → Manhattan | $365 | $320 | -22% |
| Union → Manhattan | $264 | $225 | -24% |
| Westchester → Manhattan | $228 | $230 | -10% |
| Dutchess → JFK | $555 | $475 | -23% |

## 7. Beside chauffeur services on the same journeys

All-in = what the client pays door to door: fare + tolls + fees + a 20% gratuity where the operator does not include one.

| Journey | Competitor | Their all-in | Our regular price | Gap | Source, checked |
|---|---|---|---|---|---|
| Manhattan → LaGuardia (Midtown) | Detailed Drivers (Escalade ESV) | $210 | $175 | -26% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → JFK (Midtown) | Detailed Drivers (Escalade ESV) | $270 | $190 | -37% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → Newark (EWR) (Midtown) | Detailed Drivers (Escalade ESV) | $260 | $190 | -35% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → Teterboro (Midtown) | Detailed Drivers (Escalade ESV) | $240 | $180 | -33% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → Nassau (Garden City) | Detailed Drivers (Escalade ESV) | $300 | $200 | -40% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| Nassau → JFK (Garden City) | Detailed Drivers (Escalade ESV) | $290 | $200 | -38% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| Nassau → LaGuardia (Garden City) | Detailed Drivers (Escalade ESV) | $300 | $200 | -40% | detaileddrivers.com/locations/long-island/airport-transfer, 2026-11-22 |
| Manhattan → Suffolk (Hauppauge) | Detailed Drivers (Escalade ESV) | $500 | $320 | -43% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| Suffolk → JFK (Hauppauge) | Detailed Drivers (Escalade ESV) | $460 | $295 | -42% | detaileddrivers.com/locations/long-island/airport-transfer, 2026-11-22 |
| Manhattan → The Hamptons (the Hamptons) | Detailed Drivers (Escalade ESV) | $810 | $515 | -43% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| The Hamptons → JFK (Southampton to Montauk, from) | Detailed Drivers (Escalade ESV) | $750 | $480 | -43% | detaileddrivers.com/guides/jfk-car-service-cost, 2026-11-22 |
| Westchester → LaGuardia (White Plains) | Detailed Drivers (Escalade ESV) | $290 | $200 | -38% | detaileddrivers.com/locations/westchester/airport-transfer, 2026-11-22 |
| Westchester → JFK (White Plains) | Detailed Drivers (Escalade ESV) | $360 | $230 | -43% | detaileddrivers.com/locations/westchester/airport-transfer, 2026-11-22 |
| Westchester (HPN) → Manhattan (Midtown) | Detailed Drivers (Escalade ESV) | $380 | $245 | -42% | detaileddrivers.com/locations/new-york/airport-transfer/hpn-westchester-county-airport, 2026-11-22 |
| Fairfield County → JFK (Greenwich, from) | Detailed Drivers (Escalade ESV) | $430 | $270 | -44% | detaileddrivers.com/guides/jfk-car-service-cost, 2026-11-22 |
| New Haven → Manhattan (New Haven) | Detailed Drivers (Escalade ESV) | $700 | $440 | -44% | detaileddrivers.com/locations/connecticut/new-haven, 2026-11-22 |
| New Haven → JFK (New Haven) | Detailed Drivers (Escalade ESV) | $680 | $425 | -44% | detaileddrivers.com/locations/connecticut/new-haven, 2026-11-22 |
| New Haven → LaGuardia (New Haven) | Detailed Drivers (Escalade ESV) | $650 | $420 | -42% | detaileddrivers.com/locations/connecticut/new-haven, 2026-11-22 |
| Hudson → JFK (Jersey City / Newark, from) | Detailed Drivers (Escalade ESV) | $320 | $250 | -30% | detaileddrivers.com/guides/jfk-car-service-cost, 2026-11-22 |
| Manhattan → LaGuardia | NYC Lux Ride (Escalade ESV) | $228 | $175 | -32% | nycluxride.com/rates: $190 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → JFK | NYC Lux Ride (Escalade ESV) | $264 | $190 | -36% | nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → Newark (EWR) | NYC Lux Ride (Escalade ESV) | $264 | $190 | -36% | nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → Teterboro | NYC Lux Ride (Escalade ESV) | $264 | $180 | -39% | nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → LaGuardia | Gotham Ride (Business SUV) | $270 | $175 | -43% | gothamride.com/car-service-rates-nyc: incl. tolls and gratuity, 2026-11-22 |
| Manhattan → JFK | Gotham Ride (Business SUV) | $286 | $190 | -41% | gothamride.com/car-service-rates-nyc: incl. tolls and gratuity, 2026-11-22 |
| Manhattan → Newark (EWR) | Gotham Ride (Business SUV) | $296 | $190 | -43% | gothamride.com/car-service-rates-nyc: incl. tolls and gratuity, 2026-11-22 |
| Manhattan → LaGuardia | Uber Black SUV (average) | $195 | $175 | -21% | gothamride.com/blog/black-car-vs-uber-black-nyc: $162 + 20% tip, 2026-11-22 |
| Manhattan → Newark (EWR) | Uber Black SUV (average) | $262 | $190 | -35% | gothamride.com/blog/black-car-vs-uber-black-nyc: $218 + 20% tip, 2026-11-22 |
| Bergen → JFK (Hackensack) | Air Brook (SUV) | $365 | $275 | -33% | airbrook.com/service-area/jfk-airport-car-service: from $284.40 + 20% + ~$24 tolls, 2026-11-22 |
| Bergen → LaGuardia (Rochelle Park) | Air Brook (SUV) | $350 | $235 | -40% | airbrook.com: from $272.72 + 20% + ~$24 tolls, 2026-11-22 |
| Bergen → Manhattan (Rochelle Park) | Air Brook (SUV) | $310 | $180 | -48% | airbrook.com: from $239.68 + 20% + ~$23 tolls and congestion charge, 2026-11-22 |
| Essex → JFK (Newark) | Air Brook (SUV) | $345 | $300 | -22% | airbrook.com/service-area/jfk-airport-car-service: from $274.80 + 20% + ~$17 tolls, 2026-11-22 |
| Rockland → JFK (Nanuet) | Air Brook (SUV) | $375 | $280 | -33% | airbrook.com/service-area/jfk-airport-car-service: from $302.25 + 20% + ~$13 tolls, 2026-11-22 |
| Mercer → JFK (Princeton) | Princeton Car Service (Luxury SUV, from) | $413 + gratuity if not included | $465 | +0% | princetoncarservice.com/princeton-to-jfk-airport: Escalade / Denali / Suburban from $413, 2026-11-23 |
| Mercer → JFK (Princeton) | Islip Limo (SUV) | $428 + extras marked * | $465 | -3% | isliplimocarservice.com/service-area/princeton-car-service: JFK to Princeton SUV $428*, 2026-11-23 |
| Mercer → JFK (Princeton → JFK only) | Uber Premier (sedan, owner's app check) | $360 | $465 | +15% | Uber app, Princeton to JFK: Premier $300 + 20% tip; Uber shows no Black SUV from Princeton, 2026-11-23 |
| The Hamptons → Manhattan | Wheely (Business SUV) | $700 + tolls, taxes, fees | $515 | -34% | wheely.com/en/essentials/the-hamptons-by-wheely: $700 excl. taxes, regulatory fees, tolls, 2026-11-22 |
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
