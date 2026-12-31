"""Owner dashboard: one password, phone-first, every action a POST with CSRF checks.

Designed to be used before driving, never while moving: each trip shows exactly
one big "next step" button.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import psycopg
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

import data

from ..config import LOCAL_TZ, get_settings, launch_gates, payments_live
from ..db import DRIVER_ID, VEHICLE_ID, tx
from ..domain.catalog import get_catalog
from ..domain.preferences import JourneyPreferences
from ..domain.status import LABELS, OPERATIONAL_NEXT, Status, TransitionError
from ..errors import AppError
from ..security import ADMIN_COOKIE, ADMIN_SESSION_SECONDS, make_admin_session, verify_password
from ..domain.cancellation import MAX_TIERS, CancellationPolicy, PolicyError
from ..domain import meeting
from ..services import bookings, email_templates, flags, insights, payments, policy, rewards, ride_changes, test_trip
from ..services.notifications import meeting_line, rate_note, stop_lines, trip_url
from .deps import TEMPLATES, clock, is_admin, require_admin, same_origin, within_limit

router = APIRouter(prefix="/admin", tags=["admin"])
NO_STORE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "same-origin"}


def _back(msg: str = "", error: bool = False) -> RedirectResponse:
    q = f"?{'err' if error else 'msg'}={quote(msg)}" if msg else ""
    return RedirectResponse("/admin" + q, status_code=303, headers=NO_STORE)


def _out_of_date(booking_id) -> RedirectResponse:
    """A button pressed on a page that was out of date — the trip had moved on (the rider cancelled, the hold
    lapsed…): nothing was changed; say where the trip stands now."""
    with tx() as conn:
        b = conn.execute("SELECT ref, status FROM bookings WHERE id = %s", (booking_id,)).fetchone()
        last = conn.execute("""SELECT actor FROM booking_events WHERE booking_id = %s AND to_status = %s
                               ORDER BY id DESC LIMIT 1""", (booking_id, b["status"])).fetchone() if b else None
    if not b:
        return _back("That trip isn't on your page any more.", error=True)
    status = Status(b["status"])
    said = {Status.CANCELLED: "was cancelled by the rider" if last and last["actor"] == "customer"
            else "is already cancelled",
            Status.EXPIRED: "lapsed before it was paid, and its time was released",
            Status.DECLINED: "was already declined"}.get(status, f"is already “{LABELS[status]}”")
    return _back(f"{b['ref']} {said}, so nothing was changed — your page was out of date.", error=True)


# --------------------------------------------------------------------- auth
@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    if is_admin(request):
        return RedirectResponse("/admin", status_code=303)
    return TEMPLATES.TemplateResponse(request, "admin_login.html", {"error": None}, headers=NO_STORE)


@router.post("/login")
def login(request: Request, password: str = Form(...)):
    s = get_settings()
    if not within_limit(request, "admin_login", 5):
        return TEMPLATES.TemplateResponse(request, "admin_login.html", {
            "error": "Too many tries in a minute. Please wait a minute, then try again."},
            status_code=429, headers=NO_STORE)
    if not same_origin(request) or not s.admin_password_hash or not verify_password(password, s.admin_password_hash):
        return TEMPLATES.TemplateResponse(request, "admin_login.html", {"error": "That password didn't work."},
                                          status_code=401, headers=NO_STORE)
    resp = RedirectResponse("/admin", status_code=303, headers=NO_STORE)
    resp.set_cookie(ADMIN_COOKIE, make_admin_session(), max_age=ADMIN_SESSION_SECONDS, httponly=True,
                    secure=s.cookie_secure, samesite="strict", path="/admin")
    return resp


@router.post("/logout", dependencies=[Depends(require_admin)])
def logout():
    resp = RedirectResponse("/admin/login", status_code=303, headers=NO_STORE)
    resp.delete_cookie(ADMIN_COOKIE, path="/admin")
    return resp


# ---------------------------------------------------------------- dashboard
@router.get("", response_class=HTMLResponse, dependencies=[Depends(require_admin)])
def dashboard(request: Request, now: datetime = Depends(clock)):
    s = get_settings()
    with tx() as conn:
        bookings.release_expired_holds(conn, now)
        rows = conn.execute(
            """SELECT b.*, r.expires_at AS hold_until, q.origin AS origin_code FROM bookings b
               LEFT JOIN reservations r ON r.booking_id = b.id AND r.released_at IS NULL
               LEFT JOIN quotes q ON q.id = b.quote_id
               WHERE b.status NOT IN ('completed', 'cancelled', 'declined', 'expired')
                  OR b.review_flag IS NOT NULL
                  OR b.updated_at > %s
               ORDER BY b.pickup_at""", (now - timedelta(days=3),)).fetchall()
        vehicle = conn.execute("SELECT * FROM vehicles WHERE active ORDER BY created_at LIMIT 1").fetchone()
        driver = conn.execute("SELECT * FROM drivers WHERE active ORDER BY created_at LIMIT 1").fetchone()
        trackers = conn.execute("SELECT * FROM trackers ORDER BY kind").fetchall()
        outbox = conn.execute(
            """SELECT o.* FROM outbox o LEFT JOIN bookings b ON b.id = o.booking_id
               WHERE o.status IN ('manual', 'failed') AND NOT COALESCE(b.is_test, false)
               ORDER BY o.created_at DESC LIMIT 30""").fetchall()
        inquiries = conn.execute("SELECT * FROM inquiries WHERE handled_at IS NULL ORDER BY created_at DESC "
                                 "LIMIT 30").fetchall()
        blocks = conn.execute("""SELECT id, lower(during) AS starts, upper(during) AS ends, note FROM reservations
                                 WHERE kind = 'block' AND released_at IS NULL AND upper(during) > %s
                                 ORDER BY lower(during)""", (now,)).fetchall()
        instant_on = flags.enabled(conn, flags.INSTANT_BOOKING, default=True)
        stats = insights.funnel(conn, now)
        terms_in_force, terms_saved = policy.current(conn), policy.owner_saved(conn)
        stars_sw = rewards.switches(conn)
        stars_terms = rewards.current(conn)
        stars_owed = rewards.totals(conn, now) if stars_sw.on else None
        emails_changed = len(email_templates.edited(conn))
        for b in rows:
            b["stars_offer"] = (rewards.owner_offer(conn, b, stars_terms)
                                if stars_sw.on and b["status"] == Status.REQUESTED else None)
            b["changes"] = ride_changes.history(conn, b["id"])
            b["change_form"] = _change_form(conn, b, now)
    for b in rows:
        terms = policy.for_booking(b)
        percent = terms.percent_at(terms.hours_left(b["pickup_at"], now))
        b["policy_refund"] = {"percent": percent, "cents": (b["amount_cents"] * percent + 50) // 100}
        b["next"] = OPERATIONAL_NEXT.get(Status(b["status"]))
        b["rate"] = rate_note(b)
        b["checklist"] = JourneyPreferences(**b["preferences"]).checklist() if b["preferences"] else []
        b["trip_url"] = trip_url(b["id"])
        b["meeting"] = meeting_line(b)
        b["lot"] = meeting.lot(b["origin_code"], b["terminal"]) if b["pickup_style"] == "meet" else ""
        b["stop_list"] = stop_lines(b)
    groups = {
        "attention": [b for b in rows if b["review_flag"]],
        "requests": [b for b in rows if b["status"] == Status.REQUESTED],
        "awaiting": [b for b in rows if b["status"] == Status.PAYMENT_PENDING],
        "upcoming": [b for b in rows if b["status"] in (Status.CONFIRMED, Status.EN_ROUTE, Status.ARRIVED,
                                                         Status.IN_VEHICLE)],
        "recent": [b for b in rows if b["status"] in (Status.COMPLETED, Status.CANCELLED, Status.DECLINED,
                                                       Status.EXPIRED)][-10:],
    }
    return TEMPLATES.TemplateResponse(request, "admin.html", {
        "g": groups, "now": now, "vehicle": vehicle, "driver": driver, "trackers": trackers,
        "outbox": outbox, "inquiries": inquiries, "gates": launch_gates(s), "payments_live": payments_live(s),
        "test_trip": {"enabled": test_trip.enabled(), "ready": test_trip.readiness(s)[0],
                      "reason": test_trip.readiness(s)[1], "amount_cents": data.TEST_TRIP["amount_cents"]},
        "blocks": blocks, "instant_on": instant_on, "stats": stats,
        "terms": terms_in_force, "terms_saved": terms_saved,
        "stars": {"sw": stars_sw, "terms": stars_terms, "owed": stars_owed},
        "emails": {"count": len(email_templates.EMAILS), "changed": emails_changed},
        "settings": s, "msg": request.query_params.get("msg"), "err": request.query_params.get("err"),
        "places": [{"group": g, "places": [{"code": p["code"], "name": p["name"]} for p in data.PLACES
                                           if p["group"] == g]} for g in data.PLACE_GROUPS],
        "styles": meeting.STYLES,
    }, headers=NO_STORE)


def _change_form(conn, b: dict, now: datetime) -> Optional[dict]:
    """What the owner's "Propose a change" form starts from: the ride as it stands (services/ride_changes.py)."""
    if b["is_test"] or ride_changes.refusal(b, actor="admin", now=now):
        return None
    ride = ride_changes.ride_of(conn, b)
    stops = list(ride.stops) + [None] * (ride_changes.RULES["max_stops"] - len(ride.stops))
    hours = []
    if ride.service == "hourly" and ride.hours is not None:
        h, top = ride.hours, get_catalog().params["hourly_max_hours"]
        while h <= top + 1e-9:
            hours.append(round(h, 1))
            h += ride_changes.RULES["extend_step_minutes"] / 60
    return {"ride": ride, "stops": stops, "hours": hours, "terminals": meeting.terminals(ride.origin),
            "places": ride_changes.place_choices(get_catalog(), ride)}


