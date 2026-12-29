"""The address box without Google: the town, ZIP code or airport in what a rider types (app/domain/towns.py), and the
quote it leads to. That a typed town costs what the fare map shows: tests/test_one_price.py. With Google's key set:
tests/test_maps.py."""
from __future__ import annotations

from datetime import date

import pytest

import data
from app.domain import points, towns
from app.domain.catalog import get_catalog

CAT = get_catalog()
KEY = points.signing_key("test")


def search(text: str) -> dict:
    return towns.search(CAT, text, KEY)


def names(text: str) -> list[str]:
    return [s["main"] for s in search(text)["suggestions"]]


def meant(text: str) -> str | None:
    """The place the text means without asking, as the box shows it, or None."""
    return next((s["main"] for s in search(text)["suggestions"] if s["sure"]), None)


# ------------------------------------------------------------------ what a text means
@pytest.mark.parametrize("typed, place", [
    # a whole address, however it is written
    ("12 Prospect Ave, Montclair, NJ 07042", "12 Prospect Ave, Montclair, NJ 07042"),
    ("12 Prospect Ave Montclair NJ", "12 Prospect Ave, Montclair, NJ"),
    ("12 prospect ave montclair", "12 Prospect Ave, Montclair, NJ"),
    ("12 Prospect Ave, Montclair, NJ, USA", "12 Prospect Ave, Montclair, NJ"),
    ("48 Main St, Katonah NY 10536-1234", "48 Main St, Katonah, NY 10536"),
    ("8 Elm Ct, Greenwich CT", "8 Elm Ct, Greenwich, CT"),                    # Ct the street, CT the state
    ("350 5th Ave, New York, NY 10118", "350 5th Ave, New York, NY 10118"),
    ("350 5th Ave, New York", "350 5th Ave, New York, NY"),                    # the city, not the state
    ("41-17 Main St, Flushing", "41-17 Main St, Flushing, NY"),
    ("1500 Market St, Philadelphia", "1500 Market St, Philadelphia, PA"),
    ("3000 Kennedy Blvd, Jersey City", "3000 Kennedy Blvd, Jersey City, NJ"),  # a street, not the airport
    ("Hilton Short Hills", "Hilton, Short Hills, NJ"),
    # a town alone, with its short forms, or a ZIP code
    ("montclair", "Montclair, NJ"), ("Montclair Township", "Montclair, NJ"),
    ("Mt. Kisco", "Mount Kisco, NY"), ("Ft Lee", "Fort Lee, NJ"), ("E Hampton", "East Hampton, NY"),
    ("St James NY", "Saint James, NY"), ("ho-ho-kus", "Ho-Ho-Kus, NJ"), ("Red Bank, N.J.", "Red Bank, NJ"),
    ("Greenwich", "Greenwich, CT"),                                            # not New Jersey's hamlet
    ("07042", "Montclair, NJ 07042"), ("06830", "Greenwich, CT 06830"),
    # New York City, its boroughs and neighbourhoods
    ("nyc", "Manhattan"), ("new york", "Manhattan"), ("Brooklyn", "Brooklyn"), ("soho", "SoHo, NY"),
    ("Park Slope, Brooklyn", "Park Slope, NY"), ("Flushing, Queens", "Flushing, NY"),
    # airports by any of their names, with the terminal
    ("JFK", "JFK International"), ("jfk terminal 4", "JFK International"), ("Kennedy Airport", "JFK International"),
    ("Newark Airport Terminal C", "Newark Liberty International (EWR)"), ("la guardia", "LaGuardia (LGA)"),
    ("Westchester airport", "Westchester County (HPN)"), ("Teterboro", CAT.places["teb"].name),
])
def test_a_text_that_names_its_place_is_taken_as_it(typed, place):
    assert meant(typed) == place
    assert search(typed)["note"] == ""


