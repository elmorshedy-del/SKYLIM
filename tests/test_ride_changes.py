"""Ride changes (docs/RIDE-CHANGES.md): the rider changes stops, the drop-off, the hours or the airport meeting point
of a confirmed ride, sees one revised total, and pays or gets back only the difference."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

import data
from app.db import VEHICLE_ID, DRIVER_ID, tx
from app.domain import meeting
from app.domain import ride_changes as rc
from app.domain.catalog import get_catalog
from app.domain.status import Status
from app.errors import Conflict, Invalid
from app.security import trip_token
from app.services import bookings, money, payments, ride_changes
from tests.helpers import approve, later, request
from tests.test_payments import refund_event, session_event, signed

RULES = data.RIDE_CHANGES


# ------------------------------------------------------------------ helpers
def transfer(origin, dest, stops=(), address="JFK Terminal 4"):
    return rc.Ride("transfer", origin, dest, address, tuple(rc.Stop(p, a) for p, a in stops))


def paid_event(session_id, booking_id, amount, intent):
    ev = session_event(session_id, {"id": booking_id, "amount_cents": amount})
    ev["data"]["object"]["payment_intent"] = intent
    return ev


def confirmed(now, gw, **kw):
    """A paid, confirmed booking (Bergen -> JFK unless told otherwise) and its trip token."""
    b, token = request(now, **kw)
    approve(b["id"], now)
    payments.start_checkout(token, now=now)
    sid = gw.sessions[-1]["id"]
    assert payments.handle_event(*signed(paid_event(sid, b["id"], b["amount_cents"], f"pi_{sid}")), now=now) == "confirmed"
    return get(b["id"]), token


def get(booking_id):
    with tx() as conn:
        return bookings.get(conn, booking_id)


def quote(booking_id, ask, now, actor="customer"):
    with tx() as conn:
        return ride_changes.quote(conn, booking_id, ask, actor=actor, now=now)


def kinds(booking_id):
    with tx() as conn:
        return [r["kind"] for r in conn.execute("SELECT kind FROM outbox WHERE booking_id = %s ORDER BY created_at",
                                                (booking_id,)).fetchall()]


def mail(booking_id, kind):
    with tx() as conn:
        return conn.execute("SELECT subject, body_text FROM outbox WHERE booking_id = %s AND kind = %s "
                            "ORDER BY created_at DESC LIMIT 1", (booking_id, kind)).fetchone()


def pay_change(gw, booking_id, delta, now):
    """Stripe's signed message that the latest change page was paid."""
    sid = gw.sessions[-1]["id"]
    return payments.handle_event(*signed(paid_event(sid, booking_id, delta, f"pi_{sid}")), now=now)


QUEENS_STOP = [{"place": "queens", "address": "41-17 Main St, Flushing"}]
NEARBY_STOP = [{"place": "bergen", "address": "1 Bridge Plaza, Fort Lee"}]


# ------------------------------------------------------------------ what a change costs
def test_revised_total_moves_by_the_formulas_difference_but_never_beats_booking_new(now, monkeypatch):
    cat = get_catalog()
    # Hudson County to JFK, above the $150 minimum fare (Manhattan to JFK sits at it, a stop in Queens or not, so a
    # change there moves nothing: data.PRICING["tariff"]["minimum_cents"])
    ride = transfer("hudson", "jfk")
    m = lambda *codes: rc.market(cat, list(codes))            # noqa: E731
    price = lambda after: rc.price(cat, RULES, ride, after, fare_cents=35000, courtesy_available=False, now=now)
    # booked at $350: to LaGuardia or Newark instead, the fare moves by exactly what the formula's price moves
    for dest in ("lga", "ewr"):
        p = price(transfer("hudson", dest))
        assert p.rule == "formula" and p.new_cents == 35000 + m("hudson", dest) - m("hudson", "jfk"), dest
        assert p.detail["market_new"] == m("hudson", dest) and "floor_new" not in p.detail
    # a stop in Queens adds what the formula adds for it, but never more than reserving the changed ride new today
    # (today's introductory offer included), keeping the premium the fare had over today's price: a change is no
    # reason to cancel and reserve again. While the formula gives today's price (data.PRICING["introductory"]
    # ["formula_gives"] "today", since December 17, 2026) reserving new moves by just as much: the two agree.
    stop = [("queens", "41-17 Main St")]
    with_stop = price(transfer("hudson", "jfk", stop))
    assert with_stop.rule == "formula" and not with_stop.detail["capped"]
    assert with_stop.new_cents == 35000 + m("hudson", "queens", "jfk") - m("hudson", "jfk")
    # with the offer taken off the formula's price instead (as until December 17), reserving new moves by less, and
    # the change stops there
    monkeypatch.setitem(data.PRICING["introductory"], "formula_gives", "regular")
    get_catalog.cache_clear()
    try:
        cat = get_catalog()
        with_stop = price(transfer("hudson", "jfk", stop))
        cap = rc.fresh(cat, ["hudson", "queens", "jfk"], now) + 35000 - rc.fresh(cat, ["hudson", "jfk"], now)
        assert with_stop.detail["capped"] and with_stop.rule == "formula"
        assert 35000 < with_stop.new_cents == cap < 35000 + m("hudson", "queens", "jfk") - m("hudson", "jfk")
    finally:
        monkeypatch.undo()
        get_catalog.cache_clear()


