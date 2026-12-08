"""The owner's Celeste Stars section (/admin/stars): switches, the numbers, the rules editor, and each rider's
Stars — lookup, adjustments, merging two emails, correcting an email, and referral codes.

The rules editor is driven by EDITOR below: each row names a setting in data.STARS["settings"], how the owner
types it, and the words beside it. A new setting needs a row here and nothing else on this page.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

import data
from ..db import tx
from ..domain.rewards import MAX_TIERS, RewardsError, StarsTerms, dollars, tiers_from_rows
from ..services import rewards
from .deps import TEMPLATES, clock, require_admin

router = APIRouter(prefix="/admin/stars", tags=["admin"], dependencies=[Depends(require_admin)])
NO_STORE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "same-origin"}

# What each switch does, in the owner's words.
SWITCH_HELP = {
    rewards.STARS_ON: "Riders earn Stars on completed, paid trips and see them in emails, on their trip page and on "
                      "My Stars. Off: nothing about Stars appears anywhere and nothing is earned; balances are kept.",
    rewards.SPEND_ON: "Riders can use Stars in the reservation card, after confirming their email. Keep off until "
                      "your lawyer has reviewed the programme terms. You can still use a rider's Stars by hand "
                      "when you approve a request.",
    rewards.REFERRALS_ON: "Riders get a link to share, friends get a first-ride discount, and the referrer earns Stars "
                          "on what the friend pays. Keep off until the lawyer review.",
}

# The rules editor, section by section: (setting, label, help, kind). kind says how it is typed:
# stars / months / days / percent = a whole number, dollars = stored in cents, rate = Stars per $1 (2 decimals),
# yesno = a tick box.
EDITOR = [
    ("Earning", [
        ("welcome_stars", "Welcome bonus (Stars)", "Added once, after a rider's first completed ride.", "stars"),
        ("status_window_months", "Status counts the last (months)",
         "A rider's level comes from what they paid for completed trips in this many months.", "months"),
    ]),
    ("Using Stars", [
        ("spend_min_stars", "Stars needed before they can be used", "Must be a whole number of steps.", "stars"),
        ("spend_step_stars", "Used in steps of (Stars)", "100 Stars is $5.", "stars"),
        ("spend_max_percent", "Most of a fare Stars may pay (%)", "Keeps a real card payment on every ride.",
         "percent"),
        ("spend_below_min_fare", "Stars may take a fare below the minimum fare",
         f"The minimum fare is {dollars(data.PRICING['min_fare_cents'])}.", "yesno"),
    ]),
    ("Referrals", [
        ("friend_percent", "Friend's first ride: % off", "", "percent"),
        ("friend_max_cents", "Friend's first ride: most off ($)", "", "dollars"),
        ("referrer_stars_per_dollar", "Referrer earns (Stars per $1 the friend pays)", "", "rate"),
        ("referrer_months", "…during the friend's first (months)", "", "months"),
        ("referrer_cap_per_friend", "Most Stars per friend", "5,000 Stars is $250.", "stars"),
        ("referrer_cap_per_year", "Most Stars a year, all friends", "Limits the cost if a code is posted publicly.",
         "stars"),
    ]),
    ("Keeping Stars", [
        ("expiry_months", "Stars expire after (months without a completed ride)", "", "months"),
        ("reminder_days", "Reminder email before they expire (days)", "", "days"),
    ]),
]
FIELDS = {key: (label, kind) for _, rows in EDITOR for key, label, _, kind in rows}


# ------------------------------------------------------------------ helpers
def _go(path: str = "/admin/stars", msg: str = "", error: bool = False) -> RedirectResponse:
    q = f"?{'err' if error else 'msg'}={quote(msg)}" if msg else ""
    return RedirectResponse(path + q, status_code=303, headers=NO_STORE)


def _shown(terms: StarsTerms) -> dict[str, str]:
    """The settings as the editor shows them (dollars for cents)."""
    s = terms.settings()
    out = {}
    for key, (_, kind) in FIELDS.items():
        v = s[key]
        out[key] = (f"{v / 100:g}" if kind == "dollars" else "on" if kind == "yesno" and v else
                    "" if kind == "yesno" else str(v))
    return out


def _tier_rows(terms: StarsTerms) -> list[tuple[str, str, str, str]]:
    return [(t.name, f"{t.min_spend_cents / 100:g}", f"{t.stars_per_dollar.normalize():f}", t.perks)
            for t in terms.tiers]


def _parse(form) -> tuple[dict, dict[str, str], list[tuple]]:
    """The editor's form → (settings to build, the values as typed, the level rows as typed). Raises
    RewardsError, worded for the owner, for anything that isn't a number where one is needed."""
    typed = {key: (form.get(key) or "").strip() for key in FIELDS}
    rows = [tuple((form.get(f"tier_{f}_{i}") or "").strip() for f in ("name", "spend", "rate", "perks"))
            for i in range(MAX_TIERS)]
    settings: dict = {"tiers": tiers_from_rows(rows)}
    for key, (label, kind) in FIELDS.items():
        raw = typed[key].replace(",", "").lstrip("$").rstrip("%")
        if kind == "yesno":
            settings[key] = typed[key] == "on"
        elif kind == "rate":
            settings[key] = raw or "0"
        elif kind == "dollars":
            try:
                settings[key] = int((Decimal(raw or "0") * 100).to_integral_value())
            except InvalidOperation:
                raise RewardsError(f"{label}: write an amount in dollars, such as 50.")
        else:
            if not raw.isdigit():
                raise RewardsError(f"{label}: use a whole number.")
            settings[key] = int(raw)
    return settings, typed, rows


