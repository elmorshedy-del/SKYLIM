"""Point to point: the formula x the area's level, from the trips Uber Premier SUV was read on (each at its typical
price: Sunday, or pre-dawn in its place, plus the region's rush uplift), plus the journey's tolls; no cost floor
(data.PRICING, app/domain/rates.py, tools/tested_trips.py)."""
from __future__ import annotations

import importlib.util
import math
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


def read_trip(pickup: str, to: str) -> dict:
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


def leveled(places, miles: float) -> float:
    """The price before rounding as data.PRICING describes it: the formula without the shore factor x the journey's
    area level + its tolls."""
    places = tuple(places)
    shore = T["shore_factor"] if any(x.county in T["shore_counties"] for x in places) else 1.0
    return (formula(places, miles) / shore * rates.area_level(CAT, places) * rates.suburb_premium(CAT, places)
            + rates.trip_tolls_cents(CAT, places))


def calculator(miles: float) -> int:
    """The owner's calculator as data.PRICING describes it, worked out here apart from rates.calculator_cents: $5
    steps, the nearest, halves up."""
    c = CAT.params["calculator"]
    raw = (c["base_cents"] + c["per_mile_cents"] * min(miles, c["first_miles"])
           + c["per_mile_after_cents"] * max(miles - c["first_miles"], 0))
    return 500 * math.floor(round(raw) / 500 + 0.5)


def banded(miles: float, cents: float) -> float:
    """A journey's price kept within the band around the owner's calculator (data.PRICING["calculator"]["band"])."""
    low, high = CAT.params["calculator"]["band"]
    return min(max(cents, low * calculator(miles)), high * calculator(miles))


def test_every_price_is_the_formula_times_its_area_level_plus_the_tolls():
    """Every journey: the formula without its shore factor x its area level + its tolls, kept within the band around
    the owner's calculator, never below the minimum fare. Where no level applies (no suburban end, no airport or
    Manhattan at the other end, nothing of its kind read in its region) the level is the shore factor: the formula
    as it stands."""
    for a, b in every_journey():
        pa, pb = P[a], P[b]
        miles = rates.road_miles(CAT, pa, pb)
        assert rates.market_cents(CAT, (pa, pb), miles) == pytest.approx(
            max(banded(miles, leveled((pa, pb), miles)), T.get("minimum_cents", 0))), (a, b)
    for a, b in [("bergen", "essex"), ("manhattan", "jfk"), ("jfk", "ewr"), ("philadelphia", "phl"),
                 ("brooklyn", "lga"), ("bergen", "teb"), ("westchester", "hpn"), ("monmouth", "ocean"),
                 ("staten", "ewr"), ("queens", "manhattan")]:
        pa, pb = P[a], P[b]
        miles = rates.road_miles(CAT, pa, pb)
        assert rates.area_level(CAT, (pa, pb)) == rates.shore_factor(CAT, (pa, pb)), (a, b)
        assert rates.market_cents(CAT, (pa, pb), miles) == pytest.approx(max(banded(
            miles, formula((pa, pb), miles) * rates.suburb_premium(CAT, (pa, pb)) + rates.trip_tolls_cents(CAT, (pa, pb))),
            T.get("minimum_cents", 0))), (a, b)


def test_the_calculator_gives_the_owners_own_targets():
    """The owner's County Midpoint calculator (data.PRICING["calculator"]) gives the targets of the owner's own audit
    (December 2026) on the same road miles: Manhattan 1.5 miles $165, Bergen 16.3 $205, Sussex 60.4 $400, Hartford
    114.7 $665, Cape May 160.3 $880."""
    for miles, dollars in ((1.5, 165), (16.3, 205), (60.4, 400), (114.7, 665), (160.3, 880)):
        assert rates.calculator_cents(CAT, miles) == calculator(miles) == dollars * 100, miles
    assert rates.calculator_cents(replace(CAT, params={**CAT.params, "calculator": None}), 30) == 0