def test_a_route_that_did_not_change_never_moves(now):
    """Traffic or a new price list can't reprice a booked ride: only a changed route does."""
    cat = get_catalog()
    ride = transfer("bergen", "jfk")
    same = rc.Ride("transfer", "bergen", "jfk", "JFK Terminal 8", pickup_style="curbside")
    p = rc.price(cat, RULES, ride, same, fare_cents=31234, courtesy_available=True, now=now)
    assert (p.rule, p.delta_cents) == ("no_change", 0)


def test_one_nearby_stop_is_on_us_once(now):
    cat = get_catalog()
    ride = transfer("bergen", "jfk")
    near = transfer("bergen", "jfk", [("bergen", "1 Bridge Plaza")])
    p = rc.price(cat, RULES, ride, near, fare_cents=29000, courtesy_available=True, now=now)
    assert p.rule == "courtesy" and p.delta_cents == 0
    assert p.detail["extra_miles"] <= RULES["courtesy"]["max_miles"]
    assert p.detail["extra_minutes"] <= RULES["courtesy"]["max_minutes"]
    # once used, the same stop is priced like any other
    used = rc.price(cat, RULES, ride, near, fare_cents=29000, courtesy_available=False, now=now)
    assert used.rule != "courtesy"
    # a stop farther away is never a courtesy
    far = rc.price(cat, RULES, ride, transfer("bergen", "jfk", [("queens", "41-17 Main St")]), fare_cents=29000,
                   courtesy_available=True, now=now)
    assert far.rule == "formula" and far.delta_cents > 0


def test_a_courtesy_stop_never_costs_and_never_refunds(now):
    """Kept, it is out of every later price; removed, nothing comes back for a stop nobody paid for."""
    cat = get_catalog()
    with_courtesy = rc.Ride("transfer", "bergen", "jfk", "JFK", (rc.Stop("bergen", "1 Bridge Plaza", True),))
    removed = transfer("bergen", "jfk")
    p = rc.price(cat, RULES, with_courtesy, removed, fare_cents=29000, courtesy_available=True, now=now)
    assert p.delta_cents == 0
    plus_queens = rc.Ride("transfer", "bergen", "jfk", "JFK",
                          (rc.Stop("bergen", "1 Bridge Plaza", True), rc.Stop("queens", "41-17 Main St")))
    a = rc.price(cat, RULES, with_courtesy, plus_queens, fare_cents=29000, courtesy_available=False, now=now)
    b = rc.price(cat, RULES, removed, transfer("bergen", "jfk", [("queens", "41-17 Main St")]), fare_cents=29000,
                 courtesy_available=False, now=now)
    assert a.new_cents == b.new_cents


def test_extra_time_by_the_hour_is_sold_at_the_booked_rate(now):
    cat = get_catalog()
    ride = rc.Ride("hourly", "manhattan", None, "As directed (hourly)", hours=3.0)
    longer = rc.Ride("hourly", "manhattan", None, "As directed (hourly)", hours=3.5)
    p = rc.price(cat, RULES, ride, longer, fare_cents=40500, courtesy_available=True, now=now)
    assert (p.rule, p.new_cents) == ("hourly", 47250)        # $135 an hour, half an hour more