def _page(request: Request, now: datetime, *, typed=None, rows=None, preview: Optional[StarsTerms] = None,
          err: Optional[str] = None, status_code: int = 200):
    q = (request.query_params.get("q") or "").strip()
    with tx() as conn:
        terms, sw, raw = rewards.current(conn), rewards.switches(conn), rewards.raw_switches(conn)
        numbers = rewards.totals(conn, now)
        found = rewards.search(conn, q)
        recent = rewards.recent(conn)
        hist = rewards.history(conn)
    tier_rows = list(rows if rows is not None else _tier_rows(terms))
    tier_rows += [("", "", "", "")] * (MAX_TIERS - len(tier_rows))
    shown = preview or terms
    return TEMPLATES.TemplateResponse(request, "admin_stars.html", {
        "terms": terms, "sw": sw, "raw": raw, "switches": rewards.SWITCHES, "switch_help": SWITCH_HELP,
        "numbers": numbers, "found": found, "q": q, "recent": recent, "history": hist,
        "editor": EDITOR, "values": typed or _shown(terms), "tier_rows": tier_rows, "max_tiers": MAX_TIERS,
        "preview": preview, "shown": shown, "example": shown.example(),
        "msg": request.query_params.get("msg"), "err": err or request.query_params.get("err"),
    }, status_code=status_code, headers=NO_STORE)


# ------------------------------------------------------------------ the programme
@router.get("", response_class=HTMLResponse)
def stars_home(request: Request, now: datetime = Depends(clock)):
    return _page(request, now)


@router.post("/switch")
def switch(key: str = Form(...), on: str = Form(...)):
    if key not in rewards.SWITCHES:
        return _go(msg="Unknown switch.", error=True)
    with tx() as conn:
        rewards.set_switch(conn, key, on == "on")
    name = rewards.SWITCHES[key]
    return _go(msg=f"{name} is {'on' if on == 'on' else 'off'}.")


@router.post("/settings", response_class=HTMLResponse)
async def save_settings(request: Request, now: datetime = Depends(clock)):
    form = await request.form()
    try:
        settings, typed, rows = _parse(form)
        draft = rewards.build("preview", settings)
    except RewardsError as e:
        typed = {key: (form.get(key) or "").strip() for key in FIELDS}
        rows = [tuple((form.get(f"tier_{f}_{i}") or "").strip() for f in ("name", "spend", "rate", "perks"))
                for i in range(MAX_TIERS)]
        return _page(request, now, typed=typed, rows=rows, err=str(e), status_code=422)
    if form.get("action") != "save":
        return _page(request, now, typed=_shown(draft), rows=_tier_rows(draft), preview=draft)
    with tx() as conn:
        saved, changed = rewards.save(conn, settings, now=now)
    return _go(msg=f"Saved (version {saved.version}). The new rules apply from now on; Stars already earned or "
                   "used stay as they are." if changed else "No change: these rules are already in force.")


# ------------------------------------------------------------------ one rider
def _customer_or_none(conn, customer_id) -> Optional[dict]:
    return conn.execute("SELECT * FROM customers WHERE id = %s", (customer_id,)).fetchone()


