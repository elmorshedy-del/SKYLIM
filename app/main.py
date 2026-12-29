"""Application factory.

    uvicorn app.main:app --host 0.0.0.0 --port $PORT

On startup it applies pending migrations (AUTO_MIGRATE, default on) and starts a
light background loop: release lapsed payment holds, deliver queued email, and
purge finished trips' locations and Google's points past their 30 days.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .config import get_settings
from .domain.catalog import get_catalog
from .domain.status import TransitionError
from .errors import AppError
from .services import analytics, bookings, maps, notifications, rewards, stripe_setup, tracking
from .web import admin, admin_emails, admin_stars, integrations, public_api, site, stars, trips

log = logging.getLogger("celeste")
SWEEP_SECONDS = 60

GOOGLE_TAGS = "https://www.googletagmanager.com https://*.google-analytics.com https://*.analytics.google.com"
CSP = ("default-src 'self'; "
       f"script-src 'self' 'unsafe-inline' https://unpkg.com {GOOGLE_TAGS}; "
       "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://unpkg.com; "
       "font-src 'self' https://fonts.gstatic.com; "
       "img-src 'self' data: https:; "
       f"connect-src 'self' {GOOGLE_TAGS} https://*.g.doubleclick.net; "
       "frame-src https://www.googletagmanager.com; "
       "frame-ancestors 'none'; base-uri 'self'; "
       # a form may lead to Stripe Checkout (e.g. the owner's test trip); browsers apply form-action to redirects
       "form-action 'self' https://checkout.stripe.com")


def sweep_once(now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    s = get_settings()
    with db.tx() as conn:
        bookings.release_expired_holds(conn, now)
        tracking.purge(conn, now, s.tracking_retention_hours)
    with db.tx() as conn:
        rewards.daily(conn, now)                 # Celeste Stars reminders and expiry: acts once a day
    notifications.deliver_pending(db.tx, now=now)
    analytics.deliver_pending(db.tx)
    stripe_setup.maintain()
    with db.tx() as conn:
        if rewards.claim_day(conn, "google_points", now):
            maps.purge(conn, get_catalog(), now)


async def _sweeper() -> None:
    while True:
        try:
            await asyncio.to_thread(sweep_once)
        except Exception:  # keep the loop alive; the next tick retries
            log.exception("background sweep failed")
        await asyncio.sleep(SWEEP_SECONDS)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    if os.environ.get("AUTO_MIGRATE", "true").lower() == "true":
        applied = await asyncio.to_thread(db.migrate)
        if applied:
            log.info("applied migrations: %s", ", ".join(applied))
    try:
        await asyncio.to_thread(stripe_setup.load)       # webhooks verify from the first request
    except Exception:                                    # never block start-up; the sweep connects later
        log.exception("could not load the stored Stripe webhook secret")
    task = asyncio.create_task(_sweeper()) if os.environ.get("BACKGROUND_JOBS", "true") == "true" else None
    yield
    if task:
        task.cancel()
    db.close_pool()


def create_app() -> FastAPI:
    s = get_settings()
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    app = FastAPI(title="Celeste Luxury Limo", lifespan=lifespan,
                  # API docs only on a developer's machine — never on a public staging or production URL
                  docs_url="/api/docs" if s.app_env == "development" else None, redoc_url=None,
                  openapi_url="/api/openapi.json" if s.app_env == "development" else None)

    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        h = resp.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        h.setdefault("Permissions-Policy", "geolocation=(), camera=(), microphone=(), payment=()")
        h.setdefault("Content-Security-Policy", CSP)
        if request.url.path.startswith("/static/fonts/"):
            # The designed emails load the brand fonts from here, and a mail app shows them only when the
            # font may be used from another address (services/email_html).
            h.setdefault("Access-Control-Allow-Origin", "*")
        if s.cookie_secure:
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if not site.is_indexable(request.method, request.url.hostname, request.url.path, resp.status_code):
            # Only public marketing pages on the branded host are indexable. The booking stage,
            # alternate hosts, private pages and API responses do not affect this decision.
            h.setdefault("X-Robots-Tag", "noindex, nofollow")
        return resp

    @app.exception_handler(AppError)
    async def app_error(_: Request, e: AppError):
        return JSONResponse({"error": e.code, "message": e.message}, status_code=e.status_code)

    @app.exception_handler(TransitionError)
    async def transition_error(_: Request, e: TransitionError):
        return JSONResponse({"error": "invalid_transition", "message": str(e)}, status_code=409)

    for r in (public_api.router, trips.router, stars.router, integrations.router, admin.router, admin_stars.router,
              admin_emails.router):
        app.include_router(r)
    static_dir = site.ROOT / "static"
    static_dir.mkdir(exist_ok=True)
    app.mount("/static", StaticFiles(directory=static_dir), name="static")
    app.include_router(site.router)   # last: owns the catch-all /{page}
    return app


app = create_app()
