# Pricing plan — Celeste Luxury Limo

Version `2026-12-08-one-formula`. **Awaiting owner approval** — the site shows prices as estimates until `PRICING['approved']` is True.

## 1. How every price is set

From the owner's launch-pricing draft (`docs/design-drafts/celeste-pricing`, December 2026), in the server's quote code (`app/domain/rates.py`). One formula for every route; no county tables, region multipliers or airport exceptions.

1. **Market target:** $160 + $2.90 per road mile for the first 25 miles + $4.80 per mile after (passenger road miles, the journey itself).
2. **Cost floor:** everything the car is committed to — the drive out from Manhattan, waiting at the pickup (45 minutes at an airport, 10 elsewhere), the journey with a traffic allowance, the drop-off and the empty drive back — at $50 per committed hour, + 60¢ per operating mile + tolls and airport parking + $22 fixed per trip, grossed up so card fees (2.9% + 30¢) and a 15% operating margin come on top. Each direction has its own floor, so an airport pickup (the longer wait, parking) can cost more than the drop-off.
3. **The price is whichever is higher, rounded up to the next $5.** All-in: tolls, congestion charges, airport parking and gratuity. Marked ‡ where the floor sets it.
4. **Introductory rate:** up to 10% off (rounded down to $5) until January 31, 2027, never below the cost floor. Where the floor is close it takes off less, and none where the price is the floor; the booking card shows the exact amount before payment. Active.
5. **A friend's first-ride discount** (Celeste Stars referrals) doesn't stack on the introductory offer (the friend gets only what their discount adds beyond it) and never goes below the cost floor. Stars a rider spends are not held to the floor: earlier rides paid for them.
6. **By the hour:** $150/hour all-in, 3-hour minimum (unchanged by this draft).
7. Journeys that commit the car for more than 8 hours are quoted personally, as before.

## 2. The draft's example: Princeton ↔ JFK

- Draft inputs (269 committed minutes, 139.4 operating miles, $38 cash costs): floor **$448.37** → **$450**, as in the draft ($448.37 → $450).
- Live model: 59.2 road miles (the draft says 62.9) → market target $396.54. Floor Princeton → JFK $470.79 (283 min, 148 mi), JFK → Princeton $524.90 (322 min, 148 mi, with the airport wait and parking).
- Price Princeton → JFK **$475**‡ (introductory rate $475); JFK → Princeton **$525**‡ (introductory rate $525).

## 3. Before and after, on every route booked online

581 journeys (every route into or out of New York City, each direction on its own). Before = the previous model (2026-11-23-uber-anchor), which charged the same both ways.

- **Regular prices:** 240 go up, 310 go down, 31 stay the same; median change -2% (from -26% to +57%).
- **What riders pay during the introductory rate:** median change +10% (from -20% to +75%).
- **What sets the price:** the market target on 117 routes, the cost floor on 464.
- **The introductory rate:** the full 10% on 14 routes, less on 95 (the floor is close), none on 472 (the price is the floor).

Levers, all in `data.PRICING`: the floor's rate per committed hour (`floor_hourly_cents`), the margin (`floor_margin`), where repositioning is costed from (`price_reference`), the airport wait and parking, and the market target (`tariff`).

### Largest decreases

| Journey | Road miles | Before | After | Change | Set by |
|---|---|---|---|---|---|
| Manhattan → Newark (EWR) | 16 | $285 | $210 | -26% | formula |
| Somerset → Bronx | 49 | $450 | $370 | -18% | cost floor |
| Bronx → Union | 32 | $340 | $280 | -18% | cost floor |
| Union → Bronx | 32 | $340 | $280 | -18% | cost floor |
| Bronx → Somerset | 49 | $450 | $375 | -17% | cost floor |
| Union → Manhattan | 24 | $280 | $235 | -16% | cost floor |
| Queens → Monmouth | 60 | $475 | $400 | -16% | formula |
| Monmouth → Queens | 60 | $475 | $400 | -16% | formula |
| Bronx → Monmouth | 61 | $485 | $410 | -15% | formula |
| Monmouth → Bronx | 61 | $485 | $410 | -15% | formula |

### Largest increases

| Journey | Road miles | Before | After | Change | Set by |
|---|---|---|---|---|---|
| JFK → Nassau | 20 | $200 | $315 | +57% | cost floor |
| JFK → Queens | 12 | $185 | $275 | +49% | cost floor |
| JFK → Suffolk | 45 | $315 | $450 | +43% | cost floor |
| LaGuardia → Westchester | 20 | $230 | $325 | +41% | cost floor |
| LaGuardia → Fairfield County | 32 | $265 | $370 | +40% | cost floor |
| JFK → Fairfield County | 37 | $300 | $415 | +38% | cost floor |
| Essex → Staten Island | 22 | $175 | $240 | +37% | cost floor |
| Staten Island → Essex | 22 | $175 | $240 | +37% | cost floor |
| LaGuardia → Suffolk | 41 | $315 | $425 | +35% | cost floor |
| JFK → New Haven | 76 | $430 | $580 | +35% | cost floor |

