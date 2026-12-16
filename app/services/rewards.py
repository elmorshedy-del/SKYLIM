"""Celeste Stars: the switches, the settings in force, the ledger, and the Stars side of every booking event.

The rules (how many Stars a trip earns, how many may be used, what a friend saves) are in domain/rewards.py. This
module applies them inside the caller's transaction, so a booking's change and its Stars are committed together
or not at all. Every ledger row has a unique event key: the same event seen twice (a replayed webhook, a double
tap) finds its key taken and posts nothing. The database keeps the ledger append-only and the balance >= 0
(migrations/007_celeste_stars.sql).

    booking event                           Stars
    reserved with "use my Stars"            spent; the email must be verified, and the customer row is locked
    reserved with a friend's code           the friend's discount comes off the fare; the referrer is recorded
                                            once that ride is paid
    expired, declined or cancelled unpaid   every Star spent comes back
    cancelled or refunded after payment     spent Stars come back in proportion to the money refunded
    completed                               earned per $1 paid, at the rider's level; the welcome bonus on the
                                            first ride; the referrer earns within the window and the caps
    refunded after completion               earned and referral Stars are taken back in proportion
    a year with no completed ride           the balance expires, with a reminder first (daily job)

Three owner switches (services/flags.py), all off until the owner turns them on in /admin → Celeste Stars:
"stars" (the programme: earning, balances, the pages), "stars_spend" (using Stars when reserving) and
"referrals" (referral links and the friend's discount). Spending and referrals work only while "stars" is on.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional

import psycopg
from psycopg.types.json import Jsonb

import data
from ..config import LOCAL_TZ, get_settings
from ..domain import rates
from ..domain.catalog import get_catalog
from ..domain.rewards import Credits, RewardsError, StarsTerms, add_months, dollars
from ..errors import Forbidden
from . import flags, money

log = logging.getLogger("celeste.stars")

STARS_ON, SPEND_ON, REFERRALS_ON = "stars", "stars_spend", "referrals"
SWITCHES = {STARS_ON: "Celeste Stars", SPEND_ON: "Using Stars when reserving", REFERRALS_ON: "Referrals"}
CACHE_SECONDS = 30.0
CODE_ATTEMPTS = 5                 # wrong tries before a code stops working
CODES_PER_WINDOW = (3, timedelta(minutes=15))     # at most 3 codes to one email in 15 minutes
LIVE = ("requested", "payment_pending", "confirmed", "en_route", "arrived", "in_vehicle", "completed")
PAID_STATUSES = ("confirmed", "en_route", "arrived", "in_vehicle", "completed")
CODE_RE = re.compile(r"^[A-Z0-9-]{4,24}$")

_cache: dict = {"at": 0.0, "value": None}
_lock = threading.Lock()


# ===================================================================== switches and settings
@dataclass(frozen=True)
class Switches:
    on: bool                  # the programme: earning, balances and pages
    spend: bool               # riders may use Stars when reserving (only while on)
    referrals: bool           # referral links and the friend's discount (only while on)

    def view(self) -> dict:
        return {"on": self.on, "spend": self.spend, "referrals": self.referrals}


def switches(conn: psycopg.Connection) -> Switches:
    on = flags.enabled(conn, STARS_ON)
    return Switches(on, on and flags.enabled(conn, SPEND_ON), on and flags.enabled(conn, REFERRALS_ON))


def raw_switches(conn: psycopg.Connection) -> dict[str, bool]:
    """Each switch as the owner set it (spending and referrals can be set while the programme is off)."""
    return {k: flags.enabled(conn, k) for k in SWITCHES}


def set_switch(conn: psycopg.Connection, key: str, on: bool) -> None:
    if key not in SWITCHES:
        raise ValueError(key)
    flags.set_flag(conn, key, on)
    forget()


def min_fare_cents() -> int:
    """The least Stars bring a fare to while "Stars may take a fare below the minimum fare" is off: the minimum fare
    itself (rates.minimum_cents, data.PRICING["tariff"]["minimum_cents"]). One minimum, for prices and Stars alike."""
    return rates.minimum_cents(get_catalog())


def build(version: str, settings: dict) -> StarsTerms:
    return StarsTerms.build(version, settings, star_value_cents=data.STARS["star_value_cents"],
                            min_fare_cents=min_fare_cents(), name=data.STARS["name"])


def default() -> StarsTerms:
    return build("default", data.STARS["settings"])


def _latest(conn: psycopg.Connection) -> Optional[dict]:
    return conn.execute("SELECT version, settings, created_at FROM stars_settings "
                        "ORDER BY created_at DESC, version DESC LIMIT 1").fetchone()


def current(conn: psycopg.Connection) -> StarsTerms:
    """The settings in force, read inside the caller's transaction."""
    row = _latest(conn)
    if not row:
        return default()
    try:
        return build(row["version"], row["settings"])
    except RewardsError:                      # never stop bookings over settings saved under older rules
        log.exception("saved Stars settings %s no longer validate; using the defaults", row["version"])
        return default()


def cached() -> tuple[StarsTerms, Switches]:
    """(settings in force, switches) for pages read on every request. At most CACHE_SECONDS old; if the
    database is unreachable, the last known values (or everything off)."""
    now = time.monotonic()
    with _lock:
        if _cache["value"] is not None and now - _cache["at"] < CACHE_SECONDS:
            return _cache["value"]
    from ..db import tx
    try:
        with tx() as conn:
            value = (current(conn), switches(conn))
    except Exception:
        log.exception("could not read the Stars settings; using the last known ones")
        value = _cache["value"] or (default(), Switches(False, False, False))
    with _lock:
        _cache.update(at=now, value=value)
    return value


def forget() -> None:
    """Drop the cached settings and switches (after a save, and between tests)."""
    with _lock:
        _cache.update(at=0.0, value=None)


