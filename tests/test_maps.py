"""Exact addresses: Google's road miles and toll estimate for a route (app/services/maps.py), with Google faked."""
from __future__ import annotations

import math
from dataclasses import replace

import pytest

from app.config import get_settings
from app.domain import points, rates
from app.domain.catalog import get_catalog
from app.services import maps

CAT = get_catalog()
P = CAT.places


def money(dollars: int, cents: int, currency: str = "USD") -> dict:
    return {"currencyCode": currency, "units": str(dollars), "nanos": cents * 10_000_000}


def answer(miles: float = 60.0, tolls: dict | None = None) -> dict:
    route = {"distanceMeters": round(miles * maps.METERS_PER_MILE), "duration": "4200s"}
    if tolls is not None:
        route["travelAdvisory"] = {"tollInfo": tolls}
    return {"routes": [route]}


@pytest.fixture
def google(monkeypatch):
    """The Routes API, faked: each request gets google["answer"], and is kept in google["calls"]."""
    state = {"calls": [], "answer": answer(tolls={"estimatedPrice": [money(21, 49)]})}

    def post(url, body, fields):
        state["calls"].append({"url": url, "body": body, "fields": fields})
        return state["answer"]

    monkeypatch.setattr(maps, "_post", post)
    monkeypatch.setattr(maps, "enabled", lambda: True)
    maps.forget()
    yield state
    maps.forget()


def princeton() -> str:
    return points.encode(lat=40.3487, lon=-74.6591, state="NJ", county="mercer", label="Princeton, NJ",
                         key=maps.signing_key())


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
    assert len(google["calls"]) == 1                                        # the same route, remembered
    out, ret = rates.journey(there, P[home], P["jfk"]), rates.journey(back, P["jfk"], P[home])
    assert out.cents == ret.cents and out.tolls_cents == ret.tolls_cents == 2149 and out.road_miles == 60.0
    # Princeton is read around (the Nassau Inn half a mile away, Princeton Junction, Plainsboro, Lawrenceville): the
    # formula on Google's miles x the area's level, plus Google's tolls, kept within the band around the owner's
    # calculator on Google's miles
    level = rates.area_level(there, (P[home], P["jfk"]))
    assert level != rates.shore_factor(there, (P[home], P["jfk"]))
    assert out.cents == rates.up5(rates.in_band(
        there, 60.0, rates.tariff_cents(there, (P[home], P["jfk"]), 60.0, with_shore=False) * level + 2149))


def test_an_address_read_around_only_from_afar_is_about_the_corrected_formula(google):
    town = points.encode(lat=40.8540, lon=-74.8290, state="NJ", county="warren", label="Hackettstown, NJ",
                         key=maps.signing_key())                     # no tested pickup within ten miles
    there, _ = maps.with_routes(CAT, [town, "jfk"])
    assert there.params["road_miles"][(town, "jfk")] == 60.0
    out = rates.journey(there, P[town], P["jfk"])
    nj = CAT.params["tariff"]["nj"]
    level = rates.area_level(there, (P[town], P["jfk"]))
    assert out.cents == rates.up5(rates.in_band(there, 60.0, (nj["base_cents"] + nj["airport_cents"]["jfk"]
                                                              + nj["per_mile_cents"] * 15
                                                              + nj["per_mile_after_cents"] * 45) * level + 2149))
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
