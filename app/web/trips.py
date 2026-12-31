"""Rider-facing trip pages. The opaque token in the URL is the only credential;
pages are never indexed, cached or leaked through the Referer header."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

import data
from ..config import LOCAL_TZ, get_settings, payments_live
from ..db import tx
from ..domain import meeting
from ..domain.catalog import get_catalog
from ..domain.preferences import JourneyPreferences
from ..domain.status import ACTIVE_TRIP, Status, label_for
from ..errors import AppError, NotFound, Unavailable
from ..services import bookings, money, payments, policy, rewards, ride_changes, tracking
from ..services.notifications import meeting_line, rate_note, refund_share, stop_lines, trip_url
from .deps import TEMPLATES, clock, rate_limit, within_limit

router = APIRouter(tags=["trips"])

PRIVATE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
    "Referrer-Policy": "strict-origin",     # map tiles get our origin, never the token in the path
}
SHOW_CHAUFFEUR = {Status.CONFIRMED} | ACTIVE_TRIP | {Status.COMPLETED}
METHOD_LABELS = {"card": "Card", "apple_pay": "Apple Pay", "google_pay": "Google Pay", "link": "Link",
                 "affirm": "Affirm", "klarna": "Klarna", "afterpay_clearpay": "Afterpay", "paypal": "PayPal",
                 "cashapp": "Cash App Pay", "amazon_pay": "Amazon Pay"}
TIMELINE = [Status.REQUESTED, Status.PAYMENT_PENDING, Status.CONFIRMED, Status.EN_ROUTE, Status.ARRIVED,
            Status.IN_VEHICLE, Status.COMPLETED]


EMAILED_NOTE_FOR = timedelta(hours=24)


def _emailed_to(conn, b: dict, confirmed_at: Optional[datetime], now: datetime) -> Optional[str]:
    """Where the confirmation went, for the note on a newly confirmed trip's page: the first letter and the domain,
    since anyone with the trip link can read the page. None a day later, and None if the email service refused the
    email, so the page never says one was sent that wasn't."""
    if not confirmed_at or now - confirmed_at > EMAILED_NOTE_FOR:
        return None
    mail = conn.execute("""SELECT to_email FROM outbox WHERE booking_id = %s AND kind = 'confirmed'
                           AND status NOT IN ('failed', 'manual', 'withdrawn')""", (b["id"],)).fetchone()
    if not mail:
        return None
    name, _, domain = mail["to_email"].partition("@")
    return f"{name[:1]}•••@{domain}"