def test_the_new_end_moves_by_exactly_what_the_change_adds(now):
    cat = get_catalog()
    end = now + timedelta(hours=3)
    hourly = rc.Ride("hourly", "manhattan", None, "x", hours=3.0)
    assert rc.new_service_end(cat, hourly, rc.Ride("hourly", "manhattan", None, "x", hours=4.5), pickup_at=now,
                              service_end=end) == end + timedelta(hours=1.5)
    moved = rc.new_service_end(cat, transfer("bergen", "jfk"), transfer("bergen", "jfk", [("queens", "x 1")]),
                               pickup_at=now, service_end=end)
    assert moved > end


# ------------------------------------------------------------------ the meeting point
def test_meeting_choice_only_where_the_airport_has_one():
    assert meeting.choose("jfk", None, None) == ("meet", None)               # inside, at baggage claim, by default
    assert meeting.choose("jfk", "curbside", "Terminal 4") == ("curbside", "Terminal 4")
    assert meeting.choose("hpn", "meet", None) == ("meet", "Main Terminal")  # one terminal: no need to ask
    assert meeting.choose("teb", "curbside", "x") == (None, None)            # private aviation: the FBO
    assert meeting.choose("manhattan", "meet", None) == (None, None)
    with pytest.raises(meeting.MeetingError):
        meeting.choose("jfk", "meet", "Terminal 9")
    assert "Blue" in meeting.lot("jfk", "Terminal 4")
    assert meeting.label("meet", "Terminal 4") == "Inside, at baggage claim · Terminal 4"


def test_booking_stores_the_meeting_choice_and_refuses_a_wrong_terminal(now):
    from app.domain.preferences import JourneyPreferences
    from app.services import policy
    from tests.helpers import quote as make_quote

    def book(style, terminal):
        q = make_quote(now, origin="jfk", destination="manhattan")
        with tx() as conn:
            return bookings.create(
                conn, quote_id=q["quote_id"], contact=bookings.Contact("Ana Ruiz", "ana@example.com", "+1 212 555 0100"),
                trip=bookings.TripDetails("JFK", "350 Fifth Ave", "BA 117", None, style, terminal),
                preferences=JourneyPreferences(), remember=False, accepted_policy_version=policy.current(conn).version,
                source="test", cat=get_catalog(), now=now)[0]

    b = book("curbside", "Terminal 7" if "Terminal 7" in meeting.terminals("jfk") else "Terminal 4")
    assert b["pickup_style"] == "curbside" and b["terminal"] in meeting.terminals("jfk")
    with pytest.raises(Invalid):
        book("meet", "Terminal 99")


def test_owner_email_names_the_lot_for_an_airport_pickup_met_inside(now, gw):
    b, _ = confirmed(now, gw, origin="jfk", destination="manhattan")
    with tx() as conn:
        conn.execute("UPDATE bookings SET pickup_style = 'meet', terminal = 'Terminal 4' WHERE id = %s", (b["id"],))
    with tx() as conn:
        from app.services import notifications
        notifications.enqueue(conn, "owner_confirmed", bookings.get(conn, b["id"]), dedupe="t:owner", paid_cents=1)
    body = mail(b["id"], "owner_confirmed")["body_text"]
    assert "Meeting:   Inside, at baggage claim · Terminal 4" in body and "Park:" in body and "Blue" in body


# ------------------------------------------------------------------ changing a ride
def test_a_nearby_stop_applies_at_once_at_no_charge(now, gw):
    b, token = confirmed(now, gw)
    q = quote(b["id"], {"stops": NEARBY_STOP}, now)
    assert q["delta_cents"] == 0 and q["courtesy"] and q["button"] == "Confirm at no charge"
    out = ride_changes.confirm(token, q["id"], expected_delta_cents=0, now=now)
    assert out["status"] == "applied"
    after = get(b["id"])
    assert [s["address"] for s in after["stops"]] == ["1 Bridge Plaza, Fort Lee"] and after["stops"][0]["courtesy"]
    assert after["revision"] == 1 and after["courtesy_used"] and after["fare_cents"] == b["fare_cents"]
    assert {"ride_changed", "owner_ride_changed"} <= set(kinds(b["id"]))
    assert "This stop is on us" in mail(b["id"], "ride_changed")["body_text"]
    assert "Stop:      1 Bridge Plaza, Fort Lee" in mail(b["id"], "ride_changed")["body_text"]
    assert not gw.refunds and len(gw.sessions) == 1


