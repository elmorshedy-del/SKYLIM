"""Ride changes (docs/RIDE-CHANGES.md): change the stops, the drop-off, the hours or the airport meeting point of a
confirmed ride from the private trip page, and pay or get back only the difference.

    quote()    prices a change (domain/ride_changes.py) and keeps it for a few minutes; nothing changes yet
    confirm()  the rider's yes. At no charge or with a refund the change applies at once; costing more, it opens a
               Stripe Checkout page for the difference and applies only when Stripe's signed message says it was
               paid (payments.handle_event -> on_paid)
    apply()    writes a change once, on the booking revision it was priced on: the ride, its calendar time, the fare,
               the refund owed (from the newest payment first), the emails — in one transaction

The ride stands as booked until a change applies. A change paid for after it can no longer be made (the ride changed
again or was cancelled, or the time was taken meanwhile) is refunded in full, and the rider told. Riders change a
ride until RIDE_CHANGES["notice_minutes"] before pickup; after that they call, and the owner can make the same change
from /admin for the rider to confirm, up to the end of the ride.
"""
from __future__ import annotations

import logging
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Optional

import psycopg
from psycopg.types.json import Jsonb

import data
from ..config import Settings, get_settings, payments_live, payments_possible
from ..db import tx
from ..domain import meeting, points, rates
from ..domain import ride_changes as rc
from ..domain.catalog import Catalog, get_catalog
from ..domain.pricing import licensed, quoted_personally, route_class
from ..domain.status import ACTIVE_TRIP, Status
from ..errors import Conflict, Invalid, NotFound, Unavailable
from . import availability, bookings, money, notifications

log = logging.getLogger("celeste.changes")
RULES = data.RIDE_CHANGES
RIDER_CAN_CHANGE = {Status.CONFIRMED}
OWNER_CAN_CHANGE = {Status.CONFIRMED} | ACTIVE_TRIP

REFUSALS = {
    "not_confirmed": "This ride can be changed once it is confirmed.",
    "too_late": "Changes online close {hours} before pickup. Please call us and we'll arrange it.",
    "ended": "This ride can't be changed any more.",
    "off": "Changes online aren't open yet. Please call us and we'll arrange it.",
}


# ------------------------------------------------------------------ the ride as it stands
def ride_of(conn: psycopg.Connection, b: dict) -> rc.Ride:
    q = conn.execute("SELECT origin, destination FROM quotes WHERE id = %s", (b["quote_id"],)).fetchone()
    return rc.Ride(service=b["service"], origin=q["origin"], dropoff_place=b["dropoff_place"] or q["destination"],
                   dropoff_address=b["dropoff_address"],
                   stops=tuple(rc.Stop(s["place"], s["address"], bool(s.get("courtesy"))) for s in b["stops"] or []),
                   hours=float(b["hours"]) if b["hours"] is not None else None,
                   pickup_style=b["pickup_style"], terminal=b["terminal"])


def notice_words() -> str:
    m = RULES["notice_minutes"]
    return f"{m // 60} hour{'s' if m // 60 != 1 else ''}" if m % 60 == 0 else f"{m} minutes"


def refusal(b: dict, *, actor: str, now: datetime, s: Settings | None = None) -> Optional[str]:
    """Why this ride can't be changed by `actor` now (a REFUSALS code), or None."""
    status = Status(b["status"])
    if not (s or get_settings()).ride_changes_enabled:
        return "off"
    if actor == "admin":
        return None if status in OWNER_CAN_CHANGE else "ended"
    if status in ACTIVE_TRIP or status in (Status.COMPLETED, Status.CANCELLED, Status.DECLINED, Status.EXPIRED):
        return "ended"
    if status not in RIDER_CAN_CHANGE:
        return "not_confirmed"
    if b["pickup_at"] - now < timedelta(minutes=RULES["notice_minutes"]):
        return "too_late"
    return None


def refusal_message(code: str) -> str:
    return REFUSALS[code].format(hours=notice_words())


