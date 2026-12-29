"""One price, everywhere: every price the site shows comes from one function, on data.PRICING.

app.domain.pricing.journey_fare (a journey) and hourly_fare (the hourly rate) work a price out; marketing/prices.py hands
it to the pages (the Pricing page, its fare map, the landing pages, pricing.md and the rates for search engines); a
reservation is quoted by pricing.decide_quote on the same rules. So a page shows what a quote charges, and a price or a
discount changed in data.PRICING changes on every one of them, the map included (docs/PRICE-CHANGES.md). Once the pages
priced journeys their own way: they priced routes no licence covered, and Stars kept to a second minimum ($125 against
$150).
"""
from __future__ import annotations

import ast
import json
import re
from dataclasses import replace
from datetime import datetime, timedelta
from html import escape, unescape
from pathlib import Path

import pytest

import data
import landing_pages
from app.config import LOCAL_TZ
from app.domain import points, pricing, rates, towns
from app.domain.catalog import get_catalog
from app.domain.rewards import dollars
from app.services import rewards
from app.web import admin_stars
from marketing import fare_map, page as site, prices, sections, seo

ROOT = Path(__file__).resolve().parent.parent
ENDS = datetime.strptime(data.PRICING["introductory"]["ends_local"], "%Y-%m-%dT%H:%M").replace(tzinfo=LOCAL_TZ)
DURING, AFTER = ENDS - timedelta(days=30), ENDS + timedelta(minutes=1)     # while the offer runs (if on), after it
KEY = points.signing_key("test")
PRICING_PAGE = next(p for p in landing_pages.MENU_PAGES if p["path"] == "/pricing")
TOKEN = re.compile(r"\{([a-z-]+)>([a-z-]+)\}")


def quote(cat, origin: str, destination: str | None = None, *, hours: int | None = None, at: datetime = DURING):
    """A reservation's quote, made at `at` for a pickup three days later (two guests, a bag)."""
    req = pricing.TripRequest(service="hourly" if hours else "transfer", origin=origin, destination=destination,
                              pickup_at=at + timedelta(days=3), passengers=2, large_bags=1, hours=hours)
    return pricing.decide_quote(cat, req, now=at, min_notice_minutes=240, max_advance_days=365)


def shown_journeys() -> set[tuple[str, str]]:
    """Every journey a page names a price for: the popular journeys, each landing page's routes and airport samples, and
    every price written into the copy ({origin>destination})."""
    pairs = set(data.POPULAR_JOURNEYS)
    for p in landing_pages.PAGES + landing_pages.MENU_PAGES:
        pairs |= {tuple(r) for r in p.get("routes", [])} | {tuple(s) for *_, s in p.get("airports", [])}
    pairs |= set(TOKEN.findall(json.dumps([landing_pages.PAGES, landing_pages.MENU_PAGES, data.FAQS], default=str)))
    return pairs


def map_fares(doc: dict) -> list[list[int]]:
    """Every [regular, today] the fare map shows (On request left out)."""
    return [f for s in doc["states"].values() for p in s["pins"] for f in p["fares"].values() if f]


@pytest.fixture
def owner_sets(monkeypatch):
    """Change data.PRICING as the owner does before a deploy, e.g. owner_sets("tariff", "minimum_cents", 40_000): the
    catalog is built again from it, the pages are built on the clock at DURING, and everything is put back after."""
    monkeypatch.setattr(prices, "now", lambda: DURING)

    def change(*path_and_value):
        *path, key, value = path_and_value
        d = data.PRICING
        for k in path:
            d = d[k]
        monkeypatch.setitem(d, key, value)
        get_catalog.cache_clear()
    yield change
    monkeypatch.undo()
    get_catalog.cache_clear()


