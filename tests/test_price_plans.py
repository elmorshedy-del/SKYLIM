"""The price plans (data.PRICING["plans"], docs/PRICING.md): our price is a place between two fixed ones, Uber's and Elite
Rides NJ's, and one word switches every price."""
from __future__ import annotations

import json
from importlib import util
from pathlib import Path

import pytest

import data
from app.domain import rates
from app.domain.catalog import PLAN_GROUPS, Catalog, get_catalog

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


# ------------------------------------------------------------------ prices of the owner's list, December 31, 2026
LISTED = [("ewr", "manhattan", 155, 180),
          ("jfk", "manhattan", 170, 200),
          ("lga", "manhattan", 145, 165),
          ("ewr", "jfk", 260, 305),
          ("Huntington, NY", "jfk", 170, 195),
          ("White Plains, NY", "jfk", 185, 215),
          ("Greenwich, CT", "jfk", 195, 225),
          ("Greenwich, CT", "manhattan", 170, 200),
          ("Westport, CT", "manhattan", 225, 260),
          ("Southampton, NY", "jfk", 340, 395),
          ("lga", "Southampton, NY", 350, 410),
          ("lga", "Montauk, NY", 430, 505),
          ("Hackensack, NJ", "jfk", 205, 240),
          ("Princeton, NJ", "jfk", 375, 440),
          ("Red Bank, NJ", "jfk", 365, 425),
          ("queens", "ewr", 215, 250),
          ("Montclair, NJ", "ewr", 130, 150), ("Summit, NJ", "ewr", 130, 150)]


@pytest.mark.parametrize("a, b, small, standard", LISTED)
def test_the_listed_prices(a, b, small, standard):
    """1-2 guests and 3-6, either way round. A change here is a change of price: show it to the owner first."""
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
            at = data.PRICING["plans"][plan][rates.plan_group(cat, (a, b))]
            assert rates.market_cents(cat, (a, b), miles) == pytest.approx(max((1 - at) * uber + at * elite, least))


def test_the_groups_of_a_plan():
    group = lambda *codes: rates.plan_group(CAT, [P[c] for c in codes])                    # noqa: E731
    assert {group("ewr", "manhattan"), group("brooklyn", "jfk"), group("queens", "ewr"),
            group("lga", "queens", "manhattan"), group("bergen", "lga"), group("lga", "monmouth")} == {"unread"}
    assert {group("monmouth", "jfk"), group("manhattan", "atlantic"), group("ocean", "bergen"),
            group("cape-may", "phl")} == {"shore"}
    assert {group("bergen", "jfk"), group("philadelphia", "phl"), group("jfk", "ewr"), group("manhattan", "teb"),
            group("fairfield", "bergen")} == {"new_jersey"}
    assert {group("nassau", "jfk"), group("westchester", "manhattan"), group("hamptons", "lga"),
            group("dutchess", "ewr"), group("suffolk", "fairfield"), group("manhattan", "hpn"),
            group("bronx", "manhattan")} == {"elsewhere"}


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


# ------------------------------------------------------------------ the miles under every price
def test_the_miles_are_the_roads_and_the_same_both_ways():
    """Against the road miles measured for the 287 trips Uber was read on: 4% off at most on average, and 9 in 10 within
    10% (7% and 3 in 4 while they were a straight line x a factor)."""
    tested = tool("tested_trips")
    off = [abs(rates.road_miles(CAT, *tested.places(CAT, t)) / t["road_miles"] - 1) for t in tested.trips()]
    assert sum(off) / len(off) < .04 and sum(x <= .10 for x in off) / len(off) > .9
    for a in P.values():
        for b in P.values():
            assert rates.road_miles(CAT, a, b) == pytest.approx(rates.road_miles(CAT, b, a)), (a.code, b.code)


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
    ({"plans": {"celeste": {a: 0 for a in PLAN_GROUPS[:-1]}}}, "exactly these groups"),
    ({"plans": {"celeste": {a: 1.5 for a in PLAN_GROUPS}}}, "outside 0"),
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
    assert "position 0.5" in text and "$195 / $225" in text