# ------------------------------------------------------------------ the ride as asked
def _clean(text: Optional[str]) -> str:
    return " ".join((text or "").split())


def build(cat: Catalog, before: rc.Ride, ask: dict) -> rc.Ride:
    """The ride as the rider wants it. `ask` is the whole wish: stops (in order), dropoff {place, address}, hours
    (by the hour), pickup_style and terminal (airport pickups); anything left out stays as it is."""
    stops_in = ask["stops"] if ask.get("stops") is not None else [s.__dict__ for s in before.stops]
    if len(stops_in) > RULES["max_stops"]:
        raise Invalid(f"Up to {RULES['max_stops']} stops can be added here. For more, please call us.")
    courtesy = {s.key() for s in before.stops if s.courtesy}
    # an exact address (a point code) can only be one this ride already has: new places are areas from the list
    own = set(before.route_places())
    allowed = lambda code: code in cat.places and (not points.is_point(code) or code in own)  # noqa: E731
    stops = []
    for s in stops_in:
        place, address = s.get("place"), _clean(s.get("address"))
        if not allowed(place):
            raise Invalid("Choose the area of each stop.", code="bad_stop")
        if not 3 <= len(address) <= 300:
            raise Invalid("Give the address of each stop.", code="bad_stop")
        stop = rc.Stop(place, address)
        if stop.key() in courtesy:                    # a courtesy stop kept as it was stays on us (once)
            courtesy.discard(stop.key())
            stop = replace(stop, courtesy=True)
        stops.append(stop)

    d = ask.get("dropoff") or {}
    place = d["place"] if "place" in d else before.dropoff_place
    if place is None and before.service == "transfer" or place is not None and not allowed(place):
        raise Invalid("Choose the area of the drop-off.", code="bad_dropoff")
    if before.service == "transfer" and place == before.origin and cat.places[place].kind != "area":
        raise Invalid("The drop-off can't be the pickup place.", code="bad_dropoff")
    address = _clean(d["address"]) if "address" in d else before.dropoff_address
    if not 3 <= len(address) <= 300:
        raise Invalid("Give the drop-off address.", code="bad_dropoff")

    hours = before.hours
    if before.service == "hourly" and ask.get("hours") is not None:
        hours = float(ask["hours"])
        step = RULES["extend_step_minutes"] / 60
        if hours < (before.hours or 0):
            raise Invalid("Booked hours can't be shortened here. Please call us.", code="bad_hours")
        if abs(round((hours - before.hours) / step) * step - (hours - before.hours)) > 1e-6:
            raise Invalid(f"Add time in steps of {RULES['extend_step_minutes']} minutes.", code="bad_hours")
        if hours > cat.params["hourly_max_hours"]:
            raise Invalid(f"Up to {cat.params['hourly_max_hours']} hours can be reserved online.", code="bad_hours")

    style, terminal = before.pickup_style, before.terminal
    if "pickup_style" in ask or "terminal" in ask:
        try:
            style, terminal = meeting.choose(before.origin, ask.get("pickup_style", style), ask.get("terminal", terminal))
        except meeting.MeetingError as e:
            raise Invalid(str(e), code="bad_meeting")
    return rc.Ride(service=before.service, origin=before.origin, dropoff_place=place, dropoff_address=address,
                   stops=tuple(stops), hours=hours, pickup_style=style, terminal=terminal)


def _check_route(cat: Catalog, ride: rc.Ride) -> None:
    """A changed route must still be one we may drive and price online (the same rules as a new reservation)."""
    places = ride.route_places()
    for there in places[1:]:
        if there != ride.origin and not licensed(cat, route_class(cat, ride.origin, there)):
            raise Conflict("We arrange that journey personally. Please call us to change your ride.",
                           code="arranged_personally")
    if ride.service == "transfer":
        est = rates.route(cat, [cat.places[c] for c in places])
        if quoted_personally(cat, est):
            raise Conflict("A journey this long is arranged personally. Please call us to change your ride.",
                           code="arranged_personally")


