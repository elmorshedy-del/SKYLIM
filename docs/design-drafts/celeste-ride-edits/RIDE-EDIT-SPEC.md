# Celeste ride changes
**Draft for the implementation AI. Nothing in this folder is wired into production.**

## Customer promise

**One link. One revised total. Pay or receive only the difference.** The original ride remains confirmed until the edit is accepted and, if it costs more, paid. An accepted total does not change because of traffic, the driver's route choice, operating costs that were already incurred, or a payment retry.

Start with self-service for **add, remove, or reorder a future stop; change the final drop-off; or extend a booked hourly block**. The operator can start the same proposal for a rider who texts or asks in person. Use the existing policy flows for cancellations and for changing the pickup/date/time, passenger count, child seats, vehicle, or transfer↔hourly service. Never route an in-car request through a second reservation or ask the passenger to cancel and rebook.

### The screen

1. The payer's confirmation contains **Edit ride**, separate from the public tracking URL. A verified rider who did not pay can propose a change; only the payer can authorize a new charge or a consequential itinerary change. An operator can initiate a proposal, not approve or pay as the guest.
2. Keep the existing ride visible. Show the new stop/destination, estimated time impact, the updated total, and the amount to pay or get back. No re-entering pickup, rider information or card number when already on file and eligible. Example: **Original $220 · Updated $235 · $15 due today**. If there were earlier amendments, say **Current confirmed total** rather than “original.” A refund already in progress is a separate status, not a second refund.
3. Use one precise button: **Confirm at no charge**, **Confirm and pay $15**, or **Confirm change · $25 refund**. A positive change is still pending until payment is verified. A refund request can be pending after the change is confirmed. Do not say money is already back on the card.
4. After commit, give the rider the updated instructions, the payer a revised itemized receipt, and dispatch/chauffeur the new route and times. Keep the existing ride ID, receipt history, and flight-tracking association unless relevant to the edit. Do not put prices or payment details in the shared tracking view.

## 1. Decide whether the edit is possible first

- Use the current reservation revision and service state. Before boarding, use the existing scheduled pickup. After boarding, use a recent trusted trip location and confirmed completed stops. Freeze **completed stops** and any already executed service. Don't rely on a passenger's phone location as the car's location. If an arrival/boarding state is ambiguous or the route GPS is stale, dispatch can confirm the car's location and block completed stops before quoting.
- Validate exact addresses and entrances, legal curbside access, scope of service/authority, vehicle capacity, and any requested stop dwell. Check the chauffeur's existing bookings, travel time to the next assignment, parking, road closures as available, minimum service blocks, and work limits. Never promise an extension that conflicts with the next booking. Where relevant, reserve only the **additional** time/availability during the proposal.
- If a requested stop is unsafe, closed, unserviceable, outside approved jurisdiction, or impossible with the next reservation, leave the original route in place. Suggest an available alternative at no surprise charge. A safety/emergency stop is handled immediately as a safety issue, not as an upsell or prerequisite payment.
- No self-serve changes after final drop-off, cancellation, or no-show resolution. A genuine request to end early is handled under the expiry/early-termination policy already agreed; do not invent a new fee or stop a safe exit over payment. Allow the guest to contact dispatch for exceptions.
- An identical edit or equivalent address normalization is a no-op. Do not charge, refund, send notices, or use up the courtesy stop. Confirm ambiguous airport terminals, entrance locations, and similarly named streets before computing changes.

## 2. Pricing rules

Use integer USD cents through calculation, payment and ledger. Keep the effective pricing/offer version, booked duration and payment split locked on the reservation; never silently apply a new promo or current price schedule to an already-booked ride. Show any tax/toll or parking difference that is part of the edit in the quote. Tips are separate; never increase one automatically. Do not add a generic edit, processing, or refund fee.

### A. Courtesy drop-off on a transfer

