# Pricing plan — Celeste Luxury Limo

Version `2026-12-16-halfway`. **Awaiting owner approval** — the site shows prices as estimates until `PRICING['approved']` is True.

## 1. How every price is set

In the server's quote code (`app/domain/rates.py`), for every route and every exact address. One price at any hour, any day: halfway between Uber Premier SUV's calm price and its rush-hour price (Uber's rush price runs 20-46% above its calm one into New York). From 320 prices the owner read off the Uber app (Sunday December 13, 2026 in the morning, calm; Tuesday December 15 at 5:30-6 pm, rush; before promotions and tip): 262 trips from 73 pickups in New Jersey, on Long Island, in Westchester and in Connecticut to Penn Station, JFK, LaGuardia, Newark and Philadelphia airport, and across New Jersey.

1. **The tested towns** (`benchmarks/tested_trips.json`, `tools/tested_trips.py`): from an exact address within 2 miles of where a trip was read, to the same drop-off, the price is that trip's halfway price, whatever the address's own miles (the nearest tested pickup decides). From 2 to 4 miles out the formula is moved part of the way toward it. The same both ways.
2. **Every other journey, the formula:** in New Jersey and Pennsylvania (and between two airports) $28 + $6.80 a road mile for the first 15 miles and $3.90 after, + $89 JFK, $89 LaGuardia, $8 Newark (EWR), $8 Westchester (HPN), $7 Philadelphia (PHL) for a trip to or from that airport; in New York, the city included, and Connecticut $56 + $2.65 a road mile, + $22 Newark (EWR), $22 Westchester (HPN) for a trip to or from that airport. Passenger road miles, the journey itself (Google's for an exact address). x 1.3 where any place of the journey is on the Jersey Shore (Monmouth, Ocean, Atlantic, Cape May); x 1.1 where any place is in Manhattan and neither end is a commercial airport. + the journey's tolls, rounded up to the next $5. The same both ways. The formula alone is 12% from the tested trips' prices on average, within 10% on 53% of them and within 15% on 68%.
3. **Tolls:** Google's toll estimate for the route at E-ZPass rates where the pickup and drop-off are exact addresses (the Turnpike, the Parkway, the Atlantic City Expressway, every bridge and tunnel); otherwise the crossings the journey makes (the Hudson, an MTA crossing, the Manhattan congestion charge, the Delaware). All-in: tolls, congestion charges, airport parking and gratuity.
4. **No cost floor:** the price is the market's, and a discount takes off what it says.
5. **Introductory rate:** 10% off (rounded down to $5) until January 31, 2027. Active.
6. **A friend's first-ride discount** (Celeste Stars referrals) doesn't stack on the introductory offer (the friend gets only what their discount adds beyond it).
7. **By the hour:** $150/hour all-in, 3-hour minimum (unchanged).
8. Journeys that commit the car for more than 8 hours are quoted personally, as before.

## 2. Examples

- Morristown → JFK: Uber calm $402, rush $416 → **$410** both ways. Morris County as a whole, no exact address (the formula): $370.
- Morristown → Newark (EWR): Uber calm $155, rush not read → **$145** both ways. Morris County as a whole, no exact address (the formula): $175.
- Princeton → JFK: Uber calm $415, rush not read → **$455** both ways. Mercer County as a whole, no exact address (the formula): $430.
- Princeton → Newark (EWR): Uber calm $196, rush not read → **$185** both ways. Mercer County as a whole, no exact address (the formula): $260.

## 3. Before and after, on every route booked online

583 journeys (every route into or out of New York City, each direction on its own). Before = the previous formula (2026-12-08-one-formula): $160 + $2.90 per road mile for the first 25 miles + $4.80 after, or the cost floor where that was higher.

- **Regular prices:** 59 go up, 519 go down, 5 stay the same; median change -26% (from -67% to +37%).
- **What riders pay during the introductory rate:** median change -34% (from -71% to +33%).

Levers, all in `data.PRICING`: the formula (`tariff`: each region's base, rates per mile and airport amounts, the shore and Manhattan factors, the minimum), the tested trips (`tested_trips`: how far a tested town reaches) and the introductory offer (`introductory`).

### Largest decreases

| Journey | Road miles | Tolls | Before | After | Change |
|---|---|---|---|---|---|
| JFK → Queens | 10 | $8 | $275 | $90 | -67% |
| JFK → Brooklyn | 14 | $8 | $275 | $100 | -64% |
| LaGuardia → Westchester | 20 | $8 | $325 | $120 | -63% |
| LaGuardia → Bronx | 8 | $8 | $230 | $85 | -63% |
| LaGuardia → Queens | 8 | $8 | $240 | $90 | -62% |
| JFK → Nassau | 20 | $8 | $315 | $120 | -62% |
| JFK → Westchester | 30 | $8 | $380 | $145 | -62% |
| Queens → JFK | 10 | $8 | $230 | $90 | -61% |
| JFK → Bronx | 21 | $8 | $300 | $120 | -60% |
| JFK → Staten Island | 27 | $8 | $335 | $135 | -60% |

### Largest increases

| Journey | Road miles | Tolls | Before | After | Change |
|---|---|---|---|---|---|
| Monmouth → LaGuardia | 60 | $24 | $395 | $540 | +37% |
| Monmouth → JFK | 60 | $24 | $395 | $540 | +37% |
| Ocean → LaGuardia | 85 | $24 | $500 | $665 | +33% |
| Ocean → JFK | 85 | $24 | $500 | $665 | +33% |
| LaGuardia → Monmouth | 60 | $24 | $415 | $540 | +30% |
| Atlantic → LaGuardia | 127 | $24 | $690 | $880 | +28% |
| Atlantic → JFK | 127 | $24 | $690 | $880 | +28% |
| LaGuardia → Ocean | 85 | $24 | $530 | $665 | +25% |
| Cape May → JFK | 158 | $24 | $835 | $1,040 | +25% |
| JFK → Monmouth | 60 | $24 | $435 | $540 | +24% |

## 4. Popular journeys

| Journey | Before | After | Introductory rate before | Introductory rate after | Tolls |
|---|---|---|---|---|---|
| Manhattan → JFK | $230 | $120 | $230 | $105 | $14 |
| Manhattan → Newark (EWR) | $210 | $145 | $205 | $130 | $23 |
| Teterboro → Manhattan | $220 | $145 | $220 | $130 | $23 |
| Manhattan → LaGuardia | $190 | $100 | $170 | $90 | $14 |
| Bergen → JFK | $290 | $300 | $290 | $270 | $24 |
| Newark (EWR) → Manhattan | $245 | $145 | $245 | $130 | $23 |
| Hudson → Manhattan | $195 | $120 | $175 | $105 | $23 |
| Brooklyn → Newark (EWR) | $235 | $150 | $235 | $135 | $24 |
| Essex → LaGuardia | $260 | $285 | $260 | $255 | $24 |
| Manhattan → Philadelphia | $565 | $535 | $560 | $480 | $29 |

## 5. Every commuter county to and from the city

One price both ways, with the price before in brackets (to the city / from the city). All of these book online. Miles are road miles to Manhattan (Midtown).

### New Jersey

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Hudson County | 8 | $120 ($195 / $195) | $275 ($265 / $310) | $250 ($215 / $255) |
| Bergen County | 14 | $165 ($210 / $210) | $300 ($290 / $340) | $255 ($225 / $275) |
| Essex County | 19 | $185 ($220 / $220) | $315 ($315 / $365) | $285 ($260 / $310) |
| Union County | 24 | $210 ($235 / $245) | $325 ($335 / $385) | $310 ($290 / $340) |
| Passaic County | 21 | $195 ($225 / $225) | $330 ($330 / $375) | $285 ($265 / $315) |
| Morris County | 34 | $250 ($285 / $295) | $370 ($385 / $440) | $340 ($335 / $385) |
| Sussex County | 55 | $340 ($385 / $395) | $460 ($480 / $535) | $420 ($425 / $485) |
| Warren County | 62 | $370 ($415 / $425) | $480 ($505 / $560) | $455 ($460 / $515) |
| Middlesex County | 36 | $255 ($295 / $305) | $350 ($380 / $430) | $350 ($345 / $400) |
| Somerset County | 44 | $290 ($335 / $345) | $395 ($425 / $475) | $385 ($380 / $435) |
| Monmouth County | 54 | $430 ($370 / $370) | $540 ($395 / $435) | $540 ($395 / $415) |
| Mercer County | 58 | $350 ($395 / $405) | $430 ($475 / $525) | $435 ($440 / $495) |
| Hunterdon County | 59 | $355 ($400 / $410) | $455 ($485 / $540) | $445 ($445 / $505) |
| Ocean County | 79 | $570 ($475 / $475) | $665 ($500 / $550) | $665 ($500 / $530) |
| Burlington County | 87 | $480 ($510 / $520) | $540 ($575 / $630) | $550 ($550 / $605) |
| Camden County | 94 | $505 ($540 / $545) | $565 ($605 / $660) | $575 ($575 / $635) |
| Gloucester County | 106 | $560 ($600 / $605) | $615 ($660 / $720) | $625 ($635 / $695) |
| Cumberland County | 122 | $630 ($670 / $675) | $665 ($725 / $785) | $685 ($700 / $765) |
| Salem County | 128 | $655 ($695 / $700) | $700 ($755 / on request) | $710 ($730 / $790) |
| Atlantic County | 121 | $800 ($665 / $665) | $880 ($690 / $735) | $880 ($690 / $720) |
| Cape May County | 152 | $975 ($810 / $810) | $1,040 ($835 / on request) | $1,035 ($835 / on request) |

### Long Island

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Nassau County (Long Island), NY | 22 | $140 ($245 / $255) | $120 ($265 / $315) | $125 ($245 / $295) |
| Suffolk County (Long Island), NY | 50 | $225 ($370 / $385) | $185 ($400 / $450) | $180 ($370 / $425) |
| The Hamptons & East End, NY | 95 | $355 ($570 / $580) | $300 ($585 / $645) | $310 ($560 / $620) |

### Westchester & Hudson Valley

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Westchester County, NY | 30 | $155 ($250 / $260) | $145 ($330 / $380) | $120 ($270 / $325) |
| Rockland County, NY | 30 | $165 ($270 / $280) | $175 ($350 / $400) | $145 ($285 / $340) |
| Putnam County, NY | 59 | $245 ($385 / $400) | $240 ($465 / $520) | $215 ($410 / $470) |
| Orange County, NY | 58 | $245 ($400 / $410) | $255 ($475 / $530) | $220 ($415 / $470) |
| Dutchess County, NY | 78 | $295 ($465 / $470) | $295 ($540 / $595) | $265 ($485 / $545) |
| Ulster County, NY | 88 | $335 ($515 / $525) | $325 ($580 / $640) | $295 ($520 / $580) |

### Connecticut

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Fairfield County, CT | 39 | $190 ($315 / $325) | $170 ($365 / $415) | $155 ($315 / $370) |
| New Haven County, CT | 79 | $310 ($495 / $495) | $265 ($525 / $580) | $260 ($485 / $540) |
| Litchfield County, CT | 95 | $355 ($545 / $550) | $325 ($590 / $650) | $305 ($540 / $600) |

## 6. Beside Uber Black SUV (for comparison only)

Uber's published monthly averages (checked 2026-11-23, `benchmarks/uber_routes.json`), the trip starting outside New York City, plus a 20% tip (ours includes gratuity). Not used to set any price. Our regular price is -53% to +19% from it (median -21%).

| Journey | Uber Black SUV + tip | Our regular price | Gap |
|---|---|---|---|
| Newark (EWR) → Manhattan | $270 | $145 | -46% |
| JFK → Manhattan | $257 | $120 | -53% |
| Mercer → JFK | $448 | $430 | -4% |
| Middlesex → JFK | $378 | $350 | -7% |
| Morris → JFK | $422 | $370 | -12% |
| Nassau → JFK | $158 | $120 | -24% |
| New Haven → JFK | $409 | $265 | -35% |
| Rockland → JFK | $352 | $175 | -50% |
| Somerset → JFK | $433 | $395 | -9% |
| Suffolk → JFK | $293 | $185 | -37% |
| Union → JFK | $350 | $325 | -7% |
| Westchester → JFK | $311 | $145 | -53% |
| LaGuardia → Manhattan | $194 | $100 | -49% |
| Fairfield County → JFK | $288 | $170 | -41% |
| Fairfield County → Manhattan | $241 | $190 | -21% |
| Bergen → JFK | $288 | $300 | +4% |
| Bergen → Manhattan | $174 | $165 | -5% |
| Essex → Manhattan | $155 | $185 | +19% |
| Hudson → JFK | $293 | $275 | -6% |
| Hudson → Manhattan | $128 | $120 | -7% |
| Mercer → Manhattan | $389 | $350 | -10% |
| Middlesex → Manhattan | $311 | $255 | -18% |
| Monmouth → Manhattan | $414 | $430 | +4% |
| Morris → Manhattan | $293 | $250 | -15% |
| Nassau → Manhattan | $257 | $140 | -45% |
| New Haven → Manhattan | $409 | $310 | -24% |
| Rockland → Manhattan | $277 | $165 | -40% |
| Suffolk → Manhattan | $365 | $225 | -38% |
| Union → Manhattan | $264 | $210 | -21% |
| Westchester → Manhattan | $228 | $155 | -32% |
| Dutchess → JFK | $555 | $295 | -47% |

## 7. Beside chauffeur services on the same journeys

All-in = what the client pays door to door: fare + tolls + fees + a 20% gratuity where the operator does not include one.

| Journey | Competitor | Their all-in | Our regular price | Gap | Source, checked |
|---|---|---|---|---|---|
| Manhattan → LaGuardia (Midtown) | Detailed Drivers (Escalade ESV) | $210 | $100 | -52% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → JFK (Midtown) | Detailed Drivers (Escalade ESV) | $270 | $120 | -56% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → Newark (EWR) (Midtown) | Detailed Drivers (Escalade ESV) | $260 | $145 | -44% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → Teterboro (Midtown) | Detailed Drivers (Escalade ESV) | $240 | $145 | -40% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → Nassau (Garden City) | Detailed Drivers (Escalade ESV) | $300 | $140 | -53% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| Nassau → JFK (Garden City) | Detailed Drivers (Escalade ESV) | $290 | $120 | -59% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| Nassau → LaGuardia (Garden City) | Detailed Drivers (Escalade ESV) | $300 | $125 | -58% | detaileddrivers.com/locations/long-island/airport-transfer, 2026-11-22 |
| Manhattan → Suffolk (Hauppauge) | Detailed Drivers (Escalade ESV) | $500 | $225 | -55% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| Suffolk → JFK (Hauppauge) | Detailed Drivers (Escalade ESV) | $460 | $185 | -60% | detaileddrivers.com/locations/long-island/airport-transfer, 2026-11-22 |
| Manhattan → The Hamptons (the Hamptons) | Detailed Drivers (Escalade ESV) | $810 | $355 | -56% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| The Hamptons → JFK (Southampton to Montauk, from) | Detailed Drivers (Escalade ESV) | $750 | $300 | -60% | detaileddrivers.com/guides/jfk-car-service-cost, 2026-11-22 |
| Westchester → LaGuardia (White Plains) | Detailed Drivers (Escalade ESV) | $290 | $120 | -59% | detaileddrivers.com/locations/westchester/airport-transfer, 2026-11-22 |
| Westchester → JFK (White Plains) | Detailed Drivers (Escalade ESV) | $360 | $145 | -60% | detaileddrivers.com/locations/westchester/airport-transfer, 2026-11-22 |
| Westchester (HPN) → Manhattan (Midtown) | Detailed Drivers (Escalade ESV) | $380 | $175 | -54% | detaileddrivers.com/locations/new-york/airport-transfer/hpn-westchester-county-airport, 2026-11-22 |
| Fairfield County → JFK (Greenwich, from) | Detailed Drivers (Escalade ESV) | $430 | $170 | -60% | detaileddrivers.com/guides/jfk-car-service-cost, 2026-11-22 |
| New Haven → Manhattan (New Haven) | Detailed Drivers (Escalade ESV) | $700 | $310 | -56% | detaileddrivers.com/locations/connecticut/new-haven, 2026-11-22 |
| New Haven → JFK (New Haven) | Detailed Drivers (Escalade ESV) | $680 | $265 | -61% | detaileddrivers.com/locations/connecticut/new-haven, 2026-11-22 |
| New Haven → LaGuardia (New Haven) | Detailed Drivers (Escalade ESV) | $650 | $260 | -60% | detaileddrivers.com/locations/connecticut/new-haven, 2026-11-22 |
| Hudson → JFK (Jersey City / Newark, from) | Detailed Drivers (Escalade ESV) | $320 | $275 | -14% | detaileddrivers.com/guides/jfk-car-service-cost, 2026-11-22 |
| Manhattan → LaGuardia | NYC Lux Ride (Escalade ESV) | $228 | $100 | -56% | nycluxride.com/rates: $190 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → JFK | NYC Lux Ride (Escalade ESV) | $264 | $120 | -55% | nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → Newark (EWR) | NYC Lux Ride (Escalade ESV) | $264 | $145 | -45% | nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → Teterboro | NYC Lux Ride (Escalade ESV) | $264 | $145 | -45% | nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → LaGuardia | Gotham Ride (Business SUV) | $270 | $100 | -63% | gothamride.com/car-service-rates-nyc: incl. tolls and gratuity, 2026-11-22 |
| Manhattan → JFK | Gotham Ride (Business SUV) | $286 | $120 | -58% | gothamride.com/car-service-rates-nyc: incl. tolls and gratuity, 2026-11-22 |
| Manhattan → Newark (EWR) | Gotham Ride (Business SUV) | $296 | $145 | -51% | gothamride.com/car-service-rates-nyc: incl. tolls and gratuity, 2026-11-22 |
| Manhattan → LaGuardia | Uber Black SUV (average) | $195 | $100 | -49% | gothamride.com/blog/black-car-vs-uber-black-nyc: $162 + 20% tip, 2026-11-22 |
| Manhattan → Newark (EWR) | Uber Black SUV (average) | $262 | $145 | -45% | gothamride.com/blog/black-car-vs-uber-black-nyc: $218 + 20% tip, 2026-11-22 |
| Bergen → JFK (Hackensack) | Air Brook (SUV) | $365 | $300 | -18% | airbrook.com/service-area/jfk-airport-car-service: from $284.40 + 20% + ~$24 tolls, 2026-11-22 |
| Bergen → LaGuardia (Rochelle Park) | Air Brook (SUV) | $350 | $255 | -27% | airbrook.com: from $272.72 + 20% + ~$24 tolls, 2026-11-22 |
| Bergen → Manhattan (Rochelle Park) | Air Brook (SUV) | $310 | $165 | -47% | airbrook.com: from $239.68 + 20% + ~$23 tolls and congestion charge, 2026-11-22 |
| Essex → JFK (Newark) | Air Brook (SUV) | $345 | $315 | -9% | airbrook.com/service-area/jfk-airport-car-service: from $274.80 + 20% + ~$17 tolls, 2026-11-22 |
| Rockland → JFK (Nanuet) | Air Brook (SUV) | $375 | $175 | -53% | airbrook.com/service-area/jfk-airport-car-service: from $302.25 + 20% + ~$13 tolls, 2026-11-22 |
| Mercer → JFK (Princeton) | Princeton Car Service (Luxury SUV, from) | $413 + gratuity if not included | $430 | +4% | princetoncarservice.com/princeton-to-jfk-airport: Escalade / Denali / Suburban from $413, 2026-11-23 |
| Mercer → JFK (Princeton) | Islip Limo (SUV) | $428 + extras marked * | $430 | +0% | isliplimocarservice.com/service-area/princeton-car-service: JFK to Princeton SUV $428*, 2026-11-23 |
| Mercer → JFK (Princeton → JFK only) | Uber Premier (sedan, owner's app check) | $360 | $430 | +19% | Uber app, Princeton to JFK: Premier $300 + 20% tip; Uber shows no Black SUV from Princeton, 2026-11-23 |
| The Hamptons → Manhattan | Wheely (Business SUV) | $700 + tolls, taxes, fees | $355 | -49% | wheely.com/en/essentials/the-hamptons-by-wheely: $700 excl. taxes, regulatory fees, tolls, 2026-11-22 |
| By the hour | Detailed Drivers (Escalade ESV) | $150/h | $150/h | +0% | detaileddrivers.com: $150/h all-in, 3-hour minimum, 2026-11-22 |
| By the hour | Gotham Ride (Business SUV) | $180/h | $150/h | -17% | gothamride.com: from $180/h incl. gratuity, 2-hour minimum, 2026-11-22 |
| By the hour | NYC Executive Car (Escalade ESV) | $144/h | $150/h | +4% | nycexecutivecar.com: $120/h + 20% tip, 2-hour minimum, 2026-11-22 |

**Competitors that publish no prices** (quote or account only):

- **EmpireCLS** — Quote or account only. A flat-rate transfer is billed for the time the vehicle leaves its facility until it returns, plus an $18 airport fee, a fuel surcharge, an administration fee, gratuity, tolls and parking; $20-30 per extra stop; $25 between midnight and 5am. (empirecls.com/faq)
- **Dav El | BostonCoach** — Quote or account only. Flat rates for selected destinations; otherwise billed in 30-minute increments plus a positioning charge at 1.5x the hourly rate, an operating-cost surcharge, an administrative fee, tolls, parking and taxes; waiting $8.25 per 5 minutes. (bostoncoach.com/faq)

## 8. Keeping it current

- Change a lever in `data.PRICING` and run `python3 tools/rate_model.py --write`: this plan, the website and live quotes follow together; the tests check the formula and the offers.
- Add Uber Premier SUV readings to `benchmarks/tested_trips.json` (in a trip's calm or rush list, or a new trip with its road miles and tolls) and run `python3 tools/tested_trips.py`: the tested trips' prices follow; `--check` shows how close the formula sits to them.
- Re-check Uber's route pages (`benchmarks/uber_routes.json`) and the chauffeur competitors in `data.BENCHMARKS` each quarter, to see where we sit.
- Raise prices once a year in January, by a small step tied to real costs, with 30 days' notice. Never change a booked trip. No surge pricing.
