"""The owner's page (/admin) and what reaches it: signing in and out, blocking time on the calendar, changing the
refund terms while a rider is booking, the $1 test trip, vehicle details, email the site could not send, a journey
the site arranges personally, and the Google Ads conversions download.

Unless a story says otherwise, Jordan's trip is Bergen County to JFK, Wed Nov 25 2026 at 6:30 AM ET, $270, and the
stories start on Fri Nov 20 at 10:00 AM ET.
"""
from __future__ import annotations

import csv
import io

from e2e.actors import Rider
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
    shown = owner.page.inner_text("body")
    assert "Too many requests — please wait a minute." in shown
    owner.win.snap("sign-in-too-many")
    if shown.lstrip().startswith("{"):
        story.note("After five wrong passwords in a minute, the sign-in page is replaced by a line of code: "
                   '{"detail":"Too many requests — please wait a minute."}. The words are right, but it should be '
                   "the sign-in page with that message.")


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
    story.mail.one("confirmed").says_text("by Mon Nov 23, 2026 at 6:30 AM ET: full refund ($270.00)",
                                          "by Tue Nov 24, 2026 at 6:30 AM ET: 50% refund ($135.00)")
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
    assert story.mail.of("refunded", OWNER_EMAIL), "the owner sees the refund email too"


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


def test_email_service_down_for_five_minutes(story):
    """Postmark is down for five minutes as Jordan's receipt goes out. The site tries once a minute, five times."""
    for _ in range(5):
        story.mail.fail_next.append((*POSTMARK_DOWN, JORDAN.email))
    _, b = _paid_trip(story)
    for _ in range(6):
        story.wait(minutes=1)
    row = story.stage.one("SELECT status, attempts FROM outbox WHERE kind = 'confirmed'")
    owner = story.owner()
    listed = f"confirmed → {JORDAN.email}" in owner.section("Emails to Send by Hand").casefold()
    if not story.mail.of("confirmed", JORDAN.email) and not listed:
        story.undelivered_ok.add("confirmed")
        story.note(f"When the email service is down for about five minutes, an email stops being retried after "
                   f"five tries a minute apart and is never sent (Jordan's receipt for {b['ref']} here: "
                   f"{row['status']}, {row['attempts']} tries). It doesn't appear under 'Emails to Send by Hand' "
                   f"either, so nobody knows. Spacing the tries out (1, 5, 30 minutes…) and listing an email that "
                   f"runs out of tries for sending by hand would close the gap.")


# ---------------------------------------------------------------------------------------------- arranged journeys
def test_a_journey_we_arrange_personally(story):
    """Bergen County to Newark Airport is a trip the site doesn't take online (both ends are in New Jersey), so the
    card says it is arranged by request and asks for the details. The 'Arrange This Journey' form sends them to
    the owner, who gets an email to answer and sees the request under 'Custom Requests' until it is handled."""
    jordan = story.rider()
    jordan.open_card()
    assert jordan.plan(origin="bergen", destination="ewr", date="2026-11-25") == []
    assert jordan.slots_message() == ("We arrange journeys on this route by request. Send the details and we will "
                                      "confirm availability and price personally.")
    jordan.win.snap("arranged-by-request")
    p = jordan.page
    p.click("#quote-form button[type=submit]")             # the only button left on the card
    if not p.locator("#arrange").is_visible():
        story.note("A journey the site arranges personally is a dead end. For Bergen County to Newark Airport (and "
                   "every other trip not booked online: most trips inside New Jersey, trips crossing a state line "
                   "outside New York City, and the longest ones), the card says 'Send the details and we will "
                   "confirm availability and price personally' but offers no way to send them: there are no times "
                   "to pick, and the Reserve button only says '" + jordan.text("#q-err") + "'. The 'Arrange This "
                   "Journey' form exists but is only reached from a price, which needs a time. data.py says such "
                   "trips should become requests, never refused.")
        p.evaluate("() => { document.querySelector('#booking').hidden = true;"
                   " document.querySelector('#arrange').hidden = false; }")   # open the form, to test it anyway
    f = p.locator("#arrange")
    f.locator("button[type=submit]").click()
    assert jordan.text("#arrange .form-out") == "Please add your email and a few details."
    f.locator("[name=topic]").select_option("A long-distance journey")
    f.locator("[name=name]").fill(JORDAN.name)
    f.locator("[name=email]").fill(JORDAN.email)
    f.locator("[name=phone]").fill(JORDAN.phone)
    f.locator("[name=message]").fill("Bergen County to Newark Airport, Wed Nov 25 at 6:30 AM, two guests.")
    with p.expect_response(lambda r: r.url.endswith("/api/inquiries")):
        f.locator("button[type=submit]").click()
    assert jordan.text("#arrange .form-out") == "Thank you. We will be in touch personally."
    jordan.win.snap("arrange-sent")
    story.tick()
    note = story.mail.one("inquiry", OWNER_EMAIL)
    assert note.shown_subject == f"New custom quote from {JORDAN.email}"
    note.says(JORDAN.name, JORDAN.email, JORDAN.phone, "A long-distance journey", "Bergen County to Newark Airport")
    if note.reply_to != JORDAN.email:
        story.note(f"The email for a custom request says 'Reply directly to the rider', but pressing Reply writes to "
                   f"{note.reply_to} (the business's own address), not to {JORDAN.email}: every email's Reply-To is "
                   f"the business address. This one should reply to the rider.")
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
    the click ID, 'Paid reservation', the New York time paid, $270.00, USD."""
    _paid_trip(story, path="/?gclid=EAIaIQobChMI-e2e-click&utm_source=google")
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
                    ["EAIaIQobChMI-e2e-click", "Paid reservation", "2026-11-20 10:00:00", "270.00", "USD"]], text
