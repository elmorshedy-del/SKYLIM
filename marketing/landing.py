"""Search landing pages: one per real search intent (copy in landing_pages.py); and, at the end, the Pricing
and FAQ pages the menu opens.

Each page answers its own question first — prices for its journeys, how the pickup works,
its own FAQs — and reuses the site's shared sections for the car and reservations, so every
page looks and books exactly like the home page.
"""
from __future__ import annotations

from html import escape as e

import data
import landing_pages
from . import booking, brand, fare_map, images, prices, sections, seo
from .icons import icon

# Sections present on every landing page (in-page links); others link to the home page.
LOCAL_IDS = frozenset({"cabin"})


def _t(text: str) -> str:
    """Copy with live prices filled, HTML-escaped."""
    return e(seo.fill(text))


def faqs(page: dict) -> list[tuple[str, str]]:
    return [(seo.fill(q), seo.fill(a)) for q, a in page["faqs"]]


def _crumbs(page: dict) -> str:
    trail = seo.breadcrumbs(page)
    items = "".join(f'<li><a href="{path}">{e(name)}</a></li>' for name, path in trail[:-1])
    return (f'<nav class="crumbs" aria-label="Breadcrumb"><ol>{items}'
            f'<li aria-current="page">{e(trail[-1][0])}</li></ol></nav>')


def hero(page: dict) -> str:
    """The page's question in its own words — the search phrase in the H1. Its reservation card opens from
    Reserve with the page's journey already chosen (sections.reserve_dialog)."""
    return f"""
<section class="hero-page frame" aria-labelledby="hero-h">
  {_crumbs(page)}
  <div class="hero-page-in">
    <div><p class="kicker">{e(page['eyebrow'])}</p><h1 id="hero-h" class="h1-page">{e(page['h1'])}</h1></div>
    <p class="lede">{_t(page['lede'])}</p>
  </div>
</section>"""


def routes(page: dict) -> str:
    items = sections.journey_items(page["routes"])
    if not items:
        return ""
    aside = (f"<p>Tolls, congestion charges, airport parking and gratuity included. Tap a journey to see your "
             f"price for a specific time.{sections.from_note()}{e(sections.ESTIMATE_NOTE)}"
             f"{sections.offer_note(page['routes'])}</p>")
    return f"""
<section class="sec" id="prices" aria-labelledby="prices-h">
  {sections.head("Prices", "prices-h", page['routes_h2'], aside)}
  <ul class="journeys">{items}</ul>
</section>"""


def airports(page: dict) -> str:
    """Hub page: every airport we serve, linked to its own page where one exists."""
    if not page.get("airports"):
        return ""
    places = {p["code"]: p for p in data.PLACES}
    cards = []
    for code, path, note, (a, b) in page["airports"]:
        tag = sections.price_tag(a, b)
        sample = f'<span class="port-p">{tag}<small>{sections.route(a, b)}</small></span>' if tag else ""
        if path:
            open_, more = f'<a class="port" href="{path}">', "Pickup details"
        else:
            open_, more = f'<a class="port jr" href="#reserve" data-from="{a}" data-to="{b}">', "See your price"
        cards.append(f'<li>{open_}<h3>{e(places[code]["name"])}</h3><p>{e(note)}</p>'
                     f'{sample}<span class="more">{more}</span></a></li>')
    note = (sections.from_note() + sections.offer_note([sample for *_, sample in page["airports"]])).strip()
    return f"""
<section class="sec" id="airports" aria-labelledby="ports-h">
  {sections.head("Airports", "ports-h", "Seven Airports, One Standard.", f"<p>{note}</p>" if note else "")}
  <ul class="ports">{''.join(cards)}</ul>
</section>"""


def prose(page: dict) -> str:
    if not page["sections"]:
        return ""
    blocks = "".join(f'<div class="prose"><h2 class="h2">{e(h)}</h2><div class="prose-tx">'
                     + "".join(f"<p>{_t(para)}</p>" for para in paras) + "</div></div>"
                     for h, paras in page["sections"])
    return f'\n<section class="sec prose-grid" aria-label="Details">{blocks}</section>'


