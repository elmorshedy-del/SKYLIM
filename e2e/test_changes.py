"""Changing a ride after it is booked (docs/RIDE-CHANGES.md).

On the trip page a rider adds, removes or reorders stops, changes the drop-off, adds time to a ride by the hour or
changes where to meet at an airport, up to two hours before pickup. The card shows the new total before anything
changes: a change that costs more is paid through Stripe and made when Stripe confirms, a cheaper one gives the
difference back at once, and one nearby stop is on us. Closer to pickup the rider calls, and the owner proposes the
change from /admin for the rider to confirm on the trip page.

Jordan's trip unless a story says otherwise: Bergen County to JFK, Wed Nov 25 2026 at 6:30 AM ET, $290, paid on
Fri Nov 20.
"""
from __future__ import annotations

from playwright.sync_api import expect

from e2e.stage import JORDAN, OWNER_EMAIL

FORT_LEE = ("bergen", "1 Bridge Plaza, Fort Lee")          # on the way: the courtesy stop
FLUSHING = ("queens", "41-17 Main St, Flushing")            # out of the way: $40 more
MIDTOWN = ("manhattan", "350 Fifth Ave, New York")
PAID = [("confirmed", JORDAN.email), ("owner_confirmed", OWNER_EMAIL)]
CHANGED = [("ride_changed", JORDAN.email), ("owner_ride_changed", OWNER_EMAIL)]


def _paid_trip(story, **reserve):
    """Jordan reserves and pays. Returns (rider, booking)."""
    jordan = story.rider()
    jordan.reserve(**reserve)
    jordan.on_stripe()
    jordan.pay()
    story.tick()
    b = story.booking()
    assert b["status"] == "confirmed"
    return jordan, b


def _payments(story, b) -> list[tuple[int, int, bool]]:
    """Each payment taken for the trip: (amount, refunded, for a change?), the fare's first."""
    rows = story.stage.all("""SELECT amount_cents, refunded_cents, change_id FROM payments
                              WHERE booking_id = %s AND status IN ('paid', 'partially_refunded', 'refunded')
                              ORDER BY change_id IS NOT NULL, created_at""", b["id"])
    return [(r["amount_cents"], r["refunded_cents"], r["change_id"] is not None) for r in rows]


def test_rider_adds_a_nearby_stop_at_no_charge(story):
    """Three days before the flight Jordan adds a stop on the way, to pick up a friend in Fort Lee. Before anything
    changes the card says there is no charge: one nearby stop is on us. Confirming changes the ride at once; the
    trip page, both emails and the owner's page show the stop, and nothing is charged."""
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-22T10:00")
    jordan.open_change(story.stage.trip_url(b))
    jordan.sees("Add, remove or reorder stops, change the drop-off, up to 2 hours before pickup.",
                "To change the pickup time, please call")
    jordan.add_stop(*FORT_LEE)
    shown = jordan.see_new_total()
    assert shown == {"summary": "Adds a stop at 1 Bridge Plaza, Fort Lee (Bergen).", "current": "$290.00",
                     "new": "$290.00", "difference": "No charge", "button": "Confirm at no charge"}
    jordan.win.snap("change-card-nearby-stop", full=True)
    assert jordan.confirm_change() == "Done. Your ride is changed, and a confirmation is in your inbox."
    assert jordan.stop_rows() == ["1 Bridge Plaza, Fort Lee"]
    assert jordan.row("All-in price") == "$290.00"
    jordan.sees("Changes made", "Adds a stop at 1 Bridge Plaza, Fort Lee (Bergen).", "$290.00 → $290.00")
    jordan.open_change(story.stage.trip_url(b))
    assert jordan.stops() == [FORT_LEE]
    jordan.sees("This stop is on us")
    assert story.stripe.sessions and len(story.stripe.sessions) == 1, "nothing more was charged"
    story.tick()
    story.mail.expect(*PAID, *CHANGED)
    story.mail.one("ride_changed").says("Your ride has been changed as asked. Adds a stop at 1 Bridge Plaza, Fort Lee "
                                        "(Bergen).", "This stop is on us: the fare stays $290.00.")
    story.mail.one("ride_changed").row("Stop", "1 Bridge Plaza, Fort Lee")
    story.mail.one("owner_ride_changed").row("Stop", "1 Bridge Plaza, Fort Lee")
    story.mail.one("owner_ride_changed").says("Fare: $290.00 → $290.00. Courtesy stop, no charge.",
                                              "Your calendar now holds this trip until about")
    card = story.owner().card(b)
    assert "1 Bridge Plaza, Fort Lee" in card and "Ride changes (1)" in card
    assert _payments(story, b) == [(29000, 0, False)]


