"""Checkout creation and webhook processing: only verified, matching, first-seen
payment events confirm a booking."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

from app.db import tx
from app.domain.status import Status
from app.errors import Conflict, Forbidden
from app.security import trip_token
from app.services import bookings, payments
from app.web import trips
from tests.helpers import approve, later, request

SECRET = "whsec_test_secret"


def signed(event: dict, secret: str = SECRET) -> tuple[bytes, str]:
    body = json.dumps(event).encode()
    ts = int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return body, f"t={ts},v1={sig}"


def session_event(session_id, booking, *, amount=None, etype="checkout.session.completed",
                  status="paid", event_id=None, currency="usd") -> dict:
    return {"id": event_id or f"evt_{uuid.uuid4().hex}", "type": etype, "livemode": False,
            "data": {"object": {"id": session_id, "object": "checkout.session", "payment_status": status,
                                "amount_total": booking["amount_cents"] if amount is None else amount,
                                "currency": currency, "payment_intent": "pi_test_1",
                                "metadata": {"booking_id": str(booking["id"])}}}}


def approved_booking(now, gw):
    b, token = request(now)
    approve(b["id"], now)
    url = payments.start_checkout(token, now=now)
    return b, token, url


def status_of(booking_id):
    with tx() as conn:
        return bookings.get(conn, booking_id)


def mail_kinds(booking_id) -> set[str]:
    """The cancellation emails queued for a booking."""
    with tx() as conn:
        rows = conn.execute("SELECT kind FROM outbox WHERE booking_id = %s AND kind IN ('cancelled', "
                            "'owner_cancelled')", (booking_id,)).fetchall()
    return {r["kind"] for r in rows}


def mail_text(booking_id, kind: str) -> str:
    with tx() as conn:
        return conn.execute("SELECT body_text FROM outbox WHERE booking_id = %s AND kind = %s",
                            (booking_id, kind)).fetchone()["body_text"]


def test_checkout_uses_approved_amount_and_dynamic_methods(now, gw):
    b, _, url = approved_booking(now, gw)
    params = gw.sessions[0]["params"]
    assert params["line_items"][0]["price_data"]["unit_amount"] == b["amount_cents"]
    assert params["line_items"][0]["price_data"]["currency"] == "usd"
    assert "payment_method_types" not in params          # the Dashboard decides (Link is turned off there)
    assert params["excluded_payment_method_types"] == ["us_bank_account"]
    assert params["metadata"]["booking_id"] == str(b["id"])
    assert url.endswith("cs_test_1")


def test_checkout_session_reused_and_requires_approval(now, gw):
    b, token = request(now)
    with pytest.raises(Conflict):
        payments.start_checkout(token, now=now)           # not approved yet
    approve(b["id"], now)
    first = payments.start_checkout(token, now=now)
    again = payments.start_checkout(token, now=later(now, 2))
    assert first == again and len(gw.sessions) == 1


def test_invalid_signature_no_state_change(now, gw):
    b, _, _ = approved_booking(now, gw)
    body, _ = signed(session_event("cs_test_1", status_of(b["id"])))
    _, bad_sig = signed(session_event("cs_test_1", status_of(b["id"])), secret="whsec_wrong")
    with pytest.raises(Forbidden):
        payments.handle_event(body, bad_sig, now=now)
    with pytest.raises(Forbidden):
        payments.handle_event(body, None, now=now)
    assert status_of(b["id"])["status"] == Status.PAYMENT_PENDING


def test_duplicate_webhook_confirms_once(now, gw):
    b, _, _ = approved_booking(now, gw)
    event = session_event("cs_test_1", status_of(b["id"]), event_id="evt_dup")
    body, sig = signed(event)
    assert payments.handle_event(body, sig, now=now) == "confirmed"
    assert payments.handle_event(body, sig, now=now) == "duplicate"
    # same payment, different event id (Stripe retries can differ): still one confirmation
    body2, sig2 = signed(session_event("cs_test_1", status_of(b["id"]),
                                       etype="checkout.session.async_payment_succeeded"))
    assert payments.handle_event(body2, sig2, now=now) == "already_paid"
    with tx() as conn:
        receipts = conn.execute("SELECT count(*) AS n FROM outbox WHERE kind = 'confirmed'").fetchone()["n"]
        live = conn.execute("SELECT kind FROM reservations WHERE released_at IS NULL").fetchall()
    assert receipts == 1
    assert [r["kind"] for r in live] == ["confirmed"]
    assert status_of(b["id"])["status"] == Status.CONFIRMED


def test_success_redirect_alone_does_not_confirm(now, gw):
    b, _, _ = approved_booking(now, gw)
    # the browser coming back to ?checkout=returned changes nothing server-side
    assert status_of(b["id"])["status"] == Status.PAYMENT_PENDING


def test_failed_or_expired_checkout_not_confirmed(now, gw):
    b, _, _ = approved_booking(now, gw)
    cur = status_of(b["id"])
    for ev in (session_event("cs_test_1", cur, status="unpaid"),
               session_event("cs_test_1", cur, etype="checkout.session.async_payment_failed", status="unpaid"),
               session_event("cs_test_1", cur, etype="checkout.session.expired", status="unpaid")):
        payments.handle_event(*signed(ev), now=now)
    assert status_of(b["id"])["status"] == Status.PAYMENT_PENDING


def test_amount_or_metadata_mismatch_flags_review(now, gw):
    b, _, _ = approved_booking(now, gw)
    out = payments.handle_event(*signed(session_event("cs_test_1", status_of(b["id"]), amount=100)), now=now)
    assert out == "mismatch_flagged"
    after = status_of(b["id"])
    assert after["status"] == Status.PAYMENT_PENDING and after["review_flag"] == "payment_mismatch"


def test_live_event_ignored_outside_production(now, gw):
    b, _, _ = approved_booking(now, gw)
    ev = session_event("cs_test_1", status_of(b["id"]))
    ev["livemode"] = True
    assert payments.handle_event(*signed(ev), now=now) == "ignored_mode_mismatch"
    assert status_of(b["id"])["status"] == Status.PAYMENT_PENDING


def refund_event(booking, refunded: int, event_id: str = "evt_refund", intent: str = "pi_test_1") -> dict:
    return {"id": event_id, "type": "charge.refunded", "livemode": False,
            "data": {"object": {"id": "ch_1", "payment_intent": intent, "amount_refunded": refunded}}}


def outbox_kinds(booking_id) -> list[str]:
    with tx() as conn:
        return [r["kind"] for r in conn.execute("SELECT kind FROM outbox WHERE booking_id = %s ORDER BY created_at",
                                                (booking_id,)).fetchall()]


def test_hold_waits_for_a_slow_stripe_message_then_lapses(now, gw):
    """While Stripe's page may have just been paid (no word that it was paid or closed), the hold is kept ten
    minutes past its end; then it lapses. Word that the page closed releases it at once."""
    b, _, _ = approved_booking(now, gw)
    with tx() as conn:
        assert not bookings.release_expired_holds(conn, later(now, 6 * 60 + 5))
    assert status_of(b["id"])["status"] == Status.PAYMENT_PENDING
    with tx() as conn:
        assert bookings.release_expired_holds(conn, later(now, 6 * 60 + 10))
    assert status_of(b["id"])["status"] == Status.EXPIRED



def test_hold_released_on_time_when_stripe_says_the_page_closed(now, gw):
    b, _, _ = approved_booking(now, gw)
    expired = session_event("cs_test_1", status_of(b["id"]), etype="checkout.session.expired", status="unpaid")
    assert payments.handle_event(*signed(expired), now=later(now, 6 * 60)) == "session_expired"
    with tx() as conn:
        assert bookings.release_expired_holds(conn, later(now, 6 * 60 + 1))
    assert status_of(b["id"])["status"] == Status.EXPIRED


def test_late_payment_for_expired_hold_refunded_in_full(now, gw):
    b, _, _ = approved_booking(now, gw)
    with tx() as conn:
        bookings.release_expired_holds(conn, later(now, 6 * 60 + 11))
    assert status_of(b["id"])["status"] == Status.EXPIRED
    out = payments.handle_event(*signed(session_event("cs_test_1", status_of(b["id"]))), now=later(now, 400))
    assert out == "paid_flagged_for_review"
    assert gw.refunds == [("pi_test_1", b["amount_cents"], f"refund:{payment_id(b)}:{b['amount_cents']}")]
    after = status_of(b["id"])
    assert after["status"] == Status.EXPIRED and after["review_flag"] is None, "refunded: nothing for the owner"
    assert outbox_kinds(b["id"])[-1] == "late_payment_refunded"
    assert "reached us after the time held for this trip had been released, so we have refunded it in full" in \
        mail_text(b["id"], "late_payment_refunded")
    assert payments.handle_event(*signed(refund_event(b, b["amount_cents"])), now=later(now, 401)) == "refund_recorded"
    after = status_of(b["id"])
    assert after["review_flag"] is None, "a refund for a trip that isn't on doesn't need the owner"


def test_late_payment_whose_refund_fails_stays_flagged(now, gw):
    b, _, _ = approved_booking(now, gw)
    with tx() as conn:
        bookings.release_expired_holds(conn, later(now, 6 * 60 + 11))
    gw.fail_refunds = RuntimeError("Stripe could not be reached")
    payments.handle_event(*signed(session_event("cs_test_1", status_of(b["id"]))), now=later(now, 400))
    assert status_of(b["id"])["review_flag"] == "refund_failed"
    text = mail_text(b["id"], "late_payment_refunded")
    assert "so we are refunding it in full. We will email you as soon as the refund has been sent" in text


def test_second_payment_for_a_paid_trip_is_refunded(now, gw):
    """Two payment pages for one trip, both paid: the first confirms it; the second is recorded (it used to break
    the one-paid-payment rule and fail every time Stripe sent it) and refunded in full at once."""
    b, token, _ = approved_booking(now, gw)
    with tx() as conn:                       # the first page nearly out of time: Pay securely opens a second one
        conn.execute("UPDATE payments SET expires_at = %s WHERE checkout_session_id = 'cs_test_1'", (later(now, 5),))
    payments.start_checkout(token, now=now)
    assert [s["id"] for s in gw.sessions] == ["cs_test_1", "cs_test_2"]
    gw.paid.add("cs_test_1")                 # paid at the same moment as the second: Stripe won't close it
    first = session_event("cs_test_2", status_of(b["id"]))
    first["data"]["object"]["payment_intent"] = "pi_test_2"
    assert payments.handle_event(*signed(first), now=now) == "confirmed"
    assert gw.expired == [], "the other page was paid already: Stripe refused to close it"
    second = session_event("cs_test_1", status_of(b["id"]))
    assert payments.handle_event(*signed(second), now=now) == "paid_flagged_for_review"
    after = status_of(b["id"])
    assert after["status"] == Status.CONFIRMED and after["review_flag"] is None
    assert gw.refunds[-1][:2] == ("pi_test_1", b["amount_cents"])
    with tx() as conn:
        pays = {r["checkout_session_id"]: r["status"] for r in conn.execute(
            "SELECT checkout_session_id, status FROM payments WHERE booking_id = %s", (b["id"],))}
    assert pays == {"cs_test_1": "duplicate", "cs_test_2": "paid"}
    assert "Your trip is confirmed as before." in mail_text(b["id"], "late_payment_refunded")
    assert payments.handle_event(*signed(refund_event(b, b["amount_cents"])), now=now) == "refund_recorded"
    after = status_of(b["id"])
    assert after["review_flag"] is None, "the trip's own payment is untouched: nothing for the owner"
    with tx() as conn:
        pay = conn.execute("SELECT status, refunded_cents FROM payments WHERE checkout_session_id = 'cs_test_1'"
                           ).fetchone()
    assert (pay["status"], pay["refunded_cents"]) == ("duplicate", b["amount_cents"])


def test_paying_closes_the_trips_other_payment_pages(now, gw):
    b, token, _ = approved_booking(now, gw)
    with tx() as conn:
        conn.execute("UPDATE payments SET expires_at = %s WHERE checkout_session_id = 'cs_test_1'", (later(now, 5),))
    payments.start_checkout(token, now=now)
    assert payments.handle_event(*signed(session_event("cs_test_2", status_of(b["id"]))), now=now) == "confirmed"
    assert gw.expired == ["cs_test_1"]
    with tx() as conn:
        assert conn.execute("SELECT status FROM payments WHERE checkout_session_id = 'cs_test_1'"
                            ).fetchone()["status"] == "expired"


def test_cancelling_an_unpaid_trip_closes_its_payment_page(now, gw):
    b, _, _ = approved_booking(now, gw)
    with tx() as conn:
        _, outcome = bookings.cancel(conn, b["id"], actor="customer", reason=None, now=now)
    assert payments.settle_cancellation(outcome, now=now)
    assert gw.expired == ["cs_test_1"]


def payment_id(b):
    with tx() as conn:
        return conn.execute("SELECT id FROM payments WHERE booking_id = %s AND status <> 'expired'",
                            (b["id"],)).fetchone()["id"]


def test_customer_cancel_refund_recorded_once(now, gw):
    b, _, _ = approved_booking(now, gw)
    payments.handle_event(*signed(session_event("cs_test_1", status_of(b["id"]))), now=now)
    with tx() as conn:
        row, outcome = bookings.cancel(conn, b["id"], actor="customer", reason="plans changed", now=now)
    assert outcome["refund_due"] and outcome["refund_cents"] == b["amount_cents"]
    assert row["review_flag"] == "refund_pending", "flagged until Stripe has answered"
    assert not mail_kinds(b["id"]), "the emails wait for Stripe's answer"
    assert payments.settle_cancellation(outcome, now=now)
    assert gw.refunds[0][1] == b["amount_cents"]
    assert status_of(b["id"])["review_flag"] is None
    assert mail_kinds(b["id"]) == {"cancelled", "owner_cancelled"}
    assert "is on its way to your original payment method" in mail_text(b["id"], "cancelled")
    assert "Refund sent automatically" in mail_text(b["id"], "owner_cancelled")
    refund_event = {"id": "evt_refund", "type": "charge.refunded", "livemode": False,
                    "data": {"object": {"id": "ch_1", "payment_intent": "pi_test_1",
                                        "amount_refunded": b["amount_cents"]}}}
    assert payments.handle_event(*signed(refund_event), now=now) == "refund_recorded"
    assert payments.handle_event(*signed(refund_event), now=now) == "duplicate"
    refund_event["id"] = "evt_refund_retry"
    assert payments.handle_event(*signed(refund_event), now=now) == "refund_already_recorded"
    with tx() as conn:
        pay = conn.execute("SELECT status, refunded_cents FROM payments").fetchone()
    assert pay["status"] == "refunded" and pay["refunded_cents"] == b["amount_cents"]
    assert refund_emails(b["id"]) == ["withdrawn"], "the cancellation email gave the refund; one email says it"
    assert status_of(b["id"])["status"] == Status.CANCELLED


def refund_emails(booking_id) -> list[str]:
    """Where each 'Refund issued' email of a booking stands, oldest first."""
    with tx() as conn:
        return [r["status"] for r in conn.execute("SELECT status FROM outbox WHERE booking_id = %s AND "
                "kind = 'refunded' ORDER BY created_at, id", (booking_id,)).fetchall()]


def _cancel_paid(now, gw):
    b, _, _ = approved_booking(now, gw)
    payments.handle_event(*signed(session_event("cs_test_1", status_of(b["id"]))), now=now)
    with tx() as conn:
        _, outcome = bookings.cancel(conn, b["id"], actor="customer", reason="plans changed", now=now)
    return b, outcome


def test_one_email_when_stripe_reports_the_refund_first(now, gw, monkeypatch):
    """Stripe's message can arrive before the cancellation email is written: the refund email waiting is taken back."""
    b, outcome = _cancel_paid(now, gw)
    refund = payments.refund
    def refund_and_hear_at_once(pid, cents, **kw):
        ok = refund(pid, cents, **kw)
        assert payments.handle_event(*signed(refund_event(b, cents)), now=now) == "refund_recorded"
        assert refund_emails(b["id"]) == ["pending"]
        return ok
    monkeypatch.setattr(payments, "refund", refund_and_hear_at_once)
    assert payments.settle_cancellation(outcome, now=now)
    assert mail_kinds(b["id"]) == {"cancelled", "owner_cancelled"} and refund_emails(b["id"]) == ["withdrawn"]


