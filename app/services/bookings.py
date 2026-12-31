"""Booking lifecycle: request -> approve (hold) -> confirm -> trip statuses -> done.

Every public function takes an open connection and runs inside the caller's
transaction, so a state change, its audit event, its calendar row and its
email are committed together or not at all.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

import psycopg
from psycopg.types.json import Jsonb

from ..config import Settings
from ..db import DRIVER_ID, VEHICLE_ID
from ..domain import meeting
from ..domain.catalog import Catalog, get_catalog
from ..domain.preferences import JourneyPreferences
from ..domain.pricing import TripRequest
from ..domain.status import ACTIVE_TRIP, Status, assert_transition
from ..errors import Conflict, Invalid, NotFound
from ..security import booking_ref, token_hash, trip_token
from . import analytics, availability, money, notifications, policy, rewards

MIN_PAYMENT_WINDOW = timedelta(minutes=35)   # Stripe Checkout sessions must live >= 30 minutes
PAYMENT_REMINDER = timedelta(minutes=10)     # an instant reservation still unpaid this long after gets a reminder
STRIPE_MESSAGE_GRACE = timedelta(minutes=10) # a hold whose payment page may just have been paid waits this long


@dataclass(frozen=True)
class Contact:
    name: str
    email: str
    phone: str


@dataclass(frozen=True)
class TripDetails:
    pickup_address: str
    dropoff_address: str
    flight_number: Optional[str] = None
    notes: Optional[str] = None
    pickup_style: Optional[str] = None      # airport pickups: meet (inside) | curbside — domain/meeting.py
    terminal: Optional[str] = None


# ------------------------------------------------------------------ helpers
def get(conn: psycopg.Connection, booking_id, *, lock: bool = False) -> dict:
    row = conn.execute("SELECT * FROM bookings WHERE id = %s" + (" FOR UPDATE" if lock else ""),
                       (booking_id,)).fetchone()
    if not row:
        raise NotFound("Booking not found.")
    return row


def by_token(conn: psycopg.Connection, token: str, *, lock: bool = False) -> dict:
    row = conn.execute("SELECT * FROM bookings WHERE access_token_hash = %s" + (" FOR UPDATE" if lock else ""),
                       (token_hash(token),)).fetchone()
    if not row:
        raise NotFound("This trip link is not valid.")
    return row


def log_event(conn, booking_id, actor: str, from_status, to_status, note: str | None = None) -> None:
    conn.execute("""INSERT INTO booking_events (booking_id, actor, from_status, to_status, note)
                    VALUES (%s, %s, %s, %s, %s)""",
                 (booking_id, actor, str(from_status) if from_status else None,
                  str(to_status) if to_status else None, note))


def _set_status(conn, b: dict, target: Status, actor: str, now: datetime, note: str | None = None,
                **columns) -> dict:
    assert_transition(b["status"], target)
    sets = ", ".join(f"{k} = %({k})s" for k in columns)
    params = {"id": b["id"], "status": str(target), "now": now, **columns}
    row = conn.execute(
        f"UPDATE bookings SET status = %(status)s, updated_at = %(now)s{', ' + sets if sets else ''} "
        f"WHERE id = %(id)s RETURNING *", params).fetchone()
    log_event(conn, b["id"], actor, b["status"], target, note)
    return row


def _times(conn, booking_id, status: Status) -> int:
    """How many times the trip has been moved to `status` (counting the move just made)."""
    return conn.execute("SELECT count(*) AS n FROM booking_events WHERE booking_id = %s AND to_status = %s",
                        (booking_id, str(status))).fetchone()["n"]


def release_reservation(conn, booking_id, now: datetime, reason: str) -> None:
    conn.execute("""UPDATE reservations SET released_at = %s, release_reason = %s
                    WHERE booking_id = %s AND released_at IS NULL""", (now, reason, booking_id))


# ------------------------------------------------------------------ request
def _review_flag(quote: dict, prefs: JourneyPreferences) -> Optional[str]:
    """Anything the owner must check before approving, beyond the calendar."""
    if quote["needs_review"]:
        return "capacity_review"
    if prefs.wants_child_seat:
        return "child_seat_check"
    return None


def create(conn: psycopg.Connection, *, quote_id, contact: Contact, trip: TripDetails,
           preferences: JourneyPreferences, remember: bool, accepted_policy_version: str,
           source: Optional[str], cat: Catalog, now: datetime, attribution: Optional[dict] = None,
           instant: bool = False, settings: Optional[Settings] = None, is_test: bool = False,
           resources: Optional[tuple[uuid.UUID, uuid.UUID]] = None,
           fallback_to_request: bool = True, use_stars: bool = False, referral_code: Optional[str] = None,
           stars_customer: Optional[str] = None, expected_amount_cents: Optional[int] = None) -> tuple[dict, str]:
    """Turn a quote into a reservation. Returns (booking, trip_token).

    Celeste Stars (services/rewards.py): use_stars spends as many Stars as the fare allows, only if
    stars_customer (the customer this device has verified) owns the email; referral_code gives a new rider a
    friend's first-ride discount. The server works out every amount; if the total differs from
    expected_amount_cents (what the rider was shown), nothing is reserved ("amount_changed").

    instant=True (decided by the caller from quotes.instant_allowed) holds the slot
    straight away and moves to payment, with no owner approval in between.
    resources=(vehicle_id, driver_id) chooses what an instant booking holds (default: the fleet's car).
    If the time turned tight since it was priced, an instant booking becomes a request, or, with
    fallback_to_request=False (reservations go straight to payment), is refused as taken.
    """
    q = conn.execute("SELECT * FROM quotes WHERE id = %s FOR UPDATE", (quote_id,)).fetchone()
    if not q:
        raise NotFound("Quote not found — please price the trip again.")
    if q["expires_at"] <= now:
        raise Conflict("This price has expired. Please price the trip again.", code="quote_expired")
    if not q["eligible"] or q["amount_cents"] is None:
        raise Conflict("This trip can't be requested online. Please send a custom request.",
                       code="not_bookable")
    terms = policy.current(conn)
    if accepted_policy_version != terms.version:
        raise Conflict("Our cancellation terms have just been updated. Please read them and reserve again.",
                       code="policy_changed")
    if conn.execute("SELECT 1 FROM bookings WHERE quote_id = %s", (quote_id,)).fetchone():
        raise Conflict("This quote has already been used for a request.", code="quote_used")

    try:
        style, terminal = meeting.choose(q["origin"], trip.pickup_style, trip.terminal)
    except meeting.MeetingError as e:
        raise Invalid(str(e), code="bad_meeting")

    email = contact.email.strip().lower()
    customer = conn.execute(
        """INSERT INTO customers (email, full_name, phone) VALUES (%s, %s, %s)
           ON CONFLICT (email) DO UPDATE SET updated_at = customers.updated_at
           RETURNING id""", (email, contact.name, contact.phone)).fetchone()
    customer_id = rewards.resolve(conn, customer["id"])      # an email the owner merged collects Stars there
    offer = None
    snap = q["snapshot"] or {}
    if (use_stars or referral_code) and not is_test:
        offer = rewards.offer(conn, fare_cents=q["amount_cents"], email=email, phone=contact.phone,
                              use_stars=use_stars, verified_customer=stars_customer,
                              referral_code_given=referral_code, lock=True, list_cents=snap.get("list_cents"),
                              floor_cents=int(snap.get("floor_cents") or 0))
    credits = offer.credits if offer else rewards.Credits(q["amount_cents"])
    if expected_amount_cents is not None and expected_amount_cents != credits.amount_cents:
        raise Conflict("The total has changed since it was shown. Please check it and reserve again.",
                       code="amount_changed")

    # Retry on the (astronomically unlikely) reference collision.
    for _ in range(5):
        ref = booking_ref()
        if not conn.execute("SELECT 1 FROM bookings WHERE ref = %s", (ref,)).fetchone():
            break
    booking_id = uuid.uuid4()
    token = trip_token(booking_id)
    booking = conn.execute(
        """INSERT INTO bookings (id, ref, quote_id, customer_id, contact_name, contact_email, contact_phone,
               status, service, hours, pickup_at, service_start, service_end, pickup_address, dropoff_address,
               flight_number, passengers, large_bags, carry_ons, notes, preferences, remember_preferences,
               policy_version, refund_tiers, amount_cents, access_token_hash, review_flag, source, attribution,
               instant, is_test, fare_cents, standard_cents, stars_spent, stars_cents, referral_code, referral_cents,
               pickup_style, terminal, created_at, updated_at)
           VALUES (%(id)s, %(ref)s, %(quote)s, %(customer)s, %(name)s, %(email)s, %(phone)s, 'requested',
               %(service)s, %(hours)s, %(pickup_at)s, %(start)s, %(end)s, %(pickup)s, %(drop)s, %(flight)s,
               %(pax)s, %(bags)s, %(carry)s,
               %(notes)s, %(prefs)s, %(remember)s, %(policy)s, %(tiers)s, %(amount)s, %(token_hash)s, %(flag)s,
               %(source)s, %(attribution)s, %(instant)s, %(is_test)s, %(fare)s, %(standard)s, %(stars)s, %(stars_cents)s,
               %(ref_code)s, %(ref_cents)s, %(style)s, %(terminal)s, %(now)s, %(now)s)
           RETURNING *""",
        {"id": booking_id, "token_hash": token_hash(token), "ref": ref, "quote": q["id"],
         "customer": customer_id, "name": contact.name, "email": email, "phone": contact.phone,
         "service": q["service"], "hours": q["hours"], "pickup_at": q["pickup_at"], "start": q["service_start"],
         "end": q["service_end"], "pickup": trip.pickup_address, "drop": trip.dropoff_address,
         "flight": trip.flight_number, "pax": q["passengers"], "bags": q["large_bags"], "carry": q["carry_ons"], "notes": trip.notes,
         "prefs": Jsonb(preferences.model_dump()), "remember": remember, "policy": terms.version,
         "tiers": Jsonb(terms.pairs()),
         "amount": credits.amount_cents, "flag": _review_flag(q, preferences),
         "source": (source or "")[:120] or None, "attribution": Jsonb(attribution) if attribution else None,
         "instant": instant, "is_test": is_test, "fare": credits.fare_cents, "stars": credits.stars,
         "standard": None if is_test else snap.get("standard_cents"),      # the owner's $1 test ride has no rate
         "style": style, "terminal": terminal,
         "stars_cents": credits.stars_cents, "ref_code": offer.referral_code if offer else None,      # kept with no discount too: the referrer earns
         "ref_cents": credits.referral_cents, "now": now}).fetchone()
    log_event(conn, booking["id"], "customer", None, Status.REQUESTED)
    if offer:
        rewards.on_reserved(conn, booking, offer, now=now)
    if instant:
        held = {"vehicle_id": resources[0], "driver_id": resources[1]} if resources else {}
        try:
            with conn.transaction():   # savepoint: a tight time falls back to a request, nothing half-written
                booking = approve(conn, booking["id"], now=now, settings=settings, actor="system",
                                  hold_minutes=settings.instant_hold_minutes, **held)
        except Conflict as e:
            if e.code != "needs_owner":
                raise
            if not fallback_to_request:
                raise Conflict("That time has just been taken. Please choose another.", code="slot_taken")
            conn.execute("UPDATE bookings SET instant = false WHERE id = %s", (booking["id"],))
            booking, instant = get(conn, booking["id"]), False
    if not instant:                      # instant trips reach the owner once paid (owner_confirmed)
        notifications.enqueue(conn, "request_received", booking)
        notifications.enqueue(conn, "owner_new_request", booking)
    return booking, token


# ------------------------------------------------------------------ calendar
def release_expired_holds(conn: psycopg.Connection, now: datetime) -> list[dict]:
    """Release lapsed payment holds and mark their bookings expired.
    Runs at the start of every approval and from the background sweeper.

    Stripe's payment page closes when the hold does, so a rider can pay up to the last second, and Stripe's
    message can take a little longer to arrive. While a page is still open as far as we know (no message that it
    was paid or closed), the hold is kept a few minutes more, so that payment confirms the trip instead of being
    refunded as a late payment."""
    rows = conn.execute(
        """WITH released AS (
               UPDATE reservations r SET released_at = %(now)s, release_reason = 'hold_expired'
               WHERE kind = 'hold' AND released_at IS NULL AND expires_at <= %(now)s
                 AND (expires_at <= %(grace)s OR NOT EXISTS (
                        SELECT 1 FROM payments p WHERE p.booking_id = r.booking_id AND p.status = 'open'))
               RETURNING booking_id)
           UPDATE bookings b SET status = 'expired', updated_at = %(now)s
           FROM released r WHERE b.id = r.booking_id AND b.status = 'payment_pending'
           RETURNING b.*""", {"now": now, "grace": now - STRIPE_MESSAGE_GRACE}).fetchall()
    for b in rows:
        log_event(conn, b["id"], "system", Status.PAYMENT_PENDING, Status.EXPIRED, "payment hold lapsed")
        back = rewards.settle(conn, b, now=now)              # Stars spent on an unpaid trip come back
        notifications.withdraw(conn, b["id"], *notifications.STALE_ONCE_ENDED)
        notifications.enqueue(conn, "expired", b, stars_returned=back["returned"])
    return rows


def _job(conn: psycopg.Connection, cat: Catalog, b: dict) -> availability.Job:
    """The booking's place in the chauffeur's day: its own window, where it starts and ends, its risk."""
    q = conn.execute("SELECT origin, destination, service FROM quotes WHERE id = %s", (b["quote_id"],)).fetchone()
    req = TripRequest(service=q["service"], origin=q["origin"], destination=q["destination"],
                      pickup_at=b["pickup_at"], passengers=b["passengers"], large_bags=b["large_bags"],
                      hours=b["hours"])
    return availability.job_for(cat, req, b["service_start"], b["service_end"])


def approve(conn: psycopg.Connection, booking_id, *, now: datetime, settings: Settings,
            amount_cents: Optional[int] = None, adjust_reason: Optional[str] = None,
            vehicle_id=VEHICLE_ID, driver_id=DRIVER_ID, actor: str = "admin",
            hold_minutes: Optional[int] = None, use_stars: bool = False) -> dict:
    """Owner accepts a request: hold the vehicle and driver, then offer payment.

    Overlap safety comes from the reservations exclusion constraints: if two
    approvals race for overlapping windows, PostgreSQL lets exactly one commit.
    The room between trips (drives and buffers) is checked by availability.fit under a
    per-chauffeur lock, so two approvals can never squeeze in next to each other.
    A "tight" time (fits only if everything runs on time) needs the owner: the
    instant path (actor="system") refuses it with code "needs_owner".
    """
    b = get(conn, booking_id, lock=True)
    assert_transition(b["status"], Status.PAYMENT_PENDING)
    # amount_cents is the owner's price for the trip (the fare); Stars and a friend's discount still come off it
    fare = b["fare_cents"] if amount_cents is None else amount_cents
    if fare <= 0:
        raise Invalid("Price must be positive.")
    if fare != b["fare_cents"] and not (adjust_reason or "").strip():
        raise Invalid("Give a reason when changing the quoted price — the rider will see the new total.")

    release_expired_holds(conn, now)
    hold_until = min(now + timedelta(minutes=hold_minutes or settings.hold_minutes), b["service_start"])
    if hold_until - now < MIN_PAYMENT_WINDOW:
        raise Conflict("Too close to the trip to take online payment. Decline, or call the rider.",
                       code="too_late_for_payment")
    cat = get_catalog()
    job = _job(conn, cat, b)
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"calendar:{driver_id}",))
    verdict = availability.fit(conn, cat, job, now, settings, vehicle_id=vehicle_id, driver_id=driver_id)
    if verdict not in availability.BOOKABLE:
        raise Conflict("The car or driver is already reserved for an overlapping time.", code="slot_taken")
    if verdict == "tight" and actor == "system":
        raise Conflict("This time sits close to another trip and needs the owner's confirmation.",
                       code="needs_owner")
    try:
        with conn.transaction():  # savepoint: an overlap must not poison the outer transaction
            conn.execute(
                """INSERT INTO reservations (booking_id, vehicle_id, driver_id, during, kind, expires_at,
                                             start_place, end_place, risk)
                   VALUES (%s, %s, %s, tstzrange(%s, %s, '[)'), 'hold', %s, %s, %s, %s)""",
                (b["id"], vehicle_id, driver_id, b["service_start"], b["service_end"], hold_until,
                 job.origin, job.end_place, job.risk))
    except psycopg.errors.ExclusionViolation:
        raise Conflict("The car or driver is already reserved for an overlapping time.", code="slot_taken")

    priced = rewards.reprice(conn, b, fare, now=now) if fare != b["fare_cents"] else {}
    if use_stars:                        # the owner applies the rider's Stars by hand (services/rewards.py)
        priced.update(rewards.apply_by_owner(conn, b, fare_cents=fare, now=now,
                                             referral_cents=priced.get("referral_cents", b["referral_cents"])))
    row = _set_status(conn, b, Status.PAYMENT_PENDING, actor, now, note=adjust_reason or (
                          "instant reservation" if actor == "system" else None),
                      vehicle_id=vehicle_id, driver_id=driver_id,
                      price_adjust_reason=(adjust_reason or None), approved_at=now, **priced)
    if actor != "system":                # the owner approved a request: here is how to pay
        changed = {"was_cents": b["fare_cents"], "fare_cents": fare} if fare != b["fare_cents"] else {}
        notifications.enqueue(conn, "payment_link", row, hold_until=hold_until, **changed)
    elif hold_until - now >= 2 * PAYMENT_REMINDER:
        # An instant reservation goes straight to Stripe, so no email now. Only if payment still hasn't gone
        # through a little later does a reminder go, with the way back to pay; paying withdraws it.
        notifications.enqueue(conn, "finish_payment", row, hold_until=hold_until, send_after=now + PAYMENT_REMINDER)
    return row


def decline(conn: psycopg.Connection, booking_id, *, reason: str | None, now: datetime) -> dict:
    b = get(conn, booking_id, lock=True)
    row = _set_status(conn, b, Status.DECLINED, "admin", now, note=reason, cancelled_at=now,
                      cancel_reason=reason)
    back = rewards.settle(conn, row, now=now, actor="admin")
    notifications.withdraw(conn, row["id"], *notifications.STALE_ONCE_ENDED)
    notifications.enqueue(conn, "declined", row, reason=reason, stars_returned=back["returned"])
    return row


def confirm_paid(conn: psycopg.Connection, b: dict, *, paid_cents: int, now: datetime) -> dict:
    """Called by the payment webhook with the booking row locked. Converts the
    hold into a confirmed reservation; if the hold is gone, flags for review."""
    if b["status"] != Status.PAYMENT_PENDING:
        flag = "late_payment" if b["status"] in (Status.EXPIRED, Status.CANCELLED, Status.DECLINED) else None
        if flag:
            conn.execute("UPDATE bookings SET review_flag = %s, updated_at = %s WHERE id = %s",
                         (flag, now, b["id"]))
            log_event(conn, b["id"], "stripe", b["status"], None, "payment received after hold ended — refund or reinstate")
        return b
    held = conn.execute(
        """UPDATE reservations SET kind = 'confirmed', expires_at = NULL
           WHERE booking_id = %s AND released_at IS NULL RETURNING id""", (b["id"],)).fetchone()
    if not held:
        conn.execute("UPDATE bookings SET review_flag = 'late_payment', updated_at = %s WHERE id = %s",
                     (now, b["id"]))
        log_event(conn, b["id"], "stripe", b["status"], None, "payment received but hold already released")
        return get(conn, b["id"])
    row = _set_status(conn, b, Status.CONFIRMED, "stripe", now, confirmed_at=now)
    if row["remember_preferences"]:
        conn.execute("UPDATE customers SET saved_preferences = %s, updated_at = %s WHERE id = %s",
                     (Jsonb(row["preferences"]), now, row["customer_id"]))
    rewards.on_paid(conn, row, now=now)            # a referred first ride: the referrer is recorded
    notifications.withdraw(conn, row["id"], "finish_payment")
    notifications.enqueue(conn, "confirmed", row, paid_cents=paid_cents, now=now,
                          stars=rewards.confirmation(conn, row, now=now))
    if not row["is_test"]:
        notifications.enqueue(conn, "owner_confirmed", row, paid_cents=paid_cents)
    analytics.enqueue_purchase(conn, row, paid_cents)
    return row


# --------------------------------------------------------------- operations
def advance(conn: psycopg.Connection, booking_id, target: Status, *, now: datetime, actor: str = "admin",
            note: str | None = None, retention_hours: int = 0) -> dict:
    """Owner taps En route / Arrived / In vehicle / Completed."""
    b = get(conn, booking_id, lock=True)
    extra = {}
    if target == Status.COMPLETED:
        extra["completed_at"] = now
    if target == Status.EN_ROUTE:
        # one active trip per driver: tracking must never attach to the wrong booking
        busy = conn.execute(
            """SELECT ref FROM bookings WHERE driver_id = %s AND id <> %s
               AND status IN ('en_route', 'arrived', 'in_vehicle')""", (b["driver_id"], b["id"])).fetchone()
        if busy:
            raise Conflict(f"Finish trip {busy['ref']} before starting another.", code="driver_busy")
        extra["trip_started_at"] = now
    row = _set_status(conn, b, target, actor, now, note, **extra)
    if target == Status.CONFIRMED:   # "En route" was undone: discard any location taken, and put the rider right
        conn.execute("DELETE FROM positions WHERE booking_id = %s", (b["id"],))
        last = conn.execute("""SELECT status FROM outbox WHERE booking_id = %s AND kind = 'en_route'
                               ORDER BY id DESC LIMIT 1""", (b["id"],)).fetchone()
        notifications.withdraw(conn, b["id"], "en_route")          # not gone yet: then it never will
        if last and last["status"] in ("sent", "suppressed"):     # gone: say it was a mistake
            notifications.enqueue(conn, "en_route_undone", row,
                                  dedupe=f"en_route_undone:{row['id']}:{_times(conn, b['id'], Status.CONFIRMED)}")
    if target == Status.EN_ROUTE:    # set off for real after an undo: a correction still waiting is out of date
        notifications.withdraw(conn, b["id"], "en_route_undone")
    if target in (Status.EN_ROUTE, Status.ARRIVED):
        v = conn.execute("SELECT display_name, color, plate FROM vehicles WHERE id = %s",
                         (row["vehicle_id"],)).fetchone()
        d = conn.execute("SELECT display_name FROM drivers WHERE id = %s", (row["driver_id"],)).fetchone()
        line = " ".join(x for x in ((v or {}).get("color"), (v or {}).get("display_name")) if x)
        if v and v.get("plate"):
            line += f", plate {v['plate']}"
        # one email each time: setting off again after an undo, even within the minute, tells the rider again
        notifications.enqueue(conn, str(target), row, dedupe=f"{target}:{row['id']}:{_times(conn, b['id'], target)}",
                              vehicle_line=f"Look for: {line}." if line else "",
                              driver_name=(d or {}).get("display_name"))
    if target in (Status.IN_VEHICLE, Status.COMPLETED):
        # the rider is in the car, or the trip is over: a receipt, "on the way" or "arrived" still held up by an
        # email outage would arrive late, its links no longer working
        notifications.withdraw(conn, b["id"], *notifications.STALE_ONCE_ENDED)
    if target == Status.COMPLETED:
        release_reservation(conn, b["id"], now, "completed")
        earned = rewards.on_completed(conn, row, now=now)      # Celeste Stars, if the programme is on
        stars = rewards.thank_you(conn, row, earned, now=now)
        # a thank-you after every ride, naming it, so a reply about anything that fell short says which trip; it
        # asks for a review when a review link is set (reviews drive local ranking, docs/SEO-PLAN.md) and says what
        # the ride earned when Stars are on
        notifications.enqueue(conn, "review_request", row, stars=stars)
        if earned and earned.get("referrer"):
            ref = earned["referrer"]
            terms = rewards.current(conn)
            friend_of = rewards.customer(conn, ref["id"])
            notifications.enqueue_customer(conn, "stars_referral", friend_of, dedupe=f"stars_referral:{row['id']}",
                                           earned_label=terms.label(ref["stars"]),
                                           balance_label=terms.label(friend_of["stars_balance"]))
        if retention_hours <= 0:
            conn.execute("DELETE FROM positions WHERE booking_id = %s", (b["id"],))
    return row


REFUND_CHOICES = ("policy", "full", "none")


def cancel(conn: psycopg.Connection, booking_id, *, actor: str, reason: str | None, now: datetime,
           refund: str = "policy", expected_refund_cents: Optional[int] = None) -> tuple[dict, dict]:
    """Cancel and release the calendar. Returns (booking, outcome).

    refund says how much of a paid fare comes back: "policy" (the refund windows the booking was sold
    with, see domain/cancellation.py; always the case when the rider cancels), "full" or "none" (the
    owner's choice in /admin). The rider passes the refund they were shown; if the time has since crossed
    a deadline, nothing is cancelled and a Conflict ("refund_changed") asks them to look again.
    The refund itself is created with Stripe after this transaction commits (services/payments.py).
    """
    if refund not in REFUND_CHOICES:
        raise Invalid("Choose how much to refund.")
    b = get(conn, booking_id, lock=True)
    status = Status(b["status"])
    paid = status == Status.CONFIRMED or status in ACTIVE_TRIP
    if actor == "customer":
        if status in ACTIVE_TRIP:
            raise Conflict("Your chauffeur is already on the way — please call to cancel.", code="trip_active")
        refund = "policy"
    paid_in = money.totals(conn, b["id"])              # every payment for the fare, less what ride changes gave back
    terms = policy.for_booking(b)
    percent = terms.percent_at(terms.hours_left(b["pickup_at"], now)) if refund == "policy" else (
        100 if refund == "full" else 0)
    refund_cents, due, refunds = 0, None, []
    if paid and paid_in and paid_in["paid_cents"] > 0:
        due = (paid_in["paid_cents"] * percent + 50) // 100     # the share of the fare refunded in total
        refund_cents = max(0, due - paid_in["refunded_cents"])
        if refund_cents:                                        # from the newest payment first (a ride change's)
            try:
                refunds = money.allocate(conn, b["id"], refund_cents)
            except ValueError:                                  # Stripe already gave back more than recorded here
                refunds = [(p["id"], p["remaining"]) for p in money.refundable(conn, b["id"])]
                refund_cents = sum(c for _, c in refunds)
    if expected_refund_cents is not None and expected_refund_cents != refund_cents:
        raise Conflict("The refund for cancelling has changed because a deadline has just passed. "
                       "Please check the new amount.", code="refund_changed")
    # A refund owed is sent to Stripe once this commits (payments.settle_cancellation). Until Stripe has answered,
    # the trip is flagged: if the process stopped in between, the owner still sees the money owed.
    row = _set_status(conn, b, Status.CANCELLED, actor, now, reason, cancelled_at=now,
                      cancel_reason=reason, review_flag="refund_pending" if refund_cents else None)
    release_reservation(conn, b["id"], now, "cancelled")
    conn.execute("DELETE FROM positions WHERE booking_id = %s", (b["id"],))
    # Stars follow the money: all of them back if nothing was paid, else the share of the fare refunded
    back = rewards.settle(conn, row, now=now, refunded_cents=due, actor=actor)
    outcome = {"booking_id": row["id"], "refund_due": bool(refund_cents), "refund_cents": refund_cents,
               "percent": percent if paid else None, "refunds": refunds,
               "stars_returned": back["returned"], "was_paid": paid, "actor": actor}
    notifications.withdraw(conn, row["id"], *notifications.STALE_ONCE_ENDED)
    if not refund_cents:                  # nothing to wait for; a refund's emails wait for Stripe's answer
        cancellation_emails(conn, outcome, now=now)
    return row, outcome


def cancellation_emails(conn: psycopg.Connection, outcome: dict, *, now: datetime,
                        refund_failed: bool = False) -> None:
    """The rider's cancellation email, and the owner's when the rider cancelled, worded by what happened to the
    refund: sent, failed (the owner sends it by hand), or none due. Clears the 'refund pending' flag."""
    row = get(conn, outcome["booking_id"], lock=True)
    if row["review_flag"] == "refund_pending":
        flag = "refund_failed" if refund_failed else None
        conn.execute("UPDATE bookings SET review_flag = %s, updated_at = %s WHERE id = %s", (flag, now, row["id"]))
    words = {"refund_cents": outcome["refund_cents"], "was_paid": outcome["was_paid"], "percent": outcome["percent"],
             "refund_failed": refund_failed}
    notifications.enqueue(conn, "cancelled", row, actor=outcome["actor"], stars_returned=outcome["stars_returned"],
                          **words)
    if outcome["actor"] == "customer":
        notifications.enqueue(conn, "owner_cancelled", row, **words)