def test_rider_adds_a_stop_out_of_the_way_and_pays_the_difference(story):
    """Jordan adds a stop in Flushing instead: out of the way, so the card shows $40 more before anything changes.
    Stripe's page asks for the $40 alone. Back on the trip page, while Stripe's message is still on its way, the page
    says so and follows by itself once it arrives. Both emails name the stop and the $40. Cancelling later refunds
    everything paid, the fare and the $40, under the terms booked."""
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-22T10:00")
    jordan.open_change(story.stage.trip_url(b))
    jordan.add_stop(*FLUSHING)
    shown = jordan.see_new_total()
    assert shown == {"summary": "Adds a stop at 41-17 Main St, Flushing (Queens).", "current": "$290.00",
                     "new": "$330.00", "difference": "+$40.00", "button": "Confirm and pay $40.00"}
    assert jordan.confirm_change() == "Stripe"
    stripe = jordan.on_stripe()
    assert stripe["amount"] == "$40.00" and stripe["email"] == JORDAN.email
    assert stripe["terms"] == ("Your ride changes the moment this payment clears. If it can't be made any more by "
                               "then, this payment comes straight back to you.")
    session = story.stripe.sessions[stripe["session"]]
    assert session.params["metadata"]["change_id"] and "Change to trip" in \
        session.params["line_items"][0]["price_data"]["product_data"]["name"]
    story.stripe.hold_webhooks = True                       # Stripe's message takes a moment
    jordan.pay_for_change()
    assert jordan.notice().startswith("Thank you. Stripe is confirming your payment — your ride updates here by itself")
    jordan.sees("Your change is waiting for payment.")
    assert story.booking()["fare_cents"] == 29000, "nothing changes before Stripe confirms"
    story.stripe.hold_webhooks = False
    story.tick()                                            # Stripe's message arrives; the page follows by itself
    jordan.wait_for_change_to_show()
    assert jordan.stop_rows() == ["41-17 Main St, Flushing"]
    assert jordan.row("All-in price") == "$330.00"
    jordan.sees("Changes made", "$290.00 → $330.00")
    b = story.booking()
    assert (b["fare_cents"], b["amount_cents"], b["revision"]) == (33000, 33000, 1)
    assert _payments(story, b) == [(29000, 0, False), (4000, 0, True)]
    story.tick()
    story.mail.expect(*PAID, *CHANGED)
    story.mail.one("ride_changed").says("The fare is now $330.00 (was $290.00). You paid the difference of $40.00.")
    story.mail.one("ride_changed").row("Stop", "41-17 Main St, Flushing")
    story.mail.one("ride_changed").row("Price", "$330.00 all-in")
    story.mail.one("owner_ride_changed").says("Fare: $290.00 → $330.00. Paid $40.00 more.")
    # two days before pickup Jordan cancels: everything paid comes back, the change's payment first
    story.stage.at("2026-11-23T09:00")
    jordan.open(story.stage.trip_url(b) + "#cancel")
    jordan.sees("Cancel now and $330.00, your full fare, goes straight back to your original payment method.")
    question, answer = jordan.cancel()
    assert answer == "Cancelled. $330.00 is on its way back to you, and a confirmation is in your inbox."
    jordan.wait_for_status("Cancelled")
    assert sorted(r["amount"] for r in story.stripe.refunds) == [4000, 29000]
    story.tick()
    assert _payments(story, b) == [(29000, 29000, False), (4000, 4000, True)]
    story.mail.one("cancelled").says("A refund of $330.00 (your full fare) is on its way")
    assert sorted(m.text.split("A refund of ")[1].split(" ")[0] for m in story.mail.of("refunded")) == \
        ["$290.00", "$40.00"]


