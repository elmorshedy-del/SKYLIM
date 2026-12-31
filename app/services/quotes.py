"""Persisted quote snapshots with live availability, alternatives and instant eligibility."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

import psycopg
from psycopg.types.json import Jsonb

import data
from ..config import LOCAL_TZ, Settings, payments_live
from ..domain.cancellation import span
from ..domain.catalog import Catalog
from ..domain.pricing import BLOCKING, QuoteDecision, TripRequest, decide_quote, explain, small_party_note
from . import availability, flags, policy

AVAILABILITY_MESSAGES = {
    "unavailable": "We are already reserved around that time.",
    "day_full": "That day is fully committed.",
    "tight": "That time sits close to another trip, so we confirm it personally — usually within the hour.",
}
TIGHT_ONLINE = "That time sits close to another trip, so it can't be reserved online."


def straight_to_payment(conn: psycopg.Connection, s: Settings) -> bool:
    """Reservations go straight to payment, with no request step: payments are live and the owner hasn't
    paused instant booking. Then a time that can't be paid for at once isn't offered online at all."""
    return payments_live(s) and flags.enabled(conn, flags.INSTANT_BOOKING, default=True)


def instant_allowed(conn: psycopg.Connection, *, eligible: bool, pickup_at: datetime, now: datetime,
                    s: Settings) -> bool:
    """Reserve-and-pay without owner approval: bookable, enough notice, payments live, not paused.
    Luggage beyond the guide is paid at once too, flagged for the owner to call (bookings._review_flag)."""
    return (eligible and pickup_at >= now + timedelta(minutes=s.instant_min_notice_minutes)
            and straight_to_payment(conn, s))


def create_quote(conn: psycopg.Connection, req: TripRequest, *, cat: Catalog, settings: Settings, now: datetime,
                 session_id: Optional[str] = None, attribution: Optional[dict] = None, road_source: str = "") -> dict:
    """Price, check and keep a quote. `cat` may carry Google's road miles and tolls for an exact address
    (maps.with_routes); `road_source` says how they were measured ("google", or "model" when Google couldn't be
    reached). Google's own figures give the price and aren't kept, as its terms ask."""
    d: QuoteDecision = decide_quote(cat, req, now=now, min_notice_minutes=settings.min_notice_minutes,
                                    max_advance_days=settings.max_advance_days)
    avail = (availability.fit(conn, cat, availability.job_from_decision(cat, req, d), now, settings)
             if d.eligible else None)
    bookable = d.eligible and avail in availability.BOOKABLE        # tight: bookable as a request...
    instant = bookable and avail == "available" and instant_allowed(conn, eligible=True, pickup_at=req.pickup_at,
                                                                     now=now, s=settings)
    live = straight_to_payment(conn, settings)
    # Too soon to reserve online, but otherwise fine: while reservations go straight to payment, the online
    # notice is the instant notice, so a pickup inside it (even inside the request notice) is arranged by phone.
    only_too_soon = d.amount_cents is not None and set(d.reasons) & BLOCKING == {"too_soon"}
    short_notice = (live and (bookable or only_too_soon)
                    and req.pickup_at < now + timedelta(minutes=settings.instant_min_notice_minutes))
    if live and not instant:
        bookable = False                                            # ...only while there is a request step
    reasons = list(d.reasons) + ([avail] if avail and avail != "available" else [])
    terms = policy.current(conn)                    # the cancellation terms this price is offered with
    expires = now + timedelta(minutes=settings.quote_ttl_minutes)
    destination = req.destination if req.service == "transfer" else None
    row = conn.execute(
        """INSERT INTO quotes (expires_at, service, origin, destination, hours, route_class, pickup_at,
               passengers, large_bags, carry_ons, vehicle_code, amount_cents, price_status, service_start, service_end,
               eligible, needs_review, decision_reasons, pricing_version, availability, session_id,
               attribution, snapshot, created_at)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           RETURNING id""",
        (expires, req.service, req.origin, destination, req.hours, d.route_class, req.pickup_at,
         req.passengers, req.large_bags, req.carry_ons, cat.vehicle["code"], d.amount_cents, d.price_status, d.service_start,
         d.service_end, bookable, d.needs_review, reasons, cat.pricing_version, avail, session_id,
         Jsonb(attribution) if attribution else None,
         Jsonb({**d.snapshot, "policy_version": terms.version, **({"road_source": road_source} if road_source else {}),
                **({"road_miles": None, "tolls_cents": None} if road_source == "google" else {})}),
         now)).fetchone()

    messages = explain([r for r in d.reasons if not (short_notice and r == "too_soon")], cat,
                       min_notice_minutes=settings.min_notice_minutes, max_advance_days=settings.max_advance_days)
    alts: list[dict] = []
    phone = data.BRAND["phone_display"]
    if avail in AVAILABILITY_MESSAGES or short_notice:
        alts = availability.alternatives(conn, cat, req, d.loaded_minutes, now, settings)
    if short_notice:
        messages.append({"code": "short_notice", "message":
                         f"Pickups less than {span(round(settings.instant_min_notice_minutes / 60))} away are "
                         f"arranged by phone: call or text {phone}." + (" Or reserve one of these times:" if alts else "")})
    elif avail == "tight" and live:
        messages.append({"code": avail, "message": TIGHT_ONLINE + (
            " These times are open:" if alts else f" Call or text {phone} and we will try to fit it in.")})
    elif avail in AVAILABILITY_MESSAGES:
        if avail == "tight":
            suffix = " Or reserve instantly at:" if alts else ""
        elif live:
            suffix = " These times are open:" if alts else f" Try another day, or call or text {phone}."
        else:
            suffix = " These times are open:" if alts else " Send a request and we will suggest an alternative."
        messages.append({"code": avail, "message": AVAILABILITY_MESSAGES[avail] + suffix})
    return {
        "quote_id": str(row["id"]),
        "amount_cents": d.amount_cents,
        "list_amount_cents": d.list_cents,
        "offer": d.offer,
        "rate": small_party_note(cat, d.amount_cents, d.standard_cents),
        "currency": "usd",
        "price_status": d.price_status,
        "expires_at": expires.isoformat(),
        "bookable": bookable,
        "instant": instant,
        "needs_review": d.needs_review,
        "policy": {"version": terms.version, "summary": terms.summary(),
                   "note": terms.note(req.pickup_at, now, lambda t: t.astimezone(LOCAL_TZ).strftime(
                       "%a, %b %-d, %-I:%M %p ET"))},
        "availability": avail,
        "alternatives": alts,
        "messages": messages,
        "route": {"service": req.service, "origin": cat.places[req.origin].short,
                  "destination": cat.places[destination].short if destination else None, "hours": req.hours},
        "pickup_at": req.pickup_at.isoformat(),
    }
