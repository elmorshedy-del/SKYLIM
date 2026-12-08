"""The day of the trip: the owner's buttons from setting off to the end of the ride, the rider's email at each
step, the live map fed by the car's tracker, sharing the car's location, and what can't be done mid-trip.

Jordan's trip: Bergen County to JFK, Wed Nov 25 2026 at 6:30 AM ET, paid. The chauffeur is Ahmed, the car the
2021 Cadillac Escalade.
"""
from __future__ import annotations

import data
from e2e.stage import JORDAN, SAM

HACKENSACK = (40.8859, -74.0435)
ON_THE_WAY = (40.8700, -74.0300)
VAN_WYCK = (40.6650, -73.8030)


def _paid_trip(story, rider=None, **journey):
    jordan = rider or story.rider()
    jordan.reserve(**journey)
    jordan.on_stripe()
    jordan.pay()
    story.tick()
    b = story.booking()
    assert b["status"] == "confirmed"
    return jordan, b


def _token(story, b) -> str:
    return story.stage.trip_url(b).rsplit("/trip/", 1)[1]


def test_trip_day_from_setting_off_to_drop_off(story):
    """The owner sets the car's plate and colour, then presses each button in turn on the morning. Jordan's trip
    page names the chauffeur and the car; Jordan is emailed 'on the way' with the car to look for, follows the car on
    the map as the tracker reports it, is emailed 'outside' on arrival, and the trip ends Completed."""
    jordan, b = _paid_trip(story)
    owner = story.owner()
    assert owner.fleet(plate="clx 2026", color="Black") == "Vehicle and chauffeur details saved."
    story.stage.at("2026-11-25T05:40")
    jordan.open(story.stage.trip_url(b))
    jordan.sees("Your chauffeur", "Ahmed", "Black 2021 Cadillac Escalade", "CLX 2026")
    assert not jordan.page.locator("#map").count(), "no map before the chauffeur sets off"

    assert owner.advance(b, "I’m setting off — En route") == f"{b['ref']}: en route."
    story.tick()
    on_way = story.mail.one("en_route")
    on_way.says("Ahmed has set off for your Wed Nov 25, 2026 at 6:30 AM ET pickup.",
                "Look for: Black 2021 Cadillac Escalade, plate CLX 2026.")
    jordan.open(on_way.link("/trip/"))
    assert jordan.status() == "Chauffeur on the Way"
    assert jordan.wait_for_map("Waiting for location")
    jordan.sees("Need to cancel? Your chauffeur is already on the way, so please call")
    assert not jordan.page.locator("#cancel-box").count()
    assert story.stage.report_position(*ON_THE_WAY) == {"ok": True, "outcome": "stored"}
    jordan.refresh_map()
    assert jordan.wait_for_map("Live")
    jordan.win.snap("live-map", full=True)
    story.clock.advance(minutes=3)                           # no report for three minutes: a tunnel, say
    jordan.refresh_map()
    assert jordan.wait_for_map("Last known position")
    jordan.sees("No new location for a little while")
    jordan.win.snap("map-last-known")

    story.stage.report_position(*HACKENSACK, speed_knots=0)
    assert owner.advance(b, "I’ve arrived") == f"{b['ref']}: arrived."
    story.tick()
    story.mail.one("arrived").says("Ahmed has arrived at 12 Prospect Ave, Hackensack NJ.",
                                   "Look for: Black 2021 Cadillac Escalade, plate CLX 2026.",
                                   f"Your price includes {data.POLICY['wait_included_min']} minutes of waiting.")
    jordan.wait_for_status("Chauffeur Has Arrived")
    assert owner.advance(b, "Rider is on board") == f"{b['ref']}: in vehicle."
    jordan.wait_for_status("On Your Journey")
    story.clock.advance(minutes=40)
    story.stage.report_position(*VAN_WYCK, speed_knots=30)
    jordan.refresh_map()
    assert jordan.wait_for_map("Live")
    assert owner.advance(b, "Trip completed") == f"{b['ref']}: completed."
    jordan.wait_for_status("Completed")
    assert not jordan.page.locator("#map").count()
    assert not story.stage.all("SELECT 1 FROM positions WHERE booking_id = %s", b["id"]), \
        "the car's positions are deleted when the trip ends"
    assert story.stage.events(story.booking()) == [
        (None, "requested"), ("requested", "payment_pending"), ("payment_pending", "confirmed"), ("confirmed", "en_route"),
        ("en_route", "arrived"), ("arrived", "in_vehicle"), ("in_vehicle", "completed")]
    story.tick()
    sent = [k for k, _ in story.mail.kinds()]
    assert sent[:4] == ["confirmed", "owner_confirmed", "en_route", "arrived"]
    assert sent[4:] == ["review_request"], sent
    thanks = story.mail.one("review_request")
    assert thanks.shown_subject == "How was your journey?", thanks.subject
    thanks.says(f"Thank you for travelling with us — trip {b['ref']}, Wed Nov 25, 2026 at 6:30 AM ET.",
                "If anything fell short, simply reply to this email. It comes straight to us.")


