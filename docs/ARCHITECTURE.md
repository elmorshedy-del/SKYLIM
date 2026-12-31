# Architecture

```
data.py                 business source of truth (brand, places, services, pricing inputs, voice, FAQs)
landing_pages.py        copy and search targets for the landing pages (prices filled from the cost model)
build.py + marketing/   static site generator → index.html, pages/**.html, pricing.md, robots.txt,
                        sitemap.xml, seo_lastmod.json, static/favicon.svg (seo.py: titles, JSON-LD,
                        sitemap; landing.py: pages; brand.py: the logo — emblem, lettering, lockups,
                        motion; images.py: the photographs, one named slot each)
static/                 tokens.css (design tokens, shared) · site.css/js (marketing pages) · app.css ·
                        trip.js · images/ (photographs, named after their slots) · brand/ (outlined
                        lettering) · fonts/ (Manrope, Bodoni Moda; SIL OFL)
app/
  main.py               app factory: middleware (security headers, gzip), error mapping, background sweeper
  config.py             settings from environment + launch gates + payments_live()
  db.py                 connection pool, transactions, migrations, fleet seed
  security.py           opaque tokens, scrypt admin password, signed admin session
  errors.py             domain errors → HTTP status codes
  domain/               PURE business rules — no I/O, fully unit-testable
    catalog.py          typed, validated view of data.py
    geo.py, rates.py    drive-time model and the price: a place between Uber's typical price and Elite Rides NJ's, by
                        group of trips (data.PRICING["plans"]; docs/PRICING.md)
    roads.py            measured road miles from every town to the airports and Manhattan
    pricing.py          quote decisions: price, eligibility, authority class, capacity, service window
    points.py           an address as a place to price: signed by the server, inside the area served
    towns.py, towns.tsv the town, ZIP code or airport in what a rider types (GeoNames and Census Bureau lists,
                        made by tools/make_towns.py)
    cancellation.py     refund windows → the refund for a cancellation, and every sentence about it
    rewards.py          Celeste Stars rules: Stars per $1 by level, how many may be used, the friend's
                        discount, the referrer's caps, expiry, and every sentence riders read about them
    status.py           booking state machine
    preferences.py      cabin preferences
    tracking.py         Traccar payload parsing
  services/             transactions and side effects, one module per concern
    quotes · bookings · availability · payments · policy (refund windows in force, saved versions) ·
    rewards (Celeste Stars: switches, settings in force, the ledger, the Stars side of each booking event) ·
    email_templates (every email: its wording, placeholders and the owner's saved versions) ·
    notifications (the facts each email fills in, the outbox, sending) · email_html (the designed copy) ·
    tracking · analytics · insights · flags · maps (Google's address search and routes, once its key is set)
  web/                  thin HTTP layer: public_api · trips · admin · admin_stars · admin_emails · stars ·
                        integrations · site · deps
  templates/            server-rendered pages (trip, share, admin, policies, Celeste Stars); email/ holds the two
                        designs every email is drawn in (message.html, and confirmed.html for the receipt)
migrations/             numbered SQL; guarantees live here (exclusion constraints, uniqueness)
tests/                  pytest against real PostgreSQL (513 tests, incl. SEO, logo, type, photograph and email guardrails)
tools/rate_model.py     the prices for owner review: rules, before and after on every route, competitors
                        (--write → pricing-proposal.md; benchmarks/prices_before_one_formula.json is the before)
tools/make_brand.py     outlines the logo lettering (Pinyon Script, Bodoni Moda; SIL OFL) → static/brand/*.svg
tools/make_images.py    renders the share image, logo and icons from the logo → static/*.png, favicon.ico
tools/live_check.py     after a deploy: read-only checks that the live site serves the new code
docs/TEST-AGENT.md      how a test agent checks a change, the same way every time, and deploys it once green
```

## Invariants and where they are enforced