def save(conn: psycopg.Connection, settings: dict, *, now: datetime) -> tuple[StarsTerms, bool]:
    """Store settings as a new version. Returns (settings in force, changed). Raises RewardsError, worded for
    the owner, if they don't make sense; saving what is already in force stores nothing."""
    stamp = now.astimezone(LOCAL_TZ).strftime("%Y-%m-%d-%H%M%S")
    proposed = build(stamp, settings)
    if proposed.same_settings(current(conn)) and _latest(conn) is not None:
        return current(conn), False
    version, n = stamp, 1
    while conn.execute("SELECT 1 FROM stars_settings WHERE version = %s", (version,)).fetchone():
        n += 1
        version = f"{stamp}-{n}"
    conn.execute("INSERT INTO stars_settings (version, settings, created_at) VALUES (%s, %s, %s)",
                 (version, Jsonb(proposed.settings()), now))
    forget()
    return build(version, proposed.settings()), True


def history(conn: psycopg.Connection, limit: int = 8) -> list[dict]:
    rows = conn.execute("SELECT version, settings, created_at FROM stars_settings "
                        "ORDER BY created_at DESC, version DESC LIMIT %s", (limit,)).fetchall()
    out = []
    for r in rows:
        try:
            out.append({"terms": build(r["version"], r["settings"]), "saved_at": r["created_at"]})
        except RewardsError:
            continue
    return out


# ===================================================================== the ledger
def post(conn: psycopg.Connection, customer_id, kind: str, stars: int, key: str, *, now: datetime,
         booking_id=None, note: Optional[str] = None, actor: str = "system", meta: Optional[dict] = None) -> bool:
    """Add one ledger row. Returns False (and changes nothing) if this event was already recorded."""
    if not stars:
        return False
    row = conn.execute(
        """INSERT INTO stars_ledger (customer_id, booking_id, kind, stars, event_key, note, actor, meta, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (event_key) DO NOTHING RETURNING id""",
        (customer_id, booking_id, kind, int(stars), key, (note or None) and note[:300], actor,
         Jsonb(meta or {}), now)).fetchone()
    return row is not None


def customer(conn: psycopg.Connection, customer_id, *, lock: bool = False) -> Optional[dict]:
    return conn.execute("SELECT * FROM customers WHERE id = %s" + (" FOR UPDATE" if lock else ""),
                        (customer_id,)).fetchone()


def resolve(conn: psycopg.Connection, customer_id):
    """The customer whose Stars these are: follows the owner's merges (work email → personal email)."""
    seen = set()
    while customer_id and customer_id not in seen:
        seen.add(customer_id)
        row = conn.execute("SELECT merged_into FROM customers WHERE id = %s", (customer_id,)).fetchone()
        if not row or not row["merged_into"]:
            return customer_id
        customer_id = row["merged_into"]
    return customer_id


def by_email(conn: psycopg.Connection, email: str) -> Optional[dict]:
    """The customer an email's Stars belong to (after merges), or None."""
    row = conn.execute("SELECT id FROM customers WHERE email = %s", ((email or "").strip().lower(),)).fetchone()
    return customer(conn, resolve(conn, row["id"])) if row else None


def _family(conn: psycopg.Connection, customer_id) -> list:
    """The customer and every email merged into it."""
    rows = conn.execute("SELECT id FROM customers WHERE id = %s OR merged_into = %s",
                        (customer_id, customer_id)).fetchall()
    return [r["id"] for r in rows]


def _paid_payment(conn: psycopg.Connection, booking_id) -> Optional[dict]:
    """The ride's money as one payment (services/money.py): every payment for it, less what ride changes gave back,
    so Stars spent on the fare don't come back when a change refunds the difference."""
    t = money.totals(conn, booking_id)
    return {"amount_cents": t["paid_cents"], "refunded_cents": t["refunded_cents"]} if t else None


def _posted(conn: psycopg.Connection, booking_id, kind: str, of: str) -> int:
    """Stars already posted for one part of a booking (e.g. returned of 'spent', reversed of 'earned')."""
    return conn.execute("""SELECT COALESCE(sum(stars), 0) AS n FROM stars_ledger
                           WHERE booking_id = %s AND kind = %s AND meta->>'of' = %s""",
                        (booking_id, kind, of)).fetchone()["n"]


def _row(conn: psycopg.Connection, key: str) -> Optional[dict]:
    return conn.execute("SELECT * FROM stars_ledger WHERE event_key = %s", (key,)).fetchone()


# ===================================================================== a rider's standing
def paid_in_window(conn: psycopg.Connection, customer_id, terms: StarsTerms, now: datetime, *,
                   excluding=None) -> int:
    """What a rider actually paid (after refunds) for trips completed in the status window."""
    return conn.execute(
        """SELECT COALESCE(sum(p.amount_cents - p.refunded_cents), 0) AS n
           FROM bookings b JOIN payments p ON p.booking_id = b.id
                AND p.status IN ('paid', 'partially_refunded', 'refunded')
           WHERE b.customer_id = ANY(%(ids)s) AND b.status = 'completed' AND NOT b.is_test
             AND b.completed_at > %(since)s AND b.completed_at <= %(now)s
             AND (%(ex)s::uuid IS NULL OR b.id <> %(ex)s::uuid)""",
        {"ids": _family(conn, customer_id), "since": terms.status_since(now), "now": now,
         "ex": excluding}).fetchone()["n"]


def last_activity(conn: psycopg.Connection, customer_id) -> Optional[datetime]:
    """When the expiry clock last restarted: the latest completed ride, or (with none) the first Stars."""
    ids = _family(conn, customer_id)
    return conn.execute(
        """SELECT GREATEST(
               (SELECT max(completed_at) FROM bookings WHERE customer_id = ANY(%(ids)s) AND status = 'completed'
                       AND NOT is_test),
               (SELECT min(created_at) FROM stars_ledger WHERE customer_id = %(c)s AND stars > 0)) AS at""",
        {"ids": ids, "c": customer_id}).fetchone()["at"]