def test_rider_cannot_cancel_once_the_chauffeur_sets_off(story):
    """Once the chauffeur is on the way the trip page offers a phone call instead of the Cancel button, and the site
    refuses a cancellation sent anyway."""
    jordan, b = _paid_trip(story)
    owner = story.owner()
    story.stage.at("2026-11-25T05:40")
    owner.advance(b, "I’m setting off — En route")
    r = story.stage.http.post(f"/api/trips/{_token(story, b)}/cancel", json={})
    assert r.status_code == 409 and "already on the way" in r.text, r.text
    assert story.booking()["status"] == "en_route"
    jordan.open(story.stage.trip_url(b))
    call = jordan.page.locator("#cancel a[href^='tel:']")
    assert call.get_attribute("href") == "tel:+18624258150"


def test_owner_undoes_setting_off(story):
    """The owner presses 'En route' by mistake and undoes it under More. The trip is Confirmed again, any location
    taken is discarded, and Jordan can cancel again. The 'on the way' email had already gone, so Jordan gets a
    correction. A second mistaken press, undone before its email goes, sends nothing at all; setting off for real
    — within the same minute — tells Jordan again."""
    jordan, b = _paid_trip(story)
    owner = story.owner()
    stage = story.stage
    stage.at("2026-11-24T20:00")
    owner.advance(b, "I’m setting off — En route")
    stage.report_position(*ON_THE_WAY)
    story.tick()
    story.mail.one("en_route").says("has set off")
    assert owner.undo_en_route(b) == f"{b['ref']}: confirmed."
    assert story.booking()["status"] == "confirmed"
    assert not stage.all("SELECT 1 FROM positions WHERE booking_id = %s", b["id"])
    assert stage.report_position(*ON_THE_WAY)["outcome"] == "no_active_trip", "not kept off-trip"
    jordan.open(stage.trip_url(b))
    assert jordan.status() == "Confirmed"
    assert jordan.page.locator("#cancel-box").count()
    story.tick()
    fix = story.mail.one("en_route_undone")
    assert fix.shown_subject == f"Correction: your chauffeur hasn't set off yet — {b['ref']}", fix.subject
    fix.says("That was a mistake", "your chauffeur hasn't set off yet", "Your trip is confirmed as before",
             "we will email you again when your chauffeur is on the way")
    assert fix.link("/trip/") == stage.trip_url(b)

    stage.at("2026-11-24T21:00")                      # pressed by mistake again, undone before the email went
    owner.advance(b, "I’m setting off — En route")
    assert owner.undo_en_route(b) == f"{b['ref']}: confirmed."
    story.tick()
    assert len(story.mail.of("en_route")) == 1 and len(story.mail.of("en_route_undone")) == 1, \
        f"nothing new went: {story.mail.kinds()}"
    owner.advance(b, "I’m setting off — En route")     # now for real, in the same minute
    story.tick()
    assert len(story.mail.of("en_route")) == 2, f"Jordan is told the chauffeur is on the way: {story.mail.kinds()}"
    assert story.booking()["status"] == "en_route"


def test_a_rider_who_never_comes_out(story):
    """The chauffeur arrives before 6:30 and waits past the included waiting time; Jordan never comes out. By
    Jordan's terms nothing is refunded this late, and the owner's form says so. The owner cancels with No refund
    and the reason. The car's positions are deleted at once; Jordan's trip page and email give the reason; Stripe
    refunds nothing; and no thank-you email follows a ride that never happened."""
    jordan, b = _paid_trip(story)
    stage = story.stage
    stage.at("2026-11-25T05:40")
    owner = story.owner()
    assert owner.advance(b, "I’m setting off — En route") == f"{b['ref']}: en route."
    stage.at("2026-11-25T06:25")
    stage.report_position(*HACKENSACK, speed_knots=0)
    assert owner.advance(b, "I’ve arrived") == f"{b['ref']}: arrived."
    stage.at("2026-11-25T07:00")                     # 6:30 plus the 15 minutes included, and 15 more
    choices = owner.cancel_choices(b)
    assert choices[1].startswith("By their terms (0%") and choices[2] == "No refund", choices
    reason = "Our chauffeur waited at your pickup and couldn't reach you"
    assert owner.cancel(b, refund="none", reason=reason) == f"{b['ref']} cancelled."
    assert stage.events(story.booking())[-2:] == [("en_route", "arrived"), ("arrived", "cancelled")]
    assert not stage.all("SELECT 1 FROM positions WHERE booking_id = %s", b["id"]), \
        "the car's positions go with the trip"
    story.tick()
    assert story.stripe.refunds == []
    story.mail.one("cancelled").says(f"We're sorry — we've had to cancel your trip: {reason}",
                                     "No refund is due for this cancellation.")
    jordan.open(stage.trip_url(b))
    assert jordan.status() == "Cancelled"
    jordan.sees(f"We're sorry — we've had to cancel this trip: {reason}")
    assert not jordan.page.locator("#map").count()
    stage.wait(minutes=180)
    assert not story.mail.of("review_request"), "no thank-you for a ride that never happened"