@router.get("/customers/{customer_id}", response_class=HTMLResponse)
def customer_page(request: Request, customer_id: uuid.UUID, now: datetime = Depends(clock)):
    with tx() as conn:
        c = _customer_or_none(conn, customer_id)
        if not c:
            return _go(msg="No customer with that id.", error=True)
        terms, sw = rewards.current(conn), rewards.switches(conn)
        me = rewards.standing(conn, c["id"], now, terms)
        ledger = rewards.activity(conn, c["id"], limit=200)
        family = rewards._family(conn, c["id"])
        trips = conn.execute(
            """SELECT id, ref, pickup_at, status, fare_cents, referral_cents, stars_spent, stars_cents, amount_cents,
                      is_test FROM bookings WHERE customer_id = ANY(%s) ORDER BY pickup_at DESC LIMIT 25""",
            (family,)).fetchall()
        merged_from = conn.execute("SELECT id, email FROM customers WHERE merged_into = %s ORDER BY email",
                                   (c["id"],)).fetchall()
        kept = _customer_or_none(conn, c["merged_into"]) if c["merged_into"] else None
        referrer = _customer_or_none(conn, c["referred_by"]) if c["referred_by"] else None
        friends = []
        for f in conn.execute("SELECT id, email, full_name, referred_at FROM customers WHERE referred_by = %s "
                              "ORDER BY referred_at DESC NULLS LAST", (c["id"],)).fetchall():
            from_friend, _ = rewards._referral_totals(conn, c["id"], f["id"], now)
            friends.append({**f, "stars": from_friend, "label": terms.label(from_friend)})
        code = c["referral_code"]
        url = rewards.referral_url(code) if code else None
    return TEMPLATES.TemplateResponse(request, "admin_stars_customer.html", {
        "c": c, "me": me, "terms": terms, "sw": sw, "ledger": ledger, "trips": trips, "merged_from": merged_from,
        "kept": kept, "referrer": referrer, "friends": friends, "code": code, "code_url": url,
        "msg": request.query_params.get("msg"), "err": request.query_params.get("err"),
    }, headers=NO_STORE)


def _here(customer_id) -> str:
    return f"/admin/stars/customers/{customer_id}"


@router.post("/customers/{customer_id}/adjust")
def adjust(customer_id: uuid.UUID, stars: str = Form(...), reason: str = Form(""), now: datetime = Depends(clock)):
    try:
        n = int(stars.replace(",", "").replace(" ", "").replace("+", ""))
    except ValueError:
        return _go(_here(customer_id), "Enter a whole number of Stars, such as 500 or -500.", error=True)
    try:
        with tx() as conn:
            rewards.adjust(conn, customer_id, n, reason, now=now)
            terms = rewards.current(conn)
    except RewardsError as e:
        return _go(_here(customer_id), str(e), error=True)
    return _go(_here(customer_id), f"{'Added' if n > 0 else 'Took away'} {terms.label(abs(n))}.")


@router.post("/customers/{customer_id}/merge")
def merge(customer_id: uuid.UUID, other_email: str = Form(...), now: datetime = Depends(clock)):
    try:
        with tx() as conn:
            other = rewards.by_email(conn, other_email)
            if not other:
                raise RewardsError("No customer has that email.")
            if other["merged_into"]:
                raise RewardsError("That email is already merged into another customer.")
            moved = rewards.merge(conn, customer_id, other["id"], now=now)
            terms = rewards.current(conn)
            twice = rewards.welcomes(conn, customer_id) > 1
    except RewardsError as e:
        return _go(_here(customer_id), str(e), error=True)
    # the welcome bonus is once per rider, but each email was a rider until now: say so, and the owner decides
    return _go(_here(customer_id), f"Combined with {other['email']}: {terms.label(moved)} moved here, and future "
                                   "reservations with that email collect Stars here."
               + (" Both emails had earned the welcome bonus, so this rider now has two; to keep one per person, "
                  "take one away under Add or Take Away Stars." if twice else ""))


@router.post("/customers/{customer_id}/email")
def change_email(customer_id: uuid.UUID, new_email: str = Form(...), now: datetime = Depends(clock)):
    try:
        with tx() as conn:
            rewards.change_email(conn, customer_id, new_email, now=now)
    except RewardsError as e:
        return _go(_here(customer_id), str(e), error=True)
    return _go(_here(customer_id), "Email changed. Devices signed in with the old email must sign in again.")


@router.post("/customers/{customer_id}/code")
def referral_code(customer_id: uuid.UUID, active: str = Form(...)):
    with tx() as conn:
        rewards.set_code_active(conn, customer_id, active == "on")
    return _go(_here(customer_id), "Referral code switched on." if active == "on" else
               "Referral code switched off: it no longer gives a discount or earns Stars.")