def standing(conn: psycopg.Connection, customer_id, now: datetime, terms: Optional[StarsTerms] = None) -> dict:
    """Balance, level, progress to the next level and when Stars would expire — for the rider's own eyes only
    (My Stars, their emails, a verified trip page) and for the owner."""
    terms = terms or current(conn)
    c = customer(conn, customer_id)
    spend = paid_in_window(conn, customer_id, terms, now)
    tier = terms.tier_for(spend)
    nxt = terms.next_tier(spend)
    anchor = last_activity(conn, customer_id) if c["stars_balance"] else None
    return {
        "customer_id": str(c["id"]), "email": c["email"], "name": c["full_name"],
        "balance": c["stars_balance"], "balance_label": terms.label(c["stars_balance"]),
        "balance_cents": terms.value_cents(c["stars_balance"]),
        "tier": tier.name, "tier_rate": terms.percent_back(tier), "perks": tier.perks,
        "spend_cents": spend, "window_months": terms.status_window_months,
        "next": ({"name": nxt[0].name, "to_go_cents": nxt[1], "rate": terms.percent_back(nxt[0]),
                  "progress": min(100, round(100 * spend / nxt[0].min_spend_cents))} if nxt else None),
        "expires_at": terms.expires_at(anchor) if anchor else None,
        "usable_from": terms.spend_min_stars, "usable": c["stars_balance"] >= terms.spend_min_stars,
        "referral_code": c["referral_code"] if c["referral_active"] else None,
    }


def activity(conn: psycopg.Connection, customer_id, limit: int = 12) -> list[dict]:
    rows = conn.execute(
        """SELECT l.*, b.ref FROM stars_ledger l LEFT JOIN bookings b ON b.id = l.booking_id
           WHERE l.customer_id = %s ORDER BY l.created_at DESC, l.id DESC LIMIT %s""",
        (customer_id, limit)).fetchall()
    return [{**r, "words": describe(r)} for r in rows]


WORDS = {"earned": "Earned on trip {ref}", "welcome": "Welcome bonus", "referral": "A friend you referred rode with us",
         "spent": "Used on trip {ref}", "returned": "Returned from trip {ref}", "expired": "Expired",
         "adjusted": "Adjustment", "merged": "Combined balances"}


def describe(row: dict) -> str:
    """A ledger row in a rider's words."""
    if row["kind"] == "reversed":
        of = (row.get("meta") or {}).get("of")
        return {"earned": "Taken back after a refund on trip {ref}", "referral": "Taken back after a friend's refund",
                "welcome": "Welcome bonus taken back after a full refund"}.get(of, "Taken back").format(
            ref=row.get("ref") or "")
    words = WORDS.get(row["kind"], row["kind"].title()).format(ref=row.get("ref") or "")
    if row["kind"] == "adjusted" and row.get("note"):
        words += f": {row['note']}"
    return words


# ===================================================================== referral codes
def _code_stem(name: str) -> str:
    first = re.sub(r"[^A-Za-z]", "", (name or "").split()[0] if (name or "").split() else "")[:10].upper()
    return first if len(first) >= 2 else "STAR"


def referral_code(conn: psycopg.Connection, customer_id) -> Optional[str]:
    """The rider's shareable code, made the first time it is needed (e.g. JORDAN-K7Q2). None if the owner
    switched it off."""
    c = customer(conn, customer_id, lock=True)
    if not c["referral_active"]:
        return None
    if c["referral_code"]:
        return c["referral_code"]
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    for _ in range(20):
        code = f"{_code_stem(c['full_name'])}-" + "".join(secrets.choice(alphabet) for _ in range(4))
        if not conn.execute("SELECT 1 FROM customers WHERE referral_code = %s", (code,)).fetchone():
            conn.execute("UPDATE customers SET referral_code = %s WHERE id = %s", (code, customer_id))
            return code
    raise RuntimeError("could not make a unique referral code")


def referral_url(code: str) -> str:
    return f"{get_settings().public_base_url}/?ref={code}"


def normalize_code(code: Optional[str]) -> Optional[str]:
    c = re.sub(r"\s+", "", (code or "")).upper()
    return c if c and CODE_RE.match(c) else None


def _digits(phone: Optional[str]) -> str:
    d = re.sub(r"\D", "", phone or "")
    return d[-10:] if len(d) >= 10 else d


def referral_check(conn: psycopg.Connection, code: Optional[str], *, email: str, phone: str
                   ) -> tuple[Optional[dict], Optional[str]]:
    """(the referrer, None) if this code gives this rider the friend's first-ride discount, else (None, why).
    The friend must be new to Celeste by email and by phone, and can't be the referrer."""
    norm = normalize_code(code)
    if not norm:
        return None, "That referral code isn't one we recognise." if (code or "").strip() else None
    row = conn.execute("SELECT * FROM customers WHERE referral_code = %s", (norm,)).fetchone()
    if not row or not row["referral_active"]:
        return None, "That referral code isn't active."
    referrer = customer(conn, resolve(conn, row["id"]))
    email = (email or "").strip().lower()
    digits = _digits(phone)
    family = _family(conn, referrer["id"])
    own_emails = {r["email"] for r in conn.execute("SELECT email FROM customers WHERE id = ANY(%s)",
                                                   (family,)).fetchall()}
    own_phones = {_digits(r["phone"]) for r in conn.execute(
        """SELECT phone FROM customers WHERE id = ANY(%(ids)s)
           UNION SELECT contact_phone FROM bookings WHERE customer_id = ANY(%(ids)s)""", {"ids": family}).fetchall()}
    if email in own_emails or (digits and digits in own_phones):
        return None, "A referral code is for friends: it can't be used on your own reservation."
    known = conn.execute("SELECT id FROM customers WHERE email = %s", (email,)).fetchone()
    ids = _family(conn, resolve(conn, known["id"])) if known else []
    taken = conn.execute(
        """SELECT 1 FROM bookings
           WHERE (lower(contact_email) = %(email)s OR customer_id = ANY(%(ids)s)
                  OR (%(digits)s <> '' AND right(regexp_replace(contact_phone, '\\D', '', 'g'), 10) = %(digits)s))
             AND (status = ANY(%(paid)s)
                  OR (status IN ('requested', 'payment_pending') AND (referral_cents > 0 OR referral_code IS NOT NULL)))
           LIMIT 1""", {"email": email, "ids": ids, "digits": digits, "paid": list(PAID_STATUSES)}).fetchone()
    if taken:
        return None, "The referral discount is for a first ride with us."
    return referrer, None


