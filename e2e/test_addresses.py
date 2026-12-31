"""The address box: Pickup and Destination take an address, a town, a ZIP code or an airport, as a rider types it. The
site finds the town in it (app/domain/towns.py; with Google's key, Google finds the address: tests/test_maps.py) and
prices from there. The other stories type into it too (actors.Rider.address)."""
from __future__ import annotations

import contextlib
import json
from dataclasses import replace

import pytest
from playwright.sync_api import expect

from app.domain import points, rates
from app.services import maps
from e2e.fares import CAT, KEY, listed, money, offered, quoted, shown
from e2e.stage import HOME, JORDAN, SAM

ASK = "Add the town or ZIP code."


def _type(rider, end: str, text: str) -> None:
    """Type in the box key by key, as a person does, without moving on."""
    rider.page.locator(f"#q-{end}-addr").click()
    rider.page.keyboard.type(text, delay=15)


def _says(rider, end: str, text: str) -> None:
    """The line under the box."""
    expect(rider.page.locator(f"#q-{end}-addr-says")).to_have_text(text)


def _matches(rider, end: str):
    """The list under the box while it is open: the matches to choose from."""
    return rider.page.locator(f"#q-{end}-addr-list li").locator("visible=true")


def _price(rider, date: str = "2026-11-25", local: str = "2026-11-25T14:00") -> str:
    """With the journey filled in: the day, a time, and the price the card then shows."""
    p = rider.page
    p.fill("#q-date", date)
    p.dispatch_event("#q-date", "change")
    return rider.pick(local)


def test_an_address_typed_on_a_phone(story):
    """Sam types their street on a phone. Without a town the card can't tell where it is, and says what to add. As the
    town is typed the list offers it, and a tap takes the address; 'JFK terminal 4' is taken by itself when Sam moves
    on. The price is Montclair's, and both addresses are already in the reservation, so nothing is typed twice: the
    trip and the receipt carry them as chosen."""
    sam = story.rider(SAM, device="phone")
    p = sam.page
    sam.open_card()
    expect(p.locator("#q-from-addr")).to_have_attribute("placeholder", "Address, town or airport")
    expect(p.locator("#q-from")).to_be_hidden()                       # the old list of areas is only a fallback
    _type(sam, "from", "12 prospect ave")
    expect(p.locator(".addr-note").locator("visible=true")).to_have_text(ASK)
    p.locator("#q-to-addr").tap()                                     # the note never covers the next box
    _says(sam, "from", ASK)
    p.fill("#q-from-addr", "")
    _type(sam, "from", "12 prospect ave, mont")
    expect(_matches(sam, "from").first).to_contain_text("12 Prospect Ave, Montclair, NJ")
    sam.win.snap("typing-an-address")
    _matches(sam, "from").first.tap()
    expect(p.locator("#q-from-addr")).to_have_value("12 Prospect Ave, Montclair, NJ")
    expect(_matches(sam, "from")).to_have_count(0)
    sam.address("to", "JFK terminal 4")
    expect(p.locator("#q-to-addr")).to_have_value("JFK International, Terminal 4")
    fare = quoted("Montclair, NJ", "jfk")
    assert _price(sam) == shown(fare)
    assert p.inner_text("#r-was") == shown(listed("Montclair, NJ", "jfk"))
    sam.win.snap("priced-from-the-address")
    sam.details()
    form = p.locator("#book-form")
    assert (form.locator("[name=pickup_address]").input_value(), form.locator("[name=dropoff_address]").input_value()) \
        == ("12 Prospect Ave, Montclair, NJ", "JFK International, Terminal 4")
    sam.cabin()
    sam.review()
    sam.send()
    assert sam.on_stripe()["amount"] == money(fare)
    sam.pay()
    b = story.booking()
    assert b["pickup_address"] == "12 Prospect Ave, Montclair, NJ" and b["amount_cents"] == fare
    story.tick()
    story.mail.one("confirmed", SAM.email).says("12 Prospect Ave, Montclair, NJ", "JFK International, Terminal 4")