@pytest.mark.parametrize("typed, offered", [
    ("mont", "Montclair, NJ"), ("short hi", "Short Hills, NJ"),
    ("12 Prospect Ave mont", "12 Prospect Ave, Montclair, NJ"),
    ("newark", "Newark, NJ"),                              # the city or its airport
    ("Fairfield", "Fairfield, CT"), ("washington township", "Washington Township, NJ"),       # several of the name
    ("greenwhich", "Greenwich, CT"),                       # nearly spelled so
    ("12 Main St, Essex", "12 Main St, Essex, CT"),        # the town in Connecticut, or New Jersey's county
])
def test_a_text_that_can_mean_more_is_offered_not_taken(typed, offered):
    assert offered in names(typed) and meant(typed) is None
    assert len(names(typed)) <= towns.LIMIT


def test_newark_offers_the_city_and_the_airport():
    assert names("newark")[:2] == ["Newark, NJ", CAT.places["ewr"].name]


@pytest.mark.parametrize("typed", ["12 Prospect Ave", "12 Prospect", "8 Elm Ct", "Plaza Hotel", "new jersey",
                                   "12 Main St, Bergen County", "12 Main St, Hamptons"])
def test_an_address_without_its_town_is_asked_for_it(typed):
    assert search(typed) == {"suggestions": [], "note": towns.ADD_TOWN}


@pytest.mark.parametrize("typed", ["Boston, MA", "Los Angeles", "Albany, NY", "350 Main St, Rochester NY", "02116",
                                   "1 Main St, Allentown, PA"])
def test_a_place_we_dont_serve_is_said_to_be_far(typed):
    assert search(typed) == {"suggestions": [], "note": towns.FAR_AWAY}


@pytest.mark.parametrize("typed", ["", " ", ",", "-", "1", "a" * 120, "🙂 🙂", "12345678901234567890", "\u0000",
                                   "' OR 1=1 --", "St St St St St St St", "07042 07042", "NJ", "NJ 07042 JFK",
                                   "at at at", "0" * 5])
def test_any_text_gets_an_answer(typed):
    found = search(typed)
    assert set(found) == {"suggestions", "note"} and len(found["suggestions"]) <= towns.LIMIT


# ------------------------------------------------------------------ counties and regions are not places to price
@pytest.mark.parametrize("area", [p["code"] for p in data.PLACES if p["kind"] == "area"])
def test_a_county_is_offered_by_its_towns(area):
    """A county's name offers towns in it, the owner's list (data.PLACES "towns"), and takes none of them."""
    p = CAT.places[area]
    typed = "the hamptons" if area == "hamptons" else p.name.split("(")[0].split(",")[0]
    found = search(f"{typed}, {p.state}" if area != "hamptons" else typed)
    assert found["note"] == towns.ADD_TOWN and not any(s["sure"] for s in found["suggestions"])
    counties = {points.fields(s["code"])["county"] for s in found["suggestions"]}
    assert len(found["suggestions"]) >= 3 and counties == {"suffolk" if area == "hamptons" else area}, found


@pytest.mark.parametrize("region, town", [("Long Island", "Garden City, NY"), ("hudson valley", "Newburgh, NY"),
                                          ("hamptons", "Southampton, NY"), ("bergen", "Hackensack, NJ")])
def test_a_region_is_offered_by_its_towns(region, town):
    assert names(region)[0] == town and meant(region) is None and search(region)["note"] == towns.ADD_TOWN


# ------------------------------------------------------------------ the address and the code that go with it
def test_the_address_is_kept_for_the_reservation_only_when_one_is_typed():
    address = lambda text: search(text)["suggestions"][0]["address"]                         # noqa: E731
    assert address("12 prospect ave, montclair") == "12 Prospect Ave, Montclair, NJ"
    assert address("Montclair") == "" == address("manhattan") == address("07042")       # the street is still missing
    assert address("jfk terminal 4") == "JFK International, Terminal 4" and address("jfk") == "JFK International"
    assert address("teterboro") == ""                                                        # which terminal (FBO)?