# ------------------------------------------------------------------ a page shows what a quote charges
@pytest.mark.parametrize("at", [DURING, AFTER], ids=["offer-time", "after-the-offer"])
def test_every_journey_costs_on_a_page_what_a_quote_charges(at):
    """Between any two places of data.PLACES: the price, the regular price and the offer a page would show are those a
    reservation is quoted at that moment; where a page says "on request", no quote books it online."""
    cat = get_catalog()
    for a in cat.places:
        for b in cat.places:
            if a == b:
                continue
            fare, q = prices.journey(a, b, at), quote(cat, a, b, at=at)
            if fare is None:
                assert not q.eligible and {"authority_arranged", "custom_route"} & set(q.reasons), (a, b)
            else:
                assert (fare.list_cents, fare.cents, fare.offer) == (q.list_cents, q.amount_cents, q.offer), (a, b)


def test_every_journey_a_page_names_is_priced_online():
    """The journeys the pages advertise all have a price (no page offers what it can't price)."""
    missing = [(a, b) for a, b in sorted(shown_journeys()) if prices.journey(a, b, DURING) is None]
    assert missing == []


def test_the_hourly_rate_shown_is_what_an_hour_costs():
    """The hourly rate the Pricing page shows, times the hours, is what a quote charges for them, during the offer and
    after it."""
    cat = get_catalog()
    p = cat.params
    for at in (DURING, AFTER):
        rate = prices.hourly(at)
        assert rate.list_cents == rates.regular_cents(cat, p["hourly_cents"])
        for hours in range(p["hourly_min_hours"], p["hourly_max_hours"] + 1):
            q = quote(cat, "manhattan", hours=hours, at=at)
            assert (q.list_cents, q.amount_cents) == (hours * rate.list_cents, hours * rate.cents), (at, hours)