def test_places_that_need_a_choice(story):
    """Typing on a computer. 'Newark' is a city and an airport, so the box asks which: the arrow keys and Enter choose.
    'Fairfield' is a town in two states: moving on without choosing says so. A county is no place to be collected: the
    box offers its towns and takes none by itself. Reserve pressed at once after typing waits for the answer; a letter
    changed in a chosen address asks again; and somewhere the car doesn't go is said plainly."""
    jordan = story.rider()
    p, says = jordan.page, jordan.page.locator("#q-err")
    reserve, box, code = p.locator("#quote-form button[type=submit]"), p.locator("#q-from-addr"), p.locator("#q-from")
    jordan.open_card()
    _type(jordan, "from", "newark")
    expect(_matches(jordan, "from").nth(1)).to_contain_text("Newark Liberty International (EWR)")
    box.press("ArrowDown")
    box.press("ArrowDown")
    jordan.win.snap("newark-the-city-or-the-airport")
    box.press("Enter")
    expect(code).to_have_value("ewr")
    box.fill("fairfield")
    box.press("Tab")
    _says(jordan, "from", "Choose a match from the list.")
    expect(code).to_have_value("")
    box.fill("bergen county")
    expect(_matches(jordan, "from").first).to_contain_text("Hackensack, NJ")
    box.press("Enter")
    reserve.click()
    expect(says).to_have_text(ASK)
    expect(code).to_have_value("")
    box.fill(HOME)
    reserve.click()                                                   # before the answer is there
    expect(box).to_have_value(HOME)
    expect(code).not_to_have_value("")
    expect(says).to_be_hidden()
    box.press("End")
    box.press("Backspace")
    expect(code).to_have_value("")
    box.fill("1 Main St, Boston, MA")
    box.press("Tab")
    _says(jordan, "from", "That is outside the area we reserve online. Please contact us to arrange it.")
    assert not story.stage.all("SELECT 1 FROM quotes"), "nothing was priced"


def test_a_terminal_typed_with_the_airport(story):
    """Jordan lands at JFK's Terminal 4 and types it with the airport, on the way to SoHo. The reservation opens with the
    terminal already chosen; a terminal Jordan changes there stays changed, and only the street in SoHo is missing."""
    jordan = story.rider()
    form, terminal = jordan.page.locator("#book-form"), jordan.page.locator("#book-form select[name=terminal]")
    jordan.choose(origin="jfk terminal 4", destination="soho", local="2026-11-25T14:00")
    jordan.page.click("#r-book")
    expect(terminal).to_have_value("Terminal 4")
    expect(form.locator("[name=pickup_address]")).to_have_value("JFK International, Terminal 4")
    expect(form.locator("[name=dropoff_address]")).to_have_value("")
    jordan.win.snap("the-terminal-is-chosen")
    terminal.select_option("Terminal 8")
    jordan.page.click("#book .x")
    jordan.page.click("#r-book")
    expect(terminal).to_have_value("Terminal 8")


def test_journeys_that_name_a_county_and_a_town_of_the_price_map(story):
    """A popular journey on the New Jersey page starts in a county: the card opens with the airport filled in and asks where
    in the county. A town chosen on the price map is filled in, and costs what the map says; its street is asked for with
    the reservation. A link that names an airport opens on it, and one that names a county asks where in it."""
    jordan = story.rider()
    p = jordan.page
    jordan.open("/nj-limo-service")
    p.locator("a.jr[data-from='essex'][data-to='jfk']").first.click()
    expect(p.locator("#q-to-addr")).to_have_value("JFK International")
    expect(p.locator("#q-from-addr")).to_have_attribute("placeholder", "Address or town in Essex County")
    expect(p.locator("#q-from")).to_have_value("")
    jordan.open("/pricing")
    p.locator("#pm-list button", has_text="Princeton").first.click()
    link = p.locator("#pm-pop a.go[data-town=Princeton]").first
    fare = p.locator("#pm-pop [aria-checked=true] b").inner_text()
    jordan.win.snap("a-town-of-the-price-map")
    link.click()
    expect(p.locator("#q-from-addr")).to_have_value("Princeton, NJ")
    destination = p.locator("#q-to").input_value()
    assert _price(jordan) == fare == shown(quoted("Princeton, NJ", destination))
    p.click("#r-book")
    expect(p.locator("#book-form [name=pickup_address]")).to_have_value("")
    jordan.open("/?from=teb&to=manhattan")
    expect(p.locator("#q-from")).to_have_value("teb")
    expect(p.locator("#q-to")).to_have_value("manhattan")
    jordan.open("/?from=bergen&to=jfk")
    expect(p.locator("#q-from-addr")).to_have_attribute("placeholder", "Address or town in Bergen County")


