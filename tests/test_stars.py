"""Celeste Stars: the rules (app/domain/rewards.py), the ledger and the trip lifecycle (services/rewards.py), the
rider's pages and calls (web/stars.py), and the owner's section (web/admin_stars.py)."""
from __future__ import annotations

import re
import threading
import uuid
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlparse

import psycopg
import pytest

import data
from app.db import tx
from app.domain.catalog import get_catalog
from app.domain.preferences import JourneyPreferences
from app.domain.rewards import RewardsError, StarsTerms, add_months, dollars
from app.domain.status import Status
from app.security import STARS_COOKIE
from app.services import bookings, notifications, payments, policy, rewards
from tests.conftest import NOW
from tests.helpers import approve, quote
from tests.test_api import quote_body
from tests.test_payments import session_event, signed, status_of

EMAIL, PHONE, NAME = "jordan@example.com", "+1 201 555 0147", "Jordan Ellis"
DAYS = ["2026-11-25T06:30", "2026-11-26T06:30", "2026-11-27T06:30", "2026-11-28T06:30", "2026-11-29T06:30"]


# ------------------------------------------------------------------ builders
def terms(**changes) -> StarsTerms:
    s = {**data.STARS["settings"], **changes}
    return StarsTerms.build("t", s, star_value_cents=5, min_fare_cents=rewards.min_fare_cents())


def switch(*keys, on=True):
    with tx() as conn:
        for k in keys or (rewards.STARS_ON,):
            rewards.set_switch(conn, k, on)


def everything_on():
    switch(rewards.STARS_ON, rewards.SPEND_ON, rewards.REFERRALS_ON)


def customer(email=EMAIL) -> dict | None:
    with tx() as conn:
        return rewards.by_email(conn, email)


def balance(email=EMAIL) -> int:
    c = customer(email)
    return c["stars_balance"] if c else 0


def give(stars, email=EMAIL, phone=PHONE) -> str:
    """A rider holding Stars (an owner adjustment), created if new."""
    with tx() as conn:
        conn.execute("INSERT INTO customers (email, full_name, phone) VALUES (%s, %s, %s) "
                     "ON CONFLICT (email) DO NOTHING", (email, NAME, phone))
        cid = rewards.by_email(conn, email)["id"]
        rewards.adjust(conn, cid, stars, "test balance", now=NOW)
    return str(cid)


def reserve(now=NOW, *, day=0, pickup=None, email=EMAIL, phone=PHONE, use_stars=False, referral=None,
            verified=None, expected=None, route=("bergen", "jfk")) -> tuple[dict, str]:
    """A reservation as bookings.create makes it (a request; pay() approves it), Bergen to JFK unless told
    otherwise."""
    q = quote(now, pickup=pickup or DAYS[day], origin=route[0], destination=route[1])
    with tx() as conn:
        return bookings.create(
            conn, quote_id=q["quote_id"], contact=bookings.Contact(NAME, email, phone),
            trip=bookings.TripDetails("12 Prospect Ave, Hackensack NJ", "JFK Terminal 4"),
            preferences=JourneyPreferences(), remember=False, accepted_policy_version=policy.current(conn).version,
            source="test", cat=get_catalog(), now=now, use_stars=use_stars, referral_code=referral,
            stars_customer=verified, expected_amount_cents=expected)


def pay(b, token, gw, now=NOW) -> dict:
    """Approve (if still a request), open Stripe Checkout and receive its webhook, with a payment intent of its own."""
    if status_of(b["id"])["status"] == "requested":
        approve(b["id"], now)
    payments.start_checkout(token, now=now)
    b = status_of(b["id"])
    event = session_event(gw.sessions[-1]["id"], b)
    event["data"]["object"]["payment_intent"] = f"pi_{uuid.uuid4().hex[:16]}"
    assert payments.handle_event(*signed(event), now=now) == "confirmed"
    return status_of(b["id"])


def complete(b, now=NOW) -> dict:
    with tx() as conn:
        for target in (Status.EN_ROUTE, Status.ARRIVED, Status.IN_VEHICLE, Status.COMPLETED):
            row = bookings.advance(conn, b["id"], target, now=now)
    return row


def ride(gw, now=NOW, **kw) -> dict:
    """Reserve, pay and complete a trip."""
    b, token = reserve(now, **kw)
    return complete(pay(b, token, gw, now), now)


def stripe_refund(b, total_refunded_cents) -> str:
    with tx() as conn:
        pi = conn.execute("SELECT payment_intent_id FROM payments WHERE booking_id = %s AND payment_intent_id IS NOT NULL",
                          (b["id"],)).fetchone()["payment_intent_id"]
    event = {"id": f"evt_{uuid.uuid4().hex}", "type": "charge.refunded", "livemode": False,
             "data": {"object": {"id": f"ch_{uuid.uuid4().hex[:8]}", "payment_intent": pi,
                                 "amount_refunded": total_refunded_cents}}}
    return payments.handle_event(*signed(event), now=NOW)


def ledger(email=EMAIL) -> list[dict]:
    with tx() as conn:
        return conn.execute("""SELECT l.kind, l.stars, l.event_key, l.meta FROM stars_ledger l
                               JOIN customers c ON c.id = l.customer_id WHERE c.email = %s ORDER BY l.id""",
                            (email,)).fetchall()


