"""The prices the stories expect, from the code that prices the site (data.PRICING; app/domain/rates.py for a journey,
app/domain/ride_changes.py for a change), so a change of prices needs no story edited: only the approved emails
change (E2E_UPDATE=emails).

    listed(HOME, "jfk")        # the regular price, in cents
    quoted(HOME, "jfk")        # what the card asks on the stage's clock: the regular price less the introductory offer
    shown(24500), money(24500) # "$245" as the card shows it; "$245.00" as Stripe, the trip page and emails show it

A price is what a party of two with two bags pays, the stories' usual one (actors.py): the Solo & Couples Rate
(data.PRICING["small_party"]). A story with a larger party asks for the standard price: quoted(HOME, "jfk",
small_party=False).

A journey's ends are written as a rider types them in the address box ("12 Prospect Ave, Hackensack, NJ", "jfk",
"manhattan") and priced as the place the box takes them for (place); "bergen" is the area list's Bergen County.

FARE is the stories' usual trip, Hackensack to JFK, as booked. A story that needs a fare of a certain kind (with an
offer that takes something off, above the Stars minimum…) says so and checks it at its start, so a price change that
breaks its premise fails there, in words, rather than somewhere later.

STARS are the Celeste Stars rules the site starts with (data.STARS, built by rewards.build): STARS.earned,
STARS.usable, STARS.referral_discount and STARS.label ("745 Stars ($37.25)") are the site's own arithmetic and words.
stars_rules(welcome_stars=1000, …) are the rules after an owner's change.
"""
from __future__ import annotations

from datetime import datetime

import data
from app.domain import points, rates, towns
from app.domain import ride_changes as rc
from app.domain.catalog import Catalog, Place
from app.domain.rewards import StarsTerms
from app.services import rewards
from app.services.notifications import money  # noqa: F401  (re-exported: "$245.00")

from .stage import HOME, START

CAT = Catalog.from_module(data)
KEY = points.signing_key("the stories")        # these codes only price a journey: the site signs its own


def place(typed: str) -> Place:
    """The place the address box takes for what is typed: an address's town, an airport, Manhattan. Or an area of the
    list that stands in for the box, by its code."""
    if typed in CAT.places:
        return CAT.places[typed]
    match = towns.search(CAT, typed, KEY)["suggestions"][0]
    assert match["sure"], f"{typed!r} can mean more than one place: the box asks which"
    return CAT.places[match["code"]]


def listed(origin: str, destination: str, *, small_party: bool = True) -> int:
    """The journey's regular price in cents: the formula's price for the party (rates.journey: the formula x the area's
    level + the tolls, rounded up to $5; or a small party's, off the same figures) as data.PRICING["introductory"]["formula_gives"] makes it the regular price
    (rates.regular_cents)."""
    est = rates.journey(CAT, place(origin), place(destination))
    return rates.regular_cents(CAT, est.small_party_cents if small_party else est.cents)


def offered(list_cents: int, at: datetime = START) -> int:
    """A regular price with the introductory offer taken off, if it runs at `at` (rates.introductory)."""
    return rates.introductory(CAT, list_cents, at)[0]


def quoted(origin: str, destination: str, at: datetime = START, *, small_party: bool = True) -> int:
    """What the card asks for the journey when booked at `at` (the stage's clock unless a story moves it)."""
    return offered(listed(origin, destination, small_party=small_party), at)


def hourly(hours: float, at: datetime = START) -> int:
    """What the card asks for a ride by the hour: the hours charged (at least the minimum) times the hourly rate."""
    charged = max(float(hours), CAT.params["hourly_min_hours"])
    return round(charged * offered(rates.regular_cents(CAT, CAT.params["hourly_cents"]), at))


def part(cents: int, percent: int) -> int:
    """A refund share of an amount, rounded to the nearest cent as the site rounds it
    (CancellationPolicy.refund_cents)."""
    return (cents * percent + 50) // 100


def shown(cents: int) -> str:
    """An amount as the reservation card shows it: "$245", "$1,229.50"."""
    return f"${cents / 100:,.0f}" if cents % 100 == 0 else f"${cents / 100:,.2f}"


def ride(origin: str, dropoff: str, *stops: str, courtesy: tuple[str, ...] = (), address: str = "") -> rc.Ride:
    """A booked transfer from what was typed as the pickup, through these places (catalog codes), as ride_changes sees
    it; `courtesy` names the stops already on us."""
    return rc.Ride(service="transfer", origin=place(origin).code, dropoff_place=dropoff,
                   dropoff_address=address or dropoff,
                   stops=tuple(rc.Stop(place=s, address=f"{s} {i}", courtesy=s in courtesy)
                               for i, s in enumerate(stops)))


def changed(fare_cents: int, before: rc.Ride, after: rc.Ride, *, courtesy_available: bool = True,
            at: datetime = START) -> rc.Price:
    """What changing `before` into `after` costs on a fare of `fare_cents` (ride_changes.price, the site's own rule): a
    transfer booked for the stories' usual party, so with the standard fare kept beside it."""
    standard = rc.fresh(CAT, before.route_places(), at) if before.service == "transfer" else None
    return rc.price(CAT, data.RIDE_CHANGES, before, after, fare_cents=fare_cents, standard_cents=standard,
                    courtesy_available=courtesy_available, now=at)


def more_time(fare_cents: int, hours: float, extra_hours: float) -> int:
    """What adding time to a ride by the hour costs: extra time at the rate the ride was booked at
    (ride_changes.price)."""
    before = rc.Ride(service="hourly", origin="manhattan", dropoff_place=None, dropoff_address="", hours=hours)
    after = rc.Ride(service="hourly", origin="manhattan", dropoff_place=None, dropoff_address="",
                    hours=hours + extra_hours)
    return changed(fare_cents, before, after).delta_cents


def stars_rules(**changes) -> StarsTerms:
    """The Celeste Stars rules as the site builds them from data.STARS (rewards.build), with the owner's `changes`
    (settings by name, e.g. spend_max_percent=20)."""
    return rewards.build("e2e", {**data.STARS["settings"], **changes})


FARE = quoted(HOME, "jfk")
STARS = stars_rules()