**One courtesy curbside passenger drop-off per booked ride**, whether requested before pickup or en route. It qualifies only if all are true:
- Exactly one new legal curbside drop-off, no requested standby, no extra estimated toll or parking, and no changes to the final destination or to other stops in the same edit.
- Compared with the same route without the stop, it adds at most **1.0 passenger road mile AND 5.0 minutes**, including a **2-minute curbside dwell estimate**. Calculate both totals from the same origin, route constraints, and departure/traffic context. Clamp negative differences to zero for qualification. Use unrounded data for the cutoff.
- The rider still arrives inside operational constraints and the pickup/payment roles consent as needed. If no reliable route data or no available time exists, do not silently charge; show why the stop cannot be confirmed or have dispatch verify it.

Use the courtesy slot when such an edit is **confirmed**, not when merely previewed. Restore the slot if the courtesy stop is removed before it is served and caused no detour or waiting; never restore it after service. Repeated edits cannot manufacture extra free miles. An unexpected minor curb delay does not trigger a retroactive charge. If the guest asks to turn the stop into a longer wait, quote and get approval first.

### B. Transfer edits that are not courtesy stops

Reprice the original itinerary and proposed itinerary **side by side in the same routing snapshot**. Before pickup, start both at the original pickup; after boarding, start both at the current car location and attach an identical frozen prefix for the already-driven route and the stops already completed. Use the same departure time and fees, equipment and contract assumptions. A common change like traffic or a corridor toll update is not a customer-requested detour. If a consumed prefix cannot be reconstructed reliably, don't guess a card charge or refund.

Definitions:
- **P** = current agreed customer total for transportation including applicable fees, net of applied fare discounts; excludes optional tip. It is not the original gross card charge when there have been refunds or top-ups.
- **M(old/new)** = comparable gross customer total from the locked market-pricing rules, including applicable taxes and customer remittances, with the same original offer policy applied once. For an active ride, price a common completed prefix plus each remaining route. If an originally fixed fee is unchanged, it cancels out of the comparison.
- **F(old/new)** = comparable customer-total cost floor from the locked rules, reflecting the same committed prefix and the forecast remainder including approach/empty reposition, requested wait, costs and applicable remittances. Do not add a toll twice. Capture estimates of elapsed time, incurred expenses and non-recoverable costs for the common prefix. Do not present generic model assumptions as observed costs.
- **S** = any minimum payable amount already applicable to the change under disclosed service policy, such as an agreed early-termination floor after pickup. Set zero if none; it cannot exceed P. Do not use S to invent a change fee.

```text
market_delta = M(new) - M(old)
incremental_floor = min(F(new), P + max(0, F(new) - F(old)))
revised_total = max(P + market_delta, incremental_floor, S, 0)
delta_to_settle = revised_total - P
```

This is a draft implementation rule, not a new minimum charged separately. It lets **new** costs raise a quote, permits a genuine cheaper edit, and prevents an unchanged historic shortfall from being added to the guest's bill. If lower route mileage still produces a higher revised total because of new positioning or a new toll, show the reason before approval. If no itinerary component changed, short-circuit with a no-op regardless of pricing inputs. Do not re-round the old total. Apply the locked fare rounding once consistently to comparable outputs and the final floor, preserving the original pennies when the net delta is zero.

- **Before pickup, cheaper route:** refund the genuine difference, net of disclosed, non-recoverable commitments if any. Refunds cannot exceed the actual refundable paid balance. If the original booking still has an unpaid balance, reduce that balance first; refund only an excess already collected.
- **After pickup, cheaper route:** same comparison, with the completed leg and incurred commitments protected. If the savings are $50 but only $40 is refundable above the floor, show $40. If no savings remain above the floor, say “No change to fare.” Reject a paid change that can't be priced reliably; keep the original confirmed.
- **Long wait at a stop:** optional dwell must be part of the proposed edit and its time estimate. A request to wait indefinitely is not a courtesy drop. Quote a finite extension/wait block or dispatch alternative; never start a hidden meter.

### C. Hourly bookings

