"""Stripe-hosted Checkout, verified webhooks and refunds.

Rules this module enforces:
  * the amount charged is the booking's approved amount from the database —
    the browser never supplies a price
  * a booking is confirmed only by a signature-verified webhook whose session,
    amount, currency and booking metadata all match what we created; the
    success redirect confirms nothing
  * every Stripe event id is recorded once, so duplicates and retries are no-ops
  * test-mode events can never confirm a production booking, and vice versa

Payment methods are *dynamic*: Checkout shows whatever is enabled in the Stripe
Dashboard and eligible for the rider (cards, Apple Pay, Google Pay, and
Affirm / Klarna / Afterpay or PayPal once approved). No code change is needed
to add one. Link should be switched off in the Dashboard: it stops returning
Link users for a one-time code before they can pay, and a Checkout Session
can't exclude it.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Protocol

import stripe

from ..config import Settings, get_settings, payments_live, payments_possible, webhook_secret
from ..db import tx
from ..domain.status import HOLDS_CALENDAR, Status
from ..errors import Conflict, Forbidden, Unavailable
from ..security import trip_token
from . import analytics, bookings, money, notifications, policy, rewards

log = logging.getLogger("celeste.payments")
STRIPE_MIN_SESSION = timedelta(minutes=31)      # Stripe minimum is 30 minutes; keep a margin
REUSE_IF_VALID_FOR = timedelta(minutes=10)


# ------------------------------------------------------------------ gateway
class PaymentGateway(Protocol):
    def create_checkout(self, params: dict, idempotency_key: str) -> dict: ...
    def refund(self, payment_intent_id: str, amount_cents: int, idempotency_key: str) -> dict: ...
    def expire_checkout(self, session_id: str) -> dict: ...


class StripeGateway:
    def __init__(self, secret_key: str):
        self._client = stripe.StripeClient(secret_key)

    def create_checkout(self, params: dict, idempotency_key: str) -> dict:
        try:
            s = self._client.v1.checkout.sessions.create(params=params,
                                                         options={"idempotency_key": idempotency_key})
        except stripe.InvalidRequestError as err:
            # Branding is cosmetic: if Stripe rejects it, take the payment unbranded. A rejected request
            # stores no idempotent result, so the same key is safe to reuse.
            if not str(getattr(err, "param", "") or "").startswith("branding_settings"):
                raise
            log.warning("checkout branding rejected (%s); continuing without it", err.user_message)
            params = {k: v for k, v in params.items() if k != "branding_settings"}
            s = self._client.v1.checkout.sessions.create(params=params,
                                                         options={"idempotency_key": idempotency_key})
        return {"id": s.id, "url": s.url, "livemode": bool(s.livemode)}

    def refund(self, payment_intent_id: str, amount_cents: int, idempotency_key: str) -> dict:
        r = self._client.v1.refunds.create(
            params={"payment_intent": payment_intent_id, "amount": amount_cents,
                    "reason": "requested_by_customer"},
            options={"idempotency_key": idempotency_key})
        return {"id": r.id, "status": r.status}

    def expire_checkout(self, session_id: str) -> dict:
        """Close a payment page nobody should pay on any more. Stripe refuses if it was paid a moment ago."""
        s = self._client.v1.checkout.sessions.expire(session_id)
        return {"id": s.id, "status": s.status}


_gateway: PaymentGateway | None = None


def gateway() -> PaymentGateway:
    global _gateway
    if _gateway is None:
        _gateway = StripeGateway(get_settings().stripe_secret_key)
    return _gateway


def set_gateway(g: PaymentGateway | None) -> None:
    """Tests inject a fake; production uses StripeGateway."""
    global _gateway
    _gateway = g


# ----------------------------------------------------------------- checkout
def checkout_params(b: dict, *, expires_at: datetime, s: Settings) -> dict:
    import data

    token = trip_token(b["id"])
    base = s.public_base_url
    when = notifications.local_time(b["pickup_at"])
    params = {
        "mode": "payment",
        "submit_type": "book",
        "client_reference_id": str(b["id"]),
        "customer_email": b["contact_email"],
        "line_items": [{
            "quantity": 1,
            "price_data": {
                "currency": "usd",
                "unit_amount": b["amount_cents"],
                "product_data": {
                    "name": f"Chauffeured trip {b['ref']} — {when}",
                    "description": f"All-in price: tolls, congestion charges and gratuity included. "
                                   f"{data.VEHICLE['display_name']} with a professional chauffeur.",
                },
            },
        }],
        "metadata": {"booking_id": str(b["id"]), "booking_ref": b["ref"]},
        "payment_intent_data": {"description": f"{data.BRAND['short']} trip {b['ref']}",
                                "receipt_email": b["contact_email"],      # Stripe's receipt, always sent
                                "statement_descriptor_suffix": b["ref"],  # the card statement names the trip
                                "metadata": {"booking_id": str(b["id"]), "booking_ref": b["ref"]}},
        "customer_creation": "always",          # one record per client: receipts, repeat bookings, disputes
        # Standard processing, the business as merchant of record. Stripe Managed Payments (on by default for
        # some new accounts) is a merchant-of-record service for digital products, not chauffeured travel;
        # it also forbids custom_text and adds a fee.
        "managed_payments": {"enabled": False},
        "custom_text": {
            "submit": {"message": f"{policy.for_booking(b).headline()}. Your price includes tolls, congestion "
                                  "charges and gratuity — nothing more is charged."},
            "after_submit": {"message": "You will return to your private trip page with your chauffeur's "
                                        "details and live position on the day."},
        },
        "branding_settings": {"display_name": data.BRAND["name"], "background_color": "#0A0E1C",
                              "button_color": "#0A0E1C", "border_style": "rounded", "font_family": "inter",
                              "icon": {"type": "url", "url": f"{base}/static/logo.png"}},
        "expires_at": int(expires_at.timestamp()),
        "success_url": f"{base}/trip/{token}?checkout=returned",
        "cancel_url": f"{base}/trip/{token}?checkout=cancelled",
    }
    if b.get("is_test"):                       # unmistakable on Stripe's page, receipt and dashboard
        params["line_items"][0]["price_data"]["product_data"] = {
            "name": f"Test trip {b['ref']} — owner's payment check",
            "description": "Not a real ride. Cancel it in /admin to test the refund."}
        params["metadata"]["test_trip"] = "true"
    if s.stripe_excluded_methods:
        params["excluded_payment_method_types"] = list(s.stripe_excluded_methods)
    if s.stripe_payment_method_configuration:
        params["payment_method_configuration"] = s.stripe_payment_method_configuration
    return params


def change_checkout_params(b: dict, ch: dict, *, expires_at: datetime, s: Settings) -> dict:
    """Stripe Checkout for the difference a ride change costs (services/ride_changes.py): its own line, tied to the
    change by metadata, back to the trip page either way."""
    import data

    token = trip_token(b["id"])
    base = s.public_base_url
    meta = {"booking_id": str(b["id"]), "booking_ref": b["ref"], "change_id": str(ch["id"])}
    params = {
        "mode": "payment",
        "submit_type": "pay",
        "client_reference_id": str(b["id"]),
        "customer_email": b["contact_email"],
        "line_items": [{
            "quantity": 1,
            "price_data": {
                "currency": "usd",
                "unit_amount": ch["delta_cents"],
                "product_data": {
                    "name": f"Change to trip {b['ref']} — {notifications.local_time(b['pickup_at'])}",
                    "description": (ch["summary"] + " Tolls, congestion charges and gratuity included.")[:500],
                },
            },
        }],
        "metadata": meta,
        "payment_intent_data": {"description": f"{data.BRAND['short']} trip {b['ref']} — ride change",
                                "receipt_email": b["contact_email"], "statement_descriptor_suffix": b["ref"],
                                "metadata": meta},
        "managed_payments": {"enabled": False},
        "custom_text": {"submit": {"message": "Your ride changes the moment this payment clears. If it can't be made "
                                              "any more by then, this payment comes straight back to you."}},
        "branding_settings": {"display_name": data.BRAND["name"], "background_color": "#0A0E1C",
                              "button_color": "#0A0E1C", "border_style": "rounded", "font_family": "inter",
                              "icon": {"type": "url", "url": f"{base}/static/logo.png"}},
        "expires_at": int(expires_at.timestamp()),
        "success_url": f"{base}/trip/{token}?change=returned",
        "cancel_url": f"{base}/trip/{token}?change=cancelled",
    }
    if s.stripe_excluded_methods:
        params["excluded_payment_method_types"] = list(s.stripe_excluded_methods)
    if s.stripe_payment_method_configuration:
        params["payment_method_configuration"] = s.stripe_payment_method_configuration
    return params


def start_change_checkout(conn, b: dict, ch: dict, *, now: datetime, s: Settings) -> str:
    """Open (or reuse) the Checkout page for a ride change that costs more. The change waits for Stripe's signed
    message that it was paid; the page closes after Stripe's minimum half hour."""
    existing = conn.execute(
        """SELECT * FROM payments WHERE change_id = %s AND status = 'open' AND expires_at > %s
           ORDER BY created_at DESC LIMIT 1""", (ch["id"], now + REUSE_IF_VALID_FOR)).fetchone()
    if existing:
        return existing["checkout_url"]
    expires_at = now + STRIPE_MIN_SESSION
    attempt = conn.execute("SELECT count(*) AS n FROM payments WHERE change_id = %s", (ch["id"],)).fetchone()["n"]
    try:
        session = gateway().create_checkout(change_checkout_params(b, ch, expires_at=expires_at, s=s),
                                            idempotency_key=f"change-checkout:{ch['id']}:{attempt}")
    except stripe.StripeError:
        log.exception("could not create checkout session for a change to %s", b["ref"])
        raise Unavailable("We couldn't open the secure payment page. Please try again in a moment.",
                          code="payment_provider_unavailable")
    conn.execute(
        """INSERT INTO payments (booking_id, change_id, livemode, checkout_session_id, amount_cents, currency,
               status, checkout_url, expires_at)
           VALUES (%s, %s, %s, %s, %s, 'usd', 'open', %s, %s)""",
        (b["id"], ch["id"], session["livemode"], session["id"], ch["delta_cents"], session["url"], expires_at))
    conn.execute("""UPDATE ride_changes SET status = 'awaiting_payment', expires_at = %s, updated_at = %s
                    WHERE id = %s""", (expires_at, now, ch["id"]))
    return session["url"]