# ===================================================================== reserving
NO_ROOM_FOR_REFERRAL = ("Code {code} is valid, but the offer on this fare already takes off at least as much as a "
                        "friend's welcome, and offers don't add up, so the welcome takes nothing more off (it's for a "
                        "first ride, so it won't carry over). The friend who referred you still earns Stars when you "
                        "ride.")


@dataclass(frozen=True)
class Offer:
    """The Stars side of a reservation: the credits, and what to tell the rider."""
    credits: Credits
    referrer_id: Optional[uuid.UUID] = None
    referral_code: Optional[str] = None
    referral_note: Optional[str] = None       # why a code didn't apply
    balance: Optional[int] = None             # only when the email is verified on this device

    def view(self, terms: StarsTerms, *, verified: bool) -> dict:
        c = self.credits
        return {
            "fare_cents": c.fare_cents, "referral_cents": c.referral_cents, "amount_cents": c.amount_cents,
            "referral": {"applied": bool(self.referrer_id), "code": self.referral_code,
                         "message": self.referral_note or (
                             NO_ROOM_FOR_REFERRAL.format(code=self.referral_code)
                             if self.referrer_id and not c.referral_cents else None),
                         "label": "Friend's welcome" if c.referral_cents else None},
            "stars": {"used": c.stars, "cents": c.stars_cents, "label": terms.label(c.stars) if c.stars else None,
                      "available": c.stars_available if verified else None,
                      "available_label": terms.label(c.stars_available) if verified and c.stars_available else None,
                      "balance": self.balance if verified else None,
                      "balance_label": terms.label(self.balance) if verified and self.balance is not None else None,
                      "usable_from": terms.label(terms.spend_min_stars),
                      "why_not": terms.why_unusable(self.balance, c.fare_cents, c.referral_cents)
                      if verified and self.balance is not None else None},
            "verified": verified,
        }


def quote_prices(conn: psycopg.Connection, quote_id) -> tuple[Optional[int], int]:
    """A quote's regular price before any introductory offer, and the least a discount may leave: the cost floor
    a quote recorded while prices still had one, else 0 (prices have no floor now; quotes last 45 minutes, so a quote
    keeps the rules it was priced under)."""
    if not quote_id:
        return None, 0
    q = conn.execute("SELECT snapshot FROM quotes WHERE id = %s", (quote_id,)).fetchone()
    snap = (q or {}).get("snapshot") or {}
    return snap.get("list_cents"), int(snap.get("floor_cents") or 0)


def offer(conn: psycopg.Connection, *, fare_cents: int, email: str, phone: str, use_stars: bool,
          verified_customer=None, referral_code_given: Optional[str] = None, lock: bool = False,
          terms: Optional[StarsTerms] = None, sw: Optional[Switches] = None, list_cents: Optional[int] = None,
          floor_cents: int = 0) -> Offer:
    """What a reservation for this fare would be charged, with Stars and a referral as the server allows.
    The browser only asks ("use my Stars", a code); every amount is decided here. With lock=True (reserving,
    not previewing) the customer row is locked so two reservations can't spend the same Stars. list_cents and
    floor_cents come from the quote (see quote_prices): the referral doesn't stack on the introductory offer."""
    terms = terms or current(conn)
    sw = sw or switches(conn)
    referrer, note = (None, None)
    if sw.referrals and referral_code_given:
        referrer, note = referral_check(conn, referral_code_given, email=email, phone=phone)
    who = by_email(conn, email)
    verified = bool(who and verified_customer and str(who["id"]) == str(verified_customer))
    balance = None
    if verified:
        balance = customer(conn, who["id"], lock=lock)["stars_balance"]
    if use_stars and sw.spend and not verified and lock:
        raise Forbidden("Please confirm your email to use your Stars.", code="stars_unverified")
    credits = terms.credits(fare_cents, balance=balance or 0, use_stars=use_stars and sw.spend and verified,
                            referred=referrer is not None, list_cents=list_cents, floor_cents=floor_cents)
    return Offer(credits, referrer["id"] if referrer else None, normalize_code(referral_code_given) if referrer else None,
                 note, balance)


def on_reserved(conn: psycopg.Connection, b: dict, offer_: Offer, *, now: datetime) -> None:
    """Spend the Stars a new booking uses (inside bookings.create, after the booking row exists)."""
    if offer_.credits.stars:
        post(conn, b["customer_id"], "spent", -offer_.credits.stars, f"spend:{b['id']}", now=now, booking_id=b["id"],
             actor="customer", meta={"of": "spent", "cents": offer_.credits.stars_cents})


def reprice(conn: psycopg.Connection, b: dict, new_fare_cents: int, *, now: datetime) -> dict:
    """The owner changed a request's price before approving it. The friend's discount follows the new fare; Stars
    stay as the rider chose, less any that no longer fit (they go straight back). Returns the booking columns.
    The owner's price is the regular price now (no introductory offer on it)."""
    terms = current(conn)
    referral = 0
    if b["referral_cents"] or b.get("referral_code"):
        _, floor = quote_prices(conn, b.get("quote_id"))
        referral = terms.referral_discount(new_fare_cents, floor_cents=floor)
    stars = b["stars_spent"]
    if stars:
        balance = customer(conn, b["customer_id"], lock=True)["stars_balance"]
        fit = terms.usable(balance + stars, new_fare_cents, referral)
        keep = min(stars, fit)
        if keep < stars:
            post(conn, b["customer_id"], "returned", stars - keep, f"reprice:{b['id']}:{new_fare_cents}", now=now,
                 booking_id=b["id"], actor="admin", meta={"of": "reprice"},
                 note="Price changed before approval: Stars that no longer fit came back")
        stars = keep
    cents = terms.value_cents(stars)
    return {"fare_cents": new_fare_cents, "referral_cents": referral, "stars_spent": stars, "stars_cents": cents,
            "amount_cents": new_fare_cents - referral - cents}


def owner_offer(conn: psycopg.Connection, b: dict, terms: Optional[StarsTerms] = None) -> Optional[dict]:
    """What the owner could use of a rider's Stars on a request awaiting approval (None if nothing): for the
    approve form, before riders can use Stars themselves, or for a rider who asks by phone."""
    if b.get("is_test") or b.get("stars_spent"):
        return None
    terms = terms or current(conn)
    balance = customer(conn, b["customer_id"])["stars_balance"]
    stars = terms.usable(balance, b["fare_cents"], b["referral_cents"] or 0)
    return {"stars": stars, "label": terms.label(stars), "cents": terms.value_cents(stars),
            "balance_label": terms.label(balance)} if stars else None


