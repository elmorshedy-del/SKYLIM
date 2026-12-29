---
name: google-ads
description: The method for Google Ads for Celeste Luxury Limo - what to advertise, how to write and check it, how to read reports, when to stop or grow. Use when planning, writing, changing, checking or reviewing Google search ads, keywords, blocked searches, budgets or ad results for this business.
---

# Google Ads for Celeste

| Where | What |
|---|---|
| `ads/quick-50.json`, `ads/out/quick50-paste.md` | **the test that comes first:** $50 in all, pasted in by hand. Give the tool `--plan ads/quick-50.json` |
| `ads/README.md`, `ads/LAUNCH.md` | the bigger test in plain words; how the owner puts it in Google |
| `ads/test-1.json` | the test itself: the only place ads, keywords and blocked searches are changed |
| `ads/costs.json` | what a ride costs (assumed); the owner's real figures go in `ads/costs.local.json`, never committed: the repository is public |
| `tools/google_ads.py` | `costs`, `check`, `build`, `terms`, `verdict`: run it, don't do its sums by hand |
| `references/google-rules.md` | Google's limits and rules, each with its page and the day it was read |
| `references/market.md` | search volumes, click prices, competitors, benchmarks |
| `data.py`, `landing_pages.py` | what is true about the business; the pages ads lead to |

## The order of work

1. **Start from what a ride leaves**, never from what is searched most. `costs` gives, for each ride, the most a click is worth:
   what a booking leaves x the share of clicks that book. A ride that leaves nothing gets no ad, however popular.
   Manhattan to an airport is the trap: most searched, and it loses money.
2. **One campaign for each reason to differ**: place, budget, or stop rule. One ad group for each thing people want, with its
   own page. Don't split further: about 100 clicks a campaign can't feed more.
3. **Keywords**: exact and phrase, never broad while we set bids by hand. A word earns its place if the person could book
   the ride it names, at our notice, at our price.
4. **Where the person is** carries meaning. "Car service to jfk" typed in Morris County is a $385 ride; in Manhattan a loss.
5. **Blocked searches**, by theme, each with its reason. Before adding one, run
   `terms <report> --would-block "words"`: what good searches would it also stop? Google covers misspellings but not
   plurals or synonyms: add those. Block a theme only on evidence or when the ride is impossible.
6. **Write**: the searcher's own words first, then the price, then what is included, then proof, then the condition (8 hours'
   notice). Three jobs across the headlines: *this is what you searched*, *this is why us*, *this is what to do*. Prices and
   facts as `{tokens}`. Sentences work in any order: Google mixes them. House style is `data.VOICE`.
7. **`check`, then `build`.** Read the preview as a customer would. Everything arrives Paused.
8. **Hand over**: what to import and press, what it can cost at most, and when to look.

## Reading results

- **Count paid bookings, not Google's conversions.** The site's own record is the truth. In `/admin`, channel "google" is the
  ads. By campaign, with a read-only query on the live database (counts only, no names or addresses):

  ```sql
  SELECT b.attribution->>'utm_campaign' AS campaign, count(DISTINCT b.id) AS bookings,
         sum(p.amount_cents - p.refunded_cents) / 100.0 AS paid
  FROM bookings b JOIN payments p ON p.booking_id = b.id
  WHERE p.status IN ('paid', 'partially_refunded') AND NOT b.is_test AND b.attribution->>'utm_source' = 'google'
  GROUP BY 1;
  ```
- **Before there are bookings, read the price lookups.** The website keeps every price a visitor asks for with the ad they
  came from, so even a small test shows interest: how many people looked, for what, how far ahead, at what price. Leave the
  places out: they can be a client's address.

  ```sql
  SELECT service, hours, amount_cents / 100 AS price, availability, count(DISTINCT session_id) AS visitors,
         round(avg(extract(epoch FROM pickup_at - created_at) / 86400)::numeric, 1) AS days_ahead
  FROM quotes WHERE attribution->>'utm_campaign' = 'quick50' GROUP BY 1, 2, 3, 4 ORDER BY 5 DESC;
  ```
- **Trust the tracking first.** Clicks but no visits, or bookings with no click ID: mend that before judging an ad.
- **`terms`** sorts what people typed. Read "a word we don't know" yourself; never block something that has booked.
- **`verdict`** says stop, wait, keep or grow. Follow it. Give `--left` when the real bookings are known.
- **One change at a time**, then at least a week. Never change bids, words and budget together.
- **Clicks but no bookings:** no prices looked up, wrong searches; prices but no checkout, the price; checkout but no payment, trust.

## Google's suggestions

Refuse by default: broad match, Search partners, Display, AI Max, automatic bidding, higher budgets, "optimization score".
Think again about automatic bidding at 15 paid bookings a month in one campaign, and about AI Max only after that.

## Before a price change

The builder refuses a test that runs across one. When the introductory offer ends or prices change in `data.py`: end the ads
the day before, set new dates, `check`, `build`, and have the owner post the new file.

## Keep the facts fresh

Google changes often. Before relying on a rule older than about three months, open its page again and update the date in
`references/google-rules.md`. If a page can't be read, say so rather than quoting from memory.

## Where the method comes from

Ideas, in our own words, from [google-ads-skill](https://github.com/franciscocontreras/google-ads-skill) (MIT: build paused,
check before writing), [google-ads-copilot](https://github.com/themattberman/google-ads-copilot) (MIT: intent first, what a blocked
word also blocks, trust in tracking) and [claude-ads-audit](https://github.com/yestupa/claude-ads-audit) (MIT: themes of blocked
searches, when hand bidding is right). Once there is an ad account, Google's own read-only
[google-ads-mcp](https://github.com/googleads/google-ads-mcp) (Apache 2.0) can replace the downloaded reports.