def steps(page: dict) -> str:
    if not page["steps"]:
        return ""
    return f"""
<section class="sec" id="how" aria-labelledby="how-h">
  {sections.head("How it works", "how-h", page['steps_h2'])}
  <ol class="steps">{sections.step_items([(e(t), _t(d)) for t, d in page["steps"]])}</ol>
</section>"""


def related(page: dict) -> str:
    links = "".join(f'<li><a href="{path}">{e(landing_pages.BY_PATH[path]["link"])}{icon("arrow", 18)}</a></li>'
                    for path in page["related"])
    return f"""
<section class="sec" aria-labelledby="rel-h">
  {sections.head("Also", "rel-h", "Where Else We Can Take You.")}
  <ul class="related">{links}<li><a href="/">The full service{icon("arrow", 18)}</a></li></ul>
</section>"""


def nyc_journey_items(pairs) -> str:
    """Display the shared one-way fare for either direction only if both current fares match."""
    places = {p["code"]: p["short"] for p in data.PLACES}
    out = []
    for a, b in pairs:
        forward, reverse = sections.prices.journey(a, b), sections.prices.journey(b, a)
        if forward and reverse and (forward.cents, forward.list_cents) == (reverse.cents, reverse.list_cents):
            swap = '<svg class="ic to" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12h18M8 7l-5 5 5 5m8-10 5 5-5 5"/></svg>'
            label = f'{e(places[a])} {swap}<span class="sr">to or from</span> {e(places[b])}'
            out.append(f'<li><a class="jr" href="#reserve" data-from="{a}" data-to="{b}"><span>{label}</span>{sections.price_tag(a,b)}</a></li>')
        else:
            out.append(sections.journey_items([(a,b),(b,a)]))
    return "".join(out)


def nyc_airport_section() -> str:
    """Airport information aligned with the existing reservation and pickup policy."""
    links = [("JFK", "jfk"), ("LaGuardia", "laguardia"), ("Newark Liberty", "newark"), ("Teterboro", "teterboro")]
    ports = "".join(f'<li><a href="/airport-transfers/{path}">{e(name)} {icon("arrow", 15)}</a></li>' for name,path in links)
    return f"""
<section class="sec nyc-airport" id="airports" aria-labelledby="nyc-airport-h">
  {sections.head("Airport transfers", "nyc-airport-h", "From the Terminal to Your Destination.", centered=True)}
  <p class="lede nyc-centered">Whether you are arriving for business or returning home, your chauffeur coordinates pickup with your flight at JFK, LaGuardia, Newark Liberty or Teterboro.</p>
  <ul class="pillars row">
    <li><h3>Flight Monitoring</h3><p>Share your flight or tail number. Your pickup is adjusted when availability permits.</p></li>
    <li><h3>Meet &amp; Greet</h3><p>Choose baggage claim or curbside pickup; for private aviation, meet at the FBO or planeside where permitted.</p></li>
    <li><h3>Time to Arrive</h3><p>{_t("{airport_wait}")} minutes of complimentary airport waiting time, with luggage assistance.</p></li>
  </ul>
  <ul class="nyc-airport-links" aria-label="Airport pickup details">{ports}</ul>
</section>"""


def nyc_family_section() -> str:
    return f"""
<section class="sec nyc-family" id="child-seats" aria-labelledby="child-seats-h">
  {sections.head("Family travel", "child-seats-h", "Traveling With Children.", centered=True)}
  <p class="lede nyc-centered">Child seats are available on request at no additional charge. Include your child’s age and weight when booking so we can confirm a suitable seat is available.</p>
  <div class="nyc-center-action"><a class="btn btn-dark" href="#reserve">Reserve your journey</a></div>
</section>"""