def test_a_change_costing_more_waits_for_stripe_then_applies(now, gw):
    b, token = confirmed(now, gw)
    q = quote(b["id"], {"stops": QUEENS_STOP}, now)
    assert q["delta_cents"] > 0 and q["button"].startswith("Confirm and pay $")
    out = ride_changes.confirm(token, q["id"], expected_delta_cents=q["delta_cents"], now=now)
    assert out["status"] == "awaiting_payment" and out["checkout_url"].startswith("https://checkout.stripe.test/")
    params = gw.sessions[-1]["params"]
    assert params["line_items"][0]["price_data"]["unit_amount"] == q["delta_cents"]
    assert params["metadata"]["change_id"] == q["id"] and params["success_url"].endswith("?change=returned")
    assert get(b["id"])["revision"] == 0                     # nothing changes before the money is in
    # the same button again reuses the same Stripe page
    assert ride_changes.confirm(token, q["id"], expected_delta_cents=q["delta_cents"], now=later(now, 1)) == out
    assert pay_change(gw, b["id"], q["delta_cents"], later(now, 3)) == "change_applied"
    after = get(b["id"])
    assert after["fare_cents"] == b["fare_cents"] + q["delta_cents"] == q["new_fare_cents"]
    assert after["amount_cents"] == b["amount_cents"] + q["delta_cents"] and after["revision"] == 1
    assert "You paid the difference" in mail(b["id"], "ride_changed")["body_text"]
    with tx() as conn:
        assert money.totals(conn, b["id"])["paid_cents"] == after["amount_cents"]
        live = conn.execute("SELECT upper(during) AS until FROM reservations WHERE booking_id = %s "
                            "AND released_at IS NULL", (b["id"],)).fetchone()
    assert live["until"] == after["service_end"] > b["service_end"]   # the calendar holds the longer ride


def test_a_cheaper_change_refunds_the_difference_from_the_newest_payment(now, gw):
    b, token = confirmed(now, gw)
    up = quote(b["id"], {"stops": QUEENS_STOP}, now)
    ride_changes.confirm(token, up["id"], expected_delta_cents=up["delta_cents"], now=now)
    pay_change(gw, b["id"], up["delta_cents"], now)
    down = quote(b["id"], {"stops": [], "dropoff": {"place": "lga", "address": "LaGuardia Terminal B"}},
                 later(now, 10))
    assert down["delta_cents"] < 0 and down["button"].startswith("Confirm change · $")
    out = ride_changes.confirm(token, down["id"], expected_delta_cents=down["delta_cents"], now=later(now, 11))
    assert out == {"status": "applied", "refund_cents": -down["delta_cents"], "summary": down["summary"]}
    # the change's own payment goes back first, then the fare's
    first_sid, change_sid = gw.sessions[0]["id"], gw.sessions[-1]["id"]
    refunded = {pi: cents for pi, cents, _ in gw.refunds}
    assert sum(refunded.values()) == -down["delta_cents"]
    assert refunded[f"pi_{change_sid}"] == min(up["delta_cents"], -down["delta_cents"])
    assert all(key.startswith(f"change-refund:{down['id']}:") for *_, key in gw.refunds)
    if -down["delta_cents"] > up["delta_cents"]:
        assert refunded[f"pi_{first_sid}"] == -down["delta_cents"] - up["delta_cents"]
    after = get(b["id"])
    assert after["fare_cents"] == down["new_fare_cents"] and after["dropoff_address"] == "LaGuardia Terminal B"
    with tx() as conn:
        assert money.totals(conn, b["id"])["paid_cents"] == after["amount_cents"]
    # Stripe's refund messages don't flag the trip: the money was a change's, not a cancellation
    for i, (pi, cents, _) in enumerate(gw.refunds):
        assert payments.handle_event(*signed(refund_event(b, cents, f"evt_r{i}", pi)), now=later(now, 12)) == \
            "refund_recorded"
    assert get(b["id"])["review_flag"] is None