# ------------------------------------------------------------------ actions
@router.post("/bookings/{booking_id}/approve", dependencies=[Depends(require_admin)])
def approve(booking_id: uuid.UUID, amount: Optional[str] = Form(None), reason: Optional[str] = Form(None),
            use_stars: Optional[str] = Form(None), now: datetime = Depends(clock)):
    s = get_settings()
    if not payments_live(s):
        return _back("Online payment isn't live yet — finish the launch gates first.", error=True)
    try:
        cents = round(float(amount) * 100) if amount and amount.strip() else None
        with tx() as conn:
            b = bookings.approve(conn, booking_id, now=now, settings=s, amount_cents=cents, adjust_reason=reason,
                                 use_stars=use_stars == "on")
    except TransitionError:
        return _out_of_date(booking_id)
    except (AppError, ValueError) as e:
        return _back(getattr(e, "message", str(e)), error=True)
    return _back(f"{b['ref']} approved — payment link emailed.")


@router.post("/bookings/{booking_id}/decline", dependencies=[Depends(require_admin)])
def decline(booking_id: uuid.UUID, reason: Optional[str] = Form(None), now: datetime = Depends(clock)):
    try:
        with tx() as conn:
            b = bookings.decline(conn, booking_id, reason=(reason or "").strip() or None, now=now)
    except TransitionError:
        return _out_of_date(booking_id)
    except AppError as e:
        return _back(e.message, error=True)
    return _back(f"{b['ref']} declined — rider notified.")