def _courtesy_available(b: dict, before: rc.Ride, after: rc.Ride) -> bool:
    """The one courtesy stop: unused, or its stop is being removed now, before pickup (then it is free again)."""
    if not b["courtesy_used"]:
        return True
    kept = {s.key() for s in after.stops}
    return b["status"] == Status.CONFIRMED and not any(s.courtesy and s.key() in kept for s in before.stops)


def _fits(conn, cat: Catalog, b: dict, after: rc.Ride, end: datetime, now: datetime, s: Settings, *,
          actor: str) -> bool:
    """Whether the changed ride still fits the chauffeur's day (availability.fit, with the ride's own time left out).
    A ride that ends no later, at the same place, always fits. A rider's change must leave the time "available",
    unless the ride was already tight; the owner may make it tight."""
    res = conn.execute("""SELECT vehicle_id, driver_id, end_place, upper(during) AS until FROM reservations
                          WHERE booking_id = %s AND released_at IS NULL""", (b["id"],)).fetchone()
    if res is None:
        return False
    if end <= res["until"] and after.end_place == res["end_place"]:
        return True
    current = replace(bookings._job(conn, cat, b), end=res["until"], end_place=res["end_place"])
    changed = replace(current, end=end, end_place=after.end_place)
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"calendar:{res['driver_id']}",))
    where = {"vehicle_id": res["vehicle_id"], "driver_id": res["driver_id"], "exclude": b["id"]}
    verdict = availability.fit(conn, cat, changed, now, s, **where)
    if verdict == "available":
        return True
    return verdict == "tight" and (actor == "admin" or availability.fit(conn, cat, current, now, s, **where) == "tight")


# ------------------------------------------------------------------ words
def _place(cat: Catalog, code: Optional[str]) -> str:
    return cat.places[code].short if code else ""


def place_choices(cat: Catalog, ride: rc.Ride) -> list[dict]:
    """The areas a stop or the drop-off can be in, grouped as on the website, after the ride's own exact addresses
    (a ride booked on addresses keeps them selectable; new places are areas from the list)."""
    mine = list(dict.fromkeys(c for c in ride.route_places() if points.is_point(c)))
    groups = [{"group": "This ride", "places": [{"code": c, "name": cat.places[c].name} for c in mine]}] if mine else []
    return groups + [{"group": g, "places": [{"code": p["code"], "name": p["name"]} for p in data.PLACES
                                              if p["group"] == g]} for g in data.PLACE_GROUPS]


def describe(cat: Catalog, before: rc.Ride, after: rc.Ride) -> str:
    """What the change does, in one or two short sentences."""
    parts = []
    old = [s.key() for s in before.stops]
    new = [s.key() for s in after.stops]
    added = [s for s in after.stops if s.key() not in old]
    removed = [s for s in before.stops if s.key() not in new]
    for s in added:
        parts.append(f"Adds a stop at {s.address} ({_place(cat, s.place)})")
    for s in removed:
        parts.append(f"Removes the stop at {s.address}")
    if not added and not removed and old != new:
        parts.append("Changes the order of the stops")
    if (before.dropoff_place, before.dropoff_address) != (after.dropoff_place, after.dropoff_address):
        where = after.dropoff_address + (f" ({_place(cat, after.dropoff_place)})" if after.dropoff_place else "")
        parts.append(f"Drop-off at {where}")
    if after.hours != before.hours:
        extra = (after.hours or 0) - (before.hours or 0)
        parts.append(f"Adds {_duration(extra)}, to {_hours(after.hours)} in all")
    if (before.pickup_style, before.terminal) != (after.pickup_style, after.terminal):
        parts.append(f"Meeting: {meeting.label(after.pickup_style, after.terminal)}")
    return ". ".join(parts) + "." if parts else "No change."