def start_checkout(token: str, *, now: datetime | None = None, s: Settings | None = None) -> str:
    """Return a Stripe Checkout URL for an approved booking (reusing a live session)."""
    s = s or get_settings()
    now = now or datetime.now(timezone.utc)
    with tx() as conn:
        b = bookings.by_token(conn, token, lock=True)
        # Clients need payments live; the owner's test trip only needs them possible (see test_trip.py).
        if not (payments_possible(s) if b["is_test"] else payments_live(s)):
            raise Unavailable("Online payment is not switched on yet. We will contact you to arrange payment.")
        if b["status"] == Status.EXPIRED:            # its hold lapsed and the time was released
            raise Conflict("The hold on this trip has lapsed. Please request it again.", code="hold_lapsed")
        if b["status"] != Status.PAYMENT_PENDING:
            raise Conflict("This trip is not awaiting payment.", code="not_payable")
        hold = conn.execute("SELECT * FROM reservations WHERE booking_id = %s AND released_at IS NULL",
                            (b["id"],)).fetchone()
        if not hold or hold["kind"] != "hold" or hold["expires_at"] <= now:
            raise Conflict("The hold on this trip has lapsed. Please request it again.", code="hold_lapsed")

        existing = conn.execute(
            """SELECT * FROM payments WHERE booking_id = %s AND status = 'open' AND change_id IS NULL
               AND amount_cents = %s AND expires_at > %s ORDER BY created_at DESC LIMIT 1""",
            (b["id"], b["amount_cents"], now + REUSE_IF_VALID_FOR)).fetchone()
        if existing:
            return existing["checkout_url"]

        # Stripe sessions live >= 30 min. Extend a nearly-lapsed hold to cover that, but
        # never past the moment the car has to leave.
        expires_at = hold["expires_at"]
        if expires_at < now + STRIPE_MIN_SESSION:
            expires_at = now + STRIPE_MIN_SESSION
            if expires_at > b["service_start"]:
                raise Conflict("Too close to the trip to pay online — please call us.", code="too_late_for_payment")
            conn.execute("UPDATE reservations SET expires_at = %s WHERE id = %s", (expires_at, hold["id"]))

        attempt = conn.execute("SELECT count(*) AS n FROM payments WHERE booking_id = %s",
                               (b["id"],)).fetchone()["n"]
        try:
            session = gateway().create_checkout(checkout_params(b, expires_at=expires_at, s=s),
                                                idempotency_key=f"checkout:{b['id']}:{attempt}")
        except stripe.StripeError:
            log.exception("could not create checkout session for %s", b["ref"])
            raise Unavailable("We couldn't open the secure payment page. Please try again in a moment.",
                              code="payment_provider_unavailable")
        conn.execute(
            """INSERT INTO payments (booking_id, livemode, checkout_session_id, amount_cents, currency,
                   status, checkout_url, expires_at)
               VALUES (%s, %s, %s, %s, 'usd', 'open', %s, %s)""",
            (b["id"], session["livemode"], session["id"], b["amount_cents"], session["url"], expires_at))
        return session["url"]


