"""Celeste Stars: the owner switching the programme on, earning on a first ride, the 'My Stars' link, spending Stars
with the emailed code (and a wrong or worn-out code), a friend's referral, Stars coming back when a trip is cancelled,
the owner adjusting a balance, and Stars expiring after a year without a ride, with the reminder a month before.

Each Star is worth 5¢. A Member earns 1 Star per $1 paid and the first completed ride adds 500, so Jordan's first ride
(Bergen County to JFK, $270, Wed Nov 25 2026) earns 270 + 500 = 770 Stars, worth $38.50. Stars go towards a fare in
steps of 100, up to half of it: on a $270 fare Jordan can use 700 of them, $35.
"""
from __future__ import annotations

import re

from playwright.sync_api import expect

from e2e.stage import JORDAN, OWNER_EMAIL, SAM, cents

SECOND_TRIP = {"date": "2026-12-02", "local": "2026-12-02T06:30"}
DONE = ("I’m setting off — En route", "I’ve arrived", "Rider is on board", "Trip completed")


def _stars_on(story):
    owner = story.owner()
    owner.stars_on()
    return owner


def _complete(story, owner, b, at: str) -> None:
    story.stage.at(at)
    for label in DONE:
        owner.advance(b, label)
    story.tick()


def _first_ride(story, owner, rider=None):
    """Jordan's first ride: reserved, paid and completed on Wed Nov 25. Returns (rider, booking)."""
    jordan = rider or story.rider()
    jordan.reserve()
    jordan.on_stripe()
    jordan.pay()
    b = story.booking()
    _complete(story, owner, b, "2026-11-25T05:40")
    return jordan, b


def _balance(story, email=JORDAN.email) -> int:
    return story.stage.one("SELECT stars_balance FROM customers WHERE email = %s", email)["stars_balance"]


def _code(story, email=JORDAN.email, after=0) -> str:
    return re.search(r"Your code is (\d{6})", story.mail.wait_for("stars_code", email, after=after).text).group(1)


def _to_review(rider, **journey):
    rider.choose(**{**SECOND_TRIP, **journey})
    rider.details(dropoff="JFK Terminal 4")
    rider.cabin()


def test_owner_switches_stars_on(story):
    """While the programme is off its page doesn't exist and the reservation card says nothing about Stars. The
    owner switches on the programme, using Stars when reserving, and referrals; the page then explains them."""
    jordan = story.rider()
    with jordan.win.expecting(404):
        jordan.open("/stars")
    assert "Page Not Found" in jordan.text("main")
    owner = story.owner()
    owner.stars_page()
    owner.win.snap("stars-switches-off", full=True)
    assert owner.stars_switch("stars") == "Celeste Stars is on."
    assert owner.stars_switch("stars_spend") == "Using Stars when reserving is on."
    assert owner.stars_switch("referrals") == "Referrals is on."
    jordan.open("/stars")
    jordan.sees("Celeste Stars", "How do I use them?", "How do referrals work?")
    jordan.win.snap("stars-page", full=True)
    assert owner.stars_switch("referrals", on=False) == "Referrals is off."
    jordan.open("/stars")
    assert "How do referrals work?" not in jordan.text("main")


def test_first_ride_earns_stars(story):
    """With Stars on, Jordan's first ride earns 270 Stars for the $270 paid and the 500 welcome. The thank-you email
    says so; from the trip page Jordan emails himself the 'My Stars' link, and opening it shows the balance."""
    owner = _stars_on(story)
    jordan, b = _first_ride(story, owner)
    assert _balance(story) == 770
    thanks = story.mail.one("review_request")
    assert thanks.shown_subject == "Thank you — 770 Stars ($38.50) earned"
    thanks.says("This trip earned you 270 Stars ($13.50).", "Welcome to Celeste Stars: 500 Stars ($25) are on us after "
                "your first ride.")
    if b["ref"] not in thanks.text:
        story.note("The thank-you email after a ride doesn't name the trip (its reference or date), though it asks the "
                   "rider to reply if anything fell short: the owner can't tell from a reply which trip it was about.")
    jordan.open(story.stage.trip_url(b))
    answer = jordan.email_my_stars()
    assert answer == "We've emailed a link to your Stars to the address on this trip."
    link = story.mail.wait_for("stars_link", JORDAN.email)
    page = jordan.open(link.link("/stars/me")) or jordan.text("main")
    assert "770" in page, page
    jordan.win.snap("my-stars", full=True)


