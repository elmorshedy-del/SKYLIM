"""Search and AI-discoverability outputs: titles, meta, JSON-LD, pricing.md, robots.txt, sitemap.xml.

Rules (Google Search Central; see docs/SEO-PLAN.md for the sources):
  * structured data describes only what is visible on the page and true — no ratings,
    reviews, fake street address or unapproved price offers
  * every page has its own title and description; the brand is a short suffix
  * sitemap <lastmod> changes only when a page's content changes (Google uses lastmod
    only when it is "consistently and verifiably accurate"; it ignores changefreq/priority)
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
from html import escape as e
from pathlib import Path
from typing import Optional

import data
import landing_pages
from app.domain.catalog import get_catalog

from . import policy_text, prices
from .prices import Copy, hourly as hourly_price, hourly_words, journey as journey_price, money, offer_line

ROOT = Path(__file__).resolve().parent.parent
LASTMOD_FILE = ROOT / "seo_lastmod.json"
SITE = "https://" + data.BRAND["website_domain"]
TODAY = datetime.date.today().isoformat()
TITLE = f"Private Chauffeur Service in the Tri-State Area | {data.BRAND['short']}"
DESCRIPTION = ("Private chauffeur service across the New York tri-state area. Travel in a Cadillac Escalade for "
               "airport transfers, hourly bookings and evenings in the city.")
OG_IMAGE = SITE + "/static/og.png"
LOGO = SITE + "/static/logo.png"
STATES = {"NJ": "New Jersey", "NY": "New York", "CT": "Connecticut", "PA": "Pennsylvania"}


# ------------------------------------------------------------------ prices in copy
# Prices come from marketing/prices.py (journey_price, money), the one place every page gets them from. What a page says
# in words quotes the price its list shows, today's (priced). fill() given no moment quotes the regular price
# (Fare.list_cents), as pricing.md and the rates for search engines do.
QUOTES_A_PRICE = re.compile(r"\{(?:[a-z-]+>[a-z-]+|hourly)\}")


def fill(text: str, at: Optional[datetime.datetime] = None) -> str:
    """Replace price tokens in copy with live figures (see landing_pages.py): the regular prices or, given a moment,
    the ones a client pays then."""
    def cents(fare: prices.Fare) -> int:
        return fare.cents if at else fare.list_cents

    def journey(m: re.Match) -> str:
        fare = journey_price(m.group(1), m.group(2), at)
        return money(cents(fare)) if fare else "a price on request"
    text = re.sub(r"\{([a-z-]+)>([a-z-]+)\}", journey, text)
    p = data.PRICING
    notice = data.RIDE_CHANGES["notice_minutes"]
    words = {60: "one hour", 120: "two hours", 180: "three hours", 240: "four hours"}.get(notice, f"{notice} minutes")
    return (text.replace("{hourly_today}", hourly_words(at))
                .replace(" {offer_line}", f" {offer_line(at)}".rstrip())
                .replace("{hourly}", money(cents(hourly_price(at))))
                .replace("{change_notice}", words)
                .replace("{hourly_min}", str(p["hourly_min_hours"]))
                .replace("{airport_wait}", str(p["airport_wait_min"]))
                .replace("{cancellation}", policy_text.DEFAULT.details()))   # swapped for the policy in force


def priced(text: str, *, explain: bool = False) -> Copy:
    """Copy as a page says it: at today's prices, the ones its list shows, and as it reads once the launch offer ends.
    (The Newark page once listed $150 and answered "From $170" further down.) `explain` ends copy that quotes a price
    with what the offer is, unless it says so already: an answer is also given to search engines on its own."""
    if explain and QUOTES_A_PRICE.search(text) and "{offer_line}" not in text:
        text += " {offer_line}"
    today, offer = fill(text, prices.now()), prices.offer()
    if not offer:
        return Copy(today, today)
    later = fill(text, datetime.datetime.fromisoformat(offer["ends"]) + datetime.timedelta(seconds=1))
    return Copy(today, later, "" if later == today else offer["ends"])


def page_title(page: dict) -> str:
    return f"{page['title']} | {data.BRAND['short']}"


# ------------------------------------------------------------------ structured data
def _business_node(full: bool) -> dict:
    b = data.BRAND
    node = {"@type": "LocalBusiness", "@id": SITE + "/#business", "name": b["name"], "url": SITE + "/",
            "telephone": b["phone_raw"], "image": OG_IMAGE,
            # service-area business: region only, never an invented street address
            "address": {"@type": "PostalAddress", "addressRegion": "NJ", "addressCountry": "US"}}
    if full:
        node.update({
            "email": b["email"], "logo": LOGO, "priceRange": "$$$", "description": DESCRIPTION,
            "areaServed": [{"@type": "State", "name": n} for n in STATES.values()]
                          + [{"@type": "City", "name": "New York City"}],
            "knowsAbout": ["Chauffeured car service", "Executive transportation", "Airport transfers",
                           "Private aviation ground transportation", "Hourly chauffeur service"],
        })
        if b.get("same_as"):
            node["sameAs"] = b["same_as"]
    return node


def _faq_node(page_url: str, faqs: list[tuple[str, str]]) -> dict:
    return {"@type": "FAQPage", "@id": page_url + "#faq",
            "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
                           for q, a in faqs]}


def _offers(pairs) -> list[dict]:
    cat = get_catalog()
    out = []
    for a, b in pairs:
        fare = journey_price(a, b)
        if fare:
            out.append({"@type": "Offer", "name": f"{cat.places[a].name} to {cat.places[b].name}",
                        "price": f"{fare.list_cents / 100:.2f}", "priceCurrency": "USD"})
    return out


def _rates_node(url: str) -> dict:
    """The Pricing page's rates: the popular journeys and the hourly rate."""
    offers = _offers(data.POPULAR_JOURNEYS)
    offers.append({"@type": "Offer", "name": "Chauffeur by the hour",
                   "priceSpecification": {"@type": "UnitPriceSpecification",
                                          "price": f"{hourly_price().list_cents / 100:.2f}",
                                          "priceCurrency": "USD", "unitCode": "HUR"}})
    return {"@type": "Service", "@id": url + "#service", "serviceType": "Private chauffeur service",
            "provider": {"@id": SITE + "/#business"},
            "hasOfferCatalog": {"@type": "OfferCatalog", "name": "All-inclusive rates", "itemListElement": offers}}


