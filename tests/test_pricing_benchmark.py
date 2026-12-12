"""One formula for every journey, with an automatic cost floor (the owner's launch-pricing draft,
docs/design-drafts/celeste-pricing; data.PRICING; app/domain/rates.py)."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import data
from app.config import LOCAL_TZ
from app.domain import geo, rates
from app.domain.catalog import Catalog
from app.domain.pricing import route_class
from app.domain.rewards import StarsTerms

CAT = Catalog.from_module(data)
P = CAT.places
COUNTIES = [p for p in P.values() if p.kind == "area"]
NYC_ENDS = ("manhattan", "jfk", "lga")
DURING = datetime(2026, 12, 15, 12, tzinfo=LOCAL_TZ)
AFTER = datetime(2027, 2, 1, 0, 1, tzinfo=LOCAL_TZ)


def price(a: str, b: str) -> int:
    return rates.journey(CAT, P[a], P[b]).cents


def every_journey():
    for a in P:
        for b in P:
            if a != b:
                yield a, b


def test_market_target_is_the_drafts_formula_and_continuous_at_25_miles():
    m = lambda miles: rates.market_cents(CAT, miles)     # noqa: E731
    assert m(0) == 16_000 and m(25) == 16_000 + 290 * 25 and m(26) == m(25) + 480
    assert abs(m(25.000001) - m(25)) < 0.01                              # no jump where the rate changes
    assert round(m(62.9)) == 41_442 and rates.up5(m(62.9)) == 41_500     # the draft: $414.42, rounded up $415


def test_the_drafts_worked_example_floor_is_reproduced():
    """Princeton to JFK with the draft's illustrative inputs: 269 committed minutes, 139.4 operating miles,
    $38 cash trip costs and the modeled fees → $448.37, rounded up to $450."""
    floor = rates.floor_cents(CAT, 269, 139.4, 3_800)
    assert floor == 44_837 and rates.up5(floor) == 45_000


def test_rounding_is_always_up_to_the_next_5_dollars():
    assert [rates.up5(c) for c in (0, 1, 499.4, 500, 500.4, 20_003, 44_837)] == [0, 500, 500, 500, 500, 20_500,
                                                                                    45_000]


def test_every_price_is_the_higher_of_target_and_floor_rounded_up():
    for a, b in every_journey():
        e, floor = rates.journey(CAT, P[a], P[b]), rates.transfer(CAT, P[a], P[b]).cents
        market = rates.market_cents(CAT, rates.road_miles(CAT, P[a], P[b]))
        assert e.cents == rates.up5(max(market, floor)) and e.cents % 500 == 0, (a, b)
        assert e.cents >= floor and e.cost_cents == rates.up5(floor) <= e.cents, (a, b)
        assert e.rule == ("formula" if round(market) >= floor else "cost_floor"), (a, b)


def test_each_direction_clears_its_own_floor():
    """The floor counts the drive out, the wait at the pickup, the journey and the empty drive back, so an airport
    pickup (45 minutes' wait, parking) can cost more than the drop-off; neither is sold below its floor."""
    for c in COUNTIES:
        for d in NYC_ENDS:
            for a, b in ((c.code, d), (d, c.code)):
                assert price(a, b) >= rates.transfer(CAT, P[a], P[b]).cents
            # into the city and out of it are both covered by the TLC licence, so all of these book online
            assert route_class(CAT, c.code, d) == "into_nyc" and route_class(CAT, d, c.code) == "nyc_pickup"
    assert price("jfk", "manhattan") > price("manhattan", "jfk")


def test_the_floor_costs_waiting_parking_and_the_empty_return():
    p = CAT.params
    pickup, dropoff = rates.transfer(CAT, P["jfk"], P["manhattan"]), rates.transfer(CAT, P["manhattan"], P["jfk"])
    assert pickup.committed_minutes > dropoff.committed_minutes                     # the airport wait
    assert p["airport_wait_min"] > p["early_arrival_min"] and p["airport_parking_cents"] > 0
    out_and_back = rates.transfer(CAT, P["mercer"], P["jfk"])
    assert out_and_back.miles > 2 * rates.road_miles(CAT, P["mercer"], P["jfk"])     # out, there and back empty


def test_prices_do_not_depend_on_the_uber_benchmark():
    """Uber's published averages are shown beside our prices in the owner's plan, never used to set them."""
    assert CAT.uber and CAT.uber.anchors
    pricing = {k: v for k, v in data.PRICING.items() if k != "uber_benchmark"}
    plain = replace(CAT, uber=None, params={**CAT.params, **pricing})
    for a, b in [("bergen", "jfk"), ("manhattan", "ewr"), ("suffolk", "lga"), ("mercer", "jfk")]:
        assert rates.journey(plain, P[a], P[b]) == rates.journey(CAT, P[a], P[b])


def test_further_is_never_cheaper_within_a_region():
    """Within one corridor a county further out never costs less to reach Manhattan."""
    for chain in (["hudson", "essex", "morris", "sussex"], ["nassau", "suffolk", "hamptons"],
                  ["westchester", "putnam", "dutchess"], ["fairfield", "new-haven"], ["middlesex", "mercer"]):
        prices = [price(c, "manhattan") for c in chain]
        assert prices == sorted(prices), (chain, prices)


def test_jersey_shore_distances_go_around_the_bay():
    straight = geo.haversine_mi(P["monmouth"].point, P["jfk"].point)
    assert rates.road_miles(CAT, P["monmouth"], P["jfk"]) > 1.4 * straight


def test_introductory_offer_never_goes_below_the_floor_and_says_what_it_takes_off():
    pct = CAT.params["introductory"]["percent_off"]
    seen = {"full": 0, "limited": 0, "none": 0}
    for a, b in every_journey():
        e = rates.journey(CAT, P[a], P[b])
        amount, offer = rates.introductory(CAT, e.cents, DURING, e.cost_cents)
        assert amount >= e.cost_cents and amount % 500 == 0, (a, b)
        if not offer:
            assert amount == e.cents and (e.cents == e.cost_cents or e.cents * (100 - pct) / 100 < 500), (a, b)
            seen["none"] += 1
        elif offer["limited"]:                    # the floor stops it short: the rider is shown the amount
            assert amount == e.cost_cents and amount > e.cents * (100 - pct) / 100, (a, b)
            seen["limited"] += 1
        else:                                     # rounded down to $5: never less than the percentage shown
            assert amount <= e.cents * (100 - pct) / 100, (a, b)
            seen["full"] += 1
        if offer:
            assert offer["off_cents"] == e.cents - amount > 0 and offer["percent_off"] == pct
        assert rates.introductory(CAT, e.cents, AFTER, e.cost_cents) == (e.cents, None)
    assert all(seen.values()), seen               # all three cases occur on today's routes


def test_a_friends_discount_stops_at_the_floor_and_does_not_stack_on_the_offer():
    t = StarsTerms.build("t", data.STARS["settings"], star_value_cents=5, min_fare_cents=data.PRICING["min_fare_cents"])
    assert t.referral_discount(40_000) == 5_000                                     # 15%, at most $50
    assert t.referral_discount(40_000, floor_cents=38_000) == 2_000                 # never below the floor
    assert t.referral_discount(40_000, floor_cents=40_000) == 0
    assert t.referral_discount(36_000, list_cents=40_000) == 1_000                  # the offer took $40 of $50
    assert t.referral_discount(34_000, list_cents=40_000) == 0                      # the offer took more
    assert t.referral_discount(20_000, list_cents=22_000, floor_cents=19_500) == 500
    for a, b in every_journey():
        e = rates.journey(CAT, P[a], P[b])
        amount, _ = rates.introductory(CAT, e.cents, DURING, e.cost_cents)
        off = t.referral_discount(amount, list_cents=e.cents, floor_cents=e.cost_cents)
        assert amount - off >= e.cost_cents, (a, b)
        assert e.cents - (amount - off) <= max(e.cents - amount, min((e.cents * 15 + 50) // 100, 5_000)), (a, b)


def test_hourly_is_unchanged_by_the_draft():
    p = CAT.params
    assert rates.hourly(CAT, 2) == p["hourly_min_hours"] * p["hourly_cents"] and rates.hourly(CAT, 5) == 75_000


def test_the_owners_pricing_plan_builds_with_the_before_and_after():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("rate_model", Path(__file__).parent.parent / "tools" / "rate_model.py")
    rate_model = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rate_model)
    text = rate_model.plan()
    assert "$448.37" in text and "Before and after" in text and "Largest increases" in text