def test_every_price_stays_within_the_band_around_the_owners_calculator():
    """The owner's decision (December 18, 2026): every journey's price, what clients pay while the introductory offer
    runs, is between band[0] and band[1] of the owner's calculator on its road miles (rounded up to $5, never below the
    minimum fare); inside the band it is the formula's, untouched. The Jersey Shore and New Jersey to JFK come down to
    the calculator; Long Island, Westchester, the Hudson Valley and Connecticut come up to 80% of it. "band": None
    switches it off."""
    low, high = CAT.params["calculator"]["band"]
    free = replace(CAT, params={**CAT.params, "calculator": None})
    raised = lowered = 0
    for a, b in every_journey():
        pa, pb = P[a], P[b]
        calc = calculator(rates.road_miles(CAT, pa, pb))
        ours, formula_alone = rates.journey(CAT, pa, pb).cents, rates.journey(free, pa, pb).cents
        assert low * calc <= ours <= max(rates.up5(high * calc), T["minimum_cents"]), (a, b, ours, calc)
        if low * calc <= formula_alone <= high * calc:
            assert ours == formula_alone, (a, b)
        raised += ours > formula_alone
        lowered += ours < formula_alone
    assert raised and lowered, (raised, lowered)
    assert price("monmouth", "jfk") == calculator(rates.road_miles(CAT, P["monmouth"], P["jfk"]))      # the calculator
    nassau = rates.road_miles(CAT, P["nassau"], P["manhattan"])
    assert price("nassau", "manhattan") == rates.up5(max(low * calculator(nassau), T["minimum_cents"]))  # 80% of it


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


def level(a, b) -> float:
    return rates.area_level(CAT, (a, b))


def test_the_princeton_area_prices_as_one_area():
    """Princeton, Princeton Junction (West Windsor), Plainsboro and Lawrenceville, a few miles apart: Uber's readings
    there swing by a third (three of them within the same minute: $448, $460 and $317 to JFK), ours differ only by
    their miles — the same level to within a few percent, to JFK, LaGuardia, Newark and Manhattan alike."""
    read = {t["pickup"]: t for t in TESTED["trips"] if t["to"] == "jfk" and t["pickup"].startswith(
        ("Nassau Inn", "Princeton Junction", "Princeton Forrestal", "Quaker Bridge"))}
    towns = {name: P[address(t["lat"], t["lon"], county=t["county"], label=name)] for name, t in read.items()}
    assert len(towns) == 4
    penn = P[address(40.7497, -73.991, "NY", "manhattan", "Penn Station, New York, NY")]
    for dest in (P["jfk"], P["lga"], P["ewr"], penn):
        levels = [level(x, dest) for x in towns.values()]
        assert max(levels) / min(levels) < 1.05, (dest.code, levels)
    forrestal = next(name for name in read if name.startswith("Princeton Forrestal"))
    # its odd readings ($317 to JFK at rush hour while Princeton Junction read $448, $274 before dawn while Princeton
    # Junction read $375) count for little
    assert price_of(towns[forrestal], P["jfk"]) > read[forrestal]["price_cents"] * 1.2


def test_the_level_moves_smoothly_from_town_to_town():
    """Half a mile further on, the level changes by under 2%: two neighbours pay nearly the same per mile, and a price
    never jumps at a line on the map. One price both ways."""
    penn = P[address(40.7497, -73.991, "NY", "manhattan", "Penn Station, New York, NY")]
    lines = [((40.10, -74.95), (40.95, -74.05), "NJ", "middlesex", (P["jfk"], P["ewr"], penn)),
             ((39.85, -75.10), (40.45, -74.60), "NJ", "burlington", (P["phl"], P["ewr"])),
             ((40.65, -73.70), (40.95, -72.90), "NY", "suffolk", (P["jfk"], P["lga"], P["ewr"], penn)),
             ((41.00, -73.85), (41.30, -72.95), "CT", "fairfield", (P["jfk"], P["lga"], penn))]
    for (lat1, lon1), (lat2, lon2), state, county, dests in lines:
        steps = int(geo.haversine_mi((lat1, lon1), (lat2, lon2)) / 0.5)
        pts = [P[address(lat1 + (lat2 - lat1) * i / steps, lon1 + (lon2 - lon1) * i / steps, state, county)]
               for i in range(steps + 1)]
        for dest in dests:
            levels = [level(x, dest) for x in pts]
            assert all(abs(math.log(b / a)) < 0.02 for a, b in zip(levels, levels[1:])), (state, dest.code)
            assert levels == [level(dest, x) for x in pts]