def outbox(kind) -> list[dict]:
    with tx() as conn:
        return conn.execute("SELECT * FROM outbox WHERE kind = %s ORDER BY id", (kind,)).fetchall()


def paid(b) -> int:
    with tx() as conn:
        return conn.execute("SELECT amount_cents FROM payments WHERE booking_id = %s AND status <> 'open'",
                            (b["id"],)).fetchone()["amount_cents"]


# ------------------------------------------------------------------ the rules
def test_a_star_is_always_shown_with_its_dollars():
    t = terms()
    assert t.label(1240) == "1,240 Stars ($62)" and t.label(1) == "1 Star ($0.05)"
    assert dollars(825) == "$8.25" and dollars(6200) == "$62"
    assert t.summary().startswith("Earn 1 Star for every $1 you pay (5% back)")


def test_each_level_earns_on_what_was_paid_rounded_down():
    t = terms()
    member, gold, black = t.tiers
    assert [t.earned(20_000, x) for x in t.tiers] == [200, 240, 280]
    assert t.earned(1_099, gold) == 13                       # 13.19 → 13: never more than was earned
    assert t.earned(0, black) == 0 and t.earned(-500, black) == 0
    assert [t.percent_back(x) for x in t.tiers] == ["5%", "6%", "7%"]


def test_levels_have_clear_boundaries():
    t = terms()
    assert t.tier_for(149_999).name == "Member" and t.tier_for(150_000).name == "Gold"
    assert t.tier_for(499_999).name == "Gold" and t.tier_for(500_000).name == "Black"
    assert t.next_tier(100_000) == (t.tiers[1], 50_000) and t.next_tier(600_000) is None


def test_stars_pay_at_most_half_in_steps_from_the_minimum():
    t = terms()
    assert t.usable(100_000, 12_500) == 1_200                # $62.50 room → 1,250 → steps of 100 → 1,200
    assert t.usable(650, 20_000) == 600 and t.usable(499, 20_000) == 0
    c = t.credits(12_500, balance=100_000, use_stars=True)
    assert (c.stars, c.stars_cents, c.amount_cents) == (1_200, 6_000, 6_500)
    assert t.credits(12_500, balance=100_000).stars == 0     # only when the rider asks
    assert terms(spend_below_min_fare=False).usable(100_000, 12_500) == 0      # the floor setting
    assert terms(spend_max_percent=90).usable(10**6, 100) == 0                 # never below Stripe's 50¢
    for fare in (100, 5_000, 12_500, 33_333, 250_000):
        for t2 in (terms(), terms(spend_max_percent=90, spend_min_stars=100)):
            c = t2.credits(fare, balance=10**7, use_stars=True, referred=True)
            assert c.amount_cents >= 50, (fare, c)


def test_a_friends_first_ride_is_a_share_up_to_a_limit():
    t = terms()
    assert t.referral_discount(20_000) == 3_000 and t.referral_discount(50_000) == 5_000
    assert t.referral_discount(55) == 5                      # 15% would be 8¢: a real charge of 50¢ stays


def test_referrers_earn_within_both_caps():
    t = terms()
    assert t.referrer_stars(200_000) == 2_000
    assert t.referrer_stars(200_000, from_friend=4_000) == 1_000            # 5,000 per friend
    assert t.referrer_stars(200_000, this_year=19_500) == 500                # 20,000 a year
    assert t.referrer_stars(200_000, from_friend=5_000) == 0


def test_stars_follow_the_money_in_proportion():
    assert StarsTerms.share(1_200, 5_000, 10_000) == 600
    assert StarsTerms.share(1_200, 10_000, 10_000) == 1_200 and StarsTerms.share(1_200, 0, 10_000) == 0
    assert StarsTerms.share(3, 1, 2) == 2                                    # half up


@pytest.mark.parametrize("changes, message", [
    ({"tiers": [{"name": "Gold", "min_spend_cents": 100, "stars_per_dollar": "1"}]}, "must start at $0"),
    ({"tiers": [{"name": "A", "min_spend_cents": 0, "stars_per_dollar": "2"},
                {"name": "B", "min_spend_cents": 100, "stars_per_dollar": "1"}]}, "can't earn fewer"),
    ({"tiers": [{"name": "A", "min_spend_cents": 0, "stars_per_dollar": "1"},
                {"name": "a", "min_spend_cents": 100, "stars_per_dollar": "1"}]}, "different name"),
    ({"spend_min_stars": 550}, "whole number of steps"),
    ({"spend_max_percent": 95}, "from 0 to 90"),
    ({"reminder_days": 120, "expiry_months": 3}, "well before"),
    ({"referrer_cap_per_friend": 30_000}, "can't be more than the most Stars a year"),
    ({"tiers": [{"name": "A", "min_spend_cents": 0, "stars_per_dollar": "1.234"}]}, "two decimals"),
])
def test_settings_that_make_no_sense_are_explained(changes, message):
    with pytest.raises(RewardsError, match=re.escape(message)):
        terms(**changes)


def test_faq_answers_are_filled_from_the_settings():
    words = terms(welcome_stars=1_000).words()
    for f in data.STARS["faqs"]:
        assert "{" not in f["a"].format(**words), f["q"]
    assert words["welcome"] == "1,000 Stars ($50)"


