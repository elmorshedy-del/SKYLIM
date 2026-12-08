"""Reserving and paying: the paths from the reservation card to a confirmed trip."""
from __future__ import annotations

import re

from app.services.notifications import money
from e2e.stage import JORDAN, OWNER_EMAIL, SAM, cents


def test_reserve_and_pay(story):
    """Jordan reserves Bergen County to JFK for Wednesday Nov 25 at 6:30 AM and pays on Stripe's page.
    Stripe asks for exactly the price the card showed, the trip page says Confirmed, Jordan gets the receipt
    and the owner gets the new-trip email. Nothing else is sent: the reminder to finish paying is withdrawn."""
    jordan = story.rider()
    price = jordan.reserve()
    stripe_page = jordan.on_stripe()
    jordan.win.snap("stripe-checkout")
    b = story.booking()
    assert b["status"] == "payment_pending" and b["instant"]
    assert cents(stripe_page["amount"]) == cents(price) == b["amount_cents"]
    assert stripe_page["email"] == JORDAN.email
    assert "Free cancellation up to 24 hours before pickup" in stripe_page["terms"]
    jordan.pay()
    jordan.win.snap("trip-confirmed", full=True)
    assert story.booking()["status"] == "confirmed"
    assert "Confirmed" in jordan.status()
    assert jordan.row("All-in price") == money(b["amount_cents"])
    story.tick()
    story.mail.expect(("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL))
    receipt = story.mail.one("confirmed")
    receipt.says(b["ref"], money(b["amount_cents"]), "Wed Nov 25, 2026 at 6:30 AM ET")
    receipt.says_text("by Tue Nov 24, 2026 at 6:30 AM ET: full refund ($270.00)")
    receipt.shows("Cancel by Tue Nov 24, 2026 at 6:30 AM ET", "Full refund · $270.00")
    assert receipt.html, "the receipt is the designed email"
    story.stage.wait(minutes=30)                      # the withdrawn reminder never goes out
    story.mail.expect(("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL))


def test_reserve_on_phone_with_flight_and_cabin(story):
    """Sam reserves on an iPhone: Newark to Manhattan with a flight number, a note for the chauffeur, three
    guests with a large bag and two carry-ons, the Work cabin, remembered for next time. Every detail reaches
    Stripe, the receipt, the owner's email and the trip page as Sam typed it."""
    sam = story.rider(SAM, device="phone")
    price = sam.reserve(origin="ewr", destination="manhattan", local="2026-11-25T14:00", guests=3, bags=1,
                        carry_ons=2, dropoff="200 Park Ave, New York", flight="UA 1234",
                        notes="Gate code 4512", mode="work", remember=True)
    sam.on_stripe()
    sam.win.snap("stripe-on-phone")
    sam.pay()
    sam.win.snap("trip-on-phone", full=True)
    b = story.booking()
    assert cents(price) == b["amount_cents"]
    assert (b["flight_number"], b["notes"], b["passengers"], b["large_bags"], b["carry_ons"]) == \
        ("UA 1234", "Gate code 4512", 3, 1, 2)
    assert b["preferences"]["mode"] == "work" and b["remember_preferences"]
    assert sam.row("Flight") == "UA 1234"
    cabin = sam.text("ul.check")
    assert "Cabin cool (about 68°F)" in cabin and "Charging cables out; smooth, steady driving" in cabin
    story.tick()
    story.mail.expect(("confirmed", SAM.email), ("owner_confirmed", OWNER_EMAIL))
    story.mail.one("confirmed").says("3 · 1 large bag · 2 carry-ons", "200 Park Ave, New York")    # both copies
    story.mail.one("owner_confirmed").says("Flight: UA 1234", "Notes: Gate code 4512", SAM.phone)
    saved = story.stage.one("SELECT saved_preferences FROM customers WHERE email = %s", SAM.email)
    assert saved["saved_preferences"]["mode"] == "work", "remembered for next time"


def test_hourly_reservation(story):
    """Jordan books the car by the hour: four hours from Manhattan. There is no drop-off to type; every email
    says 'As directed (hourly)'."""
    jordan = story.rider()
    price = jordan.reserve(origin="manhattan", destination=None, hourly=4, local="2026-11-25T18:00",
                           guests=4, bags=0)
    jordan.on_stripe()
    jordan.pay()
    b = story.booking()
    assert b["service"] == "hourly" and float(b["hours"]) == 4 and cents(price) == b["amount_cents"]
    story.tick()
    receipt = story.mail.one("confirmed")
    receipt.says_text("To:        As directed (hourly)", "Guests:    4\n")
    receipt.shows("As directed (hourly)")


def test_card_declined_then_paid(story):
    """Jordan's first card is declined on Stripe's page. Nothing changes on the site; the second card pays."""
    jordan = story.rider()
    jordan.reserve()
    jordan.on_stripe()
    assert jordan.card_declined() == "Your card was declined."
    jordan.win.snap("card-declined")
    assert story.booking()["status"] == "payment_pending"
    story.tick()
    story.mail.expect()                                 # a declined card sends nothing
    jordan.pay()
    assert story.booking()["status"] == "confirmed"


def test_back_from_stripe_then_reminder_then_pay(story):
    """Jordan reaches Stripe's page and goes back. The trip page says the car is still held and until when.
    Ten minutes later the reminder to finish paying arrives; its link opens the trip page, Pay securely opens
    the same Stripe page, and paying confirms the trip."""
    jordan = story.rider()
    jordan.reserve()
    first = jordan.on_stripe()
    jordan.back_from_stripe()
    assert jordan.status() == "Approved — Awaiting Payment"
    assert "Payment wasn't completed. Your car is still held until" in jordan.notice()
    assert re.search(r"held until \w{3}, \w{3} \d+, \d+:\d\d (AM|PM) ET", jordan.notice()), jordan.notice()
    jordan.win.snap("back-from-stripe", full=True)
    story.wait(minutes=9)
    story.mail.expect()                                 # not yet
    story.wait(minutes=2)
    story.mail.expect(("finish_payment", JORDAN.email))
    reminder = story.mail.one("finish_payment")
    b = story.booking()
    reminder.says("Your trip is held for you until Fri Nov 20, 2026 at 10:35 AM ET", b["ref"])
    jordan.open(reminder.link("/trip/"))
    jordan.pay_from_trip_page()
    again = jordan.on_stripe()
    assert again["session"] == first["session"], "the same Stripe session is reused while it is good"
    jordan.pay()
    story.tick()
    story.mail.expect(("finish_payment", JORDAN.email), ("confirmed", JORDAN.email),
                      ("owner_confirmed", OWNER_EMAIL))


def test_hold_lapses_without_payment(story):
    """Jordan reserves and never pays. The reminder goes at ten minutes; at 35 minutes the hold lapses, the time
    is offered to others again and Jordan is told nothing was charged. The trip page offers no payment."""
    jordan = story.rider()
    jordan.reserve()
    jordan.on_stripe()
    story.wait(minutes=11)
    story.wait(minutes=25)
    b = story.booking()
    assert b["status"] == "expired"
    story.mail.expect(("finish_payment", JORDAN.email), ("expired", JORDAN.email))
    story.mail.one("expired").says("No payment was taken", b["ref"])
    jordan.open(story.stage.trip_url(b))
    assert jordan.status() == "Hold Expired"
    assert not jordan.page.locator("a[href$='/pay']").count()
    jordan.win.snap("expired-trip-page", full=True)
    sam = story.rider(SAM)                              # the time is free again
    assert cents(sam.choose()) == b["amount_cents"]


def test_payment_arrives_after_hold_lapsed(story):
    """Stripe is slow: Jordan pays at the last minute, but Stripe's message arrives after the hold has lapsed and
    the time was released. The site doesn't confirm a trip it no longer holds: the booking stays expired and
    goes to the owner's 'Needs Your Attention' list as a late payment."""
    jordan = story.rider()
    jordan.reserve()
    jordan.on_stripe()
    story.clock.advance(minutes=34)
    story.stripe.hold_webhooks = True
    jordan.pay()
    story.clock.advance(minutes=2)
    from app.main import sweep_once                    # the minute loop runs before Stripe's message arrives
    sweep_once(now=story.clock.now())
    assert story.booking()["status"] == "expired"
    story.stripe.hold_webhooks = False
    story.tick()                                        # now Stripe's message arrives
    b = story.booking()
    assert b["status"] == "expired" and b["review_flag"] == "late_payment"
    owner = story.owner()
    attention = owner.section("Needs Your Attention")
    assert b["ref"] in attention and "late payment" in attention
    owner.win.snap("late-payment-flag", full=True)
    story.note("A payment that reaches the site after the hold lapsed leaves the booking 'Expired' (the rider was "
               "emailed that nothing was charged), and /admin has no button to refund or reinstate it: the owner "
               "must refund it in the Stripe dashboard.")


def test_calendar_file(story):
    """'Add to calendar' on the trip page downloads the pickup as a calendar event at the right time, with the
    pickup address, the trip page link and a reminder an hour before."""
    jordan = story.rider()
    jordan.reserve()
    jordan.on_stripe()
    jordan.pay()
    b = story.booking()
    ics = jordan.calendar()
    assert "DTSTART:20261125T113000Z" in ics            # 6:30 AM in New York
    assert f"UID:{b['ref']}@" in ics and "TRIGGER:-PT60M" in ics
    assert "12 Prospect Ave\\, Hackensack NJ" in ics
    assert story.stage.trip_url(b).split("/trip/")[1][:20] in ics.replace("\r\n ", "")
