"""The Solo & Couples Rate (data.PRICING["small_party"], docs/PRICE-CHANGES.md): point to point, 1–2 guests with up to 2
large bags pay halfway between Uber's sedan and our standard fare. One fact, the standard fare kept beside the fare,
carries it from the quote to the booking, the emails, the trip page, the dashboard and a later change of the ride.
"""
from __future__ import annotations

from urllib.parse import urlsplit

import pytest

import data
import landing_pages
from app.domain import pricing, rates
from app.domain import ride_changes as rc
from app.domain.catalog import get_catalog
from app.services import notifications, ride_changes
from marketing import fare_map, landing, page as site, prices, seo
from tests.helpers import quote
from tests.test_ride_changes import QUEENS_STOP, RULES, confirmed, get, mail, pay_change, transfer
from tests.test_ride_changes import quote as change_quote

NAME = data.PRICING["small_party"]["name"]


def fares(cat, a: str, b: str) -> tuple[int, int]:
    """(a small party's price, the standard price) of a journey between two places, before the launch offer."""
    est = rates.journey(cat, cat.places[a], cat.places[b])
    return est.small_party_cents, est.cents


@pytest.fixture
def switched_off(monkeypatch):
    monkeypatch.setitem(data.PRICING, "small_party", None)
    get_catalog.cache_clear()
    yield get_catalog()
    monkeypatch.undo()
    get_catalog.cache_clear()


# ------------------------------------------------------------------ the rule
def test_the_price_is_halfway_between_ubers_sedan_and_our_own():
    """On every journey: halfway between 85% of Uber's SUV price (tolls included) and our price, up to the next $5;
    never above our price, never under the minimum fare."""
    cat = get_catalog()
    ratio, least = cat.params["small_party"]["uber_sedan_ratio"], rates.minimum_cents(cat)
    cheaper = 0
    for a in cat.places:
        for b in cat.places:
            if a == b:
                continue
            ends = (cat.places[a], cat.places[b])
            small, standard = fares(cat, a, b)
            uber = rates.uber_fare_cents(cat, ends, rates.route_road_miles(cat, ends)) + rates.trip_tolls_cents(cat, ends)
            halfway = (ratio * uber + standard) / 2
            assert small % 500 == 0 and least <= small <= standard, (a, b)
            assert small == standard or small == least or halfway <= small < halfway + 500, (a, b)
            cheaper += small < standard
    assert cheaper > 500                                    # most journeys: only those at the minimum fare are equal
    assert fares(cat, "manhattan", "lga") == (least, least)


def test_the_suburbs_save_more_where_our_price_carries_the_premium():
    """About 7% in New Jersey, about 15% on Long Island, in Westchester and in Connecticut, where the standard fare
    stands further above Uber's."""
    cat = get_catalog()
    def saved(a, b):
        small, standard = fares(cat, a, b)
        return 1 - small / standard
    for a in ("bergen", "morris", "mercer"):
        assert .03 < saved(a, "jfk") < .12, a
    for a in ("suffolk", "westchester", "fairfield"):
        assert .10 < saved(a, "jfk") < .20, a


@pytest.mark.parametrize("guests, bags, small", [(1, 0, True), (2, 2, True), (2, 3, False), (3, 0, False), (6, 4, False)])
def test_who_travels_at_it(guests, bags, small):
    """1–2 guests with up to 2 large bags; carry-ons don't count. Everyone else pays the standard fare."""
    cat = get_catalog()
    assert pricing.fits_small_party(cat, guests, bags) is small


def test_the_quote_carries_the_standard_fare_beside_it(now):
    """Two guests: the lower fare, the standard fare of the same ride, and the words for both. Three guests, or by the
    hour: the standard price and nothing to say. A journey at the minimum fare: the same price, nothing to say."""
    two, three = quote(now, passengers=2), quote(now, passengers=3)
    assert two["amount_cents"] < three["amount_cents"] and three["rate"] is None
    assert two["rate"] == {"name": NAME, "detail": "For 1–2 guests with up to 2 large bags. "
                                                   f"${three['amount_cents'] // 100} for 3–6 guests."}
    assert quote(now, passengers=2, bags=2, carry_ons=3)["amount_cents"] == two["amount_cents"]
    city = [quote(now, origin="manhattan", destination="lga", passengers=n) for n in (2, 3)]
    assert city[0]["amount_cents"] == city[1]["amount_cents"] and city[0]["rate"] is None
    hours = [quote(now, service="hourly", origin="manhattan", hours=3, passengers=n) for n in (2, 3)]
    assert hours[0]["amount_cents"] == hours[1]["amount_cents"] and hours[0]["rate"] is None