def test_odd_and_rush_hour_readings_count_less():
    """A calm reading — a Sunday's, or a pre-dawn one in its place — counts in full; one read only at rush hour
    counts rush_only_weight; one far off its neighbours counts in proportion less, so one odd reading can't swing an
    area."""
    m = rates.area_map(CAT)
    by_point = {(r.point, r.kind): r for r in m.readings}

    def to_jfk(pickup: str):
        t = read_trip(pickup, "jfk")
        return by_point[((t["lat"], t["lon"]), "jfk")]

    odd = to_jfk("Princeton Forrestal Village")             # $274 before dawn; Princeton Junction $375
    sunday, dawn, rush = to_jfk("Nassau Inn"), to_jfk("Princeton Junction"), to_jfk("Little Falls")
    assert odd.trust == 1 and odd.weight < 0.6
    assert sunday.trust == dawn.trust == 1 and sunday.weight == dawn.weight == 1
    assert rush.trust == TESTED["rush_only_weight"] < 1
    assert all(0 < r.weight <= 1 for r in m.readings) and sum(r.weight == 1 for r in m.readings) > len(m.readings) / 2


def test_who_gets_an_area_level():
    """An exact address and a county alike (a county priced at its point); JFK and LaGuardia as one kind of trip;
    Manhattan anywhere in it; a ride with stops by its pickup and drop-off. New York City and Pennsylvania: the
    formula (no trip was read from them)."""
    hyatt = read_trip("Hyatt Regency Morristown", "jfk")
    at = P[address(hyatt["lat"], hyatt["lon"])]
    m = rates.area_map(CAT)
    assert level(at, P["jfk"]) != rates.shore_factor(CAT, (at, P["jfk"]))
    county = P["morris"]
    same_spot = P[address(county.lat, county.lon, county="morris")]
    assert level(county, P["jfk"]) == level(same_spot, P["jfk"]) and level(county, P["ewr"]) == level(same_spot, P["ewr"])
    assert level(at, P["lga"]) == level(at, P["jfk"])                                # no NJ trip to LaGuardia read
    times_sq = P[address(40.758, -73.9855, "NY", "manhattan", "New York, NY")]
    harlem = P[address(40.8116, -73.9465, "NY", "manhattan", "New York, NY")]
    assert level(at, times_sq) == level(at, harlem) == level(at, P["manhattan"]) != 1
    ride = (at, P["queens"], P["jfk"])
    miles = rates.route_road_miles(CAT, ride)
    assert rates.route(CAT, list(ride)).cents == rates.up5(leveled(ride, miles))
    assert rates.area_level(CAT, ride) == level(at, P["jfk"])
    brooklyn = P[address(40.6782, -73.9442, "NY", "brooklyn", "Brooklyn, NY")]
    yardley = P[address(40.2454, -74.8460, "PA", "", "Yardley, PA")]
    for x, dest in ((brooklyn, P["jfk"]), (P["manhattan"], P["jfk"]), (yardley, P["ewr"]), (P["philadelphia"], P["phl"]),
                    (at, P["teb"]), (at, P[address(40.7357, -74.1724, county="essex", label="Newark, NJ")])):
        assert level(x, dest) == rates.shore_factor(CAT, (x, dest)) == 1, (x.name, dest.name)
    assert ("jfk", "nj") in m.prior and ("lga", "nj") not in m.prior


def test_far_from_every_reading_the_formula_corrected_by_its_kind():
    """Where no trip of its kind was read within three spreads, the formula x that kind's average level (x the shore
    factor on the shore)."""
    m = rates.area_map(CAT)
    reach = 3 * TESTED["spread_mi"]
    high_point = P[address(41.3209, -74.6618, county="sussex", label="High Point, NJ")]
    cape = P[address(38.9351, -74.9060, county="cape-may", label="Cape May Point, NJ")]
    for x, dest, kind in ((high_point, P["phl"], "phl"), (cape, P["ewr"], "ewr")):
        assert min(geo.haversine_mi(x.point, r.point) for r in m.readings if r.kind == kind and r.region == "nj") > reach
        assert level(x, dest) == pytest.approx(math.exp(m.prior[(kind, "nj")]) * rates.shore_factor(CAT, (x, dest)))
    assert rates.shore_factor(CAT, (cape, P["ewr"])) == T["shore_factor"]


def price_of(a, b) -> int:
    return rates.journey(CAT, a, b).cents