def nyc_body(page: dict) -> str:
    """NYC search and booking intent: evaluate the service, see the fare, then reserve."""
    local = LOCAL_IDS | {"services", "insurance", "realtime", "airports"}
    service_heading, service_paras = page["sections"][0]
    cards = []
    for title, copy, code, href, cta in page["service_choices"]:
        mode = f' data-service="{("hourly" if code in ("hourly", "events") else "transfer")}"' if href == "#reserve" else ""
        cards.append(f'<li><a class="svc" href="{href}"{mode} data-kind="{code}">'
                     f'{images.img("services." + code)}<div class="svc-copy"><h3>{e(title)}</h3>'
                     f'<p>{e(copy)}</p><span class="more">{e(cta)}</span></div></a></li>')
    notes = "".join(f'<li><strong>{e(t)}</strong><p>{_t(d)}</p></li>' for t, d in page["steps"][2:])
    campaign_mark = (brand.lockup("compact", cls="campaign-mark", ids="skyline-v2", label="Celeste Luxury Limousine")
                     .replace(f'<circle r="100" fill="{brand.NAVY}"/>', '<circle r="96" fill="none" stroke="#FFFFFF" stroke-width="4"/>')
                     .replace(f'fill="{brand.NAVY}"', 'fill="#FFFFFF"'))
    hero = f"""
<section class="hero frame paused nyc-hero" aria-labelledby="hero-h">
  <div class="hero-copy">
    <p class="eyebrow">Private Black Car · NYC</p>
    <h1 id="hero-h">{e(page['h1'])}</h1>
    <p class="lede">{_t(page['lede'])}</p>
    <a class="btn btn-dark nyc-primary" href="#reserve" data-track="nyc_hero_cta">Check availability</a>
  </div>
  <div class="hero-visual">{sections._slide("nyc.hero", True).replace("<figcaption", campaign_mark + "<figcaption", 1)}</div>
</section>
<div class="nyc-breadcrumb frame">{_crumbs(page)}</div>
<div class="nyc-trust frame" aria-label="Travel with Celeste">
  <span>{icon('check', 17)} All-inclusive fares</span>
  <a href="#insurance">{icon('check', 17)} Commercially insured</a>
  <a href="#realtime">{icon('check', 17)} Real-time trip tracking</a>
</div>"""
    services = f"""
<section class="sec" id="services" aria-labelledby="nyc-services-h">
  {sections.head("Services", "nyc-services-h", service_heading, "".join(f'<p>{_t(p)}</p>' for p in service_paras))}
  <ul class="svc-cards nyc-services">{''.join(cards)}</ul>
</section>"""
    price_note = (f"<p>Tolls, congestion charges, airport parking and gratuity included. Select a route "
                  f"for your exact fare. Prices shown are per one-way journey, in either direction where marked.{e(sections.ESTIMATE_NOTE)}{sections.offer_note(page['routes'], hourly=True)}{sections.from_note()}</p>")
    pricing = f"""
<section class="sec" id="prices" aria-labelledby="prices-h">
  {sections.head("Prices", "prices-h", page['routes_h2'], price_note)}
  <div class="nyc-pricing">
    <div><h3 class="nyc-subtitle">Popular One-Way Fares</h3>
      <ul class="journeys">{nyc_journey_items(page['routes'])}</ul>
    </div>
    <aside id="how" aria-labelledby="how-h">
      <h3 class="nyc-subtitle" id="how-h">{e(page['steps_h2'])}</h3>
      {sections.fares()}
      <ul class="nyc-hourly-notes">{notes}</ul>
    </aside>
  </div>
</section>"""
    cabin = sections.cabin(
        intro="Between appointments or after a long flight, make yourself comfortable in a quiet, "
              "panoramic cabin. Individual leather captain’s chairs, Wi-Fi, fast charging and first-class "
              "amenities give you space to work or unwind. Flexible third-row seating accommodates family "
              "travel and luggage, as detailed below.",
        photo_slot="escalade.cabin", cargo_slot="escalade.cargo")
    return "".join([
        sections.header(local, page["path"]),
        '<main id="main" class="nyc-page">',
        hero, services, pricing, nyc_airport_section(), cabin, nyc_family_section(), sections.realtime(), sections.insurance(), sections.secure(),
        sections.faq(faqs(page), "NYC Chauffeur Service FAQ"),
        related(page), "</main>", sections.footer(local),
        sections.reserve_dialog([_t(p) for p in page["points"]], page["preset"]),
        sections.contact_dialog(), booking.dialog(),
    ])