def _hours(h: Optional[float]) -> str:
    if h is None:
        return ""
    return f"{h:g} hour{'s' if h != 1 else ''}"


def _duration(h: float) -> str:
    whole, half = int(h), (h - int(h)) >= 0.5
    if not whole:
        return "30 minutes"
    return f"{whole}{'½' if half else ''} hour{'s' if h > 1 else ''}"


# ------------------------------------------------------------------ the rider's views
def view(row: dict) -> dict:
    d = row["delta_cents"]
    return {"id": str(row["id"]), "status": row["status"], "summary": row["summary"],
            "old_fare_cents": row["old_fare_cents"], "new_fare_cents": row["new_fare_cents"], "delta_cents": d,
            "courtesy": row["courtesy"], "expires_at": row["expires_at"].isoformat(), "actor": row["actor"],
            "after": row["after"],
            "button": ("Confirm at no charge" if d == 0 else
                       f"Confirm and pay {notifications.money(d)}" if d > 0 else
                       f"Confirm change · {notifications.money(-d)} refund")}


def pending(conn: psycopg.Connection, b: dict, now: datetime) -> Optional[dict]:
    """A change still waiting for the rider: one the owner proposed, or one at Stripe being paid."""
    row = conn.execute(
        """SELECT * FROM ride_changes WHERE booking_id = %s AND revision = %s AND expires_at > %s
             AND (status = 'awaiting_payment' OR (status = 'quoted' AND actor = 'admin'))
           ORDER BY created_at DESC LIMIT 1""", (b["id"], b["revision"], now)).fetchone()
    return view(row) if row else None


def history(conn: psycopg.Connection, booking_id) -> list[dict]:
    """Every change applied, oldest first (trip page and /admin)."""
    return conn.execute("""SELECT summary, old_fare_cents, new_fare_cents, delta_cents, courtesy, actor, applied_at,
                                  refund_status, status, created_at
                           FROM ride_changes WHERE booking_id = %s AND status IN ('applied', 'not_applied')
                           ORDER BY created_at""", (booking_id,)).fetchall()


