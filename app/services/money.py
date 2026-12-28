"""What a booking's payments come to.

A ride is paid once at Checkout, and again for each ride change that costs more (docs/RIDE-CHANGES.md). A change that
costs less gives money back from those payments, newest first, and records it on each payment as
change_refund_cents. So "what the rider paid for the fare" is every payment less what changes gave back, and only
refunds beyond that — a cancellation, the owner's refund — count as refunds: for the cancellation terms, for Celeste
Stars, and for what may still be refunded.
"""
from __future__ import annotations

from typing import Optional

import psycopg

PAID = ("paid", "partially_refunded", "refunded")


def totals(conn: psycopg.Connection, booking_id) -> Optional[dict]:
    """{paid_cents, refunded_cents} for the fare across the booking's payments, or None if nothing was paid."""
    r = conn.execute(
        """SELECT count(*) AS n, COALESCE(sum(amount_cents - change_refund_cents), 0) AS paid,
                  COALESCE(sum(GREATEST(refunded_cents - change_refund_cents, 0)), 0) AS refunded
           FROM payments WHERE booking_id = %s AND status = ANY(%s)""", (booking_id, list(PAID))).fetchone()
    return {"paid_cents": int(r["paid"]), "refunded_cents": int(r["refunded"])} if r["n"] else None


def refundable(conn: psycopg.Connection, booking_id) -> list[dict]:
    """Each payment that can still give money back, newest first, with how much: {id, remaining}. A change refund
    already promised counts as given, whether or not Stripe has reported it yet."""
    rows = conn.execute(
        """SELECT id, amount_cents - GREATEST(refunded_cents, change_refund_cents) AS remaining
           FROM payments WHERE booking_id = %s AND status IN ('paid', 'partially_refunded')
           ORDER BY paid_at DESC NULLS LAST, created_at DESC""", (booking_id,)).fetchall()
    return [{"id": r["id"], "remaining": int(r["remaining"])} for r in rows if r["remaining"] > 0]


def given_back(conn: psycopg.Connection, payment_id) -> int:
    """What a payment has given back so far, a change refund Stripe hasn't reported yet included (as refundable)."""
    return int(conn.execute("SELECT GREATEST(refunded_cents, change_refund_cents) AS given FROM payments "
                            "WHERE id = %s", (payment_id,)).fetchone()["given"])


def allocate(conn: psycopg.Connection, booking_id, cents: int) -> list[tuple]:
    """Split a refund across the booking's payments, newest first, each within what it can give back. Returns
    [(payment_id, cents)], or raises ValueError if the payments can't cover it."""
    out, left = [], cents
    for p in refundable(conn, booking_id):
        if left <= 0:
            break
        take = min(left, p["remaining"])
        out.append((p["id"], take))
        left -= take
    if left > 0:
        raise ValueError(f"only {cents - left} of {cents} cents can be refunded")
    return out
