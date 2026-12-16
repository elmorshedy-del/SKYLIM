"""One formula for every journey, fitted to Uber Premier SUV, plus the journey's tolls; no cost floor (data.PRICING,
app/domain/rates.py, tools/fit_premier.py)."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import data
from app.config import LOCAL_TZ
from app.domain import geo, points, rates
from app.domain.catalog import Catalog
from app.domain.pricing import route_class
from app.domain.rewards import StarsTerms

CAT = Catalog.from_module(data)
P = CAT.places
T = CAT.params["tariff"]
COUNTIES = [p for p in P.values() if p.kind == "area"]
NYC_ENDS = ("manhattan", "jfk", "lga")
DURING = datetime(2026, 12, 15, 12, tzinfo=LOCAL_TZ)
AFTER = datetime(2027, 2, 1, 0, 1, tzinfo=LOCAL_TZ)
KEY = points.signing_key("test")


def price(a: str, b: str) -> int:
    return rates.journey(CAT, P[a], P[b]).cents


def every_journey():
    for a in P:
        for b in P:
            if a != b:
                yield a, b


def with_tolls(**legs) -> Catalog:
    """The catalog with Google's toll estimate for these legs ("a>b": cents), as maps.with_routes puts it."""
    return replace(CAT, params={**CAT.params, "route_tolls": {tuple(k.split(">")): v for k, v in legs.items()}})


def test_the_formula_is_the_tariff_plus_the_tolls():
    for a, b in [("bergen", "manhattan"), ("monmouth", "jfk"), ("mercer", "ewr"), ("camden", "phl"),
                 ("cape-may", "lga"), ("westchester", "jfk")]:
        pa, pb = P[a], P[b]
        miles = rates.road_miles(CAT, pa, pb)
        factor = T["shore_factor"] if a in T["shore_counties"] or b in T["shore_counties"] else 1.0
        airport = max(T["airport_cents"].get(a, 0), T["airport_cents"].get(b, 0))
        expect = factor * (T["base_cents"] + airport + T["per_mile_cents"] * miles) + rates.trip_tolls_cents(
            CAT, (pa, pb))
        assert rates.market_cents(CAT, (pa, pb), miles) == max(expect, T.get("minimum_cents", 0)), (a, b)


def test_every_price_is_the_formula_rounded_up_to_5_dollars():
    for a, b in every_journey():
        e = rates.journey(CAT, P[a], P[b])
        market = rates.market_cents(CAT, (P[a], P[b]), rates.road_miles(CAT, P[a], P[b]))
        assert e.cents == rates.up5(market) and e.cents % 500 == 0 and e.cents > 0, (a, b)
        assert e.tolls_cents == rates.trip_tolls_cents(CAT, (P[a], P[b])), (a, b)
        assert not hasattr(e, "cost_cents") and not hasattr(e, "rule")


def test_rounding_is_always_up_to_the_next_5_dollars():
    assert [rates.up5(c) for c in (0, 1, 499.4, 500, 500.4, 20_003, 44_837)] == [0, 500, 500, 500, 500, 20_500,
                                                                                    45_000]


def test_one_price_both_ways():
    """Uber charges more for the same trip starting in New York City; ours is the same both ways, airport pickups
    included."""
    for a, b in every_journey():
        assert price(a, b) == price(b, a), (a, b)
    for c in COUNTIES:
        for d in NYC_ENDS:
            # into the city and out of it are both covered by the TLC licence, so all of these book online
            assert route_class(CAT, c.code, d) == "into_nyc" and route_class(CAT, d, c.code) == "nyc_pickup"


def test_airports_and_the_shore_add_what_the_tariff_says():
    """Same road miles, same tolls: a JFK end adds the JFK amount; a Jersey Shore end multiplies by the factor."""
    def bare(a: str, b: str, miles: float) -> float:
        return rates.market_cents(CAT, (P[a], P[b]), miles) - rates.trip_tolls_cents(CAT, (P[a], P[b]))
    assert round(bare("bergen", "jfk", 30) - bare("bergen", "manhattan", 30)) == T["airport_cents"]["jfk"]
    assert round(bare("monmouth", "phl", 50) / bare("burlington", "phl", 50), 6) == round(T["shore_factor"], 6)
    assert T["airport_cents"]["jfk"] > T["airport_cents"]["ewr"] > 0 and "teb" not in T["airport_cents"]