- Shopper-facing offer: **from $100/hour, 3-hour minimum from scheduled pickup; one upfront total**. The chosen block covers driving and waiting, not three hours after reaching the first destination. Do not add a transfer fare, separate percentage fee, or mandatory tip on top.
- For the initial hourly quote use the highest of **booked hours × launch hourly rate**, **the comparable direct-transfer total to the planned final drop-off** if different from pickup, and **the cost-based total that leaves at least the approved $50 per committed hour** under verified assumptions. Compare all totals on the same fee basis. The direct-transfer quote is a floor, not a second line item. Do not sum local transfers for loop itineraries. Use the applicable rules in effect when originally booked for existing rides, not the proposed $100 draft retroactively.
- If a stop stays within the reserved block, preserves the customer's final quote, and adds no material pass-through or operating cost requiring repricing, confirm it at $0. A change of final drop-off or added cost may trigger a signed delta using the same old/new comparison above, using equivalent hourly market totals and hourly cost floors for each itinerary. A change in shared traffic alone never does.
- For extension, leave the base block unchanged; quote the extra time in **30-minute increments at the contracted extension rate**, subject to the transfer comparison and new operating cost. At a $100 contracted rate, +30 minutes is $50 before eligible itinerary charges and floors. If not available, do not take payment. Extra charges require affirmative approval; do not infer approval from the clock or a reply to the tracking page.
- Finishing early does not automatically shrink or refund an accepted time block. Shortening before pickup is a separate duration edit only when existing cancellation/change policy permits release, with at least the contracted minimum and a disclosed revised total. Ending in a closer area may save refundable pass-through costs without refunding reserved hours.
- For late guests or late drivers, keep the original grace/start policy. A guest-requested duration change is not a way to charge for a Celeste-caused delay. Make the confirmed start/end window and overrun terms visible before accepting changes.

### Numeric examples

| Situation | Calculation | Customer result |
| --- | --- | --- |
| Paid $220; first curbside stop +0.8 mi / +4 min including dwell, no toll | Courtesy rule overrides positive margin on this small edit | $0 due, total $220 |
| Paid $220; new detour; comparable old $235 / new $250; no higher change floor | $220 + ($250 − $235) | $15 payment, total $235 |
| Paid $220; unchanged ride now routes $240 because of traffic alone | Same itinerary, no edit | $0; still $220 |
| Paid $220 before pickup; $25 genuine savings; eligible full paid balance | $220 − $25 | $25 refund, total $195 |
| Paid $220 after pickup; $50 cheaper comparable route but $180 protected minimum | max($170, $180) | $40 refund, total $180 |
| Paid $220; floor already rose to $245 from traffic; new cheaper stop makes it $238; no early-end minimum | Shorter ride doesn't create a new cost; protected floor bounded at current total | $0; no upcharge, no refund below protected amount |
| Current total $220; floor old $245 and new $250; market +$2 | Only $5 of the floor difference was caused by this change | $5 payment, total $225 |
| $220 confirmed, only $170 captured; revision $195 | $50 unpaid less $25 reduction | Still $25 due on existing balance; no refund |
| $600 six-hour booking; no-cost dinner detour fits | Booked hours unchanged | $0; still $600 |
| $600 hourly block; +30 minutes approved at $100/hr and available | $600 + $50 if no higher new floor | $50 payment; total $650 |
| 3 hours requested for Princeton→JFK; comparable transfer $450 | max($300, $450, cost floor) | At least $450, not a $300 transfer |

## 3. Payment, refunds and access

