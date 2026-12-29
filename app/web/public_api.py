"""Public JSON API used by the website: config, quotes, booking requests, inquiries."""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

import data
from ..config import LOCAL_TZ, get_settings, payments_live
from ..db import tx
from ..domain import points, towns
from ..domain.catalog import get_catalog
from ..domain.preferences import MODE_DEFAULTS, JourneyPreferences
from ..domain.pricing import (BLOCKING, TIME_REASONS, QuoteInputError, TripRequest, decide_quote, explain,
                              parse_local_pickup)
from ..errors import AppError, Invalid, NotFound
from ..services import availability, bookings, maps, notifications, payments, policy, quotes, rewards
from ..services.notifications import trip_url
from .deps import clock, rate_limit

router = APIRouter(prefix="/api", tags=["public"])

EMAIL_RE = re.compile(r"^[^\s@]{1,64}@[^\s@]{1,190}\.[A-Za-z]{2,24}$")


def _clean(v: Optional[str]) -> Optional[str]:
    """Collapse whitespace; empty becomes None."""
    if v is None:
        return None
    v = " ".join(v.split())
    return v or None


def _valid_email(v: str) -> str:
    if not EMAIL_RE.match(v):
        raise ValueError("enter a valid email address")
    return v.lower()


class Strict(BaseModel):
    """Unknown fields are rejected — a browser cannot smuggle in an amount or vehicle."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


ATTRIBUTION_KEYS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "gclid", "gbraid",
                    "wbraid", "fbclid", "msclkid", "referrer", "landing_page", "ga_client_id", "first_seen"}


def _attribution(raw: Optional[dict]) -> Optional[dict]:
    """Keep only known marketing keys, as short strings. No personal data is accepted here."""
    if not raw:
        return None
    clean = {k: str(v)[:300] for k, v in raw.items() if k in ATTRIBUTION_KEYS and v not in (None, "")}
    return clean or None


# A place is a catalog code (data.PLACES) or an exact address's signed point code (domain/points.py).
PLACE_LEN = points.MAX_LEN
SESSION = r"^[A-Za-z0-9_-]{8,36}$"         # Google's session token for one address search (a UUID from the browser)


class QuoteIn(Strict):
    service: Literal["transfer", "hourly"] = "transfer"
    origin: str = Field(max_length=PLACE_LEN)
    destination: Optional[str] = Field(default=None, max_length=PLACE_LEN)
    hours: Optional[float] = Field(default=None, ge=1, le=24)
    pickup_local: str = Field(max_length=20, description="New York wall-clock time, YYYY-MM-DDTHH:MM")
    passengers: int = Field(ge=1, le=20)
    large_bags: int = Field(ge=0, le=20)
    carry_ons: int = Field(default=0, ge=0, le=20)
    session_id: Optional[str] = Field(default=None, max_length=64)
    attribution: Optional[dict] = None


class SlotsIn(Strict):
    service: Literal["transfer", "hourly"] = "transfer"
    origin: str = Field(max_length=PLACE_LEN)
    destination: Optional[str] = Field(default=None, max_length=PLACE_LEN)
    hours: Optional[float] = Field(default=None, ge=1, le=24)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$", description="New York calendar date, YYYY-MM-DD")
    passengers: int = Field(default=1, ge=1, le=20)
    large_bags: int = Field(default=0, ge=0, le=20)
    carry_ons: int = Field(default=0, ge=0, le=20)


class PlaceSearchIn(Strict):
    text: str = Field(min_length=1, max_length=120)
    session: str = Field(pattern=SESSION)


class PlaceResolveIn(Strict):
    id: str = Field(min_length=8, max_length=300, pattern=r"^[A-Za-z0-9_-]+$")
    text: str = Field(default="", max_length=250)       # the suggestion as shown: its town stands in if Google fails
    session: str = Field(pattern=SESSION)


class ContactIn(Strict):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(max_length=254)
    phone: str = Field(min_length=7, max_length=25)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _valid_email(v)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        if not 10 <= len(re.sub(r"\D", "", v)) <= 15:
            raise ValueError("enter a valid mobile number")
        return v


class TripIn(Strict):
    pickup_address: str = Field(min_length=5, max_length=300)
    dropoff_address: str = Field(min_length=3, max_length=300)
    flight_number: Optional[str] = Field(default=None, max_length=12, pattern=r"^[A-Za-z0-9 ]*$")
    notes: Optional[str] = Field(default=None, max_length=500)
    pickup_style: Optional[Literal["meet", "curbside"]] = None      # airport pickups (domain/meeting.py)
    terminal: Optional[str] = Field(default=None, max_length=40)

    @field_validator("pickup_address", "dropoff_address", "flight_number", "notes", "terminal")
    @classmethod
    def _tidy(cls, v: Optional[str]) -> Optional[str]:
        return _clean(v)


class BookingIn(Strict):
    quote_id: uuid.UUID
    contact: ContactIn
    trip: TripIn
    preferences: JourneyPreferences = JourneyPreferences()
    remember_preferences: bool = False
    accept_policy_version: str = Field(max_length=40)
    source: Optional[str] = Field(default=None, max_length=120)
    attribution: Optional[dict] = None
    website: str = Field(default="", max_length=0, description="honeypot — must stay empty")
    # Celeste Stars: the browser only asks; the server decides every amount (services/rewards.py)
    use_stars: bool = False
    referral_code: Optional[str] = Field(default=None, max_length=40)
    expected_amount_cents: Optional[int] = Field(default=None, ge=0, description="the total the rider was shown")


class InquiryIn(Strict):
    kind: Literal["custom_quote", "waitlist", "corporate"] = "custom_quote"
    email: str = Field(max_length=254)
    name: Optional[str] = Field(default=None, max_length=100)
    phone: Optional[str] = Field(default=None, max_length=25)
    message: Optional[str] = Field(default=None, max_length=1500)
    source: Optional[str] = Field(default=None, max_length=120)
    website: str = Field(default="", max_length=0)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _valid_email(v)


# ------------------------------------------------------------------- routes
def _policy_view(terms) -> dict:
    return {"version": terms.version, "summary": terms.summary(), "headline": terms.headline(),
            "tiers": terms.pairs()}


def _stars_view() -> dict:
    """What the website shows of Celeste Stars: nothing at all while the programme is off."""
    terms, sw = rewards.cached()
    if not sw.on:
        return {"on": False}
    return {**sw.view(), "name": terms.name, "summary": terms.summary(), "star_value_cents": terms.star_value_cents,
            "percent_back": terms.percent_back(), "spend_min": terms.spend_min_stars,
            "friend_percent": terms.friend_percent, "friend_max_cents": terms.friend_max_cents,
            "referral_days": data.STARS["referral_link_days"]}


@router.get("/config")
def public_config() -> dict:
    """What the website may show. Features that are off are hidden, not faked."""
    s, cat = get_settings(), get_catalog()
    p = cat.params
    return {
        "payments_live": payments_live(s),
        "payment_methods": list(s.payment_methods_display),
        "tracking": s.tracking_enabled,
        "pricing_approved": cat.pricing_approved,
        "min_notice_hours": round(s.min_notice_minutes / 60),
        "hourly": {"cents": p["hourly_cents"], "min_hours": p["hourly_min_hours"], "max_hours": p["hourly_max_hours"]},
        "policy": _policy_view(policy.cached()[0]),
        "stars": _stars_view(),
        "vehicle": {"name": cat.vehicle["class_name"], "max_passengers": cat.vehicle["max_passengers"],
                    "luggage_capacity": cat.vehicle["luggage_capacity"], "luggage_guide": cat.vehicle["luggage_guide"]},
        "amenities": {k: v["label"] for k, v in cat.amenities.items() if v["available"]},
        "places": {k: {"name": pl.name, "short": pl.short, "group": pl.group, "airport": pl.is_airport}
                   for k, pl in cat.places.items()},
        "address_search": maps.enabled(),
        "mode_defaults": {m.value: {k: v.value for k, v in d.items()} for m, d in MODE_DEFAULTS.items()},
    }


def _signed(now: datetime, *codes: Optional[str]) -> None:
    """An address's point code must be one this server signed (maps.suggest, maps.resolve), and not too long ago for a
    point of Google's: a browser can't move a point or change its county. Catalog codes are checked by the quote rules
    (unknown place)."""
    for code in codes:
        if points.is_point(code) and (not points.verify(code, maps.signing_key())
                                      or points.outdated(code, now.date())):
            raise Invalid("Please choose the address again.", code="bad_address")


@router.post("/places/suggest", dependencies=[rate_limit("places", 240)])
def place_suggest(body: PlaceSearchIn) -> dict:
    """Addresses for what the rider has typed, and what to add when there are none (services/maps.py)."""
    return maps.suggest(get_catalog(), body.text, body.session)


@router.get("/places/town", dependencies=[rate_limit("places", 240)])
def place_town(name: str = Query(max_length=60), state: str = Query(pattern="^[A-Z]{2}$")) -> dict:
    """A town of the Pricing page's fare map as a place to quote, at the price the map shows: {"code", "label"}."""
    town = towns.find(get_catalog(), name, state, maps.signing_key())
    if town is None:
        raise NotFound("We don't know that town.")
    return town


