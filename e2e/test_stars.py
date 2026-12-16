"""Celeste Stars: the owner switching the programme on, earning on a first ride, the 'My Stars' link, spending Stars
with the emailed code (and a wrong or worn-out code), a friend's referral, Stars coming back when a trip is cancelled,
the owner adjusting a balance, and Stars expiring after a year without a ride, with the reminder a month before.

Each Star is worth 5¢. A Member earns 1 Star per $1 paid and the first completed ride adds 500, so Jordan's first ride
(Bergen County to JFK at fares.FARE, Wed Nov 25 2026) leaves BALANCE Stars. Stars go towards a fare in steps of 100, up
to half of it: on a second trip at the same fare Jordan can use USED of them. The amounts are the site's own (its prices
and Stars rules, through e2e/fares.py); a story that needs a fare of a certain kind checks it at its start.

A friend's welcome doesn't add to the introductory offer: on Hudson County to Manhattan it takes off what it adds beyond
the offer; on Ocean County to JFK the offer already takes off at least as much, so it adds nothing.
"""
from __future__ import annotations

import re

from playwright.sync_api import expect

from e2e.fares import FARE, STARS, listed, money, quoted, shown, stars_rules
from e2e.stage import JORDAN, JORDAN_NEW, JORDAN_WORK, SAM

SECOND_TRIP = {"date": "2026-12-02", "local": "2026-12-02T06:30"}
DONE = ("I’m setting off — En route", "I’ve arrived", "Rider is on board", "Trip completed")

MEMBER = STARS.tiers[0]
FIRST = STARS.earned(FARE, MEMBER)              # what Jordan's first ride earns for the fare paid…
BALANCE = FIRST + STARS.welcome_stars           # …and with the welcome bonus: Jordan's Stars after it
USED = STARS.usable(BALANCE, FARE)              # the most of them a second trip at the same fare can take
PAID = FARE - STARS.value_cents(USED)           # what Stripe asks for then
LEFT = BALANCE - USED
CAN_SPEND = "a second trip at the same fare can use some of the Stars of the first"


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


def _to_review(rider, dropoff="JFK Terminal 4", pickup=None, **journey):
    rider.choose(**{**SECOND_TRIP, **journey})
    rider.details(dropoff=dropoff, **({"pickup": pickup} if pickup else {}))
    rider.cabin()


def _uses(stars: int) -> re.Pattern:
    """The card's 'Use … Stars' line, by its count ("Use 700 Stars ($35) of your …")."""
    return re.compile(rf"^Use {stars:,} Stars")


HUDSON_TO_MANHATTAN = {"origin": "hudson", "destination": "manhattan", "pickup": "30 Hudson St, Jersey City",
                       "dropoff": "200 Park Ave, New York"}
H_LIST, H_FARE = listed("hudson", "manhattan"), quoted("hudson", "manhattan")    # its regular price; with the offer
WELCOME = STARS.referral_discount(H_FARE, list_cents=H_LIST)      # what a friend's welcome takes off beyond the offer
H_PAID = H_FARE - WELCOME
OCEAN_TO_JFK = {"origin": "ocean", "destination": "jfk", "pickup": "1201 Hooper Ave, Toms River NJ",
                "dropoff": "JFK Terminal 4"}
O_LIST, O_FARE = listed("ocean", "jfk"), quoted("ocean", "jfk")