def apply_by_owner(conn: psycopg.Connection, b: dict, *, fare_cents: int, referral_cents: int, now: datetime) -> dict:
    """The owner uses a rider's Stars on a request as they approve it: as many as the rules allow on this fare,
    spent now and returned like any other if the trip doesn't go ahead. Returns the booking columns to set, or {}."""
    if b.get("is_test") or b.get("stars_spent") or not switches(conn).on:
        return {}
    terms = current(conn)
    balance = customer(conn, b["customer_id"], lock=True)["stars_balance"]
    stars = terms.usable(balance, fare_cents, referral_cents)
    cents = terms.value_cents(stars)
    if not stars or not post(conn, b["customer_id"], "spent", -stars, f"spend:{b['id']}", now=now,
                             booking_id=b["id"], actor="admin", meta={"of": "spent", "cents": cents},
                             note="Used on approval"):
        return {}
    return {"stars_spent": stars, "stars_cents": cents, "amount_cents": fare_cents - referral_cents - cents}


def on_paid(conn: psycopg.Connection, b: dict, *, now: datetime) -> None:
    """A referred first ride is paid: from now on the referrer earns on this friend's rides (within the window)."""
    if not b.get("referral_code"):
        return
    row = conn.execute("SELECT id FROM customers WHERE referral_code = %s", (b["referral_code"],)).fetchone()
    if not row:
        return
    referrer = resolve(conn, row["id"])
    if str(referrer) == str(b["customer_id"]):
        return
    conn.execute("""UPDATE customers SET referred_by = %s, referred_at = %s
                    WHERE id = %s AND referred_by IS NULL""", (referrer, now, b["customer_id"]))


# ===================================================================== money back: Stars follow the money
def settle(conn: psycopg.Connection, b: dict, *, now: datetime, refunded_cents: Optional[int] = None,
           actor: str = "system") -> dict:
    """Bring a booking's Stars in line with its money. Safe to call any number of times: each correction is
    posted once, keyed by the level it brings the booking to.

    Unpaid and ended (expired, declined, cancelled): every Star spent comes back. Paid: spent Stars come back in
    proportion to the money refunded (refunded_cents, when given, is the refund just agreed and not yet recorded
    by Stripe). After completion, a refund also takes back earned and referral Stars in proportion, and a full
    refund takes back the welcome bonus. A take-back never goes below the balance the rider still has.
    """
    out = {"returned": 0, "reversed": 0}
    terms = current(conn)
    pay = _paid_payment(conn, b["id"])
    spent = b["stars_spent"] or 0
    if pay:
        refunded = max(pay["refunded_cents"], refunded_cents or 0)
        due_back = terms.share(spent, refunded, pay["amount_cents"])
    else:
        refunded = 0
        due_back = spent if b["status"] in ("expired", "declined", "cancelled") else 0
    back = due_back - _posted(conn, b["id"], "returned", "spent")
    if back > 0 and post(conn, b["customer_id"], "returned", back, f"return:{b['id']}:{due_back}", now=now,
                         booking_id=b["id"], actor=actor, meta={"of": "spent"}):
        out["returned"] = back
    if not pay:
        return out
    net_now = pay["amount_cents"] - refunded
    for part, key in (("earned", f"earn:{b['id']}"), ("referral", f"referral:{b['id']}")):
        row = _row(conn, key)
        if not row:
            continue
        net0 = int((row["meta"] or {}).get("net_cents") or pay["amount_cents"])
        target = row["stars"] - terms.share(row["stars"], net_now, net0)
        done = -_posted(conn, b["id"], "reversed", part)
        due = target - done
        if due > 0:
            have = customer(conn, row["customer_id"], lock=True)["stars_balance"]
            take = min(due, have)
            meta = {"of": part, "short": due - take} if take < due else {"of": part}
            if (row["meta"] or {}).get("friend"):
                meta["friend"] = row["meta"]["friend"]
            if take > 0 and post(conn, row["customer_id"], "reversed", -take, f"reverse:{part}:{b['id']}:{target}",
                                 now=now, booking_id=b["id"], actor=actor, meta=meta,
                                 note=None if take == due else f"{due - take} Stars could not be taken back"):
                out["reversed"] += take
    welcome = _row(conn, f"welcome:{b['id']}")
    if welcome and refunded >= pay["amount_cents"]:
        have = customer(conn, welcome["customer_id"], lock=True)["stars_balance"]
        take = min(welcome["stars"], have)
        if take > 0 and post(conn, welcome["customer_id"], "reversed", -take, f"reverse:welcome:{b['id']}", now=now,
                             booking_id=b["id"], actor=actor, meta={"of": "welcome"}):
            out["reversed"] += take
    return out


# ===================================================================== earning
def _referral_totals(conn: psycopg.Connection, referrer_id, friend_id, now: datetime) -> tuple[int, int]:
    """(Stars the referrer has from this friend, Stars from all friends in the last 12 months), net of take-backs."""
    r = conn.execute(
        """SELECT COALESCE(sum(stars) FILTER (WHERE meta->>'friend' = %(f)s), 0) AS friend,
                  COALESCE(sum(stars) FILTER (WHERE created_at > %(since)s), 0) AS year
           FROM stars_ledger WHERE customer_id = %(c)s
             AND (kind = 'referral' OR (kind = 'reversed' AND meta->>'of' = 'referral'))""",
        {"f": str(friend_id), "c": referrer_id, "since": add_months(now, -12)}).fetchone()
    return int(r["friend"]), int(r["year"])


def welcomes(conn: psycopg.Connection, customer_id) -> int:
    """How many welcome bonuses the rider holds (not taken back), across every email merged into them: two once
    the owner combines two emails that each had one."""
    return conn.execute(
        """SELECT count(*) FILTER (WHERE kind = 'welcome')
                - count(*) FILTER (WHERE kind = 'reversed' AND meta->>'of' = 'welcome') AS n
           FROM stars_ledger WHERE customer_id = ANY(%s)""", (_family(conn, customer_id),)).fetchone()["n"]


