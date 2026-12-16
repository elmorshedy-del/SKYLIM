"""Cancelling: by the rider from the trip page and by the owner from /admin. Every refund the terms allow, a
deadline passing while the page is open, a refund Stripe refuses, and a payment made after the hold was cancelled.

Jordan's trip in every story: Bergen County to JFK, Wed Nov 25 2026 at 6:30 AM ET, at fares.FARE, booked Fri Nov 20
under the usual terms (a full refund until 24 hours before pickup, nothing after) unless the story sets others first.
"""
from __future__ import annotations

import stripe

from e2e.fares import FARE, money, part
from e2e.stage import JORDAN, OWNER_EMAIL, SAM, cents

USUAL_TERMS = "Cancel up to 24 hours before pickup for a full refund. Later cancellations are not refunded."
HALF = part(FARE, 50)                    # what the two-step terms give back between 48 and 24 hours before pickup


def _paid_trip(story, rider=None):
    """Jordan reserves and pays. Returns (rider, booking)."""
    jordan = rider or story.rider()
    jordan.reserve()
    jordan.on_stripe()
    jordan.pay()
    story.tick()
    b = story.booking()
    assert b["status"] == "confirmed"
    return jordan, b


def _payment(story, b) -> tuple[str, int]:
    pay = story.stage.one("SELECT status, refunded_cents FROM payments WHERE booking_id = %s", b["id"])
    return pay["status"], pay["refunded_cents"]


def _two_step_terms(story):
    """The owner's terms before Jordan books: a full refund until 48 hours before, half until 24 hours before."""
    owner = story.owner()
    assert owner.policy([(48, 100), (24, 50)]).startswith("Saved. Reservations made from now on get these terms")
    return owner


