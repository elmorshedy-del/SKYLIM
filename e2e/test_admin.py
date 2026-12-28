"""The owner's page (/admin) and what reaches it: signing in and out, blocking time on the calendar, changing the
refund terms while a rider is booking, the $1 test trip, vehicle details, the wording of the site's emails, email
the site could not send, a journey the site arranges personally, and the Google Ads conversions download.

Unless a story says otherwise, Jordan's trip is Bergen County to JFK, Wed Nov 25 2026 at 6:30 AM ET, at fares.FARE,
and the stories start on Fri Nov 20 at 10:00 AM ET.
"""
from __future__ import annotations

import csv
import io

from playwright.sync_api import expect

from e2e.actors import Rider
from e2e.fares import FARE, money, part
from e2e.stage import JORDAN, OWNER_EMAIL, SAM, Person

USUAL_TERMS = "Cancel up to 24 hours before pickup for a full refund. Later cancellations are not refunded."
TWO_STEP_TERMS = ("Cancel up to 48 hours before pickup for a full refund, or up to 24 hours before for a 50% refund. "
                  "Later cancellations are not refunded.")
POSTMARK_DOWN = (500, '{"ErrorCode":500,"Message":"Internal Server Error"}')
INACTIVE = (422, '{"ErrorCode":406,"Message":"You tried to send to recipient(s) that have been marked as inactive."}')
OWNER = Person("Owner (test trip)", OWNER_EMAIL, "")


def _paid_trip(story, rider=None, **journey):
    jordan = rider or story.rider()
    jordan.reserve(**journey)
    jordan.on_stripe()
    jordan.pay()
    return jordan, story.booking()


# ---------------------------------------------------------------------------------------------- signing in
def test_owner_signs_in_and_out(story):
    """The owner's page asks for the password first. A wrong one is refused in plain words; the right one opens the
    page. Signing out ends it: the page asks for the password again."""
    owner = story.owner(signed_in=False)
    owner.win.go("/admin")
    assert owner.page.url.endswith("/admin/login"), "the owner's page is never shown without the password"
    owner.win.snap("sign-in")
    assert "That password didn't work." in owner.wrong_password("not the password")
    owner.sign_in()
    owner.win.snap("owner-page", full=True)
    owner.sign_out()
    assert owner.page.url.endswith("/admin/login")
    owner.win.go("/admin")
    assert owner.page.url.endswith("/admin/login"), "signed out means signed out"


def test_too_many_wrong_passwords(story):
    """After five wrong passwords in a minute the sign-in stops checking passwords for a minute, even the right
    one, so a password can't be guessed by trying many."""
    owner = story.owner(signed_in=False)
    for _ in range(5):
        assert "That password didn't work." in owner.wrong_password("guess")
    owner.win.go("/admin/login")
    owner.page.fill("#pw", owner.password)
    with owner.win.expecting(429), owner.page.expect_navigation():
        owner.page.click("button[type=submit]")
    assert owner.notice() == "Too many tries in a minute. Please wait a minute, then try again."
    expect(owner.page.locator("#pw")).to_be_visible()                  # still the sign-in page
    owner.win.snap("sign-in-too-many")


# ---------------------------------------------------------------------------------------------- the calendar
def test_owner_blocks_time_and_removes_it(story):
    """The owner blocks Wednesday morning for a service appointment: riders aren't offered 6:30 that day. A block
    that ends before it starts is refused. Removing the block offers the time again. A block over a trip that is
    already reserved is refused, with what to do."""
    owner = story.owner()
    assert owner.block("2026-11-25T05:00", "2026-11-25T09:00", "Service appointment") == \
        "Time blocked. Clients won't be offered it."
    assert "Service appointment" in owner.page.inner_text("section.card:has(form[action='/admin/blocks'])")
    owner.win.snap("time-blocked")
    jordan = story.rider()
    jordan.open_card()
    times = jordan.plan(origin="bergen", destination="jfk", date="2026-11-25")
    assert "2026-11-25T06:30" not in times and "2026-11-25T12:00" in times, times
    assert owner.block("2026-11-25T10:00", "2026-11-25T09:00") == "The block must end after it starts."
    assert owner.remove_block() == "Block removed."
    jordan.open_card()
    assert "2026-11-25T06:30" in jordan.plan(origin="bergen", destination="jfk", date="2026-11-25")
    _paid_trip(story, jordan)
    assert owner.block("2026-11-25T06:00", "2026-11-25T07:00") == \
        "That time overlaps a reservation — move or cancel the trip first."


