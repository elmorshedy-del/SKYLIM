"""Transactional email via a transactional outbox.

Messages are written to `outbox` inside the same database transaction as the
state change that caused them, keyed by a dedupe key — so a retried webhook or
a double-clicked button can never send a second receipt. A background loop
delivers pending rows through Postmark. With no Postmark token configured,
rows wait in the admin panel to be sent by hand ("manual" mode), so nothing is
silently lost before email is set up.

Staging can never email real riders: outside production only addresses in
EMAIL_ALLOWLIST receive mail; everything else is marked "suppressed".
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx
import psycopg

import data
from ..config import LOCAL_TZ, Settings, get_settings
from ..domain.cancellation import CancellationPolicy
from ..security import trip_token
from . import policy as policies

log = logging.getLogger("celeste.email")
POSTMARK_URL = "https://api.postmarkapp.com/email"


# ----------------------------------------------------------------- helpers
def money(cents: int | None) -> str:
    return "—" if cents is None else f"${cents / 100:,.2f}"


def local_time(at: datetime) -> str:
    return at.astimezone(LOCAL_TZ).strftime("%a %b %-d, %Y at %-I:%M %p ET")


def trip_url(booking_id) -> str:
    return f"{get_settings().public_base_url}/trip/{trip_token(booking_id)}"


def _signature() -> str:
    b = data.BRAND
    return f"\n\n— The {b['name']} team\n{b['phone_display']} · {b['email']}\n"


def _summary(b: dict) -> str:
    return (f"Reference: {b['ref']}\n"
            f"Pickup:    {local_time(b['pickup_at'])}\n"
            f"From:      {b['pickup_address']}\n"
            f"To:        {b['dropoff_address']}\n"
            f"Guests:    {b['passengers']} · {b['large_bags']} large bags · {b.get('carry_ons', 0)} carry-ons\n"
            f"Price:     {money(b['amount_cents'])} all-in")


def refund_lines(terms: CancellationPolicy, b: dict, now: datetime) -> list[str]:
    """This trip's refund deadlines, still ahead of `now`, with the amounts."""
    lines = []
    for w in terms.windows(b["pickup_at"], now):
        amount = (b["amount_cents"] * w.percent + 50) // 100
        what = ("no refund" if not w.percent else
                f"{'full' if w.percent == 100 else f'{w.percent}%'} refund ({money(amount)})")
        when = "after that" if w.until is None else f"by {local_time(w.until)}"
        lines.append(f"  {when}: {what}")
    return lines


def _cancellation(b: dict, url: str, now: datetime) -> str:
    """The confirmation's cancellation section: the terms booked, the dated refunds, the way to cancel."""
    terms = policies.for_booking(b)
    lines = refund_lines(terms, b, now)
    refundable = any(w.percent for w in terms.windows(b["pickup_at"], now))
    schedule = ("\nIf you cancel:\n" + "\n".join(lines)) if refundable else ""
    return (f"Cancelling\n{terms.summary()}{schedule}\n\nTo cancel, open your trip page and press "
            f"\"Cancel this trip\". You can do it any time before pickup, and any refund is sent straight "
            f"back to your original payment method:\n{url}#cancel")


