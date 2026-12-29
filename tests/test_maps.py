"""Exact addresses with Google's key set (app/services/maps.py), Google faked: its road miles and toll estimate for a
route, its address search, the town list standing in when Google can't answer (tests/test_towns.py), the day's budget,
and nothing of Google's kept longer than its terms allow."""
from __future__ import annotations

import math
from dataclasses import replace
from datetime import date, timedelta

import httpx
import pytest

from app import main
from app.config import get_settings
from app.db import tx
from app.domain import points, rates, towns
from app.domain.catalog import get_catalog
from app.services import maps, ride_changes
from tests import test_ride_changes as rides

CAT = get_catalog()
P = CAT.places
TODAY = date(2026, 11, 20)


def money(dollars: int, cents: int, currency: str = "USD") -> dict:
    return {"currencyCode": currency, "units": str(dollars), "nanos": cents * 10_000_000}


def answer(miles: float = 60.0, tolls: dict | None = None) -> dict:
    route = {"distanceMeters": round(miles * maps.METERS_PER_MILE), "duration": "4200s"}
    if tolls is not None:
        route["travelAdvisory"] = {"tollInfo": tolls}
    return {"routes": [route]}


@pytest.fixture
def google(monkeypatch):
    """Google, faked: every call gets google["answer"] (None: Google can't be reached), a route to begin with, and is
    kept in google["calls"]."""
    state = {"calls": [], "answer": answer(tolls={"estimatedPrice": [money(21, 49)]})}

    def call(method, url, fields, cents, **asked):
        state["calls"].append({"url": url, "body": asked.get("json"), "fields": fields, "cents": cents})
        return state["answer"]

    monkeypatch.setattr(maps, "_call", call)
    monkeypatch.setattr(maps, "enabled", lambda: True)
    return state


def address(lat: float, lon: float, state: str, county: str, label: str, found: date = TODAY) -> str:
    """An address as Google found it that day."""
    return points.encode(lat=lat, lon=lon, state=state, county=county, label=label, key=maps.signing_key(), found=found)


def princeton(found: date = TODAY) -> str:
    return address(40.3487, -74.6591, "NJ", "mercer", "Princeton, NJ", found)


def test_a_leg_is_measured_in_the_direction_its_crossings_are_paid():
    d = maps.paying_direction
    assert d(P["jfk"], P["mercer"]) == d(P["mercer"], P["jfk"]) == (P["mercer"], P["jfk"])     # east, into New York
    assert d(P["phl"], P["mercer"]) == (P["mercer"], P["phl"])                                 # west, into Pennsylvania
    assert d(P["manhattan"], P["phl"]) == (P["phl"], P["manhattan"])
    assert d(P["fairfield"], P["bergen"]) == (P["bergen"], P["fairfield"])
    assert d(P["essex"], P["mercer"]) == d(P["mercer"], P["essex"])                            # a fixed order


def test_googles_toll_estimate_in_cents():
    advisory = lambda info: {"travelAdvisory": {"tollInfo": info}}                         # noqa: E731
    assert maps.tolls_cents(advisory({"estimatedPrice": [money(16, 79)]})) == 1679
    assert maps.tolls_cents(advisory({"estimatedPrice": [money(0, 79)]})) == 79
    assert maps.tolls_cents({"distanceMeters": 1000}) == 0                    # no toll information: no tolls
    assert maps.tolls_cents(advisory({})) is None                            # tolls Google can't price
    assert maps.tolls_cents(advisory({"estimatedPrice": [money(5, 0, "CAD")]})) is None


def test_an_exact_address_gets_googles_miles_and_tolls_and_one_price_both_ways(google):
    home = princeton()
    there, how = maps.with_routes(CAT, [home, "jfk"])
    assert how == "google" and there.params["route_tolls"][(home, "jfk")] == 2149
    assert there.params["road_miles"][(home, "jfk")] == 60.0
    call = google["calls"][0]
    assert call["body"]["origin"]["location"]["latLng"]["latitude"] == P[home].lat          # from New Jersey
    assert call["body"]["extraComputations"] == ["TOLLS"]
    assert call["body"]["routeModifiers"]["tollPasses"] == maps.TOLL_PASSES
    assert "routes.travelAdvisory.tollInfo" in call["fields"]
    back, _ = maps.with_routes(CAT, ["jfk", home])
    assert google["calls"][1] == call                                       # the same route is asked for the way back
    out, ret = rates.journey(there, P[home], P["jfk"]), rates.journey(back, P["jfk"], P[home])
    assert out.cents == ret.cents and out.tolls_cents == ret.tolls_cents == 2149 and out.road_miles == 60.0
    # Princeton is read around (the Nassau Inn half a mile away, Princeton Junction, Plainsboro, Lawrenceville): the
    # formula on Google's miles x the area's level, plus Google's tolls
    level = rates.area_level(there, (P[home], P["jfk"]))
    assert level != rates.shore_factor(there, (P[home], P["jfk"]))
    assert out.cents == rates.up5(rates.tariff_cents(there, (P[home], P["jfk"]), 60.0, with_shore=False) * level + 2149)