def test_rider_cancels_for_a_full_refund(story):
    """Two days before pickup Jordan cancels from the trip page. Before pressing anything the page says what comes
    back and until when; the question asked names the amount; Stripe refunds exactly that. Jordan gets the
    cancellation and then the refund email, the owner is told, and the time is offered to others again."""
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-23T09:00")
    jordan.open(story.stage.trip_url(b) + "#cancel")       # where the receipt's "Cancel this trip" link goes
    jordan.sees(f"Cancel now and {money(FARE)}, your full fare, goes straight back to your original payment method.",
                f"By Tue, Nov 24, 6:30 AM ET Full refund · {money(FARE)}", "After that No refund", USUAL_TERMS)
    jordan.win.snap("cancel-box-full-refund", full=True)
    question, answer = jordan.cancel()
    assert question == (f"Cancel this trip? {money(FARE)} will be refunded to your original payment method. "
                        "This cannot be undone.")
    assert answer == f"Cancelled. {money(FARE)} is on its way back to you, and a confirmation is in your inbox."
    jordan.wait_for_status("Cancelled")
    assert [r["amount"] for r in story.stripe.refunds] == [FARE]
    story.tick()                                            # Stripe's refund message arrives
    story.mail.expect(("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL), ("cancelled", JORDAN.email),
                      ("owner_cancelled", OWNER_EMAIL), ("refunded", JORDAN.email))
    story.mail.one("cancelled").says(f"A refund of {money(FARE)} (your full fare) is on its way to your original "
                                     "payment method.")
    story.mail.one("owner_cancelled").says(f"Refund sent automatically: {money(FARE)} (100% of what they paid, per "
                                           "the terms booked).", "The time is free again on your calendar.")
    story.mail.one("refunded").says(f"A refund of {money(FARE)} has been issued", b["ref"])
    assert _payment(story, b) == ("refunded", FARE)
    assert b["ref"] not in story.owner().section("Upcoming Trips")
    assert cents(story.rider(SAM).choose()) == b["amount_cents"], "the time is offered again"


def test_rider_cancels_too_late_for_a_refund(story):
    """Inside the last 24 hours the trip page says cancelling isn't refunded, and so does the question. Nothing is
    refunded and both emails say why."""
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-24T18:00")
    jordan.open(story.stage.trip_url(b) + "#cancel")
    jordan.sees("Cancelling now isn't refunded under the terms you booked with.")
    question, answer = jordan.cancel()
    assert question == "Cancel this trip? Under the terms you booked with, no refund is due. This cannot be undone."
    assert answer == "Cancelled. A confirmation is in your inbox."
    jordan.wait_for_status("Cancelled")
    story.tick()
    assert story.stripe.refunds == []
    story.mail.one("cancelled").says("Under the cancellation terms you booked with, no refund is due this close to "
                                     "pickup.", USUAL_TERMS)
    story.mail.one("owner_cancelled").says("No refund was due under the terms booked.")
    assert not story.mail.of("refunded")
    assert _payment(story, b) == ("paid", 0)


def test_refund_deadline_passes_while_the_page_is_open(story):
    """Jordan opens the cancel box ten minutes before the free-cancellation deadline and presses Cancel just after
    it. Nothing is cancelled on terms Jordan wasn't shown: the page says the refund changed and refreshes to show the
    new one. Cancelling again, knowing that, works."""
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-24T06:20")
    jordan.open(story.stage.trip_url(b) + "#cancel")
    jordan.sees(f"Cancel now and {money(FARE)}, your full fare")
    story.stage.at("2026-11-24T06:31")                      # the page is not reloaded
    with jordan.win.expecting(409):
        question, answer = jordan.cancel()
        with jordan.page.expect_navigation(timeout=10_000):
            pass                                            # the page refreshes itself to show the new refund
    assert question == (f"Cancel this trip? {money(FARE)} will be refunded to your original payment method. "
                        "This cannot be undone.")
    assert answer == ("The refund for cancelling has changed because a deadline has just passed. "
                      "Please check the new amount.")
    assert story.booking()["status"] == "confirmed" and story.stripe.refunds == []
    jordan.sees("Cancelling now isn't refunded under the terms you booked with.")
    jordan.win.snap("refund-changed", full=True)
    question, answer = jordan.cancel()
    assert question == "Cancel this trip? Under the terms you booked with, no refund is due. This cannot be undone."
    assert answer == "Cancelled. A confirmation is in your inbox."
    story.tick()
    story.mail.one("cancelled").says("no refund is due this close to pickup")


def test_rider_cancels_for_part_of_the_fare(story):
    """The owner's terms give half back between 48 and 24 hours before pickup. Stripe's page, the receipt and the
    trip page all state those terms; Jordan cancels in the half-refund window and gets exactly half back."""
    _two_step_terms(story)
    jordan = story.rider()
    jordan.reserve()
    assert "Free cancellation up to 48 hours before pickup" in jordan.on_stripe()["terms"]
    jordan.pay()
    story.tick()
    b = story.booking()
    story.mail.one("confirmed").says_text(f"by Mon Nov 23, 2026 at 6:30 AM ET: full refund ({money(FARE)})",
                                          f"by Tue Nov 24, 2026 at 6:30 AM ET: 50% refund ({money(HALF)})",
                                          "after that: no refund")
    story.stage.at("2026-11-23T09:00")
    jordan.open(story.stage.trip_url(b) + "#cancel")
    jordan.sees(f"Cancel now and {money(HALF)} (50% of your fare) goes straight back to your original payment method.",
                f"By Tue, Nov 24, 6:30 AM ET 50% refund · {money(HALF)}")
    jordan.win.snap("cancel-box-half-refund", full=True)
    question, answer = jordan.cancel()
    assert question.startswith(f"Cancel this trip? {money(HALF)} will be refunded")
    assert answer == f"Cancelled. {money(HALF)} is on its way back to you, and a confirmation is in your inbox."
    story.tick()
    assert [r["amount"] for r in story.stripe.refunds] == [HALF]
    story.mail.one("cancelled").says(f"A refund of {money(HALF)} (50% of your fare) is on its way")
    story.mail.one("owner_cancelled").says(f"Refund sent automatically: {money(HALF)} (50% of what they paid, per "
                                           "the terms booked).")
    story.mail.one("refunded").says(f"A refund of {money(HALF)} has been issued")
    assert _payment(story, b) == ("partially_refunded", HALF)


def test_owner_cancels_with_a_full_refund(story):
    """The owner cancels a paid trip from /admin, typing the reason in the box marked 'shown to rider', and refunds
    in full (the form's first choice). Stripe refunds the fare; Jordan gets the cancellation, giving the owner's reason,
    then the refund email, and the trip page gives the reason too."""
    jordan, b = _paid_trip(story)
    owner = story.owner()
    assert owner.cancel_choices(b) == [f"Refund in full ({money(FARE)})", f"By their terms (100% · {money(FARE)})",
                                       "No refund"]
    assert owner.cancel(b, refund="full", reason="The car is in for repairs") == \
        f"{b['ref']} cancelled. {money(FARE)} refund sent to Stripe."
    story.tick()
    story.mail.expect(("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL), ("cancelled", JORDAN.email),
                      ("refunded", JORDAN.email))
    told = story.mail.one("cancelled")
    told.says("We're sorry — we've had to cancel your trip: The car is in for repairs",
              f"A refund of {money(FARE)} (your full fare) is on its way")
    assert _payment(story, b) == ("refunded", FARE)
    jordan.open(story.stage.trip_url(b))
    assert jordan.status() == "Cancelled"
    jordan.sees("We're sorry — we've had to cancel this trip: The car is in for repairs")
    assert not jordan.page.locator("#cancel-box").count()


def test_owner_cancels_by_the_riders_terms(story):
    """Under the two-step terms, the owner cancels in the half-refund window and chooses 'By their terms': the form
    shows the amount before the owner presses, and Stripe refunds exactly that."""
    owner = _two_step_terms(story)
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-23T09:00")
    assert f"By their terms (50% · {money(HALF)})" in owner.cancel_choices(b)
    assert owner.signed_in_again == 1, "three days on, the owner signs in again"
    assert owner.cancel(b, refund="policy") == f"{b['ref']} cancelled. {money(HALF)} refund sent to Stripe."
    story.tick()
    assert [r["amount"] for r in story.stripe.refunds] == [HALF]
    story.mail.one("cancelled").says(f"A refund of {money(HALF)} (50% of your fare) is on its way")
    assert not story.mail.of("owner_cancelled"), "the owner did it, so the owner isn't emailed about it"


def test_owner_cancels_without_a_refund(story):
    """The owner cancels and chooses No refund. Nothing goes back; Jordan's email says no refund is due."""
    jordan, b = _paid_trip(story)
    owner = story.owner()
    assert owner.cancel(b, refund="none") == f"{b['ref']} cancelled."
    story.tick()
    assert story.stripe.refunds == []
    story.mail.one("cancelled").says("No refund is due for this cancellation. Reply to this email with any questions.")
    assert not story.mail.of("refunded")


def test_refund_fails_at_stripe(story):
    """Stripe can't be reached when Jordan cancels. The trip is still cancelled and the money owed isn't lost track
    of: the booking goes to the owner's 'Needs Your Attention' list as a failed refund. The owner refunds it in
    Stripe's dashboard; Stripe's message reaches the site, Jordan gets the refund email, the owner clears the flag."""
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-23T09:00")
    story.stripe.fail_next_refund = stripe.APIConnectionError("Could not connect to Stripe.")
    jordan.open(story.stage.trip_url(b) + "#cancel")
    question, answer = jordan.cancel()
    assert answer == "Cancelled. Your refund is being arranged, and we will email you."
    jordan.wait_for_status("Cancelled")
    b = story.booking()
    assert b["status"] == "cancelled" and b["review_flag"] == "refund_failed"
    owner = story.owner()
    attention = owner.section("Needs Your Attention")
    assert b["ref"] in attention and "refund failed" in attention
    owner.win.snap("refund-failed-flag", full=True)
    story.tick()
    told = story.mail.one("cancelled")                      # the email says what the trip page said
    told.says(f"Your refund of {money(FARE)} (your full fare) is being arranged. We will email you as soon as it has "
              "been sent")
    assert "on its way" not in told.text
    owner_told = story.mail.one("owner_cancelled")
    owner_told.says(f"The automatic refund of {money(FARE)} (100% of what they paid, per the terms booked) FAILED. "
                    "Please send it from the Stripe dashboard")
    assert "sent automatically" not in owner_told.text
    session = story.stripe.session_for(b)                   # the owner refunds it in Stripe's dashboard
    story.stripe.refund(session.payment_intent, FARE, "refunded-by-hand-in-the-dashboard")
    story.tick()
    story.mail.one("refunded").says(f"A refund of {money(FARE)} has been issued")
    assert _payment(story, b) == ("refunded", FARE)
    assert owner.clear_flag(b) == "Flag cleared."
    assert b["ref"] not in owner.section("Needs Your Attention")


def test_paying_after_cancelling_an_unpaid_hold(story):
    """Jordan reserves, goes back from Stripe's page and cancels the hold on the trip page, but still has Stripe's
    page open in another tab, and presses Pay there. Cancelling closed Stripe's page, so the cancelled trip can't be
    paid for."""
    jordan = story.rider()
    jordan.reserve()
    session = jordan.on_stripe()["session"]
    stripe_tab = jordan.stripe_tab()                        # Stripe's page, still open in another tab
    jordan.back_from_stripe()
    question, answer = jordan.cancel()
    assert question == "Cancel this trip? Nothing has been charged. This cannot be undone."
    assert answer == "Cancelled. A confirmation is in your inbox."
    jordan.wait_for_status("Cancelled")
    assert story.stripe.closed_by_site == [session]
    assert jordan.press_pay(stripe_tab) == "This payment page has expired."
    story.tick()
    b = story.booking()
    assert b["status"] == "cancelled" and not b["review_flag"]
    assert story.stage.one("SELECT status FROM payments WHERE booking_id = %s", b["id"])["status"] == "expired"
    story.mail.expect(("cancelled", JORDAN.email), ("owner_cancelled", OWNER_EMAIL))
    story.mail.one("cancelled").says("Nothing was charged.")


