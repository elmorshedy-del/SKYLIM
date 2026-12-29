"""Cancellation terms the owner sets in /admin (refund windows), cancelling online from the trip page,
and the terms in force shown everywhere a rider reads them."""
from __future__ import annotations

import html
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

import pytest

import data

from app import config
from app.db import tx
from app.domain.cancellation import CancellationPolicy, PolicyError, span
from app.domain.status import Status
from app.services import bookings, notifications, payments, policy
from tests.conftest import NOW
from tests.helpers import approve, request
from tests.test_api import booking_body, quote_body
from tests.test_payments import session_event, signed, status_of

PICKUP = datetime(2026, 11, 25, 15, 0, tzinfo=timezone.utc)


def terms(*tiers) -> CancellationPolicy:
    return CancellationPolicy.build("v1", tiers)


def save(*tiers) -> CancellationPolicy:
    with tx() as conn:
        saved, _ = policy.save(conn, tiers, now=NOW)
    return saved


def paid_trip(client, gw, **quote_kw) -> tuple[dict, str]:
    """Reserve and pay as a rider does: price, reserve (straight to payment), then Stripe's webhook."""
    q = client.post("/api/quotes", json=quote_body(**quote_kw)).json()
    assert q["bookable"] and q["instant"], q
    r = client.post("/api/bookings", json=booking_body(q["quote_id"], accept_policy_version=q["policy"]["version"]))
    assert r.status_code == 201, r.text
    b = status_of(r.json()["booking_id"])
    assert payments.handle_event(*signed(session_event(gw.sessions[-1]["id"], b)), now=NOW) == "confirmed"
    return status_of(b["id"]), r.json()["trip_token"]


def emails(booking_id) -> dict[str, dict]:
    with tx() as conn:
        rows = conn.execute("SELECT kind, to_email, subject, body_text FROM outbox WHERE booking_id = %s",
                            (booking_id,)).fetchall()
    return {r["kind"]: r for r in rows}


# ------------------------------------------------------------------ the terms themselves
def test_default_terms_are_worded_the_same_everywhere():
    p = policy.default()
    assert p.pairs() == [[24, 100]]
    assert p.summary() == "Cancel at least 24 hours before pickup for a full refund. Cancellations after that deadline are non-refundable."
    assert p.headline() == "Free cancellation until 24 hours before pickup" and p.title() == "Free Cancellation"
    assert p.details() == p.summary() + " " + p.how_to_cancel()
    assert "link in your confirmation email" in p.how_to_cancel()


def test_wording_follows_the_windows():
    assert terms((48, 100), (24, 50)).summary() == (
        "Cancel at least 48 hours before pickup for a full refund, or at least 24 hours before for a 50% refund. "
        "Cancellations after that deadline are non-refundable.")
    assert terms((168, 100), (0, 25)).summary() == (
        "Cancel at least 7 days before pickup for a full refund. Cancellations after that deadline are eligible for a 25% refund.")
    assert terms((0, 100)).summary() == "Cancel any time before pickup for a full refund."
    assert terms((0, 100)).headline() == "Free cancellation until pickup"
    half = terms((72, 50))
    assert half.headline() == "50% refundable until 72 hours before pickup" and half.title() == "Cancellation Terms"
    assert terms().summary() == "Reservations are non-refundable once paid."
    assert terms().headline() == "Non-refundable once paid"
    assert [span(h) for h in (1, 24, 72, 96, 168, 720)] == [
        "1 hour", "24 hours", "72 hours", "4 days", "7 days", "30 days"]


def test_refund_depends_on_time_left_before_pickup():
    p = terms((24, 50), (48, 100))                      # any order; earliest window first
    assert p.pairs() == [[48, 100], [24, 50]]
    assert [p.percent_at(h) for h in (100, 48, 47.9, 24, 23.9, 0, -1)] == [100, 100, 50, 50, 0, 0, 0]
    assert p.refund_cents(12345, 30) == 6173            # half, to the nearest cent
    assert [(w.until, w.percent) for w in p.windows(PICKUP)] == [
        (PICKUP - timedelta(hours=48), 100), (PICKUP - timedelta(hours=24), 50), (None, 0)]
    assert [w.percent for w in p.windows(PICKUP, now=PICKUP - timedelta(hours=30))] == [50, 0]
    assert [(w.until, w.percent) for w in terms((0, 100)).windows(PICKUP)] == [(PICKUP, 100)]
    assert terms((48, 100), (24, 0)).pairs() == [[48, 100]]   # a 0% window at the end changes nothing