def test_rider_backs_out_of_paying_then_pays_from_the_trip_page(story):
    """On Stripe's page Jordan goes back instead of paying. The trip page says the ride hasn't changed and keeps the
    change waiting, with its button. Pressing it later opens the same payment page; paying makes the change."""
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-22T10:00")
    jordan.open_change(story.stage.trip_url(b))
    jordan.add_stop(*FLUSHING)
    jordan.see_new_total()
    assert jordan.confirm_change() == "Stripe"
    first = jordan.on_stripe()["session"]
    jordan.back_from_stripe_change()
    assert jordan.notice() == "Payment wasn't completed, so your ride hasn't changed."
    jordan.sees("Your change is waiting for payment. Adds a stop at 41-17 Main St, Flushing (Queens).",
                "Current total $290.00", "New total $330.00")
    assert jordan.stop_rows() == []
    jordan.win.snap("change-waiting-for-payment", full=True)
    story.stage.at("2026-11-22T10:10")
    jordan.open(story.stage.trip_url(b))
    assert jordan.confirm_waiting_change() == "Stripe"
    assert jordan.on_stripe()["session"] == first, "the same payment page, not a second one"
    jordan.pay_for_change()
    assert jordan.notice().startswith("Thank you. Your payment has gone through.")
    assert jordan.stop_rows() == ["41-17 Main St, Flushing"]
    assert jordan.row("All-in price") == "$330.00"
    story.tick()
    story.mail.expect(*PAID, *CHANGED)
    assert len(story.stripe.sessions) == 2


def test_rider_changes_the_drop_off_and_gets_the_difference_back(story):
    """Jordan's flight moves to LaGuardia. The new total is what that ride costs reserved today, $225: the card
    offers the change with $65 back. Jordan waits too long and the price lapses (it is held five minutes); looking
    again and confirming changes the ride at once, and Stripe refunds exactly $65 to the card that paid."""
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-22T10:00")
    jordan.open_change(story.stage.trip_url(b))
    jordan.change_dropoff(place="lga", address="LaGuardia Terminal B")
    shown = jordan.see_new_total()
    assert shown == {"summary": "Drop-off at LaGuardia Terminal B (LaGuardia).", "current": "$290.00",
                     "new": "$225.00", "difference": "−$65.00", "button": "Confirm change · $65.00 refund"}
    jordan.sees("This total is held for 5 minutes.")
    story.stage.at("2026-11-22T10:06")                     # the page is not reloaded
    with jordan.win.expecting(409):
        said = jordan.confirm_change()
    assert said == "That price has expired. Please look at the change again."
    assert story.booking()["fare_cents"] == 29000 and story.stripe.refunds == []
    shown = jordan.see_new_total()
    assert shown["button"] == "Confirm change · $65.00 refund"
    assert jordan.confirm_change() == ("Done. $65.00 is on its way back to you, and a confirmation is in your "
                                       "inbox.")
    assert jordan.row("To") == "LaGuardia Terminal B"
    assert jordan.row("All-in price") == "$225.00"
    assert [r["amount"] for r in story.stripe.refunds] == [6500]
    story.tick()                                            # Stripe's refund message arrives
    assert _payments(story, b) == [(29000, 6500, False)]
    story.mail.expect(*PAID, *CHANGED, ("refunded", JORDAN.email))
    story.mail.one("ride_changed").says("The fare is now $225.00 (was $290.00). The difference of $65.00 is on its way "
                                        "back to your original payment method")
    story.mail.one("ride_changed").row("To", "LaGuardia Terminal B")
    story.mail.one("owner_ride_changed").says("Refund of $65.00 sent automatically.")
    story.mail.one("refunded").says("A refund of $65.00 has been issued")
    assert story.booking()["review_flag"] is None, "a change's refund is not a refund outside a cancellation"


