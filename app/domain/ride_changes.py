"""What a ride change costs (docs/RIDE-CHANGES.md): one revised total, and only the difference moves.

Both versions of the ride are priced side by side with the same formula — on the passenger road miles through every
place (market: airport amount, shore factor and the journey's tolls included) — and only the difference
is applied to the fare the rider agreed, P:

    revised = max(P + (M(new) - M(old)), 0), and never more than booking the changed ride new today

So a change pays for what it adds and a shorter ride gives back what it saves; a ride whose route didn't change
never moves (traffic or a new price list can't reprice a booked ride).

One nearby stop per ride is on us (the courtesy stop): exactly one stop added and nothing else about the route
changed, at most RIDE_CHANGES["courtesy"] extra miles and minutes (its short curbside dwell included), measured from
the zone points the fares are built on. A courtesy stop stays out of the pricing of every later change, so keeping
it never costs and removing it gives nothing back; removed before pickup, the courtesy is free again.

A ride keeps the rate it was booked at. One at the Solo & Couples Rate carries its standard fare beside its own
(standard_cents, domain/pricing.py): both versions of the ride are then priced at that rate, and the standard fare
moves by the same rule at the standard price.

By the hour, stops and the drop-off are within the booked time; extra time is sold in 30-minute steps at the rate
the ride was booked at (its fare over its hours).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from . import rates
from .catalog import Catalog
from .pricing import drive_factor, with_offer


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
    standard_cents: Optional[int] = None     # the changed ride's standard fare, where it is at the Solo & Couples Rate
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


def market(cat: Catalog, codes: list[str], *, small_party: bool = False) -> int:
    """M: the ride's price on the passenger road miles through every place, rounded up to $5 like every fare — the
    formula's (rates.market_cents), or a small party's (rates.small_party_cents)."""
    places = _places(cat, codes)
    miles = rates.route_road_miles(cat, places)
    return (rates.small_party_cents(cat, places, miles) if small_party
            else rates.up5(rates.market_cents(cat, places, miles)))


def fresh(cat: Catalog, codes: list[str], now: datetime, *, small_party: bool = False) -> int:
    """What the ride would cost reserved new today (market), as a new reservation is priced (pricing.with_offer: its
    regular price, with today's introductory offer taken off if one runs)."""
    return with_offer(cat, market(cat, codes, small_party=small_party), now).cents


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


def _revised(cat: Catalog, old: list[str], new: list[str], p: int, now: datetime, *,
             small_party: bool) -> tuple[int, dict]:
    """A fare of `p` after the route changes from `old` to `new`, at one rate, and how it was worked out."""
    m_old, m_new = (market(cat, codes, small_party=small_party) for codes in (old, new))
    revised = max(p + (m_new - m_old), 0)
    # Never more than booking the changed ride new today (keeping any premium the owner set on the fare), so a
    # change is never a reason to cancel and reserve again.
    old_today, new_today = (fresh(cat, codes, now, small_party=small_party) for codes in (old, new))
    cap = new_today + max(0, p - old_today)
    return min(revised, cap), {"market_old": m_old, "market_new": m_new, "new_today": new_today,
                               "old_today": old_today, "capped": cap < revised}


def price(cat: Catalog, rules: dict, before: Ride, after: Ride, *, fare_cents: int, courtesy_available: bool,
          now: datetime, standard_cents: Optional[int] = None) -> Price:
    """The revised fare for changing `before` into `after`, on the fare agreed (P = fare_cents). `standard_cents`: the
    ride's standard fare where it was booked at the Solo & Couples Rate, None at the standard one."""
    p = fare_cents
    if before.service == "hourly":
        extra = float(after.hours or 0) - float(before.hours or 0)
        if extra <= 0:
            return Price(p, p, "no_change", standard_cents)
        rate = hourly_rate(cat, p, before.hours or 0)
        add = round(rate * extra)
        return Price(p, p + add, "hourly", detail={"rate_cents": rate, "extra_hours": extra})
    if not route_changed(before, after):
        return Price(p, p, "no_change", standard_cents)
    added = added_stop(before, after)
    if added is not None and courtesy_available:
        ok, how = courtesy_fits(cat, rules["courtesy"], before, after)
        if ok:
            return Price(p, p, "courtesy", standard_cents, courtesy=True, detail=how)
    old, new = _priced(before), _priced(after)
    small = standard_cents is not None
    revised, detail = _revised(cat, old, new, p, now, small_party=small)
    standard = _revised(cat, old, new, standard_cents, now, small_party=False)[0] if small else None
    return Price(p, revised, "formula", standard, detail=detail)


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