# ---------------------------------------------------------------------------------------------- refund terms
def test_terms_change_while_a_rider_is_booking(story):
    """Jordan reaches the last step of the card under the usual terms. Before Jordan presses Reserve & Pay, the owner
    saves new terms (a full refund until 48 hours before, half until 24). The site doesn't take the reservation
    under terms Jordan hasn't seen: the card says the terms just changed and shows the new ones; Jordan reserves
    again and Stripe, the receipt and the trip page all state the new terms."""
    jordan = story.rider()
    jordan.choose()
    jordan.details(dropoff="JFK Terminal 4")
    jordan.cabin()
    jordan.review()
    assert jordan.text("#book-terms-note") == USUAL_TERMS
    owner = story.owner()
    saved = owner.policy([(48, 100), (24, 50)])
    assert saved.startswith("Saved. Reservations made from now on get these terms (version ") and \
        saved.endswith("). Existing reservations keep theirs."), saved
    owner.win.snap("terms-saved", full=True)
    with jordan.win.expecting(409):
        jordan.send()
        assert jordan.booking_error() == ("Our cancellation terms have just been updated. Please read them below, "
                                          "then reserve again.")
    jordan.sees(TWO_STEP_TERMS, selector="#book-terms-note")
    jordan.win.snap("terms-just-changed")
    jordan.review()
    jordan.send()
    assert "Free cancellation up to 48 hours before pickup" in jordan.on_stripe()["terms"]
    jordan.pay()
    story.tick()
    story.mail.one("confirmed").says_text(f"by Mon Nov 23, 2026 at 6:30 AM ET: full refund ({money(FARE)})",
                                          f"by Tue Nov 24, 2026 at 6:30 AM ET: 50% refund ({money(part(FARE, 50))})")
    jordan.open(story.stage.trip_url(story.booking()) + "#cancel")
    jordan.sees(TWO_STEP_TERMS)


def test_owner_terms_editor_mistakes(story):
    """The terms editor explains a half-filled row, and saving the terms already in force changes nothing."""
    owner = story.owner()
    owner.win.go("/admin/policy")
    f = owner.page.locator("form[action='/admin/policy']")
    f.locator("[name=hours_0]").fill("48")
    f.locator("[name=percent_0]").fill("")
    with owner.win.expecting(422), owner.page.expect_navigation():
        f.locator("button[value=preview]").click()
    assert owner.notice() == "Fill in both the hours and the refund on each row you use, or clear the row."
    owner.win.snap("terms-half-filled")
    assert owner.policy([(24, 100)]).startswith("Saved.")      # approving the built-in terms as they are
    assert owner.policy([(24, 100)]) == "No change: these terms are already in force."
    assert story.stage.one("SELECT count(*) AS n FROM cancellation_policies")["n"] == 1


# ---------------------------------------------------------------------------------------------- the emails' wording
OWN_BODY = ("Hello {first_name},\n\nThank you for asking us to drive you. We will look at the day and reply within "
            "the hour; no payment has been taken.\n\n{summary}\n\nYour trip page: {trip_url}\n\n{signature}\n")


def _requests(story, rider, **journey) -> dict:
    """The rider sends a request (instant booking is paused) and the emails go. Returns the booking."""
    rider.choose(**journey)
    rider.details(dropoff="JFK Terminal 4")
    rider.cabin()
    assert rider.review() == "Send request"
    rider.send()
    rider.done()
    story.tick()
    return story.booking()


