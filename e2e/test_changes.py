"""Changing a ride after it is booked (docs/RIDE-CHANGES.md).

On the trip page a rider adds, removes or reorders stops, changes the drop-off, adds time to a ride by the hour or
changes where to meet at an airport, up to two hours before pickup. The card shows the new total before anything
changes: a change that costs more is paid through Stripe and made when Stripe confirms, a cheaper one gives the
difference back at once, and one nearby stop is on us. Closer to pickup the rider calls, and the owner proposes the
change from /admin for the rider to confirm on the trip page.

Jordan's trip unless a story says otherwise: Bergen County to JFK, Wed Nov 25 2026 at 6:30 AM ET, at fares.FARE, paid
on Fri Nov 20. What each change costs comes from the site's own rule (fares.changed, ride_changes.price), and each
story checks first that the change is of the kind it tells of (on us, costing more, giving money back, capped).
"""
from __future__ import annotations

from playwright.sync_api import expect

from e2e.fares import FARE, changed, hourly, money, more_time, quoted, ride
from e2e.stage import JORDAN, OWNER_EMAIL

FORT_LEE = ("bergen", "1 Bridge Plaza, Fort Lee")          # on the way: the courtesy stop
FLUSHING = ("queens", "41-17 Main St, Flushing")            # out of the way: it costs more
MIDTOWN = ("manhattan", "350 Fifth Ave, New York")
TRIP = ride("bergen", "jfk")                                # Jordan's trip, as booked at FARE
FLUSHED = changed(FARE, TRIP, ride("bergen", "jfk", "queens"))                     # a stop in Flushing
EXTRA, WITH_FLUSHING = FLUSHED.delta_cents, FLUSHED.new_cents
TO_LGA = changed(FARE, TRIP, ride("bergen", "lga"))                                # the drop-off at LaGuardia
BACK, AT_LGA = -TO_LGA.delta_cents, TO_LGA.new_cents
BACK_ON_ITSELF = changed(FARE, TRIP, ride("bergen", "jfk", "queens", "bergen"))    # Flushing, then Fort Lee
ON_THE_WAY = changed(FARE, TRIP, ride("bergen", "jfk", "bergen", "queens"))        # Fort Lee, then Flushing
THREE_STOPS = changed(FARE, TRIP, ride("bergen", "lga", "bergen", "queens", "manhattan"))
THREE_HOURS = hourly(3)                                     # three hours in Manhattan, as booked
HALF_HOUR = more_time(THREE_HOURS, 3, 0.5)
FROM_JFK = quoted("jfk", "manhattan")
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
    assert shown == {"summary": "Adds a stop at 1 Bridge Plaza, Fort Lee (Bergen).", "current": money(FARE),
                     "new": money(FARE), "difference": "No charge", "button": "Confirm at no charge"}
    jordan.win.snap("change-card-nearby-stop", full=True)
    assert jordan.confirm_change() == "Done. Your ride is changed, and a confirmation is in your inbox."
    assert jordan.stop_rows() == ["1 Bridge Plaza, Fort Lee"]
    assert jordan.row("All-in price") == money(FARE)
    jordan.sees("Changes made", "Adds a stop at 1 Bridge Plaza, Fort Lee (Bergen).", f"{money(FARE)} → {money(FARE)}")
    jordan.open_change(story.stage.trip_url(b))
    assert jordan.stops() == [FORT_LEE]
    jordan.sees("This stop is on us")
    assert story.stripe.sessions and len(story.stripe.sessions) == 1, "nothing more was charged"
    story.tick()
    story.mail.expect(*PAID, *CHANGED)
    story.mail.one("ride_changed").says("Your ride has been changed as asked. Adds a stop at 1 Bridge Plaza, Fort Lee "
                                        "(Bergen).", f"This stop is on us: the fare stays {money(FARE)}.")
    story.mail.one("ride_changed").row("Stop", "1 Bridge Plaza, Fort Lee")
    story.mail.one("owner_ride_changed").row("Stop", "1 Bridge Plaza, Fort Lee")
    story.mail.one("owner_ride_changed").says(f"Fare: {money(FARE)} → {money(FARE)}. Courtesy stop, no charge.",
                                              "Your calendar now holds this trip until about")
    card = story.owner().card(b)
    assert "1 Bridge Plaza, Fort Lee" in card and "Ride changes (1)" in card
    assert _payments(story, b) == [(FARE, 0, False)]


