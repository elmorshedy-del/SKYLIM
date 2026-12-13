"""Celeste Stars for riders: the programme page, "My Stars", and the calls the reservation card and trip page make.

There are no passwords. A rider proves an email is theirs by opening a "My Stars" link sent to it (every Stars
email carries one) or, when using Stars on a new device, by typing a six-digit code sent to it. Either leaves a
signed, HttpOnly pass on the device (security.STARS_COOKIE). A balance is shown only to a device holding a pass
for that email, and nothing here says whether an email has Stars before then.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from markupsafe import Markup
from pydantic import Field, field_validator

import data
from marketing import images
from ..config import get_settings
from ..db import tx
from ..errors import Invalid, NotFound, Unavailable
from ..security import STARS_COOKIE, make_stars_token, read_stars_token
from ..services import bookings, notifications, rewards
from .deps import TEMPLATES, clock, rate_limit
from .public_api import Strict, _valid_email

router = APIRouter(tags=["stars"])

PRIVATE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "strict-origin"}
LINKS_PER_WINDOW = (3, timedelta(minutes=15))
SENT = "If this email has Stars with us, we've sent it {what}. It can take a minute to arrive."
CODE_ERRORS = {"wrong": "That code isn't right. Check the email and try again.",
               "locked": "Too many tries. Ask for a new code.",
               "expired": "This code has expired. Ask for a new one."}


# ------------------------------------------------------------------ the device pass
def device_pass(request: Request) -> Optional[tuple[str, str]]:
    """(customer id, email) this device has verified, or None."""
    return read_stars_token(request.cookies.get(STARS_COOKIE), "pass")


def verified_customer(conn, request: Request, email: Optional[str] = None) -> Optional[str]:
    """The customer whose Stars this device may use and see (for this email, if given): the pass must still match
    the account, after any merge or change of email the owner has made."""
    p = device_pass(request)
    if not p:
        return None
    cid, pass_email = p
    if email and email.strip().lower() != pass_email:
        return None
    who = rewards.by_email(conn, pass_email)
    if not who or str(who["id"]) != str(rewards.resolve(conn, cid)):
        return None
    return str(who["id"])


def set_pass(resp: Response, customer_id, email: str) -> Response:
    days = data.STARS["pass_days"]
    resp.set_cookie(STARS_COOKIE, make_stars_token("pass", customer_id, email, days * 86400), max_age=days * 86400,
                    httponly=True, secure=get_settings().cookie_secure, samesite="lax", path="/")
    return resp


def _private(resp: Response) -> Response:
    resp.headers.update(PRIVATE)
    return resp


def _json(payload: dict, status_code: int = 200) -> Response:
    return _private(JSONResponse(payload, status_code=status_code))


def _not_found(request: Request) -> Response:
    return _private(TEMPLATES.TemplateResponse(request, "error.html", {"message": "Page Not Found."}, status_code=404))


# ------------------------------------------------------------------ pages
def faqs(terms, sw: rewards.Switches) -> list[tuple[str, str]]:
    """data.STARS["faqs"] with the live settings filled in; a question about spending or referrals only while
    that is switched on."""
    words = terms.words()
    shown = {None: True, "spend": sw.spend, "referrals": sw.referrals}
    return [(f["q"], f["a"].format(**words)) for f in data.STARS["faqs"] if shown.get(f.get("when"), False)]


@router.get("/stars", response_class=HTMLResponse, include_in_schema=False)
def programme(request: Request):
    terms, sw = rewards.cached()
    if not sw.on:
        return _not_found(request)
    return TEMPLATES.TemplateResponse(request, "stars.html", {
        "terms": terms, "sw": sw, "faqs": faqs(terms, sw), "title": terms.name,
        "photo": Markup(images.img("stars", priority=True))},       # the draft's invitation, as on the home page
        headers={"Cache-Control": "public, max-age=300"})


@router.get("/stars/me", response_class=HTMLResponse, include_in_schema=False)
def my_stars(request: Request, t: Optional[str] = None, now: datetime = Depends(clock)):
    terms, sw = rewards.cached()
    if not sw.on:
        return _not_found(request)
    if t:                                   # an emailed link: verify this device, then drop the token from the URL
        who = read_stars_token(t, "link")
        if who:
            return _private(set_pass(RedirectResponse("/stars/me", status_code=303), *who))
        return _private(TEMPLATES.TemplateResponse(request, "stars_me.html", {
            "terms": terms, "sw": sw, "expired_link": True, "me": None}))
    me = None
    with tx() as conn:
        cid = verified_customer(conn, request)
        if cid:
            me = rewards.standing(conn, cid, now, terms)
            me["activity"] = rewards.activity(conn, cid)
            code = rewards.referral_code(conn, cid) if sw.referrals else None
            me["referral_url"] = rewards.referral_url(code) if code else None
    return _private(TEMPLATES.TemplateResponse(request, "stars_me.html", {
        "terms": terms, "sw": sw, "me": me, "expired_link": False}))


# ------------------------------------------------------------------ API
class PreviewIn(Strict):
    quote_id: uuid.UUID
    email: str = Field(max_length=254)
    phone: Optional[str] = Field(default=None, max_length=25)
    use_stars: bool = False
    referral_code: Optional[str] = Field(default=None, max_length=40)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _valid_email(v)


class EmailIn(Strict):
    email: str = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _valid_email(v)


class VerifyIn(EmailIn):
    code: str = Field(min_length=6, max_length=12, pattern=r"^[\d\s-]+$")


class LinkIn(Strict):
    email: Optional[str] = Field(default=None, max_length=254)
    trip_token: Optional[str] = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def _email(cls, v: Optional[str]) -> Optional[str]:
        return _valid_email(v) if v else None


@router.post("/api/stars/preview", dependencies=[rate_limit("stars_preview", 60)])
def preview(body: PreviewIn, request: Request, now: datetime = Depends(clock)):
    """What this reservation would cost with Stars and a referral code, as the server will charge it."""
    with tx() as conn:
        sw = rewards.switches(conn)
        if not sw.on:
            return _json({"on": False})
        terms = rewards.current(conn)
        q = conn.execute("SELECT * FROM quotes WHERE id = %s", (body.quote_id,)).fetchone()
        if not q or q["amount_cents"] is None:
            raise NotFound("Quote not found — please price the trip again.")
        cid = verified_customer(conn, request, body.email)
        snap = q["snapshot"] or {}
        offer = rewards.offer(conn, fare_cents=q["amount_cents"], email=body.email, phone=body.phone or "",
                              use_stars=body.use_stars, verified_customer=cid,
                              referral_code_given=body.referral_code, terms=terms, sw=sw,
                              list_cents=snap.get("list_cents"), floor_cents=int(snap.get("floor_cents") or 0))
    return _json({"on": True, "spend": sw.spend, "referrals": sw.referrals, "name": terms.name,
                  "needs_code": bool(body.use_stars and sw.spend and not cid), **offer.view(terms, verified=bool(cid))})


@router.post("/api/stars/code", dependencies=[rate_limit("stars_code", 5)])
def send_code(body: EmailIn, now: datetime = Depends(clock)):
    """Email a six-digit code, if this email has a Stars account. The answer is the same either way."""
    key = None
    with tx() as conn:
        sw = rewards.switches(conn)
        if not sw.spend:
            raise Unavailable("Stars can't be used online at the moment.")
        code = rewards.new_code(conn, body.email, now=now)
        if code:
            who = rewards.by_email(conn, body.email)
            key = f"stars_code:{body.email}:{secrets.token_hex(6)}"
            notifications.enqueue_customer(conn, "stars_code", {**who, "email": body.email}, dedupe=key, now=now,
                                           code=code)
    if key:
        notifications.deliver_now(tx, key)
    return _json({"ok": True, "message": SENT.format(what="a 6-digit code")})


@router.post("/api/stars/verify", dependencies=[rate_limit("stars_verify", 10)])
def verify(body: VerifyIn, now: datetime = Depends(clock)):
    with tx() as conn:                       # a wrong try is counted even though the answer is an error
        status, cid = rewards.check_code(conn, body.email, body.code, now=now)
    if status != "ok":
        raise Invalid(CODE_ERRORS[status], code=f"code_{status}")
    return set_pass(_json({"ok": True}), cid, body.email)


@router.post("/api/stars/link", dependencies=[rate_limit("stars_link", 5)])
def send_link(body: LinkIn, now: datetime = Depends(clock)):
    """Email a "My Stars" link: to the address on a trip (from its trip page), or to an email typed on My Stars."""
    if not (body.email or body.trip_token):
        raise Invalid("Enter your email.")
    key, to = None, None
    with tx() as conn:
        if not rewards.switches(conn).on:
            raise Unavailable("Celeste Stars isn't available at the moment.")
        if body.trip_token:
            b = bookings.by_token(conn, body.trip_token)
            who, to = rewards.customer(conn, rewards.resolve(conn, b["customer_id"])), b["contact_email"]
        else:
            who, to = rewards.by_email(conn, body.email), body.email
        n, window = LINKS_PER_WINDOW
        recent = conn.execute("SELECT count(*) AS n FROM outbox WHERE kind = 'stars_link' AND to_email = %s "
                              "AND created_at > %s", (to, now - window)).fetchone()["n"]
        if who and recent < n:
            key = f"stars_link:{to}:{secrets.token_hex(6)}"
            notifications.enqueue_customer(conn, "stars_link", {**who, "email": to}, dedupe=key, now=now,
                                           url=notifications.my_stars_url(who["id"], to))
    if key:
        notifications.deliver_now(tx, key)
    if body.trip_token:
        return _json({"ok": True, "message": "We've emailed a link to your Stars to the address on this trip."})
    return _json({"ok": True, "message": SENT.format(what="a link")})


@router.post("/api/stars/forget")
def forget_device():
    """Remove this device's pass ("Not you?")."""
    resp = _json({"ok": True})
    resp.delete_cookie(STARS_COOKIE, path="/")
    return resp
