"""Transactional email via a transactional outbox.

Messages are written to `outbox` inside the same database transaction as the
state change that caused them, keyed by a dedupe key — so a retried webhook or
a double-clicked button can never send a second receipt. A background loop
delivers pending rows through Postmark. With no Postmark token configured,
rows wait in the admin panel to be sent by hand ("manual" mode), so nothing is
silently lost before email is set up.

The wording of every email is the owner's (services/email_templates, /admin → Emails): this module works out the
facts each one needs — the placeholders — and writes it in the wording in force, as plain text and in the
designed version.

Staging can never email real riders: outside production only addresses in
EMAIL_ALLOWLIST receive mail; everything else is marked "suppressed".
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import psycopg

import data
from ..config import LOCAL_TZ, Settings, get_settings
from ..domain import meeting
from ..domain.cancellation import CancellationPolicy
from ..domain.catalog import get_catalog
from ..domain.pricing import small_party_note
from ..domain.rewards import dollars
from ..security import make_stars_token, trip_token
from . import email_html
from . import email_templates as templates
from . import policy as policies

log = logging.getLogger("celeste.email")
POSTMARK_URL = "https://api.postmarkapp.com/email"
OWNER_KINDS = frozenset(e.kind for e in templates.EMAILS.values() if e.to == "owner")


# ----------------------------------------------------------------- helpers
def money(cents: int | None) -> str:
    return "—" if cents is None else f"${cents / 100:,.2f}"


def local_time(at: datetime) -> str:
    return at.astimezone(LOCAL_TZ).strftime("%a %b %-d, %Y at %-I:%M %p ET")


def trip_url(booking_id) -> str:
    return f"{get_settings().public_base_url}/trip/{trip_token(booking_id)}"


def signature() -> str:
    b = data.BRAND
    return f"— The {b['name']} team\n{b['phone_display']} · {b['email']}"


def my_stars_url(customer_id, email: str) -> str:
    """The rider's own "My Stars" page, from a link that proves they own the email (it works for a while)."""
    token = make_stars_token("link", customer_id, email, data.STARS["link_days"] * 86400)
    return f"{get_settings().public_base_url}/stars/me?t={token}"


def party(b: dict) -> str:
    """Riders and luggage as one line, leaving out what is not there: "2 · 2 large bags · 1 carry-on"."""
    parts = [str(b["passengers"])]
    for n, word in ((b.get("large_bags") or 0, "large bag"), (b.get("carry_ons") or 0, "carry-on")):
        if n:
            parts.append(f"{n} {word}{'' if n == 1 else 's'}")
    return " · ".join(parts)


def rate_note(b: dict) -> dict | None:
    """What a ride booked at the Solo & Couples Rate covers and what a larger party pays ({name, detail}), or None."""
    return small_party_note(get_catalog(), b.get("fare_cents"), b.get("standard_cents"))


def stop_lines(b: dict) -> list[str]:
    """The stops on the way, in order, as the rider gave them."""
    return [s["address"] for s in b.get("stops") or []]


def meeting_line(b: dict) -> str:
    """Where the chauffeur meets the rider at an airport pickup ("Inside, at baggage claim · Terminal 4"), or ""."""
    return meeting.label(b.get("pickup_style"), b.get("terminal")) if b.get("pickup_style") else ""


def summary_rows(b: dict) -> list[tuple[str, str]]:
    """The trip at a glance, a fact a row: {summary} in the plain text, and its table in the designed version.
    The price shows what Celeste Stars and a friend's referral took off it."""
    rows = [("Reference", b["ref"]), ("Pickup", local_time(b["pickup_at"])), ("From", b["pickup_address"])]
    if meeting_line(b):
        rows.append(("Meeting", meeting_line(b)))
    rows += [("Stop", s) for s in stop_lines(b)]
    rows.append(("To", b["dropoff_address"]))
    if b.get("service") == "hourly" and b.get("hours"):
        rows.append(("Booked", f"{float(b['hours']):g} hours"))
    rows.append(("Guests", party(b)))
    if rate := rate_note(b):
        rows.append(("Rate", f"{rate['name']}. {rate['detail']}"))
    if not (b.get("stars_cents") or b.get("referral_cents")):
        return rows + [("Price", f"{money(b['amount_cents'])} all-in")]
    rows.append(("Fare", f"{money(b.get('fare_cents') or b['amount_cents'])} all-in"))
    if b.get("referral_cents"):
        rows.append(("Referral", f"−{money(b['referral_cents'])} (a friend's welcome on your first ride)"))
    if b.get("stars_cents"):
        rows.append(("Stars", f"−{money(b['stars_cents'])} ({b['stars_spent']:,} {data.STARS['name']})"))
    return rows + [("You pay", money(b["amount_cents"]))]