def test_spend_stars_with_the_emailed_code(story):
    """On a new device, Jordan ticks 'Use my Celeste Stars' for a second trip. The site emails a 6-digit code; once
    entered, the card takes 700 Stars ($35) off the $270 fare, Stripe asks for $235, and 70 Stars are left."""
    owner = _stars_on(story)
    _first_ride(story, owner)
    phone = story.rider(device="phone")                    # a device the site hasn't seen Jordan use
    _to_review(phone)
    sent = len(story.mail.messages)
    phone.use_stars()
    code = _code(story, after=sent)
    phone.enter_code(code)
    expect(phone.page.locator("#stars-use-label")).to_have_text(re.compile(r"^Use 700 "))
    assert phone.page.inner_text("#stars-use-label") == "Use 700 Stars ($35) of your 770 Stars ($38.50)"
    assert phone.total() == "$235 all-inclusive"
    phone.win.snap("stars-applied")
    assert phone.review() == "Reserve & Pay $235"
    phone.send()
    assert phone.on_stripe()["amount"] == "$235.00"
    phone.pay()
    b = story.booking()
    assert (b["fare_cents"], b["stars_spent"], b["stars_cents"], b["amount_cents"]) == (27000, 700, 3500, 23500)
    assert _balance(story) == 70
    story.tick()
    receipt = [m for m in story.mail.of("confirmed") if m.booking_id == str(b["id"])][0]
    receipt.says("$235.00", "700")


def test_wrong_code_then_too_many_tries(story):
    """Jordan mistypes the code. Each wrong try says so; the fifth wears the code out, and even the right code no
    longer works. 'Send a new code' sends a fresh one, which works."""
    owner = _stars_on(story)
    _first_ride(story, owner)
    phone = story.rider(device="phone")
    _to_review(phone)
    sent = len(story.mail.messages)
    phone.use_stars()
    code = _code(story, after=sent)
    wrong = "111111" if code != "111111" else "222222"
    with phone.win.expecting(400, 422):
        for _ in range(4):
            assert phone.enter_code(wrong) == "That code isn't right. Check the email and try again."
        assert phone.enter_code(wrong) == "Too many tries. Ask for a new code."
        assert phone.enter_code(code) == "Too many tries. Ask for a new code."
    phone.win.snap("code-locked")
    sent = len(story.mail.messages)
    story.clock.advance(minutes=1)          # a moment later (the site takes the newest code, by when it was made)
    phone.page.click("#stars-resend")
    fresh = _code(story, after=sent)
    assert fresh != code
    phone.enter_code(fresh)
    expect(phone.page.locator("#stars-use-label")).to_have_text(re.compile(r"^Use 700 "))


