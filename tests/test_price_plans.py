"""The price plans (data.PRICING["plans"], docs/PRICING.md): our price is a place between two fixed ones, Uber's and Elite
Rides NJ's, and one word switches every price."""
from __future__ import annotations

import json
from importlib import util
from pathlib import Path

import pytest

import data
from app.domain import rates
from app.domain.catalog import PLAN_AREAS, Catalog, get_catalog

ROOT = Path(__file__).resolve().parent.parent
CAT = get_catalog()
P = CAT.places
ELITE = json.loads((ROOT / "benchmarks" / "elite_rides_nj.json").read_text(encoding="utf-8"))


def tool(name: str):
    spec = util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    found = util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


PLANS = tool("price_plans")


def pay(a: str, b: str, cat: Catalog = CAT) -> tuple[int, int]:
    """(1-2 guests, 3-6 guests) in whole dollars, between two places as a client types them."""
    est = rates.journey(cat, PLANS.place(cat, a), PLANS.place(cat, b))
    return est.small_party_cents // 100, est.cents // 100


def fixed(cat: Catalog, places) -> tuple[float, float, float]:
    """(Uber's price, Elite's, the road miles) of a journey."""
    miles, tolls = rates.route_road_miles(cat, places), rates.trip_tolls_cents(cat, places)
    return rates.uber_cents(cat, places, miles, tolls), rates.elite_cents(cat, places, miles, tolls), miles


# ------------------------------------------------------------------ the prices the owner agreed on December 31, 2026
AGREED = [("ewr", "manhattan", 155, 180), ("jfk", "manhattan", 170, 200), ("lga", "manhattan", 150, 165),
          ("ewr", "jfk", 255, 295), ("Huntington, NY", "jfk", 175, 205), ("White Plains, NY", "jfk", 195, 225),
          ("Greenwich, CT", "jfk", 200, 230), ("Greenwich, CT", "manhattan", 180, 210),
          ("Westport, CT", "manhattan", 230, 270), ("Southampton, NY", "jfk", 370, 430),
          ("lga", "Southampton, NY", 375, 440), ("lga", "Montauk, NY", 465, 545), ("Hackensack, NJ", "jfk", 210, 245),
          ("Princeton, NJ", "jfk", 355, 415), ("Montclair, NJ", "ewr", 150, 150)]


@pytest.mark.parametrize("a, b, small, standard", AGREED)
def test_the_agreed_prices(a, b, small, standard):
    assert pay(a, b) == pay(b, a) == (small, standard)


# ------------------------------------------------------------------ the rule
@pytest.mark.parametrize("plan", list(data.PRICING["plans"]))
def test_every_price_sits_where_its_plan_says(plan):
    """Every journey, on every plan: Uber's price + the position x the way to Elite's; never under the minimum fare."""
    cat, least = CAT.on_plan(plan), rates.minimum_cents(CAT)
    for a in P.values():
        for b in P.values():
            if a.code >= b.code:
                continue
            uber, elite, miles = fixed(cat, (a, b))
            at = data.PRICING["plans"][plan][rates.plan_area(cat, (a, b))]
            assert rates.market_cents(cat, (a, b), miles) == pytest.approx(max((1 - at) * uber + at * elite, least))


def test_the_areas_of_a_plan():
    area = lambda *codes: rates.plan_area(CAT, [P[c] for c in codes])                      # noqa: E731
    assert {area("ewr", "manhattan"), area("manhattan", "jfk"), area("lga", "queens", "manhattan")} == {
        "airport_manhattan"}
    assert {area("bergen", "jfk"), area("philadelphia", "phl"), area("jfk", "ewr"), area("manhattan", "teb"),
            area("fairfield", "bergen")} == {"new_jersey"}
    assert {area("nassau", "jfk"), area("westchester", "manhattan"), area("hamptons", "lga"), area("dutchess", "ewr"),
            area("fairfield", "manhattan"), area("suffolk", "fairfield")} == {"suburbs"}
    assert {area("brooklyn", "jfk"), area("queens", "ewr"), area("manhattan", "hpn"), area("bronx", "manhattan")} == {
        "city"}