# ------------------------------------------------------------------ webhook
def verify_and_parse(raw_body: bytes, signature: str | None, s: Settings | None = None) -> dict:
    s = s or get_settings()
    secret = webhook_secret(s)
    if not secret:
        raise Unavailable("Webhook secret not configured.")
    try:
        stripe.WebhookSignature.verify_header(raw_body.decode("utf-8"), signature, secret,
                                              tolerance=300)
    except (stripe.SignatureVerificationError, ValueError, UnicodeDecodeError):
        raise Forbidden("Invalid Stripe signature.")
    return json.loads(raw_body)


def handle_event(raw_body: bytes, signature: str | None, *, now: datetime | None = None,
                 s: Settings | None = None) -> str:
    """Process one webhook delivery. Returns a short outcome string for logs/tests."""
    s = s or get_settings()
    now = now or datetime.now(timezone.utc)
    event = verify_and_parse(raw_body, signature, s)
    with tx() as conn:
        fresh = conn.execute(
            """INSERT INTO stripe_events (id, type, livemode) VALUES (%s, %s, %s)
               ON CONFLICT (id) DO NOTHING RETURNING id""",
            (event["id"], event["type"], bool(event.get("livemode")))).fetchone()
        if not fresh:
            return "duplicate"
        if bool(event.get("livemode")) != s.is_production:
            outcome = "ignored_mode_mismatch"
        else:
            outcome = _dispatch(conn, event, now)
        conn.execute("UPDATE stripe_events SET outcome = %s WHERE id = %s", (outcome, event["id"]))
    session = event["data"]["object"]
    if outcome == "paid_flagged_for_review":          # money the trip isn't waiting for: it goes straight back
        refund_late_payment(session["id"], now=now)
    elif outcome == "change_not_applied":             # a change paid for once it could no longer be made
        from . import ride_changes
        ride_changes.refund_unapplied(session["id"], now=now)
    elif outcome == "confirmed":                      # any other payment page for this trip can't be paid now
        close_checkouts(session["metadata"]["booking_id"])
    return outcome


