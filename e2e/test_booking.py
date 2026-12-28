"""Reserving and paying: the paths from the reservation card to a confirmed trip."""
from __future__ import annotations

import re

from playwright.sync_api import expect

from app.services.notifications import money
from e2e.fares import FARE, listed, quoted, shown
from e2e.stage import HOME, JORDAN, OWNER_EMAIL, SAM, cents


def test_reserve_and_pay(story):
    """Jordan reserves Hackensack to JFK for Wednesday Nov 25 at 6:30 AM and pays on Stripe's page.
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
    jordan.sees("Thank you. Your reservation is confirmed.", "please check your spam or junk folder")
    story.tick()
    story.mail.expect(("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL))
    receipt = story.mail.one("confirmed")
    receipt.says(b["ref"], money(b["amount_cents"]), "Wed Nov 25, 2026 at 6:30 AM ET")
    receipt.says_text(f"by Tue Nov 24, 2026 at 6:30 AM ET: full refund ({money(b['amount_cents'])})")
    receipt.shows("Cancel by Tue Nov 24, 2026 at 6:30 AM ET", f"Full refund · {money(b['amount_cents'])}")
    assert receipt.html, "the receipt is the designed email"
    story.stage.wait(minutes=30)                      # the withdrawn reminder never goes out
    story.mail.expect(("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL))


def test_reserving_from_a_landing_page(story):
    """Ads and searches bring people to pages that open the card with their journey already chosen. On the JFK page
    only the destination is chosen, so the card asks for the pickup and lists times once it has one. On the NYC
    page the whole journey is chosen (Manhattan to Newark Airport) and the times are waiting when the card opens:
    Jordan picks one and pays."""
    jordan = story.rider()
    p = jordan.page
    jordan.open_card("/airport-transfers/jfk")
    assert (p.input_value("#q-from"), p.input_value("#q-to")) == ("", "jfk")
    assert jordan.slots_message() == "Choose your journey and date to see available pickup times."
    assert "2026-11-25T06:30" in jordan.plan(origin=HOME, destination=None, date="2026-11-25")
    jordan.open_card("/nyc-chauffeur-service")
    assert (p.input_value("#q-from"), p.input_value("#q-to")) == ("manhattan", "ewr")
    expect(p.locator("#q-slot-grid .slot").first).to_be_visible()    # for the day already in the card
    jordan.win.snap("landing-card-ready")
    price = jordan.reserve(origin="manhattan", destination="ewr", local="2026-11-25T14:00",
                           dropoff="Newark Terminal C", path="/nyc-chauffeur-service")
    jordan.on_stripe()
    jordan.pay()
    b = story.booking()
    q = story.stage.one("SELECT origin, destination FROM quotes WHERE id = %s", b["quote_id"])
    assert b["status"] == "confirmed" and (q["origin"], q["destination"]) == ("manhattan", "ewr")
    assert cents(price) == b["amount_cents"]
    story.tick()
    story.mail.one("confirmed").says(b["ref"], "Newark Terminal C", "Wed Nov 25, 2026 at 2:00 PM ET")


def test_the_introductory_offer_on_every_journey(story):
    """The card shows the launch offer on every journey booked online: 10% off the regular price (rounded down to
    $5, so never less than 10%), with the regular price beside it — Jersey City to Manhattan, Manhattan to Newark
    Airport and Hackensack to JFK alike. There is no cost floor for it to stop at."""
    jordan = story.rider()
    p = jordan.page

    def card(origin: str, destination: str, local: str) -> tuple[str, str, str]:
        price = jordan.choose(origin=origin, destination=destination, local=local)
        offer = p.inner_text("#r-offer") if p.is_visible("#r-offer") else ""
        return price, p.inner_text("#r-was"), offer

    for origin, destination, local in (("30 Hudson St, Jersey City", "manhattan", "2026-11-25T14:00"),
                                       ("manhattan", "ewr", "2026-11-25T14:00"), (HOME, "jfk", "2026-11-25T06:30")):
        regular = listed(origin, destination)
        assert quoted(origin, destination) <= regular * 0.9, "the offer takes at least 10% off"
        assert card(origin, destination, local) == (
            shown(quoted(origin, destination)), shown(regular),
            f"Introductory rate — 10% off our regular price of {shown(regular)} until January 31")
        if destination == "ewr":
            jordan.win.snap("offer-on-every-journey")


def test_reserve_on_phone_with_flight_and_cabin(story):
    """Sam reserves on an iPhone: Newark to Manhattan with a flight number, to be met inside at baggage claim at
    Terminal C, a note for the chauffeur, three guests with a large bag and two carry-ons, the Work cabin,
    remembered for next time. Every detail reaches Stripe, the receipt, the owner's email (with the lot to park in)
    and the trip page as Sam typed it."""
    sam = story.rider(SAM, device="phone")
    price = sam.reserve(origin="ewr", destination="manhattan", local="2026-11-25T14:00", guests=3, bags=1,
                        carry_ons=2, pickup="Newark Liberty Airport", dropoff="200 Park Ave, New York", flight="UA 1234",
                        notes="Gate code 4512", mode="work", remember=True, meeting="meet", terminal="Terminal C")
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
    assert (b["pickup_style"], b["terminal"]) == ("meet", "Terminal C")
    assert sam.row("Meeting") == "Inside, at baggage claim · Terminal C"
    cabin = sam.text("ul.check")
    assert "Cabin cool (about 68°F)" in cabin and "Charging cables out; smooth, steady driving" in cabin
    story.tick()
    story.mail.expect(("confirmed", SAM.email), ("owner_confirmed", OWNER_EMAIL))
    story.mail.one("confirmed").says("3 · 1 large bag · 2 carry-ons", "200 Park Ave, New York")    # both copies
    story.mail.one("owner_confirmed").says("Flight: UA 1234", "Notes: Gate code 4512", SAM.phone)
    story.mail.one("owner_confirmed").row("Meeting", "Inside, at baggage claim · Terminal C")
    story.mail.one("owner_confirmed").says("Park:      Short Term C")
    saved = story.stage.one("SELECT saved_preferences FROM customers WHERE email = %s", SAM.email)
    assert saved["saved_preferences"]["mode"] == "work", "remembered for next time"


def test_every_cabin_choice_and_going_back(story):
    """In Your Cabin each kind of ride sets its own temperature, music and conversation: Work is cool and quiet,
    Relax cool with soft music, Quiet comfortable and quiet, Family comfortable with soft music and conversation
    welcome. Jordan picks Family, then tries every setting (ending warm, with their own music and little talk),
    says no to the water and asks for a toddler seat, which asks for the child's age and weight. Going Back to
    correct the pickup address keeps every choice. The trip page and the owner's trip card list them in words."""
    jordan = story.rider()
    jordan.choose()
    jordan.details(pickup="12 Oak Lane, Englewood", dropoff="JFK Terminal 4")
    p, f = jordan.page, jordan.page.locator("#book-form")
    for mode, settings in (("work", ("cool", "off", "minimal")), ("relax", ("cool", "soft", "minimal")),
                           ("quiet", ("normal", "off", "minimal")), ("family", ("normal", "soft", "normal"))):
        jordan.tap("mode", mode)
        assert tuple(jordan.chosen(g) for g in ("temperature", "music", "conversation")) == settings, mode
    for name, value in (("temperature", "cool"), ("temperature", "normal"), ("temperature", "warm"),
                        ("music", "off"), ("music", "soft"), ("music", "guest_choice"),
                        ("conversation", "normal"), ("conversation", "minimal")):
        jordan.tap(name, value)
    assert jordan.chosen("mode") == "family", "changing a setting keeps the kind of ride"
    f.locator("label.check:has([name=still_water])").click()
    expect(f.locator("[name=still_water]")).not_to_be_checked()
    child = f.locator("[data-child]")
    expect(child).to_be_hidden()
    for seat, asks in (("infant", True), ("none", False), ("toddler", True)):
        f.locator("[name=child_seat]").select_option(seat)
        (expect(child).to_be_visible if asks else expect(child).to_be_hidden)()
    f.locator("[name=child_details]").fill("3 years, 32 lb")
    f.locator("[name=requests]").fill("An umbrella at the door, please")
    jordan.win.snap("cabin-chosen", full=True)

    jordan.back("Your Details")
    expect(p.locator("#book-back")).to_be_hidden()
    expect(f.locator("[name=pickup_address]")).to_have_value("12 Oak Lane, Englewood")
    f.locator("[name=pickup_address]").fill("14 Oak Lane, Englewood")
    p.click("#book-next")
    jordan._moved_on_to("Your Cabin")
    assert [jordan.chosen(g) for g in ("mode", "temperature", "music", "conversation")] == \
        ["family", "warm", "guest_choice", "minimal"], "going back keeps the cabin"
    expect(f.locator("[name=child_details]")).to_have_value("3 years, 32 lb")
    expect(f.locator("[name=still_water]")).not_to_be_checked()
    p.click("#book-next")
    jordan._moved_on_to("Review")
    review = jordan.text("#book-review")
    assert "14 Oak Lane, Englewood" in review, review
    cabin = re.search(r"Cabin\s*\n?\s*(.+)", review)
    assert cabin and cabin.group(1).strip() == "Family · Warm · Child seat", \
        f"the Review step names the cabin as the Cabin step did: {review}"
    jordan.back("Your Cabin")
    p.click("#book-next")
    jordan._moved_on_to("Review")
    assert jordan.review() == f"Reserve & Pay {shown(FARE)}"
    jordan.send()
    jordan.on_stripe()
    jordan.pay()
    b = story.booking()
    assert b["pickup_address"] == "14 Oak Lane, Englewood"
    assert b["preferences"] == {"mode": "family", "temperature": "warm", "music": "guest_choice",
                                "conversation": "minimal", "still_water": False, "child_seat": "toddler",
                                "child_details": "3 years, 32 lb", "requests": "An umbrella at the door, please"}
    lines = ["Cabin warm (about 74°F)", "Bluetooth ready for the guest's phone", "Keep conversation minimal",
             "Allow extra loading time; bags first",
             "Child seat: forward-facing harness (3 years, 32 lb) — fit and check before pickup",
             "Request: An umbrella at the door, please"]
    on_trip_page = jordan.text("ul.check")
    assert all(line in on_trip_page for line in lines), on_trip_page
    assert "Still water" not in on_trip_page
    checklist = story.owner().checklist(b)
    assert checklist == lines, checklist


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
    assert jordan.status() == "Reserved — Awaiting Payment", "nobody approved it: Jordan reserved it"
    jordan.sees("Reserved — pay to confirm")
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