def test_rider_plans_stops_in_the_card_and_the_total_follows(story):
    """In the card Jordan tries stops before deciding. The order matters to the price: Flushing then Fort Lee goes
    back on itself ($185 more), Fort Lee then Flushing doesn't ($45 more). The arrows move a stop and are off where
    a stop can't move; three stops is the most the card takes; a stop left blank is pointed out, not priced; and
    after removing Flushing the one stop left is on us."""
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-22T10:00")
    jordan.open_change(story.stage.trip_url(b))
    jordan.add_stop(*FLUSHING)
    jordan.add_stop(*FORT_LEE)
    assert jordan.stops() == [FLUSHING, FORT_LEE]
    rows = jordan.page.locator("#stops [data-stop]")
    expect(rows.nth(0).locator("[data-up]")).to_be_disabled()
    expect(rows.nth(1).locator("[data-down]")).to_be_disabled()
    out_and_back = jordan.see_new_total()
    assert (out_and_back["new"], out_and_back["difference"]) == ("$475.00", "+$185.00")
    jordan.move_stop_later(1)                               # Flushing after Fort Lee
    assert jordan.stops() == [FORT_LEE, FLUSHING]
    expect(jordan.page.locator("#change-quote")).to_be_hidden()    # a changed wish needs a new total
    on_the_way = jordan.see_new_total()
    assert (on_the_way["new"], on_the_way["difference"]) == ("$335.00", "+$45.00")
    jordan.move_stop_earlier(2)                             # and back
    assert jordan.stops() == [FLUSHING, FORT_LEE]
    jordan.add_stop("manhattan", "350 5th Ave, New York")
    expect(jordan.page.locator("#add-stop")).to_be_hidden()     # three stops: the most the card takes
    jordan.win.snap("change-card-three-stops", full=True)
    jordan.remove_stop(3)
    expect(jordan.page.locator("#add-stop")).to_be_visible()
    jordan.page.click("#add-stop")                          # a stop added and left blank
    assert jordan.see_new_total() == {"message": "Choose the area and give the address of each stop, or remove it."}
    jordan.remove_stop(3)
    jordan.remove_stop(1)                                   # Flushing goes
    assert jordan.stops() == [FORT_LEE]
    assert jordan.see_new_total()["difference"] == "No charge"
    assert jordan.confirm_change() == "Done. Your ride is changed, and a confirmation is in your inbox."
    assert jordan.stop_rows() == ["1 Bridge Plaza, Fort Lee"]
    story.tick()
    story.mail.expect(*PAID, *CHANGED)


def test_rider_adds_time_to_a_ride_by_the_hour(story):
    """Jordan booked the car for three hours in Manhattan and wants half an hour more. Extra time is sold at the rate
    the ride was booked at ($135 an hour): $67.50. After paying, the trip page, both emails and the owner's calendar
    show three and a half hours."""
    jordan, b = _paid_trip(story, origin="manhattan", destination=None, hourly=3, local="2026-11-25T18:00", bags=0)
    assert b["fare_cents"] == 40500
    story.stage.at("2026-11-23T12:00")
    jordan.open_change(story.stage.trip_url(b))
    assert jordan.row("Booked") == "3 hours"
    options = jordan.page.locator("#change-box select[name=hours] option").all_inner_texts()
    assert options[0] == "3 hours (as booked)" and options[1] == "3.5 hours" and options[-1] == "12 hours"
    jordan.change_hours(3.5)
    shown = jordan.see_new_total()
    assert shown == {"summary": "Adds 30 minutes, to 3.5 hours in all.", "current": "$405.00", "new": "$472.50",
                     "difference": "+$67.50", "button": "Confirm and pay $67.50"}
    assert jordan.confirm_change() == "Stripe"
    assert jordan.on_stripe()["amount"] == "$67.50"
    jordan.pay_for_change()
    assert jordan.row("Booked") == "3.5 hours"
    assert jordan.row("All-in price") == "$472.50"
    end = story.stage.one("SELECT upper(during) AS e FROM reservations WHERE booking_id = %s AND released_at IS NULL",
                          b["id"])["e"]
    assert end == story.booking()["service_end"]
    story.tick()
    story.mail.expect(*PAID, *CHANGED)
    story.mail.one("confirmed").says_text("Booked:    3 hours\n")
    story.mail.one("ride_changed").says("You paid the difference of $67.50.")
    story.mail.one("ride_changed").row("Booked", "3.5 hours")
    story.mail.one("owner_ride_changed").says("Adds 30 minutes, to 3.5 hours in all.", "Paid $67.50 more.")


