"""Pricing: one implementation shared by live quotes, the website and the tools. docs/PRICING.md tells the whole story.

Point to point, one price at any hour, any day, the same both ways, all-in. Two prices are fixed points, each with its
evidence on file, and ours is a place between them:

    uber_cents    what Uber's Premier SUV typically costs (the owner's readings, benchmarks/tested_trips.json)
    elite_cents   what Elite Rides NJ, the company closest to ours, charges (benchmarks/elite_rides_nj.json)

    price = Uber + position x (Elite - Uber), never below the minimum fare, rounded up to $5      (market_cents)

The position, 0 at Uber to 1 at Elite, is the plan's for the journey's group (plan_group, position): data.PRICING["plans"]
holds the plans, data.PRICING["plan"] names the one in use. To charge more or less somewhere, change the plan, not this
file. A small party (the Solo & Couples Rate) pays data.PRICING["sedan_share"] of that price in the same car
(small_party_cents). An Estimate carries both prices. tools/price_plans.py shows any trip under every plan.

Uber's price is a formula and a map of levels. The formula (tariff_cents) is

    (base + airport amount + per mile x passenger road miles) x Manhattan x the Jersey Shore

New Jersey and Pennsylvania journeys follow one tariff, New York's and Connecticut's another (region). The shore factor
applies where any place of the journey is on the Jersey Shore, the Manhattan factor where any place is in Manhattan
and neither end is a commercial airport, and the airport amount is the larger of the two ends'. The level comes from
the trips Uber was read on (tools/tested_trips.py): between a suburban place and an airport or Manhattan, the levels
of the trips read around it, nearer ones counting more, a calm reading (a Sunday's, or a pre-dawn one) more than a
rush-hour one, an odd reading less, so the price moves smoothly from one town to the next and only with distance
(area_map, area_level). Far from every reading, and on every other journey, it is the formula, corrected by how far the
formula sits from Uber on that kind of trip on average.

The tolls are the journey's own, one way, and the same both ways (trip_tolls_cents): Google's toll estimate for the
route where the quote service has one (app/services/maps.py puts it in params["route_tolls"]), else the crossings the
journey makes. There is no cost floor: the price is the market's, and a discount takes off what it says. Hourly service
is a published all-inclusive rate with a minimum.

Places are the catalog's or exact addresses (domain/points.py); road miles are Google's for an exact address where
the quote service found them (params["road_miles"]), else the road model below. The car's commitment (the drive out,
the wait, the journey, the drive back) is still worked out here: it schedules the car and decides which journeys are
quoted personally (Estimate.committed_minutes), but it no longer sets a price.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime

from ..config import LOCAL_TZ
from . import geo
from .catalog import Catalog, Place
from .points import KIND as ADDRESS

NY_EAST = {"NY", "CT"}
WEST = {"NJ", "PA"}            # west of the Hudson: the Port Authority crossings are paid going east, into New York


@dataclass(frozen=True)
class Estimate:
    cents: int                 # the price: the formula, rounded up to $5
    small_party_cents: int     # a small party's price (small_party_cents); the same as cents where it saves nothing
    loaded_minutes: int        # the client's journey, off-peak
    committed_minutes: int     # everything the vehicle is unavailable for
    miles: int                 # everything the vehicle drives: out, the journey, back
    tolls_cents: int           # the journey's tolls in the price, one way
    road_miles: float = 0.0    # the client's journey, as priced


def _leg(cat: Catalog, a: Place, b: Place, crossing: float = 0) -> tuple[float, float]:
    return geo.leg(way(cat, a, b, minutes=True), cat.params, crossing)


def up5(cents: float) -> int:
    """Rounded up to the next whole $5, as every fare is (from whole cents, so float noise can't add $5)."""
    return int(math.ceil(round(cents) / 500) * 500)


def price_reference(cat: Catalog) -> Place:
    """Where the car is assumed to come from and go back to when its commitment to a journey is worked out.

    data.PRICING["price_reference"] (Midtown): the city's cars sit there, and with back-to-back trips ours often
    will too. Scheduling against real bookings uses the real home base (data.OPERATIONS["home_base"]).
    """
    code = cat.params.get("price_reference")
    return cat.places[code] if code else cat.base


def hop(cat: Catalog, a: Place, b: Place) -> tuple[float, float]:
    """(planning miles, off-peak minutes) from one point of a ride to the next. A stop in the same place as the
    point before it costs no drive and no crossing: the car is already there."""
    if a.code == b.code:
        return 0.0, 0.0
    return _leg(cat, a, b, max(a.crossing_min, b.crossing_min))


def _commitment(cat: Catalog, places, direct: bool) -> tuple[float, float, float]:
    """(the journey's off-peak minutes, the minutes the car is committed, the miles it drives) for a ride through
    `places` in turn: out from the price reference, waiting at the pickup, each leg (direct: one leg, pickup to
    drop-off), a short dwell at each stop, the drop-off and the empty drive back."""
    p = cat.params
    base = price_reference(cat)
    origin, dest = places[0], places[-1]
    app_mi, app_min = _leg(cat, base, origin, origin.crossing_min * 0.5)
    if direct:
        load_mi, load_min = _leg(cat, origin, dest, max(origin.crossing_min, dest.crossing_min))
    else:
        legs = [hop(cat, a, b) for a, b in zip(places, places[1:])]
        load_mi, load_min = sum(x[0] for x in legs), sum(x[1] for x in legs)
    ret_mi, ret_min = _leg(cat, dest, base, dest.crossing_min * 0.5)
    wait = p["airport_wait_min"] if origin.is_airport else p["early_arrival_min"]
    committed = (max(p["min_approach_min"], app_min) + wait + load_min * p["traffic_allowance"]
                 + (len(places) - 2) * p["stop_dwell_min"] + p["curbside_min"]
                 + ret_min * p["return_traffic_allowance"])
    return load_min, committed, app_mi + load_mi + ret_mi


def _priced(cat: Catalog, places, road: float, direct: bool) -> Estimate:
    load_min, committed, miles = _commitment(cat, places, direct)
    return Estimate(cents=up5(market_cents(cat, places, road)),
                    small_party_cents=small_party_cents(cat, places, road), loaded_minutes=round(load_min),
                    committed_minutes=round(committed), miles=round(miles), tolls_cents=trip_tolls_cents(cat, places),
                    road_miles=round(road, 1))


def transfer(cat: Catalog, origin: Place, dest: Place) -> Estimate:
    """A journey from origin to dest: its price (the formula on the passenger road miles) and the car's commitment."""
    return _priced(cat, (origin, dest), road_miles(cat, origin, dest), direct=True)


journey = transfer


def route(cat: Catalog, places) -> Estimate:
    """A ride with stops on the way (a changed ride, docs/RIDE-CHANGES.md): the formula on the passenger road miles
    through every place, and the car's commitment with a short dwell at each stop. With no stops it is transfer()
    exactly (between two different places)."""
    places = tuple(places)
    return _priced(cat, places, route_road_miles(cat, places), direct=False)


def route_road_miles(cat: Catalog, places) -> float:
    """Passenger road miles of a ride with stops: each leg in turn (road_miles)."""
    return sum(road_miles(cat, a, b) for a, b in zip(places, places[1:]))


def road_miles(cat: Catalog, a: Place, b: Place) -> float:
    """Driving distance of the client's journey: Google's for an exact address (params["road_miles"]); to or from an
    airport or Manhattan, the nearest town's measured drive (domain/roads.py); otherwise straight line x a road factor
    fitted on measured routes (short urban trips wind more than long highway runs)."""
    if a.code == b.code:
        return 0.0
    p = cat.params
    known = p.get("road_miles", {})
    for key in ((a.code, b.code), (b.code, a.code)):
        if key in known:
            return float(known[key])
    measured = _measured_miles(cat, a, b)
    if measured is not None:
        return measured
    points = way(cat, a, b)
    return sum(_road(p, x, y) for x, y in zip(points, points[1:]))


def _measured_miles(cat: Catalog, a: Place, b: Place) -> float | None:
    """The drive between an airport or Manhattan and anywhere else, off the measured road miles (domain/roads.py); None
    for any other journey. Between two such places it is measured from each and averaged: the same both ways."""
    roads, found = cat.params.get("roads"), []
    for here, there in ((a, b), (b, a)) if roads else ():
        hub = "manhattan" if there.county == "manhattan" else there.code
        if hub in roads.hubs and not here.county == there.county == "manhattan":
            found.append(roads.miles(here.point, hub, there.point, cat.params["road_factor"]))
    return None if not found or None in found else sum(found) / len(found)


def way(cat: Catalog, a: Place, b: Place, *, minutes: bool = False) -> tuple[tuple[float, float], ...]:
    """The points a drive from a to b is measured through, for its miles (or its minutes): the two ends and, where
    the roads go around water, the place they all pass (PRICING["road_via"]). An exact address goes the way its
    county does."""
    def among(place: Place, codes) -> bool:
        return place.code in codes or place.county in codes

    for rule in cat.params.get("road_via", ()):
        if minutes and rule.get("miles_only"):
            continue
        for here, there in ((a, b), (b, a)):
            if among(here, rule["from"]) and (among(there, rule["to"]) if "to" in rule
                                              else there.lat > rule["north_of"]):
                return a.point, tuple(rule["through"]), b.point
    return a.point, b.point


def _road(p, x: tuple[float, float], y: tuple[float, float]) -> float:
    s = geo.haversine_mi(x, y)
    return s * (p["road_factor"] + p["road_factor_near"] * math.exp(-s / p["road_factor_scale_mi"]))


def shore(cat: Catalog, place: Place) -> bool:
    """On the Jersey Shore (PRICING["tariff"]["shore_counties"]): the county, or an exact address in it."""
    return place.county in cat.params["tariff"].get("shore_counties", ())


def region(places) -> str:
    """The tariff a journey pays (PRICING["tariff"]): "nj" when any place of it that isn't a commercial airport is in
    New Jersey or Pennsylvania, and between two airports; "ny_ct" otherwise (New York, the city included, and
    Connecticut)."""
    ground = [x for x in places if x.kind != "airport"]
    return "ny_ct" if ground and all(x.state in NY_EAST for x in ground) else "nj"


def airport_cents(cat: Catalog, place: Place, tariff: str = "nj") -> int:
    """What a trip to or from this place adds under that tariff (PRICING["tariff"][tariff]["airport_cents"])."""
    return cat.params["tariff"][tariff].get("airport_cents", {}).get(place.code, 0)


def crossing_tolls_cents(cat: Catalog, places) -> int:
    """The crossings a journey through these places makes, one way, the same both ways — the tolls when Google's
    estimate isn't available: the Hudson between New Jersey or Pennsylvania and New York or Connecticut (Port
    Authority, paid going into New York), an MTA crossing (the place's "mta"), the Manhattan congestion charge when
    any place is in the zone, and the Delaware between Pennsylvania and New Jersey (paid going into Pennsylvania)."""
    p = cat.params
    states = {x.state for x in places}
    t = p["mta_bridge_cents"] * max(x.mta for x in places)
    if states & WEST and states & NY_EAST:
        t += p["panynj_crossing_cents"]
    if any(x.cbd for x in places):
        t += p["cbd_net_cents"]
    if "PA" in states and states - {"PA"}:
        t += p["delaware_bridge_cents"]
    return round(t)


def trip_tolls_cents(cat: Catalog, places) -> int:
    """The journey's tolls in the price, one way: Google's estimate for each leg, at E-ZPass rates in the direction
    the crossings are paid (params["route_tolls"], app/services/maps.py) — the New Jersey Turnpike, the Parkway, the
    Atlantic City Expressway and every bridge and tunnel on the road actually driven — else the crossings
    (crossing_tolls_cents). Where any place is in the Manhattan zone, never less than the crossings: the zone charge
    is per trip, and Google's estimate may leave it out."""
    places = tuple(places)
    crossings = crossing_tolls_cents(cat, places)
    known = cat.params.get("route_tolls") or {}
    legs = [(a, b) for a, b in zip(places, places[1:]) if a.code != b.code]
    if not legs:
        return crossings
    total = 0
    for a, b in legs:
        leg = known.get((a.code, b.code), known.get((b.code, a.code)))
        if leg is None:
            return crossings
        total += int(leg)
    if any(x.cbd for x in places):
        total = max(total, crossings)
    return total


def shore_factor(cat: Catalog, places) -> float:
    """PRICING["tariff"]["shore_factor"] where any place of the journey is on the Jersey Shore, else 1."""
    return cat.params["tariff"].get("shore_factor", 1.0) if any(shore(cat, x) for x in places) else 1.0


def tariff_cents(cat: Catalog, places, miles: float, *, with_shore: bool = True) -> float:
    """The formula without the tolls (PRICING["tariff"]): the journey's tariff (region) — its base + the larger airport
    amount of the two ends + the rate per mile (per_mile_cents for the first first_miles, then per_mile_after_cents)
    — x the shore factor where any place is on the Jersey Shore (unless not with_shore) x the Manhattan factor where
    any place is in Manhattan and neither end is a commercial airport."""
    places = tuple(places)
    t = cat.params["tariff"]
    reg = region(places)
    r = t[reg]
    first = r.get("first_miles", 0)
    if first:
        mileage = r["per_mile_cents"] * min(miles, first) + r["per_mile_after_cents"] * max(miles - first, 0.0)
    else:
        mileage = r["per_mile_cents"] * miles
    airport = max(airport_cents(cat, places[0], reg), airport_cents(cat, places[-1], reg))
    factor = shore_factor(cat, places) if with_shore else 1.0
    if any(x.county == "manhattan" for x in places) and "airport" not in (places[0].kind, places[-1].kind):
        factor *= t.get("manhattan_factor", 1.0)
    return factor * (r["base_cents"] + airport + mileage)


# ---- area pricing: the trips Uber was read on (PRICING["tested_trips"], benchmarks/tested_trips.json) ----

def drop_off_kind(cat: Catalog, place: Place) -> str | None:
    """What the tested trips are grouped by at the far end: a commercial airport's code (JFK and LaGuardia as one,
    PRICING["tested_trips"]["alike"]: the same crossings into New York, read alike), "manhattan" anywhere in
    Manhattan, else None (no area level)."""
    if place.kind == "airport":
        return (cat.params.get("tested_trips") or {}).get("alike", {}).get(place.code, place.code)
    if place.county == "manhattan":
        return "manhattan"
    return None


def suburban(place: Place) -> bool:
    """Where an area's level applies: an exact address or a county in New Jersey, Connecticut, or New York outside the
    city. New York City, Philadelphia and the airports are the formula's (no trip was read from them)."""
    return (place.kind in (ADDRESS, "area") and place.state in ("NJ", "NY", "CT") and not place.nyc
            and place.county != "manhattan")


@dataclass(frozen=True)
class Reading:
    """A tested trip as the area map uses it."""
    kind: str                      # drop_off_kind of its drop-off
    region: str                    # its tariff region
    point: tuple[float, float]     # where it was read
    level: float                   # ln(Uber's typical price, tolls aside / the formula on its miles without the shore factor)
    shore: float                   # ln(its own shore factor)
    trust: float                   # 1 read calm (a Sunday, or before dawn); PRICING["tested_trips"]["rush_only_weight"]
    #                                read at rush hour only
    weight: float                  # how much it counts beside its neighbours: less the further off them it is


@dataclass(frozen=True)
class AreaMap:
    readings: tuple                # Reading
    prior: dict                    # (kind, region) -> ln(the kind's average level over the full formula)


_MAPS: dict = {}


def _spot(lat: float, lon: float, state: str, county: str, label: str) -> Place:
    return Place(code=f"read:{lat},{lon}", name=label, short=label, kind=ADDRESS, state=state, group="", lat=lat,
                 lon=lon, county=county)


def area_map(cat: Catalog) -> AreaMap | None:
    """The tested trips to an airport or Manhattan, each with how much it counts (worked out once per catalog and
    tariff). A trip's level is its typical price (benchmarks/tested_trips.json: the Sunday reading, or the pre-dawn one
    in its place, plus the region's average rush uplift, tools/tested_trips.py), tolls aside, over the formula on its
    own road miles. A reading is then set beside its neighbours (the same kind of trip, from other towns within
    reach): one off them by more than off_tolerance (a share of the price) counts in proportion less, so one odd
    reading can't swing an area."""
    cfg = cat.params.get("tested_trips") or {}
    trips = cfg.get("trips") or ()
    if not trips:
        return None
    tag = (id(trips), json.dumps(cat.params["tariff"], sort_keys=True, default=str),
           json.dumps({k: v for k, v in cfg.items() if k != "trips"}, sort_keys=True, default=str))
    held = _MAPS.get(tag)
    if held is not None and held[0] is trips:
        return held[1]
    rows = []
    for t in trips:
        to = t["to"]
        if isinstance(to, str):
            dest = cat.places[to]
        elif to["county"] == "manhattan":
            dest = _spot(to["lat"], to["lon"], "NY", "manhattan", to["name"])
        else:
            continue                                   # between two addresses: the formula's
        pickup = _spot(t["lat"], t["lon"], t["state"], t["county"], t["pickup"])
        kind = drop_off_kind(cat, dest)
        base = tariff_cents(cat, (pickup, dest), t["road_miles"], with_shore=False)
        rest = t["price_cents"] - t["tolls_cents"]
        if kind is None or base <= 0 or rest <= 0:
            continue
        rows.append(dict(kind=kind, region=region((pickup, dest)), point=(t["lat"], t["lon"]),
                         level=math.log(rest / base), shore=math.log(shore_factor(cat, (pickup, dest))),
                         trust=1.0 if t["calm"] or t.get("night") else cfg["rush_only_weight"], weight=1.0))
    spread, w0, tol = cfg["spread_mi"], cfg["formula_weight"], cfg["off_tolerance"]
    near = [[(j, math.exp(-d * d / (2 * spread * spread))) for j, u in enumerate(rows)
             if u["kind"] == r["kind"] and u["region"] == r["region"]
             and 0.05 <= (d := geo.haversine_mi(r["point"], u["point"])) < 3 * spread] for r in rows]

    def priors() -> dict:
        sums: dict = {}
        for r in rows:
            w = r["trust"] * r["weight"]
            n, d = sums.get((r["kind"], r["region"]), (0.0, 0.0))
            sums[(r["kind"], r["region"])] = (n + w * (r["level"] - r["shore"]), d + w)
        return {k: n / d for k, (n, d) in sums.items() if d > 0}

    for _ in range(3):                                 # each reading beside its neighbours (its own town aside)
        prior = priors()
        weights = []
        for r, around in zip(rows, near):
            num = w0 * (prior[(r["kind"], r["region"])] + r["shore"])
            den = w0
            for j, g in around:
                w = g * rows[j]["trust"] * rows[j]["weight"]
                num += w * rows[j]["level"]
                den += w
            off = abs(r["level"] - num / den)
            weights.append(min(1.0, tol / off) if off > 0 else 1.0)
        for r, w in zip(rows, weights):
            r["weight"] = w
    built = AreaMap(readings=tuple(Reading(**r) for r in rows), prior=priors())
    _MAPS[tag] = (trips, built)
    return built


def area_level(cat: Catalog, places) -> float:
    """What the formula without its shore factor is multiplied by for a journey (market_cents).

    A journey between a suburban place (an exact address, or a county) and an airport or Manhattan takes its area's
    level for that kind of trip: the levels of the trips read around it (area_map), each counting
    e^(-d^2 / 2 spread_mi^2) at d miles away (out to three times spread_mi) x its trust x its weight, with the
    formula counting as formula_weight of a reading right there — the formula corrected by the kind of trip's average
    level, and its shore factor where the place is on the shore. So the level moves smoothly from one town to the
    next: two places near each other pay nearly the same per mile, and a place far from every reading pays the
    corrected formula. Every other journey (between two addresses, within the city, nothing read of its kind in its
    region): its shore factor, the formula as it stands. Its pickup and drop-off decide, a ride with stops too."""
    places = tuple(places)
    own = shore_factor(cat, places)
    m = area_map(cat) if len(places) >= 2 else None
    if m is None:
        return own
    for town, other in ((places[0], places[-1]), (places[-1], places[0])):
        kind = drop_off_kind(cat, other)
        if kind and suburban(town):
            break
    else:
        return own
    reg = region(places)
    if (kind, reg) not in m.prior:
        return own
    cfg = cat.params["tested_trips"]
    spread, w0 = cfg["spread_mi"], cfg["formula_weight"]
    num, den = w0 * (m.prior[(kind, reg)] + math.log(own)), w0
    for r in m.readings:
        if r.kind == kind and r.region == reg:
            d = geo.haversine_mi(town.point, r.point)
            if d < 3 * spread:
                w = math.exp(-d * d / (2 * spread * spread)) * r.trust * r.weight
                num += w * r.level
                den += w
    return math.exp(num / den)


def minimum_cents(cat: Catalog) -> int:
    """The minimum fare: the least any journey costs at our standard price (data.PRICING["tariff"]["minimum_cents"]).
    A small party pays its share of it, as of every price (small_party_cents).
    The one minimum: Stars keep to it too while the owner has them stop there (domain/rewards.py)."""
    return int(cat.params["tariff"].get("minimum_cents", 0))


# ---- our price: a place between two fixed ones (data.PRICING["plans"], docs/PRICING.md) ----

def uber_cents(cat: Catalog, places, miles: float, tolls: float) -> float:
    """The lower fixed point: what Uber's Premier SUV typically costs for a journey through `places` of `miles`
    passenger road miles, tolls in, before a tip: the formula without its shore factor (tariff_cents) x the journey's
    area level (area_level: the shore factor itself where no trip was read near it) + the tolls. Not rounded."""
    return tariff_cents(cat, places, miles, with_shore=False) * area_level(cat, places) + tolls


def elite_cents(cat: Catalog, places, miles: float, tolls: float) -> float:
    """The upper fixed point: what Elite Rides NJ charges for the journey, all-in (data.PRICING["elite"]): its sedan's
    price, tip x (base + per mile x miles + tolls + the airport's fee), or its set fare between an airport and
    Manhattan; put on the same footing as Uber's SUV by dividing by sedan_share. A ride with stops between an airport
    and Manhattan adds the miles beyond the direct drive to the set fare. Not rounded."""
    e = cat.params["elite"]
    ends = places[0], places[-1]
    fare = airport_manhattan_cents(cat, places)
    if fare is not None:
        fare += e["tip"] * e["per_mile_cents"] * max(miles - road_miles(cat, *ends), 0.0)
    else:
        fee = max(e["airport_cents"].get(x.code, 0) for x in ends)
        fare = e["tip"] * (e["base_cents"] + e["per_mile_cents"] * miles + tolls + fee)
    return fare / cat.params["sedan_share"]


def airport_manhattan_cents(cat: Catalog, places) -> int | None:
    """Elite's set sedan fare where the journey runs between Manhattan and an airport it has one for; else None."""
    first, last = places[0], places[-1]
    for here, there in ((first, last), (last, first)):
        if here.county == "manhattan" and there.code in cat.params["elite"]["to_manhattan_cents"]:
            return cat.params["elite"]["to_manhattan_cents"][there.code]
    return None


def plan_group(cat: Catalog, places) -> str:
    """Which group of the plan a journey belongs to (catalog.PLAN_GROUPS), the first that fits. data.PRICING["plans"]
    says why each is one.

    unread       between an airport and somewhere Uber was never read to it from (data.PRICING["unread"])
    shore        on the New Jersey tariff (region), with a place on the Jersey Shore
    new_jersey   any other journey on that tariff, between two airports too
    elsewhere    the rest: Long Island, Westchester, the Hudson Valley, Connecticut, and within the city"""
    ends = places[0], places[-1]
    ground = [x for x in ends if x.kind != "airport"]
    if ground:
        never = cat.params["unread"].get("city" if any(x.nyc for x in ground) else region(places), ())
        if any(x.code in never for x in ends):
            return "unread"
    if region(places) == "nj":
        return "shore" if any(shore(cat, x) for x in places) else "new_jersey"
    return "elsewhere"


def position(cat: Catalog, places) -> float:
    """Where our price sits for a journey, from 0 (Uber's) to 1 (Elite's): the plan in use, for the journey's group."""
    return cat.params["plans"][cat.params["plan"]][plan_group(cat, places)]


def market_cents(cat: Catalog, places, miles: float, tolls: float | None = None) -> float:
    """The price of a journey through `places` (the pickup, any stops, the drop-off) of `miles` passenger road miles,
    for a party of any size: Uber's price + position x the way from there to Elite's; never below the minimum fare.
    `tolls`: the journey's own where they are known apart (tools/tested_trips.py), else trip_tolls_cents. Not
    rounded."""
    places = tuple(places)
    tolls = trip_tolls_cents(cat, places) if tolls is None else tolls
    uber, elite = uber_cents(cat, places, miles, tolls), elite_cents(cat, places, miles, tolls)
    return max(uber + position(cat, places) * (elite - uber), minimum_cents(cat))


def small_party_cents(cat: Catalog, places, miles: float) -> int:
    """What a small party pays for the same journey (PRICING["small_party"], the Solo & Couples Rate), rounded up to
    $5: sedan_share of our price, as Uber's sedan stands to its SUV, on every journey. The minimum fare is already in
    our price, so a journey at it costs a small party that share of the minimum. With the rate switched off, our
    price."""
    ours = up5(market_cents(cat, places, miles))
    if not cat.params.get("small_party"):
        return ours
    return up5(cat.params["sedan_share"] * ours)


def hourly(cat: Catalog, hours: float) -> int:
    p = cat.params
    return int(round(max(p["hourly_min_hours"], hours) * p["hourly_cents"]))


def approach_minutes(cat: Catalog, place: Place) -> float:
    return max(cat.params["min_approach_min"], _leg(cat, cat.base, place, place.crossing_min * 0.5)[1])


def return_minutes(cat: Catalog, place: Place) -> float:
    return _leg(cat, place, cat.base, place.crossing_min * 0.5)[1]


def drive_minutes(cat: Catalog, a: Place, b: Place) -> float:
    """Free-flow drive between two places (never less than the minimum repositioning time)."""
    return max(cat.params["min_approach_min"], _leg(cat, a, b, max(a.crossing_min, b.crossing_min))[1])


def current_offer(cat: Catalog, now: datetime) -> dict | None:
    """The introductory offer running at `now` (data.PRICING["introductory"]): {label, percent_off, ends (ISO, New
    York time)}; None when none runs (switched off, or past its end). The one place the offer is read."""
    offer = cat.params.get("introductory") or {}
    if not offer.get("active"):
        return None
    ends = datetime.strptime(offer["ends_local"], "%Y-%m-%dT%H:%M").replace(tzinfo=LOCAL_TZ)
    if now > ends:
        return None
    return {"label": offer["label"], "percent_off": offer["percent_off"], "ends": ends.isoformat()}


def regular_cents(cat: Catalog, cents: int) -> int:
    """The regular price of a fare the formula (or the hourly rate) gives as `cents`, as
    data.PRICING["introductory"]["formula_gives"] says. "today": the formula gives the price clients pay while the
    introductory offer runs, so the regular price is it / (1 - percent_off), rounded up to $5: the offer taken off it
    (introductory) lands back on the formula's price and is never less than the percentage shown, and once the offer
    ends clients pay it ($455 today, regular $510). Otherwise the formula's price is the regular price."""
    offer = cat.params.get("introductory") or {}
    keep = 100 - offer.get("percent_off", 0)
    if offer.get("formula_gives") != "today" or not 0 < keep <= 100:
        return cents
    return -(-cents * 100 // (keep * 500)) * 500


def introductory(cat: Catalog, list_cents: int, now: datetime) -> tuple[int, dict | None]:
    """Apply the time-boxed launch offer, if one runs (current_offer), to a regular price (regular_cents). Returns
    (amount, offer): the percentage off, rounded down to $5 so it is never less than the percentage shown."""
    offer = current_offer(cat, now)
    if not offer:
        return list_cents, None
    amount = int(list_cents * (100 - offer["percent_off"]) / 100) // 500 * 500
    if amount >= list_cents:
        return list_cents, None
    return amount, {**offer, "off_cents": list_cents - amount, "limited": False}