def _dispatch(conn, event: dict, now: datetime) -> str:
    obj = event["data"]["object"]
    etype = event["type"]
    if etype in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        if obj.get("payment_status") != "paid":
            return "awaiting_async_payment"
        return _session_paid(conn, obj, now)
    if etype == "checkout.session.async_payment_failed":
        conn.execute("UPDATE payments SET status = 'failed', updated_at = %s WHERE checkout_session_id = %s "
                     "AND status = 'open'", (now, obj["id"]))
        return "payment_failed"
    if etype == "checkout.session.expired":
        closed = conn.execute("UPDATE payments SET status = 'expired', updated_at = %s WHERE checkout_session_id = %s "
                              "AND status = 'open' RETURNING change_id", (now, obj["id"])).fetchone()
        if closed and closed["change_id"]:            # a ride change nobody paid for: the ride stays as it was
            conn.execute("""UPDATE ride_changes SET status = 'expired', updated_at = %s
                            WHERE id = %s AND status = 'awaiting_payment'""", (now, closed["change_id"]))
        return "session_expired"
    if etype == "charge.refunded":
        return _charge_refunded(conn, obj, now)
    return "ignored_type"


def _flag(conn, booking_id, flag: str, note: str, now: datetime) -> None:
    conn.execute("UPDATE bookings SET review_flag = %s, updated_at = %s WHERE id = %s", (flag, now, booking_id))
    bookings.log_event(conn, booking_id, "stripe", None, None, note)


