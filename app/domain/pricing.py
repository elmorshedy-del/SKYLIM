"""Quote decisions: price, eligibility and the calendar window a reservation occupies.

Pure functions only — no database, no clock reads, no environment. Everything a
decision depends on is passed in, so the same rules run in the API, the admin
panel and offline tools, and are trivially testable.

Every price a client sees comes from here: journey_fare (a journey, as the website, the fare map, the landing pages
and pricing.md show it), hourly_fare (the hourly rate) and decide_quote (a reservation's quote), on the same rules —
licensed (a licence switched on covers the route), quoted_personally (a journey long enough to be priced by hand) and
rates.introductory (the launch offer). The numbers are data.PRICING's; change them there and every price follows.

A small party travels point to point at the Solo & Couples Rate (data.PRICING["small_party"]): fits_small_party says
who does, rates.small_party_cents what they pay, small_party_note how it is put to them. A fare set at that rate always
carries the standard fare of the same ride beside it (standard_cents), so everyone who reads it — the quote, the
emails, the trip page, the dashboard, a later change of the ride — knows which rate it is and what a larger party pays.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

from ..config import LOCAL_TZ
from . import rates
from .catalog import Catalog, Place

SERVICES = ("transfer", "hourly")

# Client-facing explanation for every reason code a quote can carry.
REASONS = {
    "custom_route": "This is a longer journey, so we prepare the price personally. Send the details and "
                    "you will have a firm quote shortly.",
    "authority_arranged": "We arrange journeys on this route by request. Send the details and we will "
                          "confirm availability and price personally.",
    "too_soon": "We ask for at least {notice_hours} hours' notice so every detail can be confirmed.",
    "too_far": "We accept reservations up to {max_days} days ahead.",
    "over_capacity": "The Escalade seats up to {max_pax} guests.",
    "capacity_review": "That is more luggage than our guide shows for this many guests, so we will call to "
                       "confirm the arrangement before your trip, and refund you in full if it can't fit.",
    "hours_range": "Hourly reservations run from {min_hours} to {max_hours} hours.",
    "estimate": "Estimated — confirmed before any payment.",
}
BLOCKING = {"custom_route", "authority_arranged", "too_soon", "too_far", "over_capacity", "hours_range"}
TIME_REASONS = {"too_soon", "too_far"}      # depend on the pickup time, not the route


class QuoteInputError(ValueError):
    """Input that can never produce a quote (unknown place, impossible time…)."""


@dataclass(frozen=True)
class TripRequest:
    service: str                  # "transfer" | "hourly"
    origin: str
    destination: Optional[str]    # None for hourly
    pickup_at: datetime           # timezone-aware
    passengers: int
    large_bags: int
    hours: Optional[float] = None
    carry_ons: int = 0


@dataclass(frozen=True)
class QuoteDecision:
    amount_cents: Optional[int]   # what the client pays
    standard_cents: Optional[int]  # at the Solo & Couples Rate: what a larger party pays for this ride; else None
    list_cents: Optional[int]     # long-run list price (the reference price)
    offer: Optional[dict]         # introductory offer applied, if any
    price_status: str             # "firm" | "estimate" | "custom"
    eligible: bool
    needs_review: bool
    reasons: tuple[str, ...]
    service_start: datetime
    service_end: datetime
    loaded_minutes: int
    route_class: str
    snapshot: dict = field(default_factory=dict)


# ------------------------------------------------------------------- time
def parse_local_pickup(value: str) -> datetime:
    """Interpret 'YYYY-MM-DDTHH:MM' as New York wall-clock time; return UTC.

    The browser's timezone is irrelevant: a client in London booking a Newark
    pickup means Newark time. Times skipped by the spring DST change are
    rejected; for the repeated autumn hour the first occurrence is used.
    """
    try:
        naive = datetime.strptime(value.strip()[:16], "%Y-%m-%dT%H:%M")
    except (ValueError, AttributeError):
        raise QuoteInputError("Pickup time must look like 2026-11-25T06:30.")
    local = naive.replace(tzinfo=LOCAL_TZ, fold=0)
    if local.astimezone(timezone.utc).astimezone(LOCAL_TZ).replace(tzinfo=None) != naive:
        raise QuoteInputError("That time does not exist on the clock that day (daylight saving change).")
    return local.astimezone(timezone.utc)


def traffic_factor(at: datetime) -> float:
    """Conservative metro-area congestion multiplier for the local hour of travel."""
    local = at.astimezone(LOCAL_TZ)
    weekday = local.weekday() < 5
    h = local.hour + local.minute / 60
    if weekday and 6.5 <= h < 9.5:
        return 1.45
    if weekday and 15.5 <= h < 19:
        return 1.70 if local.weekday() == 4 else 1.50
    if not weekday and 11 <= h < 18:
        return 1.15
    if h >= 22 or h < 5:
        return 0.85
    return 1.0


# ------------------------------------------------------- authority, capacity
def classify(o: Place, d: Optional[Place]) -> str:
    """Classify a trip by the licence that covers it (data.OPERATIONS['authority'] switches each on):

      nyc_pickup        starts in New York City                     (NYC TLC licence)
      into_nyc          starts outside NYC, ends in it              (e.g. Newark or Bergen -> Manhattan)
      nj_intrastate     both ends in New Jersey, NYC not involved   (NJ municipal limousine licence)
      interstate        crosses a state line without touching NYC   (e.g. Bergen -> Westchester)
      other_intrastate  both ends in one other state, outside NYC   (e.g. Westchester -> HPN)

    Hourly service is classified by where it starts (d None).
    """
    d = d or o
    if o.nyc:
        return "nyc_pickup"
    if d.nyc:
        return "into_nyc"
    if o.state != d.state:
        return "interstate"
    return "nj_intrastate" if o.state == "NJ" else "other_intrastate"


def route_class(cat: Catalog, origin: str, destination: Optional[str]) -> str:
    """classify, for place codes (a catalog place's or an exact address's)."""
    return classify(cat.places[origin], cat.places[destination] if destination else None)


def licensed(cat: Catalog, rclass: str) -> bool:
    """Whether a licence switched on in data.OPERATIONS['authority'] covers trips of this class; the others are
    arranged on request (never refused, never priced online)."""
    return bool(cat.authority.get(rclass, False))


def quoted_personally(cat: Catalog, est: rates.Estimate) -> bool:
    """A journey that commits the car so long (data.PRICING['max_committed_min_for_instant_price']) that it is
    priced by hand: no price online."""
    return est.committed_minutes > cat.params["max_committed_min_for_instant_price"]


LUGGAGE_UNITS = {"large": 2, "carry_on": 1}


def luggage_units(large_bags: int, carry_ons: int) -> int:
    return large_bags * LUGGAGE_UNITS["large"] + carry_ons * LUGGAGE_UNITS["carry_on"]


def luggage_capacity(vehicle: dict, passengers: int) -> int:
    """Luggage units available with this many guests seated (fewer guests -> third row folds)."""
    for max_guests, units in sorted(vehicle["luggage_capacity"]):
        if passengers <= max_guests:
            return units
    return 0


def capacity_check(vehicle: dict, passengers: int, large_bags: int, carry_ons: int = 0) -> Optional[str]:
    """None if it fits; 'capacity_review' if snug (confirmed with the client); 'over_capacity'."""
    if passengers < 1 or passengers > vehicle["max_passengers"]:
        return "over_capacity"
    fits = luggage_units(large_bags, carry_ons) <= luggage_capacity(vehicle, passengers)
    return None if fits else "capacity_review"


# ----------------------------------------------------------------- window
def heavy_day_factor(cat: Catalog, at: datetime) -> float:
    """Known heavy-traffic days (data.SCHEDULING['heavy_days']), by local date."""
    return float(cat.scheduling.get("heavy_days", {}).get(at.astimezone(LOCAL_TZ).date().isoformat(), 1.0))


def drive_factor(cat: Catalog, at: datetime) -> float:
    return traffic_factor(at) * heavy_day_factor(cat, at)


def service_window(cat: Catalog, req: TripRequest, loaded_minutes: int) -> tuple[datetime, datetime]:
    """The time the car is committed to this trip itself: on site before pickup until the drop-off is done.

    Getting there and moving on depend on the neighbouring trips, so availability.fit adds those drives
    (from the previous drop-off, to the next pickup) and the buffers — not this window.
    """
    p = cat.params
    origin = cat.places[req.origin]
    wait = p["airport_wait_min"] if origin.is_airport else cat.policy.get("wait_included_min", 15)
    if req.service == "hourly":
        on_job = (req.hours or p["hourly_min_hours"]) * 60
    else:
        on_job = wait + loaded_minutes * drive_factor(cat, req.pickup_at) + p["curbside_min"]
    return (req.pickup_at - timedelta(minutes=p["early_arrival_min"]),
            req.pickup_at + timedelta(minutes=round(on_job)))


def leg_minutes(cat: Catalog, a: Optional[str], b: Optional[str], at: datetime) -> float:
    """Drive between two place codes at that time of day; None means the chauffeur's home base."""
    pa = cat.places[a] if a else cat.base
    pb = cat.places[b] if b else cat.base
    return rates.drive_minutes(cat, pa, pb) * drive_factor(cat, at)