def test_referral_gives_a_friend_15_percent_and_the_referrer_stars(story):
    """Jordan's thank-you email carries a referral link. Sam, new to the site, opens it and reserves: the card takes
    15% off Sam's first ride ($40.50), Stripe asks for $229.50, and when Sam's ride is completed Jordan earns 1 Star
    per $1 Sam paid and is emailed about it."""
    owner = _stars_on(story)
    _first_ride(story, owner)
    link = re.search(r"https?://\S+/\?ref=[A-Z0-9-]+", story.mail.one("review_request").text).group(0)
    sam = story.rider(SAM)
    sam.open(link)
    _to_review(sam, origin="bergen", destination="jfk")
    expect(sam.page.locator("#ref-msg")).to_be_visible()
    assert sam.page.inner_text("#ref-msg").startswith("A friend’s welcome: 15% off your first ride, with code ")
    assert sam.total() == "$229.50 all-inclusive"
    sam.win.snap("friends-welcome")
    assert sam.review() == "Reserve & Pay $229.50"
    sam.send()
    assert sam.on_stripe()["amount"] == "$229.50"
    sam.pay()
    sb = story.booking()
    assert (sb["fare_cents"], sb["referral_cents"], sb["amount_cents"]) == (27000, 4050, 22950)
    _complete(story, owner, sb, "2026-12-02T05:40")
    assert _balance(story, SAM.email) == 229 + 500
    assert _balance(story) == 770 + 229
    story.mail.one("stars_referral", JORDAN.email).says("you earned 229 Stars")


def test_stars_come_back_when_a_trip_is_cancelled(story):
    """Jordan uses 700 Stars on a second trip, then cancels it in time for a full refund: the $235 paid goes back
    and so do the 700 Stars. The cancellation email says both."""
    owner = _stars_on(story)
    jordan, _ = _first_ride(story, owner)
    _to_review(jordan)
    sent = len(story.mail.messages)
    jordan.use_stars()
    jordan.enter_code(_code(story, after=sent))
    expect(jordan.page.locator("#stars-use-label")).to_have_text(re.compile(r"^Use 700 "))
    jordan.review()
    jordan.send()
    jordan.on_stripe()
    jordan.pay()
    b = story.booking()
    assert _balance(story) == 70
    story.stage.at("2026-11-29T09:00")
    jordan.open(story.stage.trip_url(b) + "#cancel")
    jordan.sees("700 of the 700 Celeste Stars you used come back to your balance.")
    question, answer = jordan.cancel()
    assert answer == "Cancelled. $235.00 is on its way back to you, and a confirmation is in your inbox."
    story.tick()
    assert _balance(story) == 770
    cancelled = [m for m in story.mail.of("cancelled") if m.booking_id == str(b["id"])][0]
    cancelled.says("$235.00", "700 Celeste Stars ($35) used on this trip are back in your balance.")
    if "$235.00 (your full fare)" in cancelled.text:
        story.note("When Stars paid part of a trip, the cancellation email calls the money refunded 'your full fare' "
                   "($235.00), though the fare was $270.00 and the other $35 was Stars, which come back separately. "
                   "'Everything you paid' would be exact.")


def test_owner_adjusts_a_riders_stars(story):
    """The owner finds Jordan in the Stars section and adds 300 Stars with a reason. Jordan's balance shows it."""
    owner = _stars_on(story)
    _first_ride(story, owner)
    assert owner.adjust_stars(JORDAN.email, 300, "Sorry for the wait at JFK") == "Added 300 Stars ($15)."
    assert _balance(story) == 1070
    owner.win.snap("rider-stars", full=True)
    with owner.win.expecting(400, 422):
        assert not owner.adjust_stars(JORDAN.email, -5000, "Too many").startswith("Took away")
    assert _balance(story) == 1070


def test_stars_expire_after_a_year_without_a_ride(story):
    """Jordan's last completed ride was Nov 25 2026. A month before the year is up Jordan is reminded, with the date;
    with no ride by then, the 770 Stars expire."""
    owner = _stars_on(story)
    _first_ride(story, owner)
    story.stage.at("2027-10-25T10:00")
    assert not story.mail.of("stars_expiry_reminder")
    story.stage.at("2027-10-26T10:00")
    reminder = story.mail.one("stars_expiry_reminder", JORDAN.email)
    reminder.says("A reminder that your 770 Stars", "2027")
    story.stage.at("2027-11-24T10:00")
    assert _balance(story) == 770
    story.stage.at("2027-11-26T10:00")
    assert _balance(story) == 0
    assert len(story.mail.of("stars_expiry_reminder")) == 1