def test_the_home_page_introduces_stars_while_the_programme_is_on(story):
    """The home page says nothing about Stars while the programme is off. Once the owner switches it on, a section
    after The Celeste Standard introduces it: the welcome credit and the share back in Stars, with 'How Stars work'
    opening to how they are earned, used and kept and a link to the whole programme; and, apart from it, referrals:
    what a friend gets and what the rider earns, with 'Referral limits' and a link to My Stars. With spending and
    referrals off the welcome is counted in Stars, not dollars, and the referral band goes; with the programme off,
    the whole section. (Each look is from a browser that hasn't kept an earlier copy of the page.)"""
    jordan = story.rider()
    jordan.open("/")
    expect(jordan.page.locator("#stars")).to_have_count(0)
    owner = _stars_on(story)

    sam = story.rider(SAM)
    home = sam.page
    sam.open("/")
    expect(home.locator("#stars")).to_be_visible()
    sam.sees("New Rewards Program", "Introducing Celeste Stars.", "$25 Welcome Credit",
             "500 Stars after your first completed ride", "5% to 7% Back in Stars", selector="#stars")
    expect(home.locator("#stars .stars-body")).to_be_hidden()
    home.click("#stars summary")
    sam.win.look()
    sam.sees("Earn: Every completed ride earns Stars back: 5% at Member, 6% at Gold and 7% at Black.",
             "Use: When you reserve, from 500 Stars ($25), in steps of 100 Stars ($5), up to 50% of a fare.",
             "Keep: Stars expire after 12 months without a completed ride.", selector="#stars")
    sam.sees("Celeste Referrals", "Good Rides Are Worth Sharing.", "For Your Friend Up to 15% off",
             "at most $50", "For You 1 Star per $1", selector="#referrals")
    home.click("#referrals summary")
    sam.win.look()
    sam.sees("It doesn't add to other offers: on a fare that already has one, it takes off only what it adds beyond it",
             selector="#referrals")
    sam.win.snap("home-stars", full=True)
    with home.expect_navigation():
        home.click("#stars a[href='/stars']")
    sam.sees("How You Earn")
    sam.open("/")
    with home.expect_navigation():
        home.click("#referrals a[href='/stars/me']")
    sam.sees("Email me a link")

    assert owner.stars_switch("referrals", on=False) == "Referrals is off."
    assert owner.stars_switch("stars_spend", on=False) == "Using Stars when reserving is off."
    phone = story.rider(device="phone")
    phone.open("/")
    phone.sees("500 Welcome Stars", "Earn Stars on completed rides.", selector="#stars")
    assert "Welcome Credit" not in phone.text("#stars") and "future fare" not in phone.text("#stars")
    expect(phone.page.locator("#referrals")).to_have_count(0)
    phone.win.snap("home-stars-earning-only", full=True)

    assert owner.stars_switch("stars", on=False) == "Celeste Stars is off."
    later = story.rider(JORDAN_WORK)
    later.open("/")
    expect(later.page.locator("#stars")).to_have_count(0)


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
    """With Stars on, Jordan's first ride earns 1 Star per $1 paid and the 500 welcome. The thank-you email says so;
    from the trip page Jordan has the 'My Stars' link emailed, and opening it shows the balance."""
    owner = _stars_on(story)
    jordan, b = _first_ride(story, owner)
    assert _balance(story) == BALANCE
    thanks = story.mail.one("review_request")
    assert thanks.shown_subject == f"Thank you — {STARS.label(BALANCE)} earned"
    thanks.says(f"This trip earned you {STARS.label(FIRST)}.",
                f"Welcome to Celeste Stars: {STARS.label(STARS.welcome_stars)} are on us after your first ride.")
    thanks.says(f"Thank you for travelling with us — trip {b['ref']}, Wed Nov 25, 2026 at 6:30 AM ET.")
    jordan.open(story.stage.trip_url(b))
    answer = jordan.email_my_stars()
    assert answer == "We've emailed a link to your Stars to the address on this trip."
    link = story.mail.wait_for("stars_link", JORDAN.email)
    page = jordan.open(link.link("/stars/me")) or jordan.text("main")
    assert f"{BALANCE:,}" in page, page
    jordan.win.snap("my-stars", full=True)


def test_spend_stars_with_the_emailed_code(story):
    """On a new device, Jordan ticks 'Use my Celeste Stars' for a second trip. The site emails a 6-digit code; once
    entered, the card takes off as many Stars as the fare can take (in steps of 100, up to half of it), Stripe asks
    for the rest, and the Stars left over stay in the balance."""
    assert USED, CAN_SPEND
    owner = _stars_on(story)
    _first_ride(story, owner)
    phone = story.rider(device="phone")                    # a device the site hasn't seen Jordan use
    _to_review(phone)
    sent = len(story.mail.messages)
    phone.use_stars()
    code = _code(story, after=sent)
    phone.enter_code(code)
    expect(phone.page.locator("#stars-use-label")).to_have_text(_uses(USED))
    assert phone.page.inner_text("#stars-use-label") == f"Use {STARS.label(USED)} of your {STARS.label(BALANCE)}"
    assert phone.total() == f"{shown(PAID)} all-inclusive"
    phone.win.snap("stars-applied")
    assert phone.review() == f"Reserve & Pay {shown(PAID)}"
    phone.send()
    assert phone.on_stripe()["amount"] == money(PAID)
    phone.pay()
    b = story.booking()
    assert (b["fare_cents"], b["stars_spent"], b["stars_cents"], b["amount_cents"]) == (
        FARE, USED, STARS.value_cents(USED), PAID)
    assert _balance(story) == LEFT
    story.tick()
    receipt = [m for m in story.mail.of("confirmed") if m.booking_id == str(b["id"])][0]
    receipt.says(money(PAID), f"{USED:,}")


