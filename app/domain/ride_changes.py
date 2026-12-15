"""What a ride change costs (docs/RIDE-CHANGES.md): one revised total, and only the difference moves.

Both versions of the ride are priced side by side with the same rules — the market target on the passenger road
miles through every place (rates.market_cents: airport amount, shore factor and crossing tolls included) and the cost
floor of everything the car is committed to (rates.route) — and only the
difference is applied to the fare the rider agreed, P:

    revised = max(P + (M(new) - M(old)),  min(F(new), P + max(0, F(new) - F(old))),  0)

So a change pays for what it adds and a shorter ride gives back what it saves; a ride whose route didn't change
never moves (traffic, a new price list or the old floor can't reprice a booked ride); and a shortfall the original
fare already had below the floor is never added to the rider's bill — only a floor this change raises.

One nearby stop per ride is on us (the courtesy stop): exactly one stop added and nothing else about the route
changed, at most RIDE_CHANGES["courtesy"] extra miles and minutes (its short curbside dwell included), measured from
the zone points the fares are built on. A courtesy stop stays out of the pricing of every later change, so keeping
it never costs and removing it gives nothing back; removed before pickup, the courtesy is free again.

By the hour, stops and the drop-off are within the booked time; extra time is sold in 30-minute steps at the rate
the ride was booked at (its fare over its hours).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from . import rates
from .catalog import Catalog
from .pricing import drive_factor


@dataclass(frozen=True)
class Stop:
    place: str
    address: str
    courtesy: bool = False

    def key(self) -> tuple[str, str]:
        return (self.place, " ".join(self.address.lower().split()))


@dataclass(frozen=True)
class Ride:
    """Everything a change can touch, as it stands."""
    service: str                      # transfer | hourly
    origin: str
    dropoff_place: Optional[str]      # None: by the hour with no drop-off area named (it ends where it began)
    dropoff_address: str
    stops: tuple[Stop, ...] = ()
    hours: Optional[float] = None
    pickup_style: Optional[str] = None
    terminal: Optional[str] = None

    @property
    def end_place(self) -> str:
        return self.dropoff_place or self.origin

    def route_places(self) -> list[str]:
        return [self.origin, *(s.place for s in self.stops), self.end_place]

    def as_json(self) -> dict:
        return {"service": self.service, "origin": self.origin, "dropoff_place": self.dropoff_place,
                "dropoff_address": self.dropoff_address, "hours": self.hours, "pickup_style": self.pickup_style,
                "terminal": self.terminal,
                "stops": [{"place": s.place, "address": s.address, "courtesy": s.courtesy} for s in self.stops]}


@dataclass(frozen=True)
class Price:
    old_cents: int
    new_cents: int
    rule: str                         # no_change | courtesy | formula | hourly
    courtesy: bool = False
    detail: dict = field(default_factory=dict)

    @property
    def delta_cents(self) -> int:
        return self.new_cents - self.old_cents


class ChangeError(ValueError):
    """A change that can't be made as asked; the message is the rider's."""


def _places(cat: Catalog, codes: list[str]):
    return [cat.places[c] for c in codes]


def drive(cat: Catalog, codes: list[str]) -> tuple[float, float]:
    """(passenger road miles, off-peak minutes) of a ride through these places in turn."""
    places = _places(cat, codes)
    minutes = sum(rates.hop(cat, a, b)[1] for a, b in zip(places, places[1:]))
    return rates.route_road_miles(cat, places), minutes


def _market_cents(cat: Catalog, codes: list[str]) -> float:
    """The market target on the passenger road miles through every place (rates.market_cents), not rounded."""
    places = _places(cat, codes)
    return rates.market_cents(cat, places, rates.route_road_miles(cat, places))


def market(cat: Catalog, codes: list[str]) -> int:
    """M: the market target for the ride, rounded up to $5 like every fare."""
    return rates.up5(_market_cents(cat, codes))


def floor(cat: Catalog, codes: list[str]) -> int:
    """F: the ride's cost floor, rounded up to $5 like every fare."""
    return rates.up5(rates.route(cat, _places(cat, codes)).cents)


def fresh(cat: Catalog, codes: list[str], now: datetime) -> int:
    """What the ride would cost reserved new today: the higher of the market target and the floor, rounded up to $5,
    with today's introductory offer if one runs (never below the floor) — rates.journey and rates.introductory."""
    est = rates.route(cat, _places(cat, codes))
    list_cents = rates.up5(max(_market_cents(cat, codes), est.cents))
    return rates.introductory(cat, list_cents, now, rates.up5(est.cents))[0]