## 4. Popular journeys

| Journey | Before | After | Introductory rate before | Introductory rate after | Market target | Cost floor |
|---|---|---|---|---|---|---|
| Manhattan → JFK | $270 | $230‡ | $240 | $230 (none) | $211.33 | $230 |
| Manhattan → Newark (EWR) | $285 | $210 | $255 | $205 (limited) | $207.56 | $205 |
| Teterboro → Manhattan | $200 | $220‡ | $180 | $220 (none) | $200.03 | $220 |
| Manhattan → LaGuardia | $205 | $190 | $180 | $170 | $189.29 | $170 |
| Bergen → JFK | $300 | $290‡ | $270 | $290 (none) | $247.13 | $290 |
| Newark (EWR) → Manhattan | $285 | $245‡ | $255 | $245 (none) | $207.56 | $245 |
| Hudson → Manhattan | $145 | $195 | $130 | $175 | $190.16 | $155 |
| Brooklyn → Newark (EWR) | $225 | $235‡ | $200 | $235 (none) | $214.45 | $235 |
| Essex → LaGuardia | $250 | $260‡ | $225 | $260 (none) | $232.85 | $260 |
| Manhattan → Philadelphia | $625 | $565 | $560 | $560 (limited) | $560.52 | $560 |

## 5. Every commuter county to and from the city

To the city / from the city, with the price before (the same both ways) in brackets. All of these book online. Miles are road miles to Manhattan (Midtown).

### New Jersey

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Hudson County | 10 | $195 / $195 ($145) | $265‡ / $310‡ ($305) | $215 / $255‡ ($215) |
| Bergen County | 16 | $210 / $210 ($180) | $290‡ / $340‡ ($300) | $225‡ / $275‡ ($215) |
| Essex County | 20 | $220 / $220 ($190) | $315‡ / $365‡ ($290) | $260‡ / $310‡ ($250) |
| Union County | 24 | $235‡ / $245‡ ($280) | $335‡ / $385‡ ($365) | $290‡ / $340‡ ($325) |
| Passaic County | 22 | $225 / $225‡ ($240) | $330‡ / $375‡ ($310) | $265‡ / $315‡ ($260) |
| Morris County | 32 | $285‡ / $295‡ ($305) | $385‡ / $440‡ ($445) | $335‡ / $385‡ ($370) |
| Sussex County | 51 | $385‡ / $395‡ ($400) | $480‡ / $535‡ ($475) | $425‡ / $485‡ ($425) |
| Warren County | 59 | $415‡ / $425‡ ($440) | $505‡ / $560‡ ($505) | $460‡ / $515‡ ($475) |
| Middlesex County | 34 | $295‡ / $305‡ ($325) | $380‡ / $430‡ ($395) | $345‡ / $400‡ ($375) |
| Somerset County | 41 | $335‡ / $345‡ ($395) | $425‡ / $475‡ ($455) | $380‡ / $435‡ ($435) |
| Monmouth County | 53 | $370 / $370 ($435) | $395 / $435‡ ($465) | $395 / $415‡ ($465) |
| Mercer County | 54 | $395‡ / $405‡ ($410) | $475‡ / $525‡ ($470) | $440‡ / $495‡ ($460) |
| Hunterdon County | 55 | $400‡ / $410‡ ($420) | $485‡ / $540‡ ($470) | $445‡ / $505‡ ($455) |
| Ocean County | 75 | $475 / $475 ($525) | $500 / $550‡ ($555) | $500 / $530‡ ($555) |
| Burlington County | 83 | $510 / $520‡ ($565) | $575‡ / $630‡ ($580) | $550‡ / $605‡ ($595) |
| Camden County | 89 | $540 / $545‡ ($600) | $605‡ / $660‡ ($620) | $575‡ / $635‡ ($630) |
| Gloucester County | 101 | $600 / $605‡ ($665) | $660‡ / $720‡ ($680) | $635‡ / $695‡ ($695) |
| Cumberland County | 116 | $670 / $675‡ ($745) | $725‡ / $785‡ ($745) | $700‡ / $765‡ ($770) |
| Salem County | 121 | $695 / $700‡ ($775) | $755‡ / on request‡ ($790) | $730‡ / $790‡ ($805) |
| Atlantic County | 115 | $665 / $665 ($740) | $690 / $735‡ ($770) | $690 / $720‡ ($765) |
| Cape May County | 145 | $810 / $810 ($900) | $835 / on request‡ (on request) | $835 / on request‡ (on request) |