def _session_paid(conn, session: dict, now: datetime) -> str:
    pay = conn.execute("SELECT * FROM payments WHERE checkout_session_id = %s FOR UPDATE",
                       (session["id"],)).fetchone()
    if not pay:
        ref = (session.get("metadata") or {}).get("booking_id")
        log.error("paid session %s has no payment record (booking %s)", session["id"], ref)
        return "unknown_session"
    meta_booking = (session.get("metadata") or {}).get("booking_id")
    if (session.get("amount_total") != pay["amount_cents"] or session.get("currency") != "usd"
            or meta_booking != str(pay["booking_id"])):
        _flag(conn, pay["booking_id"], "payment_mismatch",
              f"session {session['id']} amount/currency/metadata did not match — not confirmed", now)
        return "mismatch_flagged"
    if pay["status"] in ("paid", "partially_refunded", "refunded", "duplicate"):
        return "already_paid"
    if pay["change_id"]:                              # the difference for a ride change
        from . import ride_changes
        return ride_changes.on_paid(conn, pay, session, now)
    b = bookings.get(conn, pay["booking_id"], lock=True)
    if b["status"] != Status.PAYMENT_PENDING:
        return _unwanted_payment(conn, pay, session, b, now)
    conn.execute(
        """UPDATE payments SET status = 'paid', payment_intent_id = %s, paid_at = %s, updated_at = %s
           WHERE id = %s""", (session.get("payment_intent"), now, now, pay["id"]))
    after = bookings.confirm_paid(conn, b, paid_cents=pay["amount_cents"], now=now)
    return "confirmed" if after["status"] == Status.CONFIRMED else "paid_flagged_for_review"


def _unwanted_payment(conn, pay: dict, session: dict, b: dict, now: datetime) -> str:
    """Money for a trip that isn't waiting for it: paid after the trip was cancelled, declined or released, or on a
    second payment page once the trip was already paid. It is recorded and flagged here, and refunded in full as
    soon as this commits (refund_late_payment), which clears the flag."""
    twice = conn.execute("""SELECT 1 FROM payments WHERE booking_id = %s AND id <> %s AND change_id IS NULL
                            AND status IN ('paid', 'partially_refunded')""", (b["id"], pay["id"])).fetchone()
    conn.execute(
        """UPDATE payments SET status = %s, payment_intent_id = %s, paid_at = %s, updated_at = %s
           WHERE id = %s""", ("duplicate" if twice else "paid", session.get("payment_intent"), now, now, pay["id"]))
    late = b["status"] in (Status.EXPIRED, Status.CANCELLED, Status.DECLINED)
    note = (f"payment received after the trip was {b['status']} — refunding it in full" if late else
            "a second payment for a trip already paid — refunding it in full")
    if b["review_flag"]:                       # keep what the owner is already asked to look at
        bookings.log_event(conn, b["id"], "stripe", None, None, note)
    else:
        _flag(conn, b["id"], "late_payment" if late else "paid_twice", note, now)
    return "paid_flagged_for_review"