def _has_welcome(conn: psycopg.Connection, customer_id) -> bool:
    return welcomes(conn, customer_id) > 0


def on_completed(conn: psycopg.Connection, b: dict, *, now: datetime) -> Optional[dict]:
    """A paid trip is complete: the rider earns on what they actually paid, at the level their last 12 months
    of rides reached (this ride counts towards the next one); the first completed ride adds the welcome bonus;
    a referred friend's ride earns their referrer Stars, within the window and the caps. Test trips never earn.
    Returns what happened, for the thank-you email (None if nothing applies)."""
    if b.get("is_test"):
        return None
    sw = switches(conn)
    if not sw.on:
        return None
    pay = _paid_payment(conn, b["id"])
    if not pay:
        return None
    terms = current(conn)
    net = pay["amount_cents"] - pay["refunded_cents"]
    me = customer(conn, b["customer_id"], lock=True)
    tier = terms.tier_for(paid_in_window(conn, me["id"], terms, now, excluding=b["id"]))
    result = {"earned": 0, "welcome": 0, "tier": tier.name, "net_cents": net}
    stars = terms.earned(net, tier)
    if post(conn, me["id"], "earned", stars, f"earn:{b['id']}", now=now, booking_id=b["id"],
            meta={"rate": str(tier.stars_per_dollar), "tier": tier.name, "net_cents": net}):
        result["earned"] = stars
    elif _row(conn, f"earn:{b['id']}"):
        return None                                          # already handled: nothing new to say
    if terms.welcome_stars and net > 0 and not _has_welcome(conn, me["id"]):
        if post(conn, me["id"], "welcome", terms.welcome_stars, f"welcome:{b['id']}", now=now, booking_id=b["id"]):
            result["welcome"] = terms.welcome_stars
    if sw.referrals and me["referred_by"] and me["referred_at"] and net > 0:
        referrer = customer(conn, resolve(conn, me["referred_by"]), lock=True)
        if (referrer and referrer["referral_active"] and str(referrer["id"]) != str(me["id"])
                and now < add_months(me["referred_at"], terms.referrer_months)):
            from_friend, this_year = _referral_totals(conn, referrer["id"], me["id"], now)
            got = terms.referrer_stars(net, from_friend=from_friend, this_year=this_year)
            if got and post(conn, referrer["id"], "referral", got, f"referral:{b['id']}", now=now, booking_id=b["id"],
                            meta={"friend": str(me["id"]), "rate": str(terms.referrer_stars_per_dollar),
                                  "net_cents": net}):
                result["referrer"] = {"id": referrer["id"], "stars": got}
    return result


# ===================================================================== what the emails say
def confirmation(conn: psycopg.Connection, b: dict, *, now: datetime) -> Optional[dict]:
    """The Stars lines of a confirmation (to the booking email, so the balance may be shown)."""
    if b.get("is_test") or not switches(conn).on:
        return None
    from .notifications import my_stars_url
    terms = current(conn)
    c = customer(conn, b["customer_id"])
    tier = terms.tier_for(paid_in_window(conn, c["id"], terms, now, excluding=b["id"]))
    earn = terms.earned(b["amount_cents"], tier)
    return {"earn_label": terms.label(earn) if earn else None,
            "balance_label": terms.label(c["stars_balance"]) if c["stars_balance"] else None,
            "url": my_stars_url(c["id"], c["email"])}


def thank_you(conn: psycopg.Connection, b: dict, result: Optional[dict], *, now: datetime) -> Optional[dict]:
    """The Stars part of the after-ride thank-you: what this ride earned, the balance and status, and the
    rider's referral link (while referrals are on)."""
    if not result:
        return None
    from .notifications import my_stars_url
    terms = current(conn)
    sw = switches(conn)
    st = standing(conn, b["customer_id"], now, terms)
    got = result["earned"] + result["welcome"]
    lines = []
    if result["earned"]:
        lines.append(f"This trip earned you {terms.label(result['earned'])}.")
    if result["welcome"]:
        lines.append(f"Welcome to {terms.name}: {terms.label(result['welcome'])} are on us after your first ride.")
    lines.append(f"Your balance: {st['balance_label']}. Status: {st['tier']} ({st['tier_rate']} back).")
    if st["next"]:
        lines.append(f"{dollars(st['next']['to_go_cents'])} more in rides over the next "
                     f"{terms.status_window_months} months reaches {st['next']['name']} ({st['next']['rate']} back).")
    if st["usable"] and sw.spend:
        lines.append("You can use your Stars the next time you reserve.")
    lines.append(f"Your Stars: {my_stars_url(st['customer_id'], st['email'])}")
    out = {"lines": lines, "earned_label": terms.label(got) if got else None}
    if sw.referrals:
        code = referral_code(conn, b["customer_id"])
        if code:
            out.update(referral_url=referral_url(code), referral_line=terms.referral_line())
    return out


# ===================================================================== verification
def code_hash(email: str, code: str) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, f"stars-code:{email.strip().lower()}:{code}".encode(), hashlib.sha256).hexdigest()


def new_code(conn: psycopg.Connection, email: str, *, now: datetime) -> Optional[str]:
    """A six-digit code for this email, or None (nothing is sent) if the email has no Stars account or has had
    too many codes lately. The browser is told the same thing either way."""
    email = (email or "").strip().lower()
    who = by_email(conn, email)
    if not who:
        return None
    n, window = CODES_PER_WINDOW
    recent = conn.execute("SELECT count(*) AS n FROM stars_codes WHERE email = %s AND created_at > %s",
                          (email, now - window)).fetchone()["n"]
    if recent >= n:
        return None
    code = f"{secrets.randbelow(10**6):06d}"
    conn.execute("""INSERT INTO stars_codes (email, code_hash, created_at, expires_at)
                    VALUES (%s, %s, %s, %s)""",
                 (email, code_hash(email, code), now, now + timedelta(minutes=data.STARS["code_minutes"])))
    return code