def test_note_for_a_trip_about_to_be_booked():
    fmt = lambda t: t.strftime("%b %-d %H:%M")          # noqa: E731
    p = terms((24, 100))
    assert p.note(PICKUP, PICKUP - timedelta(days=3), fmt) == "Free cancellation until Nov 24 15:00."
    assert p.note(PICKUP, PICKUP - timedelta(hours=10), fmt) == (
        "Not refundable once paid: pickup is less than 24 hours away.")
    assert terms((48, 100), (24, 50)).note(PICKUP, PICKUP - timedelta(hours=30), fmt) == (
        "50% refundable until Nov 24 15:00.")
    assert terms((0, 100)).note(PICKUP, PICKUP - timedelta(hours=1), fmt) == "Free cancellation until pickup."
    assert terms().note(PICKUP, PICKUP, fmt) == "Non-refundable once paid."


@pytest.mark.parametrize("tiers, message", [
    (((24, 100), (24, 50)), "Two windows both start 24 hours before pickup"),
    (((24, 100), (48, 50)), "Each later window must refund less"),
    (((48, 50), (24, 50)), "Each later window must refund less"),
    (((24, 120),), "between 0% and 100%"),
    (((24, -5),), "between 0% and 100%"),
    (((800, 100),), "between 0 and 720"),
    (((24.5, 100),), "whole numbers"),
    (((True, 100),), "whole numbers"),
    (tuple((h, 100 - i) for i, h in enumerate((200, 150, 100, 50, 25, 10))), "at most 5 windows"),
])
def test_unusable_windows_are_explained(tiers, message):
    with pytest.raises(PolicyError, match=message):
        CancellationPolicy.build("v", tiers)


# ------------------------------------------------------------------ saved versions
def test_owner_saves_new_terms_as_new_versions(now):
    with tx() as conn:
        assert policy.current(conn) == policy.default() and not policy.owner_saved(conn)
    first = save((48, 100), (24, 50))
    assert first.version == "2026-11-20-100000"          # saved at 10:00:00 New York time
    with tx() as conn:
        assert policy.current(conn) == first and policy.owner_saved(conn)
        again, changed = policy.save(conn, [(24, 50), (48, 100)], now=now)
    assert not changed and again == first                # the same terms: nothing new to accept
    second = save((24, 100))                             # the same second, new terms
    assert second.version == "2026-11-20-100000-2"
    with tx() as conn:
        assert [h["policy"].version for h in policy.history(conn)] == [second.version, first.version]
        assert policy.current(conn) == second


def test_the_first_save_approves_the_default_even_unchanged(now):
    approved = save(*policy.default().tiers)
    assert approved.same_terms(policy.default()) and approved.version != policy.default().version
    with tx() as conn:
        assert policy.owner_saved(conn)


def test_a_reservation_keeps_the_terms_it_was_booked_with(now, gw):
    b, token = request(now)                              # default terms: 24 hours, full refund
    approve(b["id"], now)
    payments.start_checkout(token, now=now)
    payments.handle_event(*signed(session_event("cs_test_1", status_of(b["id"]))), now=now)
    save((0, 50))                                        # stricter terms for reservations from now on
    pickup = status_of(b["id"])["pickup_at"]
    with tx() as conn:
        row, outcome = bookings.cancel(conn, b["id"], actor="customer", reason=None,
                                       now=pickup - timedelta(hours=30))
    assert row["refund_tiers"] == [[24, 100]] and row["policy_version"] == policy.default().version
    assert outcome["percent"] == 100 and outcome["refund_cents"] == b["amount_cents"]