def _refund_email(payment_id, refunded_cents: int) -> str:
    """The key of a 'Refund issued' email: one per payment and total refunded, however often Stripe reports it."""
    return f"refunded:{payment_id}:{refunded_cents}"


def _charge_refunded(conn, charge: dict, now: datetime) -> str:
    pay = conn.execute("SELECT * FROM payments WHERE payment_intent_id = %s FOR UPDATE",
                       (charge.get("payment_intent"),)).fetchone()
    if not pay:
        return "unknown_payment"
    refunded = int(charge.get("amount_refunded") or 0)
    if refunded <= pay["refunded_cents"]:
        return "refund_already_recorded"
    b = bookings.get(conn, pay["booking_id"], lock=True)
    if pay["status"] == "duplicate":                  # a second payment going back: the trip's own money is untouched
        conn.execute("UPDATE payments SET refunded_cents = %s, updated_at = %s WHERE id = %s",
                     (refunded, now, pay["id"]))
        bookings.log_event(conn, b["id"], "stripe", None, None, f"second payment refunded: {refunded} cents")
        notifications.enqueue(conn, "refunded", b, dedupe=_refund_email(pay["id"], refunded),
                              refund_cents=refunded - pay["refunded_cents"], stars_returned=0)
        return "refund_recorded"
    status = "refunded" if refunded >= pay["amount_cents"] else "partially_refunded"
    conn.execute("UPDATE payments SET refunded_cents = %s, status = %s, updated_at = %s WHERE id = %s",
                 (refunded, status, now, pay["id"]))
    bookings.log_event(conn, b["id"], "stripe", None, None, f"refund recorded: {refunded} cents total")
    for_change = refunded <= pay["change_refund_cents"]          # what a ride change gave back (services/money.py)
    if b["status"] in HOLDS_CALENDAR and not for_change:   # money back on a trip that is still on: the owner decides
        _flag(conn, b["id"], "refunded_outside_cancellation",
              "refund issued while trip still active — cancel it in admin if the trip is off", now)
    back = rewards.settle(conn, b, now=now, actor="stripe")     # Stars follow the money
    notifications.enqueue(conn, "refunded", b, dedupe=_refund_email(pay["id"], refunded),
                          refund_cents=refunded - pay["refunded_cents"], stars_returned=back["returned"])
    analytics.enqueue_refund(conn, b, pay["id"], refunded, refunded - pay["refunded_cents"])
    return "refund_recorded"


# ------------------------------------------------------------------- refund
def close_checkouts(booking_id) -> int:
    """Close Stripe's payment page for a trip that is no longer waiting for payment (cancelled, or the hold
    released), so a page still open in another tab can't take money for it. Returns how many were closed. A page
    Stripe won't close was paid a moment ago: that payment is refunded when its message arrives (late payment)."""
    with tx() as conn:
        rows = conn.execute("SELECT id, checkout_session_id FROM payments WHERE booking_id = %s AND status = 'open'",
                            (booking_id,)).fetchall()
    closed = 0
    for r in rows:
        try:
            gateway().expire_checkout(r["checkout_session_id"])
        except Exception:                        # paid just now, or Stripe unreachable: see the docstring
            log.warning("could not close checkout session %s", r["checkout_session_id"], exc_info=True)
            continue
        with tx() as conn:
            conn.execute("UPDATE payments SET status = 'expired', updated_at = now() WHERE id = %s AND status = 'open'",
                         (r["id"],))
        closed += 1
    return closed