def test_the_tested_trips_are_priced_as_the_tool_says():
    """benchmarks/tested_trips.json holds what tools/tested_trips.py works out: each trip at Uber's typical price — its
    Sunday reading x (1 + the region's rush gap) / 2; with no Sunday reading, its pre-dawn one less the region's
    pre-dawn premium in its place (a premium only where enough trips were read both times); a rush-only reading
    taken back to Sunday by the gap first — the tolls left out of the uplift, in whole cents. A pre-dawn reading
    never replaces a Sunday one."""
    tt = tool("tested_trips")
    trips = list(TESTED["trips"])
    n = tt.premiums(trips)
    gaps = tt.gaps(trips, n)
    nj, ny = gaps["NJ to anywhere"]["rush_over_calm"], gaps["NY/CT to anywhere"]["rush_over_calm"]
    assert len(trips) >= 287 and 1.1 < nj < 1.35 and 1.2 < ny < 1.4
    for v in n.values():
        assert v["over_sunday"] == 1 if v["trips"] < tt.PAIRS else 0.9 < v["over_sunday"] < 1.2, n
    assert n["NY/CT"]["trips"] >= 80 and n["NY/CT"]["over_sunday"] > 1         # few cars about at 3 am
    for t in trips:
        assert t["price_cents"] == tt.typical(t, gaps, n)[0], t["pickup"]
        reg = "NJ" if t["state"] in ("NJ", "PA") else "NY/CT"
        gap, tolls = (nj if reg == "NJ" else ny), t["tolls_cents"] / 100
        if t["calm"]:
            calm = sorted(t["calm"])[len(t["calm"]) // 2] if len(t["calm"]) % 2 else None
            if calm is not None:
                assert t["price_cents"] == round(((calm - tolls) * (1 + gap) / 2 + tolls) * 100), t["pickup"]
            assert t["how"].startswith("Sunday +")
        elif t["night"]:
            if len(t["night"]) == 1:
                night = (t["night"][0] - tolls) / n[reg]["over_sunday"]
                assert t["price_cents"] == round((night * ((1 + gap) / 2) + tolls) * 100), t["pickup"]
            assert t["how"].startswith("pre-dawn ")
        else:
            assert t["how"] == "rush hour only"


def test_the_site_sits_close_to_uber_where_it_was_read_and_where_it_wasnt():
    """Our price beside each tested trip's typical price, and on towns it never saw (each tested town priced with
    its own readings left out; its trips read calm, on a Sunday or before dawn — the towns read only before dawn are
    the hardest, Uber charging some of them far less than their neighbours): closer to Uber than the formula alone,
    both ways. Measured before the owner's markups on Uber's level: the suburb premium and the minimum fare
    (December 16, 2026) and the band around the owner's calculator (December 18). Each has its own test; they move
    prices away from Uber on purpose."""
    tt = tool("tested_trips")
    t = CAT.params["tariff"]
    at_uber = replace(CAT, params={**CAT.params, "calculator": None,
                                   "tariff": {**t, "minimum_cents": 0,
                                              "suburb_premium": {**t["suburb_premium"], "factor": 1.0}}})
    ours, alone, unseen = tt.accuracy(at_uber, price=tt.site_cents), tt.accuracy(at_uber), tt.unseen(at_uber)
    assert ours["count"] >= 287 and ours["mean"] < 10 and ours["within15"] >= 80, ours
    assert unseen["count"] >= 260 and unseen["mean"] < 12 and unseen["within15"] >= 72, unseen
    assert ours["mean"] < alone["mean"] and unseen["mean"] < alone["mean"], (ours, unseen, alone)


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
    miles = rates.road_miles(CAT, P[asbury], P["jfk"])
    expect = (T["nj"]["base_cents"] + T["nj"]["airport_cents"]["jfk"] + T["nj"]["per_mile_cents"]
              * T["nj"]["first_miles"] + T["nj"]["per_mile_after_cents"] * (miles - 15))
    assert miles > T["nj"]["first_miles"] == 15
    assert e.cents == rates.up5(banded(miles, expect * rates.area_level(CAT, (P[asbury], P["jfk"]))
                                       + rates.trip_tolls_cents(CAT, (P[asbury], P["jfk"]))))
    inland = points.encode(lat=40.2204, lon=-74.0121, state="NJ", county="middlesex", label="x", key=KEY)
    assert rates.area_level(CAT, (P[asbury], P["jfk"])) / rates.area_level(CAT, (P[inland], P["jfk"])) == \
        pytest.approx(T["shore_factor"] ** (TESTED["formula_weight"] / (TESTED["formula_weight"] + sum(
            math.exp(-geo.haversine_mi(P[asbury].point, r.point) ** 2 / (2 * TESTED["spread_mi"] ** 2)) * r.trust * r.weight
            for r in rates.area_map(CAT).readings if r.kind == "jfk" and r.region == "nj"
            and geo.haversine_mi(P[asbury].point, r.point) < 3 * TESTED["spread_mi"]))))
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
    plain = replace(CAT, uber=None, params={k: v for k, v in CAT.params.items() if k != "uber_benchmark"})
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
    """Off every regular price, rounded down to $5 (never less than the percentage shown). The formula gives the price
    clients pay while it runs (data.PRICING["introductory"]["formula_gives"]): the offer lands back on it."""
    pct = CAT.params["introductory"]["percent_off"]
    for a, b in every_journey():
        e = rates.journey(CAT, P[a], P[b])
        regular = rates.regular_cents(CAT, e.cents)
        amount, offer = rates.introductory(CAT, regular, DURING)
        assert offer and amount % 500 == 0 and regular % 500 == 0, (a, b)
        assert amount == int(regular * (100 - pct) / 100) // 500 * 500 <= regular * (100 - pct) / 100, (a, b)
        assert amount == e.cents, (a, b)
        assert offer["off_cents"] == regular - amount > 0 and offer["percent_off"] == pct
        assert offer["limited"] is False
        assert rates.introductory(CAT, regular, AFTER) == (regular, None)


def test_a_friends_discount_does_not_stack_on_the_offer():
    t = StarsTerms.build("t", data.STARS["settings"], star_value_cents=5, min_fare_cents=rates.minimum_cents(CAT))
    assert t.referral_discount(40_000) == 5_000                                     # 15%, at most $50
    assert t.referral_discount(36_000, list_cents=40_000) == 1_000                  # the offer took $40 of $50
    assert t.referral_discount(34_000, list_cents=40_000) == 0                      # the offer took more
    # a quote priced while prices had a cost floor keeps it (quotes last 45 minutes)
    assert t.referral_discount(40_000, floor_cents=38_000) == 2_000
    for a, b in every_journey():
        regular = rates.regular_cents(CAT, rates.journey(CAT, P[a], P[b]).cents)
        amount, _ = rates.introductory(CAT, regular, DURING)
        off = t.referral_discount(amount, list_cents=regular)
        assert 0 <= off and amount - off >= 50, (a, b)                              # Stripe's minimum charge
        assert regular - (amount - off) <= max(regular - amount, min((regular * 15 + 50) // 100, 5_000)), (a, b)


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
    assert "The area's level" in text and "Morristown → JFK" in text and "Plainsboro → JFK" in text
    assert "full_mi" not in text and "halfway price" not in text
    assert "‡" not in text


def test_suburb_premium_lifts_new_york_outside_the_city_and_connecticut_only():
    """Long Island, Westchester, the Hudson Valley and Connecticut pay the suburb premium on the "ny_ct" tariff;
    New Jersey, Pennsylvania and trips within New York City don't (data.PRICING["tariff"]["suburb_premium"])."""
    f = T["suburb_premium"]["factor"]
    prem = lambda a, b: rates.suburb_premium(CAT, (P[a], P[b]))                     # noqa: E731
    for a, b in [("westchester", "jfk"), ("nassau", "jfk"), ("suffolk", "lga"), ("fairfield", "jfk"),
                 ("fairfield", "ewr"), ("westchester", "manhattan"), ("dutchess", "jfk")]:
        if a in P and b in P:
            assert prem(a, b) == f, (a, b)
    for a, b in [("bergen", "jfk"), ("morris", "ewr"), ("manhattan", "jfk"), ("brooklyn", "lga"),
                 ("jfk", "ewr"), ("philadelphia", "phl"), ("fairfield", "bergen")]:
        if a in P and b in P:
            assert prem(a, b) == 1.0, (a, b)


def test_no_journey_costs_less_than_the_minimum():
    for a, b in every_journey():
        pa, pb = P[a], P[b]
        assert rates.market_cents(CAT, (pa, pb), rates.road_miles(CAT, pa, pb)) >= T["minimum_cents"], (a, b)