def test_rider_adds_a_stop_out_of_the_way_and_pays_the_difference(story):
    """Jordan adds a stop in Flushing instead: out of the way, so the card shows what it adds before anything
    changes. Stripe's page asks for the difference alone. Back on the trip page, while Stripe's message is still on
    its way, the page says so and follows by itself once it arrives. Both emails name the stop and the difference.
    Cancelling later refunds everything paid, the fare and the difference, under the terms booked."""
    assert FLUSHED.rule == "formula" and EXTRA > 0, "a stop in Flushing is out of the way: it costs more"
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-22T10:00")
    jordan.open_change(story.stage.trip_url(b))
    jordan.add_stop(*FLUSHING)
    shown = jordan.see_new_total()
    assert shown == {"summary": "Adds a stop at 41-17 Main St, Flushing (Queens).", "current": money(FARE),
                     "new": money(WITH_FLUSHING), "difference": f"+{money(EXTRA)}",
                     "button": f"Confirm and pay {money(EXTRA)}"}
    assert jordan.confirm_change() == "Stripe"
    stripe = jordan.on_stripe()
    assert stripe["amount"] == money(EXTRA) and stripe["email"] == JORDAN.email
    assert stripe["terms"] == ("Your ride changes the moment this payment clears. If it can't be made any more by "
                               "then, this payment comes straight back to you.")
    session = story.stripe.sessions[stripe["session"]]
    assert session.params["metadata"]["change_id"] and "Change to trip" in \
        session.params["line_items"][0]["price_data"]["product_data"]["name"]
    story.stripe.hold_webhooks = True                       # Stripe's message takes a moment
    jordan.pay_for_change()
    assert jordan.notice().startswith("Thank you. Stripe is confirming your payment — your ride updates here by itself")
    jordan.sees("Your change is waiting for payment.")
    assert story.booking()["fare_cents"] == FARE, "nothing changes before Stripe confirms"
    story.stripe.hold_webhooks = False
    story.tick()                                            # Stripe's message arrives; the page follows by itself
    jordan.wait_for_change_to_show()
    assert jordan.stop_rows() == ["41-17 Main St, Flushing"]
    assert jordan.row("All-in price") == money(WITH_FLUSHING)
    jordan.sees("Changes made", f"{money(FARE)} → {money(WITH_FLUSHING)}")
    b = story.booking()
    assert (b["fare_cents"], b["amount_cents"], b["revision"]) == (WITH_FLUSHING, WITH_FLUSHING, 1)
    assert _payments(story, b) == [(FARE, 0, False), (EXTRA, 0, True)]
    story.tick()
    story.mail.expect(*PAID, *CHANGED)
    story.mail.one("ride_changed").says(f"The fare is now {money(WITH_FLUSHING)} (was {money(FARE)}). You paid the "
                                        f"difference of {money(EXTRA)}.")
    story.mail.one("ride_changed").row("Stop", "41-17 Main St, Flushing")
    story.mail.one("ride_changed").row("Price", f"{money(WITH_FLUSHING)} all-in")
    story.mail.one("owner_ride_changed").says(f"Fare: {money(FARE)} → {money(WITH_FLUSHING)}. "
                                              f"Paid {money(EXTRA)} more.")
    # two days before pickup Jordan cancels: everything paid comes back, the change's payment first
    story.stage.at("2026-11-23T09:00")
    jordan.open(story.stage.trip_url(b) + "#cancel")
    jordan.sees(f"Cancel now and {money(WITH_FLUSHING)}, your full fare, goes straight back to your original "
                "payment method.")
    question, answer = jordan.cancel()
    assert answer == (f"Cancelled. {money(WITH_FLUSHING)} is on its way back to you, and a confirmation is in your "
                      "inbox.")
    jordan.wait_for_status("Cancelled")
    assert sorted(r["amount"] for r in story.stripe.refunds) == sorted([EXTRA, FARE])
    story.tick()
    assert _payments(story, b) == [(FARE, FARE, False), (EXTRA, EXTRA, True)]
    story.mail.one("cancelled").says(f"A refund of {money(WITH_FLUSHING)} (your full fare) is on its way")
    assert sorted(m.text.split("A refund of ")[1].split(" ")[0] for m in story.mail.of("refunded")) == \
        sorted([money(FARE), money(EXTRA)])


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
                f"Current total {money(FARE)}", f"New total {money(WITH_FLUSHING)}")
    assert jordan.stop_rows() == []
    jordan.win.snap("change-waiting-for-payment", full=True)
    story.stage.at("2026-11-22T10:10")
    jordan.open(story.stage.trip_url(b))
    assert jordan.confirm_waiting_change() == "Stripe"
    assert jordan.on_stripe()["session"] == first, "the same payment page, not a second one"
    jordan.pay_for_change()
    assert jordan.notice().startswith("Thank you. Your payment has gone through.")
    assert jordan.stop_rows() == ["41-17 Main St, Flushing"]
    assert jordan.row("All-in price") == money(WITH_FLUSHING)
    story.tick()
    story.mail.expect(*PAID, *CHANGED)
    assert len(story.stripe.sessions) == 2