def test_an_address_read_around_only_from_afar_is_about_the_corrected_formula(google):
    town = address(40.8540, -74.8290, "NJ", "warren", "Hackettstown, NJ")      # no tested pickup within ten miles
    there, _ = maps.with_routes(CAT, [town, "jfk"])
    assert there.params["road_miles"][(town, "jfk")] == 60.0
    out = rates.journey(there, P[town], P["jfk"])
    nj = CAT.params["tariff"]["nj"]
    level = rates.area_level(there, (P[town], P["jfk"]))
    assert out.cents == rates.up5((nj["base_cents"] + nj["airport_cents"]["jfk"] + nj["per_mile_cents"] * 15
                                   + nj["per_mile_after_cents"] * 45) * level + 2149)
    # the nearest readings are nearly three spreads away: the formula corrected by JFK trips' average level
    assert level == pytest.approx(math.exp(rates.area_map(CAT).prior[("jfk", "nj")]), rel=0.02)


def test_tolls_google_cannot_price_are_the_crossings(google):
    google["answer"] = answer(tolls={})
    home = princeton()
    cat, how = maps.with_routes(CAT, [home, "jfk"])
    assert how == "google" and (home, "jfk") not in cat.params["route_tolls"]
    assert rates.trip_tolls_cents(cat, (P[home], P["jfk"])) == rates.crossing_tolls_cents(CAT, (P[home], P["jfk"]))
    assert cat.params["road_miles"][(home, "jfk")] == 60.0


def test_with_tolls_switched_off_only_the_miles_are_asked_for(google, monkeypatch):
    monkeypatch.setattr(maps, "get_settings", lambda: replace(get_settings(), maps_tolls=False))
    google["answer"] = answer(miles=58.5)
    home = princeton()
    cat, _ = maps.with_routes(CAT, [home, "jfk"])
    call = google["calls"][0]
    assert "extraComputations" not in call["body"] and "tollInfo" not in call["fields"]
    assert cat.params["road_miles"][(home, "jfk")] == 58.5 and not cat.params["route_tolls"]


def test_catalog_places_and_an_unreachable_google_keep_the_road_model(google):
    assert maps.with_routes(CAT, ["bergen", "jfk"]) == (CAT, "")
    assert not google["calls"]
    google["answer"] = None
    home = princeton()
    cat, how = maps.with_routes(CAT, [home, "jfk"])
    assert how == "model" and (home, "jfk") not in cat.params["road_miles"]
    assert rates.journey(cat, P[home], P["jfk"]) == rates.journey(CAT, P[home], P["jfk"])


def test_a_town_keeps_the_fare_maps_price_with_google_on(google):
    """A town, or an address found only by its town, is priced on the road model like the fare map, not on Google's
    roads: one price for the town whether the key is set or not."""
    town = towns.find(CAT, "Princeton", "NJ", maps.signing_key())["code"]
    assert maps.with_routes(CAT, [town, "jfk"]) == (CAT, "") and not google["calls"]
    cat, how = maps.with_routes(CAT, [town, princeton()])                    # a leg with an exact address is measured
    assert how == "google" and len(google["calls"]) == 1


# ------------------------------------------------------------------ the address search
SESSION = "3f0c2c5e-7c55-4c3a-9a53-0f3d1c1f7a11"


def prediction(place_id: str, main: str, secondary: str, *types: str) -> dict:
    return {"placePrediction": {"placeId": place_id, "types": list(types), "structuredFormat": {
        "mainText": {"text": main}, "secondaryText": {"text": secondary}}}}


def place(address: str, lat: float, lon: float, *types: str, town: str = "", county: str = "", state: str = "NJ",
          country: str = "US") -> dict:
    parts = [("locality", town, town), ("administrative_area_level_2", county, county),
             ("administrative_area_level_1", state, state), ("country", country, country)]
    return {"formattedAddress": address, "location": {"latitude": lat, "longitude": lon}, "types": list(types),
            "addressComponents": [{"longText": long, "shortText": short, "types": [kind]} for kind, long, short in parts
                                  if long]}


