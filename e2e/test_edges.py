"""Edge cases: two riders after the same time, a price left open too long, Stripe down, payment messages that must
not confirm a trip (forged, from the wrong account, for the wrong amount, sent twice), broken and altered links,
mistakes on the card, bots, and the owner pressing a button on a page that is out of date.

Unless a story says otherwise, Jordan's trip is Hackensack to JFK, Wed Nov 25 2026 at 6:30 AM ET, at fares.FARE,
and the stories start on Fri Nov 20 at 10:00 AM ET.
"""
from __future__ import annotations

import re

import stripe
from playwright.sync_api import expect

from e2e.fares import FARE, money, shown
from e2e.stage import HOME, JORDAN, OWNER_EMAIL, SAM


def _to_review(rider, **journey):
    rider.choose(**journey)
    rider.details(dropoff="JFK Terminal 4")
    rider.cabin()
    rider.review()


# ---------------------------------------------------------------------------------------------- the same time
def test_two_riders_want_the_same_time(story):
    """Jordan and Sam both have Wednesday 6:30 on their screens. Sam reserves first. When Jordan presses Reserve &
    Pay, the card says the time was just taken; closing that window shows the nearest open times; Jordan picks one
    and pays. Sam's trip is untouched and nobody is charged for the same time twice."""
    jordan, sam = story.rider(), story.rider(SAM)
    _to_review(jordan)
    sam.reserve()
    sam.on_stripe()
    with jordan.win.expecting(409):
        jordan.send()
        assert jordan.booking_error() == ("That time was just reserved by someone else. Close this to see the nearest "
                                          "open times.")
    jordan.win.snap("time-just-taken")
    jordan.page.click("#book .x")
    chips = jordan.page.locator("#r-alts .chip")
    expect(chips.first).to_be_visible()
    offered = chips.all_inner_texts()
    jordan.win.snap("nearest-open-times")
    chips.first.click()
    expect(jordan.page.locator("#r-book")).to_have_text("Reserve")
    jordan.details(dropoff="JFK Terminal 4")
    jordan.cabin()
    jordan.review()
    jordan.send()
    jordan.on_stripe()
    jordan.pay()
    sam.pay()
    mine, theirs = story.booking(), story.stage.one("SELECT * FROM bookings WHERE contact_email = %s", SAM.email)
    assert mine["contact_email"] == JORDAN.email and mine["status"] == theirs["status"] == "confirmed"
    assert mine["pickup_at"] != theirs["pickup_at"], offered


# ---------------------------------------------------------------------------------------------- an old price
def test_price_left_open_too_long(story):
    """Jordan prices the trip and leaves the card open for an hour. Prices hold for 45 minutes, so Reserve & Pay
    finds the price has expired: the card checks it again by itself and says it is unchanged, and Reserve & Pay
    then goes to payment at that price — nothing to close, nothing to type again."""
    jordan = story.rider()
    _to_review(jordan)
    first = story.stage.one("SELECT count(*) AS n FROM quotes")["n"]
    story.clock.advance(minutes=60)
    with jordan.win.expecting(409):
        jordan.send()
        expect(jordan.page.locator("#book-err")).to_have_text(
            f"That price had expired, so we checked again: it’s still {shown(FARE)}. Please reserve again.")
    assert story.stage.one("SELECT count(*) AS n FROM quotes")["n"] == first + 1, "a fresh price was asked for"
    expect(jordan.page.locator("#book-h")).to_have_text("Review")
    jordan.win.snap("price-expired-checked-again")
    jordan.send()
    assert jordan.on_stripe()["amount"] == money(FARE)