def test_meeting_point_at_an_airport_pickup(story):
    """Jordan books a pickup at JFK. The booking window asks where to meet — inside at baggage claim unless they'd
    rather be met at the curb — and, optionally, the terminal; parking is included either way. Jordan picks the curb
    at Terminal 4: the review, Stripe's receipt, the trip page and the owner's email say so. Later, on the trip
    page, Jordan first moves only the terminal, to Terminal 8, and sees there is no charge; then asks to be met
    inside instead, and the card prices that afresh: still no charge, and the owner's email names the lot to park
    in."""
    jordan = story.rider()
    jordan.choose(origin="jfk", destination="manhattan", local="2026-11-25T14:00")
    jordan.details(pickup="JFK Airport, arriving on JetBlue", dropoff="200 Park Ave, New York", flight="B6 516",
                   meeting="curbside", terminal="Terminal 4")
    jordan.back("Your Details")                             # going back keeps the choice
    jordan.sees("Meeting your chauffeur", "Parking at the airport is included in your price, either way.",
                selector="#book")
    assert jordan.chosen("pickup_style") == "curbside"
    assert jordan.page.locator("#book-form select[name=terminal]").input_value() == "Terminal 4"
    jordan.page.click("#book-next")
    jordan._moved_on_to("Your Cabin")
    jordan.cabin()
    jordan.sees("Meeting At the curb · Terminal 4", selector="#book")
    jordan.review()
    jordan.send()
    jordan.on_stripe()
    jordan.pay()
    b = story.booking()
    assert (b["pickup_style"], b["terminal"]) == ("curbside", "Terminal 4")
    assert jordan.row("Meeting") == "At the curb · Terminal 4"
    story.tick()
    story.mail.expect(*PAID)
    story.mail.one("confirmed").says("At the curb · Terminal 4")
    owner_mail = story.mail.one("owner_confirmed")
    owner_mail.row("Meeting", "At the curb · Terminal 4")
    assert "Park:" not in owner_mail.text, "met at the curb: no lot to park in"
    story.stage.at("2026-11-23T12:00")
    jordan.open_change(story.stage.trip_url(b))
    jordan.sees("or change where we meet you")
    jordan.change_meeting("curbside", "Terminal 8")
    assert jordan.see_new_total() == {"summary": "Meeting: At the curb · Terminal 8.", "current": "$275.00",
                                      "new": "$275.00", "difference": "No charge", "button": "Confirm at no charge"}
    jordan.change_meeting("meet")
    shown = jordan.see_new_total()
    assert shown == {"summary": "Meeting: Inside, at baggage claim · Terminal 8.", "current": "$275.00",
                     "new": "$275.00", "difference": "No charge", "button": "Confirm at no charge"}
    assert jordan.confirm_change() == "Done. Your ride is changed, and a confirmation is in your inbox."
    assert jordan.row("Meeting") == "Inside, at baggage claim · Terminal 8"
    story.tick()
    story.mail.expect(*PAID, *CHANGED)
    story.mail.one("ride_changed").says("There is no charge: the fare stays $275.00.")
    story.mail.one("ride_changed").row("Meeting", "Inside, at baggage claim · Terminal 8")
    story.mail.one("owner_ride_changed").says("Park:      Terminal 8 Red lot")