def test_cancelling_after_changes_counts_every_payment(now, gw):
    b, token = confirmed(now, gw)
    up = quote(b["id"], {"stops": QUEENS_STOP}, now)
    ride_changes.confirm(token, up["id"], expected_delta_cents=up["delta_cents"], now=now)
    pay_change(gw, b["id"], up["delta_cents"], now)
    with tx() as conn:
        row, outcome = bookings.cancel(conn, b["id"], actor="customer", reason=None, now=later(now, 20))
    assert outcome["refund_cents"] == b["amount_cents"] + up["delta_cents"]      # full refund window: both payments
    payments.settle_cancellation(outcome, now=later(now, 20))
    assert sorted(c for _, c, _ in gw.refunds) == sorted([b["amount_cents"], up["delta_cents"]])


def test_a_change_paid_after_it_was_replaced_is_refunded_in_full(now, gw):
    b, token = confirmed(now, gw)
    first = quote(b["id"], {"stops": QUEENS_STOP}, now)
    ride_changes.confirm(token, first["id"], expected_delta_cents=first["delta_cents"], now=now)
    stale_sid = gw.sessions[-1]["id"]
    quote(b["id"], {"stops": NEARBY_STOP}, later(now, 2))        # replaces it before it was paid
    ev = paid_event(stale_sid, b["id"], first["delta_cents"], f"pi_{stale_sid}")
    assert payments.handle_event(*signed(ev), now=later(now, 3)) == "change_not_applied"
    assert gw.refunds == [(f"pi_{stale_sid}", first["delta_cents"], f"change-unapplied:{_payment_id(stale_sid)}")]
    after = get(b["id"])
    assert after["revision"] == 0 and after["stops"] == [] and after["fare_cents"] == b["fare_cents"]
    note = mail(b["id"], "change_not_applied")
    assert "refunded it in full" in note["body_text"] and "Your ride as it stands now" in note["body_text"]
    with tx() as conn:   # the refund that comes back is the change's, so nothing is counted twice
        assert money.totals(conn, b["id"])["paid_cents"] == b["amount_cents"]


def _payment_id(session_id):
    with tx() as conn:
        return conn.execute("SELECT id FROM payments WHERE checkout_session_id = %s", (session_id,)).fetchone()["id"]


def test_an_unpaid_change_page_that_expires_leaves_the_ride(now, gw):
    b, token = confirmed(now, gw)
    q = quote(b["id"], {"stops": QUEENS_STOP}, now)
    ride_changes.confirm(token, q["id"], expected_delta_cents=q["delta_cents"], now=now)
    ev = session_event(gw.sessions[-1]["id"], b, etype="checkout.session.expired", status="unpaid")
    assert payments.handle_event(*signed(ev), now=later(now, 40)) == "session_expired"
    with tx() as conn:
        assert conn.execute("SELECT status FROM ride_changes WHERE id = %s", (q["id"],)).fetchone()["status"] == "expired"
    assert get(b["id"])["revision"] == 0


def test_a_quote_is_held_briefly_and_only_for_the_ride_it_priced(now, gw):
    b, token = confirmed(now, gw)
    q = quote(b["id"], {"stops": NEARBY_STOP}, now)
    with pytest.raises(Conflict) as late:
        ride_changes.confirm(token, q["id"], expected_delta_cents=0, now=later(now, RULES["quote_minutes"] + 1))
    assert late.value.code == "change_expired"
    q2 = quote(b["id"], {"stops": NEARBY_STOP}, later(now, 10))
    with pytest.raises(Conflict) as moved:
        ride_changes.confirm(token, q2["id"], expected_delta_cents=500, now=later(now, 10))
    assert moved.value.code == "change_stale"                   # not the amount the rider was shown
    # a quote priced on the ride before another change can't be used once the ride has changed
    q3 = quote(b["id"], {"stops": NEARBY_STOP}, later(now, 12))
    q4 = quote(b["id"], {"stops": QUEENS_STOP}, later(now, 12))
    with pytest.raises(Conflict) as replaced:
        ride_changes.confirm(token, q3["id"], expected_delta_cents=0, now=later(now, 12))
    assert replaced.value.code == "change_expired" and q4["status"] == "quoted"


