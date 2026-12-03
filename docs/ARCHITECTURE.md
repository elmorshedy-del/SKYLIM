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
    status.py           booking state machine
    preferences.py      cabin preferences
    tracking.py         Traccar payload parsing
  services/             transactions and side effects, one module per concern
    quotes · bookings · availability · payments · tracking · notifications · analytics · insights · flags
  web/                  thin HTTP layer: public_api · trips · admin · integrations · site · deps
  templates/            server-rendered pages (trip, share, admin, policies)
migrations/             numbered SQL; guarantees live here (exclusion constraints, uniqueness)
tests/                  pytest against real PostgreSQL (140 tests, incl. SEO, logo, type and photograph guardrails)
tools/rate_model.py     pricing proposal for owner review
tools/make_brand.py     outlines the logo lettering (Pinyon Script, Bodoni Moda; SIL OFL) → static/brand/*.svg
tools/make_images.py    renders the share image, logo and icons from the logo → static/*.png, favicon.ico
```

## Invariants and where they are enforced

| Invariant | Enforcement |
|---|---|
| A vehicle or chauffeur never holds two overlapping reservations | GiST exclusion constraints on `reservations` |
| A trip is offered only if the chauffeur can get there from the previous drop-off (and on to the next pickup) | `availability.fit`, re-run by `bookings.approve` under a per-chauffeur advisory lock |
| A time inside the buffer for the unpredictable is never charged instantly — the owner confirms it | `fit` → "tight"; instant path refuses it (`needs_owner`) and falls back to a request |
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

`POST /api/quotes` → `domain.pricing.decide_quote` (+ `availability.check`) → stored quote →
`POST /api/bookings` → `services.bookings.create` → instant: hold + `payments.start_checkout` → Stripe →
`POST /api/webhooks/stripe` → `confirm_paid` (receipt email + GA4 purchase via outboxes) →
`/admin` status taps → `/trip/{token}` live view → completed (location deleted, review request).

## Extending

- **Second vehicle/chauffeur**: insert rows in `vehicles`/`drivers`; extend `approve()` to pick a free
  resource (the exclusion constraints already work per resource).
- **New service area**: add a place to `data.PLACES`; authority rules apply automatically.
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
