"""Pricing — one implementation shared by live quotes, the website and tools/rate_model.py.

One formula prices every journey, fitted to Uber Premier SUV (data.PRICING["tariff"], tools/fit_premier.py):

    price = shore factor x (base + airport amount + per mile x passenger road miles) + the journey's tolls,
            never below the tariff's minimum, rounded up to $5, all-in

The shore factor applies where any place of the journey is on the Jersey Shore, and the airport amount is the larger
of the two ends'. The tolls are the journey's own, one way, and the same both ways (trip_tolls_cents): Google's toll
estimate for the route where the quote service has one (app/services/maps.py puts it in params["route_tolls"]), else
the crossings the journey makes. There is no cost floor: the price is the market's, and a discount takes off what it
says. Hourly service is a published all-inclusive rate with a minimum.

Places are the catalog's or exact addresses (domain/points.py); road miles are Google's for an exact address where
the quote service found them (params["road_miles"]), else the road model below. The car's commitment (the drive out,
the wait, the journey, the drive back) is still worked out here: it schedules the car and decides which journeys are
quoted personally (Estimate.committed_minutes), but it no longer sets a price.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

from ..config import LOCAL_TZ
from . import geo
from .catalog import Catalog, Place

NY_EAST = {"NY", "CT"}
WEST = {"NJ", "PA"}            # west of the Hudson: the Port Authority crossings are paid going east, into New York


@dataclass(frozen=True)
class Estimate:
    cents: int                 # the price: the formula, rounded up to $5
    loaded_minutes: int        # the client's journey, off-peak
    committed_minutes: int     # everything the vehicle is unavailable for
    miles: int                 # everything the vehicle drives: out, the journey, back
    tolls_cents: int           # the journey's tolls in the price, one way
    road_miles: float = 0.0    # the client's journey, as priced


def _leg(cat: Catalog, a: Place, b: Place, crossing: float = 0) -> tuple[float, float]:
    return geo.leg(a.point, b.point, cat.params, crossing)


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
    return Estimate(cents=up5(market_cents(cat, places, road)), loaded_minutes=round(load_min),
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
    """Driving distance of the client's journey: a measured route distance where one is recorded
    (PRICING["road_miles"], and Google's for an exact address), otherwise straight line x a road factor fitted on
    measured routes (short urban trips wind more than long highway runs)."""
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
    """What a trip to or from this place adds (PRICING["tariff"]["airport_cents"])."""
    return cat.params["tariff"].get("airport_cents", {}).get(place.code, 0)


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


def market_cents(cat: Catalog, places, miles: float) -> float:
    """The formula for a journey through `places` (the pickup, any stops, the drop-off) of `miles` passenger road
    miles (PRICING["tariff"]): the shore factor where any place is on the Jersey Shore x (the base + the larger
    airport amount of the two ends + the rate per mile), plus the journey's tolls, never below the tariff's minimum.
    Not rounded."""
    t = cat.params["tariff"]
    factor = t.get("shore_factor", 1.0) if any(shore(cat, x) for x in places) else 1.0
    airport = max(airport_cents(cat, places[0]), airport_cents(cat, places[-1]))
    price = factor * (t["base_cents"] + airport + t["per_mile_cents"] * miles) + trip_tolls_cents(cat, places)
    return max(price, t.get("minimum_cents", 0))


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


def introductory(cat: Catalog, list_cents: int, now: datetime) -> tuple[int, dict | None]:
    """Apply the time-boxed launch offer, if active, to a list price. Returns (amount, offer): the percentage off,
    rounded down to $5 so it is never less than the percentage shown."""
    offer = cat.params.get("introductory") or {}
    if not offer.get("active"):
        return list_cents, None
    ends = datetime.strptime(offer["ends_local"], "%Y-%m-%dT%H:%M").replace(tzinfo=LOCAL_TZ)
    if now > ends:
        return list_cents, None
    amount = int(list_cents * (100 - offer["percent_off"]) / 100) // 500 * 500
    if amount >= list_cents:
        return list_cents, None
    return amount, {"label": offer["label"], "percent_off": offer["percent_off"], "ends": ends.isoformat(),
                    "off_cents": list_cents - amount, "limited": False}