def test_rider_changes_the_drop_off_and_gets_the_difference_back(story):
    """Jordan's flight moves to LaGuardia, nearer than JFK: the card offers the change with the difference back.
    Jordan waits too long and the price lapses (it is held five minutes); looking again and confirming changes the
    ride at once, and Stripe refunds exactly the difference to the card that paid."""
    assert BACK > 0, "LaGuardia is nearer from Bergen County than JFK: money comes back"
    jordan, b = _paid_trip(story)
    story.stage.at("2026-11-22T10:00")
    jordan.open_change(story.stage.trip_url(b))
    jordan.change_dropoff(place="lga", address="LaGuardia Terminal B")
    shown = jordan.see_new_total()
    assert shown == {"summary": "Drop-off at LaGuardia Terminal B (LaGuardia).", "current": money(FARE),
                     "new": money(AT_LGA), "difference": f"−{money(BACK)}",
                     "button": f"Confirm change · {money(BACK)} refund"}
    jordan.sees("This total is held for 5 minutes.")
    story.stage.at("2026-11-22T10:06")                     # the page is not reloaded
    with jordan.win.expecting(409):
        said = jordan.confirm_change()
    assert said == "That price has expired. Please look at the change again."
    assert story.booking()["fare_cents"] == FARE and story.stripe.refunds == []
    shown = jordan.see_new_total()
    assert shown["button"] == f"Confirm change · {money(BACK)} refund"
    assert jordan.confirm_change() == (f"Done. {money(BACK)} is on its way back to you, and a confirmation is in your "
                                       "inbox.")
    assert jordan.row("To") == "LaGuardia Terminal B"
    assert jordan.row("All-in price") == money(AT_LGA)
    assert [r["amount"] for r in story.stripe.refunds] == [BACK]
    story.tick()                                            # Stripe's refund message arrives
    assert _payments(story, b) == [(FARE, BACK, False)]
    story.mail.expect(*PAID, *CHANGED, ("refunded", JORDAN.email))
    story.mail.one("ride_changed").says(f"The fare is now {money(AT_LGA)} (was {money(FARE)}). The difference of "
                                        f"{money(BACK)} is on its way back to your original payment method")
    story.mail.one("ride_changed").row("To", "LaGuardia Terminal B")
    story.mail.one("owner_ride_changed").says(f"Refund of {money(BACK)} sent automatically.")
    story.mail.one("refunded").says(f"A refund of {money(BACK)} has been issued")
    assert story.booking()["review_flag"] is None, "a change's refund is not a refund outside a cancellation"


