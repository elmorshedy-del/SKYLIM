# Celeste design drafts: AI integration handoff

Start here on branch `design/celeste-christmas-draft`. These are standalone design references. They are not integrated or deployed to the live SKYLIM site.

| Draft | Entry point | Scope |
| --- | --- | --- |
| [Celeste Christmas homepage](./celeste-christmas/) | [index.html](./celeste-christmas/index.html) | Full homepage concept, Rockefeller chauffeur hero, light palette, typography, and page structure. [Homepage handoff notes](./celeste-christmas/README.md). |
| [Celeste Escalade: Cabin First](./celeste-cabin-first/) | [index.html](./celeste-cabin-first/index.html) | Final standalone draft of the Escalade cabin section. Includes the five-image carousel, the seating and luggage guide, and expandable amenities. This is the selected design for the cabin section; use it in place of the simpler cabin block in the homepage concept. |

## Preview

From the SKYLIM repo root, run `python3 -m http.server 8000 --bind 127.0.0.1 --directory docs/design-drafts`, then open `http://127.0.0.1:8000/celeste-cabin-first/` or `http://127.0.0.1:8000/celeste-christmas/`. No build, keys, or booking services are required.

## When asked to integrate

- Make production integration a separate change. Preserve the existing routes, booking and payment flows, tracking, analytics, and SEO metadata. The reservation controls in these drafts are demos, not production logic.
- Use Cabin First only. Keep the five slides in order: sunlit cabin, work from the rear seat, waterfront unwind, refreshments, and chauffeur luggage assistance. Do not restore the discarded layout tabs. Preserve keyboard, touch, and button controls and keep luggage capacities easy to find.
- The images are concept imagery. Confirm vehicle-specific amenities and luggage claims with Ahmed before promoting them to production copy. Preserve bundled font licenses and avoid treating mock imagery as documentary photography.
- Test on desktop and mobile, including actual reservation entry points, before requesting review. Do not merge or deploy on the basis of this handoff alone.

## Additional launch drafts

| Draft | Start here | Scope |
| --- | --- | --- |
| Celeste launch pricing | [Calculator](./celeste-pricing/calculator.py) · [Pricing integration notes](./celeste-pricing/README.md) | One road-mile formula, automatic cost floor, and the $450 Princeton–JFK example. Supersedes the earlier offline midpoint calculators. |
| Celeste Stars and referral | [Stars preview](./celeste-stars-and-referrals/index.html#stars-heading) · [Referral preview](./celeste-stars-and-referrals/index.html#referral-heading) · [Program integration notes](./celeste-stars-and-referrals/INTEGRATION.md) | Two separate homepage blocks, including the Stars artwork and the referral offer design. Use effective terms from current production configuration. |

These drafts stay under `docs/design-drafts/`. Do not copy the design branch wholesale to the live branch or deploy it.

### Post-booking edits and fare adjustments

Start with [Celeste Ride Edit Specification](./celeste-ride-edits/RIDE-EDIT-SPEC.md). It defines self-service stop and drop-off changes, courtesy detours, refund and extension math, Stripe difference payments, payer permissions, and edge-case acceptance tests. This supplements the pricing draft and is not permission to deploy either draft.