# ------------------------------------------------------------------ after the quote
def test_the_booking_and_everyone_who_reads_it_know_the_rate(now, gw, client, admin):
    """The standard fare is kept with the booking; the rider's and the owner's emails, the trip page and the dashboard
    say the rate and what a larger party pays. A party of three has none of it."""
    b, token = confirmed(now, gw, passengers=2)
    note = pricing.small_party_note(get_catalog(), b["fare_cents"], b["standard_cents"])
    assert b["standard_cents"] == quote(now, passengers=3)["amount_cents"] > b["fare_cents"] and note
    words = f"{NAME}. {note['detail']}"
    for kind in ("confirmed", "owner_confirmed"):
        assert words in mail(b["id"], kind)["body_text"], kind
    escaped = words.replace("&", "&amp;")
    assert escaped in client.get(urlsplit(notifications.trip_url(b["id"])).path).text
    assert escaped in admin.get("/admin").text

    three, _ = confirmed(now, gw, passengers=3, pickup="2026-11-26T06:30")
    assert three["standard_cents"] is None and three["fare_cents"] == b["standard_cents"]
    assert "Rate:" not in mail(three["id"], "confirmed")["body_text"]


def test_a_changed_ride_keeps_the_rate_it_was_booked_at(now, gw):
    """Both versions of a ride booked at the rate are priced at it, and its standard fare moves by the standard price's
    own difference: after the change both are what reserving the changed ride new costs. A ride at the standard fare
    moves by the standard difference, as before."""
    cat = get_catalog()
    before, after = transfer("bergen", "jfk"), transfer("bergen", "jfk", [("queens", "41-17 Main St")])
    route = ["bergen", "queens", "jfk"]
    small, standard = (rc.fresh(cat, ["bergen", "jfk"], now, small_party=x) for x in (True, False))
    def change(fare, std):
        return rc.price(cat, RULES, before, after, fare_cents=fare, standard_cents=std, courtesy_available=False, now=now)
    at_rate, at_standard = change(small, standard), change(standard, None)
    assert at_rate.new_cents == rc.fresh(cat, route, now, small_party=True)
    assert at_rate.standard_cents == at_standard.new_cents == rc.fresh(cat, route, now)
    assert at_standard.standard_cents is None and at_rate.new_cents < at_standard.new_cents
    same = rc.price(cat, RULES, before, before, fare_cents=small, standard_cents=standard, courtesy_available=True, now=now)
    assert (same.delta_cents, same.standard_cents) == (0, standard)

    b, _ = confirmed(now, gw, passengers=2)
    asked = change_quote(b["id"], {"stops": QUEENS_STOP}, now)
    assert asked["delta_cents"] == at_rate.delta_cents > 0


def test_a_paid_change_moves_the_kept_standard_fare(now, gw):
    """Once the change is paid, the booking keeps the changed ride's standard fare, and the email says it."""
    b, token = confirmed(now, gw, passengers=2)
    asked = change_quote(b["id"], {"stops": QUEENS_STOP}, now)
    ride_changes.confirm(token, asked["id"], expected_delta_cents=asked["delta_cents"], now=now)
    assert get(b["id"])["standard_cents"] == b["standard_cents"]             # nothing moves before the money is in
    assert pay_change(gw, b["id"], asked["delta_cents"], now) == "change_applied"
    after = get(b["id"])
    assert after["fare_cents"] == b["fare_cents"] + asked["delta_cents"]
    assert after["standard_cents"] == rc.fresh(get_catalog(), ["bergen", "queens", "jfk"], now) > b["standard_cents"]
    assert f"${after['standard_cents'] // 100} for 3–6 guests" in mail(b["id"], "ride_changed")["body_text"]


# ------------------------------------------------------------------ on the pages
def test_the_pricing_page_shows_both_and_every_from_price_says_whom_it_is_for():
    """The Pricing page offers the choice of party and explains each; the pages with "from" prices say once whom they
    are for, and those prices are a small party's."""
    pages = {p["path"]: site.render_landing(p) for p in landing_pages.PAGES}
    pricing_page = site.render_menu(next(p for p in landing_pages.MENU_PAGES if p["path"] == "/pricing"))
    for guests in ("1–2 guests", "3–6 guests"):
        assert f">{guests}</button>" in pricing_page and f"<dt>{guests}</dt>" in pricing_page
    assert NAME.replace("&", "&amp;") in pricing_page
    for p in landing_pages.PAGES:
        assert pages[p["path"]].count(prices.from_line()) == 1, p["path"]
    low = prices.lowest("bergen", "jfk")
    assert seo.fill("{bergen>jfk}") == prices.money(low.list_cents) != prices.money(prices.journey("bergen", "jfk").list_cents)
    assert any(NAME in a for _, a in landing.site_faqs())


def test_switched_off_there_is_one_price_and_no_word_of_it(switched_off, client, now):
    """data.PRICING["small_party"] = None: every party pays the standard fare, and no page, quote or policy page
    mentions the rate."""
    cat = switched_off
    assert fares(cat, "bergen", "jfk")[0] == fares(cat, "bergen", "jfk")[1]
    two, three = quote(now, passengers=2), quote(now, passengers=3)
    assert two["amount_cents"] == three["amount_cents"] and two["rate"] is None
    assert [p.guests for p in prices.parties()] == ["1–6 guests"] and prices.from_line() == ""
    html = fare_map.section() + "".join(site.render_landing(p) for p in landing_pages.PAGES) + seo.pricing_md()
    html += str(landing.site_faqs()) + client.get("/terms").text
    assert "Couples" not in html and 'data-party="' not in html and "“From”" not in html