def test_googles_addresses_come_after_our_own_airports_and_towns(google):
    google["answer"] = {"suggestions": [
        prediction("place-1", "Montclair", "NJ, USA", "locality", "political"),
        prediction("place-2", "Essex County", "NJ, USA", "administrative_area_level_2", "political"),
        prediction("place-3", "Montclair State University", "Normal Ave, Montclair, NJ", "point_of_interest"),
        prediction("place-4", "Montclair Avenue", "Newark, NJ, USA", "route")]}
    found = maps.suggest(CAT, "montclair", SESSION)
    shown = [(s["main"], "id" in s) for s in found["suggestions"]]
    # Google's own town and county are left out: a town is ours, priced as on the fare map, and a county is no place
    assert shown[0] == ("Montclair, NJ", False) and found["suggestions"][0]["sure"]
    assert shown[-2:] == [("Montclair State University", True), ("Montclair Avenue", True)]
    assert found["note"] == "" and len(shown) <= towns.LIMIT
    google["answer"] = {"suggestions": [
        prediction("place-5", "12 Prospect Avenue", "Montclair, NJ, USA", "street_address")]}
    assert [s["main"] for s in maps.suggest(CAT, "12 Prospect Ave, Montclair", SESSION)["suggestions"]] == [
        "12 Prospect Avenue"]                                                # the address itself, not only its town


@pytest.mark.parametrize("answered", [None, {}, {"suggestions": []}])
def test_the_town_list_answers_when_google_cant(google, answered):
    google["answer"] = answered
    assert maps.suggest(CAT, "12 Prospect Ave, Montclair", SESSION) == towns.search(
        CAT, "12 Prospect Ave, Montclair", maps.signing_key())
    assert maps.suggest(CAT, "12 Prospect Ave", SESSION)["note"] == towns.ADD_TOWN


def test_a_chosen_address_is_its_own_point(google):
    google["answer"] = place("12 Prospect Ave, Montclair, NJ 07042, USA", 40.8210, -74.2150, "street_address",
                              town="Montclair", county="Essex County")
    r = maps.resolve(CAT, "place-6", SESSION, "12 Prospect Avenue, Montclair, NJ, USA", TODAY)
    f = points.fields(r["code"])
    assert (f["lat"], f["lon"], f["county"], f["found"]) == (40.8210, -74.2150, "essex", TODAY)
    assert r["precise"] and r["label"] == "Montclair, NJ" and r["address"] == "12 Prospect Ave, Montclair, NJ 07042"


def test_a_terminal_is_its_airport_and_a_town_is_the_lists(google):
    google["answer"] = place("JFK Terminal 4, Queens, NY 11430, USA", 40.6441, -73.7822, "point_of_interest",
                              "establishment", town="Queens", county="Queens County", state="NY")
    assert maps.resolve(CAT, "place-7", SESSION, "", TODAY)["code"] == "jfk"
    google["answer"] = place("Montclair, NJ, USA", 40.8259, -74.2090, "locality", "political", town="Montclair",
                              county="Essex County")
    town = towns.find(CAT, "Montclair", "NJ", maps.signing_key())
    assert maps.resolve(CAT, "place-8", SESSION, "", TODAY)["code"] == town["code"]


@pytest.mark.parametrize("answer", [
    place("1 Main St, Boston, MA 02129, USA", 42.3730, -71.0630, "street_address", town="Boston", state="MA"),
    place("1 Main St, Buffalo, NY 14203, USA", 42.8780, -78.8770, "street_address", town="Buffalo", state="NY"),
    place("1 King St, Toronto, Canada", 43.6480, -79.3780, "street_address", town="Toronto", state="ON", country="CA")])
def test_an_address_outside_the_area_is_refused_in_words(google, answer):
    google["answer"] = answer
    with pytest.raises(maps.MapsError, match="outside the area we reserve online"):
        maps.resolve(CAT, "place-9", SESSION, "", TODAY)


def test_an_address_google_cant_look_up_is_taken_by_its_town(google):
    google["answer"] = None
    r = maps.resolve(CAT, "place-10", SESSION, "12 Prospect Avenue, Montclair, NJ, USA", TODAY)
    assert r["label"] == "12 Prospect Avenue, Montclair, NJ" == r["address"] and not r["precise"]
    assert not points.is_exact(r["code"])
    with pytest.raises(maps.MapsError, match="Please try again"):
        maps.resolve(CAT, "place-10", SESSION, "", TODAY)