# ------------------------------------------------------------------ quote
def quote(conn: psycopg.Connection, booking_id, ask: dict, *, actor: str, now: datetime,
          s: Settings | None = None) -> dict:
    """Price a change and keep it for RIDE_CHANGES["quote_minutes"] (an owner's proposal: until an hour before
    pickup, or an hour during the ride). Any earlier quote for the ride is set aside. Nothing changes yet."""
    s = s or get_settings()
    b = bookings.get(conn, booking_id, lock=True)
    why = refusal(b, actor=actor, now=now, s=s)
    if why:
        raise Conflict(refusal_message(why), code=why)
    cat = get_catalog()
    before = ride_of(conn, b)
    after = build(cat, before, ask)
    if after == before:
        raise Invalid("Nothing has changed yet.", code="no_change")
    if rc.route_changed(before, after):
        _check_route(cat, after)
    price = rc.price(cat, RULES, before, after, fare_cents=b["fare_cents"],
                     standard_cents=b["standard_cents"],
                     courtesy_available=_courtesy_available(b, before, after), now=now)
    if price.courtesy:
        added = rc.added_stop(before, after)
        after = replace(after, stops=tuple(replace(x, courtesy=True) if x is added else x for x in after.stops))
    if price.new_cents <= 0:
        raise Conflict("Please call us to make this change.", code="call_us")
    end = rc.new_service_end(cat, before, after, pickup_at=b["pickup_at"], service_end=b["service_end"])
    if not _fits(conn, cat, b, after, end, now, s, actor=actor):
        raise Conflict("That change doesn't fit your chauffeur's day — the next booking comes too soon. Please call "
                       "us and we'll see what we can do.", code="change_unavailable")
    if price.delta_cents < 0:
        room = sum(p["remaining"] for p in money.refundable(conn, b["id"]))
        if -price.delta_cents > room or b["amount_cents"] + price.delta_cents <= 0:
            raise Conflict("Please call us to make this change.", code="call_us")
    _set_aside(conn, b["id"], now)
    hold = (timedelta(minutes=RULES["quote_minutes"]) if actor != "admin" else
            min(timedelta(hours=24), max(timedelta(hours=1), b["pickup_at"] - now - timedelta(hours=1))))
    row = conn.execute(
        """INSERT INTO ride_changes (booking_id, revision, actor, status, before, after, summary, old_fare_cents,
               new_fare_cents, delta_cents, courtesy, pricing, service_end, expires_at, created_at, updated_at)
           VALUES (%s, %s, %s, 'quoted', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
        (b["id"], b["revision"], actor, Jsonb(before.as_json()), Jsonb(after.as_json()),
         describe(cat, before, after), price.old_cents, price.new_cents, price.delta_cents, price.courtesy,
         Jsonb({"rule": price.rule, "standard_cents": price.standard_cents, **price.detail}),
         end, now + hold, now, now)).fetchone()
    if actor == "admin":
        notifications.enqueue(conn, "change_proposed", b, dedupe=f"change_proposed:{row['id']}",
                              change=view(row), summary=row["summary"])
    return view(row)


def _set_aside(conn: psycopg.Connection, booking_id, now: datetime) -> None:
    """A new quote replaces any earlier one; a page at Stripe for an earlier one is closed (paid meanwhile, its
    money comes back: on_paid)."""
    conn.execute("""UPDATE ride_changes SET status = 'superseded', updated_at = %s
                    WHERE booking_id = %s AND status IN ('quoted', 'awaiting_payment')""", (now, booking_id))


# ------------------------------------------------------------------ confirm
def confirm(token: str, change_id, *, expected_delta_cents: Optional[int], now: datetime,
            s: Settings | None = None) -> dict:
    """The rider confirms a quoted change. Returns {status: applied | awaiting_payment, ...}."""
    s = s or get_settings()
    with tx() as conn:
        b = bookings.by_token(conn, token, lock=True)
        try:
            ch = conn.execute("SELECT * FROM ride_changes WHERE id = %s AND booking_id = %s FOR UPDATE",
                              (str(change_id), b["id"])).fetchone()
        except psycopg.errors.InvalidTextRepresentation:
            ch = None
        if not ch:
            raise NotFound("This change isn't available any more.")
        _still_good(conn, b, ch, now, s, expected_delta_cents)
        if ch["delta_cents"] > 0:
            if not (payments_possible(s) if b["is_test"] else payments_live(s)):
                raise Unavailable("Online payment isn't open yet. Please call us to make this change.",
                                  code="unavailable")
            from . import payments
            url = payments.start_change_checkout(conn, b, ch, now=now, s=s)
            return {"status": "awaiting_payment", "checkout_url": url}
        out = apply(conn, b, ch, now)
    if out["refunds"]:
        send_refunds(ch["id"], out["refunds"], now=now)
    return {"status": "applied", "refund_cents": max(0, -ch["delta_cents"]), "summary": ch["summary"]}


def _still_good(conn, b: dict, ch: dict, now: datetime, s: Settings, expected: Optional[int]) -> None:
    if ch["status"] == "applied":
        raise Conflict("This change has already been made.", code="already_applied")
    if ch["status"] not in ("quoted", "awaiting_payment") or ch["expires_at"] <= now:
        raise Conflict("That price has expired. Please look at the change again.", code="change_expired")
    if ch["revision"] != b["revision"]:
        raise Conflict("Your ride has changed since this was priced. Please look at the change again.",
                       code="change_stale")
    if expected is not None and expected != ch["delta_cents"]:
        raise Conflict("The amount has changed. Please look at the change again.", code="change_stale")
    why = refusal(b, actor=ch["actor"], now=now, s=s)
    if why:
        raise Conflict(refusal_message(why), code=why)
    after = _ride(ch["after"])
    if not _fits(conn, get_catalog(), b, after, ch["service_end"], now, s, actor=ch["actor"]):
        raise Conflict("That change no longer fits your chauffeur's day. Please call us.", code="change_unavailable")


def _ride(j: dict) -> rc.Ride:
    return rc.Ride(service=j["service"], origin=j["origin"], dropoff_place=j["dropoff_place"],
                   dropoff_address=j["dropoff_address"], hours=j["hours"], pickup_style=j["pickup_style"],
                   terminal=j["terminal"],
                   stops=tuple(rc.Stop(s["place"], s["address"], bool(s.get("courtesy"))) for s in j["stops"]))


# ------------------------------------------------------------------ apply
def apply(conn: psycopg.Connection, b: dict, ch: dict, now: datetime, *, paid_cents: int = 0) -> dict:
    """Make the change, once. Returns {booking, refunds: [(payment_id, cents)]} — the refunds go to Stripe after
    this commits (send_refunds)."""
    before, after = _ride(ch["before"]), _ride(ch["after"])
    courtesy_used = b["courtesy_used"]
    if ch["courtesy"]:
        courtesy_used = True
    elif courtesy_used and b["status"] == Status.CONFIRMED and not any(s.courtesy for s in after.stops):
        courtesy_used = False                          # its stop removed before it was served: free again
    delta = ch["delta_cents"]
    try:
        with conn.transaction():                       # savepoint: the calendar may refuse the new time
            conn.execute(
                """UPDATE reservations SET during = tstzrange(lower(during), %s, '[)'), end_place = %s
                   WHERE booking_id = %s AND released_at IS NULL""", (ch["service_end"], after.end_place, b["id"]))
    except psycopg.errors.ExclusionViolation:
        raise Conflict("That time has just been taken. Please call us.", code="change_unavailable")
    row = conn.execute(
        """UPDATE bookings SET stops = %s, dropoff_place = %s, dropoff_address = %s, hours = %s, service_end = %s,
               fare_cents = fare_cents + %s, amount_cents = amount_cents + %s, standard_cents = %s, revision = revision + 1,
               courtesy_used = %s, pickup_style = %s, terminal = %s, updated_at = %s
           WHERE id = %s RETURNING *""",
        (Jsonb([{"place": s.place, "address": s.address, "courtesy": s.courtesy} for s in after.stops]),
         after.dropoff_place, after.dropoff_address, after.hours, ch["service_end"], delta, delta,
         ch["pricing"].get("standard_cents"), courtesy_used,
         after.pickup_style, after.terminal, now, b["id"])).fetchone()
    refunds = money.allocate(conn, b["id"], -delta) if delta < 0 else []
    for pid, cents in refunds:
        conn.execute("UPDATE payments SET change_refund_cents = change_refund_cents + %s, updated_at = %s "
                     "WHERE id = %s", (cents, now, pid))
    conn.execute("""UPDATE ride_changes SET status = 'applied', applied_at = %s, updated_at = %s,
                        refund_status = %s WHERE id = %s""",
                 (now, now, "requested" if refunds else None, ch["id"]))
    bookings.log_event(conn, b["id"], ch["actor"], None, None,
                       f"ride changed: {ch['summary']} Fare {notifications.money(ch['old_fare_cents'])} → "
                       f"{notifications.money(ch['new_fare_cents'])}.")
    words = {"summary": ch["summary"], "old_fare_cents": ch["old_fare_cents"], "new_fare_cents": ch["new_fare_cents"],
             "paid_cents": paid_cents, "refund_cents": max(0, -delta), "courtesy": ch["courtesy"]}
    notifications.withdraw(conn, b["id"], "change_proposed")
    notifications.enqueue(conn, "ride_changed", row, dedupe=f"ride_changed:{ch['id']}", **words)
    notifications.enqueue(conn, "owner_ride_changed", row, dedupe=f"owner_ride_changed:{ch['id']}", **words)
    return {"booking": row, "refunds": refunds}


def send_refunds(change_id, refunds: list[tuple], *, now: datetime) -> bool:
    """Send a change's refund to Stripe, part by part, after the change has committed. If Stripe refuses, the ride
    still stands as changed; the trip is flagged for the owner to send the refund by hand."""
    from . import payments
    ok = all([payments.refund(pid, cents, key=f"change-refund:{change_id}:{pid}") for pid, cents in refunds])
    if not ok:
        with tx() as conn:
            conn.execute("UPDATE ride_changes SET refund_status = 'failed', updated_at = %s WHERE id = %s",
                         (now, change_id))
    return ok


# ------------------------------------------------------------------ Stripe's message
def on_paid(conn: psycopg.Connection, pay: dict, session: dict, now: datetime) -> str:
    """Stripe says a change's difference was paid (inside the webhook's transaction). The change applies if it still
    can; otherwise the payment is set to go straight back (refund_unapplied, once this commits)."""
    conn.execute("""UPDATE payments SET status = 'paid', payment_intent_id = %s, paid_at = %s, updated_at = %s
                    WHERE id = %s""", (session.get("payment_intent"), now, now, pay["id"]))
    ch = conn.execute("SELECT * FROM ride_changes WHERE id = %s FOR UPDATE", (pay["change_id"],)).fetchone()
    b = bookings.get(conn, pay["booking_id"], lock=True)
    s = get_settings()
    reason = None
    if ch["status"] != "awaiting_payment":
        reason = "replaced by a newer change" if ch["status"] == "superseded" else f"change was {ch['status']}"
    elif ch["revision"] != b["revision"]:
        reason = "the ride changed meanwhile"
    elif refusal(b, actor="admin", now=now, s=s):
        reason = f"the ride is {b['status']}"
    if reason is None:
        try:
            with conn.transaction():
                if not _fits(conn, get_catalog(), b, _ride(ch["after"]), ch["service_end"], now, s,
                             actor=ch["actor"]):
                    raise Conflict("taken", code="change_unavailable")
                apply(conn, b, ch, now, paid_cents=pay["amount_cents"])
            return "change_applied"
        except Conflict:
            reason = "the time was taken meanwhile"
    conn.execute("UPDATE ride_changes SET status = 'not_applied', updated_at = %s WHERE id = %s", (now, ch["id"]))
    conn.execute("UPDATE payments SET change_refund_cents = amount_cents, updated_at = %s WHERE id = %s",
                 (now, pay["id"]))
    bookings.log_event(conn, b["id"], "stripe", None, None,
                       f"a ride change was paid but not made ({reason}) — refunding it in full")
    return "change_not_applied"


def refund_unapplied(session_id: str, *, now: datetime) -> bool:
    """Give back in full a change paid for once it could no longer be made, and tell the rider."""
    from . import payments
    with tx() as conn:
        pay = conn.execute("SELECT * FROM payments WHERE checkout_session_id = %s", (session_id,)).fetchone()
    if not pay or not pay["change_id"]:
        return False
    ok = payments.refund(pay["id"], pay["amount_cents"], key=f"change-unapplied:{pay['id']}")   # flags if refused
    with tx() as conn:
        b = bookings.get(conn, pay["booking_id"])
        ch = conn.execute("SELECT summary FROM ride_changes WHERE id = %s", (pay["change_id"],)).fetchone()
        notifications.enqueue(conn, "change_not_applied", b, dedupe=f"change_not_applied:{pay['id']}",
                              refund_cents=pay["amount_cents"], refund_failed=not ok, summary=ch["summary"])
    return ok


def expire_quotes(conn: psycopg.Connection, now: datetime) -> int:
    """Tidy quotes nobody confirmed (they already can't be confirmed once past their time)."""
    return conn.execute("""UPDATE ride_changes SET status = 'expired', updated_at = %s
                           WHERE status = 'quoted' AND expires_at <= %s""", (now, now)).rowcount


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
