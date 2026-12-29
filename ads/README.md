# Google Ads

**Start here: the quick $50 try.** One campaign, chauffeur by the hour in New York, January 4 to 17, 2027. It is typed into
ads.google.com by hand from [`out/quick50-paste.md`](out/quick50-paste.md), with a total budget of $50 that Google can't pass.
About 15 clicks: enough to see the real price of a click and what people type, too few to judge bookings by. The most likely
result is no booking at all. Its settings are in [`quick-50.json`](quick-50.json).

Everything below is the bigger test, for after that, if the $50 looks promising. If it starts later, its dates move with it.

# Test 1

The first, small test of Google Ads. Written December 29, 2026. Nothing is running: there is no ad account yet, and every
campaign arrives in Google switched off.

- The ads as written, with today's prices: [`out/test1-ads.md`](out/test1-ads.md)
- How to put them in Google, step by step: [`LAUNCH.md`](LAUNCH.md)
- To change anything, ask the `google-ads` agent (`.claude/agents/google-ads.md`), or edit [`test-1.json`](test-1.json) and
  run `python3 tools/google_ads.py build`.

## What we want to learn

Can Google's search ads bring paid bookings for less than a booking leaves? Four weeks, January 4 to 31, 2027. The
introductory price ends on January 31, so the prices in the ads stay true every day of the test.

## What a ride leaves decides what we advertise

The price less tolls, card fee, the car's miles and the chauffeur's hours, out from Essex County and back empty. The
chauffeur ($30 an hour) and the car ($0.45 a mile) are **assumed**: see "What we need from you".

| Ride | Price | Hours | Leaves, before ads |
|---|---|---|---|
| 3 hours in the city | $450 | 5.3 | about $225 |
| Morris → JFK | $385 | 4.4 | about $165 |
| Essex → LaGuardia | $275 | 2.9 | about $124 |
| Essex → JFK | $300 | 3.6 | about $119 |
| Bergen → JFK | $245 | 3.8 | about $56 |
| Manhattan → Newark | $150 | 2.8 | about $20 |
| Manhattan → JFK | $150 | 4.0 | loses about $43 |

"Car service to JFK" is the obvious ad to buy, and shown in Manhattan it loses money on every booking. So the test buys two
other things:

| Campaign | Who sees it | Budget | Most we pay for a click |
|---|---|---|---|
| **NYC by the hour** | anyone in the United States who searches for a chauffeur or driver in New York | $18 a day, $504 | $6.70 |
| **NJ to JFK and LaGuardia** | people in Bergen, Essex, Hudson, Middlesex, Morris, Passaic, Somerset and Union counties | $12 a day, $336 | $2.10 to $3.40 |

**$840 in all, and Google can't charge more than $912.** It may spend up to twice the daily budget on one day and evens it
out over the month (30.4 daily budgets at most, for each campaign).

A fourth group in the New Jersey campaign, Newark, is written but switched off: the most searched, and little left per ride.

## What to expect

A click should cost about $5 in the first campaign and $3 in the second, so the money buys roughly 100 clicks in each, if
there are enough searches. Travel advertisers on Google see 5.8% of clicks turn into any kind of lead (WordStream, 2026), and
a paid booking is harder than a lead. Our working guess is 3%.

| If this many clicks book | NYC by the hour | New Jersey | Together, after ads |
|---|---|---|---|
| 1% | 1 booking | 1 booking | loses about $500 |
| 2% | 2 bookings | 2 bookings | loses about $150 |
| 3% | 3 bookings | 3 bookings | makes about $190 |
| 5% | 5 bookings | 6 bookings | makes about $880 |

This is a cheap test, so it gives a direction, not proof: a few bookings either way is partly luck. In New Jersey our limits
sit below the average click price, on purpose, so those ads may show rarely. That is an answer too.

## When to stop, keep or grow

`python3 tools/google_ads.py verdict nyc --spend 210 --clicks 40 --bookings 1` applies these rules:

| What we see | What we do |
|---|---|
| No booking after spending 3 times what a booking leaves ($675 in the city, $295 in New Jersey) | Switch it off. An ad that breaks even does this badly 1 time in 20 |
| Each booking costs less than it leaves | Keep it, change nothing |
| The same, on 3 bookings or more, and not likely to be luck | Raise its daily budget by a quarter |
| The money is spent and bookings cost more than they leave | Don't renew it as it is |

| Day | What to look at |
|---|---|
| 1 | Are the ads approved? Does a click on one open the right page? |
| 3 | What people really typed. Block what is plainly wrong. Touch nothing else |
| 7 | The same, and upload the paid bookings (LAUNCH.md, step 8) |
| 10 | If New Jersey has spent less than $60, switch on its Newark group. Don't raise the limits |
| 14 | The verdict on each campaign. New Jersey can already be stopped here |
| 28 | The final verdict, and whether there is a test 2 |

If people click but don't book: no prices looked up means the wrong searches; prices looked up but no checkout means the
price; checkout but no payment means trust or the payment step.

## What we chose, and why

- **Only searches, only these words.** No maps, videos or partner sites, and Google's own rewriting (AI Max) is off. It
  works with automatic bidding, which has no bookings to learn from yet, and it can change our words and pages.
- **We set the price of a click.** Google's automatic bidding has nothing to learn from yet.
- **The real price in the ad.** The Blacklane and Ridelux ads we read promise "fixed rates" and "no hidden costs", and none
  gives the figure.
- **"Please Book 8 Hours Ahead" in every ad.** Someone who needs a car now would cost a click and couldn't pay online.
- **No phone button.** Each call costs a click, can't be matched to a paid booking, and may ring while you are driving.
- **No reviews, no "best", no black or ESV.** We have no reviews yet, and the car's color and wheelbase aren't confirmed.
- **Weddings are not blocked.** By the hour they may be good rides; the report will show.

## What we need from you

1. **An ad account**, in your name, with your card (LAUNCH.md, step 1). Google asks for proof of identity and shows your
   name and country beside the ads.
2. **Two real figures:** what an hour of the chauffeur costs you (0 if you drive yourself) and what a mile costs in fuel, tires
   and wear. This repository is public, so they go in `ads/costs.local.json`, which is never published. If you drive
   yourself and count your time as free, a click is worth roughly twice as much and New Jersey becomes much stronger.

## If test 1 works: test 2

Trips to Philadelphia and the Hamptons ($535 and $430), travellers in other states who book ahead for a New York visit, and
Teterboro. One change at a time.