def _summary(b: dict) -> str:
    return "\n".join(f"{label + ':':<11}{value}" for label, value in summary_rows(b))


def _change_money(extra: dict) -> str:
    """What a ride change did to the price, in one line for the rider."""
    old, new = money(extra["old_fare_cents"]), money(extra["new_fare_cents"])
    if extra.get("paid_cents"):
        return f"The fare is now {new} (was {old}). You paid the difference of {money(extra['paid_cents'])}."
    if extra.get("refund_cents"):
        return (f"The fare is now {new} (was {old}). The difference of {money(extra['refund_cents'])} is on its way "
                f"back to your original payment method; it usually appears within 5–10 business days.")
    if extra.get("courtesy"):
        return f"This stop is on us: the fare stays {new}."
    return f"There is no charge: the fare stays {new}."


def refund_share(percent: int, b: dict) -> str:
    """How a refund is described: "your full fare", "50% of your fare" — or, when Stars or a friend's welcome
    paid part of the trip, "everything you paid", "50% of what you paid"."""
    part = bool(b.get("stars_cents") or b.get("referral_cents"))
    if percent == 100:
        return "everything you paid" if part else "your full fare"
    return f"{percent}% of {'what you paid' if part else 'your fare'}"


def _stars_returned(extra: dict) -> str:
    """The Stars a cancelled, declined or lapsed trip gave back ("500 Celeste Stars ($25)"), or ""."""
    back = extra.get("stars_returned")
    return f"{back:,} {data.STARS['name']} ({dollars(back * data.STARS['star_value_cents'])})" if back else ""