def _view(conn, b: dict, now: datetime) -> dict:
    s = get_settings()
    status = Status(b["status"])
    events = conn.execute(
        """SELECT to_status, min(at) AS at FROM booking_events
           WHERE booking_id = %s AND to_status IS NOT NULL GROUP BY to_status""", (b["id"],)).fetchall()
    reached = {e["to_status"]: e["at"] for e in events}
    hold = conn.execute("SELECT expires_at FROM reservations WHERE booking_id = %s AND released_at IS NULL "
                        "AND kind = 'hold'", (b["id"],)).fetchone()
    chauffeur = None
    if status in SHOW_CHAUFFEUR and b["vehicle_id"]:
        v = conn.execute("SELECT display_name, color, plate FROM vehicles WHERE id = %s", (b["vehicle_id"],)).fetchone()
        d = conn.execute("SELECT display_name, photo_url FROM drivers WHERE id = %s", (b["driver_id"],)).fetchone()
        chauffeur = {"name": d["display_name"], "photo_url": d["photo_url"], "vehicle": v["display_name"],
                     "color": v["color"], "plate": v["plate"]}
    prefs = JourneyPreferences(**b["preferences"]) if b["preferences"] else JourneyPreferences()
    ended_by = conn.execute("""SELECT actor FROM booking_events WHERE booking_id = %s
                               AND to_status IN ('cancelled', 'declined') ORDER BY id DESC LIMIT 1""",
                            (b["id"],)).fetchone()
    paid = status in SHOW_CHAUFFEUR
    return {
        "ref": b["ref"], "status": status.value, "status_label": label_for(status, instant=b["instant"]),
        "instant": b["instant"],
        "emailed_to": _emailed_to(conn, b, reached.get(status.value), now) if status == Status.CONFIRMED else None,
        # why we cancelled or couldn't take the trip, as the owner wrote it (a rider's own reason isn't repeated)
        "our_reason": b["cancel_reason"] if ended_by and ended_by["actor"] == "admin" else None,
        "pickup_at": b["pickup_at"].isoformat(), "pickup_address": b["pickup_address"],
        "dropoff_address": b["dropoff_address"], "stops": stop_lines(b), "meeting": meeting_line(b),
        "service": b["service"], "hours": float(b["hours"]) if b["hours"] is not None else None,
        "passengers": b["passengers"], "large_bags": b["large_bags"],
        "carry_ons": b["carry_ons"], "rate": rate_note(b),
        "flight_number": b["flight_number"], "amount_cents": b["amount_cents"],
        "fare_cents": b["fare_cents"], "stars_cents": b["stars_cents"], "stars_spent": b["stars_spent"],
        "referral_cents": b["referral_cents"],
        "price_adjust_reason": b["price_adjust_reason"],
        # a reservation that went straight to payment was never a request
        "timeline": [{"status": t.value, "label": label_for(t, instant=b["instant"]),
                      "at": reached[t.value].isoformat() if t.value in reached else None} for t in TIMELINE
                     if not (t == Status.REQUESTED and b["instant"])],
        "chauffeur": chauffeur,
        "cabin": prefs.checklist(),
        "payable": status == Status.PAYMENT_PENDING and payments_live(s),
        "hold_until": hold["expires_at"].isoformat() if hold else None,
        "can_cancel": status in (Status.REQUESTED, Status.PAYMENT_PENDING, Status.CONFIRMED),
        "cancellation": _cancellation(conn, b, status, now),
        "can_share": s.tracking_enabled and status in ({Status.CONFIRMED} | ACTIVE_TRIP),
        "share_active": bool(b["share_expires_at"] and b["share_expires_at"] > now),
        "tracking": s.tracking_enabled and status in ACTIVE_TRIP,
        "changes": _changes(conn, b, status, now),
    }


def _changes(conn, b: dict, status: Status, now: datetime) -> Optional[dict]:
    """The trip page's change card (services/ride_changes.py): the ride as it stands, what can be changed, a change
    waiting for the rider, and the changes made."""
    s = get_settings()
    if b["is_test"] or not s.ride_changes_enabled or status not in ({Status.CONFIRMED} | ACTIVE_TRIP):
        return None
    pending = ride_changes.pending(conn, b, now)
    made = [{"summary": h["summary"], "old_fare_cents": h["old_fare_cents"], "new_fare_cents": h["new_fare_cents"],
             "at": (h["applied_at"] or h["created_at"]).isoformat()}
            for h in ride_changes.history(conn, b["id"]) if h["status"] == "applied"]
    why = ride_changes.refusal(b, actor="customer", now=now, s=s)
    if why == "ended" and not pending:
        return {"open": False, "closed": None, "pending": None, "made": made} if made else None
    ride = ride_changes.ride_of(conn, b)
    cat = get_catalog()
    step, top = ride_changes.RULES["extend_step_minutes"] / 60, cat.params["hourly_max_hours"]
    hours = []
    if ride.service == "hourly" and ride.hours is not None:
        h = ride.hours
        while h <= top + 1e-9:
            hours.append(round(h, 1))
            h += step
    return {
        "open": why is None, "closed": ride_changes.refusal_message(why) if why == "too_late" else None,
        "pending": pending, "made": made, "ride": ride.as_json(),
        "places": ride_changes.place_choices(cat, ride),
        "terminals": meeting.terminals(ride.origin), "styles": meeting.STYLES,
        "max_stops": ride_changes.RULES["max_stops"], "hours": hours,
        "notice": ride_changes.notice_words(), "quote_minutes": ride_changes.RULES["quote_minutes"],
    }