| Invariant | Enforcement |
|---|---|
| A vehicle or chauffeur never holds two overlapping reservations | GiST exclusion constraints on `reservations` |
| A trip is offered only if the chauffeur can get there from the previous drop-off (and on to the next pickup) | `availability.fit`, re-run by `bookings.approve` under a per-chauffeur advisory lock |
| While payments are live, a reservation is paid at once: no request step, no email to confirm | `quotes.straight_to_payment`: only times payable now are offered (`availability.day_slots`, `quotes.create_quote`); `bookings.create(fallback_to_request=False)` |
| A time inside the buffer for the unpredictable is never charged instantly | `fit` → "tight": not offered online while reservations go straight to payment; a time that turns tight while the rider pays is refused (`slot_taken`); with a request step (payments off or instant paused) the owner confirms it |
| A refund always follows the terms the reservation was sold with | `bookings.refund_tiers` (a copy per booking); the owner's changes are new versions (`services/policy.py`); `bookings.cancel` |
| A rider never pays under terms they haven't seen, nor gets a refund other than the one shown | the quote carries the policy version (`policy_changed`); the trip page sends the refund it showed (`refund_changed`) |
| Every sentence about cancelling, everywhere, comes from the same refund windows | `domain/cancellation.py`; built pages carry marked spans swapped at serve time (`marketing/policy_text.py`, `web/site.py`) |
| A reminder to pay reaches only riders who haven't paid | `outbox.send_after`, withdrawn on payment, cancellation or expiry (`notifications.withdraw`) |
| No email held up by an email outage arrives after its links stopped working | `notifications.STALE_ONCE_ENDED`, withdrawn when a trip ends (cancelled, declined, lapsed, completed) or its rider is in the car |
| The browser never sets a price | Request models reject unknown fields; amount comes from the stored quote |
| An address priced is one the server looked up | its code carries the point, county and wording under the server's signature (`points.encode`); a changed one is refused (`tests/test_towns.py`) |
| A town typed in the address box costs what the price map shows, with or without Google | both take the town's point from `towns.py` (`tests/test_one_price.py` types every town of the map) |
| Nothing of Google's is kept longer than its terms allow | its miles and tolls price the quote and aren't stored; the point of an address carries the day Google found it, and after four weeks `maps.purge` puts its town's in its place in every record (`maps.STORED`). `tests/test_maps.py` reads the whole database to check it: a new column that holds places goes into `STORED` |
| Google can't cost more in a day than the owner allows | `maps._spend` counts every call at Google's list price, up to `MAPS_DAILY_DOLLARS` ($5); then our own towns answer |
| A rider can always say where they are going | Google can't answer → the site's own towns; the server can't → the area list shows again (`static/site.js`, `e2e/test_addresses.py`) |
| A journey costs the same at any day or time | `rates.journey` takes no time (no traffic, no surge); only the launch offer depends on the date (`rates.introductory`) |
| Offers don't add up | the friend's welcome counts what the launch offer already took off the regular price (`StarsTerms.referral_discount`); a valid code is kept even when it takes nothing off, so the referrer still earns |
| Payment confirmed only by a verified, matching, first-seen Stripe event | `services/payments.py`, `stripe_events` primary key |
| Test events never confirm production bookings (and vice versa) | livemode check in `handle_event` |
| One email / analytics event per business event | transactional outboxes with unique dedupe keys |
| Location only during an active trip, never before En route, deleted after | `services/tracking.py`, `bookings.advance/cancel` |
| Customer links are unguessable and stored only as hashes | `security.trip_token`, `token_hash` |
| Payments off in production until launch gates pass | `config.payments_live()` |
| A landing page never advertises a journey we cannot sell online | `tests/test_seo.py` (authority check on every listed route and price token) |
| The owner's test trip never blocks a client or counts as revenue | hidden test vehicle/driver; `bookings.is_test` excluded from analytics, Ads export and funnel (`tests/test_test_trip.py`) |
| The test trip shows the real car on its map, but a client's trip under way always gets the car's position first | `tracking.ingest` takes trips on the tracker's car or chauffeur, or the test trip, client trips first (`tests/test_tracking.py`, `e2e/test_explore.py`) |
| Only the public pages on celesteluxurylimo.com are indexed; staging, onrender.com, private pages and errors never | `X-Robots-Tag: noindex, nofollow` unless `site.is_indexable` (`main.py`); every sitemap address indexable (`tests/test_seo.py`) |
| A Stars balance never goes below zero, and no ledger row is ever changed or deleted | `customers.stars_balance` CHECK ≥ 0, kept by a trigger on each ledger insert; append-only trigger on `stars_ledger` (`migrations/007_celeste_stars.sql`) |
| One ledger row per business event: a replayed webhook or a double tap posts nothing | unique `stars_ledger.event_key`, `INSERT … ON CONFLICT DO NOTHING` (`rewards.post`) |
| The browser never sets a discount | it sends only `use_stars`, `referral_code` and the total it showed (`expected_amount_cents` → `amount_changed`); Stars and the friend's discount are decided by `rewards.offer` |
| Every card charge stays above zero, and a booking's amounts always add up | `StarsTerms.usable` (up to the share of the fare allowed, leaving at least Stripe's minimum charge, and the minimum fare while the owner keeps Stars above it); `bookings` CHECK `amount = fare − Stars − friend's discount` |
| Stars are used only by someone who proved the email, and no balance is shown before that | device pass `cs_stars`, set by an emailed link or 6-digit code (`web/stars.py`, `rewards.check_code`); `stars_unverified` |
| Two reservations can't spend the same Stars | the customer row is locked while spending (`rewards.offer(lock=True)`, `apply_by_owner`) |
| Stars follow the money | `rewards.settle`: an unpaid end returns every Star spent; a refund returns them in proportion; a refund after the ride takes back what it earned, in proportion |
| The owner's test trips never earn Stars | `is_test` checked in `rewards.on_completed`, `owner_offer`, `apply_by_owner` |
| Every number riders read about Stars comes from the settings in force | `StarsTerms` (`domain/rewards.py`); the owner's changes are new versions in `stars_settings`; the FAQ and terms fill their numbers from it |
| The home page mentions Celeste Stars only while the programme is on, and only the parts that are switched on | the built page holds `<!--STARS-->`, filled on each request from the switches and settings in force (`web/site.py`, `marketing/stars_section.py`) |
| Every email the site sends has one entry, one original wording and the owner's wording in force | the registry in `services/email_templates.py` and `data.EMAILS`; `tests/test_email_templates.py` matches it against every email the code queues |
| Rewording an email can't break it | `email_templates.check` refuses, in words, a placeholder the email can't fill, one that must stay, a link or the trip summary in the subject, and a malformed brace; a saved wording that still fails when sending is replaced by the original and logged (`notifications.compose`) |
| A line about something a trip doesn't have is left out, not shown empty | optional placeholders: the line holding one is dropped when there is nothing to show (`email_templates.text`, `blocks`) |
| A rider's own words never become markup in an email, and no visitor can put a link into one | names, notes and messages are escaped in the designed copy, and only the site's own addresses become links (`email_templates.linked`, Jinja autoescape) |
| The plain and designed copies of an email say the same | both are written from the same wording and facts (`notifications.write`); the e2e mailbox checks their amounts match |