def check_code(conn: psycopg.Connection, email: str, code: str, *, now: datetime) -> tuple[str, Optional[str]]:
    """("ok", customer id) once the code matches; otherwise ("expired" | "locked" | "wrong", None).
    A wrong try is counted (the caller commits it); a code works once."""
    email = (email or "").strip().lower()
    row = conn.execute("""SELECT * FROM stars_codes WHERE email = %s AND used_at IS NULL AND expires_at > %s
                          ORDER BY created_at DESC LIMIT 1 FOR UPDATE""", (email, now)).fetchone()
    if not row:
        return "expired", None
    if row["attempts"] >= CODE_ATTEMPTS:
        return "locked", None
    if not hmac.compare_digest(row["code_hash"], code_hash(email, re.sub(r"\D", "", code or ""))):
        conn.execute("UPDATE stars_codes SET attempts = attempts + 1 WHERE id = %s", (row["id"],))
        return ("locked" if row["attempts"] + 1 >= CODE_ATTEMPTS else "wrong"), None
    conn.execute("UPDATE stars_codes SET used_at = %s WHERE id = %s", (now, row["id"]))
    who = by_email(conn, email)
    return ("ok", str(who["id"])) if who else ("expired", None)


# ===================================================================== the owner's tools
NO_SUCH_CUSTOMER = "No customer with that id."


def adjust(conn: psycopg.Connection, customer_id, stars: int, reason: str, *, now: datetime) -> None:
    """The owner adds (or takes away) Stars, with a reason the rider can read. A take-away can't go below zero."""
    reason = " ".join((reason or "").split())
    if not reason:
        raise RewardsError("Give a reason: the rider sees it beside the adjustment.")
    if not stars:
        raise RewardsError("Enter how many Stars to add (or a minus number to take away).")
    if abs(stars) > 1_000_000:
        raise RewardsError("That's more Stars than one adjustment allows.")
    c = customer(conn, customer_id, lock=True)
    if not c:
        raise RewardsError(NO_SUCH_CUSTOMER)
    if c["merged_into"]:
        raise RewardsError("This email was merged into another: adjust that one instead.")
    if c["stars_balance"] + stars < 0:
        raise RewardsError(f"The balance is {c['stars_balance']:,} Stars, so at most {c['stars_balance']:,} can be "
                           "taken away.")
    post(conn, customer_id, "adjusted", stars, f"adjust:{customer_id}:{uuid.uuid4().hex}", now=now, actor="admin",
         note=reason)


def merge(conn: psycopg.Connection, keep_id, other_id, *, now: datetime) -> int:
    """Combine two emails' Stars (a work and a personal email): the other's balance moves across, its trips count
    towards this rider's level, and future reservations with either email collect Stars here. Returns the Stars
    moved."""
    if str(keep_id) == str(other_id):
        raise RewardsError("Choose two different customers to merge.")
    first, second = sorted([str(keep_id), str(other_id)])            # lock in a fixed order: no deadlock
    customer(conn, first, lock=True), customer(conn, second, lock=True)
    keep, other = customer(conn, keep_id), customer(conn, other_id)
    if not keep or not other:
        raise RewardsError(NO_SUCH_CUSTOMER)
    if keep["merged_into"] or other["merged_into"]:
        raise RewardsError("One of these emails is already merged into another customer.")
    moved = other["stars_balance"]
    tag = uuid.uuid4().hex[:12]
    if moved:
        post(conn, other_id, "merged", -moved, f"merge-out:{other_id}:{tag}", now=now, actor="admin",
             note=f"Moved to {keep['email']}", meta={"to": str(keep_id)})
        post(conn, keep_id, "merged", moved, f"merge-in:{keep_id}:{tag}", now=now, actor="admin",
             note=f"Moved from {other['email']}", meta={"from": str(other_id)})
    conn.execute("UPDATE bookings SET customer_id = %s WHERE customer_id = %s", (keep_id, other_id))
    conn.execute("UPDATE customers SET merged_into = %s, updated_at = %s WHERE id = %s", (keep_id, now, other_id))
    conn.execute("UPDATE customers SET merged_into = %s WHERE merged_into = %s", (keep_id, other_id))
    conn.execute("UPDATE customers SET referred_by = %s WHERE referred_by = %s AND id <> %s",
                 (keep_id, other_id, keep_id))
    if not keep["referred_by"] and other["referred_by"] and str(other["referred_by"]) != str(keep_id):
        conn.execute("UPDATE customers SET referred_by = %s, referred_at = %s WHERE id = %s",
                     (other["referred_by"], other["referred_at"], keep_id))
    return moved


def change_email(conn: psycopg.Connection, customer_id, new_email: str, *, now: datetime) -> None:
    """The owner corrects a rider's email; the Stars stay with the rider. If the new email already has an
    account, merge the two instead."""
    new_email = (new_email or "").strip().lower()
    if not re.match(r"^[^\s@]{1,64}@[^\s@]{1,190}\.[A-Za-z]{2,24}$", new_email):
        raise RewardsError("Enter a valid email address.")
    if conn.execute("SELECT 1 FROM customers WHERE email = %s AND id <> %s", (new_email, customer_id)).fetchone():
        raise RewardsError("That email already has its own account: merge the two instead.")
    conn.execute("UPDATE customers SET email = %s, updated_at = %s WHERE id = %s", (new_email, now, customer_id))


def set_code_active(conn: psycopg.Connection, customer_id, active: bool) -> None:
    conn.execute("UPDATE customers SET referral_active = %s WHERE id = %s", (active, customer_id))