def risk_of(cat: Catalog, req: TripRequest) -> str:
    """What could make this trip run late — sets the buffer after it (data.SCHEDULING)."""
    if req.service == "hourly":
        return "hourly"
    return "airport_arrival" if cat.places[req.origin].is_airport else "standard"


# ------------------------------------------------------- the price a client sees
@dataclass(frozen=True)
class Fare:
    """A price as a client sees it: the regular price (list_cents) and today's (cents), the launch offer making the
    difference while one runs (offer: its label, percent_off, ends and off_cents; None when none applies)."""
    list_cents: int
    cents: int
    offer: Optional[dict] = None


def with_offer(cat: Catalog, cents: int, now: datetime) -> Fare:
    """A fare the formula (or the hourly rate) gives as `cents`, as clients see it at `now`: its regular price
    (rates.regular_cents) and today's, the launch offer running at `now` taken off it (rates.introductory)."""
    list_cents = rates.regular_cents(cat, cents)
    amount, offer = rates.introductory(cat, list_cents, now)
    return Fare(list_cents, amount, offer)


def fits_small_party(cat: Catalog, passengers: int, large_bags: int) -> bool:
    """Whether a party travels point to point at the Solo & Couples Rate (data.PRICING["small_party"]): few enough
    guests, with few enough large bags. Never, while the rate is switched off."""
    rule = cat.params.get("small_party")
    return bool(rule) and passengers <= rule["max_guests"] and large_bags <= rule["max_large_bags"]