def test_wrong_code_then_too_many_tries(story):
    """Jordan mistypes the code. Each wrong try says so; the fifth wears the code out, and even the right code no
    longer works. 'Send a new code' sends a fresh one, which works."""
    assert USED, CAN_SPEND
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
    expect(phone.page.locator("#stars-use-label")).to_have_text(_uses(USED))


def test_referral_gives_a_friend_15_percent_off_the_regular_price_and_the_referrer_stars(story):
    """Jordan's thank-you email carries a referral link. Sam, new to the site, opens it and reserves Hudson County to
    Manhattan, which the introductory offer already takes 10% off. Offers don't add up: the friend's welcome is 15% of
    the regular price, so it takes off only what that adds beyond the offer, and Stripe asks for the rest. When Sam's
    ride is completed Jordan earns 1 Star per $1 Sam paid and is emailed about it."""
    assert H_FARE < H_LIST and WELCOME, "Hudson County to Manhattan: an offer, and a welcome that takes off more"
    owner = _stars_on(story)
    _first_ride(story, owner)
    link = re.search(r"https?://\S+/\?ref=([A-Z0-9-]+)", story.mail.one("review_request").text)
    sam = story.rider(SAM)
    sam.open(link.group(0))
    _to_review(sam, **HUDSON_TO_MANHATTAN)
    expect(sam.page.locator("#ref-msg")).to_be_visible()
    assert sam.page.inner_text("#ref-msg") == (f"A friend’s welcome with code {link.group(1)}: {shown(WELCOME)} off "
                                               "your first ride.")
    assert sam.total() == f"{shown(H_PAID)} all-inclusive"
    sam.win.snap("friends-welcome")
    assert sam.review() == f"Reserve & Pay {shown(H_PAID)}"
    sam.send()
    assert sam.on_stripe()["amount"] == money(H_PAID)
    sam.pay()
    sb = story.booking()
    assert (sb["fare_cents"], sb["referral_cents"], sb["amount_cents"]) == (H_FARE, WELCOME, H_PAID)
    _complete(story, owner, sb, "2026-12-02T05:40")
    assert _balance(story, SAM.email) == STARS.earned(H_PAID, MEMBER) + STARS.welcome_stars
    assert _balance(story) == BALANCE + STARS.referrer_stars(H_PAID)
    story.mail.one("stars_referral", JORDAN.email).says(f"you earned {STARS.label(STARS.referrer_stars(H_PAID))}")


