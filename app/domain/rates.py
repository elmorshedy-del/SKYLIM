"""Pricing — one implementation shared by live quotes, the website and tools/rate_model.py.

One formula prices every journey (data.PRICING["tariff"], fitted to Uber Premier SUV): a base, plus an amount for a
trip to or from an airport, plus a rate per passenger road mile — times a factor where either end is on the Jersey
Shore — plus the journey's crossing tolls. A cost floor makes sure no journey is sold below what it costs plus the
operating margin: everything the car is committed to (the drive out from the price reference, waiting, the journey,
the empty drive back) at a rate per committed hour, plus running cost per mile, tolls, parking and a fixed share,
grossed up for card fees and the margin. The price is the higher of the two, rounded up to $5, all-in. Each
direction clears its own floor, so an airport pickup (a longer wait, parking) can cost more than the drop-off. A
discount never takes a journey below its floor, rounded up to $5 (Estimate.cost_cents). Hourly service is a
published all-inclusive rate with a minimum.

Places are the catalog's or exact addresses (domain/points.py); road miles are Google's for an exact address where
the quote service found them (app/services/maps.py puts them in params["road_miles"]), else the road model below.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import datetime

from ..config import LOCAL_TZ
from . import geo
from .catalog import Catalog, Place

NY_EAST = {"NY", "CT"}
WEST = {"NJ", "PA"}            # west of the Hudson: the Port Authority crossings are paid going east, into New York


@dataclass(frozen=True)
class Estimate:
    cents: int
    loaded_minutes: int        # the client's journey, off-peak
    committed_minutes: int     # everything the vehicle is unavailable for
    miles: int
    tolls_cents: int
    road_miles: float = 0.0    # the client's journey, as priced
    rule: str = "cost_floor"   # what set the price: formula | cost_floor
    cost_cents: int = 0        # the cost floor rounded up to $5: the least a discount may leave


def _leg(cat: Catalog, a: Place, b: Place, crossing: float = 0) -> tuple[float, float]:
    return geo.leg(a.point, b.point, cat.params, crossing)


def up5(cents: float) -> int:
    """Rounded up to the next whole $5, as every fare is (from whole cents, so float noise can't add $5)."""
    return int(math.ceil(round(cents) / 500) * 500)


def price_reference(cat: Catalog) -> Place:
    """Where the car is assumed to come from and return to when a journey is priced.

    data.PRICING["price_reference"] (Midtown): the city's cars sit there, and with back-to-back trips ours
    often will too — so the price never depends on where the owner happens to garage the car. Scheduling
    still uses the real home base (data.OPERATIONS["home_base"]).
    """
    code = cat.params.get("price_reference")
    return cat.places[code] if code else cat.base


def tolls_cents(cat: Catalog, origin: Place, dest: Place, total_miles: float) -> int:
    """Round-trip toll estimate for reference -> origin -> destination -> reference."""
    return route_tolls_cents(cat, (origin, dest), total_miles)


def route_tolls_cents(cat: Catalog, places, total_miles: float) -> int:
    """Round-trip toll estimate for reference -> each place in turn -> reference (a ride with stops on the way)."""
    p = cat.params
    loop = (price_reference(cat), *places)
    t = 0.0
    if any(x.state in WEST for x in loop) and any(x.state in NY_EAST for x in loop):
        t += p["panynj_crossing_cents"]                   # one eastbound Hudson crossing per round trip
    if any(x.cbd for x in places):
        t += p["cbd_net_cents"]
    t += 2 * p["mta_bridge_cents"] * max(x.mta for x in places)
    if any(x.state == "PA" for x in places):
        t += p["delaware_bridge_cents"]
    t += max(0.0, total_miles - 20) * p["nj_toll_cents_per_mile"]
    return round(t)


def floor_cents(cat: Catalog, committed_min: float, miles: float, cash_cents: float) -> int:
    """What the car's commitment costs with the operating margin: committed time at the floor rate per hour,
    running cost per mile, cash costs (tolls, parking) and a fixed share per trip, grossed up so that card fees
    and the margin come on top. In whole cents, rounded up."""
    p = cat.params
    cost = (committed_min / 60 * p["floor_hourly_cents"] + miles * p["running_cents_per_mile"] + cash_cents
            + p["fixed_cents_per_trip"])
    return math.ceil((cost + p["card_fee_fixed_cents"]) / (1 - p["floor_margin"] - p["card_fee_rate"]))


def transfer(cat: Catalog, origin: Place, dest: Place) -> Estimate:
    """One direction as the car drives it: out from the price reference, waiting at the pickup, the journey,
    the curbside drop-off and the empty drive back (unless a next job is confirmed, the car returns empty).
    cents is this direction's cost floor."""
    p = cat.params
    base = price_reference(cat)
    app_mi, app_min = _leg(cat, base, origin, origin.crossing_min * 0.5)
    load_mi, load_min = _leg(cat, origin, dest, max(origin.crossing_min, dest.crossing_min))
    ret_mi, ret_min = _leg(cat, dest, base, dest.crossing_min * 0.5)
    wait = p["airport_wait_min"] if origin.is_airport else p["early_arrival_min"]
    parking = p["airport_parking_cents"] if origin.is_airport else 0
    committed = (max(p["min_approach_min"], app_min) + wait + load_min * p["traffic_allowance"]
                 + p["curbside_min"] + ret_min * p["return_traffic_allowance"])
    miles = app_mi + load_mi + ret_mi
    tolls = tolls_cents(cat, origin, dest, miles)
    return Estimate(cents=floor_cents(cat, committed, miles, tolls + parking), loaded_minutes=round(load_min),
                    committed_minutes=round(committed), miles=round(miles), tolls_cents=tolls)


def hop(cat: Catalog, a: Place, b: Place) -> tuple[float, float]:
    """(planning miles, off-peak minutes) from one point of a ride to the next. A stop in the same place as the
    point before it costs no drive and no crossing: the car is already there."""
    if a.code == b.code:
        return 0.0, 0.0
    return _leg(cat, a, b, max(a.crossing_min, b.crossing_min))


def route(cat: Catalog, places) -> Estimate:
    """One direction with stops on the way (a changed ride, docs/RIDE-CHANGES.md): out from the price reference,
    waiting at the pickup, each leg, a short dwell at each stop, the drop-off and the empty drive back. With no
    stops it is transfer() exactly (between two different places). cents is this direction's cost floor."""
    p = cat.params
    base = price_reference(cat)
    origin, dest = places[0], places[-1]
    app_mi, app_min = _leg(cat, base, origin, origin.crossing_min * 0.5)
    load_mi = load_min = 0.0
    for a, b in zip(places, places[1:]):
        mi, mins = hop(cat, a, b)
        load_mi, load_min = load_mi + mi, load_min + mins
    ret_mi, ret_min = _leg(cat, dest, base, dest.crossing_min * 0.5)
    wait = p["airport_wait_min"] if origin.is_airport else p["early_arrival_min"]
    parking = p["airport_parking_cents"] if origin.is_airport else 0
    committed = (max(p["min_approach_min"], app_min) + wait + load_min * p["traffic_allowance"]
                 + (len(places) - 2) * p["stop_dwell_min"] + p["curbside_min"]
                 + ret_min * p["return_traffic_allowance"])
    miles = app_mi + load_mi + ret_mi
    tolls = route_tolls_cents(cat, places, miles)
    return Estimate(cents=floor_cents(cat, committed, miles, tolls + parking), loaded_minutes=round(load_min),
                    committed_minutes=round(committed), miles=round(miles), tolls_cents=tolls)


def route_road_miles(cat: Catalog, places) -> float:
    """Passenger road miles of a ride with stops: each leg in turn (road_miles)."""
    return sum(road_miles(cat, a, b) for a, b in zip(places, places[1:]))


def road_miles(cat: Catalog, a: Place, b: Place) -> float:
    """Driving distance of the client's journey: a published route distance where one is recorded
    (PRICING["road_miles"]), otherwise straight line x a road factor fitted on published routes (short urban
    trips wind more than long highway runs)."""
    if a.code == b.code:
        return 0.0
    p = cat.params
    known = p.get("road_miles", {})
    for key in ((a.code, b.code), (b.code, a.code)):
        if key in known:
            return float(known[key])
    # places whose roads north all funnel through one corridor (the Jersey Shore around Raritan Bay); an exact
    # address there goes the same way as its county
    via = p.get("road_via", {})
    for here, there in ((a, b), (b, a)):
        key = here.code if here.code in via else here.county
        if key in via and there.lat > via[key][0]:
            w = tuple(via[key])
            return _road(p, here.point, w) + _road(p, w, there.point)
    return _road(p, a.point, b.point)


def _road(p, x: tuple[float, float], y: tuple[float, float]) -> float:
    s = geo.haversine_mi(x, y)
    return s * (p["road_factor"] + p["road_factor_near"] * math.exp(-s / p["road_factor_scale_mi"]))


def shore(cat: Catalog, place: Place) -> bool:
    """On the Jersey Shore (PRICING["tariff"]["shore_counties"]): the county, or an exact address in it."""
    return place.county in cat.params["tariff"].get("shore_counties", ())


def airport_cents(cat: Catalog, place: Place) -> int:
    """What a trip to or from this place adds to the market target (PRICING["tariff"]["airport_cents"])."""
    return cat.params["tariff"].get("airport_cents", {}).get(place.code, 0)


def trip_tolls_cents(cat: Catalog, places) -> int:
    """The crossing tolls of the journey itself, one way, through these places in turn (the market target; the floor
    counts the car's whole round trip, route_tolls_cents): the Hudson between New Jersey or Pennsylvania and New York
    or Connecticut (Port Authority), an MTA crossing (the place's "mta"), the Manhattan congestion charge when any
    place is in the zone, and the Delaware between Pennsylvania and the other states. The same both ways."""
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


def market_cents(cat: Catalog, places, miles: float) -> float:
    """The market target for a journey through `places` (the pickup, any stops, the drop-off) of `miles` passenger
    road miles (PRICING["tariff"]): the shore factor where any place is on the Jersey Shore x (the base + the larger
    airport amount of the two ends + the rate per mile), plus the journey's crossing tolls. Not rounded."""
    t = cat.params["tariff"]
    factor = t.get("shore_factor", 1.0) if any(shore(cat, x) for x in places) else 1.0
    airport = max(airport_cents(cat, places[0]), airport_cents(cat, places[-1]))
    return factor * (t["base_cents"] + airport + t["per_mile_cents"] * miles) + trip_tolls_cents(cat, places)


def journey(cat: Catalog, a: Place, b: Place) -> Estimate:
    """The price of a journey from a to b: the market target or this direction's cost floor, whichever is higher,
    rounded up to $5 (one upfront fare that always clears the floor)."""
    est = transfer(cat, a, b)
    miles = road_miles(cat, a, b)
    market = market_cents(cat, (a, b), miles)
    return replace(est, cents=up5(max(market, est.cents)), road_miles=round(miles, 1),
                   rule="formula" if round(market) >= est.cents else "cost_floor", cost_cents=up5(est.cents))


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


def introductory(cat: Catalog, list_cents: int, now: datetime, floor_cents: int = 0) -> tuple[int, dict | None]:
    """Apply the time-boxed launch offer, if active, to a list price, never below floor_cents (a journey's
    cost floor rounded up to $5: Estimate.cost_cents). Returns (amount, offer). The offer says what it takes
    off: the percentage, rounded down to $5 so it is never less than the percentage shown, unless the floor
    stops it short (`limited`, and the rider is shown the amount instead). No offer where the floor leaves no
    room for one."""
    offer = cat.params.get("introductory") or {}
    if not offer.get("active"):
        return list_cents, None
    ends = datetime.strptime(offer["ends_local"], "%Y-%m-%dT%H:%M").replace(tzinfo=LOCAL_TZ)
    if now > ends:
        return list_cents, None
    full = int(list_cents * (100 - offer["percent_off"]) / 100) // 500 * 500
    amount = max(full, floor_cents)
    if amount >= list_cents:
        return list_cents, None
    return amount, {"label": offer["label"], "percent_off": offer["percent_off"], "ends": ends.isoformat(),
                    "off_cents": list_cents - amount, "limited": amount > full}