def test_owner_words_an_email_their_own_way(story):
    """From the dashboard the owner opens Emails and picks Request Received: a new subject and a warmer message,
    the trip at a glance and the trip page link kept. A misspelt placeholder ({frist_name}) is explained, with what
    was typed kept to correct. Preview writes the email for a sample trip, plain and designed, and saves nothing.
    Saved, Jordan's request is answered in the owner's words — the trip page link a button in the designed copy.
    Back to the original wording, Sam's request the next morning gets the email as it shipped."""
    owner = story.owner()
    assert owner.instant() == "Instant booking paused — new reservations come to you for approval."
    owner.open_email("Request Received")
    page = owner.page.inner_text("main")
    assert "When a rider asks for a trip that needs your approval." in page and "The original wording." in page
    assert "{trip_url}" in page and "{summary}" in page
    with owner.win.expecting(422):
        said = owner.word_email(subject="Thank you, {first_name} — request {ref}",
                                body=OWN_BODY.replace("Hello {first_name}", "Hello {frist_name}"), press="save")
    assert said == ("{frist_name} isn’t a placeholder this email can use. The ones it can use are listed under the "
                    "message.")
    assert "Hello {frist_name}" in owner.page.input_value("form.email-form [name=body]"), "what was typed is kept"
    owner.word_email(body=OWN_BODY)
    shown = owner.email_preview()
    assert shown["subject"] == "Thank you, Jordan — request CL-7KQ2MX" and shown["to"] == "To jordan@example.com"
    assert shown["text"].startswith("Hello Jordan,\n\nThank you for asking us to drive you.")
    assert "Reference: CL-7KQ2MX" in shown["text"] and "/trip/" in shown["text"]
    assert "Thank you for asking us to drive you." in shown["designed"] and shown["buttons"] == ["Open your trip page"]
    owner.win.snap("email-preview", full=True)
    assert story.stage.one("SELECT count(*) AS n FROM email_templates")["n"] == 0, "a preview saves nothing"
    assert owner.word_email(press="save") == "Saved. The next “Request Received” email uses this wording."
    listed = owner.email_list()
    assert listed["Request Received"].startswith("Your wording") and listed["Request Declined"] == "Original"
    assert len(listed) == 27
    b = _requests(story, story.rider())
    story.mail.expect(("request_received", JORDAN.email), ("owner_new_request", OWNER_EMAIL))
    mine = story.mail.one("request_received")
    assert mine.shown_subject == f"Thank you, Jordan — request {b['ref']}"
    mine.says("Thank you for asking us to drive you. We will look at the day and reply within the hour;")
    mine.row("Reference", b["ref"])
    mine.shows("Open your trip page")
    owner.open_email("Request Received")
    assert owner.email_back_to_original() == "Back to the original wording. The next “Request Received” email uses it."
    assert owner.email_list()["Request Received"] == "Original"
    story.stage.at("2026-11-21T09:00")
    b2 = _requests(story, story.rider(SAM), date="2026-11-24", local="2026-11-24T06:30")
    story.mail.expect(("request_received", JORDAN.email), ("owner_new_request", OWNER_EMAIL),
                      ("request_received", SAM.email), ("owner_new_request", OWNER_EMAIL))
    assert story.mail.one("request_received", SAM.email).shown_subject == f"We received your request — {b2['ref']}"