def test_share_the_cars_location(story):
    """Jordan shares the car's location with Sam, who is meeting the car. Sam's link shows the car on a map and
    the trip's progress but no names, phone or addresses. When Jordan stops sharing, Sam's link says it has ended."""
    jordan, b = _paid_trip(story)
    jordan.open(story.stage.trip_url(b))
    link = jordan.share()
    assert link.startswith(story.stage.base + "/s/")
    jordan.win.snap("share-link")
    sam = story.rider(SAM)
    sam.open(link)
    assert sam.wait_for_map("Confirmed")
    shown = sam.text("body")
    for private in (JORDAN.name, JORDAN.phone, JORDAN.email, b["ref"], "Hackensack", "JFK Terminal 4"):
        assert private not in shown, f"the shared page shows {private!r}"
    owner = story.owner()
    story.stage.at("2026-11-25T05:40")
    owner.advance(b, "I’m setting off — En route")
    story.stage.report_position(*ON_THE_WAY)
    sam.refresh_map()
    assert sam.wait_for_map("Live")
    assert sam.page.inner_text("#share-status") == "Chauffeur on the Way"
    sam.win.snap("shared-map", full=True)
    jordan.open(story.stage.trip_url(b))
    jordan.stop_sharing()
    with sam.win.expecting(404):
        sam.refresh_map()
        assert sam.wait_for_map("This shared link has ended.")


def test_share_link_when_the_browser_refuses_to_copy(story):
    """Some browsers refuse to let a page copy to the clipboard. The share link is still shown for Jordan to copy
    by hand, and nothing else breaks."""
    jordan, b = _paid_trip(story)
    jordan.win.ctx.clear_permissions()
    jordan.open(story.stage.trip_url(b))
    link = jordan.share()
    assert link.startswith(story.stage.base + "/s/")
    jordan.page.wait_for_timeout(200)
    assert "copied" not in jordan.text("#share-out")
    assert not jordan.win.take_problems(r"Clipboard"), "the page left the browser's refusal to copy uncaught"


def test_one_trip_at_a_time(story):
    """Sam's trip is later the same day. While Jordan's trip is under way the owner can't set off for Sam's (the
    tracker would follow the wrong trip); once Jordan's is completed, Sam's can start."""
    jordan, jb = _paid_trip(story)
    sam, sb = _paid_trip(story, story.rider(SAM), origin="manhattan", destination="lga",
                         local="2026-11-25T15:00", dropoff="LaGuardia Terminal B")
    owner = story.owner()
    story.stage.at("2026-11-25T05:40")
    owner.advance(jb, "I’m setting off — En route")
    assert owner.advance(sb, "I’m setting off — En route") == f"Finish trip {jb['ref']} before starting another."
    assert story.booking(sb["ref"])["status"] == "confirmed"
    for label in ("I’ve arrived", "Rider is on board", "Trip completed"):
        owner.advance(jb, label)
    story.stage.at("2026-11-25T14:10")
    assert owner.advance(sb, "I’m setting off — En route") == f"{sb['ref']}: en route."


def test_tracker_reports_outside_a_trip_are_not_kept(story):
    """The car's tracker reports all day, but a position is kept only while a trip is under way: before the
    chauffeur sets off and after the trip ends, reports are discarded."""
    jordan, b = _paid_trip(story)
    assert story.stage.report_position(*HACKENSACK)["outcome"] == "no_active_trip"
    owner = story.owner()
    story.stage.at("2026-11-25T05:40")
    owner.advance(b, "I’m setting off — En route")
    assert story.stage.report_position(*ON_THE_WAY)["outcome"] == "stored"
    for label in ("I’ve arrived", "Rider is on board", "Trip completed"):
        owner.advance(b, label)
    assert story.stage.report_position(*VAN_WYCK)["outcome"] == "no_active_trip"
    assert not story.stage.all("SELECT 1 FROM positions")
