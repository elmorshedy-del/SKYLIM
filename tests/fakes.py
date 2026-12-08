"""Test doubles for external providers."""
from __future__ import annotations


class FakeGateway:
    """Records Checkout sessions and refunds instead of calling Stripe."""

    def __init__(self):
        self.sessions: list[dict] = []
        self.refunds: list[tuple] = []
        self.fail_refunds: Exception | None = None     # set to make every refund fail, as when Stripe is down
        self.expired: list[str] = []                   # sessions the site closed
        self.paid: set[str] = set()                    # sessions paid a moment ago: Stripe won't close them

    def create_checkout(self, params, idempotency_key):
        sid = f"cs_test_{len(self.sessions) + 1}"
        self.sessions.append({"id": sid, "params": params, "key": idempotency_key})
        return {"id": sid, "url": f"https://checkout.stripe.test/{sid}", "livemode": False}

    def refund(self, payment_intent_id, amount_cents, idempotency_key):
        if self.fail_refunds:
            raise self.fail_refunds
        self.refunds.append((payment_intent_id, amount_cents, idempotency_key))
        return {"id": "re_1", "status": "succeeded"}

    def expire_checkout(self, session_id):
        if session_id in self.paid:
            raise RuntimeError("Only Checkout Sessions with a status of `open` can be expired.")
        self.expired.append(session_id)
        return {"id": session_id, "status": "expired"}