def refund_windows(terms: CancellationPolicy, b: dict, now: datetime) -> list[tuple[datetime | None, int, int]]:
    """This trip's refund deadlines still ahead of `now`: (cancel by, percent, refund in cents); the last
    window's deadline is None ("after that")."""
    return [(w.until, w.percent, (b["amount_cents"] * w.percent + 50) // 100)
            for w in terms.windows(b["pickup_at"], now)]


def refund_lines(terms: CancellationPolicy, b: dict, now: datetime) -> list[str]:
    """This trip's refund deadlines, still ahead of `now`, with the amounts."""
    lines = []
    for until, percent, amount in refund_windows(terms, b, now):
        what = ("no refund" if not percent else
                f"{'full' if percent == 100 else f'{percent}%'} refund ({money(amount)})")
        when = "after that" if until is None else f"by {local_time(until)}"
        lines.append(f"  {when}: {what}")
    return lines


def receipt_facts(b: dict, extra: dict) -> dict:
    """What the designed receipt shows (app/templates/email/confirmed.html), from the same booking, policy and
    Stars figures as the plain-text receipt beside it."""
    now = extra.get("now") or datetime.now(timezone.utc)
    url = trip_url(b["id"])
    terms = policies.for_booking(b)
    rows = summary_rows(b)
    details = [r for r in rows if r[0] not in ("Reference", "Price", "Fare", "Referral", "Stars", "You pay")]
    if b.get("stars_cents") or b.get("referral_cents"):
        prices = [("Fare, all-inclusive", money(b.get("fare_cents") or b["amount_cents"]), False)]
        if b.get("referral_cents"):
            prices.append(("A friend’s welcome", f"−{money(b['referral_cents'])}", True))
        if b.get("stars_cents"):
            prices.append((f"{data.STARS['name']} · {b['stars_spent']:,} Stars", f"−{money(b['stars_cents'])}", True))
    else:
        prices = [("Fare, all-inclusive", money(b["amount_cents"]), False)]
    windows = refund_windows(terms, b, now)
    refund_rows = [("After that" if until is None else f"Cancel by {local_time(until)}",
                    "No refund" if not percent else
                    f"{'Full' if percent == 100 else f'{percent}%'} refund · {money(amount)}")
                   for until, percent, amount in windows] if any(p for _, p, _ in windows) else []
    stars = extra.get("stars")
    return {"first_name": b["contact_name"].split()[0], "ref": b["ref"], "details": details, "prices": prices,
            "paid": money(extra["paid_cents"]), "trip_url": url, "cancel_url": f"{url}#cancel",
            "policy_summary": terms.summary(), "refund_rows": refund_rows,
            "stars": {"name": data.STARS["name"], **stars} if stars else None}


# ---------------------------------------------------------------- the facts of each email
def _booking_facts(kind: str, b: dict, extra: dict) -> tuple[str, dict]:
    """(template, placeholder values) for an email about a trip."""
    s = get_settings()
    url = trip_url(b["id"])
    now = extra.get("now") or datetime.now(timezone.utc)
    terms = policies.for_booking(b)
    key = kind
    f = {"first_name": b["contact_name"].split()[0], "ref": b["ref"], "pickup": local_time(b["pickup_at"]),
         "pickup_address": b["pickup_address"], "summary": _summary(b), "trip_url": url, "policy": terms.summary(),
         "site_url": s.public_base_url, "signature": signature(), "admin_url": f"{s.public_base_url}/admin",
         "rider": f"{b['contact_name']} · {b['contact_phone']} · {b['contact_email']}",
         "flight": b.get("flight_number") or "—", "notes": b.get("notes") or "—",
         "review_flag": (b.get("review_flag") or "—").replace("_", " "), "lot": extra.get("lot") or "",
         "stars_returned": _stars_returned(extra)}
    if kind in ("payment_link", "finish_payment"):
        f["hold_until"] = local_time(extra["hold_until"])
    if kind == "payment_link":                  # the owner's reason for the price, as on the trip page
        reason, changed = b.get("price_adjust_reason") or "", extra.get("was_cents") is not None
        f.update(new_price=money(extra["fare_cents"]) if changed else "",
                 first_price=money(extra["was_cents"]) if changed else "",
                 price_change_reason=reason if changed else "", price_note="" if changed else reason)
    if kind in ("confirmed", "owner_confirmed"):
        f["paid"] = money(extra["paid_cents"])
    if kind == "confirmed":
        refundable = any(w.percent for w in terms.windows(b["pickup_at"], now))
        stars = extra.get("stars") or {}
        f.update(refund_schedule="If you cancel:\n" + "\n".join(refund_lines(terms, b, now)) if refundable else "",
                 cancel_url=f"{url}#cancel", stars_heading=data.STARS["name"] if stars else "",
                 stars_earn=stars.get("earn_label") or "", stars_balance=stars.get("balance_label") or "",
                 stars_url=stars.get("url") or "")
    if kind in ("en_route", "arrived"):
        f.update(chauffeur=extra.get("driver_name") or "Your chauffeur",
                 vehicle=(extra.get("vehicle_line") or "").strip())
    if kind == "arrived":
        f["wait_minutes"] = str(data.POLICY["wait_included_min"])
    if kind == "review_request":
        stars = extra.get("stars") or {}
        share = bool(stars.get("referral_url"))
        f.update(stars_lines="\n".join(stars.get("lines") or []), stars_earned=stars.get("earned_label") or "",
                 referral_line=stars.get("referral_line") or "" if share else "",
                 referral_url=stars.get("referral_url") or "", review_url=data.BRAND.get("review_url") or "")
        key = "review_request_stars" if stars.get("earned_label") else "review_request"
    if kind == "declined":
        f["reason"] = f": {extra['reason']}" if extra.get("reason") else ""
    if kind == "cancelled":
        refund, percent = extra.get("refund_cents"), extra.get("percent")
        share = refund_share(percent, b) if percent is not None else ""
        if refund and extra.get("refund_failed"):          # Stripe didn't take it: the owner sends it by hand
            line = (f"Your refund of {money(refund)} ({share}) is being arranged. We will email you as soon as it "
                    f"has been sent; it then usually appears within 5–10 business days.")
        elif refund:
            line = (f"A refund of {money(refund)} ({share}) is on its way to your original payment method. It "
                    f"usually appears within 5–10 business days.")
        elif not extra.get("was_paid"):
            line = "Nothing was charged."
        elif extra.get("actor") == "customer":
            line = ("Under the cancellation terms you booked with, no refund is due this close to pickup.\n"
                    + f["policy"])
        else:
            line = "No refund is due for this cancellation. Reply to this email with any questions."
        why = b.get("cancel_reason") if extra.get("actor") != "customer" else None   # the owner's reason, if given
        f.update(cancel_line=f"We're sorry — we've had to cancel your trip: {why}" if why else
                 "Your trip has been cancelled.", refund_line=line)
    if kind == "owner_cancelled":
        refund = extra.get("refund_cents")
        due = f"{money(refund)} ({extra.get('percent')}% of what they paid, per the terms booked)" if refund else ""
        f.update(cancel_reason=b.get("cancel_reason") or "—", refund_line=(
            f"The automatic refund of {due} FAILED. Please send it from the Stripe dashboard: the trip is under "
            f"'Needs Your Attention' until you clear its flag." if refund and extra.get("refund_failed") else
            f"Refund sent automatically: {due}." if refund else
            "Nothing was charged." if not extra.get("was_paid") else "No refund was due under the terms booked."))
    if kind in ("late_payment_refunded", "change_not_applied"):   # money sent straight back
        failed = extra.get("refund_failed")
        f.update(payment=money(extra["refund_cents"]), refund_action="are refunding" if failed else "have refunded",
                 refund_timing="We will email you as soon as the refund has been sent; it then usually appears "
                 "within 5–10 business days." if failed else (
                     "The refund usually appears within 5–10 business days." if kind == "change_not_applied" else
                     "It usually appears within 5–10 business days."))
    if kind == "late_payment_refunded":
        if b["status"] not in ("expired", "cancelled", "declined"):      # paid twice: the trip itself stands
            key = "second_payment_refunded"
        f["arrived_when"] = {"cancelled": "after this trip was cancelled",
                             "declined": "after this request was declined"}.get(
            b["status"], "after the time held for this trip had been released")
    if kind == "refunded":
        f["refund"] = money(extra["refund_cents"])
    if kind in ("ride_changed", "owner_ride_changed", "change_proposed"):
        f["change"] = extra["summary"]
    if kind == "change_not_applied":
        f["change"] = extra["summary"].rstrip(".")
    if kind == "ride_changed":
        f["change_money"] = _change_money(extra)
    if kind == "owner_ride_changed":
        f.update(old_fare=money(extra["old_fare_cents"]), new_fare=money(extra["new_fare_cents"]),
                 calendar_until=local_time(b["service_end"]), money_moved=(
                     f"Paid {money(extra['paid_cents'])} more" if extra.get("paid_cents") else
                     f"Refund of {money(extra['refund_cents'])} sent automatically" if extra.get("refund_cents") else
                     "Courtesy stop, no charge" if extra.get("courtesy") else "No change to the fare"))
    if kind == "change_proposed":
        ch = extra["change"]
        d = ch["delta_cents"]
        f.update(change_url=f"{url}#change", confirm_by=local_time(datetime.fromisoformat(ch["expires_at"])),
                 change_price=(f"It costs {money(d)} more (the fare becomes {money(ch['new_fare_cents'])})." if d > 0
                               else f"It saves {money(-d)}, refunded to your original payment method." if d < 0
                               else "There is no charge."))
    if key not in templates.EMAILS:
        raise ValueError(f"unknown email kind {kind}")
    return key, f


def _customer_facts(kind: str, c: dict, extra: dict) -> dict:
    """The placeholder values for a Celeste Stars email about a rider rather than a trip."""
    name = (c.get("full_name") or "").split()
    f = {"first_name": name[0] if name else "there", "stars_name": data.STARS["name"],
         "site_url": get_settings().public_base_url, "signature": signature(), "brand_short": data.BRAND["short"]}
    if kind == "stars_code":
        f.update(code=extra["code"], code_minutes=str(data.STARS["code_minutes"]))
    elif kind == "stars_link":
        f.update(stars_url=extra["url"], link_days=str(data.STARS["link_days"]))
    elif kind == "stars_expiry_reminder":
        at = extra["expires_at"].astimezone(LOCAL_TZ)
        f.update(balance=extra["balance_label"], expiry_short=f"{at:%B %-d}", expiry_date=f"{at:%A, %B %-d, %Y}",
                 stars_url=my_stars_url(c["id"], c["email"]))
    elif kind == "stars_referral":
        f.update(earned=extra["earned_label"], balance=extra["balance_label"],
                 stars_url=my_stars_url(c["id"], c["email"]))
    else:
        raise ValueError(f"unknown email kind {kind}")
    return f


def _inquiry_facts(inquiry: dict) -> dict:
    return {"inquiry_kind": inquiry["kind"].replace("_", " "), "name": inquiry.get("name") or "—",
            "email": inquiry["email"], "phone": inquiry.get("phone") or "—", "message": inquiry.get("message") or "",
            "brand_short": data.BRAND["short"], "admin_url": f"{get_settings().public_base_url}/admin"}


# ---------------------------------------------------------------- writing an email
def write(key: str, words: dict, facts: dict, *, receipt: dict | None = None) -> tuple[str, str, str]:
    """(subject, plain text, designed HTML) for one email in the given wording."""
    email = templates.EMAILS[key]
    subject = templates.line(words["subject"], facts)
    body = templates.text(words["body"], facts)
    if email.design == "confirmed":            # the receipt: its heading may name the rider; the rest is plain
        copy = {**words, "heading": templates.line(words["heading"], facts)}
        html = email_html.render("confirmed", subject, copy=copy, preheader=words["preheader"], **receipt)
    else:
        kicker = facts.get("ref") or (data.STARS["name"] if email.group == "stars" else "From the Website")
        tables = {"summary": facts["_rows"]} if "_rows" in facts else {}
        html = email_html.render("message", subject, copy=words, preheader=templates.preheader(body), kicker=kicker,
                                 heading=templates.line(words["heading"], facts),
                                 blocks=templates.blocks(email, words["body"], facts, tables))
    return subject, body, html


def compose(conn: psycopg.Connection | None, key: str, facts: dict, *,
            receipt: dict | None = None) -> tuple[str, str, str]:
    """One email in the wording in force: the owner's, or — should a saved wording ever fail — the original."""
    words = templates.wording(conn, key)
    try:
        return write(key, words, facts, receipt=receipt)
    except (KeyError, ValueError, IndexError, TypeError) as e:
        if words == templates.original(key):
            raise
        log.error("the saved wording of the %s email failed (%r); it went in the original wording", key, e)
        return write(key, templates.original(key), facts, receipt=receipt)


def _subject(subject: str) -> str:
    s = get_settings()
    return subject if s.app_env == "production" else f"[{s.app_env.upper()}] {subject}"


def enqueue(conn: psycopg.Connection, kind: str, booking: dict, *, dedupe: str | None = None,
            send_after: datetime | None = None, **extra) -> None:
    """Queue a message, to go at once or, with send_after, not before then (see withdraw)."""
    if booking.get("terminal") and booking.get("pickup_style") == "meet" and "lot" not in extra:
        q = conn.execute("SELECT origin FROM quotes WHERE id = %s", (booking["quote_id"],)).fetchone()
        extra["lot"] = meeting.lot(q["origin"], booking["terminal"]) if q else ""
    key, facts = _booking_facts(kind, booking, extra)
    to = get_settings().owner_email if kind in OWNER_KINDS else booking["contact_email"]
    if not to:
        log.warning("no recipient for %s on %s", kind, booking.get("ref"))
        return
    facts["_rows"] = summary_rows(booking)
    subject, body, html = compose(conn, key, facts,
                                  receipt=receipt_facts(booking, extra) if kind == "confirmed" else None)
    conn.execute(
        """INSERT INTO outbox (dedupe_key, booking_id, kind, to_email, subject, body_text, body_html, send_after)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (dedupe_key) DO NOTHING""",
        (dedupe or f"{kind}:{booking['id']}", booking["id"], kind, to, _subject(subject), body, html, send_after),
    )


def already_told(conn: psycopg.Connection, kind: str, booking: dict, *, dedupe: str, **extra) -> None:
    """Record a message as not needed because another email has just said the same, so that it isn't sent when its
    turn comes, or is taken back if it is already waiting."""
    enqueue(conn, kind, booking, dedupe=dedupe, **extra)
    conn.execute("""UPDATE outbox SET status = 'withdrawn', last_error = 'said in another email'
                    WHERE dedupe_key = %s AND status = 'pending'""", (dedupe,))


def enqueue_customer(conn: psycopg.Connection, kind: str, customer: dict, *, dedupe: str,
                     send_after: datetime | None = None, now: datetime | None = None, **extra) -> None:
    """Queue a Celeste Stars message to a rider, not tied to one trip. `now` stamps it with the caller's clock
    (the expiry job and the link limit read that stamp back)."""
    subject, body, html = compose(conn, kind, _customer_facts(kind, customer, extra))
    conn.execute(
        """INSERT INTO outbox (dedupe_key, booking_id, kind, to_email, subject, body_text, body_html, send_after,
                               created_at)
           VALUES (%s, NULL, %s, %s, %s, %s, %s, %s, COALESCE(%s, now())) ON CONFLICT (dedupe_key) DO NOTHING""",
        (dedupe, kind, customer["email"], _subject(subject), body, html, send_after, now))


def enqueue_inquiry(conn: psycopg.Connection, inquiry: dict, *, dedupe: str) -> None:
    """Queue a message from the website to the owner; pressing Reply answers the person who wrote."""
    owner = get_settings().owner_email
    if not owner:
        return
    subject, body, html = compose(conn, "inquiry", _inquiry_facts(inquiry))
    conn.execute(
        """INSERT INTO outbox (dedupe_key, kind, to_email, subject, body_text, body_html, reply_to)
           VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (dedupe_key) DO NOTHING""",
        (dedupe, "inquiry", owner, _subject(subject), body, html, inquiry["email"]))


# ---------------------------------------------------------------- the owner's preview
SAMPLE_ID = uuid.UUID("00000000-0000-4000-8000-00000000c1e5")


def _sample(conn: psycopg.Connection, key: str, now: datetime) -> tuple[dict, dict]:
    """A sample trip, and what each email says about it, for the owner's preview."""
    s = get_settings()
    terms = policies.current(conn)
    pickup = (now + timedelta(days=4)).astimezone(LOCAL_TZ).replace(hour=14, minute=30, second=0, microsecond=0)
    b = {"id": SAMPLE_ID, "ref": "CL-7KQ2MX", "contact_name": "Jordan Avery", "contact_email": "jordan@example.com",
         "contact_phone": "+1 (201) 555-0134", "pickup_at": pickup, "pickup_address": "12 Prospect Ave, Hackensack NJ",
         "dropoff_address": "JFK Terminal 4", "passengers": 2, "large_bags": 2, "carry_ons": 0, "amount_cents": 29000,
         "fare_cents": 29000, "standard_cents": 31000, "stars_cents": 0, "referral_cents": 0, "stars_spent": 0,
         "service": "transfer", "hours": None, "stops": [], "pickup_style": None, "terminal": None, "status": "confirmed",
         "flight_number": "B6 1234", "notes": "A child seat, please.", "review_flag": None,
         "price_adjust_reason": "Your returning-client rate.", "cancel_reason": "Plans changed.",
         "service_end": pickup + timedelta(hours=2, minutes=10), "quote_id": None,
         "refund_tiers": [[t.hours, t.percent] for t in terms.tiers], "policy_version": terms.version}
    change = "A stop at 41-17 Main St, Flushing was added."
    stars = s.public_base_url + "/stars"
    extra = {
        "payment_link": {"hold_until": now + timedelta(hours=24), "was_cents": 31000, "fare_cents": 29000},
        "finish_payment": {"hold_until": now + timedelta(minutes=30)},
        "confirmed": {"paid_cents": 29000, "now": now, "stars": {"earn_label": "290 Stars",
                                                                  "balance_label": "1,250 Stars ($62.50)",
                                                                  "url": stars}},
        "owner_confirmed": {"paid_cents": 29000},
        "en_route": {"driver_name": "Michael", "vehicle_line": "Look for: black Cadillac Escalade, plate CLX 2026."},
        "arrived": {"driver_name": "Michael", "vehicle_line": "Look for: black Cadillac Escalade, plate CLX 2026."},
        "review_request": {"stars": None},
        "review_request_stars": {"stars": {
            "earned_label": "290 Stars ($14.50)", "referral_line": "Give a friend $25 off their first ride, and earn "
            "Stars when they ride.", "referral_url": s.public_base_url + "/r/JORDAN7",
            "lines": ["This trip earned you 290 Stars ($14.50).", "Your balance: 1,250 Stars ($62.50).",
                      f"Your Stars: {stars}"]}},
        "declined": {"reason": "the car is already booked that evening"},
        "expired": {"stars_returned": 500},
        "cancelled": {"actor": "customer", "refund_cents": 29000, "percent": 100, "was_paid": True},
        "owner_cancelled": {"refund_cents": 29000, "percent": 100, "was_paid": True},
        "refunded": {"refund_cents": 29000},
        "late_payment_refunded": {"refund_cents": 29000},
        "second_payment_refunded": {"refund_cents": 29000},
        "ride_changed": {"summary": change, "old_fare_cents": 29000, "new_fare_cents": 33000, "paid_cents": 4000},
        "owner_ride_changed": {"summary": change, "old_fare_cents": 29000, "new_fare_cents": 33000,
                               "paid_cents": 4000},
        "change_proposed": {"summary": change, "change": {"delta_cents": 4000, "new_fare_cents": 33000,
                                                          "expires_at": (now + timedelta(hours=24)).isoformat()}},
        "change_not_applied": {"summary": change, "refund_cents": 4000},
    }.get(key, {})
    if key == "late_payment_refunded":
        b["status"] = "cancelled"
    return b, extra


def preview(conn: psycopg.Connection, key: str, words: dict, now: datetime) -> dict:
    """An email written in the given wording about a sample trip or rider, for the owner's editor: {to, subject,
    text, html, facts}. Nothing is saved or sent."""
    email = templates.EMAILS[key]
    receipt = None
    if email.group == "stars":
        rider = {"id": SAMPLE_ID, "full_name": "Jordan Avery", "email": "jordan@example.com"}
        facts = _customer_facts(email.kind, rider, {
            "code": "482913", "url": get_settings().public_base_url + "/stars",
            "balance_label": "1,250 Stars ($62.50)", "earned_label": "500 Stars ($25)",
            "expires_at": now + timedelta(days=30)})
        to = rider["email"]
    elif key == "inquiry":
        facts = _inquiry_facts({"kind": "custom_request", "name": "Jordan Avery", "email": "jordan@example.com",
                                "phone": "+1 (201) 555-0134",
                                "message": "A day in Philadelphia for four, leaving at 8 in the morning."})
        to = get_settings().owner_email or "you"
    else:
        b, extra = _sample(conn, key, now)
        _, facts = _booking_facts(email.kind, b, extra)
        facts["_rows"] = summary_rows(b)
        receipt = receipt_facts(b, extra) if email.design == "confirmed" else None
        to = (get_settings().owner_email or "you") if email.to == "owner" else b["contact_email"]
    subject, text, html = write(key, words, facts, receipt=receipt)
    return {"to": to, "subject": subject, "text": text, "html": html,
            "facts": {k: v for k, v in facts.items() if not k.startswith("_")}}


# ---------------------------------------------------------------- sending
def deliver_now(conn_factory, dedupe_key: str, settings: Settings | None = None) -> str | None:
    """Send one queued message straight away (a sign-in code shouldn't wait for the minute sweep). Returns its
    status, or None if it isn't pending (already sent, or never queued). Call after the queuing commits."""
    s = settings or get_settings()
    with conn_factory() as conn:
        row = conn.execute("SELECT * FROM outbox WHERE dedupe_key = %s AND status = 'pending' "
                           "FOR UPDATE SKIP LOCKED", (dedupe_key,)).fetchone()
        if not row:
            return None
        status, error = _send(row, s)
        conn.execute("""UPDATE outbox SET status = %s, attempts = attempts + 1, last_error = %s,
                            sent_at = CASE WHEN %s = 'sent' THEN now() ELSE sent_at END WHERE id = %s""",
                     (status, error, status, row["id"]))
        return status


# What a trip that has ended (cancelled, declined, its hold lapsed, or completed) or whose rider is already in the
# car no longer needs to say, if it hasn't been sent yet: an email held up by an email outage must not arrive
# afterwards with links that no longer work (a receipt's "Cancel", a change to confirm).
STALE_ONCE_ENDED = ("request_received", "payment_link", "finish_payment", "confirmed", "en_route", "arrived",
                    "change_proposed")


def withdraw(conn: psycopg.Connection, booking_id, *kinds: str) -> None:
    """Take back messages not sent yet — waiting, or held up and listed for the owner to send by hand — once they no
    longer fit: a reminder to pay once the rider has paid, a receipt or 'on the way' once the trip has ended."""
    conn.execute("""UPDATE outbox SET status = 'withdrawn', last_error = 'no longer needed'
                    WHERE booking_id = %s AND kind = ANY(%s) AND status IN ('pending', 'manual', 'failed')""",
                 (booking_id, list(kinds)))


# ---------------------------------------------------------------- delivery
# When the email service doesn't take an email (it is down or overloaded), it is tried again after these waits:
# soon at first, then further apart, over about eight and a half hours in all. An email still not sent then goes
# to the owner's page, under 'Emails to Send by Hand'.
RETRY_AFTER = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2),
               timedelta(hours=6))