@router.post("/places/resolve", dependencies=[rate_limit("places_resolve", 30)])
def place_resolve(body: PlaceResolveIn, now: datetime = Depends(clock)) -> dict:
    """A chosen suggestion of Google's as a place to quote: a signed point code, or the catalog's airport or borough."""
    try:
        return maps.resolve(get_catalog(), body.id, body.session, body.text, now.date())
    except maps.MapsError as e:
        raise Invalid(str(e), code="bad_address")


@router.post("/quotes", dependencies=[rate_limit("quotes", 30)])
def create_quote(body: QuoteIn, now: datetime = Depends(clock)) -> dict:
    _signed(now, body.origin, body.destination)
    try:
        req = TripRequest(service=body.service, origin=body.origin,
                          destination=body.destination if body.service == "transfer" else None,
                          hours=body.hours if body.service == "hourly" else None,
                          pickup_at=parse_local_pickup(body.pickup_local), passengers=body.passengers,
                          large_bags=body.large_bags, carry_ons=body.carry_ons)
        # Google's road miles and tolls for an exact address, fetched before the database transaction opens
        cat, road = maps.with_routes(get_catalog(), [req.origin, req.destination])
        with tx() as conn:
            return quotes.create_quote(conn, req, cat=cat, settings=get_settings(), now=now,
                                       session_id=body.session_id, attribution=_attribution(body.attribution),
                                       road_source=road)
    except QuoteInputError as e:
        raise Invalid(str(e))