def test_nothing_to_change_and_bad_asks_are_refused(now, gw):
    b, _ = confirmed(now, gw)
    with pytest.raises(Invalid) as same:
        quote(b["id"], {"stops": []}, now)
    assert same.value.code == "no_change"
    with pytest.raises(Invalid):
        quote(b["id"], {"stops": [{"place": "atlantis", "address": "1 Main St"}]}, now)
    with pytest.raises(Invalid):
        quote(b["id"], {"stops": [{"place": "queens", "address": ""}]}, now)
    with pytest.raises(Invalid):
        quote(b["id"], {"stops": QUEENS_STOP * (RULES["max_stops"] + 1)}, now)


def test_changes_online_close_two_hours_before_pickup(now, gw):
    b, _ = confirmed(now, gw)
    too_late = b["pickup_at"] - timedelta(minutes=RULES["notice_minutes"] - 1)
    with pytest.raises(Conflict) as e:
        quote(b["id"], {"stops": NEARBY_STOP}, too_late)
    assert e.value.code == "too_late" and "2 hours before pickup" in e.value.message
    # the owner can still arrange it, up to the end of the ride
    assert quote(b["id"], {"stops": NEARBY_STOP}, too_late, actor="admin")["status"] == "quoted"


def test_only_confirmed_rides_change_online(now, gw):
    b, _ = request(now)
    with pytest.raises(Conflict) as e:
        quote(b["id"], {"stops": NEARBY_STOP}, now)
    assert e.value.code == "not_confirmed"


def test_a_change_that_would_run_into_the_next_commitment_is_refused(now, gw):
    b, _ = confirmed(now, gw, service="hourly", origin="manhattan", hours=3)
    with tx() as conn:   # the owner's own time, right after the ride
        conn.execute("""INSERT INTO reservations (vehicle_id, driver_id, during, kind, note)
                        VALUES (%s, %s, tstzrange(%s, %s, '[)'), 'block', 'dentist')""",
                     (VEHICLE_ID, DRIVER_ID, b["service_end"] + timedelta(minutes=45),
                      b["service_end"] + timedelta(hours=3)))
    with pytest.raises(Conflict) as e:
        quote(b["id"], {"hours": 5}, now)
    assert e.value.code == "change_unavailable"
    # the ride's own time never stands in its way: a change that doesn't end later is fine
    assert quote(b["id"], {"dropoff": {"address": "The Plaza, Fifth Ave"}}, now)["delta_cents"] == 0


def test_switched_off_changes_are_refused(now, gw, monkeypatch):
    from dataclasses import replace
    from app import config
    b, _ = confirmed(now, gw)
    off = replace(config.get_settings(), ride_changes_enabled=False)
    with tx() as conn:
        with pytest.raises(Conflict) as e:
            ride_changes.quote(conn, b["id"], {"stops": NEARBY_STOP}, actor="customer", now=now, s=off)
    assert e.value.code == "off"


def test_owner_proposal_emails_the_rider_and_waits_for_them(now, gw):
    b, token = confirmed(now, gw)
    q = quote(b["id"], {"stops": NEARBY_STOP}, now, actor="admin")
    note = mail(b["id"], "change_proposed")
    assert "for you to confirm" in note["body_text"] and f"/trip/{token}#change" in note["body_text"]
    with tx() as conn:
        assert ride_changes.pending(conn, get(b["id"]), later(now, 30))["id"] == q["id"]
    assert ride_changes.confirm(token, q["id"], expected_delta_cents=0, now=later(now, 30))["status"] == "applied"


# ------------------------------------------------------------------ the trip page and its API
def test_trip_page_offers_changes_and_the_api_makes_them(client, now, gw):
    b, token = confirmed(now, gw)
    page = client.get(f"/trip/{token}")
    assert page.status_code == 200 and "Change your ride" in page.text and "Add a stop" in page.text
    r = client.post(f"/api/trips/{token}/changes/quote", json={"stops": NEARBY_STOP})
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["button"] == "Confirm at no charge" and r.headers["cache-control"] == "no-store"
    done = client.post(f"/api/trips/{token}/changes/{q['id']}/confirm", json={"expected_delta_cents": 0})
    assert done.status_code == 200 and done.json()["status"] == "applied"
    page = client.get(f"/trip/{token}")
    assert "1 Bridge Plaza, Fort Lee" in page.text and "Changes made" in page.text
    bad = client.post(f"/api/trips/{token}/changes/{uuid.uuid4()}/confirm", json={"expected_delta_cents": 0})
    assert bad.status_code == 404
    junk = client.post(f"/api/trips/{token}/changes/not-a-uuid/confirm", json={})
    assert junk.status_code == 404
    assert client.post(f"/api/trips/{token}/changes/quote", json={"stops": "x"}).status_code == 422