def test_paying_at_the_last_minute_with_stripe_slow(story):
    """Jordan pays a minute before the hold ends, and Stripe's message takes three minutes to arrive. The site keeps
    the time held a little past the hold while Stripe's page may have been paid, so the payment confirms the trip
    as usual instead of arriving for a trip already released."""
    jordan = story.rider()
    jordan.reserve()
    jordan.on_stripe()
    story.wait(minutes=11)                              # the reminder to finish paying
    story.clock.advance(minutes=23)
    story.stripe.hold_webhooks = True
    jordan.pay()                                        # minute 34 of 35
    story.wait(minutes=3)                               # the minute loop runs; Stripe's message hasn't come
    assert story.booking()["status"] == "payment_pending"
    story.stripe.hold_webhooks = False
    story.tick()                                        # now it comes
    b = story.booking()
    assert b["status"] == "confirmed" and not b["review_flag"]
    story.mail.expect(("finish_payment", JORDAN.email), ("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL))
    assert not story.stripe.refunds


def test_payment_arrives_after_hold_lapsed(story):
    """Jordan pays at the last minute, but Stripe's message is very slow: it arrives a quarter of an hour later, after
    the site has stopped waiting for it and released the time. The site doesn't confirm a trip it no longer holds:
    it refunds the payment in full by itself and tells Jordan why. The owner has nothing to do."""
    jordan = story.rider()
    jordan.reserve()
    jordan.on_stripe()
    story.wait(minutes=11)                              # the reminder to finish paying
    story.clock.advance(minutes=23)
    story.stripe.hold_webhooks = True
    jordan.pay()                                        # minute 34 of 35
    story.wait(minutes=9)                               # still held: Stripe's page may have been paid
    assert story.booking()["status"] == "payment_pending"
    story.wait(minutes=3)                               # ten minutes past the hold: the site stops waiting
    assert story.booking()["status"] == "expired"
    story.stripe.hold_webhooks = False
    story.tick()                                        # Stripe's message arrives at last
    b = story.booking()
    assert b["status"] == "expired" and not b["review_flag"], b["review_flag"]
    paid = story.stripe.session_for(b)
    assert paid.status == "complete" and paid.refunded == paid.amount, "the late payment wasn't refunded in full"
    story.mail.expect(("finish_payment", JORDAN.email), ("expired", JORDAN.email),
                      ("late_payment_refunded", JORDAN.email), ("refunded", JORDAN.email))
    story.mail.one("late_payment_refunded").says(
        f"Your payment of {money(b['amount_cents'])} reached us after the time held for this trip had been "
        "released, so we have refunded it in full. It usually appears within 5–10 business days.",
        "If you still need the ride, you can reserve it again on our website")
    jordan.open(story.stage.trip_url(b))
    assert jordan.status() == "Hold Expired"
    owner = story.owner()
    assert b["ref"] not in owner.section("Needs Your Attention")


def test_paying_on_a_second_payment_page(story):
    """Jordan opens Stripe's page, goes back, and 26 minutes later presses Pay securely again. The first page is
    nearly out of time, so a new one opens. Jordan pays on the new page; the first page, still open in another tab,
    is closed at once, so the fare can't be taken twice."""
    jordan = story.rider()
    jordan.reserve()
    first = jordan.on_stripe()["session"]
    old_tab = jordan.stripe_tab()                       # the first page, left open in another tab
    jordan.back_from_stripe()
    story.wait(minutes=26)                              # the reminder went at minute 10
    jordan.pay_from_trip_page()
    assert jordan.on_stripe()["session"] != first, "the nearly expired page was offered again"
    jordan.pay()
    story.tick()
    b = story.booking()
    assert b["status"] == "confirmed"
    assert story.stripe.closed_by_site == [first]
    assert jordan.press_pay(old_tab) == "This payment page has expired."
    story.tick()
    assert story.booking()["status"] == "confirmed" and not story.stripe.refunds
    story.mail.expect(("finish_payment", JORDAN.email), ("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL))


def test_paying_twice_while_stripe_is_slow(story):
    """As above, but Stripe's messages are slow, so Jordan pays on both pages before the site hears of either. The
    first payment confirms the trip; the second goes straight back in full and Jordan is told. The owner has nothing
    to do. (Before this was fixed, the second payment couldn't be recorded at all: the fare was taken twice and
    Stripe kept sending its message for days.)"""
    jordan = story.rider()
    jordan.reserve()
    jordan.on_stripe()
    old_tab = jordan.stripe_tab()
    jordan.back_from_stripe()
    story.wait(minutes=26)
    jordan.pay_from_trip_page()
    story.stripe.hold_webhooks = True
    jordan.pay()
    assert jordan.press_pay(old_tab) == "back on the trip page"     # Stripe takes the second payment too
    story.stripe.hold_webhooks = False
    story.tick()
    b = story.booking()
    assert b["status"] == "confirmed" and not b["review_flag"], b["review_flag"]
    pays = story.stage.all("SELECT checkout_session_id AS s, status, refunded_cents FROM payments "
                           "WHERE booking_id = %s AND paid_at IS NOT NULL", b["id"])
    second, first = sorted(story.stripe.sessions)[:2][::-1]     # the new page was paid first, then the old one
    assert {p["s"]: (p["status"], p["refunded_cents"]) for p in pays} == {
        second: ("paid", 0), first: ("duplicate", b["amount_cents"])}
    story.mail.expect(("finish_payment", JORDAN.email), ("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL),
                      ("late_payment_refunded", JORDAN.email), ("refunded", JORDAN.email))
    story.mail.one("late_payment_refunded").says(
        f"This trip had already been paid for when a second payment of {money(b['amount_cents'])} reached us, so "
        "we have refunded that second payment in full.", "Your trip is confirmed as before.")
    story.mail.one("refunded").says(money(b["amount_cents"]))
    jordan.open(story.stage.trip_url(b))
    assert jordan.status() == "Confirmed"
    assert b["ref"] not in story.owner().section("Needs Your Attention")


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
    assert "12 Prospect Ave\\, Hackensack\\, NJ" in ics
    assert story.stage.trip_url(b).split("/trip/")[1][:20] in ics.replace("\r\n ", "")