| A price rule names a cause, never a town | a plan has exactly the groups of `catalog.PLAN_GROUPS`, each between 0 and 1, checked at start-up; `tests/test_price_plans.py` holds the owner's listed prices, both ways round |
| A fare at the Solo & Couples Rate is known as one everywhere | the ride's standard fare is kept beside it (`standard_cents`: the quote's snapshot, then `bookings`), empty on every other fare; `pricing.small_party_note` words it for all (`tests/test_small_party.py`) |
| A ride change is priced on the fare agreed and never costs more than booking the changed ride new | `domain/ride_changes.price` (the draft's formula, capped at `fresh(new)` plus the owner's premium); a route that didn't change never moves (`tests/test_ride_changes.py`) |
| A change costing more applies only once Stripe says it was paid, and only on the ride it was priced on | `ride_changes.on_paid` checks the booking's `revision`, status and the calendar; otherwise the payment is refunded in full (`refund_unapplied`) |
| A change applies once | `ride_changes` row locked and set to `applied` in the same transaction as the booking; `payments_one_paid_per_change` |
| Every payment for a trip counts, less what changes gave back | `services/money.py` (`totals`, `refundable`, `allocate`), used by cancellation, the trip page and Stars |
| A changed ride still fits the chauffeur's day | `availability.fit(..., exclude=booking)`: its own time left out, owner blocks still counted; a rider's change may not make the day tight |

