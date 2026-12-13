"""Email delivery: an email the email service doesn't take is tried again further and further apart, and one that
runs out of tries goes to the owner's list of emails to send by hand instead of waiting unseen for ever."""
from __future__ import annotations

from datetime import timedelta

from app.db import tx
from app.services import notifications
from tests.helpers import request


def _row(booking_id) -> dict:
    with tx() as conn:
        return conn.execute("SELECT * FROM outbox WHERE booking_id = %s AND kind = 'request_received'",
                            (booking_id,)).fetchone()


def test_retries_spread_out_then_hand_the_email_to_the_owner(now, monkeypatch):
    b, _ = request(now)
    tries: list = []

    def down(row, s):                                      # the email service answers with a server error
        tries.append(row["kind"])
        return "pending", "postmark 500: Internal Server Error"

    monkeypatch.setattr(notifications, "_send", down)
    when = now
    notifications.deliver_pending(tx, now=when)
    for wait in notifications.RETRY_AFTER:
        row = _row(b["id"])
        assert row["status"] == "pending" and row["send_after"] == when + wait
        notifications.deliver_pending(tx, now=when + wait - timedelta(seconds=1))    # not yet
        assert _row(b["id"])["attempts"] == row["attempts"]
        when += wait
        notifications.deliver_pending(tx, now=when)
    row = _row(b["id"])
    assert row["attempts"] == notifications.MAX_TRIES == 6
    assert row["status"] == "failed"                       # listed under 'Emails to Send by Hand'
    assert row["last_error"] == "Not sent after 6 tries over 8 hours — postmark 500: Internal Server Error"
    assert when - now == timedelta(hours=8, minutes=36)
    notifications.deliver_pending(tx, now=when + timedelta(days=1))
    assert _row(b["id"])["attempts"] == 6, "never tried again after handing it over"


def test_an_email_that_goes_through_on_a_retry_is_sent_once(now, monkeypatch):
    b, _ = request(now)
    answers = iter([("pending", "network: timed out"), ("sent", None)])
    monkeypatch.setattr(notifications, "_send", lambda row, s: next(answers) if row["kind"] == "request_received"
                        else ("sent", None))
    notifications.deliver_pending(tx, now=now)
    notifications.deliver_pending(tx, now=now + timedelta(minutes=1))
    row = _row(b["id"])
    assert (row["status"], row["attempts"]) == ("sent", 2)


def _on_the_way(booking_id) -> list[tuple[str, str]]:
    with tx() as conn:
        return [(r["kind"], r["status"]) for r in conn.execute(
            "SELECT kind, status FROM outbox WHERE booking_id = %s AND kind LIKE 'en_route%%' ORDER BY id",
            (booking_id,)).fetchall()]


def test_undoing_en_route_after_its_email_went_sends_a_correction(now, monkeypatch):
    from app.domain.status import Status
    from tests.test_tracking import advance, confirmed_trip

    monkeypatch.setattr(notifications, "_send", lambda row, s: ("sent", None))
    b, _ = confirmed_trip(now)
    advance(b["id"], Status.EN_ROUTE, now)
    notifications.deliver_pending(tx, now=now)
    advance(b["id"], Status.CONFIRMED, now)                            # a mis-tap, noticed after the email went
    assert _on_the_way(b["id"]) == [("en_route", "sent"), ("en_route_undone", "pending")]
    advance(b["id"], Status.EN_ROUTE, now)                             # setting off for real, in the same minute
    assert _on_the_way(b["id"]) == [("en_route", "sent"), ("en_route_undone", "withdrawn"), ("en_route", "pending")]
    notifications.deliver_pending(tx, now=now)
    advance(b["id"], Status.CONFIRMED, now)                            # and taken back once more
    assert _on_the_way(b["id"])[-1] == ("en_route_undone", "pending")


def test_undoing_en_route_before_its_email_went_sends_nothing(now, monkeypatch):
    from app.domain.status import Status
    from tests.test_tracking import advance, confirmed_trip

    monkeypatch.setattr(notifications, "_send", lambda row, s: ("sent", None))
    b, _ = confirmed_trip(now)
    advance(b["id"], Status.EN_ROUTE, now)
    advance(b["id"], Status.CONFIRMED, now)
    notifications.deliver_pending(tx, now=now)
    assert _on_the_way(b["id"]) == [("en_route", "withdrawn")]


def _newest(booking_id) -> dict[str, str]:
    """Each kind of email about the trip → the status of its newest one."""
    with tx() as conn:
        return {r["kind"]: r["status"] for r in conn.execute(
            "SELECT kind, status FROM outbox WHERE booking_id = %s ORDER BY id", (booking_id,)).fetchall()}


def test_a_receipt_held_up_by_an_outage_is_withdrawn_once_the_rider_is_in_the_car(now, monkeypatch):
    """Found by the end-to-end explorer: the email service refused the receipt, the trip went ahead and finished,
    and the receipt arrived afterwards with a "Cancel" link to a section the finished trip's page no longer has."""
    from app.domain.status import Status
    from tests.test_tracking import advance, confirmed_trip

    monkeypatch.setattr(notifications, "_send", lambda row, s: ("pending", "postmark 500: Internal Server Error"))
    b, _ = confirmed_trip(now)
    notifications.deliver_pending(tx, now=now)                 # refused: tried again in a minute
    advance(b["id"], Status.EN_ROUTE, now)
    advance(b["id"], Status.ARRIVED, now)
    assert _newest(b["id"])["confirmed"] == "pending"          # its page still says "Need to cancel? Please call"
    advance(b["id"], Status.IN_VEHICLE, now)
    held = _newest(b["id"])
    assert held["confirmed"] == held["en_route"] == held["arrived"] == "withdrawn"
    monkeypatch.setattr(notifications, "_send", lambda row, s: ("sent", None))      # the email service is back
    advance(b["id"], Status.COMPLETED, now)
    notifications.deliver_pending(tx, now=now + timedelta(minutes=5))
    after = _newest(b["id"])
    assert after["confirmed"] == "withdrawn" and after["review_request"] == "sent"