# ===================================================================== programme totals
def totals(conn: psycopg.Connection, now: datetime, days: int = 90) -> dict:
    """Outstanding Stars (money owed, in dollars), what was issued, used and expired, and what the programme cost
    as a share of revenue over the last `days` days."""
    terms = current(conn)
    since = now - timedelta(days=days)
    out = conn.execute("""SELECT COALESCE(sum(stars_balance), 0) AS stars, count(*) FILTER (WHERE stars_balance > 0) AS holders
                          FROM customers WHERE merged_into IS NULL""").fetchone()
    k = conn.execute(
        """SELECT kind, COALESCE(sum(stars), 0) AS all_time,
                  COALESCE(sum(stars) FILTER (WHERE created_at > %s), 0) AS recent
           FROM stars_ledger GROUP BY kind""", (since,)).fetchall()
    by = {r["kind"]: r for r in k}

    def get(kind, col="all_time"):
        return int(by[kind][col]) if kind in by else 0

    issued = {col: get("earned", col) + get("welcome", col) + get("referral", col) + get("reversed", col)
              + max(0, get("adjusted", col)) for col in ("all_time", "recent")}
    rev = conn.execute(
        """SELECT COALESCE(sum(p.amount_cents - p.refunded_cents), 0) AS revenue,
                  COALESCE(sum(b.referral_cents), 0) AS referral
           FROM bookings b JOIN payments p ON p.booking_id = b.id
                AND p.status IN ('paid', 'partially_refunded', 'refunded')
           WHERE NOT b.is_test AND p.paid_at > %s""", (since,)).fetchone()
    cost_cents = terms.value_cents(issued["recent"]) + int(rev["referral"])
    referred = conn.execute("SELECT count(*) AS n FROM customers WHERE referred_by IS NOT NULL").fetchone()["n"]
    return {
        "outstanding": int(out["stars"]), "outstanding_cents": terms.value_cents(int(out["stars"])),
        "holders": int(out["holders"]),
        "issued": issued, "spent": {c: -get("spent", c) - get("returned", c) for c in ("all_time", "recent")},
        "expired": {c: -get("expired", c) for c in ("all_time", "recent")},
        "revenue_cents": int(rev["revenue"]), "referral_cents": int(rev["referral"]), "cost_cents": cost_cents,
        "cost_percent": round(100 * cost_cents / rev["revenue"], 1) if rev["revenue"] else None,
        "referred": int(referred), "days": days,
    }


def recent(conn: psycopg.Connection, limit: int = 15) -> list[dict]:
    rows = conn.execute(
        """SELECT l.*, c.email, b.ref FROM stars_ledger l JOIN customers c ON c.id = l.customer_id
           LEFT JOIN bookings b ON b.id = l.booking_id ORDER BY l.created_at DESC, l.id DESC LIMIT %s""",
        (limit,)).fetchall()
    return [{**r, "words": describe(r)} for r in rows]


def search(conn: psycopg.Connection, q: str, limit: int = 20) -> list[dict]:
    q = (q or "").strip()
    if not q:
        return conn.execute(
            """SELECT * FROM customers WHERE merged_into IS NULL
               ORDER BY stars_balance DESC, updated_at DESC LIMIT %s""", (limit,)).fetchall()
    like = f"%{q.lower()}%"
    digits = re.sub(r"\D", "", q)
    return conn.execute(
        """SELECT * FROM customers
           WHERE lower(email) LIKE %(like)s OR lower(full_name) LIKE %(like)s OR upper(COALESCE(referral_code, '')) = %(code)s
              OR (%(digits)s <> '' AND length(%(digits)s) >= 4
                  AND regexp_replace(phone, '\\D', '', 'g') LIKE '%%' || %(digits)s || '%%')
           ORDER BY merged_into NULLS FIRST, stars_balance DESC LIMIT %(n)s""",
        {"like": like, "code": q.upper(), "digits": digits, "n": limit}).fetchall()


# ===================================================================== the daily job
def claim_day(conn: psycopg.Connection, name: str, now: datetime) -> bool:
    """True the first time a job asks on a New York calendar day (in the caller's transaction)."""
    day: date = now.astimezone(LOCAL_TZ).date()
    return conn.execute("INSERT INTO job_runs (name, run_on, ran_at) VALUES (%s, %s, %s) "
                        "ON CONFLICT DO NOTHING RETURNING name", (name, day, now)).fetchone() is not None


def expiry_due(conn: psycopg.Connection, now: datetime) -> list[dict]:
    """Balances with a reminder or an expiry due (with the dates), for the daily job and the owner."""
    terms = current(conn)
    rows = conn.execute(
        """SELECT c.* FROM customers c WHERE c.stars_balance > 0 AND c.merged_into IS NULL
             AND NOT EXISTS (SELECT 1 FROM bookings b WHERE b.customer_id = c.id
                             AND b.status IN ('confirmed', 'en_route', 'arrived', 'in_vehicle'))""").fetchall()
    out = []
    for c in rows:
        anchor = last_activity(conn, c["id"])
        if not anchor:
            continue
        key = f"stars_reminder:{c['id']}:{anchor:%Y%m%d%H%M}"
        sent = conn.execute("SELECT created_at FROM outbox WHERE dedupe_key = %s", (key,)).fetchone()
        expires = terms.expires_at(anchor)
        if sent:
            expires = max(expires, sent["created_at"] + timedelta(days=terms.reminder_days))
            if now >= expires:
                out.append({"customer": c, "action": "expire", "anchor": anchor, "expires_at": expires})
        elif now >= terms.reminder_at(anchor):
            out.append({"customer": c, "action": "remind", "anchor": anchor, "reminder_key": key,
                        "expires_at": max(expires, now + timedelta(days=terms.reminder_days))})
    return out


def daily(conn: psycopg.Connection, now: datetime, *, force: bool = False) -> dict:
    """Once a day (the minute sweep calls this; it acts on the first call of each New York day): remind riders
    whose Stars expire soon, and expire balances whose reminder went at least reminder_days ago. Nothing expires
    while the programme is off, or while the rider has a paid trip still to come."""
    from . import notifications
    done = {"reminded": 0, "expired": 0}
    if not force and not claim_day(conn, "stars_daily", now):
        return done
    if not switches(conn).on:
        return done
    terms = current(conn)
    for item in expiry_due(conn, now):
        c = customer(conn, item["customer"]["id"], lock=True)
        if item["action"] == "remind":
            notifications.enqueue_customer(conn, "stars_expiry_reminder", c, dedupe=item["reminder_key"], now=now,
                                           balance_label=terms.label(c["stars_balance"]), expires_at=item["expires_at"])
            done["reminded"] += 1
        elif c["stars_balance"] > 0 and post(
                conn, c["id"], "expired", -c["stars_balance"], f"expire:{c['id']}:{item['anchor']:%Y%m%d%H%M}", now=now,
                note=f"{terms.expiry_months} months without a completed ride"):
            done["expired"] += 1
    return done