def test_a_referral_where_the_offer_already_takes_more_adds_nothing_but_still_earns(story):
    """Sam opens Jordan's link and reserves Ocean County to JFK, where the introductory offer already takes off at least
    as much as a friend's welcome would (15% of the regular price, at most $50): the card says the code is valid but
    takes nothing more off, Sam pays the offer price, and the code still counts: when Sam's ride is completed Jordan
    earns 1 Star per $1 Sam paid."""
    assert O_FARE < O_LIST and not STARS.referral_discount(O_FARE, list_cents=O_LIST), \
        "Ocean County to JFK: an offer that takes off at least as much as a friend's welcome"
    owner = _stars_on(story)
    _first_ride(story, owner)
    link = re.search(r"https?://\S+/\?ref=([A-Z0-9-]+)", story.mail.one("review_request").text)
    sam = story.rider(SAM)
    sam.open(link.group(0))
    _to_review(sam, **OCEAN_TO_JFK)
    expect(sam.page.locator("#ref-msg")).to_be_visible()
    assert sam.page.inner_text("#ref-msg") == (
        f"Code {link.group(1)} is valid, but the offer on this fare already takes off at least as much as a friend's "
        "welcome, and offers don't add up, so the welcome takes nothing more off (it's for a first ride, so it won't "
        "carry over). The friend who referred you still earns Stars when you ride.")
    assert sam.total() == f"{shown(O_FARE)} all-inclusive"
    assert sam.review() == f"Reserve & Pay {shown(O_FARE)}"
    sam.send()
    assert sam.on_stripe()["amount"] == money(O_FARE)
    sam.pay()
    sb = story.booking()
    assert (sb["fare_cents"], sb["referral_cents"], sb["amount_cents"]) == (O_FARE, 0, O_FARE)
    _complete(story, owner, sb, "2026-12-02T05:40")
    assert _balance(story, SAM.email) == STARS.earned(O_FARE, MEMBER) + STARS.welcome_stars
    assert _balance(story) == BALANCE + STARS.referrer_stars(O_FARE)
    story.mail.one("stars_referral", JORDAN.email).says(f"you earned {STARS.label(STARS.referrer_stars(O_FARE))}")


def test_stars_come_back_when_a_trip_is_cancelled(story):
    """Jordan uses Stars on a second trip, then cancels it in time for a full refund: the money paid goes back and so
    do the Stars. The cancellation email says both."""
    assert USED, CAN_SPEND
    owner = _stars_on(story)
    jordan, _ = _first_ride(story, owner)
    _to_review(jordan)
    sent = len(story.mail.messages)
    jordan.use_stars()
    jordan.enter_code(_code(story, after=sent))
    expect(jordan.page.locator("#stars-use-label")).to_have_text(_uses(USED))
    jordan.review()
    jordan.send()
    jordan.on_stripe()
    jordan.pay()
    b = story.booking()
    assert _balance(story) == LEFT
    story.stage.at("2026-11-29T09:00")
    jordan.open(story.stage.trip_url(b) + "#cancel")
    jordan.sees(f"{USED:,} of the {USED:,} Celeste Stars you used come back to your balance.",
                f"Cancel now and {money(PAID)}, everything you paid, goes straight back to your original payment "
                "method.")
    question, answer = jordan.cancel()
    assert answer == f"Cancelled. {money(PAID)} is on its way back to you, and a confirmation is in your inbox."
    story.tick()
    assert _balance(story) == BALANCE
    cancelled = [m for m in story.mail.of("cancelled") if m.booking_id == str(b["id"])][0]
    cancelled.says(f"A refund of {money(PAID)} (everything you paid) is on its way",    # the rest of the fare was Stars
                   f"{USED:,} Celeste Stars ({STARS.money(USED)}) used on this trip are back in your balance.")


def test_owner_adjusts_a_riders_stars(story):
    """The owner finds Jordan in the Stars section and adds 300 Stars with a reason. Jordan's balance shows it."""
    owner = _stars_on(story)
    _first_ride(story, owner)
    assert owner.adjust_stars(JORDAN.email, 300, "Sorry for the wait at JFK") == "Added 300 Stars ($15)."
    assert _balance(story) == BALANCE + 300
    owner.win.snap("rider-stars", full=True)
    with owner.win.expecting(400, 422):
        assert not owner.adjust_stars(JORDAN.email, -5000, "Too many").startswith("Took away")
    assert _balance(story) == BALANCE + 300


def test_stars_expire_after_a_year_without_a_ride(story):
    """Jordan's last completed ride was Nov 25 2026. A month before the year is up Jordan is reminded, with the date;
    with no ride by then, the Stars expire."""
    owner = _stars_on(story)
    _first_ride(story, owner)
    story.stage.at("2027-10-25T10:00")
    assert not story.mail.of("stars_expiry_reminder")
    story.stage.at("2027-10-26T10:00")
    reminder = story.mail.one("stars_expiry_reminder", JORDAN.email)
    reminder.says(f"A reminder that your {BALANCE:,} Stars", "2027")
    story.stage.at("2027-11-24T10:00")
    assert _balance(story) == BALANCE
    story.stage.at("2027-11-26T10:00")
    assert _balance(story) == 0
    assert len(story.mail.of("stars_expiry_reminder")) == 1


