"""The cancellation policy in force: the owner's latest save in /admin, else data.POLICY's default.

Saved versions are never changed, so the history is complete. A booking copies the tiers in force when it
is made (bookings.refund_tiers) and keeps them, whatever is saved later. domain/cancellation.py turns tiers
into refunds and words.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Iterable, Optional

import psycopg
from psycopg.types.json import Jsonb

import data
from ..config import LOCAL_TZ
from ..domain.cancellation import CancellationPolicy

log = logging.getLogger("celeste.policy")
CACHE_SECONDS = 30.0          # how stale a page may be after the owner saves (other app instances included)
_cache: dict = {"at": 0.0, "policy": None, "saved": False}
_lock = threading.Lock()


def default() -> CancellationPolicy:
    return CancellationPolicy.build(data.POLICY["version"], data.POLICY["refund_tiers"])


def _latest(conn: psycopg.Connection) -> Optional[dict]:
    return conn.execute("SELECT version, tiers, created_at FROM cancellation_policies "
                        "ORDER BY created_at DESC, version DESC LIMIT 1").fetchone()


def current(conn: psycopg.Connection) -> CancellationPolicy:
    """The policy new reservations are sold with, read inside the caller's transaction."""
    row = _latest(conn)
    return CancellationPolicy.build(row["version"], row["tiers"]) if row else default()


def owner_saved(conn: psycopg.Connection) -> bool:
    """The owner has reviewed and saved a policy in /admin (the launch gate counts that as approval)."""
    return _latest(conn) is not None


def cached() -> tuple[CancellationPolicy, bool]:
    """(policy in force, saved by the owner) for pages that read it on every request. At most
    CACHE_SECONDS old; falls back to the last known policy, or the default, if the database is unreachable."""
    now = time.monotonic()
    with _lock:
        if _cache["policy"] is not None and now - _cache["at"] < CACHE_SECONDS:
            return _cache["policy"], _cache["saved"]
    from ..db import tx
    try:
        with tx() as conn:
            row = _latest(conn)
        policy, saved = (CancellationPolicy.build(row["version"], row["tiers"]), True) if row else (default(), False)
    except Exception:                                   # a page must still render without the database
        log.exception("could not read the cancellation policy; using the last known one")
        policy, saved = _cache["policy"] or default(), _cache["saved"]
    with _lock:
        _cache.update(at=now, policy=policy, saved=saved)
    return policy, saved


def forget() -> None:
    """Drop the cached policy (after a save, and between tests)."""
    with _lock:
        _cache.update(at=0.0, policy=None, saved=False)


def save(conn: psycopg.Connection, tiers: Iterable, *, now: datetime) -> tuple[CancellationPolicy, bool]:
    """Store terms for future reservations as a new version. Returns (policy in force, saved).

    The owner's first save also approves the built-in default, unchanged or not. After that, saving the
    terms already in force stores nothing (saved is False), so riders mid-booking aren't asked to accept
    the same terms again. Raises domain.cancellation.PolicyError, worded for the owner, if the tiers don't
    make sense.
    """
    stamp = now.astimezone(LOCAL_TZ).strftime("%Y-%m-%d-%H%M%S")
    proposed = CancellationPolicy.build(stamp, tiers)
    if owner_saved(conn) and proposed.same_terms(current(conn)):
        return current(conn), False
    version, n = stamp, 1
    while conn.execute("SELECT 1 FROM cancellation_policies WHERE version = %s", (version,)).fetchone():
        n += 1
        version = f"{stamp}-{n}"
    proposed = CancellationPolicy.build(version, proposed.tiers)
    conn.execute("INSERT INTO cancellation_policies (version, tiers, created_at) VALUES (%s, %s, %s)",
                 (proposed.version, Jsonb(proposed.pairs()), now))
    forget()
    return proposed, True


def history(conn: psycopg.Connection, limit: int = 8) -> list[dict]:
    rows = conn.execute("SELECT version, tiers, created_at FROM cancellation_policies "
                        "ORDER BY created_at DESC, version DESC LIMIT %s", (limit,)).fetchall()
    return [{"policy": CancellationPolicy.build(r["version"], r["tiers"]), "saved_at": r["created_at"]}
            for r in rows]


def for_booking(b: dict) -> CancellationPolicy:
    """The terms a reservation was sold with (every booking row carries its refund windows)."""
    if b.get("refund_tiers") is None:
        return default()
    return CancellationPolicy.build(b["policy_version"] or default().version, b["refund_tiers"])
