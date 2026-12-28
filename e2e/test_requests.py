"""Requests: when the owner pauses instant booking, a reservation waits for the owner's answer."""
from __future__ import annotations

import re

from app.services.notifications import money
from e2e.fares import FARE
from e2e.stage import JORDAN, OWNER_EMAIL, cents

NEW = FARE + 3000                     # the owner's new price: $30 more, for holiday traffic


def _request(story, rider=None, **journey):
    """The owner pauses instant booking; the rider sends a request. Returns (owner, rider, booking)."""
    owner = story.owner()
    assert owner.instant() == "Instant booking paused — new reservations come to you for approval."
    jordan = rider or story.rider()
    price = jordan.choose(**journey)
    assert jordan.page.inner_text("#r-book") == "Request this journey"
    jordan.details(dropoff="JFK Terminal 4")
    jordan.cabin()
    assert jordan.review() == "Send request"
    jordan.send()
    done = jordan.done()
    b = story.booking()
    assert done["heading"] == "Request Received"
    assert done["text"] == (f"Reference {b['ref']}. We are confirming the details and will email you shortly — "
                            "no payment has been taken. If you don’t see our email, please check your spam or junk "
                            "folder.")
    assert b["status"] == "requested" and not b["instant"] and cents(price) == b["amount_cents"]
    jordan.win.snap("request-sent")
    story.tick()
    story.mail.expect(("request_received", JORDAN.email), ("owner_new_request", OWNER_EMAIL))
    story.mail.one("request_received").says(b["ref"], "no payment has been taken")
    story.mail.one("owner_new_request").says(b["ref"], JORDAN.phone, "Review flag: —")
    jordan.open(done["trip_url"])
    assert jordan.status() == "Request Received"
    jordan.sees("We have your request.", "If you don't see our email, please check your spam or junk folder.")
    return owner, jordan, b


