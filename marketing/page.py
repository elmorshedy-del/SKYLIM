"""Assembles complete documents: the home page and the search landing pages."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import data
from . import booking, brand, landing, policy_text, sections, seo

STATIC = Path(__file__).resolve().parent.parent / "static"
ANALYTICS_SLOT = "<!--ANALYTICS-->"   # replaced at serve time (app/web/site.py) from environment settings
STARS_SLOT = "<!--STARS-->"           # replaced at serve time with the Celeste Stars section (marketing/stars_section.py)

GLASS_VERSION = hashlib.sha256((STATIC / "glass.js").read_bytes()).hexdigest()[:12]
ASSET_VERSION = hashlib.sha256((STATIC / "site.js").read_bytes()).hexdigest()[:12]  # content-based cache bust


def page_config() -> str:
    """Static facts the script needs before /api/config answers."""
    return json.dumps({
        "places": {p["code"]: p["short"] for p in data.PLACES},
        "airports": [p["code"] for p in data.PLACES if p["kind"] in ("airport", "aviation")],
        "areas": [p["code"] for p in data.PLACES if p["kind"] == "area"],      # too wide to price: the box asks where
        "terminals": {code: [name for name, _ in rows] for code, rows in data.AIRPORT_PICKUP.items()},
        "policyVersion": policy_text.DEFAULT.version,   # swapped for the policy in force when served
        "maxPassengers": data.VEHICLE["max_passengers"],
        "luggageCapacity": data.VEHICLE["luggage_capacity"],
    }, separators=(",", ":"))


def inline_css() -> str:
    """Tokens, site styles and the logo's motion inlined: no render-blocking stylesheet requests on first paint."""
    css = (STATIC / "tokens.css").read_text() + (STATIC / "site.css").read_text()
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)                 # comments
    css = re.sub(r"\s*\n\s*", "", css)                              # line breaks and indentation
    return css + brand.motion_css()


def document(head: str, body: str) -> str:
    page_css = (STATIC / "payment.css").read_text() if 'id="secure"' in body else ""
    nyc_css = (STATIC / "nyc.css").read_text() if 'class="nyc-page"' in body else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#FFFFFF">
{head}
<link rel="preload" href="/static/fonts/manrope-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/static/fonts/bodoni-moda-latin-standard-normal.woff2" as="font" type="font/woff2" crossorigin>
<style>{inline_css()}{page_css}{(STATIC / "glass.css").read_text()}{nyc_css}</style>
<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">
<link rel="icon" href="/static/favicon.ico" sizes="any">
<link rel="apple-touch-icon" href="/static/apple-touch-icon.png">
<link rel="manifest" href="/static/site.webmanifest">
{ANALYTICS_SLOT}
</head>
<body class="celeste-glass">
<a class="skip" href="#main">Skip to content</a>
{body}
<script id="page-config" type="application/json">{page_config()}</script>
<script src="/static/site.js?v={ASSET_VERSION}" defer></script>
<script type="module" src="/static/glass.js?v={GLASS_VERSION}"></script>
</body>
</html>
"""


def render() -> str:
    """The home page. Pricing and the FAQ are pages of their own, opened from its menu (render_menu)."""
    body = "".join([
        sections.header(),
        '<main id="main">',
        sections.hero(), sections.services(), sections.escalade_showcase(), STARS_SLOT,
        sections.insurance(), sections.secure(), sections.realtime(),
        "</main>",
        sections.footer(),
        sections.reserve_dialog(sections.HOME_POINTS), sections.contact_dialog(),
        booking.dialog(),
    ])
    return document(seo.head_meta(), body)


def render_landing(page: dict) -> str:
    return document(landing.head(page), landing.body(page))


def render_menu(page: dict) -> str:
    """Pricing or the FAQ (landing_pages.MENU_PAGES)."""
    return document(landing.menu_head(page), landing.menu_body(page))


def landing_file(page: dict) -> str:
    """Where a landing page (or a menu page) is written, relative to the repository root: /a/b -> pages/a/b.html"""
    return f"pages{page['path']}.html"
