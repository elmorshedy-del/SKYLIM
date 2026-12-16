"""Point to point: the trips Uber Premier SUV was read on at their halfway price, a formula for every other journey,
plus the journey's tolls; no cost floor (data.PRICING, app/domain/rates.py, tools/tested_trips.py)."""
from __future__ import annotations

import importlib.util
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

import data
from app.config import LOCAL_TZ
from app.domain import geo, points, rates
from app.domain.catalog import Catalog
from app.domain.pricing import route_class
from app.domain.rewards import StarsTerms

CAT = Catalog.from_module(data)
P = CAT.places
T = CAT.params["tariff"]
TESTED = CAT.params["tested_trips"]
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


def tool(name: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parent.parent / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def address(lat: float, lon: float, state: str = "NJ", county: str = "morris", label: str = "Morristown, NJ") -> str:
    return points.encode(lat=lat, lon=lon, state=state, county=county, label=label, key=KEY)


def tested(pickup: str, to: str) -> dict:
    """The tested trip from a pickup whose name starts with `pickup` to an airport code."""
    return next(t for t in TESTED["trips"] if t["pickup"].startswith(pickup) and t["to"] == to)


def bare(a: str, b: str, miles: float) -> float:
    """The formula without the tolls, for these two places on these road miles."""
    return rates.tariff_cents(CAT, (P[a], P[b]), miles)


def formula(places, miles: float) -> float:
    """The formula as data.PRICING describes it, worked out here apart from rates.tariff_cents."""
    ground = [x for x in places if x.kind != "airport"]
    r = T["ny_ct" if ground and all(x.state in ("NY", "CT") for x in ground) else "nj"]
    first = r.get("first_miles", 0)
    mileage = (r["per_mile_cents"] * min(miles, first) + r["per_mile_after_cents"] * max(miles - first, 0)
               if first else r["per_mile_cents"] * miles)
    airport = max(r.get("airport_cents", {}).get(places[0].code, 0), r.get("airport_cents", {}).get(places[-1].code, 0))
    factor = T["shore_factor"] if any(x.county in T["shore_counties"] for x in places) else 1.0
    if any(x.county == "manhattan" for x in places) and "airport" not in (places[0].kind, places[-1].kind):
        factor *= T["manhattan_factor"]
    return factor * (r["base_cents"] + airport + mileage)


def test_the_formula_is_the_tariff_plus_the_tolls():
    """Between the catalog's places (no exact address, so no tested town) every price is the formula."""
    for a, b in every_journey():
        pa, pb = P[a], P[b]
        miles = rates.road_miles(CAT, pa, pb)
        expect = formula((pa, pb), miles) + rates.trip_tolls_cents(CAT, (pa, pb))
        assert rates.market_cents(CAT, (pa, pb), miles) == pytest.approx(max(expect, T.get("minimum_cents", 0))), (a, b)


def test_new_jersey_and_new_york_pay_their_own_tariff():
    """New Jersey and Pennsylvania (and between two airports) pay one tariff; New York, the city included, and
    Connecticut another. A commercial airport doesn't decide it: where the journey's other end is."""
    region = lambda *codes: rates.region([P[c] for c in codes])                      # noqa: E731
    assert region("bergen", "jfk") == region("morris", "manhattan") == region("camden", "phl") == "nj"
    assert region("philadelphia", "jfk") == region("fairfield", "bergen") == "nj"
    assert region("jfk", "ewr") == region("lga", "phl") == "nj"                       # between two airports
    assert region("manhattan", "teb") == "nj"                                         # Teterboro is in New Jersey
    assert region("nassau", "jfk") == region("manhattan", "jfk") == region("westchester", "ewr") == "ny_ct"
    assert region("fairfield", "lga") == region("brooklyn", "queens") == "ny_ct"
    nj, ny = T["nj"], T["ny_ct"]
    assert bare("bergen", "essex", 10) == pytest.approx(nj["base_cents"] + nj["per_mile_cents"] * 10)
    # the first miles cost more: per_mile_cents up to first_miles, per_mile_after_cents after
    assert bare("bergen", "essex", 25) == pytest.approx(
        nj["base_cents"] + nj["per_mile_cents"] * nj["first_miles"] + nj["per_mile_after_cents"] * (25 - nj["first_miles"]))
    assert nj["per_mile_cents"] > nj["per_mile_after_cents"]
    assert bare("nassau", "jfk", 20) == pytest.approx(ny["base_cents"] + ny["per_mile_cents"] * 20)   # JFK adds nothing
    assert bare("westchester", "ewr", 30) == pytest.approx(
        ny["base_cents"] + ny["airport_cents"]["ewr"] + ny["per_mile_cents"] * 30)


def test_airports_the_shore_and_manhattan_add_what_the_tariff_says():
    """Same road miles: a JFK end adds the JFK amount; a Jersey Shore end multiplies by the shore factor; Manhattan
    multiplies by the Manhattan factor unless an end is a commercial airport."""
    nj = T["nj"]
    assert bare("bergen", "jfk", 30) - bare("bergen", "queens", 30) == pytest.approx(nj["airport_cents"]["jfk"])
    assert bare("morris", "ewr", 30) - bare("morris", "union", 30) == pytest.approx(nj["airport_cents"]["ewr"])
    assert bare("monmouth", "phl", 50) / bare("burlington", "phl", 50) == pytest.approx(T["shore_factor"])
    assert bare("bergen", "manhattan", 30) / bare("bergen", "queens", 30) == pytest.approx(T["manhattan_factor"])
    assert bare("manhattan", "teb", 12) == pytest.approx(T["manhattan_factor"] * (nj["base_cents"] + nj["per_mile_cents"] * 12))
    assert bare("manhattan", "jfk", 17) == pytest.approx(T["ny_ct"]["base_cents"] + T["ny_ct"]["per_mile_cents"] * 17)
    assert nj["airport_cents"]["jfk"] > nj["airport_cents"]["ewr"] > 0
    assert all("teb" not in T[r].get("airport_cents", {}) and "mmu" not in T[r].get("airport_cents", {})
               for r in ("nj", "ny_ct"))


def test_every_tested_trip_costs_its_halfway_price_both_ways():
    """From where Uber was read to the same drop-off: the trip's own price, whatever the road miles."""
    tt = tool("tested_trips")
    for t in TESTED["trips"]:
        a, b = tt.places(CAT, t)
        assert price_of(a, b) == price_of(b, a) == t["price_cents"], t["pickup"]
    a, b = tt.places(CAT, tested("Hyatt Regency Morristown", "jfk"))
    far = replace(CAT, params={**CAT.params, "road_miles": {(a.code, b.code): 80.0}})
    assert rates.journey(far, a, b).cents == tested("Hyatt Regency Morristown", "jfk")["price_cents"]


def price_of(a, b) -> int:
    return rates.journey(CAT, a, b).cents


def test_an_address_in_a_tested_town_costs_the_towns_price():
    """Anywhere within full_mi of a tested pickup (the nearest one deciding), the town's price; further out the
    formula takes over, part of the way to fade_mi and all of it beyond."""
    hyatt = tested("Hyatt Regency Morristown", "jfk")
    near = P[address(hyatt["lat"] - 0.0145, hyatt["lon"])]          # a mile south: Morris Plains is three north
    assert geo.haversine_mi(near.point, (hyatt["lat"], hyatt["lon"])) < TESTED["full_mi"]
    assert price_of(near, P["jfk"]) == price_of(P["jfk"], near) == hyatt["price_cents"]

    def plain(x) -> int:
        miles = rates.road_miles(CAT, x, P["jfk"])
        return rates.up5(rates.tariff_cents(CAT, (x, P["jfk"]), miles) + rates.trip_tolls_cents(CAT, (x, P["jfk"])))
    part = P[address(hyatt["lat"] - 0.0435, hyatt["lon"])]          # three miles south
    lo, hi = sorted((plain(part), hyatt["price_cents"]))
    assert lo <= price_of(part, P["jfk"]) <= hi
    out = P[address(hyatt["lat"] - 0.087, hyatt["lon"])]            # six miles south: no tested pickup within four
    assert min(geo.haversine_mi(out.point, (t["lat"], t["lon"])) for t in TESTED["trips"] if t["to"] == "jfk") > \
        TESTED["fade_mi"]
    assert price_of(out, P["jfk"]) == plain(out)


def test_a_tested_price_needs_an_exact_address_and_the_same_drop_off():
    hyatt = tested("Hyatt Regency Morristown", "jfk")
    at = P[address(hyatt["lat"], hyatt["lon"])]
    # a county as a whole is the formula's, even where it holds tested towns
    assert price_of(P["morris"], P["jfk"]) == rates.up5(formula((P["morris"], P["jfk"]), rates.road_miles(
        CAT, P["morris"], P["jfk"])) + rates.trip_tolls_cents(CAT, (P["morris"], P["jfk"])))
    # no New Jersey trip to LaGuardia was read: the formula
    lga = rates.road_miles(CAT, at, P["lga"])
    assert price_of(at, P["lga"]) == rates.up5(formula((at, P["lga"]), lga) + rates.trip_tolls_cents(CAT, (at, P["lga"])))
    # Penn Station was read: anywhere in Midtown near it costs that price, the far end of Manhattan doesn't
    penn = next(t for t in TESTED["trips"] if t["pickup"].startswith("Hyatt Regency Morristown")
                and isinstance(t["to"], dict) and t["to"]["county"] == "manhattan")
    times_sq = P[address(40.758, -73.9855, "NY", "manhattan", "New York, NY")]
    harlem = P[address(40.8116, -73.9465, "NY", "manhattan", "New York, NY")]
    assert price_of(at, times_sq) == penn["price_cents"]
    miles = rates.road_miles(CAT, at, harlem)
    assert price_of(at, harlem) == rates.up5(formula((at, harlem), miles) + rates.trip_tolls_cents(CAT, (at, harlem)))
    # a ride with a stop on the way is the formula's
    ride = rates.route(CAT, [at, P["queens"], P["jfk"]])
    miles = rates.route_road_miles(CAT, (at, P["queens"], P["jfk"]))
    assert ride.cents == rates.up5(formula((at, P["queens"], P["jfk"]), miles)
                                   + rates.trip_tolls_cents(CAT, (at, P["queens"], P["jfk"])))


def test_the_tested_trips_are_priced_as_the_tool_says():
    """benchmarks/tested_trips.json holds what tools/tested_trips.py works out: halfway between the calm and the rush
    reading, the other side from Uber's measured gap where only one was read, rounded up to $5."""
    tt = tool("tested_trips")
    trips = list(TESTED["trips"])
    gaps = tt.gaps(trips)
    assert len(trips) >= 262 and gaps["NJ to anywhere"]["rush_over_calm"] > 1 and gaps["NY/CT to anywhere"][
        "rush_over_calm"] > 1
    for t in trips:
        assert t["price_cents"] == tt.halfway(t, gaps)[0] and t["price_cents"] % 500 == 0, t["pickup"]
        if t["calm"] and t["rush"]:
            assert min(t["calm"] + t["rush"]) - 5 <= t["price_cents"] / 100 <= max(t["calm"] + t["rush"]) + 5


def test_the_formula_sits_close_to_the_tested_trips():
    """The formula alone on each tested trip's road miles and tolls, beside the trip's halfway price: the measure of
    how it prices a journey that wasn't read."""
    acc = tool("tested_trips").accuracy(CAT)
    assert acc["count"] >= 262 and acc["mean"] < 13.5 and acc["within15"] >= 65, acc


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
    miles = rates.road_miles(CAT, P[asbury], P["jfk"])                             # no tested town near Asbury Park
    expect = T["shore_factor"] * (T["nj"]["base_cents"] + T["nj"]["airport_cents"]["jfk"] + T["nj"]["per_mile_cents"]
                                  * T["nj"]["first_miles"] + T["nj"]["per_mile_after_cents"] * (miles - 15))
    assert miles > T["nj"]["first_miles"] == 15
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
    assert "The tested towns" in text and "Morristown → JFK" in text
    assert "‡" not in text