def test_crossings_are_the_tolls_without_a_route_estimate():
    p = CAT.params
    t = lambda *codes: rates.trip_tolls_cents(CAT, [P[c] for c in codes])          # noqa: E731
    assert t("bergen", "jfk") == t("jfk", "bergen") >= p["panynj_crossing_cents"]   # the Hudson, paid going east
    assert t("bergen", "manhattan") == p["panynj_crossing_cents"] + p["cbd_net_cents"]   # and the Manhattan zone
    assert t("camden", "phl") == p["delaware_bridge_cents"]                         # the Delaware, into Pennsylvania
    assert t("mercer", "ewr") == 0                                                  # nothing to cross


def test_googles_route_tolls_replace_the_crossings_both_ways():
    """Google's estimate for the route (the Turnpike, the Parkway, every bridge) where the quote service has it, the
    same whichever way the journey goes; the crossings where any leg has none."""
    cat = with_tolls(**{"mercer>jfk": 2_150})
    assert rates.trip_tolls_cents(cat, (P["mercer"], P["jfk"])) == 2_150
    assert rates.trip_tolls_cents(cat, (P["jfk"], P["mercer"])) == 2_150
    assert rates.journey(cat, P["mercer"], P["jfk"]).cents == rates.journey(cat, P["jfk"], P["mercer"]).cents
    assert rates.trip_tolls_cents(cat, (P["mercer"], P["lga"])) == rates.crossing_tolls_cents(CAT, (P["mercer"],
                                                                                                   P["lga"]))
    # a ride with a stop: every leg needs an estimate, or the whole ride is priced on its crossings
    ride = (P["mercer"], P["queens"], P["jfk"])
    assert rates.trip_tolls_cents(cat, ride) == rates.crossing_tolls_cents(CAT, ride)
    both = with_tolls(**{"mercer>queens": 2_400, "queens>jfk": 0})
    assert rates.trip_tolls_cents(both, ride) == 2_400


def test_the_manhattan_zone_is_never_left_out():
    """The zone charge is per trip and Google's estimate may not have it: a journey touching the zone pays at least
    the crossings."""
    low = with_tolls(**{"bergen>manhattan": 1_679})
    assert rates.trip_tolls_cents(low, (P["bergen"], P["manhattan"])) == rates.crossing_tolls_cents(
        CAT, (P["bergen"], P["manhattan"]))
    high = with_tolls(**{"bergen>manhattan": 3_100})
    assert rates.trip_tolls_cents(high, (P["bergen"], P["manhattan"])) == 3_100


def test_an_exact_address_is_priced_like_its_county():
    """A point takes the Jersey Shore and New York City status of its county and the zone from where it is."""
    asbury = points.encode(lat=40.2204, lon=-74.0121, state="NJ", county="monmouth", label="Asbury Park, NJ", key=KEY)
    midtown = points.encode(lat=40.7505, lon=-73.9934, state="NY", county="manhattan", label="New York, NY", key=KEY)
    harlem = points.encode(lat=40.8116, lon=-73.9465, state="NY", county="manhattan", label="New York, NY", key=KEY)
    assert rates.shore(CAT, P[asbury]) and P[midtown].cbd and not P[harlem].cbd
    e = rates.journey(CAT, P[asbury], P["jfk"])
    miles = rates.road_miles(CAT, P[asbury], P["jfk"])
    expect = T["shore_factor"] * (T["base_cents"] + T["airport_cents"]["jfk"] + T["per_mile_cents"] * miles)
    assert e.cents == rates.up5(expect + rates.trip_tolls_cents(CAT, (P[asbury], P["jfk"])))
    assert rates.trip_tolls_cents(CAT, (P["bergen"], P[midtown])) > rates.trip_tolls_cents(CAT, (P["bergen"],
                                                                                                P[harlem]))
    # Google's road miles for the address replace the road model
    cat = replace(CAT, params={**CAT.params, "road_miles": {(asbury, "jfk"): 61.0}})
    assert rates.journey(cat, P["jfk"], P[asbury]).road_miles == 61.0


