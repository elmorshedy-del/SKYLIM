# The price plans, side by side

Written by `python3 tools/price_plans.py --write` from the code that prices live quotes; tests/test_price_plans.py fails when it is out of date. What the plans are and why: [PRICING.md](PRICING.md).

## Where each plan sits

0 is Uber's price, 1 is Elite Rides NJ's, 0.5 halfway.

| Journeys | celeste (in use) | uber | middle | elite |
|---|---|---|---|---|
| New York City to or from Newark, JFK and LaGuardia; New Jersey to or from LaGuardia | 1 | 0 | 0.5 | 1 |
| The Jersey Shore | 1 | 0 | 0.5 | 1 |
| The rest of New Jersey, and Pennsylvania | 0 | 0 | 0.5 | 1 |
| Long Island, Westchester, the Hudson Valley, Connecticut, and within the city | 0.5 | 0 | 0.5 | 1 |

## What clients would pay

One way, either way round, tolls and tip included: 1–2 guests / 3–6 guests. Uber is its Premier SUV's typical price before a tip; Elite is its sedan's price ÷ 0.85, which puts it on an SUV's footing.

| Trip | Uber | Elite | celeste (in use) | uber | middle | elite |
|---|---|---|---|---|---|---|
| Montclair, NJ – Newark (EWR) | $144 | $170 | $130 / $150 | $130 / $150 | $140 / $160 | $145 / $170 |
| Montclair, NJ – JFK | $284 | $288 | $245 / $285 | $245 / $285 | $250 / $290 | $250 / $290 |
| Hackensack, NJ – JFK | $239 | $262 | $205 / $240 | $205 / $240 | $220 / $255 | $230 / $265 |
| Princeton, NJ – JFK | $436 | $450 | $375 / $440 | $375 / $440 | $380 / $445 | $385 / $450 |
| Princeton, NJ – Manhattan | $315 | $356 | $270 / $315 | $270 / $315 | $290 / $340 | $310 / $360 |
| Morristown, NJ – Manhattan | $255 | $266 | $220 / $255 | $220 / $255 | $230 / $265 | $230 / $270 |
| Summit, NJ – LaGuardia | $313 | $269 | $230 / $270 | $270 / $315 | $255 / $295 | $230 / $270 |
| Newark (EWR) – JFK | $301 | $276 | $260 / $305 | $260 / $305 | $250 / $290 | $240 / $280 |
| Red Bank, NJ – Newark (EWR) | $324 | $268 | $230 / $270 | $280 / $325 | $255 / $300 | $230 / $270 |
| Red Bank, NJ – JFK | $558 | $422 | $365 / $425 | $480 / $560 | $420 / $490 | $365 / $425 |
| Atlantic City, NJ – Manhattan | $876 | $706 | $605 / $710 | $750 / $880 | $680 / $795 | $605 / $710 |
| Garden City, NY – Manhattan | $139 | $193 | $145 / $170 | $130 / $150 | $145 / $170 | $170 / $195 |
| Huntington, NY – JFK | $141 | $247 | $170 / $195 | $130 / $150 | $170 / $195 | $215 / $250 |
| Southampton, NY – JFK | $299 | $489 | $340 / $395 | $255 / $300 | $340 / $395 | $420 / $490 |
| LaGuardia – Southampton, NY | $313 | $499 | $350 / $410 | $270 / $315 | $350 / $410 | $425 / $500 |
| East Hampton, NY – Manhattan | $365 | $569 | $400 / $470 | $315 / $365 | $400 / $470 | $485 / $570 |
| White Plains, NY – Manhattan | $145 | $208 | $155 / $180 | $130 / $150 | $155 / $180 | $180 / $210 |
| White Plains, NY – JFK | $163 | $261 | $185 / $215 | $145 / $165 | $185 / $215 | $230 / $265 |
| Greenwich, CT – Manhattan | $161 | $233 | $170 / $200 | $145 / $165 | $170 / $200 | $200 / $235 |
| Greenwich, CT – JFK | $172 | $275 | $195 / $225 | $150 / $175 | $195 / $225 | $235 / $275 |
| Westport, CT – Manhattan | $200 | $314 | $225 / $260 | $175 / $205 | $225 / $260 | $270 / $315 |
| New Haven, CT – JFK | $295 | $486 | $340 / $395 | $255 / $295 | $340 / $395 | $420 / $490 |
| Huntington, NY – Greenwich, CT | $197 | $317 | $225 / $260 | $170 / $200 | $225 / $260 | $275 / $320 |
| LaGuardia – JFK | $206 | $169 | $180 / $210 | $180 / $210 | $165 / $190 | $145 / $170 |
| Brooklyn – JFK | $96 | $169 | $145 / $170 | $130 / $150 | $130 / $150 | $145 / $170 |
| Queens – Newark (EWR) | $169 | $247 | $215 / $250 | $145 / $170 | $180 / $210 | $215 / $250 |
| Newark (EWR) – Manhattan | $142 | $175 | $155 / $180 | $130 / $150 | $140 / $160 | $155 / $180 |
| JFK – Manhattan | $115 | $199 | $170 / $200 | $130 / $150 | $140 / $160 | $170 / $200 |
| LaGuardia – Manhattan | $92 | $164 | $145 / $165 | $130 / $150 | $130 / $150 | $145 / $165 |