def test_a_stop_on_the_way_costs_nothing_and_a_detour_costs_its_miles():
    """Between an airport and Manhattan Elite's fare is a set one: a stop adds only the miles beyond the direct drive."""
    ends = P["jfk"], P["manhattan"]
    direct, tolls = rates.road_miles(CAT, *ends), rates.trip_tolls_cents(CAT, ends)
    route = P["jfk"], P["queens"], P["manhattan"]
    e = data.PRICING["elite"]
    set_fare = e["to_manhattan_cents"]["jfk"]
    price = lambda miles: rates.elite_cents(CAT, route, miles, tolls) * data.PRICING["sedan_share"]   # noqa: E731
    assert price(direct) == price(direct - 1) == pytest.approx(set_fare)
    assert price(direct + 10) == pytest.approx(set_fare + e["tip"] * e["per_mile_cents"] * 10)


# ------------------------------------------------------------------ Elite's prices, against what it publishes
def test_elites_formula_gives_every_price_it_publishes_by_distance():
    """data.PRICING["elite"] is its sedan; the evidence file has the other cars' base and rate. The cents are dropped."""
    e, f = data.PRICING["elite"], ELITE["formula"]
    assert (e["base_cents"], e["per_mile_cents"], e["tip"]) == (
        f["base"]["sedan"] * 100, f["per_mile"]["sedan"] * 100, f["tip"])
    assert e["airport_cents"] == {k: v * 100 for k, v in f["airport_fee"].items()}
    rows = ELITE["priced_by_distance_from_newark"]
    assert len(rows) == 18
    for row in rows:
        for car in ("sedan", "suburban", "escalade"):
            if car in row:
                fare = f["tip"] * (f["base"][car] + f["per_mile"][car] * row["miles"] + f["airport_fee"]["ewr"])
                assert int(fare + 1e-6) == row[car], (row["to"], car)
    by_hand = {row["page"]: row["sedan"] for row in ELITE["set_by_hand"] if "sedan" in row}
    assert e["to_manhattan_cents"] == {a: by_hand[f"{a}-to-manhattan"] * 100 for a in ("ewr", "jfk", "lga")}


# ------------------------------------------------------------------ switching
def test_one_word_switches_every_price(monkeypatch):
    before = pay("Greenwich, CT", "jfk"), pay("Hackensack, NJ", "jfk")
    assert CAT.pricing_version == f"{data.PRICING['version']}/{data.PRICING['plan']}"
    monkeypatch.setitem(data.PRICING, "plan", "elite")
    cat = Catalog.from_module(data)
    assert pay("Greenwich, CT", "jfk", cat) > before[0] and pay("Hackensack, NJ", "jfk", cat) > before[1]
    assert cat.pricing_version.endswith("/elite")                       # and every quote says which plan priced it
    assert pay("Greenwich, CT", "jfk", CAT.on_plan("elite")) == pay("Greenwich, CT", "jfk", cat)


@pytest.mark.parametrize("change, says", [
    ({"plan": "elit"}, "the plans are"),
    ({"plans": {"by_area": {a: 0 for a in PLAN_AREAS[:-1]}}}, "exactly these areas"),
    ({"plans": {"by_area": {a: 1.5 for a in PLAN_AREAS}}}, "outside 0"),
    ({"elite": {**data.PRICING["elite"], "airport_cents": {"jfkk": 2500}}}, "unknown places"),
    ({"sedan_share": 0}, "sedan_share")])
def test_a_mistake_in_the_plans_stops_the_start(monkeypatch, change, says):
    for key, value in change.items():
        monkeypatch.setitem(data.PRICING, key, value)
    with pytest.raises(ValueError, match=says):
        Catalog.from_module(data)
    with pytest.raises(ValueError, match="no price plan"):
        CAT.on_plan("cheap")


def test_the_page_of_plans_is_up_to_date():
    assert PLANS.FILE.read_text(encoding="utf-8") == PLANS.table(CAT), "run: python3 tools/price_plans.py --write"
    text = PLANS.explain(CAT, "Greenwich, CT", "jfk")
    assert "position 0.5" in text and "$200 / $230" in text