def test_changes_close_two_hours_before_pickup(story):
    """Switched off, the trip page offers no changes. Switched on, Jordan opens the card at 4:20 AM on the day and
    adds a stop, but presses See the new total at 4:31, inside the last two hours: the card says to call, and the
    page, opened again, says so in place of the card, with the number to call. Nothing changes."""
    jordan, b = _paid_trip(story)
    with story.stage.settings(RIDE_CHANGES_ENABLED="false"):
        jordan.open(story.stage.trip_url(b))
        assert jordan.page.locator("#change").count() == 0
    story.stage.at("2026-11-25T04:20")
    jordan.open_change(story.stage.trip_url(b))
    jordan.add_stop(*FLUSHING)
    story.stage.at("2026-11-25T04:31")                     # the page is not reloaded
    with jordan.win.expecting(409):
        shown = jordan.see_new_total()
    assert shown == {"message": "Changes online close 2 hours before pickup. Please call us and we'll arrange it."}
    jordan.open(story.stage.trip_url(b) + "#change")
    assert jordan.page.locator("#change-box").count() == 0
    jordan.sees("Changes online close 2 hours before pickup. Please call us and we'll arrange it.")
    expect(jordan.page.locator("#change a[href^='tel:']")).to_be_visible()
    jordan.win.snap("changes-closed", full=True)
    assert story.booking()["revision"] == 0
    story.tick()
    story.mail.expect(*PAID)


def test_a_change_paid_after_it_was_replaced_is_refunded(story):
    """Jordan opens Stripe's page for the Flushing stop in another tab and pays it while Stripe is slow to say so.
    Meanwhile, on the trip page, Jordan settles on the Fort Lee stop instead, which is made at once. When Stripe's
    message for the $40 arrives, that change can't be made any more: the $40 goes straight back, Jordan is told,
    and the ride stays as last changed."""
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-22T10:00")
    url = story.stage.trip_url(b)
    jordan.open_change(url)
    jordan.add_stop(*FLUSHING)
    jordan.see_new_total()
    assert jordan.confirm_change() == "Stripe"
    tab = jordan.stripe_tab()                               # Stripe's page stays open in another tab
    jordan.open_change(url)
    jordan.sees("Your change is waiting for payment.")
    story.stripe.hold_webhooks = True
    assert jordan.press_pay(tab) == "back on the trip page"
    jordan.add_stop(*FORT_LEE)                              # on the trip page, not reloaded
    assert jordan.see_new_total()["difference"] == "No charge"
    assert jordan.confirm_change() == "Done. Your ride is changed, and a confirmation is in your inbox."
    story.stripe.hold_webhooks = False
    story.tick()                                            # Stripe's message for the $40 arrives
    assert [r["amount"] for r in story.stripe.refunds] == [4000]
    story.tick()
    assert jordan.stop_rows() == ["1 Bridge Plaza, Fort Lee"]
    b = story.booking()
    assert (b["fare_cents"], b["revision"]) == (29000, 1)
    assert _payments(story, b) == [(29000, 0, False), (4000, 4000, True)]
    story.mail.expect(*PAID, *CHANGED, ("change_not_applied", JORDAN.email), ("refunded", JORDAN.email))
    story.mail.one("change_not_applied").says(
        "Your payment of $40.00 for a change to your ride reached us after the change could no longer be made (Adds "
        "a stop at 41-17 Main St, Flushing (Queens)), so we have refunded it in full.")
    story.mail.one("change_not_applied").row("Stop", "1 Bridge Plaza, Fort Lee")
    assert b["review_flag"] is None, "the money went back by itself: nothing for the owner to do"
    history = story.owner().card(b)
    assert "Ride changes" in history