# ---------------------------------------------------------------------------------------------- Stripe down
def test_stripe_is_down_when_reserving(story):
    """Stripe doesn't answer when Jordan presses Reserve & Pay. The time is held for Jordan anyway and the card says
    so, with the reference. On the trip page 'Pay securely' fails once more while Stripe is down, with a plain
    message, then works."""
    story.stripe.fail_next_checkout = stripe.APIConnectionError("Stripe is unreachable")
    jordan = story.rider()
    jordan.reserve()
    done = jordan.done()
    b = story.booking()
    assert done["heading"] == "Reserved — Payment Pending"
    assert done["text"] == (f"Reference {b['ref']}. Your time is held — complete payment from your trip page to "
                            f"confirm.")
    jordan.win.snap("reserved-payment-pending")
    assert b["status"] == "payment_pending"
    story.stripe.fail_next_checkout = stripe.APIConnectionError("Stripe is unreachable")
    jordan.open(done["trip_url"])
    jordan.page.click("a[href$='/pay']")
    jordan.page.wait_for_url(re.compile(r".*pay_error="))
    assert jordan.notice() == "We couldn't open the payment page. Please try again or contact us."
    jordan.win.snap("pay-error-stripe-down", full=True)
    jordan.pay_from_trip_page()
    assert jordan.on_stripe()["amount"] == money(FARE)
    jordan.pay()
    assert story.booking()["status"] == "confirmed"
    story.tick()
    story.mail.expect(("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL))


# ---------------------------------------------------------------------------------------------- Stripe's messages
def test_payment_messages_that_must_not_confirm_a_trip(story):
    """While Jordan's car is held, the site receives 'paid' messages that must not confirm it: one not signed with
    the site's Stripe secret, one signed too long ago (a replay), one from Stripe's live account to this test site,
    and one for the wrong amount (that one is flagged for the owner). Then Jordan really pays; Stripe sends that
    message twice, and the second changes nothing."""
    jordan = story.rider()
    jordan.reserve()
    jordan.on_stripe()
    b = story.booking()
    session = story.stripe.session_for(b)
    paid = session.as_stripe(status="complete", payment_status="paid")
    assert story.stripe.send("checkout.session.completed", paid, secret="whsec_not_the_sites") == \
        "http 403: forbidden"
    assert story.stripe.send("checkout.session.completed", paid, sign_at=-600) == "http 403: forbidden"
    assert story.stripe.send("checkout.session.completed", paid, livemode=True) == "ignored_mode_mismatch"
    assert story.booking()["status"] == "payment_pending"
    assert story.stripe.send("checkout.session.completed", {**paid, "amount_total": 100}) == "mismatch_flagged"
    b = story.booking()
    assert b["status"] == "payment_pending" and b["review_flag"] == "payment_mismatch"
    owner = story.owner()
    attention = owner.section("Needs Your Attention")
    assert b["ref"] in attention, attention
    owner.win.snap("payment-mismatch-flag", full=True)
    jordan.pay()
    assert story.booking()["status"] == "confirmed"
    assert story.stripe.replay() == "duplicate"
    story.tick()
    story.mail.expect(("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL))
    assert story.stage.one("SELECT count(*) AS n FROM payments WHERE booking_id = %s AND status = 'paid'",
                           b["id"])["n"] == 1


# ---------------------------------------------------------------------------------------------- links
def test_broken_and_altered_links(story):
    """A trip link with one character changed, a made-up trip link and a page that doesn't exist each show a plain
    'not found' page with the way home; none of them shows anyone's trip."""
    jordan = story.rider()
    jordan.reserve()
    jordan.on_stripe()
    jordan.pay()
    real = story.stage.trip_url(story.booking())
    token = real.rsplit("/", 1)[1]
    altered = real[:-len(token)] + token[:-1] + ("A" if token[-1] != "A" else "B")
    for url, words in ((altered, "This Trip Link Isn't Valid."), (story.stage.base + "/trip/made-up", "This Trip Link Isn't Valid."),
                       (story.stage.base + "/no-such-page", "Page Not Found.")):
        with jordan.win.expecting(404):
            jordan.open(url)
        shown = jordan.text("main")
        assert words.rstrip(".") in shown and JORDAN.name not in shown and "CL-" not in shown, shown
        assert jordan.page.locator("a[href='/']").count(), "the not-found page offers the way home"
    jordan.win.snap("trip-link-not-valid")
    with jordan.win.expecting(404):
        r = jordan.page.request.get(altered + "/calendar.ics")
    assert r.status == 404 and "BEGIN:VCALENDAR" not in r.text()
    assert r.headers.get("content-type", "").startswith("text/html") and "This Trip Link Isn" in r.text(), \
        "'Add to calendar' from an altered link shows the same page as the altered trip link"


# ---------------------------------------------------------------------------------------------- the card
def test_the_card_asks_for_what_is_missing(story):
    """Jordan presses Reserve before choosing anything: the card asks for the pickup, then the destination, then a
    time, one at a time, and puts the cursor where the answer goes. Picking a time shows the price. Change Details
    brings the journey back as chosen, and Reserve prices it again without picking the time again. The card's
    close button closes it and leaves Jordan on the page, its address as it was."""
    jordan = story.rider()
    p = jordan.page
    jordan.open_card("/")
    reserve, says = p.locator("#quote-form button[type=submit]"), p.locator("#q-err")
    reserve.click()
    expect(says).to_have_text("Choose where we collect you.")
    expect(p.locator("#q-from-addr")).to_be_focused()
    jordan.address("from", HOME)
    reserve.click()
    expect(says).to_have_text("Choose your destination.")
    expect(p.locator("#q-to-addr")).to_be_focused()
    assert "2026-11-25T06:30" in jordan.plan(origin=HOME, destination="jfk", date="2026-11-25")
    reserve.click()
    expect(says).to_have_text("Choose a pickup time.")
    expect(p.locator("#q-slot-grid .slot").first).to_be_focused()
    price = jordan.pick("2026-11-25T06:30")
    expect(says).to_be_hidden()
    assert price == shown(FARE), price

    p.click("#r-edit")
    expect(p.locator("#quote-result")).to_be_hidden()
    expect(p.locator("#q-from-addr")).to_be_focused()
    assert (p.input_value("#q-from-addr"), p.input_value("#q-to-addr")) == (HOME, "JFK International"), \
        "the journey is kept"
    reserve.click()
    expect(p.locator("#quote-result")).to_be_visible()
    expect(p.locator("#r-price")).to_have_text(price)

    p.click("#reserve-sheet [data-close]")
    expect(p.locator("#reserve-sheet")).to_be_hidden()
    expect(p).to_have_url(story.stage.base + "/")
    assert not story.stage.all("SELECT 1 FROM bookings"), "asking for a price reserves nothing"


def test_mistakes_on_the_card(story):
    """The card doesn't move on with fields missing or a phone number too short, and points at what is wrong; the
    last step won't reserve until the terms are accepted. The Review step reads back the trip as entered."""
    jordan = story.rider()
    jordan.choose()
    p = jordan.page
    p.click("#r-book")
    expect(p.locator("#book")).to_have_attribute("open", "")
    p.click("#book-next")
    assert jordan.booking_error() == "Please complete the highlighted fields."
    assert p.locator("#book-form .bad").count() >= 3
    jordan.win.snap("details-missing")
    f = p.locator("#book-form")
    f.locator("[name=name]").fill(JORDAN.name)
    f.locator("[name=email]").fill(JORDAN.email)
    f.locator("[name=phone]").fill("555 0147")
    p.click("#book-next")
    assert jordan.booking_error() == "Please enter a mobile number with 10 to 15 digits."
    assert f.locator("[name=phone]").get_attribute("class") and "bad" in f.locator("[name=phone]").get_attribute("class")
    f.locator("[name=phone]").fill(JORDAN.phone)
    p.click("#book-next")
    expect(p.locator("#book-h")).to_have_text("Your Cabin")
    p.click("#book-skip")
    expect(p.locator("#book-h")).to_have_text("Review")
    p.click("#book-next")
    assert jordan.booking_error() == "Please accept the terms to continue."
    review = jordan.text("#book-review")
    jordan.win.snap("review-step", full=True)
    assert HOME in review and JORDAN.name in review
    cabin = re.search(r"Cabin\s*\n?\s*(.+)", review)
    assert cabin and cabin.group(1).strip() == "Quiet · Comfortable", \
        f"skipped, the cabin is read back as the Cabin step names its defaults: {review}"
    assert not story.stage.all("SELECT 1 FROM bookings"), "nothing is reserved before Reserve & Pay"


def test_a_detail_the_server_refuses(story):
    """Something the page let through and the server refuses: the card goes back to that step, marks the box and says
    how to correct it. A browser that fills the box people never see only costs the rider a second press."""
    jordan = story.rider()
    _to_review(jordan)
    p, f = jordan.page, jordan.page.locator("#book-form")
    p.evaluate("() => { document.querySelector('#book-form [name=phone]').value = '12015550147201555'; }")
    with jordan.win.expecting(422):
        jordan.send()
        expect(p.locator("#book-h")).to_have_text("Your Details")
    assert jordan.booking_error() == "Please enter a mobile number with 10 to 15 digits."
    assert "bad" in (f.locator("[name=phone]").get_attribute("class") or "")
    expect(f.locator("[name=phone]")).to_be_focused()
    f.locator("[name=phone]").fill(JORDAN.phone)
    p.click("#book-next")
    p.click("#book-skip")
    p.evaluate("() => { document.querySelector('#book-form [name=website]').value = 'Jordan'; }")
    with jordan.win.expecting(422):
        jordan.send()
        assert "Please press the button again" in jordan.booking_error()
    assert p.locator("#book-form [name=website]").input_value() == ""
    assert not story.stage.all("SELECT 1 FROM bookings"), "nothing is reserved by a refused form"


def test_bots_filling_the_hidden_field(story):
    """The booking card and the 'Arrange This Journey' form carry a field people never see. A bot that fills it in
    is turned away: no reservation, no request, no email."""
    jordan = story.rider()
    _to_review(jordan)
    jordan.page.evaluate("() => { document.querySelector('#book-form [name=website]').value = 'http://spam.example'; }")
    with jordan.win.expecting(422):
        jordan.send()
        jordan.booking_error()
    assert not story.stage.all("SELECT 1 FROM bookings")
    r = story.stage.http.post("/api/inquiries", json={"email": "bot@spam.example", "message": "hello",
                                                      "website": "http://spam.example"})
    assert r.status_code == 422
    assert not story.stage.all("SELECT 1 FROM inquiries")
    story.tick()
    story.mail.expect()


# ---------------------------------------------------------------------------------------------- the owner's page
def test_owner_presses_a_button_on_an_old_page(story):
    """The owner's page shows Jordan's request. Before the owner acts, Jordan cancels it from the trip page. The
    owner, still looking at the old page, presses Approve: nothing is approved, nobody is charged, and the owner is
    told what happened."""
    owner = story.owner()
    owner.instant()                                         # requests wait for the owner
    jordan = story.rider()
    jordan.reserve()
    done = jordan.done()
    b = story.booking()
    owner.home()
    assert b["ref"] in owner.section("New Requests")
    jordan.open(done["trip_url"] + "#cancel")
    jordan.cancel()
    assert story.booking()["status"] == "cancelled"
    form = owner.page.locator(f"form[action='/admin/bookings/{b['id']}/approve']")
    with owner.page.expect_navigation():
        form.locator("button[type=submit]").click()
    owner.win.snap("old-page-approve", full=True)
    assert story.booking()["status"] == "cancelled" and not story.stripe.sessions
    assert owner.page.url.split("?")[0].endswith("/admin"), "back on the owner's page"
    assert owner.notice() == f"{b['ref']} was cancelled by the rider, so nothing was changed — your page was out of date."
    story.tick()
    assert not story.mail.of("payment_link")