@router.post("/slots", dependencies=[rate_limit("slots", 60)])
def pickup_slots(body: SlotsIn, now: datetime = Depends(clock)) -> dict:
    """Pickup times that can be reserved online on one day — shown like appointment slots.

    If the route itself can't be booked online (authority, capacity, hours), the reason comes back
    instead of times, worded exactly as a quote would word it.
    """
    s, cat = get_settings(), get_catalog()
    _signed(now, body.origin, body.destination)
    try:
        day = date.fromisoformat(body.date)
    except ValueError:
        raise Invalid("Choose a valid date.")
    if body.origin not in cat.places or (body.service == "transfer" and body.destination not in cat.places):
        raise Invalid("Choose where we collect you and where you are going.")
    probe_at = datetime.combine(day, datetime.min.time().replace(hour=12), LOCAL_TZ)
    req = TripRequest(service=body.service, origin=body.origin,
                      destination=body.destination if body.service == "transfer" else None,
                      hours=body.hours if body.service == "hourly" else None, pickup_at=probe_at,
                      passengers=body.passengers, large_bags=body.large_bags, carry_ons=body.carry_ons)
    # Reasons that apply whatever the time (route, capacity, hours) are explained instead of listing times.
    d = decide_quote(cat, req, now=now, min_notice_minutes=0, max_advance_days=10_000)
    route_reasons = [r for r in d.reasons if r in BLOCKING and r not in TIME_REASONS]
    ops = data.OPERATIONS
    result = {"date": body.date, "note": ops["availability_note"], "phone": data.BRAND["phone_display"],
              "slots": [], "messages": []}
    if route_reasons:
        result["messages"] = explain(route_reasons, cat, min_notice_minutes=s.min_notice_minutes,
                                     max_advance_days=s.max_advance_days)
        return result
    with tx() as conn:
        result["slots"] = availability.day_slots(conn, cat, req, day, now, s, ops["slots"],
                                                 instant_only=quotes.straight_to_payment(conn, s))
    return result