def test_places_the_pages_price_as_a_whole_keep_their_own_code():
    code = lambda text: search(text)["suggestions"][0]["code"]                               # noqa: E731
    assert [code(t) for t in ("jfk", "350 5th Ave, New York", "Brooklyn", "Philadelphia", "JFK 11430")] == [
        "jfk", "manhattan", "brooklyn", "philadelphia", "jfk"]


def test_a_towns_code_is_signed_says_where_it_is_and_that_it_is_a_town():
    code = search("12 Prospect Ave, Montclair, NJ")["suggestions"][0]["code"]
    assert points.verify(code, KEY) and not points.verify(code, points.signing_key("another"))
    f = points.fields(code)
    assert (f["state"], f["county"], f["label"], f["found"]) == ("NJ", "essex", "Montclair, NJ", None)
    assert not points.is_exact(code) and CAT.places[code].short == "Montclair, NJ"
    exact = points.encode(lat=40.8259, lon=-74.2090, state="NJ", county="essex", label="Montclair, NJ", key=KEY,
                          found=date(2026, 12, 28))
    assert points.is_exact(exact) and not points.is_exact("jfk")
    assert points.verify(exact, KEY) and not points.verify("pt" + exact[2:], KEY)           # an address isn't a town


def test_the_list_covers_every_county_of_the_three_states():
    counties = {(t.state, t.county) for t in towns.towns()}
    assert {s: sum(st == s for st, _ in counties) for s in ("NJ", "CT")} == {"NJ": 21, "CT": 8}
    assert {"Nassau", "Suffolk", "Westchester", "Rockland", "Putnam", "Orange", "Dutchess", "Ulster", "New York",
            "Kings", "Queens", "Bronx", "Richmond"} <= {c for s, c in counties if s == "NY"}
    assert all(points.served(t.state, t.lat, t.lon) for t in towns.towns())


# ------------------------------------------------------------------ from the box to the reservation, over HTTP
SESSION = "3f0c2c5e-7c55-4c3a-9a53-0f3d1c1f7a11"


def test_a_typed_address_is_quoted_and_booked(client):
    r = client.post("/api/places/suggest", json={"text": "12 Prospect Ave, Montclair", "session": SESSION})
    assert r.status_code == 200
    home, = r.json()["suggestions"]
    assert home["sure"] and home["address"] == "12 Prospect Ave, Montclair, NJ"
    body = {"service": "transfer", "origin": home["code"], "destination": "jfk", "pickup_local": "2026-11-25T06:30",
            "passengers": 2, "large_bags": 2}
    slots = client.post("/api/slots", json={"service": "transfer", "origin": home["code"], "destination": "jfk",
                                            "date": "2026-11-25"})
    assert slots.status_code == 200 and slots.json()["slots"]
    q = client.post("/api/quotes", json=body).json()
    assert q["bookable"] and q["route"]["origin"] == "Montclair, NJ", q
    moved = points.encode(lat=40.70, lon=-74.10, state="NJ", county="hudson", label="Montclair, NJ", key=KEY)
    refused = client.post("/api/quotes", json={**body, "origin": moved})                      # not signed by this server
    assert refused.status_code == 422 and "choose the address again" in refused.text


def test_a_town_of_the_fare_map_is_found_by_name(client):
    r = client.get("/api/places/town", params={"name": "Montclair", "state": "NJ"})
    assert r.status_code == 200 and r.json()["label"] == "Montclair, NJ"
    assert r.json()["code"] == client.post("/api/places/suggest", json={"text": "Montclair", "session": SESSION}
                                           ).json()["suggestions"][0]["code"]
    assert client.get("/api/places/town", params={"name": "Atlantis", "state": "NJ"}).status_code == 404


def test_the_terms_credit_the_list_and_google_is_named_only_with_its_key(client, monkeypatch):
    from app.services import maps

    assert "GeoNames" in client.get("/terms").text
    assert "Google Maps" not in client.get("/terms").text + client.get("/privacy").text
    monkeypatch.setattr(maps, "enabled", lambda: True)
    assert "Google Maps" in client.get("/terms").text and "Google Maps" in client.get("/privacy").text