@router.post("/bookings/{booking_id}/advance", dependencies=[Depends(require_admin)])
def advance(booking_id: uuid.UUID, target: str = Form(...), now: datetime = Depends(clock)):
    try:
        with tx() as conn:
            b = bookings.advance(conn, booking_id, Status(target), now=now,
                                 retention_hours=get_settings().tracking_retention_hours)
    except TransitionError:
        return _out_of_date(booking_id)
    except (AppError, ValueError) as e:
        return _back(getattr(e, "message", str(e)), error=True)
    return _back(f"{b['ref']}: {b['status'].replace('_', ' ')}.")


@router.post("/bookings/{booking_id}/cancel", dependencies=[Depends(require_admin)])
def cancel(booking_id: uuid.UUID, reason: Optional[str] = Form(None), refund: str = Form("full"),
           now: datetime = Depends(clock)):
    """The owner cancels: refund in full (default), by the terms the trip was booked with, or not at all."""
    try:
        with tx() as conn:
            b, outcome = bookings.cancel(conn, booking_id, actor="admin", reason=(reason or "").strip() or None,
                                         now=now, refund=refund)
    except TransitionError:
        return _out_of_date(booking_id)
    except AppError as e:
        return _back(e.message, error=True)
    note = ""
    ok = payments.settle_cancellation(outcome, now=now)      # the refund, then the rider's email saying so
    if outcome["refund_due"]:
        amount = f"${outcome['refund_cents'] / 100:,.2f}"
        note = f" {amount} refund sent to Stripe." if ok else f" The {amount} refund FAILED — see the flag."
    return _back(f"{b['ref']} cancelled.{note}")