# ------------------------------------------------------------------ off by default
def test_nothing_shows_or_earns_while_the_programme_is_off(client, gw):
    b = ride(gw)
    assert ledger() == [] and balance() == 0
    assert client.get("/stars").status_code == 404 and client.get("/stars/me").status_code == 404
    assert client.get("/api/config").json()["stars"] == {"on": False}
    assert 'id="stars"' not in client.get("/terms").text
    assert "Stars" not in outbox("confirmed")[0]["body_text"]
    thanks = outbox("review_request")                         # a thank-you all the same, without Stars
    assert len(thanks) == 1 and "Stars" not in thanks[0]["body_text"] and b["ref"] in thanks[0]["body_text"]
    assert b["status"] == "completed"


# ------------------------------------------------------------------ earning
def test_a_completed_paid_ride_earns_once_with_the_welcome_bonus(gw):
    switch()
    b = ride(gw)
    net = paid(b)
    assert [(r["kind"], r["stars"]) for r in ledger()] == [("earned", net // 100), ("welcome", 500)]
    assert balance() == net // 100 + 500
    with tx() as conn:                                        # a replay (double tap, retried job) earns nothing
        assert rewards.on_completed(conn, status_of(b["id"]), now=NOW) is None
    assert len(ledger()) == 2
    thanks = outbox("review_request")[0]
    assert thanks["subject"].endswith(f"Thank you — {rewards.default().label(net // 100 + 500)} earned")
    assert "Welcome to Celeste Stars" in thanks["body_text"] and "/stars/me?t=" in thanks["body_text"]
    ride(gw, day=1)                                           # the welcome comes once
    assert [r["kind"] for r in ledger()].count("welcome") == 1


def test_confirmation_says_what_the_trip_will_earn(gw):
    switch()
    b, token = reserve()
    pay(b, token, gw)
    body = outbox("confirmed")[0]["body_text"]
    assert "Celeste Stars" in body and "This trip earns about" in body and "/stars/me?t=" in body


def test_test_trips_never_earn(gw):
    switch()
    b, token = reserve()
    b = pay(b, token, gw)
    with tx() as conn:
        conn.execute("UPDATE bookings SET is_test = true WHERE id = %s", (b["id"],))
    complete(b)
    assert ledger() == []


def test_status_comes_from_the_last_twelve_months(gw):
    switch()
    first = ride(gw)
    with tx() as conn:                                        # make the first ride a $1,500 one
        conn.execute("UPDATE payments SET amount_cents = 150000 WHERE booking_id = %s", (first["id"],))
        assert rewards.standing(conn, customer()["id"], NOW)["tier"] == "Gold"
        assert rewards.standing(conn, customer()["id"], add_months(NOW, 12) + timedelta(days=1))["tier"] == "Member"
    second = ride(gw, day=1)
    earned = [r for r in ledger() if r["event_key"] == f"earn:{second['id']}"][0]
    assert earned["meta"]["tier"] == "Gold" and earned["stars"] == int(paid(second) * Decimal("1.2") // 100)


# ------------------------------------------------------------------ spending
def test_spending_reserves_stars_and_the_charge_stays_above_zero(gw):
    everything_on()
    cid = give(5_000)
    b, token = reserve(use_stars=True, verified=cid)
    t = rewards.default()
    expect = t.usable(5_000, b["fare_cents"])
    assert b["stars_spent"] == expect and b["stars_cents"] == expect * 5
    assert b["amount_cents"] == b["fare_cents"] - b["stars_cents"] > 0
    assert balance() == 5_000 - expect
    b = pay(b, token, gw)
    assert gw.sessions[-1]["params"]["line_items"][0]["price_data"]["unit_amount"] == b["amount_cents"]
    assert "Stars:" in outbox("confirmed")[0]["body_text"]


def test_spending_needs_a_verified_email(gw):
    everything_on()
    give(5_000)
    with pytest.raises(Exception) as e:
        reserve(use_stars=True, verified=None)
    assert getattr(e.value, "code", None) == "stars_unverified"
    other = give(5_000, email="someone@else.com", phone="+1 973 555 0100")
    with pytest.raises(Exception):                            # a pass for another email doesn't count
        reserve(use_stars=True, verified=other)
    assert balance() == 5_000


def test_two_reservations_cannot_spend_the_same_stars(gw):
    everything_on()
    cid = give(1_000)
    results, errors = [], []

    def go(day):
        try:
            results.append(reserve(day=day, use_stars=True, verified=cid)[0])
        except Exception as e:                                # pragma: no cover - reported below
            errors.append(e)

    threads = [threading.Thread(target=go, args=(d,)) for d in (0, 1)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors and len(results) == 2
    assert sorted(b["stars_spent"] for b in results) == [0, 1_000]
    assert balance() == 0


def test_the_shown_total_is_the_charged_total(gw):
    everything_on()
    cid = give(5_000)
    with pytest.raises(Exception) as e:
        reserve(use_stars=True, verified=cid, expected=1)
    assert getattr(e.value, "code", None) == "amount_changed"
    assert balance() == 5_000                                 # nothing reserved, nothing spent


def test_the_ledger_is_append_only_and_a_balance_never_goes_negative():
    cid = give(100)
    with pytest.raises(psycopg.errors.RaiseException):
        with tx() as conn:
            conn.execute("UPDATE stars_ledger SET stars = 1000")
    with pytest.raises(psycopg.errors.RaiseException):
        with tx() as conn:
            conn.execute("DELETE FROM stars_ledger")
    with pytest.raises(psycopg.errors.CheckViolation):
        with tx() as conn:
            rewards.post(conn, cid, "spent", -101, "spend:too-much", now=NOW)
    with tx() as conn:
        assert rewards.post(conn, cid, "adjusted", 5, "same-event", now=NOW)
        assert not rewards.post(conn, cid, "adjusted", 5, "same-event", now=NOW)     # one row per business event
    assert balance() == 105


# ------------------------------------------------------------------ stars follow the money
@pytest.mark.parametrize("end", ["decline", "expire", "rider_cancel"])
def test_a_trip_that_ends_unpaid_returns_every_star(gw, end):
    everything_on()
    cid = give(5_000)
    b, token = reserve(use_stars=True, verified=cid)
    spent = b["stars_spent"]
    with tx() as conn:
        if end == "decline":
            bookings.decline(conn, b["id"], reason="No car", now=NOW)
        elif end == "rider_cancel":
            bookings.cancel(conn, b["id"], actor="rider", reason=None, now=NOW)
    if end == "expire":
        approve(b["id"], NOW)
        with tx() as conn:
            bookings.release_expired_holds(conn, NOW + timedelta(days=1))
    assert spent and balance() == 5_000
    with tx() as conn:                                        # settling again changes nothing
        assert rewards.settle(conn, status_of(b["id"]), now=NOW) == {"returned": 0, "reversed": 0}
    assert balance() == 5_000


def test_refunds_return_spent_stars_in_the_same_share(gw):
    everything_on()
    cid = give(5_000)
    b, token = reserve(use_stars=True, verified=cid)
    b = pay(b, token, gw)
    spent, charged = b["stars_spent"], b["amount_cents"]
    assert stripe_refund(b, charged // 2) == "refund_recorded"            # half refunded in Stripe…
    assert balance() == 5_000 - spent + StarsTerms.share(spent, charged // 2, charged)
    with tx() as conn:                                                    # …then cancelled with the rest
        b, outcome = bookings.cancel(conn, b["id"], actor="admin", reason=None, now=NOW, refund="full")
    assert outcome["refund_cents"] == charged - charged // 2 and balance() == 5_000
    assert stripe_refund(b, charged) == "refund_recorded"                 # Stripe's record of it changes nothing
    assert balance() == 5_000 and len([r for r in ledger() if r["kind"] == "returned"]) == 2


def test_a_late_cancellation_without_a_refund_keeps_the_stars_spent(gw):
    everything_on()
    cid = give(5_000)
    b, token = reserve(use_stars=True, verified=cid)
    b = pay(b, token, gw)
    with tx() as conn:
        bookings.cancel(conn, b["id"], actor="admin", reason="No-show", now=NOW, refund="none")
    assert balance() == 5_000 - b["stars_spent"]


def test_a_refund_after_the_ride_takes_back_what_it_earned(gw):
    switch()
    b = ride(gw)
    earned = paid(b) // 100
    assert stripe_refund(b, paid(b) // 2) == "refund_recorded"
    kept = StarsTerms.share(earned, paid(b) - paid(b) // 2, paid(b))      # half a Star stays with the rider
    assert balance() == kept + 500
    assert stripe_refund(b, paid(b)) == "refund_recorded"                 # a full refund: welcome too
    assert balance() == 0
    kinds = [(r["kind"], (r["meta"] or {}).get("of")) for r in ledger()]
    assert ("reversed", "welcome") in kinds and kinds.count(("reversed", "earned")) == 2


def test_a_take_back_never_drives_a_balance_below_zero(gw):
    everything_on()
    b = ride(gw)                                               # earns, plus the welcome
    cid = str(customer()["id"])
    with tx() as conn:
        c = rewards.customer(conn, cid)
        rewards.post(conn, cid, "spent", -c["stars_balance"], "spend:elsewhere", now=NOW)
    assert stripe_refund(b, paid(b)) == "refund_recorded"
    assert balance() == 0


# ------------------------------------------------------------------ the owner and approvals
def test_an_owner_price_change_keeps_the_charge_above_zero(gw):
    everything_on()
    cid = give(50_000)
    b, _ = reserve(use_stars=True, verified=cid)
    before = balance()
    row = approve(b["id"], NOW, amount_cents=13_000, adjust_reason="Shorter route")
    t = rewards.default()
    assert row["fare_cents"] == 13_000 and row["stars_spent"] == t.usable(10**6, 13_000)
    assert row["amount_cents"] == 13_000 - row["stars_cents"] > 0
    assert balance() == before + (b["stars_spent"] - row["stars_spent"])     # what no longer fits comes back


def test_the_owner_can_use_a_riders_stars_on_approval(gw):
    switch()                                                   # riders can't spend yet: only the owner can
    give(5_000)
    b, token = reserve()
    with tx() as conn:
        offer = rewards.owner_offer(conn, status_of(b["id"]))
    assert offer and offer["stars"] == rewards.default().usable(5_000, b["fare_cents"])
    row = approve(b["id"], NOW, use_stars=True)
    assert row["stars_spent"] == offer["stars"] and row["amount_cents"] == b["fare_cents"] - offer["cents"]
    assert balance() == 5_000 - offer["stars"]
    with tx() as conn:                                        # and it comes back if the trip doesn't go ahead
        bookings.cancel(conn, b["id"], actor="admin", reason=None, now=NOW, refund="full")
    assert balance() == 5_000


# ------------------------------------------------------------------ referrals
def referrer_code(email="host@example.com") -> str:
    cid = give(0 or 1, email=email, phone="+1 973 555 0199")
    with tx() as conn:
        return rewards.referral_code(conn, cid)


def test_a_friend_gets_the_welcome_and_the_referrer_earns_on_what_they_pay(gw):
    everything_on()
    code = referrer_code()
    b, token = reserve(referral=code.lower(), route=("hudson", "manhattan"))
    with tx() as conn:
        list_cents, floor = rewards.quote_prices(conn, b["quote_id"])
    t = rewards.default()
    # what the introductory offer already took off counts against it (no stacking); prices have no floor now
    assert list_cents > b["fare_cents"] and floor == 0
    assert b["referral_cents"] == t.referral_discount(b["fare_cents"], list_cents=list_cents)
    assert 0 < b["referral_cents"] < t.referral_discount(b["fare_cents"])
    b = complete(pay(b, token, gw))
    net = paid(b)
    assert net == b["fare_cents"] - b["referral_cents"]
    assert balance("host@example.com") == 1 + net // 100
    assert customer()["referred_by"] == customer("host@example.com")["id"]
    assert outbox("stars_referral")[0]["to_email"] == "host@example.com"
    second = ride(gw, day=1)                                   # later rides earn the referrer too (no discount)
    assert second["referral_cents"] == 0
    assert balance("host@example.com") == 1 + net // 100 + paid(second) // 100
    assert stripe_refund(second, paid(second)) == "refund_recorded"       # and refunds take it back
    assert balance("host@example.com") == 1 + net // 100


def test_a_code_where_the_offer_took_more_takes_nothing_off_but_the_referrer_still_earns(gw):
    everything_on()
    code = referrer_code()
    far = ("ocean", "jfk")                      # a long ride: the introductory offer takes off more than $50
    with tx() as conn:                          # what the booking card is told before the rider reserves
        q = quote(NOW, pickup=DAYS[0], origin=far[0], destination=far[1])
        snap = conn.execute("SELECT snapshot FROM quotes WHERE id = %s", (q["quote_id"],)).fetchone()["snapshot"]
        assert snap["list_cents"] - q["amount_cents"] >= rewards.default().friend_max_cents
        assert "floor_cents" not in snap                                      # prices have no floor now
        o = rewards.offer(conn, fare_cents=q["amount_cents"], email=EMAIL, phone=PHONE, use_stars=False,
                          referral_code_given=code, list_cents=snap["list_cents"])
        v = o.view(rewards.current(conn), verified=False)
    assert v["referral_cents"] == 0 and v["referral"]["applied"] and v["referral"]["code"] == code
    assert "still earns Stars" in v["referral"]["message"]
    b = complete(pay(*reserve(referral=code, route=far), gw))
    assert b["referral_cents"] == 0 and b["referral_code"] == code
    assert customer()["referred_by"] == customer("host@example.com")["id"]
    assert balance("host@example.com") == 1 + paid(b) // 100


def test_referrer_stars_stop_at_the_cap_per_friend(gw):
    everything_on()
    with tx() as conn:
        rewards.save(conn, {**data.STARS["settings"], "referrer_cap_per_friend": 150}, now=NOW)
    code = referrer_code()
    ride(gw, referral=code)
    ride(gw, day=1)
    assert balance("host@example.com") == 1 + 150


@pytest.mark.parametrize("email, phone, why", [
    ("host@example.com", PHONE, "can't be used on your own"),                 # the referrer's own email
    ("new@example.com", "+1 (973) 555-0199", "can't be used on your own"),    # the referrer's phone
])
def test_self_referral_is_refused(email, phone, why):
    everything_on()
    code = referrer_code()
    with tx() as conn:
        who, reason = rewards.referral_check(conn, code, email=email, phone=phone)
    assert who is None and why in reason


def test_the_discount_is_for_a_first_ride_and_a_switched_off_code_gives_nothing(gw):
    everything_on()
    code = referrer_code()
    ride(gw)                                                    # Jordan has ridden already
    with tx() as conn:
        assert "first ride" in rewards.referral_check(conn, code, email=EMAIL, phone=PHONE)[1]
        rewards.set_code_active(conn, customer("host@example.com")["id"], False)
        assert "isn't active" in rewards.referral_check(conn, code, email="x@y.com", phone="+1 212 555 0101")[1]


# ------------------------------------------------------------------ expiry
def test_expiry_reminds_once_then_expires_once(gw):
    switch()
    b = ride(gw)
    held = balance()
    remind_at = add_months(b["completed_at"], 12) - timedelta(days=29)
    with tx() as conn:
        assert rewards.daily(conn, remind_at - timedelta(days=2)) == {"reminded": 0, "expired": 0}
        assert rewards.daily(conn, remind_at) == {"reminded": 1, "expired": 0}
        assert rewards.daily(conn, remind_at + timedelta(hours=1)) == {"reminded": 0, "expired": 0}  # same day
        assert rewards.daily(conn, remind_at + timedelta(days=1), force=True) == {"reminded": 0, "expired": 0}
    assert len(outbox("stars_expiry_reminder")) == 1
    expires = add_months(b["completed_at"], 12) + timedelta(days=1)
    with tx() as conn:
        assert rewards.daily(conn, expires + timedelta(days=1)) == {"reminded": 0, "expired": 1}
        assert rewards.daily(conn, expires + timedelta(days=2)) == {"reminded": 0, "expired": 0}
    assert balance() == 0 and ledger()[-1]["stars"] == -held


def test_a_ride_restarts_the_expiry_clock(gw):
    switch()
    ride(gw)
    later = add_months(NOW, 11)
    ride(gw, now=later, pickup="2027-10-25T06:30")
    with tx() as conn:
        assert rewards.expiry_due(conn, add_months(NOW, 12) + timedelta(days=5)) == []


# ------------------------------------------------------------------ rider pages and calls
def test_my_stars_link_verifies_the_device_without_revealing_anything_before(client, gw):
    switch()
    ride(gw)
    page = client.get("/stars/me")
    assert page.status_code == 200 and "Email me a link" in page.text and "Your Balance" not in page.text
    url = notifications.my_stars_url(customer()["id"], EMAIL)
    r = client.get(urlparse(url).path + "?" + urlparse(url).query, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/stars/me" and STARS_COOKIE in r.cookies
    page = client.get("/stars/me")
    assert f"{balance():,} <span>Stars</span>" in page.text and f"Worth {dollars(balance() * 5)}" in page.text
    assert "Welcome bonus" in page.text and page.headers["cache-control"] == "no-store"
    bad = client.get("/stars/me?t=nonsense", follow_redirects=False)
    assert bad.status_code == 200 and "That link has expired" in bad.text


def test_a_code_is_sent_only_to_an_email_with_stars_and_the_answer_is_the_same(client):
    everything_on()
    give(800)
    a = client.post("/api/stars/code", json={"email": "nobody@example.com"}).json()
    b = client.post("/api/stars/code", json={"email": EMAIL}).json()
    assert a == b and "If this email has Stars" in a["message"]
    sent = outbox("stars_code")
    assert [m["to_email"] for m in sent] == [EMAIL]
    code = re.search(r"\b(\d{6})\b", sent[0]["subject"]).group(1)
    preview = {"quote_id": client.post("/api/quotes", json=quote_body()).json()["quote_id"], "email": EMAIL,
               "phone": PHONE, "use_stars": True}
    before = client.post("/api/stars/preview", json=preview).json()
    assert before["needs_code"] and before["stars"]["balance"] is None and before["stars"]["used"] == 0
    assert client.post("/api/stars/verify", json={"email": EMAIL, "code": code}).status_code == 200
    after = client.post("/api/stars/preview", json=preview).json()
    assert not after["needs_code"] and after["stars"]["balance"] == 800 and after["stars"]["used"] == 800
    assert after["amount_cents"] == after["fare_cents"] - 4_000
    again = client.post("/api/stars/verify", json={"email": EMAIL, "code": code})
    assert again.status_code == 422                           # a code works once


def test_codes_expire_and_stop_after_too_many_tries():
    give(800)
    with tx() as conn:
        code = rewards.new_code(conn, EMAIL, now=NOW)
        assert rewards.check_code(conn, EMAIL, code, now=NOW + timedelta(minutes=11)) == ("expired", None)
        code = rewards.new_code(conn, EMAIL, now=NOW)
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(rewards.CODE_ATTEMPTS - 1):
            assert rewards.check_code(conn, EMAIL, wrong, now=NOW)[0] == "wrong"
        assert rewards.check_code(conn, EMAIL, wrong, now=NOW)[0] == "locked"          # the last try says so
        assert rewards.check_code(conn, EMAIL, code, now=NOW)[0] == "locked"           # even the right code
        assert rewards.new_code(conn, EMAIL, now=NOW)                       # a third code in 15 minutes…
        assert rewards.new_code(conn, EMAIL, now=NOW) is None               # …but not a fourth
        assert rewards.new_code(conn, "nobody@example.com", now=NOW) is None


def test_reserving_with_stars_through_the_website(client, gw):
    everything_on()
    cid = give(2_000)
    client.cookies.set(STARS_COOKIE, __import__("app.security", fromlist=["x"]).make_stars_token(
        "pass", cid, EMAIL, 3600), domain="test.example")
    q = client.post("/api/quotes", json=quote_body()).json()
    v = client.post("/api/stars/preview", json={"quote_id": q["quote_id"], "email": EMAIL, "phone": PHONE,
                                                "use_stars": True}).json()
    from tests.test_api import booking_body
    body = booking_body(q["quote_id"], accept_policy_version=q["policy"]["version"], use_stars=True,
                        expected_amount_cents=v["amount_cents"])
    r = client.post("/api/bookings", json=body)
    assert r.status_code == 201, r.text
    assert r.json()["stars_spent"] == v["stars"]["used"] > 0 and r.json()["amount_cents"] == v["amount_cents"]
    stale = client.post("/api/quotes", json=quote_body(pickup_local="2026-11-27T06:30")).json()
    body = booking_body(stale["quote_id"], accept_policy_version=stale["policy"]["version"], use_stars=True,
                        expected_amount_cents=v["amount_cents"])
    assert client.post("/api/bookings", json=body).json()["error"] == "amount_changed"


def test_pages_and_terms_follow_the_switches_and_the_settings(client, admin):
    everything_on()
    page = client.get("/stars")
    assert page.status_code == 200 and "How You Earn" in page.text and "Share the Ride" in page.text
    assert 'class="stars-photo"' in page.text and "/static/images/stars.webp" in page.text   # the draft's photo
    terms_page = client.get("/terms").text
    assert 'id="stars"' in terms_page and "500 Stars ($25)" in terms_page and "30 days' notice" in terms_page
    limits = "Referral discounts are not added to existing promotions."  # what StarsTerms.referral_discount does is
    assert limits in page.text and limits in terms_page                # written wherever riders read the offer
    assert client.get("/api/config").json()["stars"]["spend"] is True
    switch(rewards.REFERRALS_ON, on=False)
    rewards.forget()
    assert "Share the Ride" not in client.get("/stars").text
    with tx() as conn:
        rewards.save(conn, {**data.STARS["settings"], "welcome_stars": 1_000}, now=NOW)
    rewards.forget()
    assert "1,000 Stars ($50)" in client.get("/stars").text and "1,000 Stars ($50)" in client.get("/terms").text


def test_the_home_page_shows_the_program_only_while_it_is_on(client):
    """The built home page holds a placeholder after The Celeste Standard; each request fills it from the switches
    and settings in force (marketing/stars_section.py): nothing while the program is off, no word of using Stars or
    of their dollar value while spending is off, no referral band while referrals are off."""
    def home() -> str:
        r = client.get("/")
        assert r.status_code == 200
        return " ".join(r.text.split())

    def part(page: str, pattern: str) -> str:
        return re.search(pattern + r".*?</section>", page).group()

    off = home()
    assert 'id="stars"' not in off and 'class="sec stars-home"' not in off and "<!--STARS-->" not in off
    assert 'data-slot="stars"' not in off

    switch()                                     # the program alone: earning, no spending, no referrals
    page = home()
    assert page.index('id="standard"') < page.index('id="stars"') < page.index('id="how"')
    section = part(page, r'<section class="sec stars-home" id="stars"')
    assert "Introducing</span> <em>Celeste Stars.</em>" in section and "500</strong>" in section
    assert "Welcome Stars" in section and "Welcome Credit" not in section and "$25" not in section
    assert "toward a future fare" not in section and "<b>Use:</b>" not in section
    assert "5% at Member, 6% at Gold and 7% at Black" in section and "last 12 months" in section
    assert "expire after 12 months" in section and 'href="/stars"' in section
    img = re.search(r'<img [^>]*data-slot="stars"[^>]*>', section).group()
    assert 'loading="lazy"' in img and 'width="1320" height="1024"' in img
    assert section.index('id="stars-h"') < section.index('class="stars-art"') < section.index('class="stars-tx"')
    assert 'id="referrals"' not in page

    everything_on()
    page = home()
    section = part(page, r'<section class="sec stars-home" id="stars"')
    assert "$25</strong>" in section and "Welcome Credit" in section and "500 Stars after your first" in section
    assert "toward a future fare" in section and "<b>Use:</b> When you reserve, from 500 Stars ($25)" in section
    assert "up to 50% of a fare" in section
    band = part(page, r'<section class="stars-ref" id="referrals"')
    assert "Up to 15% off" in band and "at most $50" in band and "1 Star per $1" in band
    assert "first 12 months" in band and 'href="/stars/me"' in band
    assert "never takes a fare below" in band and "5,000 Stars per friend" in band and "20,000 Stars" in band

    with tx() as conn:                           # the owner's numbers, not figures written into the page
        rewards.save(conn, {**data.STARS["settings"], "friend_percent": 10, "friend_max_cents": 4000,
                            "welcome_stars": 1_000}, now=NOW)
    page = home()
    assert "$50</strong>" in page and "1,000 Stars after your first" in page
    assert "Up to 10% off" in page and "at most $40" in page and "Up to 15% off" not in page

    switch(rewards.SPEND_ON, rewards.REFERRALS_ON, on=False)
    page = home()
    assert 'id="stars"' in page and "1,000</strong>" in page and "Welcome Credit" not in page
    assert 'id="referrals"' not in page and "<b>Use:</b>" not in page
    switch(on=False)
    assert 'id="stars"' not in home()


# ------------------------------------------------------------------ the owner's section
def test_owner_turns_switches_on_and_off(admin):
    r = admin.get("/admin/stars")
    assert r.status_code == 200 and "Switches" in r.text and "The Numbers" in r.text
    r = admin.post("/admin/stars/switch", data={"key": "stars", "on": "on"}, follow_redirects=False)
    assert r.status_code == 303
    with tx() as conn:
        assert rewards.switches(conn).on and not rewards.switches(conn).spend
    admin.post("/admin/stars/switch", data={"key": "stars_spend", "on": "on"})
    with tx() as conn:
        assert rewards.switches(conn).spend
    assert "Celeste Stars" in admin.get("/admin").text


def test_owner_previews_then_saves_new_rules(admin):
    page = admin.get("/admin/stars").text
    form = {k: v for k, v in re.findall(r'name="([a-z_0-9]+)" value="([^"]*)"', page)}
    form.update({"welcome_stars": "1,000", "tier_rate_2": "1.5", "action": "preview"})
    if 'name="spend_below_min_fare" checked' in page.replace("\n", " ") or "spend_below_min_fare" in page:
        form["spend_below_min_fare"] = "on"
    r = admin.post("/admin/stars/settings", data=form)
    assert r.status_code == 200 and "Preview: riders will read" in r.text and "1,000 Stars ($50)" in r.text
    with tx() as conn:
        assert rewards.current(conn).welcome_stars == 500                  # a preview saves nothing
    form["action"] = "save"
    r = admin.post("/admin/stars/settings", data=form, follow_redirects=False)
    assert r.status_code == 303 and "Saved" in r.headers["location"]
    with tx() as conn:
        t = rewards.current(conn)
    assert t.welcome_stars == 1_000 and t.tiers[2].stars_per_dollar == Decimal("1.5")
    assert t.spend_below_min_fare is True
    r = admin.post("/admin/stars/settings", data={**form, "spend_min_stars": "550"})
    assert r.status_code == 422 and "whole number of steps" in r.text and 'value="550"' in r.text


def test_owner_looks_up_a_rider_adjusts_merges_and_corrects(admin, gw):
    cid = give(1_000)
    other = give(300, email="jordan@work.com", phone="+1 973 555 0123")
    assert EMAIL in admin.get("/admin/stars?q=jordan").text
    page = admin.get(f"/admin/stars/customers/{cid}")
    assert page.status_code == 200 and "Every Star, In and Out" in page.text
    r = admin.post(f"/admin/stars/customers/{cid}/adjust", data={"stars": "+500", "reason": "Late pickup"},
                   follow_redirects=False)
    assert "Added" in r.headers["location"] and balance() == 1_500
    r = admin.post(f"/admin/stars/customers/{cid}/adjust", data={"stars": "-5000", "reason": "Oops"},
                   follow_redirects=False)
    assert "err=" in r.headers["location"] and balance() == 1_500
    r = admin.post(f"/admin/stars/customers/{cid}/adjust", data={"stars": "100", "reason": ""}, follow_redirects=False)
    assert "err=" in r.headers["location"]
    admin.post(f"/admin/stars/customers/{cid}/merge", data={"other_email": "jordan@work.com"})
    with tx() as conn:
        assert rewards.customer(conn, other)["stars_balance"] == 0
    assert balance() == 1_800 and balance("jordan@work.com") == 1_800                # either email finds them
    with tx() as conn:
        assert str(rewards.resolve(conn, other)) == cid                     # the work email collects here now
    admin.post(f"/admin/stars/customers/{cid}/email", data={"new_email": "jordan.ellis@example.com"})
    assert balance("jordan.ellis@example.com") == 1_800
    admin.post(f"/admin/stars/customers/{cid}/code", data={"active": "off"})
    with tx() as conn:
        assert rewards.customer(conn, cid)["referral_active"] is False
        assert rewards.referral_code(conn, cid) is None



def test_owner_tools_on_an_id_that_matches_no_customer_say_so(admin, gw):
    """A rider's address whose id matches no customer (mistyped, or copied from another copy of the site): each
    tool on that rider's page answers "No customer with that id." on the Stars page and changes nothing, never a
    server error."""
    other = give(300, email="jordan@work.com", phone="+1 973 555 0123")
    nobody = uuid.uuid4()
    for tool, form in (("adjust", {"stars": "1", "reason": "Late pickup"}),
                       ("merge", {"other_email": "jordan@work.com"}),
                       ("email", {"new_email": "someone@example.com"}), ("code", {"active": "on"})):
        r = admin.post(f"/admin/stars/customers/{nobody}/{tool}", data=form)
        assert r.status_code == 200 and urlparse(str(r.url)).path == "/admin/stars", (tool, r.status_code, r.url)
        assert "No customer with that id." in r.text, tool
    with tx() as conn:
        assert rewards.customer(conn, other)["merged_into"] is None
        assert not rewards.by_email(conn, "someone@example.com")
    assert balance("jordan@work.com") == 300


def test_owner_numbers_count_what_riders_hold_in_dollars(gw):
    switch()
    ride(gw)
    with tx() as conn:
        n = rewards.totals(conn, NOW + timedelta(minutes=1))
    assert n["outstanding"] == balance() and n["outstanding_cents"] == balance() * 5
    assert n["issued"]["recent"] == balance() and n["cost_percent"] is not None


def test_the_owner_turned_everything_on():
    """Migration 014 is the owner's "turn everything on" (13 December 2026): the programme, using Stars when
    reserving, and referrals, the same switches as /admin → Celeste Stars."""
    from pathlib import Path
    sql = (Path(__file__).resolve().parent.parent / "migrations" / "014_stars_on.sql").read_text()
    with tx() as conn:
        conn.execute(sql)
        assert rewards.raw_switches(conn) == {rewards.STARS_ON: True, rewards.SPEND_ON: True, rewards.REFERRALS_ON: True}