MAX_TRIES = len(RETRY_AFTER) + 1


def deliver_pending(conn_factory, settings: Settings | None = None, limit: int = 20,
                    now: datetime | None = None) -> int:
    """Send pending outbox rows that are due. Returns how many were sent."""
    s = settings or get_settings()
    now = now or datetime.now(timezone.utc)
    sent = 0
    with conn_factory() as conn:
        rows = conn.execute(
            """SELECT * FROM outbox WHERE status = 'pending' AND attempts < %s
                   AND (send_after IS NULL OR send_after <= %s)
               ORDER BY created_at, id LIMIT %s FOR UPDATE SKIP LOCKED""",
            (MAX_TRIES, now, limit)).fetchall()
        for row in rows:
            status, error = _send(row, s)
            tries, retry_at = row["attempts"] + 1, None
            if status == "pending":            # not taken this time: try again later, or hand it to the owner
                if tries < MAX_TRIES:
                    retry_at = now + RETRY_AFTER[tries - 1]
                else:
                    status, error = "failed", f"Not sent after {tries} tries over 8 hours — {error}"[:300]
            conn.execute(
                """UPDATE outbox SET status = %s, attempts = %s, last_error = %s,
                       send_after = COALESCE(%s, send_after),
                       sent_at = CASE WHEN %s = 'sent' THEN now() ELSE sent_at END
                   WHERE id = %s""", (status, tries, error, retry_at, status, row["id"]))
            sent += status == "sent"
    return sent


def _send(row: dict, s: Settings) -> tuple[str, str | None]:
    if s.app_env != "production" and row["to_email"].lower() not in s.email_allowlist:
        return "suppressed", "not in EMAIL_ALLOWLIST outside production"
    if not (s.postmark_token and s.email_from):
        return "manual", "email provider not configured — send by hand from admin"
    try:
        r = httpx.post(POSTMARK_URL, timeout=10, headers={
            "X-Postmark-Server-Token": s.postmark_token, "Accept": "application/json"},
            json={"From": s.email_from, "To": row["to_email"], "Subject": row["subject"],
                  "TextBody": row["body_text"], **({"HtmlBody": row["body_html"]} if row.get("body_html") else {}),
                  "MessageStream": "outbound", "ReplyTo": row.get("reply_to") or data.BRAND["email"]})
        if r.status_code == 200:
            return "sent", None
        return ("pending" if r.status_code >= 500 else "failed"), f"postmark {r.status_code}: {r.text[:200]}"
    except httpx.HTTPError as e:
        return "pending", f"network: {e}"[:300]