# ------------------------------------------------------------------ cancelling from the trip page
def test_rider_cancels_from_the_trip_page_for_the_full_refund(client, gw):
    b, token = paid_trip(client, gw)
    confirmed = emails(b["id"])["confirmed"]["body_text"]
    assert f"/trip/{token}#cancel" in confirmed and "Cancel this trip" in confirmed
    assert "If you cancel:\n  by Tue Nov 24, 2026 at 6:30 AM ET: full refund" in confirmed
    page = client.get(f"/trip/{token}").text
    assert 'id="cancel-box"' in page and "your full fare," in page and "Cancel this trip" in page
    c = client.get(f"/api/trips/{token}").json()["cancellation"]
    assert c["paid"] and c["percent_now"] == 100 and c["refund_now_cents"] == b["amount_cents"]
    r = client.post(f"/api/trips/{token}/cancel", json={"expected_refund_cents": b["amount_cents"]})
    assert r.status_code == 200
    assert r.json() == {"status": "cancelled", "refund_cents": b["amount_cents"], "refund_failed": False,
                        "was_paid": True}
    assert gw.refunds == [("pi_test_1", b["amount_cents"], gw.refunds[0][2])]
    sent = emails(b["id"])
    assert "A refund of $" in sent["cancelled"]["body_text"] and "(your full fare)" in sent["cancelled"]["body_text"]
    assert sent["owner_cancelled"]["subject"].startswith("[TEST] Rider cancelled")
    assert "Refund sent automatically" in sent["owner_cancelled"]["body_text"]
    with tx() as conn:
        assert not conn.execute("SELECT 1 FROM reservations WHERE booking_id = %s AND released_at IS NULL",
                                (b["id"],)).fetchone()          # the time is free again


def test_rider_gets_the_share_the_windows_allow(client, gw, now):
    save((168, 100), (48, 50))                           # a week ahead for all of it, two days for half
    b, token = paid_trip(client, gw)                     # pickup is just under five days away
    half = (b["amount_cents"] * 50 + 50) // 100
    c = client.get(f"/api/trips/{token}").json()["cancellation"]
    assert c["percent_now"] == 50 and c["refund_now_cents"] == half
    assert [(w["percent"], w["cents"]) for w in c["windows"]] == [(50, half), (0, 0)]
    assert "(50% of your fare)" in client.get(f"/trip/{token}").text
    r = client.post(f"/api/trips/{token}/cancel", json={"expected_refund_cents": half}).json()
    assert r["refund_cents"] == half and gw.refunds[0][1] == half
    assert "50% of your fare" in emails(b["id"])["cancelled"]["body_text"]


def test_rider_cancelling_too_late_is_told_no_refund_is_due(client, gw, now):
    save((168, 100))
    b, token = paid_trip(client, gw)
    c = client.get(f"/api/trips/{token}").json()["cancellation"]
    assert c["percent_now"] == 0 and c["refund_now_cents"] == 0
    assert "isn't refunded under the terms you booked with" in html.unescape(client.get(f"/trip/{token}").text)
    r = client.post(f"/api/trips/{token}/cancel", json={"expected_refund_cents": 0}).json()
    assert r == {"status": "cancelled", "refund_cents": 0, "refund_failed": False, "was_paid": True}
    assert not gw.refunds
    assert "no refund is due this close to pickup" in emails(b["id"])["cancelled"]["body_text"]
    assert "No refund was due" in emails(b["id"])["owner_cancelled"]["body_text"]


def test_a_deadline_passing_while_the_rider_decides_changes_nothing_silently(client, gw):
    save((24, 100))
    b, token = paid_trip(client, gw)
    r = client.post(f"/api/trips/{token}/cancel", json={"expected_refund_cents": 1})
    assert r.status_code == 409 and r.json()["error"] == "refund_changed"
    assert status_of(b["id"])["status"] == Status.CONFIRMED and not gw.refunds


def test_unpaid_reservation_cancels_without_charge(client, gw):
    q = client.post("/api/quotes", json=quote_body()).json()
    r = client.post("/api/bookings", json=booking_body(q["quote_id"])).json()
    assert r["status"] == "payment_pending"
    assert "Nothing has been charged" in client.get(f"/trip/{r['trip_token']}").text
    out = client.post(f"/api/trips/{r['trip_token']}/cancel", json={"expected_refund_cents": 0}).json()
    assert out == {"status": "cancelled", "refund_cents": 0, "refund_failed": False, "was_paid": False}
    assert "Nothing was charged." in emails(r["booking_id"])["cancelled"]["body_text"]