def test_owner_changes_the_stars_rules(story):
    """In the rules editor the owner doubles the welcome bonus to 1,000 Stars, lets Stars pay at most a fifth of a
    fare, from 1,000 at a time, and no longer below the minimum fare. Preview shows what riders would read, without
    saving; a word typed where a number belongs is pointed out, keeping what was typed; Save puts the rules in force as
    a new version, and saving them again changes nothing. The Stars page then says 1,000, and Jordan's first ride earns
    its Stars and 1,000 more. A longer trip (Essex County to JFK) can take some of them: a fifth of its fare is worth
    more than 1,000 Stars. A short one (Manhattan to Newark) can't: above the minimum fare there is less room than
    1,000 Stars are worth. Once the owner lets Stars pay up to half a fare and go below the minimum fare again, the
    same short trip takes them."""
    strict = stars_rules(welcome_stars=1000, spend_max_percent=20, spend_min_stars=1000, spend_below_min_fare=False)
    relaxed = stars_rules(welcome_stars=1000, spend_max_percent=50, spend_min_stars=1000, spend_below_min_fare=True)
    balance = strict.earned(FARE, strict.tiers[0]) + strict.welcome_stars        # after Jordan's first ride
    longer, short = quoted("essex", "jfk"), quoted("manhattan", "ewr")
    minimum = shown(strict.min_fare_cents)
    takes, then = strict.usable(balance, longer), relaxed.usable(balance, short)
    assert takes, "Essex County to JFK: a fifth of the fare is worth more than 1,000 Stars"
    assert short - strict.min_fare_cents < strict.value_cents(1000) and then, \
        "Manhattan to Newark: less room above the minimum fare than 1,000 Stars are worth, but half the fare has room"
    owner = _stars_on(story)
    jordan = story.rider()
    jordan.open("/stars")
    jordan.sees("adds a welcome 500 Stars ($25)", "Stars can pay up to 50% of a fare.")
    assert owner.stars_rules({"welcome_stars": "1,000", "spend_max_percent": "20", "spend_min_stars": "1,000"},
                             ticks={"spend_below_min_fare": False}) == ""
    preview = " ".join(owner.page.text_content("main").split())      # the words, not their capitals on screen
    for words in ("Preview: riders will read", "adds a welcome 1,000 Stars ($50)", "Stars can pay up to 20% of a fare.",
                  "Not saved yet."):
        assert words in preview, words
    owner.win.snap("stars-rules-preview", full=True)
    jordan.open("/stars")
    jordan.sees("adds a welcome 500 Stars ($25)")                 # a preview changes nothing riders see
    with owner.win.expecting(422):
        said = owner.stars_rules({"reminder_days": "thirty"})
    assert said == "Reminder email before they expire (days): use a whole number.", said
    assert owner.page.input_value("[name=reminder_days]") == "thirty", "what was typed stays"
    assert owner.page.input_value("[name=welcome_stars]") == "1000"
    saved = owner.stars_rules({"reminder_days": "30"}, save=True)
    assert re.fullmatch(r"Saved \(version \S+\)\. The new rules apply from now on; Stars already earned or used "
                        r"stay as they are\.", saved), saved
    assert owner.stars_rules(save=True) == "No change: these rules are already in force."
    [(when, rules)] = owner.saved_versions()                        # the saved version, opened to its rules
    assert when.endswith(" · in force"), when
    assert "Welcome bonus: 1,000 Stars ($50) after the first completed ride." in rules, rules
    assert any(r.endswith(f"Stars can pay up to 20% of a fare. They never bring a fare below our {minimum} minimum.")
               for r in rules), rules
    jordan.open("/stars")
    jordan.sees("adds a welcome 1,000 Stars ($50)", "Stars can pay up to 20% of a fare.")
    _first_ride(story, owner, jordan)
    assert _balance(story) == balance
    assert story.mail.one("review_request").shown_subject == f"Thank you — {strict.label(balance)} earned"
    _to_review(jordan, origin="essex", pickup="50 Church St, Montclair NJ")
    sent = len(story.mail.messages)
    jordan.use_stars()
    jordan.enter_code(_code(story, after=sent))
    expect(jordan.page.locator("#stars-use-label")).to_have_text(_uses(takes))
    assert jordan.total() == f"{shown(longer - strict.value_cents(takes))} all-inclusive"

    def short_trip():
        assert jordan.choose(**{**SECOND_TRIP, "origin": "manhattan", "destination": "ewr"}) == shown(short)
        jordan.details(pickup="200 Park Ave, New York", dropoff="Newark Terminal C")
        jordan.cabin()
        expect(jordan.page.locator("#book-price")).to_be_visible()
        jordan.page.wait_for_timeout(300)                          # the Stars line is priced after the step opens

    short_trip()
    expect(jordan.page.locator("#stars-use-row")).to_be_hidden()
    expect(jordan.page.locator("#stars-note")).to_have_text(       # the real reason: the minimum fare, not too few
        f"You have {strict.label(balance)}. Stars can't be used on this trip: they never bring a fare below our "
        f"{minimum} minimum.")
    assert jordan.total() == f"{shown(short)} all-inclusive"
    assert owner.stars_rules({"spend_max_percent": "50"}, ticks={"spend_below_min_fare": True},
                             save=True).startswith("Saved (version ")
    (now_when, now_rules), (was_when, was_rules) = owner.saved_versions()    # newest first
    assert now_when.endswith(" · in force") and "in force" not in was_when, (now_when, was_when)
    assert any(r.endswith("Stars can pay up to 50% of a fare.") for r in now_rules), now_rules
    assert any(r.endswith(f"They never bring a fare below our {minimum} minimum.") for r in was_rules), was_rules
    owner.win.snap("stars-saved-versions", full=True)
    short_trip()
    expect(jordan.page.locator("#stars-use-label")).to_have_text(_uses(then))
    jordan.page.check("#stars-use")
    expect(jordan.page.locator("#book-price dd").last).to_have_text(
        f"{shown(short - relaxed.value_cents(then))} all-inclusive")