def test_a_towns_fare_on_the_map_is_what_a_rider_there_is_quoted():
    """Each town's fare on the map, today's and the regular one, is the quote for a pickup at the town's centre (an exact
    address there, in its county); "On request" exactly where no quote books the journey online."""
    cat = get_catalog()
    doc = fare_map.map_data(DURING)
    for st, listed in fare_map.TOWNS.items():
        pins = {p["name"]: p for p in doc["states"][st]["pins"]}
        for name, lat, lon, area, *_ in listed:
            here = points.encode(lat=lat, lon=lon, state=st, county=area, label=name, key=KEY)
            for to, (dest, *_) in fare_map.DEST.items():
                shown, q = pins[name]["fares"][to], quote(cat, here, dest)
                if shown is None:
                    assert not q.eligible and {"authority_arranged", "custom_route"} & set(q.reasons), (name, to)
                else:
                    assert shown == [q.list_cents // 100, q.amount_cents // 100], (name, to, shown)


def test_a_town_typed_in_the_address_box_costs_what_the_map_shows():
    """The address box finds each town of the map by its name (without a word from the rider: `sure`), and by the map's
    own link (towns.find), and quotes it at the map's price; so does a street in the town."""
    cat = get_catalog()
    doc = fare_map.map_data(DURING)
    checked = 0
    for st in fare_map.TOWNS:
        for pin in doc["states"][st]["pins"]:
            town = f"{pin['name']}, {st}"
            match = towns.search(cat, town, KEY)["suggestions"][0]
            assert match["sure"] and match["main"] == town
            assert match["code"] == towns.find(cat, pin["name"], st, KEY)["code"]
            street = towns.search(cat, f"12 Main St, {town}", KEY)["suggestions"][0]
            assert street["code"] == match["code"] and street["address"] == f"12 Main St, {town}"
            for to, (dest, *_) in fare_map.DEST.items():
                q = quote(cat, match["code"], dest)
                if pin["fares"][to] is None:
                    assert not q.eligible, (town, to)
                else:
                    assert pin["fares"][to] == [q.list_cents // 100, q.amount_cents // 100], (town, to)
                    checked += 1
    assert checked >= 100


# ------------------------------------------------------------------ one minimum, one licence rule
def test_one_minimum_fare_for_prices_and_stars():
    """The minimum fare is one number, data.PRICING["tariff"]["minimum_cents"]: no journey's regular price is below it,
    and Stars, while the owner keeps them above the minimum fare, keep to the same one, as the owner's Stars page says."""
    cat = get_catalog()
    least = rates.minimum_cents(cat)
    assert least == data.PRICING["tariff"]["minimum_cents"] > 0
    assert "min_fare_cents" not in data.PRICING                     # the second minimum Stars once kept to ($125)
    assert rewards.min_fare_cents() == rewards.default().min_fare_cents == least
    hints = [hint for _, rows in admin_stars.EDITOR for key, _, hint, _ in rows if key == "spend_below_min_fare"]
    assert hints == [f"The minimum fare is {dollars(least)}."]
    assert min(rates.journey(cat, cat.places[a], cat.places[b]).cents
               for a in cat.places for b in cat.places if a != b) >= least


def test_a_route_no_licence_covers_is_on_request_everywhere(licences):
    """While no licence switched on in data.OPERATIONS["authority"] covers a route, no page prices it — not the copy,
    the journey lists or the map — and no quote books it online. Switched on, the same function prices it. Shown with
    the New Jersey licence switched off (as it was until December 17, 2026): Bergen County to Newark Airport, and
    Newark from every New Jersey town on the map."""
    licences(nj_intrastate=False)
    cat = get_catalog()
    a, b = "bergen", "ewr"
    assert pricing.route_class(cat, a, b) == "nj_intrastate" and not pricing.licensed(cat, "nj_intrastate")
    assert prices.journey(a, b, DURING) is None
    assert seo.fill(f"{{{a}>{b}}}") == "a price on request"
    assert sections.price_tag(a, b) == "" and sections.journey_items([(a, b)]) == ""
    q = quote(cat, a, b)
    assert not q.eligible and "authority_arranged" in q.reasons
    doc = fare_map.map_data(DURING)
    assert all(p["fares"]["ewr"] is None for p in doc["states"]["NJ"]["pins"])
    assert doc["defaultTo"]["NJ"] != "ewr"            # the state's map opens on a destination it books online
    on = replace(cat, authority={**cat.authority, "nj_intrastate": True})
    fare = pricing.journey_fare(on, cat.places[a], cat.places[b], DURING)
    assert fare is not None and fare.list_cents == rates.regular_cents(cat, rates.journey(cat, cat.places[a],
                                                                                           cat.places[b]).cents)


# ------------------------------------------------------------------ change data.PRICING, every page follows
def test_a_price_changed_in_data_pricing_changes_everywhere(owner_sets):
    """The owner raises the minimum fare to $400 and the hourly rate to $175, in data.PRICING alone: a quote, the
    Pricing page, its fare map, pricing.md and the prices in the copy all follow. pricing.md quotes the regular
    price, as seo.fill does: for $175 an hour while the offer runs, $195 (rates.regular_cents)."""
    owner_sets("tariff", "minimum_cents", 40_000)
    owner_sets("hourly_cents", 17_500)
    cat = get_catalog()
    regular_hour = rates.regular_cents(cat, 17_500)
    assert quote(cat, "manhattan", "jfk").list_cents >= 40_000
    assert prices.hourly(DURING).cents == 17_500 or cat.params["introductory"].get("formula_gives") != "today"
    assert prices.hourly().list_cents == regular_hour and seo.fill("{hourly}") == prices.money(regular_hour)
    md = seo.pricing_md()
    assert f"{prices.money(regular_hour)} per hour" in md
    listed = [int(x.replace(",", "")) for x in re.findall(r"\| \$([\d,]+) \|", md)]
    assert listed and min(listed) >= 400, listed
    regular = [r for r, _ in map_fares(fare_map.map_data())]
    assert regular and min(regular) >= 400
    a, b = sorted(shown_journeys())[0]
    assert seo.fill(f"{{{a}>{b}}}") == prices.money(prices.journey(a, b).list_cents)
    html = site.render_menu(PRICING_PAGE)
    assert prices.money(prices.hourly().list_cents) in html and prices.money(regular_hour) in html


@pytest.mark.parametrize("at", [DURING, AFTER], ids=["offer-time", "after-the-offer"])
def test_a_pages_answers_quote_the_prices_its_list_shows(monkeypatch, at):
    """A price in a landing page's answer is the one its list shows: today's while the introductory offer runs, saying
    what the offer is, with the regular one ready for site.js to put back when it ends; the regular one alone after it.
    Search engines are given the same words. (The Newark page once listed $150 and answered "From $170 one way".)"""
    monkeypatch.setattr(prices, "now", lambda: at)
    offer, dollars_in, quoted = prices.offer(), re.compile(r"\$\d{1,3}(?:,\d{3})*"), 0
    for p in landing_pages.PAGES:
        html = site.render_landing(p)
        graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))["@graph"]
        given = {q["name"]: q["acceptedAnswer"]["text"] for n in graph if n["@type"] == "FAQPage" for q in n["mainEntity"]}
        for q, a in p["faqs"]:
            fares = [prices.journey(*t) for t in TOKEN.findall(a)] + [prices.hourly()] * a.count("{hourly}")
            by_the_hour = "{hourly_today}" in a                          # names the offer itself (prices.hourly_words)
            if not fares and not by_the_hour:
                continue
            answer = html.split(f"<summary>{escape(seo.fill(q))}</summary><p>", 1)[1].split("</p>", 1)[0]
            words, later = unescape(re.sub(r"<[^>]+>", "", answer)), re.search(r'data-later="([^"]*)"', answer)
            if by_the_hour:
                assert not fares and prices.hourly_words() in words, (p["path"], q)
                assert prices.hourly_words(AFTER) in (unescape(later.group(1)) if offer else words), (p["path"], q)
                continue
            assert sorted(dollars_in.findall(words)) == sorted(prices.money(f.cents) for f in fares), (p["path"], q)
            assert words == given[seo.fill(q)], (p["path"], q)
            if offer:
                assert words.count(prices.offer_line()) == 1, (p["path"], q)
                assert sorted(dollars_in.findall(later.group(1))) == sorted(prices.money(f.list_cents) for f in fares)
            else:
                assert later is None and "off our regular prices" not in words, (p["path"], q)
            quoted += 1
    assert quoted