@router.post("/bookings", status_code=201, dependencies=[rate_limit("bookings", 6)])
def create_booking(body: BookingIn, request: Request, now: datetime = Depends(clock)) -> dict:
    """Reserve. While payments are live, every online reservation is held and sent straight to
    payment (instant): times that can't be paid for at once aren't offered. While payments are off,
    or the owner has paused instant booking, a reservation is a request for the owner to approve.
    The server decides which — never the browser."""
    from .stars import verified_customer          # the device pass that lets Stars be used

    s = get_settings()
    with tx() as conn:
        q = conn.execute("SELECT * FROM quotes WHERE id = %s", (body.quote_id,)).fetchone()
        live = quotes.straight_to_payment(conn, s)
        stars_customer = verified_customer(conn, request, body.contact.email) if body.use_stars else None
        # Notice is measured from when the price was given: a quote stays good for its whole life.
        instant = bool(q) and q["availability"] == "available" and quotes.instant_allowed(
            conn, eligible=q["eligible"], pickup_at=q["pickup_at"], now=min(now, q["created_at"]), s=s)
        b, token = bookings.create(
            conn, quote_id=body.quote_id,
            contact=bookings.Contact(body.contact.name, body.contact.email, body.contact.phone),
            trip=bookings.TripDetails(body.trip.pickup_address, body.trip.dropoff_address,
                                      body.trip.flight_number, body.trip.notes,
                                      body.trip.pickup_style, body.trip.terminal),
            preferences=body.preferences, remember=body.remember_preferences,
            accepted_policy_version=body.accept_policy_version, source=body.source,
            cat=get_catalog(), now=now, attribution=_attribution(body.attribution), instant=instant, settings=s,
            fallback_to_request=not live, use_stars=body.use_stars, referral_code=body.referral_code,
            stars_customer=stars_customer, expected_amount_cents=body.expected_amount_cents)
    checkout_url = None
    if instant:
        try:
            checkout_url = payments.start_checkout(token, now=now, s=s)
        except AppError:
            checkout_url = None          # the trip page offers "Pay securely" with the same hold
    return {"booking_id": str(b["id"]), "ref": b["ref"], "status": b["status"], "instant": instant,
            "amount_cents": b["amount_cents"], "fare_cents": b["fare_cents"], "stars_spent": b["stars_spent"],
            "stars_cents": b["stars_cents"], "referral_cents": b["referral_cents"],
            "trip_url": trip_url(b["id"]), "trip_token": token, "checkout_url": checkout_url}


@router.post("/inquiries", status_code=201, dependencies=[rate_limit("inquiries", 5)])
def create_inquiry(body: InquiryIn, now: datetime = Depends(clock)) -> dict:
    with tx() as conn:
        row = conn.execute(
            """INSERT INTO inquiries (kind, email, name, phone, message, source, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (body.kind, body.email, _clean(body.name), _clean(body.phone), body.message, body.source, now)
        ).fetchone()
        notifications.enqueue_inquiry(conn, {"kind": body.kind, "email": body.email, "name": _clean(body.name),
                                             "phone": _clean(body.phone), "message": body.message},
                                      dedupe=f"inquiry:{row['id']}")   # pressing Reply answers them
    return {"ok": True}
