"""A stand-in for Stripe, faithful wherever the site depends on it.

Stripe's hosted Checkout page can't be driven by test automation (Stripe's own advice is to simulate it), so
this plays Stripe's part:

  * the gateway the site calls (services/payments.PaymentGateway): create_checkout records every session's
    parameters and refuses the ones Stripe would refuse; refund records the refund and queues the
    charge.refunded webhook Stripe sends a moment later; expire_checkout closes a page that is still open (and
    refuses one already paid), queueing checkout.session.expired. Pages also close by themselves at their
    expires_at, as Stripe's do.
  * the Checkout page, at Stripe's real address (https://checkout.stripe.com), so the site's redirects and
    content security policy are exercised as they will run. It shows what Stripe would — the business name,
    the line item, the amount, the email and the site's own wording — with Pay, Card declined and Back.
  * webhooks, signed the way Stripe signs them (t=…,v1=HMAC-SHA256) and posted to /api/webhooks/stripe, so
    the signature check, the duplicate guard and the amount check all run for real.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import urlparse

import stripe

from app.config import get_settings

CHECKOUT_ORIGIN = "https://checkout.stripe.com"


@dataclass
class Session:
    id: str
    params: dict
    created_at: datetime
    payment_intent: str
    status: str = "open"               # open → complete | expired
    refunded: int = 0
    declined: int = 0

    @property
    def amount(self) -> int:
        return self.params["line_items"][0]["price_data"]["unit_amount"]

    @property
    def expires_at(self) -> int:
        return int(self.params["expires_at"])

    def as_stripe(self, **override) -> dict:
        p = self.params
        obj = {"id": self.id, "object": "checkout.session", "mode": p["mode"], "status": self.status,
               "payment_status": "paid" if self.status == "complete" else "unpaid",
               "amount_total": self.amount, "currency": p["line_items"][0]["price_data"]["currency"],
               "metadata": dict(p.get("metadata") or {}), "client_reference_id": p.get("client_reference_id"),
               "customer_email": p.get("customer_email"), "payment_intent": self.payment_intent,
               "url": f"{CHECKOUT_ORIGIN}/c/pay/{self.id}", "livemode": False}
        obj.update(override)
        return obj


class SimGateway:
    """What services/payments.py talks to in place of stripe.StripeClient."""

    def __init__(self, sim: "StripeSim"):
        self.sim = sim

    def create_checkout(self, params: dict, idempotency_key: str) -> dict:
        return self.sim.create_session(params, idempotency_key)

    def refund(self, payment_intent_id: str, amount_cents: int, idempotency_key: str) -> dict:
        return self.sim.refund(payment_intent_id, amount_cents, idempotency_key)

    def expire_checkout(self, session_id: str) -> dict:
        return self.sim.expire_session(session_id)


@dataclass
class Delivery:
    event_id: str
    type: str
    status: int
    outcome: str | None
    at: str


@dataclass
class StripeSim:
    stage: object
    sessions: dict = field(default_factory=dict)
    by_key: dict = field(default_factory=dict)
    refunds: list = field(default_factory=list)
    queued: list = field(default_factory=list)
    deliveries: list = field(default_factory=list)
    fail_next_checkout: Exception | None = None
    fail_next_refund: Exception | None = None
    hold_webhooks: bool = False        # True: Stripe is slow, its messages wait until this is False again
    closed_by_site: list = field(default_factory=list)   # pages the site closed (Checkout's expire call)
    _n: int = 0
    _events: int = 0

    def __post_init__(self):
        self.gateway = SimGateway(self)

    def reset(self) -> None:
        self.sessions.clear()
        self.by_key.clear()
        self.refunds.clear()
        self.queued.clear()
        self.deliveries.clear()
        self.fail_next_checkout = self.fail_next_refund = None
        self.hold_webhooks = False
        self.closed_by_site.clear()
        self._n = self._events = 0

    # ------------------------------------------------------------------ the API the site calls
    def create_session(self, params: dict, key: str) -> dict:
        if self.fail_next_checkout:
            err, self.fail_next_checkout = self.fail_next_checkout, None
            raise err
        if key in self.by_key:                                  # Stripe replays an idempotent request
            s = self.sessions[self.by_key[key]]
            return {"id": s.id, "url": f"{CHECKOUT_ORIGIN}/c/pay/{s.id}", "livemode": False}
        now = self.stage.clock.now()
        problems = validate_checkout(params, now)
        if problems:
            raise stripe.InvalidRequestError("; ".join(problems), param=problems[0].split(":")[0])
        self._n += 1
        s = Session(id=f"cs_test_e2e{self._n:04d}", params=params, created_at=now,
                    payment_intent=f"pi_e2e{self._n:04d}")
        self.sessions[s.id] = s
        self.by_key[key] = s.id
        return {"id": s.id, "url": f"{CHECKOUT_ORIGIN}/c/pay/{s.id}", "livemode": False}

    def refund(self, payment_intent: str, amount_cents: int, key: str) -> dict:
        if self.fail_next_refund:
            err, self.fail_next_refund = self.fail_next_refund, None
            raise err
        for r in self.refunds:
            if r["key"] == key:
                return {"id": r["id"], "status": "succeeded"}
        s = next((x for x in self.sessions.values() if x.payment_intent == payment_intent), None)
        if not s or s.status != "complete":
            raise stripe.InvalidRequestError(f"No such payment_intent: '{payment_intent}'", param="payment_intent")
        if amount_cents <= 0 or amount_cents > s.amount - s.refunded:
            raise stripe.InvalidRequestError("Refund amount is greater than the unrefunded amount.", param="amount")
        s.refunded += amount_cents
        rid = f"re_e2e{len(self.refunds) + 1:04d}"
        self.refunds.append({"id": rid, "payment_intent": payment_intent, "amount": amount_cents, "key": key,
                             "session": s.id})
        self.queued.append(("charge.refunded", {
            "id": f"ch_{s.payment_intent[3:]}", "object": "charge", "payment_intent": payment_intent,
            "amount": s.amount, "amount_refunded": s.refunded, "refunded": s.refunded >= s.amount,
            "currency": "usd"}))
        return {"id": rid, "status": "succeeded"}

    def expire_session(self, session_id: str) -> dict:
        """The site closes a payment page (POST /v1/checkout/sessions/{id}/expire). Stripe only closes an open
        page, so one paid a moment ago is refused, and checkout.session.expired follows a moment later."""
        s = self.sessions.get(session_id)
        if not s:
            raise stripe.InvalidRequestError(f"No such checkout.session: '{session_id}'", param="session")
        self.close_lapsed()
        if s.status != "open":
            raise stripe.InvalidRequestError(
                f"Only Checkout Sessions with a status of `open` can be expired. This Checkout Session has a "
                f"status of `{s.status}`.", param=None)
        s.status = "expired"
        self.closed_by_site.append(s.id)
        self.queued.append(("checkout.session.expired", s.as_stripe()))
        return {"id": s.id, "status": s.status}

    def close_lapsed(self) -> None:
        """Stripe closes every page whose time is up and says so (checkout.session.expired)."""
        now = self.stage.clock.now().timestamp()
        for s in self.sessions.values():
            if s.status == "open" and s.expires_at <= now:
                s.status = "expired"
                self.queued.append(("checkout.session.expired", s.as_stripe()))

    # ------------------------------------------------------------------ what Stripe sends back
    def session_for(self, booking: dict) -> Session:
        found = [s for s in self.sessions.values() if s.params["metadata"]["booking_id"] == str(booking["id"])]
        assert found, f"no Checkout session was opened for {booking['ref']}"
        return found[-1]

    def pay(self, session_id: str, **override) -> str:
        """The rider pays: Stripe marks the session complete and sends checkout.session.completed."""
        s = self.sessions[session_id]
        s.status = "complete"
        if self.hold_webhooks:
            self.queued.append(("checkout.session.completed", s.as_stripe(**override)))
            return "queued"
        return self.send("checkout.session.completed", s.as_stripe(**override))

    def expire(self, session_id: str) -> str:
        s = self.sessions[session_id]
        s.status = "expired"
        return self.send("checkout.session.expired", s.as_stripe())

    def deliver_queued(self) -> list[str]:
        """Stripe's waiting messages arrive (none while Stripe is slow: hold_webhooks)."""
        self.close_lapsed()
        out = []
        while self.queued and not self.hold_webhooks:
            etype, obj = self.queued.pop(0)
            out.append(self.send(etype, obj))
        return out

    def send(self, etype: str, obj: dict, *, event_id: str | None = None, livemode: bool = False,
             secret: str | None = None, signature: str | None = None, sign_at: int = 0) -> str:
        """POST one event to the site, signed as Stripe signs it (`sign_at` seconds from now: -600 is a message
        signed ten minutes ago, as a replayed one would be). Returns the site's outcome."""
        if event_id is None:
            self._events += 1
            event_id = f"evt_e2e{self._events:05d}"
        payload = json.dumps({"id": event_id, "object": "event", "api_version": "2025-03-31.basil",
                              "created": int(time.time()), "livemode": livemode, "type": etype,
                              "data": {"object": obj}}, separators=(",", ":"))
        header = signature if signature is not None else sign(payload, secret or get_settings().stripe_webhook_secret,
                                                              int(time.time()) + sign_at if sign_at else None)
        r = self.stage.http.post("/api/webhooks/stripe", content=payload,
                                 headers={"Stripe-Signature": header, "Content-Type": "application/json"})
        outcome = r.json().get("outcome") if r.status_code == 200 else r.json().get("error")
        self.deliveries.append(Delivery(event_id, etype, r.status_code, outcome, self.stage.clock.now().isoformat()))
        self.last_event_body = payload
        return outcome if r.status_code == 200 else f"http {r.status_code}: {outcome}"

    def replay(self) -> str:
        """Stripe delivers the last event again (it retries until it sees a 2xx, and sometimes twice anyway)."""
        body = json.loads(self.last_event_body)
        return self.send(body["type"], body["data"]["object"], event_id=body["id"])

    # ------------------------------------------------------------------ the hosted page, in the browser
    def handle(self, route, request) -> None:
        """Serve https://checkout.stripe.com/… to the browser as Stripe would."""
        path = urlparse(request.url).path
        m = re.fullmatch(r"/c/pay/(cs_test_[A-Za-z0-9]+)(?:/(pay|decline))?", path)
        s = self.sessions.get(m.group(1)) if m else None
        if not s:
            route.fulfill(status=404, content_type="text/html", body=page("Not found", "<p>Something went wrong.</p>"))
            return
        action = m.group(2)
        self.close_lapsed()
        if action == "pay" and request.method == "POST" and s.status == "open":
            self.pay(s.id)
            route.fulfill(status=303, headers={"Location": s.params["success_url"]})
            return
        if action == "decline" and request.method == "POST" and s.status == "open":
            s.declined += 1
            route.fulfill(status=200, content_type="text/html", body=checkout_page(s, error="Your card was declined."))
            return
        route.fulfill(status=200, content_type="text/html", body=checkout_page(s))