def test_a_typed_referral_code_and_the_owner_switching_it_off(story):
    """Sam was told Jordan's referral code rather than sent the link, and types it under 'Have a referral code?'.
    A made-up code is refused, and so is Jordan's own code on Jordan's reservation, each with the reason. While
    the owner has switched Jordan's code off it gives Sam nothing; switched on again, Sam's first ride (Hudson County
    to Manhattan, which the introductory offer takes 10% off) costs 15% less than the regular price."""
    assert H_FARE < H_LIST and WELCOME, "Hudson County to Manhattan: an offer, and a welcome that takes off more"
    owner = _stars_on(story)
    jordan, _ = _first_ride(story, owner)
    code = re.search(r"https?://\S+/\?ref=([A-Z0-9-]+)", story.mail.one("review_request").text).group(1)
    _to_review(jordan)
    jordan.page.click("#ref-box summary")
    assert jordan.apply_referral(code) == "A referral code is for friends: it can't be used on your own reservation."
    sam = story.rider(SAM)
    _to_review(sam, **HUDSON_TO_MANHATTAN)
    sam.page.click("#ref-box summary")
    made_up = sam.apply_referral("NOTACODE")
    assert made_up in ("That referral code isn't active.", "That referral code isn't one we recognise."), made_up
    owner.find_rider(JORDAN.email)
    assert owner.referral_code(on=False) == ("Referral code switched off: it no longer gives a discount or earns "
                                             "Stars.")
    assert sam.apply_referral(code) == "That referral code isn't active."
    assert sam.total() == f"{shown(H_FARE)} all-inclusive"
    assert owner.referral_code(on=True) == "Referral code switched on."
    assert sam.apply_referral(code) == f"A friend’s welcome with code {code}: {shown(WELCOME)} off your first ride."
    assert sam.total() == f"{shown(H_PAID)} all-inclusive"
    expect(sam.page.locator("#ref-box")).to_be_hidden()