def body(page: dict) -> str:
    if page is landing_pages.NYC:
        return nyc_body(page)
    return "".join([
        sections.header(LOCAL_IDS, page["path"]),
        '<main id="main">',
        hero(page), airports(page), routes(page), sections.secure(), prose(page), steps(page), sections.cabin(),
        sections.faq(faqs(page)), related(page),
        "</main>",
        sections.footer(LOCAL_IDS),
        sections.reserve_dialog([_t(p) for p in page["points"]], page["preset"]), sections.contact_dialog(),
        booking.dialog(),
    ])


def head(page: dict) -> str:
    photo = images.SLOTS["nyc.hero"] if page is landing_pages.NYC else None
    return seo.head_meta(seo.page_title(page), page["description"], page["path"],
                         seo.jsonld_page(page, faqs(page)),
                         image=(seo.SITE + photo.src, *photo.size) if photo else None)


# ------------------------------------------------------------------ the pages the menu opens
# Pricing and the FAQ (copy in landing_pages.MENU_PAGES), opened from the menu and the footer on every page. Each
# opens like a landing page (breadcrumb, kicker, H1) and is set like the home page section it replaced: the fares
# under the heading, followed by payment and cancellation; the questions beside it.
def _pricing(page: dict) -> str:
    return f"""
<section class="hero-page frame page-top" id="pricing" aria-labelledby="hero-h">
  {_crumbs(page)}
  <div class="hero-page-in">
    <div><p class="kicker">{e(page['eyebrow'])}</p><h1 id="hero-h" class="h1-page">{e(page['h1'])}</h1>
      <p class="lede" style="margin-top:18px">{sections.fares_note()}</p></div>
    {sections.fares()}
  </div>
</section>{fare_map.section(seo.TODAY.replace("-", ""))}{sections.secure()}"""


def site_faqs() -> list[tuple[str, str]]:
    """The FAQ page's questions (data.FAQS), with live figures filled; the one on the Solo & Couples Rate only while
    the rate is on."""
    asked = [(q, a) for q, a in data.FAQS if seo.RATE_TOKEN not in a or prices.rate_words()]
    return [(seo.fill(q), seo.fill(a)) for q, a in asked]


def _faq(page: dict) -> str:
    return f"""
<section class="hero-page frame page-top" id="faq" aria-labelledby="hero-h">
  {_crumbs(page)}
  <div class="questions">
    <div><p class="kicker">{e(page['eyebrow'])}</p><h1 id="hero-h" class="h1-page">{e(page['h1'])}</h1>
      <p class="lede">{sections.anything_else()}</p></div>
    <div class="faq">{sections.faq_items(site_faqs())}</div>
  </div>
</section>"""


MENU_MAIN = {landing_pages.PRICING["path"]: _pricing, landing_pages.FAQ["path"]: _faq}


def menu_body(page: dict) -> str:
    return "".join([
        sections.header(frozenset(), page["path"]),
        '<main id="main">', MENU_MAIN[page["path"]](page), "</main>",
        sections.footer(frozenset()),
        sections.reserve_dialog(sections.HOME_POINTS), sections.contact_dialog(),
        booking.dialog(),
    ])


def menu_head(page: dict) -> str:
    """Structured data for what the page shows: the FAQ page's questions, the Pricing page's rates."""
    faq = page is landing_pages.FAQ
    return seo.head_meta(seo.page_title(page), page["description"], page["path"],
                         seo.jsonld_menu_page(page, faqs=site_faqs() if faq else [], rates=not faq),
                         alternate=None if faq else "/pricing.md")