## Request lifecycle

`POST /api/quotes` → `domain.pricing.decide_quote` (+ `availability.fit`) → stored quote, with the cancellation
terms in force → `POST /api/bookings` → `services.bookings.create` (copies the terms) → hold +
`payments.start_checkout` → Stripe → `POST /api/webhooks/stripe` → `confirm_paid` (confirmation email with the
refund deadlines and the cancel link, the owner's "Confirmed and paid", GA4 purchase, via outboxes) →
`/admin` status taps → `/trip/{token}` live view → completed (location deleted, review request).

Cancelling: `/trip/{token}#cancel` → `POST /api/trips/{token}/cancel` → `bookings.cancel` (refund by the
booking's own windows) → Stripe refund → `charge.refunded` webhook records it. While payments are off, or the
owner has paused instant booking, a reservation is a request instead: `/admin` approve → payment link email.

Changing a ride (`docs/RIDE-CHANGES.md`): `/trip/{token}#change` → `POST /api/trips/{token}/changes/quote` →
`ride_changes.quote` (priced, checked against the calendar, held 5 minutes) → `POST …/changes/{id}/confirm` →
at no charge or cheaper `ride_changes.apply` at once (refund newest payment first, after commit); costing more
`payments.start_change_checkout` → Stripe → webhook → `ride_changes.on_paid` → `apply`, or a full refund if the
change can no longer be made. The owner's "Propose a change" in `/admin` makes the same quote for the rider to
confirm.

Celeste Stars ride along inside the same transactions (`services/rewards.py`): `bookings.create` → `rewards.offer`
(Stars used and the friend's discount, decided by the server) → `on_reserved` (Stars spent) → paid →
`rewards.on_paid` (a referral is recorded) → completed → `rewards.on_completed` (Stars earned at the rider's level,
the welcome bonus on the first ride, the referrer's share within the caps) → the thank-you email shows them. Any
cancellation, expiry or refund calls `rewards.settle`. A daily job (`rewards.daily`, from the sweeper) sends the
expiry reminders and expires balances. Riders check their Stars at `/stars/me` after confirming their email by
link; to use Stars when reserving, a 6-digit code confirms it on the reservation card. Nothing happens while the
"stars" switch is off.

## Extending

- **Second vehicle/chauffeur**: insert rows in `vehicles`/`drivers`; extend `approve()` to pick a free
  resource (the exclusion constraints already work per resource).
- **New service area**: add a place to `data.PLACES`; authority rules apply automatically.
- **Cancellation terms**: the owner sets the refund windows in `/admin` → Cancellation & Refunds, no deploy
  needed. The built-in default (`data.POLICY`) applies until the first save. A new place that mentions the
  terms takes its words from `CancellationPolicy` (or `policy_text.span()` on a built page), never typed out.
- **New landing page**: add a dict to `landing_pages.py` and to `PAGES`, link it from a related page or the
  footer (`sections.FOOTER_GROUPS`), run `python3 build.py && pytest tests/test_seo.py`. The route, sitemap
  entry, breadcrumbs and structured data follow automatically.
- **Replace a photograph**: overwrite its file in `static/images/` (named after its slot, e.g. `standard.jpg`;
  every `<img>` on the page carries `data-slot`), update its alt text and focal point in `marketing/images.py`,
  run `python3 build.py`. Size and cache-busting follow from the file. The hero's slides are `hero.1`, `hero.2`,
  …, and the Escalade's cabin carousel's `cabin.1`, `cabin.2`, … (each with a `-thumb` copy); another slide takes
  the next number.
- **Change the logo**: see docs/brand/README.md (lettering, rasters and the tests that keep them current).
- **Link to the reservation card or Contact us**: both open as panels over every marketing page
  (`sections.reserve_dialog`, `sections.contact_dialog`), so the first screen stays the photographs. Any
  `<a href="#reserve">` or `<a href="#contact">` opens its panel (`static/site.js`), `/#reserve` from another page
  opens it on arrival, and Back closes it. The phone and email come from `data.BRAND`.
- **Email wording**: the owner changes the subject, heading and message of any email in `/admin` → Emails
  (preview on a sample trip, then save; no deploy), and can go back to the original at any time. The originals are
  `data.EMAILS`; each save is a new row in `email_templates`, the newest in force. A new email: add an entry to
  `EMAILS` in `services/email_templates.py` (its name, who it goes to, when it goes, the placeholders it adds and
  those that must stay), its original wording to `data.EMAILS`, its facts to `notifications._booking_facts`, and
  queue it with `notifications.enqueue`; the editor, the preview and the checks follow.
- **Celeste Stars rules**: the owner changes levels, rates, caps, the friend's discount and expiry in
  `/admin/stars` → Change the Rules (preview, then save; no deploy). The built-in defaults are `data.STARS`. The
  value of a Star stays in `data.STARS` on purpose: changing it changes every balance already held. A new
  setting: add it to `data.STARS`, validate it in `StarsTerms` (`domain/rewards.py`), and add one row to
  `admin_stars.EDITOR`; the form, preview and saved versions follow. The switches are in `/admin/stars`, off on a
  new database; the owner turned all three on on 13 December 2026 (migration 014), and can turn any off there.
- **Prices** (the whole method and its history: `docs/PRICING.md`): our price is Uber's + a position x (Elite's -
  Uber's), the position being one number per group of trips in `data.PRICING["plans"]` (`rates.plan_group`,
  `rates.position`, `rates.market_cents`). Uber's is Premier SUV's typical price at any hour — its Sunday price (its
  pre-dawn one where none was read) plus the region's average rush-hour uplift: the formula in
  `data.PRICING["tariff"]` (a New Jersey and Pennsylvania tariff, a New York and Connecticut one, the Jersey Shore and
  Manhattan factors) x the area's level + the journey's tolls. The area's level (`rates.area_level`) applies between a
  suburban town and an airport or Manhattan: how Uber's typical price compares with the formula on the trips read
  nearby (`benchmarks/tested_trips.json`, priced by `tools/tested_trips.py`), nearer ones counting more, so it moves
  smoothly from town to town; far from every reading, the formula corrected by that kind of trip's average level.
  There is no cost floor. After a change, `python3 tools/rate_model.py --write` shows every route before and after;
  `tests/test_pricing_benchmark.py` keeps the rules.
- **Corporate accounts** (later): `inquiries.kind = 'corporate'` exists; add an `accounts` table and invoicing.
- **The address box**: `static/site.js` asks `POST /api/places/suggest` as the rider types. `app/domain/towns.py`
  reads the text (street, town, ZIP code, airport, terminal) and answers from the site's own list; with Google's key,
  `app/services/maps.py` adds street addresses and measures the route, and another provider would go behind the same
  functions. A suggestion marked `sure` is taken when the rider moves on; one that isn't waits to be chosen. A town
  missing or misplaced: correct the source lists or the exceptions in `tools/make_towns.py`, run it, and commit
  `towns.tsv`.