def hourly_rate(cat: Catalog, fare_cents: int, hours: float) -> int:
    """The rate a ride by the hour was booked at: its fare over the hours charged (never fewer than the minimum)."""
    return round(fare_cents / max(float(hours), cat.params["hourly_min_hours"]))


def route_changed(before: Ride, after: Ride) -> bool:
    return before.route_places() != after.route_places()


def added_stop(before: Ride, after: Ride) -> Optional[Stop]:
    """The new stop, if the change only adds one stop and keeps everything else about the route as it was."""
    if before.end_place != after.end_place or len(after.stops) != len(before.stops) + 1:
        return None
    old = [s.key() for s in before.stops]
    for i, s in enumerate(after.stops):
        rest = [x.key() for j, x in enumerate(after.stops) if j != i]
        if rest == old:
            return s
    return None


def courtesy_fits(cat: Catalog, rules: dict, before: Ride, after: Ride) -> tuple[bool, dict]:
    """Whether the one stop this change adds is near enough to be on us, and by how much it lengthens the ride."""
    old_mi, old_min = drive(cat, before.route_places())
    new_mi, new_min = drive(cat, after.route_places())
    extra_mi = max(0.0, new_mi - old_mi)
    extra_min = max(0.0, new_min - old_min) + rules["dwell_min"]
    ok = extra_mi <= rules["max_miles"] and extra_min <= rules["max_minutes"]
    return ok, {"extra_miles": round(extra_mi, 2), "extra_minutes": round(extra_min, 1)}


def _priced(ride: Ride) -> list[str]:
    """The ride's places for pricing. A courtesy stop stays out of both sides: it was never paid for, so keeping it
    never costs and removing it gives nothing back."""
    return [ride.origin, *(s.place for s in ride.stops if not s.courtesy), ride.end_place]


def price(cat: Catalog, rules: dict, before: Ride, after: Ride, *, fare_cents: int, courtesy_available: bool,
          now: datetime) -> Price:
    """The revised fare for changing `before` into `after`, on the fare agreed (P = fare_cents)."""
    p = fare_cents
    if before.service == "hourly":
        extra = float(after.hours or 0) - float(before.hours or 0)
        if extra <= 0:
            return Price(p, p, "no_change")
        rate = hourly_rate(cat, p, before.hours or 0)
        add = round(rate * extra)
        return Price(p, p + add, "hourly", detail={"rate_cents": rate, "extra_hours": extra})
    if not route_changed(before, after):
        return Price(p, p, "no_change")
    added = added_stop(before, after)
    if added is not None and courtesy_available:
        ok, how = courtesy_fits(cat, rules["courtesy"], before, after)
        if ok:
            return Price(p, p, "courtesy", courtesy=True, detail=how)
    old_codes, new_codes = _priced(before), _priced(after)
    m_old, m_new = market(cat, old_codes), market(cat, new_codes)
    f_old, f_new = floor(cat, old_codes), floor(cat, new_codes)
    revised = max(p + (m_new - m_old), min(f_new, p + max(0, f_new - f_old)), 0)
    # Never more than booking the changed ride new today (keeping any premium the owner set on the fare), so a
    # change is never a reason to cancel and reserve again.
    new_today, old_today = fresh(cat, new_codes, now), fresh(cat, old_codes, now)
    cap = new_today + max(0, p - old_today)
    return Price(p, min(revised, cap), "formula", detail={
        "market_old": m_old, "market_new": m_new, "floor_old": f_old, "floor_new": f_new,
        "new_today": new_today, "old_today": old_today, "capped": cap < revised})


def on_job_minutes(cat: Catalog, ride: Ride, pickup_at) -> float:
    """The car's time on a transfer from pickup to drop-off done (pricing.service_window), with each stop's dwell."""
    p = cat.params
    _, minutes = drive(cat, ride.route_places())
    return minutes * drive_factor(cat, pickup_at) + len(ride.stops) * p["stop_dwell_min"]


def new_service_end(cat: Catalog, before: Ride, after: Ride, *, pickup_at, service_end):
    """Where the trip's own time ends once changed: the booked end moved by exactly what the change adds or saves,
    so anything the owner set by hand stays."""
    if before.service == "hourly":
        return service_end + timedelta(hours=float(after.hours or 0) - float(before.hours or 0))
    shift = on_job_minutes(cat, after, pickup_at) - on_job_minutes(cat, before, pickup_at)
    return service_end + timedelta(minutes=round(shift))