def test_rider_plans_stops_in_the_card_and_the_total_follows(story):
    """In the card Jordan tries stops before deciding. The order matters to the price: Flushing then Fort Lee goes
    back on itself (far more), Fort Lee then Flushing doesn't (a little more). The arrows move a stop and are off where
    a stop can't move; three stops is the most the card takes; a stop left blank is pointed out, not priced; and
    after removing Flushing the one stop left is on us."""
    assert BACK_ON_ITSELF.delta_cents > ON_THE_WAY.delta_cents > 0, "the order of the stops matters to the price"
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
    assert (out_and_back["new"], out_and_back["difference"]) == (money(BACK_ON_ITSELF.new_cents),
                                                                 f"+{money(BACK_ON_ITSELF.delta_cents)}")
    jordan.move_stop_later(1)                               # Flushing after Fort Lee
    assert jordan.stops() == [FORT_LEE, FLUSHING]
    expect(jordan.page.locator("#change-quote")).to_be_hidden()    # a changed wish needs a new total
    on_the_way = jordan.see_new_total()
    assert (on_the_way["new"], on_the_way["difference"]) == (money(ON_THE_WAY.new_cents),
                                                             f"+{money(ON_THE_WAY.delta_cents)}")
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
    the ride was booked at (its fare over its three hours). After paying, the trip page, both emails and the owner's
    calendar show three and a half hours."""
    jordan, b = _paid_trip(story, origin="manhattan", destination=None, hourly=3, local="2026-11-25T18:00", bags=0)
    assert b["fare_cents"] == THREE_HOURS
    story.stage.at("2026-11-23T12:00")
    jordan.open_change(story.stage.trip_url(b))
    assert jordan.row("Booked") == "3 hours"
    options = jordan.page.locator("#change-box select[name=hours] option").all_inner_texts()
    assert options[0] == "3 hours (as booked)" and options[1] == "3.5 hours" and options[-1] == "12 hours"
    jordan.change_hours(3.5)
    shown = jordan.see_new_total()
    assert shown == {"summary": "Adds 30 minutes, to 3.5 hours in all.", "current": money(THREE_HOURS),
                     "new": money(THREE_HOURS + HALF_HOUR),
                     "difference": f"+{money(HALF_HOUR)}", "button": f"Confirm and pay {money(HALF_HOUR)}"}
    assert jordan.confirm_change() == "Stripe"
    assert jordan.on_stripe()["amount"] == money(HALF_HOUR)
    jordan.pay_for_change()
    assert jordan.row("Booked") == "3.5 hours"
    assert jordan.row("All-in price") == money(THREE_HOURS + HALF_HOUR)
    end = story.stage.one("SELECT upper(during) AS e FROM reservations WHERE booking_id = %s AND released_at IS NULL",
                          b["id"])["e"]
    assert end == story.booking()["service_end"]
    story.tick()
    story.mail.expect(*PAID, *CHANGED)
    story.mail.one("confirmed").says_text("Booked:    3 hours\n")
    story.mail.one("ride_changed").says(f"You paid the difference of {money(HALF_HOUR)}.")
    story.mail.one("ride_changed").row("Booked", "3.5 hours")
    story.mail.one("owner_ride_changed").says("Adds 30 minutes, to 3.5 hours in all.", f"Paid {money(HALF_HOUR)} more.")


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
    assert jordan.see_new_total() == {"summary": "Meeting: At the curb · Terminal 8.", "current": money(FROM_JFK),
                                      "new": money(FROM_JFK), "difference": "No charge",
                                      "button": "Confirm at no charge"}
    jordan.change_meeting("meet")
    shown = jordan.see_new_total()
    assert shown == {"summary": "Meeting: Inside, at baggage claim · Terminal 8.", "current": money(FROM_JFK),
                     "new": money(FROM_JFK), "difference": "No charge", "button": "Confirm at no charge"}
    assert jordan.confirm_change() == "Done. Your ride is changed, and a confirmation is in your inbox."
    assert jordan.row("Meeting") == "Inside, at baggage claim · Terminal 8"
    story.tick()
    story.mail.expect(*PAID, *CHANGED)
    story.mail.one("ride_changed").says(f"There is no charge: the fare stays {money(FROM_JFK)}.")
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
    message for the difference arrives, that change can't be made any more: it goes straight back, Jordan is told,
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
    story.tick()                                            # Stripe's message for the difference arrives
    assert [r["amount"] for r in story.stripe.refunds] == [EXTRA]
    story.tick()
    assert jordan.stop_rows() == ["1 Bridge Plaza, Fort Lee"]
    b = story.booking()
    assert (b["fare_cents"], b["revision"]) == (FARE, 1)
    assert _payments(story, b) == [(FARE, 0, False), (EXTRA, EXTRA, True)]
    story.mail.expect(*PAID, *CHANGED, ("change_not_applied", JORDAN.email), ("refunded", JORDAN.email))
    story.mail.one("change_not_applied").says(
        f"Your payment of {money(EXTRA)} for a change to your ride reached us after the change could no longer be "
        "made (Adds a stop at 41-17 Main St, Flushing (Queens)), so we have refunded it in full.")
    story.mail.one("change_not_applied").row("Stop", "1 Bridge Plaza, Fort Lee")
    assert b["review_flag"] is None, "the money went back by itself: nothing for the owner to do"
    history = story.owner().card(b)
    assert "Ride changes" in history


def test_owner_proposes_a_change_the_rider_confirms(story):
    """At 5 AM on the day Jordan calls: could the car stop in Flushing? Online changes have closed, so the owner
    opens the trip in /admin and proposes the stop. It is priced the same way and emailed to Jordan, whose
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
                  "Flushing (Queens).", f"It costs {money(EXTRA)} more (the fare becomes {money(WITH_FLUSHING)}).",
                  "Nothing changes until you confirm it on your trip page")
    jordan.open(proposal.link("#change"))
    jordan.sees("A change for you to confirm. Adds a stop at 41-17 Main St, Flushing (Queens).",
                f"New total {money(WITH_FLUSHING)}", "Changes online close 2 hours before pickup.")
    jordan.win.snap("change-proposed-by-owner", full=True)
    assert jordan.confirm_waiting_change() == "Stripe"
    assert jordan.on_stripe()["amount"] == money(EXTRA)
    jordan.pay_for_change()
    assert jordan.stop_rows() == ["41-17 Main St, Flushing"]
    story.tick()
    story.mail.expect(*PAID, ("change_proposed", JORDAN.email), *CHANGED)
    story.mail.one("owner_ride_changed").says(f"Paid {money(EXTRA)} more.")
    card = owner.card(b)
    assert "41-17 Main St, Flushing" in card and "Ride changes (1)" in card
    [change] = owner.ride_changes(b)
    assert "Adds a stop at 41-17 Main St, Flushing (Queens)." in change and \
        change.endswith(f"{money(FARE)} → {money(WITH_FLUSHING)}")