def test_a_refund_sent_later_still_has_its_own_email(now, gw, monkeypatch):
    """The cancellation email promised an email once the refund has gone, so that one is sent."""
    b, outcome = _cancel_paid(now, gw)
    monkeypatch.setattr(payments, "refund", lambda *a, **k: False)
    assert not payments.settle_cancellation(outcome, now=now)
    assert "is being arranged" in mail_text(b["id"], "cancelled") and refund_emails(b["id"]) == []
    assert payments.handle_event(*signed(refund_event(b, b["amount_cents"])), now=now) == "refund_recorded"
    assert refund_emails(b["id"]) == ["pending"]


def test_a_refund_stripe_refuses_is_flagged_and_the_emails_say_so(now, gw):
    b, _, _ = approved_booking(now, gw)
    payments.handle_event(*signed(session_event("cs_test_1", status_of(b["id"]))), now=now)
    gw.fail_refunds = RuntimeError("Could not connect to Stripe.")
    with tx() as conn:
        row, outcome = bookings.cancel(conn, b["id"], actor="customer", reason=None, now=now)
    assert not payments.settle_cancellation(outcome, now=now)
    assert status_of(b["id"])["review_flag"] == "refund_failed"
    rider, owner = mail_text(b["id"], "cancelled"), mail_text(b["id"], "owner_cancelled")
    assert "is being arranged. We will email you as soon as it has been sent" in rider and "on its way" not in rider
    assert "FAILED. Please send it from the Stripe dashboard" in owner and "sent automatically" not in owner