def jsonld() -> str:
    """Home page: who we are (Organization, WebSite for the site name, LocalBusiness). Its rates and questions
    are on the Pricing and FAQ pages (jsonld_menu_page)."""
    b = data.BRAND
    graph = [
        {"@type": "Organization", "@id": SITE + "/#org", "name": b["name"], "url": SITE + "/", "logo": LOGO,
         "contactPoint": {"@type": "ContactPoint", "telephone": b["phone_raw"], "email": b["email"],
                          "contactType": "reservations", "areaServed": ["US-NJ", "US-NY"],
                          "availableLanguage": "en"}},
        {"@type": "WebSite", "@id": SITE + "/#site", "url": SITE + "/", "name": b["name"],
         "alternateName": b["short"], "publisher": {"@id": SITE + "/#org"}, "inLanguage": "en-US"},
        _business_node(full=True),
    ]
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, separators=(",", ":"))


def breadcrumbs(page: dict) -> list[tuple[str, str]]:
    """[(name, path)] from the home page down to this page — a clearly defined hierarchy."""
    trail, p = [], page
    while p:
        trail.append((p["crumb"], p["path"]))
        p = landing_pages.BY_PATH.get(p["parent"]) if p["parent"] else None
    return [("Home", "/")] + trail[::-1]


def _served(page: dict) -> list[dict]:
    cat = get_catalog()
    out = []
    for s in page.get("serves", []):
        if s.startswith("state:"):
            out.append({"@type": "State", "name": s[6:]})
        elif s.startswith("city:"):
            out.append({"@type": "City", "name": s[5:]})
        else:
            out.append({"@type": "Airport", "name": cat.places[s].name, "iataCode": s.upper()})
    return out


def _page_nodes(page: dict, about: bool) -> list[dict]:
    """The page itself (WebPage) and where it sits under the home page (BreadcrumbList)."""
    url = SITE + page["path"]
    webpage = {"@type": "WebPage", "@id": url + "#webpage", "url": url, "name": page_title(page),
               "description": page["description"], "isPartOf": {"@id": SITE + "/#site"},
               "breadcrumb": {"@id": url + "#breadcrumb"}, "inLanguage": "en-US"}
    if about:
        webpage["about"] = {"@id": url + "#service"}
    return [webpage,
            {"@type": "BreadcrumbList", "@id": url + "#breadcrumb",
             "itemListElement": [{"@type": "ListItem", "position": i, "name": n, "item": SITE + p}
                                 for i, (n, p) in enumerate(breadcrumbs(page), 1)]}]


def jsonld_page(page: dict, faqs: list[tuple[str, str]]) -> str:
    url = SITE + page["path"]
    service = {"@type": "Service", "@id": url + "#service", "name": page["link"],
               "serviceType": "Chauffeured car service", "provider": {"@id": SITE + "/#business"},
               "areaServed": _served(page), "url": url}
    if data.PRICING["approved"] and page["routes"]:
        service["offers"] = _offers(page["routes"])
    graph = [*_page_nodes(page, about=True), service, _business_node(full=False)]
    if faqs:
        graph.append(_faq_node(url, faqs))
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, separators=(",", ":"))


def jsonld_menu_page(page: dict, faqs: list[tuple[str, str]], rates: bool) -> str:
    """Pricing or the FAQ: the page, its breadcrumb, and what it shows — the questions (FAQPage), or the rates,
    machine-readable only once the owner has approved them."""
    url = SITE + page["path"]
    rates_node = _rates_node(url) if rates and data.PRICING["approved"] else None
    graph = [*_page_nodes(page, about=rates_node is not None), _business_node(full=False)]
    if rates_node:
        graph.append(rates_node)
    if faqs:
        graph.append(_faq_node(url, faqs))
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, separators=(",", ":"))