@pytest.mark.parametrize("at", [DURING, AFTER], ids=["offer-time", "after-the-offer"])
def test_the_home_page_opens_with_the_lowest_airport_fare(monkeypatch, at):
    """"Airport rides from $150", beside the hero's button, is the lowest of the popular airport journeys: today's price
    while the introductory offer runs, with the regular one ready for site.js to put back, and the regular one after."""
    monkeypatch.setattr(prices, "now", lambda: at)
    places = get_catalog().places
    fares = [prices.journey(a, b) for a, b in data.POPULAR_JOURNEYS if places[a].is_airport or places[b].is_airport]
    line = re.search(r'<span class="hero-from">(.*?)</span>', site.render(), re.S).group(1)
    assert line.endswith(f"Airport rides from {prices.money(min(f.cents for f in fares))}")
    later = f'data-later="Airport rides from {prices.money(min(f.list_cents for f in fares))}"'
    assert (later in line) == bool(prices.offer())


def test_a_discount_changed_in_data_pricing_changes_everywhere(owner_sets):
    """The owner makes the introductory offer 20% off, then switches it off, in data.PRICING alone: every price a page
    shows and every quote follow; with no offer running no price is struck through and no page mentions one."""
    owner_sets("introductory", "active", True)
    owner_sets("introductory", "percent_off", 20)
    cat = get_catalog()
    fare = prices.journey("manhattan", "jfk")
    assert fare.offer and fare.cents == int(fare.list_cents * 80 / 100) // 500 * 500
    assert quote(cat, "manhattan", "jfk").amount_cents == fare.cents
    assert "20% off our regular prices" in sections.fares_note()
    for r, today in map_fares(fare_map.map_data()):
        assert today == int(r * 100 * 80 / 100) // 500 * 500 // 100, (r, today)
    html = site.render_menu(PRICING_PAGE)
    assert html.count("data-offer-note") == 1 and "data-regular" in html

    owner_sets("introductory", "active", False)
    cat = get_catalog()
    assert prices.offer() is None and quote(cat, "manhattan", "jfk").offer is None
    fare = prices.journey("manhattan", "jfk")
    assert fare.cents == fare.list_cents and fare.offer is None
    doc = fare_map.map_data()
    assert doc["offerEnds"] is None and all(r == today for r, today in map_fares(doc))
    for p in [PRICING_PAGE] + landing_pages.PAGES:
        html = site.render_menu(p) if p is PRICING_PAGE else site.render_landing(p)
        assert "data-regular" not in html and "data-offer-note" not in html, p["path"]