def test_late_customer_cancellation_is_not_refunded(now, gw):
    b, _, _ = approved_booking(now, gw)
    payments.handle_event(*signed(session_event("cs_test_1", status_of(b["id"]))), now=now)
    pickup = status_of(b["id"])["pickup_at"]
    with tx() as conn:   # cancel 3 hours before pickup: past the default policy's 24-hour window
        row, outcome = bookings.cancel(conn, b["id"], actor="customer", reason=None,
                                       now=pickup - (later(now, 180) - now))
    assert not outcome["refund_due"] and outcome["refund_cents"] == 0 and outcome["percent"] == 0
    assert row["status"] == Status.CANCELLED and row["review_flag"] is None      # nothing for the owner to decide
    assert not gw.refunds


def test_trip_token_is_stable_and_hashed(now, gw):
    b, token = request(now)
    assert token == trip_token(b["id"])
    with tx() as conn:
        assert bookings.by_token(conn, token)["id"] == b["id"]
        assert token not in json.dumps(conn.execute("SELECT * FROM bookings").fetchone(), default=str)


def test_the_trip_page_says_where_the_confirmation_went(now, gw, client):
    """Once paid, the page says the confirmation and receipt were emailed, and to check junk, for a day. The address
    is masked, as anyone with the link can read the page. If the email service refused the email, the page doesn't
    claim it was sent."""
    b, token, _ = approved_booking(now, gw)
    note = "A confirmation email and your receipt have been sent to"
    assert note not in client.get(f"/trip/{token}").text
    payments.handle_event(*signed(session_event("cs_test_1", status_of(b["id"]))), now=now)
    email = status_of(b["id"])["contact_email"]
    page = client.get(f"/trip/{token}").text
    assert note in page and "check your spam or junk" in page
    assert f"{email[0]}•••@{email.split('@')[1]}" in page and email not in page
    assert note not in client.get(f"/trip/{token}?change=returned").text, "after a ride change its own note stands"
    with tx() as conn:
        row = conn.execute("SELECT * FROM bookings WHERE id = %s", (b["id"],)).fetchone()
        assert trips._emailed_to(conn, row, now, now + timedelta(hours=23))
        assert trips._emailed_to(conn, row, now, now + timedelta(hours=25)) is None
        conn.execute("UPDATE outbox SET status = 'failed' WHERE booking_id = %s AND kind = 'confirmed'", (b["id"],))
    assert note not in client.get(f"/trip/{token}").text


def test_buttons_in_emails_do_not_read_as_hidden_text():
    """White text whose own element has no background-color counts as hidden with spam filters."""
    layout = (Path(__file__).parent.parent / "app" / "templates" / "email" / "_layout.html").read_text()
    link = re.search(r"\.btn a \{([^}]*)\}", layout).group(1)
    assert "color: #FFFFFF" in link and "background-color: #101219;" in link