# ------------------------------------------------------------------ the day's budget
def test_a_days_calls_stay_within_the_budget(monkeypatch, caplog):
    sent = []
    monkeypatch.setattr(httpx, "request", lambda *a, **kw: sent.append(a) or httpx.Response(200, json={}))
    monkeypatch.setattr(maps, "get_settings", lambda: replace(get_settings(), google_maps_api_key="a key",
                                                              maps_daily_dollars=0.02))
    monkeypatch.setattr(maps, "_spent", {"day": None, "cents": 0.0, "full": False})
    for _ in range(10):
        assert maps.suggest(CAT, "12 Prospect Ave, Montclair", SESSION)["suggestions"]     # our own towns, all along
    assert len(sent) == 7                                                # 7 searches are 1.98 cents, an 8th passes 2
    assert [r.message for r in caplog.records if "is used up" in r.message] == [
        "Google Maps: the day's $0.02 is used up; our own towns answer until tomorrow"]                     # said once
    maps._spent["day"] -= timedelta(days=1)                                  # the next day
    maps.suggest(CAT, "12 Prospect Ave, Montclair", SESSION)
    assert len(sent) == 8


# ------------------------------------------------------------------ nothing of Google's kept longer than it allows
def stored() -> str:
    """Everything written in the database, as one text."""
    with tx() as conn:
        columns = conn.execute("""SELECT table_name AS t, column_name AS c FROM information_schema.columns WHERE
                                  table_schema = 'public' AND data_type IN ('text', 'jsonb', 'ARRAY')""").fetchall()
        return "\n".join(r["v"] for col in columns for r in conn.execute(
            f"""SELECT "{col['c']}"::text AS v FROM "{col['t']}" WHERE "{col['c']}" IS NOT NULL""").fetchall())


def test_a_quote_keeps_the_price_not_googles_miles_and_tolls(client, google):
    q = client.post("/api/quotes", json={"service": "transfer", "origin": princeton(), "destination": "jfk",
                                         "pickup_local": "2026-11-25T06:30", "passengers": 2, "large_bags": 2}).json()
    assert google["calls"] and q["amount_cents"]
    with tx() as conn:
        kept = conn.execute("SELECT snapshot FROM quotes WHERE id = %s", (q["quote_id"],)).fetchone()["snapshot"]
    assert kept["road_source"] == "google" and kept["amount_cents"] == q["amount_cents"]
    assert kept["road_miles"] is None and kept["tolls_cents"] is None


def test_an_address_found_too_long_ago_is_asked_for_again(client, google, now):
    def quote(days: int):
        return client.post("/api/quotes", json={
            "service": "transfer", "origin": princeton(now.date() - timedelta(days=days)), "destination": "jfk",
            "pickup_local": "2026-11-25T06:30", "passengers": 2, "large_bags": 2})
    assert quote(28).status_code == 200
    late = quote(29)
    assert late.status_code == 422 and "choose the address again" in late.text


def test_googles_points_leave_every_record_and_the_ride_stays_as_it_was(now, gw):
    """A ride between two addresses Google found, with two stops added (one around the corner from the pickup) and a
    second change quoted: four weeks on, each record holds the points of their towns, and the ride keeps its names, its
    price and its next change."""
    home = address(40.8527, -73.9693, "NJ", "bergen", "Fort Lee, NJ")
    lane = address(41.0700, -73.5500, "CT", "fairfield", "Nowhere Hollow, CT")           # a name no list knows
    b, token = rides.confirmed(now, gw, origin=home, destination=lane, pickup="2027-01-20T09:00")
    stops = [{"place": home, "address": "1 Bridge Plaza, Fort Lee"}, *rides.QUEENS_STOP]
    change = rides.quote(b["id"], {"stops": stops}, now)
    ride_changes.confirm(token, change["id"], expected_delta_cents=change["delta_cents"], now=now)
    assert rides.pay_change(gw, b["id"], change["delta_cents"], now) == "change_applied"
    rides.quote(b["id"], {"stops": stops[:1]}, now)
    before = stored()
    assert all(before.count(code) >= 5 for code in (home, lane))
    fare = rides.get(b["id"])["amount_cents"]

    main.sweep_once(now + timedelta(days=28))
    assert home in stored() and lane in stored()                              # Google allows 30 days: still kept
    main.sweep_once(now + timedelta(days=29))
    after = stored()
    assert "px." not in after and home not in after and lane not in after
    fort_lee = towns.find(CAT, "Fort Lee", "NJ", maps.signing_key())["code"]
    ride = rides.get(b["id"])
    assert ride["amount_cents"] == fare and P[ride["dropoff_place"]].short == "Nowhere Hollow, CT"
    assert (P[ride["dropoff_place"]].lat, P[ride["dropoff_place"]].lon) == (P["fairfield"].lat, P["fairfield"].lon)
    assert after.count(fort_lee) == before.count(home)
    # the same place with a door to ring at is no other route: it costs nothing more
    door = {"place": ride["dropoff_place"], "address": "The Gate House, Nowhere Hollow, CT"}
    assert rides.quote(b["id"], {"dropoff": door}, now + timedelta(days=29))["delta_cents"] == 0