@router.post("/bookings/{booking_id}/propose-change", dependencies=[Depends(require_admin)])
async def propose_change(booking_id: uuid.UUID, request: Request, now: datetime = Depends(clock)):
    """The owner arranges a change the rider asked for (by phone, or once changes online have closed): it is priced
    like the rider's own and emailed to them to confirm on their trip page, where they pay or get back the
    difference. Nothing changes until they confirm."""
    form = await request.form()
    field = lambda name: (form.get(name) or "").strip()
    stops = [{"place": field(f"stop_place_{i}"), "address": field(f"stop_address_{i}")}
             for i in range(1, ride_changes.RULES["max_stops"] + 1) if field(f"stop_place_{i}") or field(f"stop_address_{i}")]
    ask = {"stops": stops, "dropoff": {"address": field("dropoff_address")}}
    if "dropoff_place" in form:
        ask["dropoff"]["place"] = field("dropoff_place") or None
    if field("hours"):
        try:
            ask["hours"] = float(field("hours"))
        except ValueError:
            return _back("Choose the hours from the list.", error=True)
    if "pickup_style" in form:
        ask["pickup_style"], ask["terminal"] = field("pickup_style") or None, field("terminal") or None
    try:
        with tx() as conn:
            view = ride_changes.quote(conn, booking_id, ask, actor="admin", now=now)
            ref = bookings.get(conn, booking_id)["ref"]
    except AppError as e:
        return _back(e.message, error=True)
    payments.close_checkouts(booking_id)
    d = view["delta_cents"]
    money = (f"${d / 100:,.2f} more" if d > 0 else f"a ${-d / 100:,.2f} refund" if d < 0 else "no charge")
    return _back(f"{ref}: change sent to the rider to confirm ({money}). {view['summary']}")


@router.post("/bookings/{booking_id}/clear-flag", dependencies=[Depends(require_admin)])
def clear_flag(booking_id: uuid.UUID, now: datetime = Depends(clock)):
    with tx() as conn:
        found = conn.execute("UPDATE bookings SET review_flag = NULL, updated_at = %s WHERE id = %s RETURNING id",
                             (now, booking_id)).fetchone()
        if not found:
            return _back("That trip isn't on your page any more.", error=True)
        bookings.log_event(conn, booking_id, "admin", None, None, "review flag cleared")
    return _back("Flag cleared.")


@router.post("/fleet", dependencies=[Depends(require_admin)])
def update_fleet(plate: str = Form(""), color: str = Form(""), photo_url: str = Form("")):
    photo = photo_url.strip()
    if photo and not photo.startswith("https://"):
        return _back("Photo URL must start with https://", error=True)
    with tx() as conn:
        conn.execute("UPDATE vehicles SET plate = %s, color = %s WHERE active",
                     (plate.strip().upper()[:12] or None, color.strip()[:30] or None))
        conn.execute("UPDATE drivers SET photo_url = %s WHERE active", (photo or None,))
    return _back("Vehicle and chauffeur details saved.")


