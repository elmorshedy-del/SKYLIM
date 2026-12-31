# The price plans, side by side

Written by `python3 tools/price_plans.py --write` from the code that prices live quotes; tests/test_price_plans.py fails when it is out of date. What the plans are and why: [PRICING.md](PRICING.md).

## Where each plan sits

0 is Uber's price, 1 is Elite Rides NJ's, 0.5 halfway.

| Area | by_area (in use) | uber | middle | elite |
|---|---|---|---|---|
| New Jersey | 0 | 0 | 0.5 | 1 |
| Long Island, Westchester, the Hudson Valley and Connecticut | 0.5 | 0 | 0.5 | 1 |
| Within New York City, and other New York airports | 0 | 0 | 0.5 | 1 |
| Newark, JFK and LaGuardia to or from Manhattan | 1 | 0 | 0.5 | 1 |

## What clients would pay

One way, either way round, tolls and tip included: 1–2 guests / 3–6 guests. Uber is its Premier SUV's typical price before a tip; Elite is its sedan's price ÷ 0.85, which puts it on an SUV's footing.

| Trip | Uber | Elite | by_area (in use) | uber | middle | elite |
|---|---|---|---|---|---|---|
| Montclair, NJ – Newark (EWR) | $136 | $163 | $150 / $150 | $150 / $150 | $150 / $150 | $150 / $165 |
| Montclair, NJ – JFK | $287 | $292 | $250 / $290 | $250 / $290 | $250 / $290 | $255 / $295 |
| Hackensack, NJ – JFK | $245 | $271 | $210 / $245 | $210 / $245 | $225 / $260 | $235 / $275 |
| Princeton, NJ – JFK | $414 | $422 | $355 / $415 | $355 / $415 | $360 / $420 | $365 / $425 |
| Princeton, NJ – Manhattan | $316 | $357 | $275 / $320 | $275 / $320 | $290 / $340 | $310 / $360 |
| Morristown, NJ – Manhattan | $247 | $258 | $215 / $250 | $215 / $250 | $220 / $255 | $225 / $260 |
| Red Bank, NJ – Newark (EWR) | $359 | $297 | $310 / $360 | $310 / $360 | $285 / $330 | $255 / $300 |
| Newark (EWR) – JFK | $294 | $267 | $255 / $295 | $255 / $295 | $245 / $285 | $230 / $270 |
| Garden City, NY – Manhattan | $145 | $204 | $150 / $175 | $150 / $150 | $150 / $175 | $175 / $205 |
| Huntington, NY – JFK | $149 | $261 | $175 / $205 | $150 / $150 | $175 / $205 | $230 / $265 |
| Southampton, NY – JFK | $324 | $530 | $370 / $430 | $280 / $325 | $370 / $430 | $455 / $530 |
| LaGuardia – Southampton, NY | $335 | $535 | $375 / $440 | $290 / $340 | $375 / $440 | $455 / $535 |
| East Hampton, NY – Manhattan | $394 | $618 | $435 / $510 | $340 / $395 | $435 / $510 | $530 / $620 |
| White Plains, NY – Manhattan | $149 | $216 | $160 / $185 | $150 / $150 | $160 / $185 | $190 / $220 |
| White Plains, NY – JFK | $172 | $276 | $195 / $225 | $150 / $175 | $195 / $225 | $240 / $280 |
| Greenwich, CT – Manhattan | $169 | $246 | $180 / $210 | $150 / $170 | $180 / $210 | $215 / $250 |
| Greenwich, CT – JFK | $175 | $279 | $200 / $230 | $150 / $175 | $200 / $230 | $240 / $280 |
| Westport, CT – Manhattan | $209 | $329 | $230 / $270 | $180 / $210 | $230 / $270 | $285 / $330 |
| New Haven, CT – JFK | $286 | $472 | $325 / $380 | $250 / $290 | $325 / $380 | $405 / $475 |
| Huntington, NY – Greenwich, CT | $197 | $317 | $225 / $260 | $170 / $200 | $225 / $260 | $275 / $320 |
| LaGuardia – JFK | $229 | $186 | $200 / $230 | $200 / $230 | $180 / $210 | $165 / $190 |
| Brooklyn – JFK | $100 | $176 | $150 / $150 | $150 / $150 | $150 / $150 | $155 / $180 |
| Newark (EWR) – Manhattan | $144 | $175 | $155 / $180 | $150 / $150 | $150 / $160 | $155 / $180 |
| JFK – Manhattan | $116 | $199 | $170 / $200 | $150 / $150 | $150 / $160 | $170 / $200 |
| LaGuardia – Manhattan | $96 | $164 | $150 / $165 | $150 / $150 | $150 / $150 | $150 / $165 |
