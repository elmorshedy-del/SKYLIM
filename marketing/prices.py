"""Prices as the built pages show them: the one place the Pricing page, the fare map, the landing pages, pricing.md and
the rates for search engines get a price, or the launch offer, from.

Nothing here works a price out. Every figure is app.domain.pricing's (journey_fare for a journey, hourly_fare for the
hourly rate) on data.PRICING, by the same rules a reservation is quoted on (pricing.decide_quote). Change a price or the
offer in data.PRICING and, at the next deploy (build.py), every page follows: docs/PRICE-CHANGES.md says how. This
module adds only what pages need around those figures: the moment they are built (now), the parties a journey has a
price for (parties) and how the offer and the Solo & Couples Rate are worded.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional, Union

from app.domain import pricing, rates
from app.domain.catalog import Place, get_catalog
from app.domain.pricing import Fare

__all__ = ["Fare", "Party", "now", "parties", "journey", "lowest", "from_line", "rate_words", "hourly", "hourly_words",
           "offer", "money", "offer_line", "offer_sentence"]


@dataclass(frozen=True)
class Party:
    """The guests a journey's price is for: a choice on the fare map, a column of the lists."""
    id: str
    small: bool                # at the Solo & Couples Rate
    guests: str                # "1–2 guests"
    first: int
    last: int


def now() -> datetime:
    """The moment a page's prices are worked out: when it is built (build.py, at every deploy). A price the launch offer
    lowers carries the offer's end, so the page's script shows the regular price again once that has passed."""
    return datetime.now(timezone.utc)


def parties() -> list[Party]:
    """The parties a journey has a price for (data.PRICING["small_party"]), the smaller first: 1–2 guests and 3–6; one,
    everyone, while the Solo & Couples Rate is switched off."""
    cat = get_catalog()
    rule, most = cat.params.get("small_party"), cat.vehicle["max_passengers"]
    most_small = rule["max_guests"] if rule else 0
    small = [Party("small", True, pricing.party_guests(cat, small=True), 1, most_small)] if rule else []
    return small + [Party("standard", False, pricing.party_guests(cat, small=False), most_small + 1, most)]


def journey(origin: Union[str, Place], destination: Union[str, Place], at: Optional[datetime] = None, *,
            small_party: bool = False) -> Optional[Fare]:
    """A journey as a client sees it (pricing.journey_fare): between two places of data.PLACES, given by code, or from a
    point that isn't one (a Place, such as a town's centre on the fare map); at the standard fare, or a small party's.
    None where it is arranged on request."""
    cat = get_catalog()
    o = origin if isinstance(origin, Place) else cat.places[origin]
    d = destination if isinstance(destination, Place) else cat.places[destination]
    return pricing.journey_fare(cat, o, d, at or now(), small_party=small_party)


def lowest(origin: Union[str, Place], destination: Union[str, Place], at: Optional[datetime] = None) -> Optional[Fare]:
    """What a page means by "from $230": the least the journey costs, a small party's fare."""
    return journey(origin, destination, at, small_party=True)


def rate_words() -> dict[str, str]:
    """The Solo & Couples Rate in words, for copy (pricing.small_party_words): {name, covers, larger}, or empty."""
    return pricing.small_party_words(get_catalog())


def from_line() -> str:
    """Whom a page's "from" prices are for, said once beside them; '' while every party pays the same."""
    words = rate_words()
    return f"“From” prices are for {words['covers']}." if words else ""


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


def offer(at: Optional[datetime] = None) -> Optional[dict]:
    """The launch offer running (rates.current_offer): {label, percent_off, ends}; None when none runs."""
    return rates.current_offer(get_catalog(), at or now())


def money(cents: int) -> str:
    """A price in words: whole dollars, as every price is shown ($1,234)."""
    return f"${cents / 100:,.0f}"


def offer_line(at: Optional[datetime] = None) -> str:
    """The launch offer in a sentence, for copy that quotes regular prices: "Our introductory rate takes 10% off these
    prices until January 31, 2027." '' when none runs."""
    o = offer(at)
    if not o:
        return ""
    ends = datetime.fromisoformat(o["ends"])
    return f'Our introductory rate takes {o["percent_off"]}% off these prices until {ends:%B} {ends.day}, {ends.year}.'


def offer_sentence(offer: dict) -> str:
    """What the offer is (plain text), said once on every page that strikes a regular price through: "Introductory
    rate: 10% off our regular prices until January 31, 2027 — regular prices shown struck through." """
    ends = datetime.fromisoformat(offer["ends"])
    return (f'{offer["label"]}: {offer["percent_off"]}% off our regular prices until {ends:%B} {ends.day}, {ends.year}'
            f' — regular prices shown struck through.')