def test_owner_combines_two_emails_and_corrects_one(story):
    """Jordan rode once with a personal email and once with a work email, so has two Stars balances. On Jordan's
    page in the Stars section the owner combines them: the work email's Stars move over. Jordan then moves to a
    new address; the owner corrects it (not to an address that has its own Stars), and the device signed in to My
    Stars with the old address has to sign in again. Earlier, 'Not you?' on My Stars signed a device out."""
    owner = _stars_on(story)
    jordan, b = _first_ride(story, owner)
    jordan.open(story.stage.trip_url(b))
    jordan.email_my_stars()
    jordan.open(story.mail.wait_for("stars_link", JORDAN.email).link("/stars/me"))
    jordan.sees(f"{BALANCE:,}", f"Signed in as {JORDAN.email} on this device.")
    jordan.not_me()
    jordan.sees("Email me a link")
    assert f"{BALANCE:,}" not in jordan.text("main")
    sent = len(story.mail.messages)
    jordan.ask_for_my_stars(JORDAN.email)
    jordan.open(story.mail.wait_for("stars_link", JORDAN.email, after=sent).link("/stars/me"))
    jordan.sees(f"{BALANCE:,}")

    at_work = story.rider(JORDAN_WORK)
    at_work.reserve(**SECOND_TRIP)                          # the same journey, at the same fare
    at_work.on_stripe()
    at_work.pay()
    _complete(story, owner, story.booking(), "2026-12-02T05:40")
    assert _balance(story, JORDAN_WORK.email) == BALANCE

    owner.find_rider(JORDAN.email)
    said = owner.combine(JORDAN_WORK.email)
    # each email earned the 500-Star welcome on its first ride; the owner is told, and decides
    assert said == (f"Combined with {JORDAN_WORK.email}: {STARS.label(BALANCE)} moved here, and future reservations "
                    "with that email collect Stars here. Both emails had earned the welcome bonus, so this rider "
                    "now has two; to keep one per person, take one away under Add or Take Away Stars."), said
    assert _balance(story) == 2 * BALANCE and _balance(story, JORDAN_WORK.email) == 0
    owner.win.snap("rider-combined", full=True)
    assert JORDAN_WORK.email in owner.page.inner_text("main")

    said = owner.correct_email(JORDAN_WORK.email)
    assert said == "That email already has its own account: merge the two instead.", said
    assert owner.correct_email(JORDAN_NEW.email) == ("Email changed. Devices signed in with the old email must sign "
                                                     "in again.")
    jordan.my_stars()
    jordan.sees("Email me a link")
    sent = len(story.mail.messages)
    jordan.ask_for_my_stars(JORDAN_NEW.email)
    jordan.open(story.mail.wait_for("stars_link", JORDAN_NEW.email, after=sent).link("/stars/me"))
    jordan.sees(f"{2 * BALANCE:,}", f"Signed in as {JORDAN_NEW.email} on this device.")


def test_owner_uses_a_riders_stars_when_approving_a_request(story):
    """Before riders can use Stars themselves, the owner can use them on a request. Jordan (with the Stars of a first
    ride) sends a request for a second trip and writes 'Please use my Stars'. The approve form offers as many as the
    fare can take; ticked, the payment link asks for the rest, Stripe charges it, and the Stars left over stay."""
    assert USED, CAN_SPEND
    owner = story.owner()
    owner.stars_on(spend=False, referrals=False)
    jordan, _ = _first_ride(story, owner)
    assert owner.instant() == "Instant booking paused — new reservations come to you for approval."
    jordan.choose(**SECOND_TRIP)
    jordan.details(dropoff="JFK Terminal 4", notes="Please use my Stars")
    jordan.cabin()
    assert jordan.review() == "Send request"
    jordan.send()
    jordan.done()
    b = story.booking()
    assert b["status"] == "requested"
    story.tick()
    offer = " ".join(owner.card(b).split())
    assert (f"Use {STARS.label(USED)} of the rider's {STARS.label(BALANCE)} — they pay {money(PAID)}. Only if they "
            "asked.") in offer, offer
    assert owner.approve(b, use_stars=True) == f"{b['ref']} approved — payment link emailed."
    story.tick()
    story.mail.one("payment_link").says(money(PAID))
    jordan.open(story.mail.one("payment_link").link("/trip/"))
    jordan.pay_from_trip_page()
    assert jordan.on_stripe()["amount"] == money(PAID)
    jordan.pay()
    assert _balance(story) == LEFT