1. **Start with Stripe-hosted checkout for the difference only.** Original captured charges remain immutable. Price server-side; create a checkout/payment object bound to the edit ID, locked USD amount, booking revision, expected customer and expiry. A redirect back is not evidence of payment. Reconcile server-side Stripe results against those exact attributes. On eligible saved cards, offer explicit one-tap confirmation only with recorded consent for this use; support bank verification and an Apple Pay/new card checkout fallback where available. Never store full card details or promise that every wallet is reusable. Do not place a new full-fare hold or ask for card details by SMS.
2. **Refund original sources.** If all payments are already captured, allocate refunds first against any captured amendment being directly reversed, then against eligible captured fare charges, newest first. Refund each original payment method only, with its own refundable-balance cap. No refund to whoever happened to request the stop, no unrelated card, no cash shortcut, and no refund borrowing from a tip. Apply changes to unpaid invoice amounts rather than issuing money that was never paid. If this cannot safely be automated, reconcile with dispatch/finance while preserving the balance owed to the payer.
3. **Refund status is distinct from amendment status.** On confirmation, durably record the agreed cheaper fare and refund obligation; downstream refund progress is queued/submitted/pending/succeeded/failed. Don't hold an otherwise valid cheaper itinerary until the bank settles a credit. Tell the cardholder “Refund requested” or “Refund pending” as appropriate, then update on completion. Alert finance on failure or dispute; don't issue a second credit to fix a webhook delay. Stripe may not return the original processing fee; model that cost rather than charging a surprise refund fee.
4. **Separate access by role.** Payer link can approve fare changes; rider or driver can propose; public tracking link is view-only. Use scoped, short-lived server-verifiable links and verify control of the booked contact again when necessary, such as amount/ownership risk or expired access. Only attach the new charge to an authorized payer; do not send another cardholder's digits, receipts or edit permission in the group/share link. Use server-maintained audit records; minimize storage of precise location beyond what dispatch and disputes need. Staff should operate only when safely stopped.
5. **Offers and accounting.** Use original earned/redeemed Stars, referral and promotional rules; re-evaluate only affected eligible value and never reapply a welcome bonus or stack a new promo. Preserve the customer's disclosed terms. Adjust accruals, reversals and earned eligible spending once, after payment/finalization according to effective program rules. Separate fare, taxes, tolls, optional tips, credits and paid/refunded amounts on receipts. A changed estimate under an existing temporary hold/partial capture/authorization follows the existing payment lifecycle, not an automatic second full fare charge.

