"""Prices as the built pages show them: the one place the Pricing page, the fare map, the landing pages, pricing.md and
the rates for search engines get a price, or the launch offer, from.

Nothing here works a price out. Every figure is app.domain.pricing's (journey_fare for a journey, hourly_fare for the
hourly rate) on data.PRICING, by the same rules a reservation is quoted on (pricing.decide_quote). Change a price or the
offer in data.PRICING and, at the next deploy (build.py), every page follows: docs/PRICE-CHANGES.md says how. This
module adds only what pages need around those figures: the moment they are built (now) and how the offer is worded.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import NamedTuple, Optional, Union

import data
from app.domain import pricing, rates
from app.domain.catalog import Place, get_catalog
from app.domain.pricing import Fare

__all__ = ["Copy", "Fare", "now", "journey", "hourly", "hourly_words", "airport_from", "offer", "money", "offer_line",
           "offer_sentence"]


class Copy(NamedTuple):
    """Words that quote a price: as they read while the launch offer runs, and once it has ended (static/site.js puts
    `later` in their place then, even before the next deploy). ends is '' when they read the same either way."""
    now: str
    later: str
    ends: str = ""


def now() -> datetime:
    """The moment a page's prices are worked out: when it is built (build.py, at every deploy). A price the launch offer
    lowers carries the offer's end, so the page's script shows the regular price again once that has passed."""
    return datetime.now(timezone.utc)


def journey(origin: Union[str, Place], destination: Union[str, Place], at: Optional[datetime] = None) -> Optional[Fare]:
    """A journey as a client sees it (pricing.journey_fare): between two places of data.PLACES, given by code, or from a
    point that isn't one (a Place, such as a town's centre on the fare map). None where it is arranged on request."""
    cat = get_catalog()
    o = origin if isinstance(origin, Place) else cat.places[origin]
    d = destination if isinstance(destination, Place) else cat.places[destination]
    return pricing.journey_fare(cat, o, d, at or now())


def hourly(at: Optional[datetime] = None) -> Fare:
    """The hourly rate as a client sees it (pricing.hourly_fare)."""
    return pricing.hourly_fare(get_catalog(), at or now())


def hourly_words(at: Optional[datetime] = None) -> str:
    """The hourly rate in a sentence. While the launch offer runs, today's price with the offer's last day and the
    regular price: "$150 per hour until January 31, 2027 (regularly $170)". Otherwise the rate alone. It names the day,
    so a page built before the offer ended is still true after it."""
    fare = hourly(at)
    if not fare.offer:
        return f"{money(fare.cents)} per hour"
    ends = datetime.fromisoformat(fare.offer["ends"])
    return f"{money(fare.cents)} per hour until {ends:%B} {ends.day}, {ends.year} (regularly {money(fare.list_cents)})"


def airport_from(at: Optional[datetime] = None) -> Optional[Fare]:
    """The lowest fare among the popular airport journeys (data.POPULAR_JOURNEYS), for "Airport rides from $150"."""
    places = get_catalog().places
    fares = [journey(a, b, at) for a, b in data.POPULAR_JOURNEYS if places[a].is_airport or places[b].is_airport]
    return min((f for f in fares if f), key=lambda f: f.cents, default=None)


def offer(at: Optional[datetime] = None) -> Optional[dict]:
    """The launch offer running (rates.current_offer): {label, percent_off, ends}; None when none runs."""
    return rates.current_offer(get_catalog(), at or now())


def money(cents: int) -> str:
    """A price in words: whole dollars, as every price is shown ($1,234)."""
    return f"${cents / 100:,.0f}"


def _offer_words(offer: dict) -> str:
    ends = datetime.fromisoformat(offer["ends"])
    return f'{offer["label"]}: {offer["percent_off"]}% off our regular prices until {ends:%B} {ends.day}, {ends.year}'


def offer_line(at: Optional[datetime] = None) -> str:
    """The launch offer in a sentence, for copy that quotes today's prices: "Introductory rate: 10% off our regular
    prices until January 31, 2027." '' when none runs."""
    o = offer(at)
    return f"{_offer_words(o)}." if o else ""


def offer_sentence(offer: dict) -> str:
    """What the offer is (plain text), said once on every page that strikes a regular price through: "Introductory
    rate: 10% off our regular prices until January 31, 2027 — regular prices shown struck through." """
    return f"{_offer_words(offer)} — regular prices shown struck through."