def sign(payload: str, secret: str, ts: int | None = None) -> str:
    ts = ts or int(time.time())                      # Stripe's library checks this against the real clock
    mac = hmac.new(secret.encode(), f"{ts}.{payload}".encode(), hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


def validate_checkout(p: dict, now: datetime) -> list[str]:
    """The parts of Stripe's own validation the site could get wrong. Each problem is 'param: why'."""
    out = []
    expires = datetime.fromtimestamp(int(p.get("expires_at", 0)), tz=now.tzinfo)
    if not (now + timedelta(minutes=30) <= expires <= now + timedelta(hours=24)):
        out.append("expires_at: must be 30 minutes to 24 hours after the session is created")
    li = (p.get("line_items") or [{}])[0]
    pd = li.get("price_data") or {}
    if not isinstance(pd.get("unit_amount"), int) or pd["unit_amount"] < 50:
        out.append("line_items[0][price_data][unit_amount]: must be a whole number of cents, at least 50")
    if pd.get("currency") != "usd":
        out.append("line_items[0][price_data][currency]: expected usd")
    if not (pd.get("product_data") or {}).get("name"):
        out.append("line_items[0][price_data][product_data][name]: required")
    suffix = (p.get("payment_intent_data") or {}).get("statement_descriptor_suffix") or ""
    if suffix and (len(suffix) > 22 or not re.search(r"[A-Za-z]", suffix) or re.search(r"[<>\\'\"*]", suffix)):
        out.append("payment_intent_data[statement_descriptor_suffix]: invalid")
    for k, v in (p.get("metadata") or {}).items():
        if len(k) > 40 or len(str(v)) > 500:
            out.append(f"metadata[{k}]: too long")
    msg = ((p.get("custom_text") or {}).get("submit") or {}).get("message") or ""
    if len(msg) > 1200:
        out.append("custom_text[submit][message]: over 1200 characters")
    for u in ("success_url", "cancel_url"):
        if not re.match(r"https?://", p.get(u) or ""):
            out.append(f"{u}: must be an absolute URL")
    return out


def page(title: str, body: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>
<style>
 body{{margin:0;font:15px/1.5 -apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#1a1f36;background:#fff}}
 .wrap{{display:flex;flex-wrap:wrap;min-height:100vh}}
 .side{{flex:1 1 360px;background:#0A0E1C;color:#fff;padding:48px 40px}}
 .main{{flex:1 1 360px;padding:48px 40px;max-width:480px}}
 .amt{{font-size:34px;font-weight:600;margin:6px 0 18px}} .muted{{color:#8792a2}} .side .muted{{color:#aab}}
 .note{{font-size:13px;color:#525f7f;margin:14px 0}} .err{{color:#df1b41;font-weight:600}}
 button{{width:100%;padding:13px;border:0;border-radius:6px;background:#0A0E1C;color:#fff;font-size:16px;font-weight:600;cursor:pointer}}
 button.alt{{background:#fff;color:#df1b41;border:1px solid #df1b41;margin-top:10px;font-size:14px}}
 .field{{border:1px solid #e3e8ee;border-radius:6px;padding:10px 12px;margin:6px 0 14px;color:#8792a2}}
 .sim{{font-size:12px;background:#fff8e1;color:#7a5b00;padding:6px 10px;border-radius:4px;display:inline-block}}
</style></head><body>{body}</body></html>"""


def checkout_page(s: Session, error: str | None = None) -> str:
    p = s.params
    pd = p["line_items"][0]["price_data"]
    name = (p.get("branding_settings") or {}).get("display_name") or "Business"
    amount = f"${s.amount / 100:,.2f}"
    submit = ((p.get("custom_text") or {}).get("submit") or {}).get("message") or ""
    after = ((p.get("custom_text") or {}).get("after_submit") or {}).get("message") or ""
    esc = html.escape
    if s.status != "open":
        what = "This payment page has expired." if s.status == "expired" else "This payment is complete."
        return page(name, f'<div class="main"><p class="sim">Stripe stand-in (end-to-end tests)</p><h1>{esc(what)}</h1>'
                          f'<p><a href="{esc(p["cancel_url"])}" data-testid="back">Return to {esc(name)}</a></p></div>')
    return page(f"{name} — Checkout", f"""<div class="wrap">
 <div class="side"><a href="{esc(p['cancel_url'])}" data-testid="back" style="color:#fff">← {esc(name)}</a>
  <p class="muted" style="margin-top:36px">{esc(pd['product_data']['name'])}</p>
  <div class="amt" data-testid="amount">{amount}</div>
  <p class="muted" style="font-size:13px">{esc(pd['product_data'].get('description', ''))}</p></div>
 <div class="main"><p class="sim">Stripe stand-in (end-to-end tests)</p>
  <form method="post" action="/c/pay/{s.id}/pay">
   <label>Email<div class="field" data-testid="email">{esc(p.get('customer_email') or '')}</div></label>
   <label>Card information<div class="field">4242 4242 4242 4242 · 12/34 · 123</div></label>
   {f'<p class="err" role="alert" data-testid="error">{esc(error)}</p>' if error else ''}
   <p class="note" data-testid="submit-text">{esc(submit)}</p>
   <button type="submit" data-testid="pay">{'Book' if p.get('submit_type') == 'book' else 'Pay'} {amount}</button>
  </form>
  <form method="post" action="/c/pay/{s.id}/decline"><button class="alt" type="submit" data-testid="decline">
   Try a card that will be declined</button></form>
  <p class="note" data-testid="after-text">{esc(after)}</p></div></div>""")