def party_guests(cat: Catalog, *, small: bool) -> str:
    """The guests each rate is for, in words: "1–2 guests" (the Solo & Couples Rate), "3–6 guests" (standard); with the
    rate switched off, the standard price is everyone's: "1–6 guests"."""
    rule, most = cat.params.get("small_party"), cat.vehicle["max_passengers"]
    first, last = (1, rule["max_guests"]) if small else ((rule["max_guests"] if rule else 0) + 1, most)
    return f"{first}–{last} guests"


def small_party_words(cat: Catalog) -> dict[str, str]:
    """The Solo & Couples Rate in words, the same wherever it is named: {name, covers ("1–2 guests with up to 2 large
    bags"), larger ("3–6 guests")}; empty while it is switched off."""
    rule = cat.params.get("small_party")
    return {"name": rule["name"],
            "covers": f"{party_guests(cat, small=True)} with up to {rule['max_large_bags']} large bags",
            "larger": party_guests(cat, small=False)} if rule else {}


def small_party_note(cat: Catalog, fare_cents: Optional[int], standard_cents: Optional[int]) -> Optional[dict]:
    """What everyone is told about a fare set at the Solo & Couples Rate ({name, detail}): its name, whom it covers and
    what a larger party pays for the same ride. The booking card, the emails, the trip page and the dashboard all show
    these words. None for every other fare, and where the rate saves nothing (a journey at the minimum fare)."""
    words = small_party_words(cat)
    if not words or not standard_cents or fare_cents is None or standard_cents <= fare_cents:
        return None
    return {"name": words["name"],
            "detail": f"For {words['covers']}. ${standard_cents / 100:,.0f} for {words['larger']}."}


def journey_fare(cat: Catalog, origin: Place, destination: Place, now: datetime, *,
                 small_party: bool = False) -> Optional[Fare]:
    """A journey's price as the site shows it at `now`, the same a reservation is quoted (decide_quote): the standard
    price, or what a small party pays (the Solo & Couples Rate; the standard price while it is switched off). None where
    the journey is arranged on request: a route no licence switched on covers, or one long enough to be priced by
    hand. The Pricing page, the fare map, the landing pages, pricing.md and the rates for search engines all ask
    here, so a price changed in data.PRICING changes on every one of them."""
    if not licensed(cat, classify(origin, destination)):
        return None
    est = rates.journey(cat, origin, destination)
    if quoted_personally(cat, est):
        return None
    return with_offer(cat, est.small_party_cents if small_party else est.cents, now)


def hourly_fare(cat: Catalog, now: datetime) -> Fare:
    """The published hourly rate (data.PRICING['hourly_cents']), with the launch offer running at `now`."""
    return with_offer(cat, cat.params["hourly_cents"], now)


def hours_fare(cat: Catalog, hours: float, now: datetime) -> Fare:
    """A ride by the hour: the hourly rate at `now` (hourly_fare), regular and today's, times the hours charged (never
    fewer than data.PRICING['hourly_min_hours'], as rates.hourly), so the hourly rate the Pricing page shows, times
    the hours, is what the ride costs."""
    rate = hourly_fare(cat, now)
    charged = max(float(hours), cat.params["hourly_min_hours"])
    list_cents, cents = round(charged * rate.list_cents), round(charged * rate.cents)
    return Fare(list_cents, cents, {**rate.offer, "off_cents": list_cents - cents} if rate.offer else None)


