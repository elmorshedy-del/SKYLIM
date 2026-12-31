# Ride Changes and the Airport Meeting Point

How a rider changes a confirmed ride from their private trip page, what it costs, and where the money goes.
Built from the owner's draft (`docs/design-drafts/celeste-ride-edits/RIDE-EDIT-SPEC.md` on the design branch), with
the decisions below. Code: `app/domain/ride_changes.py` (pricing), `app/services/ride_changes.py` (quote, confirm,
apply), `app/domain/meeting.py` (meeting point), `app/services/money.py` (payments per trip).

## Decisions

| Question | Decision | Why |
|---|---|---|
| Airport parking | Stays inside the all-in fare. No separate "Airport parking" line. | The site promises it (FAQ, "What's Included"). Pricing already budgets $12 per airport pickup with a 45-minute wait, above every verified first-interval rate ($4.38–$6). No pass-through accounting, receipts or parking refunds. |
| Meeting point | "Inside, at baggage claim" by default, as promised; "At the curb" if the rider prefers. Optional terminal at commercial airports (JFK, LaGuardia, Newark, Westchester, Philadelphia). Private aviation (FBO) has no choice to make. | Kept from the draft: it helps the rider and tells the chauffeur where to park (the owner's emails name the lot). It never changes the price. |
| Who changes what | Riders, on the trip page, until **2 hours** before pickup: stops (add, remove, reorder, up to 3), the drop-off, extra time by the hour (30-minute steps), the meeting point. | The common asks, priced automatically. A rider never waits for the owner to answer. |
| Not online | Pickup time or date, passengers, the kind of service. | These move the whole day or the vehicle fit; the rider calls. |
| After the 2-hour cut-off | The rider calls. The owner can make the same change from `/admin` → "Propose a change", up to the end of the ride; the rider confirms it (and pays or gets back the difference) on the trip page. | The owner is driving close to pickup; the price is still worked out the same way. |
| Price of a change | The draft's formula on the fare the rider agreed, **capped** at what the changed ride costs reserved new today plus any premium the owner set on the fare. | The cap means a change is never a reason to cancel and reserve again. |
| A ride booked at the Solo & Couples Rate | Priced at that rate before and after the change; the standard fare kept beside it moves by the same rule at the standard price. | The rider keeps the rate they booked, and what a larger party would pay stays right. |
| Market part of a change | At the regular tariff; the introductory offer applies only through the cap. | Simple, and the cap passes on today's offer when it matters. |
| Courtesy stop | One nearby stop per ride is on us: exactly one stop added, at most 1 extra mile and 5 extra minutes (its 2-minute curbside dwell included). | A small kindness that costs almost nothing; anything more is priced. |
| Rollout | `RIDE_CHANGES_ENABLED` (on by default). | Harmless on the live site while payments are off: no booking there can be confirmed, so nothing can be changed. |
| Stars | A change's refund never touches the Stars a rider used. (Prices have no cost floor now; Stars were never held to one.) | Recorded here because the draft listed it as open. |

## What a change costs

Both versions of the ride are priced side by side with the same rules, and only the difference moves:

```
revised = max( P + (M_new − M_old),  0 )
new total = min( revised,  fresh(new) + max(0, P − fresh(old)) )
```

- `P` the fare agreed (`bookings.fare_cents`, before Stars or a friend's welcome).
- `M` the market target on the passenger road miles through every stop, rounded up to $5 (`rates.market_cents`).
- `fresh(ride)` what that ride would cost reserved new today, with today's introductory offer.

So a change pays for what it adds, a shorter ride gives back what it saves, and a ride whose route didn't change
never moves (a terminal or meeting-point change is free).

By the hour, stops and the drop-off are inside the booked time (free); extra time is sold at the rate the ride was
booked at, its fare over its hours.

Worked examples on the e2e stage's clock (introductory offer on), at the 2026-12-16 prices (`e2e/fares.py` works
them out with the site's own rule; `e2e/test_changes.py` rides them):

| Booked | Change | New total |
|---|---|---|
| Bergen → JFK, $220 | add a stop in Flushing (Queens) | $230 |
| Bergen → JFK, $220 | drop-off LaGuardia instead | $185 |
| Bergen → JFK, $220 | drop-off Newark instead | $145 |
| Bergen → JFK, $220 | a stop in Fort Lee (same zone) | no charge: the courtesy stop |
| By the hour, 3 hours, $405 | half an hour more | $472.50 |

## The flow

1. **Quote.** The trip page's "Change your ride" card sends the whole wish (`POST /api/trips/{token}/changes/quote`).
   The server checks the rules (confirmed, 2 hours' notice, places it may drive, journeys it prices online),
   prices it, checks the chauffeur's day with the ride's own time left out (owner blocks still count; a rider's
   change must not make the day tight unless it already was) and keeps the quote for 5 minutes. Nothing changes.
   A new quote replaces any earlier one, and closes a Stripe page still open for it.
2. **Confirm** (`POST /api/trips/{token}/changes/{id}/confirm`, with the difference the rider was shown).
   - No charge, or cheaper: the change applies at once. A refund goes back from the newest payment first and is
     recorded on that payment (`payments.change_refund_cents`), then sent to Stripe after the change commits.
     If Stripe refuses, the ride still stands as changed and the trip is flagged for the owner.
   - Costs more: a Stripe Checkout page for the difference only (its own line, tied to the change by metadata).
     The change applies only when Stripe's signed message says it was paid, and only if it still can (same
     revision of the ride, still confirmed, still fits the day). Otherwise the payment is refunded in full
     ("Your change couldn't be made — refunded") and the ride stands as it was. An unpaid page that expires
     leaves the ride as it was.
3. **Apply**, once, in one transaction: the stops, drop-off, hours, meeting point, the calendar's end time and
   end place, the fare and amount, the booking's revision, the emails (rider: "Your ride has been changed";
   owner: "Ride changed" with the lot to park in), and the trip's log.

The trip page then shows the ride as it stands, and "Changes made" with each change and the fare before and after.

## Money, everywhere

Every payment for a trip counts: the fare's and each change's. `services/money.py` sums them, less what changes
gave back, so a cancellation refunds by the booking's own terms across all of them (newest first), the trip
page's refund preview, Stars ("Stars follow the money") and the owner's revenue all see the same figure. A change's
refund is not a cancellation: it never flags the trip and never takes back Stars.

## Emails

| Kind | To | When |
|---|---|---|
| `ride_changed` | rider | a change applied: what changed, the fare before and after, paid or refunded |
| `owner_ride_changed` | owner | the same, with the new end time and, at an airport met inside, the lot |
| `change_not_applied` | rider | a change paid for once it could no longer be made: refunded in full |
| `change_proposed` | rider | the owner priced a change for them to confirm on the trip page |

Every booking email now shows the stops and the airport meeting point in the trip summary; the owner's
"New request" and "Confirmed and paid" emails add the lot to park in. The owner can reword each of these emails
in `/admin` → Emails ("Ride Changed", "Rider Changed the Ride", "Change Couldn’t Be Made: Refunded", "A Change to
Confirm"); the facts of the change are filled in when each one goes.

## Settings (`data.py`)

```python
RIDE_CHANGES = {"notice_minutes": 120, "max_stops": 3, "quote_minutes": 5, "extend_step_minutes": 30,
                "courtesy": {"max_miles": 1.0, "max_minutes": 5.0, "dwell_min": 2}}
PRICING["stop_dwell_min"] = 5          # each stop's place in the calendar
AIRPORT_PICKUP = {...}                 # terminals and the lot the chauffeur uses to meet inside
```

## Data

`migrations/012_ride_changes.sql`: `bookings` gains `stops`, `dropoff_place`, `revision`, `courtesy_used`,
`pickup_style`, `terminal`; `ride_changes` keeps every quote and what became of it (quoted, awaiting payment,
applied, expired, superseded, not applied), with the ride before and after and the pricing detail; `payments`
gains `change_id` and `change_refund_cents`. One paid payment per change (`payments_one_paid_per_change`); the
fare's own one-paid rule now ignores change payments.