def _cancellation(conn, b: dict, status: Status, now: datetime) -> dict:
    """What cancelling would refund now, and the deadlines still ahead, under the terms this trip was sold with."""
    terms = policy.for_booking(b)
    paid = money.totals(conn, b["id"])          # every payment for the fare, less what ride changes gave back
    paid = paid if paid and paid["paid_cents"] > 0 and (paid["paid_cents"] > paid["refunded_cents"]) else None
    fare = paid["paid_cents"] if paid else b["amount_cents"]
    percent = terms.percent_at(terms.hours_left(b["pickup_at"], now))
    refund_now = max(0, (fare * percent + 50) // 100 - paid["refunded_cents"]) if paid else 0
    spent = b["stars_spent"] or 0          # Stars follow the money: back in the share refunded (all, if unpaid)
    stars_back = (rewards.StarsTerms.share(spent, (fare * percent + 50) // 100, fare) if paid else spent)
    return {
        "paid": bool(paid) and status == Status.CONFIRMED,
        "summary": terms.summary(),
        "percent_now": percent,
        "share": refund_share(percent, b),
        "refund_now_cents": refund_now,
        "stars_back_now": stars_back,
        "windows": [{"until": w.until.isoformat() if w.until else None,
                     "until_label": w.until.astimezone(LOCAL_TZ).strftime("%a, %b %-d, %-I:%M %p ET") if w.until else None,
                     "percent": w.percent, "cents": (fare * w.percent + 50) // 100}
                    for w in terms.windows(b["pickup_at"], now)],
    }


def _stars(conn, b: dict, request: Request, now: datetime) -> Optional[dict]:
    """The trip page's Celeste Stars card. This trip's own Stars are shown to anyone with the trip link; the
    balance only to a device that has proved it owns the booking email (web/stars.py)."""
    from .stars import verified_customer

    if b["is_test"]:
        return None
    sw = rewards.switches(conn)
    if not sw.on:
        return None
    terms = rewards.current(conn)
    status = Status(b["status"])
    earned = conn.execute("""SELECT COALESCE(sum(stars), 0) AS n FROM stars_ledger WHERE booking_id = %s
                             AND customer_id = %s AND kind IN ('earned', 'welcome')""",
                          (b["id"], b["customer_id"])).fetchone()["n"]
    view = {"name": terms.name, "used_label": terms.label(b["stars_spent"]) if b["stars_spent"] else None,
            "earned_label": terms.label(earned) if earned else None, "estimate_label": None,
            "verified": False, "summary": terms.summary()}
    if status in SHOW_CHAUFFEUR and status != Status.COMPLETED:
        tier = terms.tier_for(rewards.paid_in_window(conn, b["customer_id"], terms, now, excluding=b["id"]))
        est = terms.earned(b["amount_cents"], tier)
        view["estimate_label"] = terms.label(est) if est else None
    cid = verified_customer(conn, request)
    if cid and str(cid) == str(rewards.resolve(conn, b["customer_id"])):
        st = rewards.standing(conn, cid, now, terms)
        view.update(verified=True, balance_label=st["balance_label"], tier=st["tier"], tier_rate=st["tier_rate"],
                    next=st["next"])
    return view


def _private(resp: Response) -> Response:
    resp.headers.update(PRIVATE_HEADERS)
    return resp


def _private_json(payload: dict) -> Response:
    return _private(JSONResponse(payload))


# --------------------------------------------------------------------- pages
@router.get("/trip/{token}", response_class=HTMLResponse)
def trip_page(request: Request, token: str, now: datetime = Depends(clock)):
    with tx() as conn:
        try:
            b = bookings.by_token(conn, token)
        except AppError:
            return _invalid_link(request)
        view = _view(conn, b, now)
        stars = _stars(conn, b, request, now)
    s = get_settings()
    return _private(TEMPLATES.TemplateResponse(request, "trip.html", {
        "trip": view, "stars": stars, "token": token, "tiles": s.map_tile_url, "attribution": s.map_attribution,
        "stale_after": s.stale_after_seconds, "notice": request.query_params.get("checkout"),
        "change_notice": request.query_params.get("change"),
        "methods": [METHOD_LABELS.get(m, m.replace("_", " ").title()) for m in s.payment_methods_display],
        "pay_error": request.query_params.get("pay_error")}))


@router.get("/trip/{token}/pay")
def pay(request: Request, token: str, now: datetime = Depends(clock)):
    if not within_limit(request, "pay", 10):
        return _private(RedirectResponse(f"/trip/{token}?pay_error=too_many", status_code=303))
    try:
        url = payments.start_checkout(token, now=now)
    except AppError as e:
        return _private(RedirectResponse(f"/trip/{token}?pay_error={e.code}", status_code=303))
    return _private(RedirectResponse(url, status_code=303))


def _invalid_link(request: Request):
    return _private(TEMPLATES.TemplateResponse(request, "error.html", {"message": "This Trip Link Isn't Valid."},
                                               status_code=404))


@router.get("/trip/{token}/calendar.ics")
def calendar(request: Request, token: str):
    with tx() as conn:
        try:
            b = bookings.by_token(conn, token)
        except AppError:                  # a link altered by hand: the same page as an altered trip link
            return _invalid_link(request)

    def esc(v: str) -> str:
        return v.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    fmt = "%Y%m%dT%H%M%SZ"
    start = b["pickup_at"].astimezone(timezone.utc)
    body = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:-//{data.BRAND['short']}//Trip//EN", "BEGIN:VEVENT",
        f"UID:{b['ref']}@{data.BRAND['domain']}", f"DTSTAMP:{b['created_at'].strftime(fmt)}",
        f"DTSTART:{start.strftime(fmt)}", f"DTEND:{(start + timedelta(minutes=30)).strftime(fmt)}",
        f"SUMMARY:{esc(data.BRAND['short'] + ' pickup — ' + b['ref'])}",
        f"LOCATION:{esc(b['pickup_address'])}",
        f"DESCRIPTION:{esc('Your private trip page: ' + trip_url(b['id']))}",
        "BEGIN:VALARM", "TRIGGER:-PT60M", "ACTION:DISPLAY", "DESCRIPTION:Pickup in one hour", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR", ""])
    return _private(Response(body, media_type="text/calendar",
                             headers={"Content-Disposition": f'attachment; filename="{b["ref"]}.ics"'}))


@router.get("/s/{share_token}", response_class=HTMLResponse)
def share_page(request: Request, share_token: str, now: datetime = Depends(clock)):
    """The page behind a shared link. It is drawn with the trip's stage already on it; an ended link says so at
    once (404) and shows no map, and with tracking switched off the stage is shown without one."""
    s = get_settings()
    with tx() as conn:
        try:
            view = tracking.share_view(conn, share_token, now, s.stale_after_seconds, tracking=s.tracking_enabled)
        except NotFound:
            view = None
    return _private(TEMPLATES.TemplateResponse(request, "share.html", {
        "share_token": share_token, "tiles": s.map_tile_url, "attribution": s.map_attribution, "view": view,
        "live": bool(view and s.tracking_enabled), "location_off": tracking.LOCATION_OFF},
        status_code=200 if view else 404))


# ----------------------------------------------------------------------- API
class CancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Optional[str] = Field(default=None, max_length=300)
    expected_refund_cents: Optional[int] = Field(default=None, ge=0, description="the refund the rider was shown")


class ShareIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hours: int = Field(default=4, ge=1, le=tracking.SHARE_MAX_HOURS)


class StopIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    place: str = Field(max_length=20)
    address: str = Field(max_length=300)


class DropoffIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    place: Optional[str] = Field(default=None, max_length=20)
    address: str = Field(max_length=300)


class ChangeIn(BaseModel):
    """The ride as the rider wants it (services/ride_changes.build); anything left out stays as it is."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    stops: Optional[list[StopIn]] = Field(default=None, max_length=10)
    dropoff: Optional[DropoffIn] = None
    hours: Optional[float] = Field(default=None, ge=0, le=24)
    pickup_style: Optional[Literal["meet", "curbside"]] = None
    terminal: Optional[str] = Field(default=None, max_length=40)


class ConfirmChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_delta_cents: Optional[int] = Field(default=None, description="the difference the rider was shown")


@router.get("/api/trips/{token}")
def trip_json(token: str, now: datetime = Depends(clock)):
    with tx() as conn:
        return _private_json(_view(conn, bookings.by_token(conn, token), now))


@router.get("/api/trips/{token}/position", dependencies=[rate_limit("position", 40)])
def trip_position(token: str, now: datetime = Depends(clock)):
    s = get_settings()
    if not s.tracking_enabled:
        raise Unavailable("Live tracking is not switched on.")
    with tx() as conn:
        b = bookings.by_token(conn, token)
        return _private_json(tracking.position_view(conn, b, now, s.stale_after_seconds))


@router.post("/api/trips/{token}/cancel", dependencies=[rate_limit("cancel", 5)])
def cancel_trip(token: str, body: CancelIn, now: datetime = Depends(clock)):
    with tx() as conn:
        b = bookings.by_token(conn, token)
        row, outcome = bookings.cancel(conn, b["id"], actor="customer", reason=body.reason, now=now,
                                       expected_refund_cents=body.expected_refund_cents)
    refunded = payments.settle_cancellation(outcome, now=now) and outcome["refund_due"]
    return _private_json({"status": row["status"], "refund_cents": outcome["refund_cents"] if refunded else 0,
                          "refund_failed": outcome["refund_due"] and not refunded,
                          "was_paid": outcome["percent"] is not None})


@router.post("/api/trips/{token}/changes/quote", dependencies=[rate_limit("change", 30)])
def quote_change(token: str, body: ChangeIn, now: datetime = Depends(clock)):
    """Price a change to the ride; nothing changes until it is confirmed."""
    ask = body.model_dump(exclude_unset=True)
    with tx() as conn:
        b = bookings.by_token(conn, token)
        view = ride_changes.quote(conn, b["id"], ask, actor="customer", now=now)
    payments.close_checkouts(b["id"])         # a page still open for a change this one replaces can't be paid now
    return _private_json(view)


@router.post("/api/trips/{token}/changes/{change_id}/confirm", dependencies=[rate_limit("change_confirm", 10)])
def confirm_change(token: str, change_id: str, body: ConfirmChangeIn, now: datetime = Depends(clock)):
    """Make a quoted change: at once at no charge or with a refund; through Stripe when it costs more."""
    return _private_json(ride_changes.confirm(token, change_id, expected_delta_cents=body.expected_delta_cents,
                                              now=now))


@router.post("/api/trips/{token}/share", dependencies=[rate_limit("share", 10)])
def share_trip(token: str, body: ShareIn, now: datetime = Depends(clock)):
    if not get_settings().tracking_enabled:
        raise Unavailable("Live tracking is not switched on.")
    with tx() as conn:
        b = bookings.by_token(conn, token, lock=True)
        share, expires = tracking.create_share(conn, b, now, body.hours)
    return _private_json({"share_url": f"{get_settings().public_base_url}/s/{share}",
                          "expires_at": expires.isoformat()})


@router.delete("/api/trips/{token}/share")
def unshare_trip(token: str, now: datetime = Depends(clock)):
    with tx() as conn:
        tracking.revoke_share(conn, bookings.by_token(conn, token, lock=True), now)
    return _private_json({"ok": True})


@router.get("/api/share/{share_token}/position", dependencies=[rate_limit("position", 40)])
def shared_position(share_token: str, now: datetime = Depends(clock)):
    s = get_settings()
    with tx() as conn:
        return _private_json(tracking.share_view(conn, share_token, now, s.stale_after_seconds,
                                                 tracking=s.tracking_enabled))