@router.post("/outbox/{message_id}/sent", dependencies=[Depends(require_admin)])
def outbox_sent(message_id: int):
    with tx() as conn:
        conn.execute("UPDATE outbox SET status = 'sent', sent_at = now(), last_error = 'sent by hand' "
                     "WHERE id = %s", (message_id,))
    return _back("Marked as sent.")


@router.post("/inquiries/{inquiry_id}/handled", dependencies=[Depends(require_admin)])
def inquiry_handled(inquiry_id: uuid.UUID, now: datetime = Depends(clock)):
    with tx() as conn:
        conn.execute("UPDATE inquiries SET handled_at = %s WHERE id = %s", (now, inquiry_id))
    return _back("Inquiry marked handled.")


@router.post("/instant", dependencies=[Depends(require_admin)])
def toggle_instant(enabled: str = Form(...)):
    on = enabled == "on"
    with tx() as conn:
        flags.set_flag(conn, flags.INSTANT_BOOKING, on)
    return _back("Instant booking is on." if on else "Instant booking paused — new reservations come to you for approval.")


# --------------------------------------------------------- cancellation policy
POLICY_EXAMPLE_DAYS = 10        # the preview shows the deadlines for a pickup this far ahead


def _policy_page(request: Request, now: datetime, *, rows=None, preview: Optional[CancellationPolicy] = None,
                 msg: Optional[str] = None, err: Optional[str] = None, status_code: int = 200):
    with tx() as conn:
        in_force, saved = policy.current(conn), policy.owner_saved(conn)
        hist = policy.history(conn)
    if rows is None:
        rows = [(t.hours, t.percent) for t in in_force.tiers]
    rows = list(rows) + [("", "")] * (MAX_TIERS - len(rows))
    example_pickup = (now + timedelta(days=POLICY_EXAMPLE_DAYS)).astimezone(LOCAL_TZ).replace(
        hour=15, minute=0, second=0, microsecond=0)
    shown = preview or in_force
    example = [{"until": w.until, "percent": w.percent} for w in shown.windows(example_pickup)]
    return TEMPLATES.TemplateResponse(request, "admin_policy.html", {
        "in_force": in_force, "saved": saved, "history": hist, "rows": rows, "preview": preview,
        "example_pickup": example_pickup, "example": example, "max_tiers": MAX_TIERS,
        "msg": msg or request.query_params.get("msg"), "err": err or request.query_params.get("err"),
    }, status_code=status_code, headers=NO_STORE)


def _policy_rows(form) -> list[tuple]:
    """The editor's rows as (hours, percent) pairs; blank rows are skipped."""
    rows = []
    for i in range(MAX_TIERS):
        h, pct = (form.get(f"hours_{i}") or "").strip(), (form.get(f"percent_{i}") or "").strip().rstrip("%")
        if not h and not pct:
            continue
        if not h or not pct:
            raise PolicyError("Fill in both the hours and the refund on each row you use, or clear the row.")
        try:
            rows.append((int(h), int(pct)))
        except ValueError:
            raise PolicyError("Use whole numbers: hours like 24 or 48, and refunds like 100 or 50.")
    return rows


@router.get("/policy", response_class=HTMLResponse, dependencies=[Depends(require_admin)])
def policy_editor(request: Request, now: datetime = Depends(clock)):
    return _policy_page(request, now)