def settle_cancellation(outcome: dict, *, now: datetime | None = None) -> bool:
    """After a cancellation commits: close Stripe's page if nothing was paid; else send the refund owed to Stripe,
    then queue the cancellation emails worded by Stripe's answer, so neither the rider nor the owner reads that
    money is on its way when it isn't. Returns whether the refund went (True when none was owed: those emails
    were queued with the cancellation)."""
    if not outcome["was_paid"]:
        close_checkouts(outcome["booking_id"])
    if not outcome["refund_due"]:
        return True
    with tx() as conn:                     # each payment's total once its part is back, as Stripe will report it
        totals = {pid: money.given_back(conn, pid) + cents for pid, cents in outcome["refunds"]}
    ok = all([refund(pid, cents) for pid, cents in outcome["refunds"]])     # every part is sent, even after a failure
    with tx() as conn:
        bookings.cancellation_emails(conn, outcome, now=now or datetime.now(timezone.utc), refund_failed=not ok)
        if ok:                             # that email gave the refund: "Refund issued" would only repeat it
            b = bookings.get(conn, outcome["booking_id"])
            for pid, cents in outcome["refunds"]:
                notifications.already_told(conn, "refunded", b, dedupe=_refund_email(pid, totals[pid]),
                                           refund_cents=cents, stars_returned=0)
    return ok


def refund_late_payment(session_id: str, *, now: datetime) -> bool:
    """Money the trip wasn't waiting for (see _unwanted_payment): a payment after the trip was cancelled, declined
    or released, or a second payment for a trip already paid. All of it goes back at once and the rider is told.
    The owner has nothing to do unless Stripe refuses the refund: then the trip is flagged 'refund failed' and the
    rider is told the refund is being arranged."""
    with tx() as conn:
        pay = conn.execute("SELECT * FROM payments WHERE checkout_session_id = %s", (session_id,)).fetchone()
    if not pay or pay["status"] not in ("paid", "partially_refunded", "duplicate"):
        return False
    owed = pay["amount_cents"] - pay["refunded_cents"]
    ok = refund(pay["id"], owed) if owed > 0 else True
    with tx() as conn:
        b = bookings.get(conn, pay["booking_id"], lock=True)
        if ok and b["review_flag"] in ("late_payment", "paid_twice"):
            conn.execute("UPDATE bookings SET review_flag = NULL, updated_at = %s WHERE id = %s", (now, b["id"]))
        what = "second payment" if pay["status"] == "duplicate" else "late payment"
        bookings.log_event(conn, b["id"], "stripe", None, None,
                           f"{what} refunded in full" if ok else f"{what}: the refund failed")
        notifications.enqueue(conn, "late_payment_refunded", b, dedupe=f"late_payment_refunded:{pay['id']}",
                              refund_cents=owed, refund_failed=not ok)
    return ok


def refund(payment_id, amount_cents: int, *, key: str | None = None) -> bool:
    """Create a refund with Stripe after the cancellation (or ride change) has committed. The
    charge.refunded webhook records it. On failure the booking is flagged."""
    with tx() as conn:
        pay = conn.execute("SELECT * FROM payments WHERE id = %s", (payment_id,)).fetchone()
    if not pay or not pay["payment_intent_id"] or amount_cents <= 0:
        return False
    try:
        gateway().refund(pay["payment_intent_id"], amount_cents,
                         idempotency_key=key or f"refund:{payment_id}:{pay['refunded_cents'] + amount_cents}")
        return True
    except Exception as e:  # network or Stripe error: never lose track of money owed
        log.exception("refund failed for payment %s", payment_id)
        with tx() as conn:
            _flag(conn, pay["booking_id"], "refund_failed", f"automatic refund failed: {e}"[:300],
                  datetime.now(timezone.utc))
        return False