# A hotel as Google knows it (its search, the place itself, and the road from there to JFK).
HOTEL = {"name": "The Palisade House Hotel", "street": "100 Main Street", "town": "Fort Lee",
         "lat": 40.8509, "lon": -73.9701, "miles": 21.4, "tolls": 2149}
HOTEL_ADDRESS = "100 Main Street, Fort Lee, NJ 07024"


@pytest.mark.parametrize("device", ["desktop", "phone"])
def test_the_party_sets_the_price(story, device):
    """On the price map Jordan looks at Princeton to JFK for 1-2 guests, then for 3-6: the choice above the map and the
    one on the town's card are the same one, and the map, the list and the card always agree. Reserving from the card
    brings the party along: three guests at the standard fare. Back in the form, two guests pay the Solo & Couples Rate,
    and the card says whom it covers and what a larger party pays."""
    town, jordan = "Princeton, NJ", story.rider(device=device)
    p = jordan.page
    small, standard = (shown(quoted(town, "jfk", small_party=x)) for x in (True, False))
    assert small != standard, "Princeton to JFK costs a small party less"
    jordan.open("/pricing")
    p.locator(".pm-bar [data-to=jfk]").click()
    pin, row = p.locator(".pin", has_text="Princeton").locator(".pr"), p.locator("#pm-list tr", has_text="Princeton")
    expect(pin).to_have_text(small)
    expect(row.locator("td b")).to_have_text([small, standard])
    p.locator(".pm-bar [data-party=standard]").click()
    expect(pin).to_have_text(standard)
    expect(row.locator("td.on b")).to_have_text(standard)
    row.click()
    card = p.locator("#pm-pop")
    expect(card.locator("[aria-checked=true] b")).to_have_text(standard)
    card.locator("[data-party=small]").click()
    expect(p.locator(".pm-bar [data-party=small]")).to_have_attribute("aria-checked", "true")
    expect(pin).to_have_text(small)
    card.locator("[data-party=standard]").click()
    jordan.win.snap("a-towns-card-for-each-party")
    card.locator("a.go").click()
    expect(p.locator("#q-pax")).to_have_text("3")
    assert _price(jordan) == standard and not p.is_visible("#r-rate")
    p.click("#r-edit")
    p.locator("[data-stepper]", has=p.locator("#q-pax")).locator("[data-step='-1']").click()
    expect(p.locator("#q-pax")).to_have_text("2")
    assert _price(jordan) == small
    assert p.inner_text("#r-rate") == (f"Solo & Couples Rate. For 1–2 guests with up to 2 large bags. {standard} for "
                                       "3–6 guests.")