# ---------------------------------------------------------------- messages
def _compose(kind: str, b: dict, extra: dict) -> tuple[str, str, str]:
    """Return (to, subject, body) for a booking message."""
    url = trip_url(b["id"])
    policy = policies.for_booking(b).summary()
    now = extra.get("now") or datetime.now(timezone.utc)
    rider = b["contact_email"]
    first = b["contact_name"].split()[0]
    if kind == "request_received":
        return rider, f"We received your request — {b['ref']}", (
            f"Hi {first},\n\nThank you. Your trip request is in, and no payment has been taken.\n\n"
            f"{_summary(b)}\n\nNext: we check the calendar for your trip — including the drive to you "
            f"and back — and reply with a secure payment link, usually within a few hours. The time is "
            f"reserved for you once you are approved and is confirmed when payment clears.\n\n"
            f"Your private trip page: {url}\n\n{policy}" + _signature())
    if kind == "owner_new_request":
        return get_settings().owner_email, f"New request {b['ref']} — {local_time(b['pickup_at'])}", (
            f"{_summary(b)}\n\nRider: {b['contact_name']} · {b['contact_phone']} · {b['contact_email']}\n"
            f"Flight: {b.get('flight_number') or '—'}\nNotes: {b.get('notes') or '—'}\n"
            f"Review flag: {b.get('review_flag') or '—'}\n\nApprove or decline: "
            f"{get_settings().public_base_url}/admin\n")
    if kind == "payment_link":
        return rider, f"Your trip is approved — complete payment ({b['ref']})", (
            f"Hi {first},\n\nGood news: the car is available and held for you until "
            f"{local_time(extra['hold_until'])}.\n\n{_summary(b)}\n\n"
            f"Pay securely with Stripe here: {url}\n\nYour trip is confirmed the moment payment clears. "
            f"If the hold lapses first, the time is released.\n\n{policy}" + _signature())
    if kind == "finish_payment":
        return rider, f"Finish reserving your trip — {b['ref']}", (
            f"Hi {first},\n\nYour trip is held for you until {local_time(extra['hold_until'])}, but payment "
            f"hasn't gone through yet.\n\n{_summary(b)}\n\nFinish securely with Stripe from your trip page: "
            f"{url}\n\nYour confirmation arrives by email the moment payment clears. If you've changed your "
            f"mind, there's nothing to do: the time is released when the hold ends, and nothing is charged."
            + _signature())
    if kind == "confirmed":
        return rider, f"Confirmed: {local_time(b['pickup_at'])} — receipt {b['ref']}", (
            f"Hi {first},\n\nYou're confirmed. This email is your receipt.\n\n{_summary(b)}\n"
            f"Paid:      {money(extra['paid_cents'])} (card via Stripe)\n\n"
            f"Your trip page shows your chauffeur, the car and plate, and — once your chauffeur sets off — "
            f"the car's live position: {url}\n\n{_cancellation(b, url, now)}" + _signature())
    if kind == "owner_confirmed":
        return get_settings().owner_email, f"Confirmed and paid: {b['ref']} — {local_time(b['pickup_at'])}", (
            f"{_summary(b)}\nPaid:      {money(extra['paid_cents'])}\n\n"
            f"Rider: {b['contact_name']} · {b['contact_phone']} · {b['contact_email']}\n"
            f"Flight: {b.get('flight_number') or '—'}\nNotes: {b.get('notes') or '—'}\n"
            f"Check: {(b.get('review_flag') or '—').replace('_', ' ')}\n\n"
            f"Nothing to approve: it is on your calendar. {get_settings().public_base_url}/admin\n")
    if kind == "en_route":
        return rider, f"Your chauffeur is on the way — {b['ref']}", (
            f"Hi {first},\n\n{extra.get('driver_name') or 'Your chauffeur'} has set off for your {local_time(b['pickup_at'])} "
            f"pickup. Follow the car on your trip page: {url}\n\n"
            f"{extra.get('vehicle_line', '')}" + _signature())
    if kind == "arrived":
        return rider, f"Your car is outside — {b['ref']}", (
            f"Hi {first},\n\n{extra.get('driver_name') or 'Your chauffeur'} has arrived at {b['pickup_address']}.\n"
            f"{extra.get('vehicle_line', '')}\nYour price includes {data.POLICY['wait_included_min']} minutes "
            f"of waiting.\n\nTrip page: {url}" + _signature())
    if kind == "review_request":
        return rider, "How was your journey?", (
            f"Hi {first},\n\nThank you for travelling with us. If everything was as it should be, a short Google "
            f"review helps others find us — it takes a minute:\n{data.BRAND['review_url']}\n\n"
            f"If anything fell short, simply reply to this email. It comes straight to us." + _signature())
    if kind == "declined":
        return rider, f"About your request {b['ref']}", (
            f"Hi {first},\n\nWe're sorry — we can't take this trip"
            f"{': ' + extra['reason'] if extra.get('reason') else ''}. No payment was taken.\n\n"
            f"{_summary(b)}\n\nIf another time works, reply to this email and we'll check it for you." + _signature())
    if kind == "expired":
        return rider, f"Your hold has lapsed — {b['ref']}", (
            f"Hi {first},\n\nThe time held for your trip has been released because payment wasn't completed. "
            f"No payment was taken. If you still need the ride, book it again on our website: "
            f"{get_settings().public_base_url}\n\n{_summary(b)}" + _signature())
    if kind == "cancelled":
        refund, percent = extra.get("refund_cents"), extra.get("percent")
        share = "your full fare" if percent == 100 else f"{percent}% of your fare"
        if refund:
            refund_line = (f"A refund of {money(refund)} ({share}) is on its way to your original payment method. "
                           f"It usually appears within 5–10 business days.")
        elif not extra.get("was_paid"):
            refund_line = "Nothing was charged."
        elif extra.get("actor") == "customer":
            refund_line = ("Under the cancellation terms you booked with, no refund is due this close to pickup.\n"
                           f"{policy}")
        else:
            refund_line = "No refund is due for this cancellation. Reply to this email with any questions."
        return rider, f"Cancelled: {b['ref']}", (
            f"Hi {first},\n\nYour trip has been cancelled.\n\n{_summary(b)}\n\n{refund_line}" + _signature())
    if kind == "owner_cancelled":
        refund = extra.get("refund_cents")
        line = (f"Refund sent automatically: {money(refund)} ({extra.get('percent')}% of the fare, per the terms "
                f"booked)." if refund else "Nothing was charged." if not extra.get("was_paid") else
                "No refund was due under the terms booked.")
        return get_settings().owner_email, f"Rider cancelled {b['ref']} — {local_time(b['pickup_at'])}", (
            f"{_summary(b)}\n\nRider: {b['contact_name']} · {b['contact_phone']} · {b['contact_email']}\n"
            f"Reason: {b.get('cancel_reason') or '—'}\n\n{line}\nThe time is free again on your calendar.\n")
    if kind == "refunded":
        return rider, f"Refund issued — {b['ref']}", (
            f"Hi {first},\n\nA refund of {money(extra['refund_cents'])} has been issued to your card. It usually "
            f"appears within 5–10 business days.\n\n{_summary(b)}" + _signature())
    raise ValueError(f"unknown email kind {kind}")