### Long Island

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Nassau County (Long Island), NY | 22 | $245‡ / $255‡ ($270) | $265‡ / $315‡ ($200) | $245‡ / $295‡ ($220) |
| Suffolk County (Long Island), NY | 50 | $370‡ / $385‡ ($385) | $400‡ / $450‡ ($315) | $370‡ / $425‡ ($315) |
| The Hamptons & East End, NY | 95 | $570 / $580‡ ($635) | $585‡ / $645‡ ($570) | $560‡ / $620‡ ($590) |

### Westchester & Hudson Valley

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Westchester County, NY | 29 | $250 / $260‡ ($240) | $330‡ / $380‡ ($325) | $270‡ / $325‡ ($230) |
| Rockland County, NY | 29 | $270‡ / $280‡ ($290) | $350‡ / $400‡ ($370) | $285‡ / $340‡ ($300) |
| Putnam County, NY | 56 | $385‡ / $400‡ ($425) | $465‡ / $520‡ ($455) | $410‡ / $470‡ ($405) |
| Orange County, NY | 54 | $400‡ / $410‡ ($415) | $475‡ / $530‡ ($485) | $415‡ / $470‡ ($420) |
| Dutchess County, NY | 73 | $465 / $470‡ ($530) | $540‡ / $595‡ ($580) | $485‡ / $545‡ ($520) |
| Ulster County, NY | 83 | $515 / $525‡ ($570) | $580‡ / $640‡ ($625) | $520‡ / $580‡ ($565) |

### Connecticut

| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |
|---|---|---|---|---|
| Fairfield County, CT | 37 | $315‡ / $325‡ ($270) | $365‡ / $415‡ ($300) | $315‡ / $370‡ ($265) |
| New Haven County, CT | 79 | $495 / $495‡ ($430) | $525‡ / $580‡ ($430) | $485‡ / $540‡ ($410) |
| Litchfield County, CT | 90 | $545 / $550‡ ($605) | $590‡ / $650‡ ($620) | $540‡ / $600‡ ($580) |

‡ the cost floor sets the price · no mark: the market target

## 6. Beside Uber Black SUV (for comparison only)

Uber's published monthly averages (checked 2026-11-23, `benchmarks/uber_routes.json`), the trip starting outside New York City, plus a 20% tip (ours includes gratuity). Not used to set any price. Our regular price is -11% to +68% from it (median +1%).

| Journey | Uber Black SUV + tip | Our regular price | Gap |
|---|---|---|---|
| Newark (EWR) → Manhattan | $270 | $245‡ | -9% |
| JFK → Manhattan | $257 | $275‡ | +7% |
| Mercer → JFK | $448 | $475‡ | +6% |
| Middlesex → JFK | $378 | $380‡ | +0% |
| Morris → JFK | $422 | $385‡ | -9% |
| Nassau → JFK | $158 | $265‡ | +68% |
| New Haven → JFK | $409 | $525‡ | +28% |
| Rockland → JFK | $352 | $350‡ | -1% |
| Somerset → JFK | $433 | $425‡ | -2% |
| Suffolk → JFK | $293 | $400‡ | +36% |
| Union → JFK | $350 | $335‡ | -4% |
| Westchester → JFK | $311 | $330‡ | +6% |
| LaGuardia → Manhattan | $194 | $215‡ | +11% |
| Fairfield County → JFK | $288 | $365‡ | +27% |
| Fairfield County → Manhattan | $241 | $315‡ | +31% |
| Bergen → JFK | $288 | $290‡ | +1% |
| Bergen → Manhattan | $174 | $210 | +21% |
| Essex → Manhattan | $155 | $220 | +42% |
| Hudson → JFK | $293 | $265‡ | -9% |
| Hudson → Manhattan | $128 | $195 | +52% |
| Mercer → Manhattan | $389 | $395‡ | +2% |
| Middlesex → Manhattan | $311 | $295‡ | -5% |
| Monmouth → Manhattan | $414 | $370 | -11% |
| Morris → Manhattan | $293 | $285‡ | -3% |
| Nassau → Manhattan | $257 | $245‡ | -4% |
| New Haven → Manhattan | $409 | $495 | +21% |
| Rockland → Manhattan | $277 | $270‡ | -3% |
| Suffolk → Manhattan | $365 | $370‡ | +1% |
| Union → Manhattan | $264 | $235‡ | -11% |
| Westchester → Manhattan | $228 | $250 | +10% |
| Dutchess → JFK | $555 | $540‡ | -3% |