@contextlib.contextmanager
def _google(stage):
    """The site with a Google key, and Google simulated: it finds the hotel, and measures any road. Setting "answers"
    to False is Google out of reach (or the day's limit used up). "calls" keeps what it was asked."""
    google = {"answers": True, "calls": []}

    def call(method, url, fields, cents, **asked):
        google["calls"].append(url)
        if not google["answers"]:
            return None
        if url == maps.AUTOCOMPLETE_URL:
            found = "palisade house" in asked["json"]["input"].lower()
            return {"suggestions": [{"placePrediction": {
                "placeId": "the-hotel", "types": ["lodging", "point_of_interest", "establishment"], "structuredFormat": {
                    "mainText": {"text": HOTEL["name"]},
                    "secondaryText": {"text": f"{HOTEL['street']}, {HOTEL['town']}, NJ, USA"}}}}] if found else []}
        if url == maps.ROUTES_URL:
            return {"routes": [{"distanceMeters": round(HOTEL["miles"] * maps.METERS_PER_MILE), "duration": "2700s",
                                "travelAdvisory": {"tollInfo": {"estimatedPrice": [
                                    {"currencyCode": "USD", "units": str(HOTEL["tolls"] // 100),
                                     "nanos": HOTEL["tolls"] % 100 * 10_000_000}]}}}]}
        part = lambda text, short, kind: {"longText": text, "shortText": short, "types": [kind]}       # noqa: E731
        return {"formattedAddress": f"{HOTEL_ADDRESS}, USA", "types": ["lodging", "point_of_interest", "establishment"],
                "location": {"latitude": HOTEL["lat"], "longitude": HOTEL["lon"]},
                "addressComponents": [part(HOTEL["town"], HOTEL["town"], "locality"),
                                      part("Bergen County", "Bergen County", "administrative_area_level_2"),
                                      part("New Jersey", "NJ", "administrative_area_level_1"),
                                      part("United States", "US", "country")]}

    real = maps._call
    with stage.settings(GOOGLE_MAPS_API_KEY="simulated"):
        maps._call = call
        try:
            yield google
        finally:
            maps._call = real


def _hotel_fare() -> int:
    """What the card asks from the hotel's door to JFK: the formula on Google's miles and tolls."""
    door = points.encode(lat=HOTEL["lat"], lon=HOTEL["lon"], state="NJ", county="bergen", label="Fort Lee, NJ", key=KEY)
    measured = replace(CAT, params={**CAT.params,
                                    "road_miles": {**CAT.params.get("road_miles", {}), (door, "jfk"): HOTEL["miles"]},
                                    "route_tolls": {(door, "jfk"): HOTEL["tolls"]}})
    return offered(rates.regular_cents(measured, rates.journey(measured, CAT.places[door], CAT.places["jfk"]).cents))


def test_an_address_found_by_google(story):
    """The owner has added the Google key. Jordan types a hotel's name, which the site's own list doesn't know: Google
    finds it, credited under the list, and choosing it fills in the full address, priced on the road from its door.
    Then Google stops answering, and the site's own towns serve the next address, so nothing is lost but the
    completion of street names."""
    with _google(story.stage) as google:
        jordan = story.rider()
        p = jordan.page
        jordan.open_card()
        _type(jordan, "from", "palisade house hot")
        expect(_matches(jordan, "from")).to_have_count(1)
        expect(_matches(jordan, "from")).to_contain_text(HOTEL["name"])
        expect(p.locator(".addr-by").locator("visible=true")).to_have_text("Google Maps")
        jordan.win.snap("found-by-google")
        _matches(jordan, "from").click()
        expect(p.locator("#q-from-addr")).to_have_value(HOTEL_ADDRESS)
        jordan.address("to", "jfk")
        assert _price(jordan) == shown(_hotel_fare()), "the price is the hotel's own, not the middle of its county"
        assert maps.ROUTES_URL in google["calls"]
        expect(p.locator("#r-route")).to_contain_text("Fort Lee, NJ")
        p.click("#r-book")
        expect(p.locator("#book-form [name=pickup_address]")).to_have_value(HOTEL_ADDRESS)
        p.click("#book .x")

        google["answers"] = False
        jordan.open_card("/pricing")
        _type(jordan, "from", "12 prospect ave, montc")
        expect(_matches(jordan, "from").first).to_contain_text("12 Prospect Ave, Montclair, NJ")
        expect(p.locator(".addr-by").locator("visible=true")).to_have_count(0)
        _matches(jordan, "from").first.click()
        jordan.address("to", "jfk")
        assert _price(jordan) == shown(quoted("Montclair, NJ", "jfk"))


def test_the_area_list_stands_in_when_addresses_cant_be_looked_up(story):
    """The address search stops answering while Jordan types. The card says so and shows the list of areas instead;
    Jordan chooses one and is quoted its price."""
    jordan = story.rider()
    p = jordan.page
    p.route("**/api/places/suggest", lambda r: r.fulfill(status=503, content_type="application/json",
                                                         body=json.dumps({"error": {"message": "down"}})))
    jordan.open_card()
    with jordan.win.expecting(503):
        for end, typed, area in (("from", "Hackensack", "bergen"), ("to", "JFK", "jfk")):
            p.fill(f"#q-{end}-addr", typed)
            _says(jordan, end, "We can’t look up addresses right now. Choose your area below.")
            jordan.win.look()
            p.select_option(f"#q-{end}", area)
    jordan.win.snap("the-area-list-instead")
    assert _price(jordan) == shown(quoted("bergen", "jfk"))