def enqueue(conn: psycopg.Connection, kind: str, booking: dict, *, dedupe: str | None = None,
            send_after: datetime | None = None, **extra) -> None:
    """Queue a message, to go at once or, with send_after, not before then (see withdraw)."""
    to, subject, body = _compose(kind, booking, extra)
    if not to:
        log.warning("no recipient for %s on %s", kind, booking.get("ref"))
        return
    s = get_settings()
    if s.app_env != "production":
        subject = f"[{s.app_env.upper()}] {subject}"
    conn.execute(
        """INSERT INTO outbox (dedupe_key, booking_id, kind, to_email, subject, body_text, send_after)
           VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (dedupe_key) DO NOTHING""",
        (dedupe or f"{kind}:{booking['id']}", booking["id"], kind, to, subject, body, send_after),
    )


def withdraw(conn: psycopg.Connection, booking_id, kind: str) -> None:
    """Take back a message not sent yet (a reminder to pay, once the rider has paid or cancelled)."""
    conn.execute("""UPDATE outbox SET status = 'withdrawn', last_error = 'no longer needed'
                    WHERE booking_id = %s AND kind = %s AND status IN ('pending', 'manual')""", (booking_id, kind))


# ---------------------------------------------------------------- delivery
def deliver_pending(conn_factory, settings: Settings | None = None, limit: int = 20,
                    now: datetime | None = None) -> int:
    """Send pending outbox rows that are due. Returns how many were sent."""
    s = settings or get_settings()
    sent = 0
    with conn_factory() as conn:
        rows = conn.execute(
            """SELECT * FROM outbox WHERE status = 'pending' AND attempts < 5
                   AND (send_after IS NULL OR send_after <= %s)
               ORDER BY created_at LIMIT %s FOR UPDATE SKIP LOCKED""",
            (now or datetime.now(timezone.utc), limit)).fetchall()
        for row in rows:
            status, error = _send(row, s)
            conn.execute(
                """UPDATE outbox SET status = %s, attempts = attempts + 1, last_error = %s,
                       sent_at = CASE WHEN %s = 'sent' THEN now() ELSE sent_at END
                   WHERE id = %s""", (status, error, status, row["id"]))
            sent += status == "sent"
    return sent


def _send(row: dict, s: Settings) -> tuple[str, str | None]:
    if s.app_env != "production" and row["to_email"].lower() not in s.email_allowlist:
        return "suppressed", "not in EMAIL_ALLOWLIST outside production"
    if not (s.postmark_token and s.email_from):
        return "manual", "email provider not configured — send by hand from admin"
    try:
        r = httpx.post(POSTMARK_URL, timeout=10, headers={
            "X-Postmark-Server-Token": s.postmark_token, "Accept": "application/json"},
            json={"From": s.email_from, "To": row["to_email"], "Subject": row["subject"],
                  "TextBody": row["body_text"], "MessageStream": "outbound",
                  "ReplyTo": data.BRAND["email"]})
        if r.status_code == 200:
            return "sent", None
        return ("pending" if r.status_code >= 500 else "failed"), f"postmark {r.status_code}: {r.text[:200]}"
    except httpx.HTTPError as e:
        return "pending", f"network: {e}"[:300]