## 7. Beside chauffeur services on the same journeys

All-in = what the client pays door to door: fare + tolls + fees + a 20% gratuity where the operator does not include one.

| Journey | Competitor | Their all-in | Our regular price | Gap | Source, checked |
|---|---|---|---|---|---|
| Manhattan → LaGuardia (Midtown) | Detailed Drivers (Escalade ESV) | $210 | $190 | -10% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → JFK (Midtown) | Detailed Drivers (Escalade ESV) | $270 | $230 | -15% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → Newark (EWR) (Midtown) | Detailed Drivers (Escalade ESV) | $260 | $210 | -19% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → Teterboro (Midtown) | Detailed Drivers (Escalade ESV) | $240 | $205 | -15% | detaileddrivers.com/guides/nyc-car-service-cost, 2026-11-22 |
| Manhattan → Nassau (Garden City) | Detailed Drivers (Escalade ESV) | $300 | $255 | -15% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| Nassau → JFK (Garden City) | Detailed Drivers (Escalade ESV) | $290 | $265 | -9% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| Nassau → LaGuardia (Garden City) | Detailed Drivers (Escalade ESV) | $300 | $245 | -18% | detaileddrivers.com/locations/long-island/airport-transfer, 2026-11-22 |
| Manhattan → Suffolk (Hauppauge) | Detailed Drivers (Escalade ESV) | $500 | $385 | -23% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| Suffolk → JFK (Hauppauge) | Detailed Drivers (Escalade ESV) | $460 | $400 | -13% | detaileddrivers.com/locations/long-island/airport-transfer, 2026-11-22 |
| Manhattan → The Hamptons (the Hamptons) | Detailed Drivers (Escalade ESV) | $810 | $580 | -28% | detaileddrivers.com/locations/long-island, 2026-11-22 |
| The Hamptons → JFK (Southampton to Montauk, from) | Detailed Drivers (Escalade ESV) | $750 | $585 | -22% | detaileddrivers.com/guides/jfk-car-service-cost, 2026-11-22 |
| Westchester → LaGuardia (White Plains) | Detailed Drivers (Escalade ESV) | $290 | $270 | -7% | detaileddrivers.com/locations/westchester/airport-transfer, 2026-11-22 |
| Westchester → JFK (White Plains) | Detailed Drivers (Escalade ESV) | $360 | $330 | -8% | detaileddrivers.com/locations/westchester/airport-transfer, 2026-11-22 |
| Westchester (HPN) → Manhattan (Midtown) | Detailed Drivers (Escalade ESV) | $380 | $320 | -16% | detaileddrivers.com/locations/new-york/airport-transfer/hpn-westchester-county-airport, 2026-11-22 |
| Fairfield County → JFK (Greenwich, from) | Detailed Drivers (Escalade ESV) | $430 | $365 | -15% | detaileddrivers.com/guides/jfk-car-service-cost, 2026-11-22 |
| New Haven → Manhattan (New Haven) | Detailed Drivers (Escalade ESV) | $700 | $495 | -29% | detaileddrivers.com/locations/connecticut/new-haven, 2026-11-22 |
| New Haven → JFK (New Haven) | Detailed Drivers (Escalade ESV) | $680 | $525 | -23% | detaileddrivers.com/locations/connecticut/new-haven, 2026-11-22 |
| New Haven → LaGuardia (New Haven) | Detailed Drivers (Escalade ESV) | $650 | $485 | -25% | detaileddrivers.com/locations/connecticut/new-haven, 2026-11-22 |
| Hudson → JFK (Jersey City / Newark, from) | Detailed Drivers (Escalade ESV) | $320 | $265 | -17% | detaileddrivers.com/guides/jfk-car-service-cost, 2026-11-22 |
| Manhattan → LaGuardia | NYC Lux Ride (Escalade ESV) | $228 | $190 | -17% | nycluxride.com/rates: $190 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → JFK | NYC Lux Ride (Escalade ESV) | $264 | $230 | -13% | nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → Newark (EWR) | NYC Lux Ride (Escalade ESV) | $264 | $210 | -20% | nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → Teterboro | NYC Lux Ride (Escalade ESV) | $264 | $205 | -22% | nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip, 2026-11-22 |
| Manhattan → LaGuardia | Gotham Ride (Business SUV) | $270 | $190 | -30% | gothamride.com/car-service-rates-nyc: incl. tolls and gratuity, 2026-11-22 |
| Manhattan → JFK | Gotham Ride (Business SUV) | $286 | $230 | -20% | gothamride.com/car-service-rates-nyc: incl. tolls and gratuity, 2026-11-22 |
| Manhattan → Newark (EWR) | Gotham Ride (Business SUV) | $296 | $210 | -29% | gothamride.com/car-service-rates-nyc: incl. tolls and gratuity, 2026-11-22 |
| Manhattan → LaGuardia | Uber Black SUV (average) | $195 | $190 | -3% | gothamride.com/blog/black-car-vs-uber-black-nyc: $162 + 20% tip, 2026-11-22 |
| Manhattan → Newark (EWR) | Uber Black SUV (average) | $262 | $210 | -20% | gothamride.com/blog/black-car-vs-uber-black-nyc: $218 + 20% tip, 2026-11-22 |
| Bergen → JFK (Hackensack) | Air Brook (SUV) | $365 | $290 | -21% | airbrook.com/service-area/jfk-airport-car-service: from $284.40 + 20% + ~$24 tolls, 2026-11-22 |
| Bergen → LaGuardia (Rochelle Park) | Air Brook (SUV) | $350 | $225 | -36% | airbrook.com: from $272.72 + 20% + ~$24 tolls, 2026-11-22 |
| Bergen → Manhattan (Rochelle Park) | Air Brook (SUV) | $310 | $210 | -32% | airbrook.com: from $239.68 + 20% + ~$23 tolls and congestion charge, 2026-11-22 |
| Essex → JFK (Newark) | Air Brook (SUV) | $345 | $315 | -9% | airbrook.com/service-area/jfk-airport-car-service: from $274.80 + 20% + ~$17 tolls, 2026-11-22 |
| Rockland → JFK (Nanuet) | Air Brook (SUV) | $375 | $350 | -7% | airbrook.com/service-area/jfk-airport-car-service: from $302.25 + 20% + ~$13 tolls, 2026-11-22 |
| Mercer → JFK (Princeton) | Princeton Car Service (Luxury SUV, from) | $413 + gratuity if not included | $475 | +15% | princetoncarservice.com/princeton-to-jfk-airport: Escalade / Denali / Suburban from $413, 2026-11-23 |
| Mercer → JFK (Princeton) | Islip Limo (SUV) | $428 + extras marked * | $475 | +11% | isliplimocarservice.com/service-area/princeton-car-service: JFK to Princeton SUV $428*, 2026-11-23 |
| Mercer → JFK (Princeton → JFK only) | Uber Premier (sedan, owner's app check) | $360 | $475 | +32% | Uber app, Princeton to JFK: Premier $300 + 20% tip; Uber shows no Black SUV from Princeton, 2026-11-23 |
| The Hamptons → Manhattan | Wheely (Business SUV) | $700 + tolls, taxes, fees | $570 | -19% | wheely.com/en/essentials/the-hamptons-by-wheely: $700 excl. taxes, regulatory fees, tolls, 2026-11-22 |
| By the hour | Detailed Drivers (Escalade ESV) | $150/h | $150/h | +0% | detaileddrivers.com: $150/h all-in, 3-hour minimum, 2026-11-22 |
| By the hour | Gotham Ride (Business SUV) | $180/h | $150/h | -17% | gothamride.com: from $180/h incl. gratuity, 2-hour minimum, 2026-11-22 |
| By the hour | NYC Executive Car (Escalade ESV) | $144/h | $150/h | +4% | nycexecutivecar.com: $120/h + 20% tip, 2-hour minimum, 2026-11-22 |

**Competitors that publish no prices** (quote or account only):

- **EmpireCLS** — Quote or account only. A flat-rate transfer is billed for the time the vehicle leaves its facility until it returns, plus an $18 airport fee, a fuel surcharge, an administration fee, gratuity, tolls and parking; $20-30 per extra stop; $25 between midnight and 5am. (empirecls.com/faq)
- **Dav El | BostonCoach** — Quote or account only. Flat rates for selected destinations; otherwise billed in 30-minute increments plus a positioning charge at 1.5x the hourly rate, an operating-cost surcharge, an administrative fee, tolls, parking and taxes; waiting $8.25 per 5 minutes. (bostoncoach.com/faq)

## 8. Keeping it current

- Change a lever in `data.PRICING` and run `python3 tools/rate_model.py --write`: this plan, the website and live quotes follow together; the tests check the formula, the floor and the offers.
- Re-check Uber's route pages (`benchmarks/uber_routes.json`) and the chauffeur competitors in `data.BENCHMARKS` each quarter, to see where we sit.
- Raise prices once a year in January, by a small step tied to real costs, with 30 days' notice. Never change a booked trip. No surge pricing.