def test_trip_page_says_to_call_once_changes_close(client, now, gw):
    b, token = confirmed(now, gw)
    client.app.dependency_overrides.clear()
    from app.web.deps import clock
    client.app.dependency_overrides[clock] = lambda: b["pickup_at"] - timedelta(minutes=60)
    page = client.get(f"/trip/{token}").text
    assert "Change your ride" not in page and "Changes online close 2 hours before pickup" in page


def test_owner_sees_the_ride_and_proposes_a_change_for_the_rider(admin, now, gw):
    b, token = confirmed(now, gw, origin="jfk", destination="manhattan")
    with tx() as conn:
        conn.execute("UPDATE bookings SET pickup_style = 'meet', terminal = 'Terminal 4' WHERE id = %s", (b["id"],))
    page = admin.get("/admin").text
    assert "Inside, at baggage claim · Terminal 4 · park:" in page and "Propose a change" in page
    r = admin.post(f"/admin/bookings/{b['id']}/propose-change", follow_redirects=False,
                   data={"stop_place_1": "queens", "stop_address_1": "41-17 Main St, Flushing",
                         "dropoff_place": "manhattan", "dropoff_address": b["dropoff_address"],
                         "pickup_style": "curbside", "terminal": "Terminal 4"})
    assert r.status_code == 303 and "msg=" in r.headers["location"], r.headers["location"]
    assert "change_proposed" in kinds(b["id"])
    with tx() as conn:
        waiting = ride_changes.pending(conn, get(b["id"]), now)
    assert waiting["actor"] == "admin" and "41-17 Main St" in waiting["summary"]
    assert "A change for you to confirm." in admin.get(f"/trip/{token}").text
    bad = admin.post(f"/admin/bookings/{b['id']}/propose-change", follow_redirects=False,
                     data={"stop_place_1": "atlantis", "stop_address_1": "1 Main St", "dropoff_address": "x y z"})
    assert "err=" in bad.headers["location"]


def test_hours_read_as_a_person_writes_them_in_every_email(now, gw):
    """The database keeps hours to one decimal (3.0, 3.5): the emails say '3 hours' and '3.5 hours', not '3.0'."""
    b, token = confirmed(now, gw, service="hourly", origin="manhattan", hours=3)
    with tx() as conn:
        from app.services import notifications
        assert "Booked:    3 hours\n" in notifications._summary(bookings.get(conn, b["id"]))
    q = quote(b["id"], {"hours": 3.5}, now)
    assert q["delta_cents"] > 0 and "to 3.5 hours in all" in q["summary"]
    with tx() as conn:
        conn.execute("UPDATE bookings SET hours = 3.5 WHERE id = %s", (b["id"],))
        assert "Booked:    3.5 hours\n" in notifications._summary(bookings.get(conn, b["id"]))


def test_back_from_paying_the_page_says_what_it_knows(client, now, gw):
    """Back from Stripe: while Stripe's message is on its way the page says it will update by itself; once the change
    is settled (made, or refunded because it couldn't be), it says the payment went through, not that it's waiting."""
    b, token = confirmed(now, gw)
    q = client.post(f"/api/trips/{token}/changes/quote", json={"stops": QUEENS_STOP}).json()
    r = client.post(f"/api/trips/{token}/changes/{q['id']}/confirm", json={"expected_delta_cents": q["delta_cents"]})
    assert r.json()["status"] == "awaiting_payment"
    waiting = client.get(f"/trip/{token}?change=returned").text
    assert "Stripe is confirming your payment" in waiting and '"changeWaiting": true' in waiting
    assert pay_change(gw, b["id"], q["delta_cents"], now) == "change_applied"
    settled = client.get(f"/trip/{token}?change=returned").text
    assert "Your payment has gone through" in settled and "Stripe is confirming" not in settled
    assert '"changeWaiting": false' in settled