def test_owner_proposes_a_change_the_rider_confirms(story):
    """At 5 AM on the day Jordan calls: could the car stop in Flushing? Online changes have closed, so the owner
    opens the trip in /admin and proposes the stop. It is priced the same way ($40) and emailed to Jordan, whose
    link opens the trip page at the change, waiting to be confirmed. Jordan pays on Stripe's page and the ride
    changes; the owner's page shows it."""
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-25T05:00")
    owner = story.owner()
    said = owner.propose_change(b, stops=[FLUSHING])
    assert said.startswith(f"{b['ref']}: change sent to the rider to confirm")
    assert "Adds a stop at 41-17 Main St, Flushing (Queens)." in said
    story.tick()
    story.mail.expect(*PAID, ("change_proposed", JORDAN.email))
    proposal = story.mail.one("change_proposed")
    proposal.says("As we discussed, here is the change to your ride for you to confirm: Adds a stop at 41-17 Main St, "
                  "Flushing (Queens).", "It costs $40.00 more (the fare becomes $330.00).",
                  "Nothing changes until you confirm it on your trip page")
    jordan.open(proposal.link("#change"))
    jordan.sees("A change for you to confirm. Adds a stop at 41-17 Main St, Flushing (Queens).", "New total $330.00",
                "Changes online close 2 hours before pickup.")
    jordan.win.snap("change-proposed-by-owner", full=True)
    assert jordan.confirm_waiting_change() == "Stripe"
    assert jordan.on_stripe()["amount"] == "$40.00"
    jordan.pay_for_change()
    assert jordan.stop_rows() == ["41-17 Main St, Flushing"]
    story.tick()
    story.mail.expect(*PAID, ("change_proposed", JORDAN.email), *CHANGED)
    story.mail.one("owner_ride_changed").says("Paid $40.00 more.")
    card = owner.card(b)
    assert "41-17 Main St, Flushing" in card and "Ride changes (1)" in card
    [change] = owner.ride_changes(b)
    assert "Adds a stop at 41-17 Main St, Flushing (Queens)." in change and change.endswith("$290.00 → $330.00")


def test_owner_proposes_three_stops_and_a_new_drop_off(story):
    """The day before, Jordan calls: collect three colleagues on the way — in Fort Lee, Flushing and Midtown — and
    drop everyone at LaGuardia instead of JFK. The owner fills in all three stops, the most a ride can have (the
    form offers no fourth), and the new drop-off. The proposal is priced the same way — $375, what the changed ride
    costs reserved new today, which caps the formula's $395 — emailed to Jordan, and waits on the trip page to be
    confirmed; nothing changes until then."""
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-24T10:00")
    owner = story.owner()
    owner.home()
    form = owner.page.locator(f"form[action='/admin/bookings/{b['id']}/propose-change']")
    assert form.locator("select[name=stop_place_3]").count() == 1 and form.locator("[name=stop_place_4]").count() == 0
    said = owner.propose_change(b, stops=[FORT_LEE, FLUSHING, MIDTOWN], dropoff_place="lga",
                                dropoff_address="LaGuardia Terminal B")
    summary = ("Adds a stop at 1 Bridge Plaza, Fort Lee (Bergen). Adds a stop at 41-17 Main St, Flushing (Queens). "
               "Adds a stop at 350 Fifth Ave, New York (Manhattan). Drop-off at LaGuardia Terminal B (LaGuardia).")
    assert said == f"{b['ref']}: change sent to the rider to confirm ($85.00 more). {summary}", said
    story.tick()
    story.mail.expect(*PAID, ("change_proposed", JORDAN.email))
    proposal = story.mail.one("change_proposed")
    proposal.says(summary, "It costs $85.00 more (the fare becomes $375.00).")
    jordan.open(proposal.link("#change"))
    jordan.sees(f"A change for you to confirm. {summary}")
    shown = jordan.text("#change")
    assert "New total" in shown and "$375.00" in shown, shown
    b2 = story.booking()
    assert (b2["fare_cents"], b2["revision"], b2["dropoff_address"]) == (29000, 0, b["dropoff_address"])
    assert jordan.stop_rows() == []