@pytest.mark.parametrize("choice, percent", [("full", 100), ("policy", 50), ("none", 0)])
def test_owner_cancels_with_a_full_refund_by_the_terms_or_none(admin, gw, choice, percent):
    save((168, 100), (24, 50))
    b, _ = paid_trip(admin, gw)
    dashboard = admin.get("/admin").text
    assert "By their terms (50%" in dashboard and "Refund in full" in dashboard
    r = admin.post(f"/admin/bookings/{b['id']}/cancel", data={"refund": choice}, follow_redirects=False)
    assert r.status_code == 303
    due = (b["amount_cents"] * percent + 50) // 100
    assert [cents for _, cents, _ in gw.refunds] == ([due] if due else [])
    sent = emails(b["id"])
    assert "owner_cancelled" not in sent                    # the owner did it
    body = sent["cancelled"]["body_text"]
    assert ("A refund of" in body) if due else ("No refund is due for this cancellation" in body)


# ------------------------------------------------------------------ the owner's editor
def test_owner_previews_then_saves_new_refund_windows(admin):
    page = admin.get("/admin/policy")
    assert page.status_code == 200 and "built-in default, not yet approved" in page.text
    assert "Cancellation &amp; Refunds" in admin.get("/admin").text
    form = {"hours_0": "48", "percent_0": "100", "hours_1": "24", "percent_1": "50%", "action": "preview"}
    preview = admin.post("/admin/policy", data=form)
    assert preview.status_code == 200 and "Preview: riders will read" in preview.text
    assert "or at least 24 hours before for a 50% refund" in preview.text and "Not saved yet." in preview.text
    with tx() as conn:
        assert not policy.owner_saved(conn)
    saved = admin.post("/admin/policy", data={**form, "action": "save"}, follow_redirects=False)
    assert saved.status_code == 303 and unquote(saved.headers["location"]).startswith("/admin/policy?msg=Saved.")
    after = admin.get(saved.headers["location"]).text
    assert "Saved versions" in after and "not yet approved" not in after and "Existing reservations keep" in after
    with tx() as conn:
        assert policy.current(conn).pairs() == [[48, 100], [24, 50]]
    same = admin.post("/admin/policy", data={**form, "action": "save"}, follow_redirects=False)
    assert "No change" in unquote(same.headers["location"])


@pytest.mark.parametrize("form, message", [
    ({"hours_0": "24", "percent_0": ""}, "Fill in both"),
    ({"hours_0": "a day", "percent_0": "100"}, "Use whole numbers"),
    ({"hours_0": "24", "percent_0": "100", "hours_1": "48", "percent_1": "50"}, "Each later window must refund less"),
    ({"hours_0": "1000", "percent_0": "100"}, "between 0 and 720"),
])
def test_editor_explains_unusable_windows_and_keeps_what_was_typed(admin, form, message):
    r = admin.post("/admin/policy", data={**form, "action": "save"})
    assert r.status_code == 422 and message in r.text
    assert f'value="{form["hours_0"]}"' in r.text
    with tx() as conn:
        assert not policy.owner_saved(conn)


def test_saving_the_terms_approves_them_for_launch(admin, settings, monkeypatch):
    monkeypatch.setitem(data.POLICY, "approved", False)          # the owner approved them on December 28, 2026
    def gate():
        return {name: ok for name, ok, _ in config.launch_gates(settings)}["Cancellation policy approved"]
    assert not gate()
    admin.post("/admin/policy", data={"hours_0": "24", "percent_0": "100", "action": "save"})
    assert gate()


# ------------------------------------------------------------------ the terms in force, everywhere
def test_new_terms_reach_the_pages_the_reservation_card_and_the_payment_page(client, gw):
    old = policy.default()
    new = save((48, 100), (24, 50))
    cfg = client.get("/api/config").json()["policy"]
    assert cfg["version"] == new.version and cfg["summary"] == new.summary() and cfg["tiers"] == new.pairs()
    q = client.post("/api/quotes", json=quote_body()).json()
    assert q["policy"]["version"] == new.version and q["policy"]["summary"] == new.summary()
    assert q["policy"]["note"] == "Free cancellation until Mon, Nov 23, 6:30 AM ET."
    for path in ("/", "/faq", "/pricing", "/terms"):
        page = client.get(path).text
        assert old.summary() not in page and old.headline() not in page, path
        assert new.summary() in page, path
    assert new.headline() in client.get("/").text
    faq = client.get("/faq").text
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', faq, re.S).group(1))
    assert new.details() in json.dumps(ld) and old.details() not in json.dumps(ld)
    assert f'"policyVersion":"{new.version}"' in client.get("/").text
    # a rider who read the old terms is asked to read the new ones before paying
    stale = client.post("/api/bookings", json=booking_body(q["quote_id"], accept_policy_version=old.version))
    assert stale.status_code == 409 and stale.json()["error"] == "policy_changed"
    ok = client.post("/api/bookings", json=booking_body(q["quote_id"], accept_policy_version=new.version))
    assert ok.status_code == 201 and ok.json()["instant"]
    assert gw.sessions[-1]["params"]["custom_text"]["submit"]["message"].startswith(new.headline() + ".")
    assert status_of(ok.json()["booking_id"])["refund_tiers"] == [[48, 100], [24, 50]]