# ------------------------------------------------------------------ quote
def decide_quote(cat: Catalog, req: TripRequest, *, now: datetime, min_notice_minutes: int,
                 max_advance_days: int) -> QuoteDecision:
    if req.service not in SERVICES:
        raise QuoteInputError("Choose point to point or by the hour.")
    if req.origin not in cat.places:
        raise QuoteInputError("Unknown pickup area.")
    if req.service == "transfer":
        if not req.destination or req.destination not in cat.places:
            raise QuoteInputError("Unknown destination.")
        if req.destination == req.origin and not cat.places[req.origin].kind == "area":
            raise QuoteInputError("Pickup and destination are the same place.")
    if req.pickup_at.tzinfo is None:
        raise QuoteInputError("Pickup time must be timezone-aware.")

    p = cat.params
    reasons: list[str] = []
    destination = req.destination if req.service == "transfer" else None
    rclass = route_class(cat, req.origin, destination)
    if not licensed(cat, rclass):
        reasons.append("authority_arranged")

    road, tolls = None, None   # the passenger road miles and the tolls a journey is priced on
    standard = None            # the standard fare, beside one at the Solo & Couples Rate
    if req.service == "hourly":
        hours = req.hours or 0
        if not p["hourly_min_hours"] <= hours <= p["hourly_max_hours"]:
            reasons.append("hours_range")
        fare = hours_fare(cat, hours, now)
        loaded = round(hours * 60)
        committed = None
    else:
        est = rates.journey(cat, cat.places[req.origin], cat.places[destination])
        fare = with_offer(cat, est.cents, now)
        if fits_small_party(cat, req.passengers, req.large_bags):
            standard, fare = fare.cents, with_offer(cat, est.small_party_cents, now)
        loaded, committed = est.loaded_minutes, est.committed_minutes
        road, tolls = est.road_miles, est.tolls_cents
        if quoted_personally(cat, est):
            reasons.append("custom_route")
            fare = standard = None
    amount = fare.cents if fare else None

    if req.pickup_at < now + timedelta(minutes=min_notice_minutes):
        reasons.append("too_soon")
    if req.pickup_at > now + timedelta(days=max_advance_days):
        reasons.append("too_far")
    cap = capacity_check(cat.vehicle, req.passengers, req.large_bags, req.carry_ons)
    if cap:
        reasons.append(cap)

    if amount is None:
        status = "custom"
    elif cat.pricing_approved:
        status = "firm"
    else:
        status = "estimate"
        reasons.append("estimate")

    list_cents, offer = (fare.list_cents, fare.offer) if fare else (None, None)

    start, end = service_window(cat, req, loaded)
    snapshot = {
        "service": req.service, "origin": req.origin, "destination": destination, "hours": req.hours,
        "pickup_at": req.pickup_at.isoformat(), "passengers": req.passengers, "large_bags": req.large_bags,
        "carry_ons": req.carry_ons, "amount_cents": amount, "standard_cents": standard,
        "list_cents": list_cents, "offer": offer,
        "price_rule": "formula" if road is not None else None, "road_miles": road, "tolls_cents": tolls,
        "pricing_version": cat.pricing_version, "pricing_approved": cat.pricing_approved,
        "loaded_minutes": loaded, "committed_minutes": committed, "route_class": rclass,
        "traffic_factor": traffic_factor(req.pickup_at), "home_base": cat.home_base,
        "policy_version": cat.policy["version"],
    }
    return QuoteDecision(amount_cents=amount, standard_cents=standard, list_cents=list_cents, offer=offer,
                         price_status=status,
                         eligible=amount is not None and not (set(reasons) & BLOCKING),
                         needs_review="capacity_review" in reasons, reasons=tuple(reasons),
                         service_start=start, service_end=end, loaded_minutes=loaded, route_class=rclass,
                         snapshot=snapshot)


def explain(reasons, cat: Catalog, *, min_notice_minutes: int, max_advance_days: int) -> list[dict]:
    """Reason codes -> [{code, message}] for the browser."""
    p = cat.params
    ctx = {"notice_hours": max(1, round(min_notice_minutes / 60)), "max_days": max_advance_days,
           "max_pax": cat.vehicle["max_passengers"], "min_hours": p["hourly_min_hours"],
           "max_hours": p["hourly_max_hours"]}
    return [{"code": r, "message": REASONS[r].format(**ctx)} for r in reasons if r in REASONS]