@router.post("/policy", response_class=HTMLResponse, dependencies=[Depends(require_admin)])
async def policy_save(request: Request, now: datetime = Depends(clock)):
    form = await request.form()
    raw = [((form.get(f"hours_{i}") or "").strip(), (form.get(f"percent_{i}") or "").strip())
           for i in range(MAX_TIERS)]
    try:
        tiers = _policy_rows(form)
        draft = CancellationPolicy.build("preview", tiers)
    except PolicyError as e:
        return _policy_page(request, now, rows=raw, err=str(e), status_code=422)
    if form.get("action") != "save":
        return _policy_page(request, now, rows=[(t.hours, t.percent) for t in draft.tiers], preview=draft)
    with tx() as conn:
        saved, changed = policy.save(conn, tiers, now=now)
    policy.forget()
    msg = (f"Saved. Reservations made from now on get these terms (version {saved.version}). "
           "Existing reservations keep theirs." if changed else "No change: these terms are already in force.")
    return RedirectResponse("/admin/policy?msg=" + quote(msg), status_code=303, headers=NO_STORE)


@router.post("/blocks", dependencies=[Depends(require_admin)])
def add_block(starts: str = Form(...), ends: str = Form(...), note: str = Form("")):
    try:
        start = datetime.strptime(starts, "%Y-%m-%dT%H:%M").replace(tzinfo=LOCAL_TZ)
        end = datetime.strptime(ends, "%Y-%m-%dT%H:%M").replace(tzinfo=LOCAL_TZ)
    except ValueError:
        return _back("Use the date and time pickers for the block.", error=True)
    if end <= start:
        return _back("The block must end after it starts.", error=True)
    try:
        with tx() as conn:
            conn.execute("""INSERT INTO reservations (vehicle_id, driver_id, during, kind, note)
                            VALUES (%s, %s, tstzrange(%s, %s, '[)'), 'block', %s)""",
                         (VEHICLE_ID, DRIVER_ID, start, end, note.strip()[:120] or None))
    except psycopg.errors.ExclusionViolation:
        return _back("That time overlaps a reservation — move or cancel the trip first.", error=True)
    return _back("Time blocked. Clients won't be offered it.")


@router.post("/blocks/{block_id}/remove", dependencies=[Depends(require_admin)])
def remove_block(block_id: uuid.UUID, now: datetime = Depends(clock)):
    with tx() as conn:
        conn.execute("""UPDATE reservations SET released_at = %s, release_reason = 'unblocked'
                        WHERE id = %s AND kind = 'block'""", (now, block_id))
    return _back("Block removed.")


@router.post("/test-trip", dependencies=[Depends(require_admin)])
def start_test_trip(now: datetime = Depends(clock)):
    """The owner's $1 test trip: book it on the hidden test calendar and go straight to Stripe Checkout."""
    s = get_settings()
    try:
        with tx() as conn:
            _, token = test_trip.start(conn, now=now, settings=s, cat=get_catalog())
        url = payments.start_checkout(token, now=now, s=s)
    except AppError as e:
        return _back(e.message, error=True)
    return RedirectResponse(url, status_code=303)


@router.get("/exports/google-ads-conversions.csv", dependencies=[Depends(require_admin)])
def google_ads_conversions(now: datetime = Depends(clock)):
    """Paid reservations that came from a Google Ads click, in Google's offline-conversion
    upload format (Google Ads > Goals > Conversions > Uploads). Conversion name must match
    the offline conversion action created in Google Ads."""
    with tx() as conn:
        rows = conn.execute(
            """SELECT b.attribution->>'gclid' AS gclid, p.paid_at, p.amount_cents - p.refunded_cents AS cents
               FROM bookings b JOIN payments p ON p.booking_id = b.id
               WHERE p.status IN ('paid', 'partially_refunded') AND b.attribution ? 'gclid' AND NOT b.is_test
                 AND p.paid_at > %s ORDER BY p.paid_at""", (now - timedelta(days=89),)).fetchall()
    lines = ["Parameters:TimeZone=America/New_York",
             "Google Click ID,Conversion Name,Conversion Time,Conversion Value,Conversion Currency"]
    for r in rows:
        when = r["paid_at"].astimezone(LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S")
        lines.append(f"{r['gclid']},Paid reservation,{when},{r['cents'] / 100:.2f},USD")
    return Response("\n".join(lines) + "\n", media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="google-ads-conversions.csv"',
                             **NO_STORE})