# ------------------------------------------------------------------ straight to payment
def outbox(booking_id) -> dict[str, dict]:
    with tx() as conn:
        return {r["kind"]: r for r in conn.execute("SELECT * FROM outbox WHERE booking_id = %s", (booking_id,))}


def test_paying_confirms_by_email_with_no_request_step(client, gw):
    q = client.post("/api/quotes", json=quote_body()).json()
    r = client.post("/api/bookings", json=booking_body(q["quote_id"])).json()
    assert r["instant"] and r["checkout_url"]
    reminder = outbox(r["booking_id"])["finish_payment"]        # nothing goes while the rider is paying...
    assert set(outbox(r["booking_id"])) == {"finish_payment"} and reminder["send_after"] == NOW + timedelta(minutes=10)
    notifications.deliver_pending(tx, now=NOW + timedelta(minutes=9))
    assert outbox(r["booking_id"])["finish_payment"]["attempts"] == 0
    b = status_of(r["booking_id"])
    assert payments.handle_event(*signed(session_event(gw.sessions[-1]["id"], b)), now=NOW + timedelta(minutes=3))
    sent = outbox(b["id"])
    assert sent.pop("finish_payment")["status"] == "withdrawn"  # ...and paying takes the reminder back
    assert set(sent) == {"confirmed", "owner_confirmed"}       # no "request received", no "approve this"
    assert sent["confirmed"]["subject"].startswith("[TEST] Confirmed:")
    assert "Nothing to approve" in sent["owner_confirmed"]["body_text"]


def test_a_rider_who_leaves_before_paying_gets_one_reminder_with_the_way_back(client, gw, now):
    q = client.post("/api/quotes", json=quote_body()).json()
    r = client.post("/api/bookings", json=booking_body(q["quote_id"])).json()
    notifications.deliver_pending(tx, now=NOW + timedelta(minutes=11))
    reminder = outbox(r["booking_id"])["finish_payment"]
    assert reminder["attempts"] == 1 and reminder["status"] == "suppressed"   # outside production: not mailed
    assert f"/trip/{r['trip_token']}" in reminder["body_text"] and "held for you until" in reminder["body_text"]
    assert reminder["subject"] == f"[TEST] Finish reserving your trip — {r['ref']}"
    b = status_of(r["booking_id"])                       # Stripe closes its page when the hold ends, and says so
    expired = session_event(gw.sessions[-1]["id"], b, etype="checkout.session.expired", status="unpaid")
    assert payments.handle_event(*signed(expired), now=NOW + timedelta(minutes=35)) == "session_expired"
    with tx() as conn:
        bookings.release_expired_holds(conn, NOW + timedelta(minutes=36))
    assert status_of(r["booking_id"])["status"] == Status.EXPIRED
    assert "book it again on our website" in outbox(r["booking_id"])["expired"]["body_text"]


def test_a_time_taken_while_paying_is_refused_never_turned_into_a_request(client, now):
    q = client.post("/api/quotes", json={"origin": "jfk", "destination": "manhattan", "passengers": 1,
                                         "large_bags": 0, "pickup_local": "2026-11-24T11:15"}).json()
    assert q["bookable"] and q["instant"]
    b, _ = request(now, origin="manhattan", destination="jfk", pickup="2026-11-24T10:00")
    approve(b["id"], now)                                # now the 11:15 pickup is tight
    r = client.post("/api/bookings", json=booking_body(q["quote_id"]))
    assert r.status_code == 409 and r.json()["error"] == "slot_taken"
    with tx() as conn:
        assert not conn.execute("SELECT 1 FROM bookings WHERE quote_id = %s", (q["quote_id"],)).fetchone()