Source guidance: [Stripe existing customers](https://docs.stripe.com/payments/existing-customers) · [Stripe refund behavior](https://docs.stripe.com/refunds) · [Stripe idempotency](https://docs.stripe.com/api/idempotent_requests) · [NYC TLC Livery Passenger Bill of Rights](https://www.nyc.gov/site/tlc/passengers/livery-passenger-bill-of-rights.page) · [NYC311 car-service fare guidance](https://portal.311.nyc.gov/article/?kanumber=KA-03372). Verify dispatch/base requirements and statutory fare disclosure on launch. No bargaining or off-system card collection in the vehicle.

## 4. Exact lifecycle and race handling

- Store a versioned proposal with booking revision, normalized old/new stops, service state, time/route snapshot, agreed total, new total, signed delta, payer ID, fee/offer version, availability hold, expiry, and consent evidence. One active payable proposal per ride. Use a **5-minute** normal quote validity, shortened if a stop, boarding, or resource hold is imminent. Show expiry politely and keep original unchanged. If constraints change before confirmation, invalidate and re-quote, never charge a different amount under the old button.
- Suggested states: `quoted → awaiting_payer → awaiting_payment → applied`; zero and credit changes may go directly from authorized to applied, with separate refund status. Terminal outcomes: expired, declined, canceled, invalidated, or needs reconciliation. Never move the itinerary from the client success page. Zero-cost edits do not create a Stripe charge.
- Before the final commit, atomically verify revision, state, lease, payer approval, amount/currency, original booking viability, and whether the new route is still feasible (especially after passing the stop). Lock the booking change decision and mutate it only once. Record ledger entries and dispatch notifications via reliable post-commit work. Do not re-price a locked proposal at final confirmation; if it is no longer valid, it does not apply.
- Deduplicate create-payment, refund, webhook, receipt and driver update by immutable edit ID and provider event/transaction ID. Retries resume the same provider object, not a new charge. Handle duplicate and out-of-order events and simultaneous rider/driver/admin proposals. Superseded proposals can't apply. Release additional holds on decline/expiry, never the original one.
- If a charge **succeeds after expiry, cancellation, conflict or after the car has passed the requested turn**, don't install a now-impossible route. Cancel an uncaptured payment where supported or refund the captured delta once to the payment source. Tell the payer and dispatch and keep a reconciliation record. A timeout with unknown provider status stays pending until verified: don't retry by creating a second charge or promise that no charge will ever post.
- Driver sees **confirmed** stops only, not a pending rider request. If connectivity is poor at arrivals, offer a resend of the same secure approval link or dispatch assistance, not a manual cash charge. On successful change, the next navigation destination and ETA refresh without breaking the shareable tracking URL. Keep sensitive payment information out of passenger or driver updates.

## 5. Acceptance checklist

- [ ] Exactly 1 mile / 5 minutes qualifies once; either threshold exceeded fails; two-minute dwell included; curb legality and zero extra toll/parking verified.
- [ ] Same-address normalization, swapped back before service, and removing an unserved courtesy stop do not consume or duplicate benefit; completed stops are immutable.
- [ ] Before/after pickup, add/remove/reorder stop and change destination support positive/zero/negative outcomes; no retroactive surge, full-fare charge or fare rounding creep.
- [ ] Confirmed route changes use booking revision; an expired quote, stale GPS, missed turn, bad address, canceled/completed ride, flight/terminal change, unsafe stop, jurisdiction restriction or next-job conflict leaves original state intact until a safe approved change.
- [ ] Airport landing/delay doesn't create a charge by itself; confirmed detour doesn't reset flight tracking or pickup instructions unnecessarily. Confirm ETA updates and no duplicate texts.
- [ ] Hourly same-window stop is free when covered; 30-min extension checked against schedule, transfer comparison and cost floor; ending early follows disclosed policy; no out-of-scope fallback payment.
- [ ] No card/files requested by text; original-card approval only with payer consent; unsupported wallet, declined/new card, authentication, slow mobile connection, email resend and offline driver take the safe fallback.
- [ ] Payer vs rider vs booker vs staff roles, third-party pickup, expired edit link, forwarded public tracking link, and concurrent changes tested. Payer approves changes and sees receipt; unauthorized parties cannot approve or see payment details.
- [ ] Same payment link/double-tap, duplicate or early webhook, timeout, partial capture, refund reversal, chargeback, multiple paid adjustments and expired-but-paid paths reconcile without a second charge, refund or receipt.
- [ ] Refund submission, pending/failure, eligible partial refund, multi-charge refund and unpaid-balance offset reconcile to the original payment sources. Total effective fare, ledger, checkout, receipt and accounting match to the cent.
- [ ] Existing Stripe test/mock trip, payment and quote safety gates, availability, checkout, cancellations and role-based tracking remain intact. Verify accessibility, large tap targets, no new login for the ordinary path, customer instructions on iPhone and desktop, plus sandbox replay of every numeric example.
- [ ] Existing offers remain locked, taxes and optional gratuity remain distinct, no duplicate reward/referral activity, and all affected documents and receipts use approved effective terms.

## SKYLIM integration handoff

Inspect the live-target branch before implementing. At the reviewed snapshot the useful seams are `app/web/trips.py` for the private manage-ride view and booking lifecycle, `app/domain/pricing.py` and `app/domain/rates.py` for comparable quotes, `app/services/availability.py` and `app/services/bookings.py` for dispatch/reservation state, `app/services/payments.py` and `app/web/integrations.py` for payment/webhooks, and the existing rewards, notifications and tracking services for side effects. These are implementation pointers, not a claim that ride-edit support already exists.

Recommended sequence: (1) proposal and authorization, availability, ledger, and Stripe test-mode difference checkout/refund; (2) chauffeur-originated proposals and support recovery; (3) optional saved-card fast path and verified rewards reconciliation. Add disabled-by-default rollout controls. No integration, enabling of payments/rewards, or deploy is authorized by committing this draft.