# ------------------------------------------------------------------ one place
def test_clients_pay_the_formulas_price_and_the_regular_price_is_above_it(owner_sets):
    """The owner's choice (December 17, 2026): while the introductory offer runs a client pays the formula's price,
    shown as the offer taken off a higher regular price — the least multiple of $5 the offer takes back down to it
    (East Hampton to JFK: $455 today, regular $510, where it was $405 today, regular $455). Once the offer ends the
    regular price is the price. The map and the quotes agree. "formula_gives": "regular" puts the old way back."""
    cat = get_catalog()
    keep = 100 - cat.params["introductory"]["percent_off"]
    assert cat.params["introductory"]["formula_gives"] == "today"
    for a, b in [("manhattan", "jfk"), ("suffolk", "jfk"), ("morris", "ewr"), ("fairfield", "lga")]:
        formula = rates.journey(cat, cat.places[a], cat.places[b]).cents
        during = pricing.journey_fare(cat, cat.places[a], cat.places[b], DURING)
        after = pricing.journey_fare(cat, cat.places[a], cat.places[b], AFTER)
        assert during.offer and during.cents == formula == quote(cat, a, b).amount_cents, (a, b)
        regular = during.list_cents
        assert regular % 500 == 0 and regular * keep >= formula * 100 > (regular - 500) * keep, (a, b)
        assert (after.cents, after.list_cents, after.offer) == (regular, regular, None), (a, b)
        assert quote(cat, a, b, at=AFTER).amount_cents == regular, (a, b)
    for r, today in map_fares(fare_map.map_data(DURING)):
        assert r * keep >= today * 100 > (r - 5) * keep, (r, today)

    owner_sets("introductory", "formula_gives", "regular")
    cat = get_catalog()
    formula = rates.journey(cat, cat.places["manhattan"], cat.places["jfk"]).cents
    fare = pricing.journey_fare(cat, cat.places["manhattan"], cat.places["jfk"], DURING)
    assert fare.list_cents == formula and fare.cents == formula * keep // 100 // 500 * 500


def test_pages_get_every_price_from_one_place():
    """No page works a price out itself: in marketing/, only prices.py asks the pricing functions. (A page that priced
    journeys its own way once showed prices for routes no licence covered.)"""
    asks = {"rates": {"journey", "introductory", "current_offer", "market_cents", "hourly", "minimum_cents",
                      "regular_cents"},
            "pricing": {"journey_fare", "hourly_fare", "hours_fare", "with_offer", "decide_quote"}}
    found = []
    for f in sorted((ROOT / "marketing").glob("*.py")):
        if f.name == "prices.py":
            continue
        for node in ast.walk(ast.parse(f.read_text())):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name) and node.func.attr in asks.get(node.func.value.id, ())):
                found.append(f"{f.name}:{node.lineno} {node.func.value.id}.{node.func.attr}")
    assert found == []


def test_the_hourly_price_in_words_follows_the_offer():
    """Copy that names the offer gives today's price, its last day and the regular price; after it, the rate alone."""
    now = prices.hourly(DURING)
    words = prices.hourly_words(DURING)
    assert words.startswith(f"{prices.money(now.cents)} per hour until ") and prices.money(now.list_cents) in words
    after = datetime.fromisoformat(now.offer["ends"]) + timedelta(days=1)
    assert prices.hourly_words(after) == f"{prices.money(prices.hourly(after).cents)} per hour"
    assert prices.offer_line(DURING) and prices.offer_line(after) == ""