def test_owner_proposes_three_stops_and_a_new_drop_off(story):
    """The day before, Jordan calls: collect three colleagues on the way — in Fort Lee, Flushing and Midtown — and
    drop everyone at LaGuardia instead of JFK. The owner fills in all three stops, the most a ride can have (the
    form offers no fourth), and the new drop-off. The proposal is priced the same way — what the changed ride costs
    reserved new today, which caps the formula's price — emailed to Jordan, and waits on the trip page to be
    confirmed; nothing changes until then."""
    assert THREE_STOPS.detail["capped"] and THREE_STOPS.delta_cents > 0, "booking it new today caps the change"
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
    assert said == (f"{b['ref']}: change sent to the rider to confirm ({money(THREE_STOPS.delta_cents)} more). "
                    f"{summary}"), said
    story.tick()
    story.mail.expect(*PAID, ("change_proposed", JORDAN.email))
    proposal = story.mail.one("change_proposed")
    proposal.says(summary, f"It costs {money(THREE_STOPS.delta_cents)} more (the fare becomes "
                           f"{money(THREE_STOPS.new_cents)}).")
    jordan.open(proposal.link("#change"))
    jordan.sees(f"A change for you to confirm. {summary}")
    shown = jordan.text("#change")
    assert "New total" in shown and money(THREE_STOPS.new_cents) in shown, shown
    b2 = story.booking()
    assert (b2["fare_cents"], b2["revision"], b2["dropoff_address"]) == (FARE, 0, b["dropoff_address"])
    assert jordan.stop_rows() == []