def test_the_car_s_commitment_still_counts_the_wait_and_the_empty_return():
    """It no longer sets a price, but it schedules the car and decides which journeys are quoted personally."""
    pickup, dropoff = rates.transfer(CAT, P["jfk"], P["manhattan"]), rates.transfer(CAT, P["manhattan"], P["jfk"])
    assert pickup.committed_minutes > dropoff.committed_minutes                     # the airport wait
    assert pickup.cents == dropoff.cents
    out_and_back = rates.transfer(CAT, P["mercer"], P["jfk"])
    assert out_and_back.miles > 2 * rates.road_miles(CAT, P["mercer"], P["jfk"])     # out, there and back empty
    long = rates.transfer(CAT, P["cape-may"], P["jfk"])
    assert long.committed_minutes > dropoff.committed_minutes


def test_prices_do_not_depend_on_the_uber_benchmark():
    """Uber's published Black SUV averages are shown beside our prices in the owner's plan, never used to set them."""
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


def test_the_formula_sits_close_to_uber_premier_suv():
    """The 63 Uber Premier SUV prices it was fitted to (benchmarks/uber_premier_suv.csv), each route's tolls added
    back: within 15% of Uber on most of them."""
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("fit_premier", Path(__file__).parent.parent / "tools" /
                                                  "fit_premier.py")
    fit_premier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fit_premier)
    acc = fit_premier.accuracy(CAT)
    assert acc["count"] >= 63 and acc["mean"] < 13 and acc["within15"] >= 65, acc


def test_introductory_offer_takes_its_percentage_off_every_price():
    pct = CAT.params["introductory"]["percent_off"]
    for a, b in every_journey():
        e = rates.journey(CAT, P[a], P[b])
        amount, offer = rates.introductory(CAT, e.cents, DURING)
        assert offer and amount % 500 == 0, (a, b)
        assert amount == int(e.cents * (100 - pct) / 100) // 500 * 500 <= e.cents * (100 - pct) / 100, (a, b)
        assert offer["off_cents"] == e.cents - amount > 0 and offer["percent_off"] == pct
        assert offer["limited"] is False
        assert rates.introductory(CAT, e.cents, AFTER) == (e.cents, None)


def test_a_friends_discount_does_not_stack_on_the_offer():
    t = StarsTerms.build("t", data.STARS["settings"], star_value_cents=5, min_fare_cents=data.PRICING["min_fare_cents"])
    assert t.referral_discount(40_000) == 5_000                                     # 15%, at most $50
    assert t.referral_discount(36_000, list_cents=40_000) == 1_000                  # the offer took $40 of $50
    assert t.referral_discount(34_000, list_cents=40_000) == 0                      # the offer took more
    # a quote priced while prices had a cost floor keeps it (quotes last 45 minutes)
    assert t.referral_discount(40_000, floor_cents=38_000) == 2_000
    for a, b in every_journey():
        e = rates.journey(CAT, P[a], P[b])
        amount, _ = rates.introductory(CAT, e.cents, DURING)
        off = t.referral_discount(amount, list_cents=e.cents)
        assert 0 <= off and amount - off >= 50, (a, b)                              # Stripe's minimum charge
        assert e.cents - (amount - off) <= max(e.cents - amount, min((e.cents * 15 + 50) // 100, 5_000)), (a, b)


def test_hourly_is_unchanged():
    p = CAT.params
    assert rates.hourly(CAT, 2) == p["hourly_min_hours"] * p["hourly_cents"] and rates.hourly(CAT, 5) == 75_000


def test_the_owners_pricing_plan_builds_with_the_before_and_after():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("rate_model", Path(__file__).parent.parent / "tools" / "rate_model.py")
    rate_model = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rate_model)
    text = rate_model.plan()
    assert "Before and after" in text and "Largest increases" in text and "No cost floor" in text
    assert "‡" not in text