# ---------------------------------------------------------------------------------------------- the test trip
def test_owner_test_trip(story):
    """The owner presses 'Start a $1.00 test trip': Stripe's page asks for $1.00 and says it is a test; paying
    confirms the trip and sends the owner the receipt. It sits on a hidden calendar (Jordan can still reserve that
    time), is not counted as revenue, and cancelling it from the owner's page refunds the $1.00."""
    owner = story.owner()
    owner.test_trip()
    as_payer = Rider(owner.win, OWNER)
    stripe_page = as_payer.on_stripe()
    assert stripe_page["amount"] == "$1.00" and stripe_page["email"] == OWNER_EMAIL
    assert "owner's payment check" in owner.page.inner_text("body")
    owner.win.snap("test-trip-on-stripe")
    as_payer.pay()
    b = story.booking()
    assert b["is_test"] and b["amount_cents"] == 100 and b["status"] == "confirmed"
    assert "Confirmed" in as_payer.status()
    story.tick()
    story.mail.expect(("confirmed", OWNER_EMAIL))           # the receipt only: no 'new trip' alert for a test
    pickup = story.stage.one("SELECT to_char(pickup_at AT TIME ZONE 'America/New_York', 'YYYY-MM-DD\"T\"HH24:MI') "
                             "AS t FROM bookings WHERE id = %s", b["id"])["t"]
    jordan = story.rider()
    jordan.open_card()
    assert pickup in jordan.plan(origin="manhattan", destination="jfk", date=pickup[:10]), \
        "a test trip never takes a rider's time"
    assert "Test trip" in owner.card(b)
    owner.win.snap("test-trip-on-owner-page", full=True)
    stats = owner.page.inner_text("section.card:has(a[href$='google-ads-conversions.csv'])")
    assert "$0.00" in stats, f"a test trip is not revenue:\n{stats}"
    assert owner.cancel(b, refund="full") == f"{b['ref']} cancelled. $1.00 refund sent to Stripe."
    assert [r["amount"] for r in story.stripe.refunds] == [100]
    story.tick()
    story.mail.one("cancelled", OWNER_EMAIL).says("A refund of $1.00")
    assert not story.mail.of("refunded"), "one email per cancellation"


# ---------------------------------------------------------------------------------------------- the vehicle
def test_owner_saves_vehicle_details(story):
    """The plate is saved in capitals; a chauffeur photo address that isn't https is refused in plain words."""
    owner = story.owner()
    assert owner.fleet(plate="clx 2026", color="Black") == "Vehicle and chauffeur details saved."
    assert story.stage.one("SELECT plate, color FROM vehicles WHERE active") == {"plate": "CLX 2026", "color": "Black"}
    assert owner._press("form[action='/admin/fleet']", fill={"photo_url": "http://example.com/me.jpg"}) == \
        "Photo URL must start with https://"
    assert story.stage.one("SELECT photo_url FROM drivers WHERE active")["photo_url"] is None


# ---------------------------------------------------------------------------------------------- email trouble
def test_email_service_hiccup_is_retried(story):
    """Postmark fails once (a server error) as Jordan's receipt goes out. The site keeps it and tries again a
    minute later; the receipt arrives then. Nothing is lost and nothing is sent twice."""
    story.mail.fail_next.append((*POSTMARK_DOWN, JORDAN.email))
    _paid_trip(story)
    story.tick()
    assert [k for k, _ in story.mail.kinds()] == ["owner_confirmed"]
    assert story.mail.refused == [(500, JORDAN.email, story.mail.refused[0][2])]
    story.wait(minutes=1)
    story.mail.expect(("owner_confirmed", OWNER_EMAIL), ("confirmed", JORDAN.email))
    story.wait(minutes=5)
    assert len(story.mail.of("confirmed")) == 1


def test_email_refused_goes_to_the_owner_to_send_by_hand(story):
    """Postmark refuses Jordan's receipt outright (the address was marked inactive). The site doesn't retry a
    refusal: the email appears on the owner's page under 'Emails to Send by Hand', with what Postmark said. The
    owner sends it from their own inbox and presses 'I sent this'; it leaves the list."""
    story.mail.fail_next.append((*INACTIVE, JORDAN.email))
    _, b = _paid_trip(story)
    story.tick()
    owner = story.owner()
    by_hand = owner.section("Emails to Send by Hand")         # its labels are set in capitals
    assert f"confirmed → {JORDAN.email}" in by_hand.casefold() and b["ref"] in by_hand and "postmark 422" in by_hand, by_hand
    owner.win.snap("emails-to-send-by-hand", full=True)
    assert owner.sent_by_hand() == "Marked as sent."
    assert owner.section("Emails to Send by Hand") == ""


