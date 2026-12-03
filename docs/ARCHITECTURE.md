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
    geo.py, rates.py    drive-time model and the pricing cost model (shared with tools/rate_model.py)
    pricing.py          quote decisions: price, eligibility, authority class, capacity, service window
    cancellation.py     refund windows → the refund for a cancellation, and every sentence about it
    status.py           booking state machine
    preferences.py      cabin preferences
    tracking.py         Traccar payload parsing
  services/             transactions and side effects, one module per concern
    quotes · bookings · availability · payments · policy (refund windows in force, saved versions) ·
    tracking · notifications · analytics · insights · flags
  web/                  thin HTTP layer: public_api · trips · admin · integrations · site · deps
  templates/            server-rendered pages (trip, share, admin, policies)
migrations/             numbered SQL; guarantees live here (exclusion constraints, uniqueness)
tests/                  pytest against real PostgreSQL (176 tests, incl. SEO, logo, type and photograph guardrails)
tools/rate_model.py     pricing proposal for owner review
tools/make_brand.py     outlines the logo lettering (Pinyon Script, Bodoni Moda; SIL OFL) → static/brand/*.svg
tools/make_images.py    renders the share image, logo and icons from the logo → static/*.png, favicon.ico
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
| The browser never sets a price | Request models reject unknown fields; amount comes from the stored quote |
| Payment confirmed only by a verified, matching, first-seen Stripe event | `services/payments.py`, `stripe_events` primary key |
| Test events never confirm production bookings (and vice versa) | livemode check in `handle_event` |
| One email / analytics event per business event | transactional outboxes with unique dedupe keys |
| Location only during an active trip, never before En route, deleted after | `services/tracking.py`, `bookings.advance/cancel` |
| Customer links are unguessable and stored only as hashes | `security.trip_token`, `token_hash` |
| Payments off in production until launch gates pass | `config.payments_live()` |
| A landing page never advertises a journey we cannot sell online | `tests/test_seo.py` (authority check on every listed route and price token) |
| The owner's test trip never blocks a client or counts as revenue | hidden test vehicle/driver; `bookings.is_test` excluded from analytics, Ads export and funnel (`tests/test_test_trip.py`) |
| Staging is never indexed by search engines | `X-Robots-Tag: noindex` unless production on the brand's own domain (`main.py`) |

## Request lifecycle

`POST /api/quotes` → `domain.pricing.decide_quote` (+ `availability.fit`) → stored quote, with the cancellation
terms in force → `POST /api/bookings` → `services.bookings.create` (copies the terms) → hold +
`payments.start_checkout` → Stripe → `POST /api/webhooks/stripe` → `confirm_paid` (confirmation email with the
refund deadlines and the cancel link, the owner's "Confirmed and paid", GA4 purchase, via outboxes) →
`/admin` status taps → `/trip/{token}` live view → completed (location deleted, review request).

Cancelling: `/trip/{token}#cancel` → `POST /api/trips/{token}/cancel` → `bookings.cancel` (refund by the
booking's own windows) → Stripe refund → `charge.refunded` webhook records it. While payments are off, or the
owner has paused instant booking, a reservation is a request instead: `/admin` approve → payment link email.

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
- **Corporate accounts** (later): `inquiries.kind = 'corporate'` exists; add an `accounts` table and invoicing.
- **Address autocomplete / exact routing**: add a provider behind `domain/geo.py`'s interface.