def test_request_approved_and_paid(story):
    """Jordan's request reaches the owner, who approves it. The payment link says how long the car is held;
    its link opens the trip page with Pay securely; Jordan pays and the trip is confirmed."""
    owner, jordan, b = _request(story)
    owner.win.snap("new-request", full=True)
    assert owner.approve(b) == f"{b['ref']} approved — payment link emailed."
    story.tick()
    link = story.mail.one("payment_link")
    link.says("held for you until Fri Nov 20, 2026 at 4:00 PM ET", money(b["amount_cents"]))
    jordan.open(link.link("/trip/"))
    assert jordan.status() == "Approved — Awaiting Payment"
    jordan.sees("Approved — pay to confirm")
    jordan.win.snap("approved-pay", full=True)
    jordan.pay_from_trip_page()
    assert cents(jordan.on_stripe()["amount"]) == b["amount_cents"]
    jordan.pay()
    story.tick()
    story.mail.expect(("request_received", JORDAN.email), ("owner_new_request", OWNER_EMAIL),
                      ("payment_link", JORDAN.email), ("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL))


def test_request_approved_at_a_new_price(story):
    """The owner approves at a different price and says why. The payment link, the trip page and Stripe all ask
    for the new price; the payment-link email and the trip page give the reason."""
    owner, jordan, b = _request(story)
    assert b["amount_cents"] == FARE
    assert owner.approve(b, amount=f"{NEW // 100}", reason="Holiday traffic") == \
        f"{b['ref']} approved — payment link emailed."
    story.tick()
    story.mail.one("payment_link").says(money(NEW), f"The price is now {money(NEW)}, changed from the {money(FARE)} "
                                                    "first quoted: Holiday traffic")
    jordan.open(story.stage.trip_url(b))
    assert jordan.row("All-in price") == money(NEW)
    jordan.sees("Price note: Holiday traffic")
    jordan.pay_from_trip_page()
    assert jordan.on_stripe()["amount"] == money(NEW)
    jordan.pay()
    story.tick()
    story.mail.one("confirmed").says(money(NEW))


def test_request_needs_a_reason_for_a_new_price(story):
    """Changing the price without a reason is refused, and nothing is sent."""
    owner, jordan, b = _request(story)
    assert owner.approve(b, amount=f"{NEW // 100}") == ("Give a reason when changing the quoted price — the rider "
                                                        "will see the new total.")
    assert story.booking()["status"] == "requested"
    story.tick()
    assert [k for k, _ in story.mail.kinds()] == ["request_received", "owner_new_request"]


def test_request_declined(story):
    """The owner declines, with a reason. Jordan is told why, and that nothing was charged."""
    owner, jordan, b = _request(story)
    assert owner.decline(b, "The car is booked for a wedding that day") == f"{b['ref']} declined — rider notified."
    story.tick()
    story.mail.one("declined").says("we can't take this trip: The car is booked for a wedding that day",
                                    "No payment was taken")
    jordan.open(story.stage.trip_url(b))
    assert jordan.status() == "Not Available"
    assert not jordan.page.locator("#cancel-box").count()


def test_request_cancelled_by_rider(story):
    """Jordan cancels the request before the owner answers. Nothing was charged; both are told."""
    owner, jordan, b = _request(story)
    question, answer = jordan.cancel()
    assert question == "Cancel this trip? Nothing has been charged. This cannot be undone."
    assert answer == "Cancelled. A confirmation is in your inbox."
    jordan.wait_for_status("Cancelled")
    story.tick()
    story.mail.one("cancelled").says("Nothing was charged.")
    story.mail.one("owner_cancelled").says("Nothing was charged.", "The time is free again on your calendar.")
    assert b["ref"] not in owner.section("New Requests")


def test_approved_request_never_paid(story):
    """The owner approves; Jordan opens the payment link, leaves the page open and never pays. Six hours later
    the hold lapses and Jordan is told. Pressing Pay securely on the page left open doesn't reach Stripe."""
    owner, jordan, b = _request(story)
    owner.approve(b)
    story.tick()
    jordan.open(story.mail.one("payment_link").link("/trip/"))
    story.wait(hours=5, minutes=59)
    assert story.booking()["status"] == "payment_pending"
    story.wait(minutes=2)
    assert story.booking()["status"] == "expired"
    story.mail.one("expired").says("No payment was taken")
    jordan.page.click("a[href$='/pay']")                    # the page left open still shows Pay securely
    jordan.page.wait_for_url(re.compile(r".*[?&]pay_error="))
    assert jordan.status() == "Hold Expired"
    shown = jordan.notice()
    assert "The time held for this trip ran out before it was paid, so it was released, and nothing was charged. " \
           "Request it again and we'll check the calendar." in " ".join(shown.split()), shown
    jordan.win.snap("pay-after-lapse", full=True)


def test_owner_releases_the_hold(story):
    """The owner approves and Jordan opens Stripe's page, then the owner releases the hold before Jordan pays.
    Releasing closes Stripe's page, so Jordan, still on it, can't pay for a trip no longer held; Jordan is told
    nothing was charged."""
    owner, jordan, b = _request(story)
    owner.approve(b)
    story.tick()
    jordan.open(story.stage.trip_url(b))
    jordan.pay_from_trip_page()
    session = jordan.on_stripe()["session"]
    assert owner.release_hold(b) == f"{b['ref']} cancelled."
    assert story.stripe.closed_by_site == [session]
    assert jordan.press_pay(jordan.page) == "This payment page has expired."
    story.tick()
    story.mail.one("cancelled").says("Nothing was charged.")
    assert not story.mail.of("owner_cancelled"), "the owner did it, so the owner isn't emailed about it"


def test_instant_booking_resumed(story):
    """After Resume, the card goes straight to payment again."""
    owner = story.owner()
    owner.instant()
    assert owner.instant() == "Instant booking is on."
    jordan = story.rider()
    jordan.choose()
    assert jordan.page.inner_text("#r-book") == "Reserve"