def test_email_service_down_for_half_an_hour(story):
    """Postmark is down as Jordan's receipt goes out. The site tries again after 1 minute, 5 minutes and 30 minutes,
    so the receipt arrives once the service is back, about half an hour later, and only once."""
    for _ in range(3):
        story.mail.fail_next.append((*POSTMARK_DOWN, JORDAN.email))
    _paid_trip(story)
    story.tick()                                           # first try: refused
    story.wait(minutes=1)                                  # second: refused
    story.wait(minutes=5)                                  # third: refused
    assert len(story.mail.refused) == 3 and not story.mail.of("confirmed", JORDAN.email)
    story.wait(minutes=29)
    assert not story.mail.of("confirmed", JORDAN.email), "tried again before the 30 minutes were up"
    story.wait(minutes=1)                                  # fourth, 36 minutes in: the service is back
    story.mail.expect(("owner_confirmed", OWNER_EMAIL), ("confirmed", JORDAN.email))
    story.wait(hours=8)
    assert len(story.mail.of("confirmed")) == 1


def test_email_service_down_all_day_goes_to_the_owner(story):
    """Postmark stays down all day. The site tries Jordan's receipt six times over about eight and a half hours
    (after 1, 5 and 30 minutes, then 2 and 6 hours), then stops and lists it on the owner's page under 'Emails to
    Send by Hand', saying why; the owner sends it and presses 'I sent this'."""
    for _ in range(6):
        story.mail.fail_next.append((*POSTMARK_DOWN, JORDAN.email))
    _, b = _paid_trip(story)
    story.tick()
    for minutes in (1, 5, 30, 120, 360):
        story.wait(minutes=minutes)
    row = story.stage.one("SELECT status, attempts FROM outbox WHERE kind = 'confirmed' AND to_email = %s",
                          JORDAN.email)
    assert (row["status"], row["attempts"], len(story.mail.refused)) == ("failed", 6, 6), row
    owner = story.owner()
    by_hand = owner.section("Emails to Send by Hand")
    assert f"confirmed → {JORDAN.email}" in by_hand.casefold() and b["ref"] in by_hand, by_hand
    assert "Not sent after 6 tries over 8 hours — postmark 500" in by_hand, by_hand
    assert owner.sent_by_hand() == "Marked as sent."
    assert owner.section("Emails to Send by Hand") == ""
    story.wait(hours=8)
    assert len(story.mail.refused) == 6, "tried again after giving up"