def head_meta(title: str = TITLE, description: str = DESCRIPTION, path: str = "/", ld: str | None = None,
              alternate: str | None = None) -> str:
    """`alternate`: the same content as plain text (the Pricing page's prices, /pricing.md), for AI assistants;
    it is linked from the page instead of listed in the sitemap, so search engines don't show it as a page."""
    url = SITE + path
    t, d = e(title), e(description)
    also = f'\n<link rel="alternate" type="text/markdown" href="{SITE}{alternate}">' if alternate else ""
    return f"""<title>{t}</title>
<meta name="description" content="{d}">
<link rel="canonical" href="{url}">{also}
<meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{e(data.BRAND['name'])}">
<meta property="og:title" content="{t}">
<meta property="og:description" content="{d}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{OG_IMAGE}">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{ld or jsonld()}</script>"""


# ------------------------------------------------------------------ files for crawlers
def pricing_md() -> str:
    cat = get_catalog()
    status = "approved" if data.PRICING["approved"] else "estimates, confirmed before payment"
    lines = [
        f"# {data.BRAND['name']} — {data.BRAND['descriptor']}", "",
        f"> Machine-readable rates. Status: {status}. Updated {TODAY}.", "",
        "Point-to-point prices are per vehicle, in USD, and include tolls, congestion charges, airport parking "
        "and gratuity. Vehicle: Cadillac Escalade with second-row captain's chairs, panoramic sunroof and onboard "
        "Wi-Fi; up to 6 guests.",
        "", f"- **By the Hour:** {money(hourly_price().list_cents)} per hour, gratuity included, "
        f"{data.PRICING['hourly_min_hours']}-hour minimum.",
        "- **Point to Point:** one fixed, all-inclusive price per journey, set by its road miles, no surge; an "
        f"airport pickup includes waiting time and parking. Instant quote at {SITE}/#reserve", "",
        "## Popular journeys (one way)", "",
        "| Journey | From |", "|---|---|"]
    for a, b in data.POPULAR_JOURNEYS:
        fare = journey_price(a, b)
        lines.append(f"| {cat.places[a].name} → {cat.places[b].name} | "
                     f"{money(fare.list_cents) if fare else 'on request'} |")
    lines += ["", "## Pages", ""]
    lines += [f"- [{p['link']}]({SITE}{p['path']})" for p in landing_pages.MENU_PAGES + landing_pages.PAGES]
    lines += ["", "Service area: New Jersey, New York City, Westchester, Long Island, Fairfield County (CT) and "
              "Philadelphia, including EWR, JFK, LGA, Teterboro, Morristown and Westchester airports. Journeys "
              "that begin and end within New York State are arranged on request.", "",
              f"Contact: {data.BRAND['email']} · {data.BRAND['phone_display']}"]
    return "\n".join(lines) + "\n"


# Kept out of every crawler's reach: the owner's pages, the API, trip pages and shared trip links.
PRIVATE = ("/admin", "/api/", "/trip/", "/s/")
AI_CRAWLERS = ("GPTBot", "OAI-SearchBot", "PerplexityBot", "ClaudeBot", "Google-Extended", "Applebot-Extended")


def robots_txt() -> str:
    # A crawler follows only the group that names it, so the AI group repeats the private paths.
    closed = "\n".join(f"Disallow: {p}" for p in PRIVATE)
    named = "\n".join(f"User-agent: {a}" for a in AI_CRAWLERS)
    return f"""# {data.BRAND['name']}
User-agent: *
Allow: /
{closed}

# AI assistants may read and cite our published prices (also as plain text: {SITE}/pricing.md).
{named}
Allow: /
{closed}

Sitemap: {SITE}/sitemap.xml
"""


def content_hash(content: str) -> str:
    """Fingerprint of what a reader sees — ignoring the daily asset version and build date."""
    content = re.sub(r"\?v=\d{8}", "", content)
    content = re.sub(r"Updated \d{4}-\d{2}-\d{2}", "", content)
    return hashlib.sha256(content.encode()).hexdigest()[:16]


def update_lastmod(contents: dict[str, str], today: str = TODAY) -> dict[str, str]:
    """{path: content} -> {path: lastmod}. A page's date moves only when its content changes."""
    try:
        known = json.loads(LASTMOD_FILE.read_text())
    except (FileNotFoundError, ValueError):
        known = {}
    out = {}
    for path, content in contents.items():
        h = content_hash(content)
        if known.get(path, {}).get("hash") != h:
            known[path] = {"hash": h, "date": today}
        out[path] = known[path]["date"]
    LASTMOD_FILE.write_text(json.dumps({k: known[k] for k in sorted(contents)}, indent=1) + "\n")
    return out


def sitemap_xml(lastmod: dict[str, str]) -> str:
    body = "\n".join(f"  <url><loc>{SITE}{u}</loc><lastmod>{d}</lastmod></url>" for u, d in lastmod.items())
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + body + "\n</urlset>\n")
