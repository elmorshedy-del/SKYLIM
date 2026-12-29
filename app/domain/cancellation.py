"""Cancellation terms: how much of the fare comes back, by how long before pickup the rider cancels.

A policy is a short list of windows ("tiers"): cancel at least N hours before pickup and P% of the fare is
refunded. Tiers run from the earliest cancellation to the latest; a cancellation later than the last tier gets
nothing back. The owner edits the tiers in /admin and each save is a new version (services/policy.py). Every
booking keeps a copy of the tiers it was sold with, so a change never alters an existing reservation.

Everything a rider reads about cancellation (the website, the reservation card, Stripe's page, the emails and
the trip page) is worded here from the tiers, so the words and the refund can never disagree.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable, Optional

MAX_TIERS = 5
MAX_HOURS = 720               # 30 days


class PolicyError(ValueError):
    """The tiers don't make a usable policy. The message is written for the owner."""


@dataclass(frozen=True)
class Tier:
    hours: int                # cancel at least this many hours before pickup...
    percent: int              # ...and this share of the fare is refunded


@dataclass(frozen=True)
class Window:
    """One stretch of time for a particular trip: cancel by `until` and `percent` of the fare comes back.
    `until` is None for the last stretch, from the final deadline up to pickup."""
    until: Optional[datetime]
    percent: int


def span(hours: int) -> str:
    """24 → "24 hours", 1 → "1 hour", 168 → "7 days". Whole days read as days from 4 days up."""
    if hours >= 96 and hours % 24 == 0:
        return f"{hours // 24} days"
    return "1 hour" if hours == 1 else f"{hours} hours"


def share(percent: int) -> str:
    return "a full refund" if percent == 100 else f"a {percent}% refund"


@dataclass(frozen=True)
class CancellationPolicy:
    version: str
    tiers: tuple[Tier, ...]   # earliest cancellation first: hours and percent both fall

    # ----------------------------------------------------------- building
    @classmethod
    def build(cls, version: str, tiers: Iterable) -> "CancellationPolicy":
        """Validate and order the tiers. Accepts Tier objects or (hours, percent) pairs.

        Windows with no refund at the end are dropped: anything after the last window gets nothing back anyway.
        """
        pairs = []
        for t in tiers:
            h, p = (t.hours, t.percent) if isinstance(t, Tier) else t
            if isinstance(h, bool) or isinstance(p, bool) or int(h) != h or int(p) != p:
                raise PolicyError("Use whole numbers for hours and percentages.")
            pairs.append(Tier(int(h), int(p)))
        pairs.sort(key=lambda t: -t.hours)
        while pairs and pairs[-1].percent == 0:
            pairs.pop()
        if len(pairs) > MAX_TIERS:
            raise PolicyError(f"Use at most {MAX_TIERS} windows.")
        for t in pairs:
            if not 0 <= t.hours <= MAX_HOURS:
                raise PolicyError(f"Hours before pickup must be between 0 and {MAX_HOURS} ({span(MAX_HOURS)}).")
            if not 0 <= t.percent <= 100:
                raise PolicyError("A refund must be between 0% and 100%.")
        for earlier, later in zip(pairs, pairs[1:]):
            if earlier.hours == later.hours:
                raise PolicyError(f"Two windows both start {span(later.hours)} before pickup. Keep one.")
            if later.percent >= earlier.percent:
                raise PolicyError("Each later window must refund less than the one before it: "
                                  f"{span(later.hours)} before pickup can't refund {later.percent}% when "
                                  f"{span(earlier.hours)} before refunds {earlier.percent}%.")
        if not version or len(version) > 40:
            raise PolicyError("A policy needs a version name of up to 40 characters.")
        return cls(version=version, tiers=tuple(pairs))

    def pairs(self) -> list[list[int]]:
        """JSON form, as stored on each booking and in each saved version."""
        return [[t.hours, t.percent] for t in self.tiers]

    def same_terms(self, other: "CancellationPolicy") -> bool:
        return self.tiers == other.tiers

    # ------------------------------------------------------------ refunds
    def percent_at(self, hours_left: float) -> int:
        """The share refunded for a cancellation `hours_left` hours before pickup (0 once pickup has passed)."""
        if hours_left < 0:
            return 0
        for t in self.tiers:
            if hours_left >= t.hours:
                return t.percent
        return 0

    def refund_cents(self, fare_cents: int, hours_left: float) -> int:
        """The part of the fare refunded in total, rounded to the nearest cent."""
        return (fare_cents * self.percent_at(hours_left) + 50) // 100

    @staticmethod
    def hours_left(pickup_at: datetime, now: datetime) -> float:
        return (pickup_at - now).total_seconds() / 3600

    def windows(self, pickup_at: datetime, now: Optional[datetime] = None) -> list[Window]:
        """This trip's refund schedule with real deadlines; with `now`, only what is still ahead."""
        out = [Window(pickup_at - timedelta(hours=t.hours), t.percent) for t in self.tiers]
        if not self.tiers or self.tiers[-1].hours > 0:
            out.append(Window(None, 0))
        if now is not None:
            out = [w for w in out if w.until is None or w.until >= now]
        return out

    # ------------------------------------------------------------- words
    def note(self, pickup_at: datetime, now: datetime, fmt) -> str:
        """One line for a trip about to be booked: what cancelling would get back, and until when.
        `fmt` formats a deadline for the reader (local time)."""
        if not self.tiers:
            return "Non-refundable once paid."
        w = self.windows(pickup_at, now)[0]
        if not w.percent:
            return f"Not refundable once paid: pickup is less than {span(self.tiers[-1].hours)} away."
        what = "Free cancellation" if w.percent == 100 else f"{w.percent}% refundable"
        return f"{what} {'until pickup' if w.until == pickup_at else 'until ' + fmt(w.until)}."

    def summary(self) -> str:
        """The policy in a sentence or two, for the reservation card, the FAQ, the terms and the emails."""
        if not self.tiers:
            return "Reservations are non-refundable once paid."
        timed = [t for t in self.tiers if t.hours > 0]
        last = self.tiers[-1]
        if not timed:
            return f"Cancel any time before pickup for {share(last.percent)}."
        clauses = [f"at least {span(t.hours)} before{' pickup' if i == 0 else ''} for {share(t.percent)}"
                   for i, t in enumerate(timed)]
        first = clauses[0] if len(clauses) == 1 else ", ".join(clauses[:-1]) + ", or " + clauses[-1]
        rest = (f"Cancellations after that deadline are eligible for a {last.percent}% refund." if last.hours == 0
                else "Cancellations after that deadline are non-refundable.")
        return f"Cancel {first}. {rest}"

    def headline(self) -> str:
        """A short line for the reservation strip and Stripe's payment page."""
        if not self.tiers:
            return "Non-refundable once paid"
        top = self.tiers[0]
        when = "until pickup" if top.hours == 0 else f"until {span(top.hours)} before pickup"
        return f"Free cancellation {when}" if top.percent == 100 else f"{top.percent}% refundable {when}"

    def title(self) -> str:
        """The heading of the cancellation card on the website."""
        return "Free Cancellation" if self.tiers and self.tiers[0].percent == 100 else "Cancellation Terms"

    def how_to_cancel(self) -> str:
        return ("To cancel, open your trip page using the link in your confirmation email. Any refund due is returned "
                "to your original payment method.")

    def details(self) -> str:
        """The website's cancellation card and FAQ answer."""
        return f"{self.summary()} {self.how_to_cancel()}"