# ---------------------------------------------------------------------------------------------- arranged journeys
def test_a_journey_we_arrange_personally(story):
    """A trip no licence switched on covers is one the site doesn't take online: here Bergen County to Newark Airport
    while no New Jersey licence is switched on (both ends are in New Jersey; the story switches it off, whatever
    data.OPERATIONS says). The card says it is arranged by request and asks for the details. The 'Arrange This
    Journey' form sends them to the owner, who gets an email to answer and sees the request under 'Custom Requests'
    until it is handled."""
    with story.stage.licences(nj_intrastate=False):
        jordan = story.rider()
        jordan.open_card()
        assert jordan.plan(origin="bergen", destination="ewr", date="2026-11-25") == []
        assert jordan.slots_message() == ("We arrange journeys on this route by request. Send the details and we will "
                                          "confirm availability and price personally.")
        jordan.win.snap("arranged-by-request")
        p = jordan.page
        go = p.locator("#quote-form button[type=submit]")      # no times to pick: the card's button sends the details
        assert go.inner_text() == "Arrange this journey"
        go.click()
        f = p.locator("#arrange")
        expect(f).to_be_visible()
        expect(p.locator("#booking")).to_be_hidden()
        details = f.locator("[name=message]")
        assert details.input_value() == ("Bergen County → Newark Liberty International (EWR)\n"
                                         "Wed, Nov 25, pickup time: \nGuests: 2, large bags: 2, carry-ons: 0"), \
            details.input_value()
        jordan.win.snap("arrange-prefilled")
        f.locator("#arrange-back").click()                     # back to the card, and in again
        expect(p.locator("#booking")).to_be_visible()
        assert go.inner_text() == "Arrange this journey"
        p.select_option("#q-to", "manhattan")                  # a trip taken online: times, and the button reserves
        expect(p.locator("#q-slot-grid .slot").first).to_be_visible()
        assert go.inner_text() == "Reserve"
        p.select_option("#q-to", "ewr")
        expect(go).to_have_text("Arrange this journey")
        go.click()
        expect(f).to_be_visible()
        # As on the reservation card (actors.Rider.details): the form puts the cursor in Email a moment after it opens.
        # A person can't type sooner; a test can, and its typing would land wherever the cursor jumped to.
        expect(f.locator("[name=email]")).to_be_focused()
        details.fill("")
        f.locator("button[type=submit]").click()
        assert jordan.text("#arrange .form-out") == "Please add your email and a few details."
        f.locator("[name=topic]").select_option("A long-distance journey")
        f.locator("[name=name]").fill(JORDAN.name)
        f.locator("[name=email]").fill(JORDAN.email)
        f.locator("[name=phone]").fill(JORDAN.phone)
        details.fill("Bergen County to Newark Airport, Wed Nov 25 at 6:30 AM, two guests.")
        with p.expect_response(lambda r: r.url.endswith("/api/inquiries")):
            f.locator("button[type=submit]").click()
        # The page writes its thanks once it has read the answer, a moment after the answer arrives: wait for the words.
        expect(f.locator(".form-out")).to_have_text("Thank you. We will be in touch personally.")
        jordan.win.snap("arrange-sent")
        story.tick()
        note = story.mail.one("inquiry", OWNER_EMAIL)
        assert note.shown_subject == f"New custom quote from {JORDAN.email}"
        note.says(JORDAN.name, JORDAN.email, JORDAN.phone, "A long-distance journey", "Bergen County to Newark Airport")
        assert note.reply_to == JORDAN.email, "the email says 'Reply directly to the rider': pressing Reply does that"
        owner = story.owner()
        requests = owner.section("Custom Requests")
        assert JORDAN.name in requests and JORDAN.email in requests and "Newark Airport" in requests, requests
        owner.win.snap("custom-requests", full=True)
        assert owner.inquiry_handled() == "Inquiry marked handled."
        assert owner.section("Custom Requests") == ""


# ---------------------------------------------------------------------------------------------- Google Ads
def test_google_ads_conversions_download(story):
    """Jordan arrives from a Google Ads click and pays; Sam comes straight to the site and pays. The owner's
    'Download Google Ads conversions (CSV)' lists Jordan's payment only, in the format Google's upload expects:
    the click ID, 'Paid reservation', the New York time paid, the amount paid, USD."""
    _, b = _paid_trip(story, path="/?gclid=EAIaIQobChMI-e2e-click&utm_source=google")
    assert b["amount_cents"] == FARE
    sam = story.rider(SAM)
    _paid_trip(story, sam, local="2026-11-25T14:00")
    story.tick()
    owner = story.owner()
    owner.home()
    with owner.page.expect_download() as download:
        owner.page.click("a[href$='google-ads-conversions.csv']")
    with open(download.value.path(), encoding="utf-8") as fh:
        text = fh.read()
    lines = text.splitlines()
    assert lines[0] == "Parameters:TimeZone=America/New_York"
    rows = list(csv.reader(io.StringIO("\n".join(lines[1:]))))
    assert rows == [["Google Click ID", "Conversion Name", "Conversion Time", "Conversion Value", "Conversion Currency"],
                    ["EAIaIQobChMI-e2e-click", "Paid reservation", "2026-11-20 10:00:00", f"{FARE / 100:.2f}",
                     "USD"]], text
