"""Homepage sections, top to bottom. Each function returns one self-contained block.

Content comes from data.py (brand, services, places, vehicle, amenities, voice, FAQs, pricing) and
photographs from marketing/images.py (named slots); layout lives here; styling in static/site.css;
behaviour in static/site.js.
"""
from __future__ import annotations

import re
from html import escape as e

import data
import landing_pages
from . import brand, images, policy_text, prices
from .icons import icon

V = data.VOICE
P = data.PRICING
HOME_IDS = frozenset({"services", "cabin"})
# Pricing and the FAQ are pages of their own (landing_pages.MENU_PAGES); the menu and the footer open them.
# The reservation card and Contact us open as panels over every marketing page (reserve_dialog, contact_dialog),
# from any link to #reserve or #contact (static/site.js).
HOME_POINTS = ["Live Trip Tracking &amp; Sharing", "Complimentary onboard Wi-Fi", "All-inclusive pricing",
               policy_text.span("headline")]   # the cancellation policy in force (swapped when served)


def _to(anchor: str, local: frozenset) -> str:
    """In-page link when the section is on this page, otherwise the home page's section."""
    return f"#{anchor}" if anchor in local else f"/#{anchor}"


_money = prices.money


def copy_html(copy: prices.Copy) -> str:
    """Words that quote a price, as HTML: today's, marked with the regular ones site.js puts back when the launch
    offer ends."""
    if not copy.ends:
        return e(copy.now)
    return f'<span data-offer-ends="{e(copy.ends)}" data-later="{e(copy.later)}">{e(copy.now)}</span>'


def head(kicker: str, h2_id: str, h2: str, aside: str = "", *, centered: bool = False) -> str:
    """A section's opening: kicker over heading, and optionally a short passage (HTML) set to the right."""
    side = f'<div class="sec-aside">{aside}</div>' if aside else ""
    css = "sec-head section-heading--center" if centered else "sec-head"
    return (f'<div class="{css}"><div><p class="kicker">{e(kicker)}</p>'
            f'<h2 id="{h2_id}" class="h2">{e(h2)}</h2></div>{side}</div>')


def header(local: frozenset = HOME_IDS, current: str = "") -> str:
    """Links, the logo at the centre, Contact us and Reserve. On phones the links fold into the menu, and
    Contact us and Reserve become two tabs under the logo. The link to the page itself (current) is marked."""
    b = data.BRAND
    links = [(_to("services", local), "Services"), ("/airport-transfers", "Airports"),
             (_to("cabin", local), "The Escalade"), ("/pricing", "Pricing"), ("/faq", "FAQ")]
    mark = ' aria-current="page"'
    nav = "".join(f'<a href="{href}"{mark if href == current else ""}>{text}</a>' for href, text in links)
    return f"""
<header class="nav" id="top">
  <div class="frame nav-in">
    <button class="menu" type="button" aria-controls="menu" aria-expanded="false" aria-label="Menu">{icon('menu', 22, stroke=1.25)}</button>
    <nav class="links" id="menu" aria-label="Primary">{nav}</nav>
    <a class="brand" href="/" aria-label="{e(b['name'])} home">{brand.lockup("compact", "wm", motion="intro", ids="hd")}</a>
    <div class="nav-end"><a class="nav-contact" href="#contact" data-track="nav_contact">Contact Us</a>
      <a class="btn btn-line" href="#reserve" data-track="nav_cta">Reserve{icon('arrow-ne', 13)}</a></div>
  </div>
  <div class="frame tabs"><a href="#contact" data-track="tab_contact">Contact Us</a><a href="#reserve" data-track="tab_reserve">Reserve</a></div>
</header>"""


def _place_options(placeholder: str, selected: str = "") -> str:
    out = [f'<option value="">{e(placeholder)}</option>']
    for group in data.PLACE_GROUPS:
        out.append(f'<optgroup label="{e(group)}">')
        out += [f'<option value="{p["code"]}"{" selected" if p["code"] == selected else ""}>{e(p["name"])}</option>'
                for p in data.PLACES if p["group"] == group]
        out.append("</optgroup>")
    return "".join(out)


def _stepper(name: str, label: str, value: int, lo: int, hi: int) -> str:
    return f"""<div class="stepper" data-stepper>
      <span class="stepper-l" id="{name}-l">{label}</span>
      <button type="button" class="step-b" data-step="-1" aria-label="Fewer {label.lower()}">{icon('minus', 16)}</button>
      <output class="num" id="{name}" data-min="{lo}" data-max="{hi}" aria-labelledby="{name}-l" aria-live="polite">{value}</output>
      <button type="button" class="step-b" data-step="1" aria-label="More {label.lower()}">{icon('plus', 16)}</button>
    </div>"""


def pay_trust() -> str:
    """One line of reassurance at the moment of decision, worded the way checkout pages are."""
    p = data.PAYMENT
    return f'<p class="pay-trust">{icon("lock", 14)}Secure checkout with {e(p["processor"])}</p>'


def luggage_guide() -> str:
    rows = "".join(f'<li><b>{e(g)}</b><span>{e(f)}</span><small>{e(n)}</small></li>'
                   for g, f, n in data.VEHICLE["luggage_guide"])
    return (f'<ul class="guide-list">{rows}</ul>'
            '<p class="guide-note">Large = checked suitcase up to about 28 in. Carry-on = cabin-size roll-aboard '
            'or holdall. Golf bags, skis or a stroller? Add them in your notes.</p>')


def quote_panel(preset: tuple[str, str] = ("", "")) -> str:
    """The reservation card. `preset` pre-selects (pickup, destination) for a landing page.

    Journey, then party, then pickup time: choosing a time prices the trip at once (static/site.js), so the
    guests and luggage it is priced for are set before it.
    """
    origin, destination = preset
    hours = "".join(f'<option value="{h}"{" selected" if h == 4 else ""}>{h} hours</option>'
                    for h in range(P["hourly_min_hours"], P["hourly_max_hours"] + 1))
    return f"""<div class="quote" id="reserve">
      <form id="quote-form" class="quote-form" novalidate aria-labelledby="quote-h">
        <div class="quote-top">
          <h2 id="quote-h" class="quote-h">Reserve Your Chauffeur</h2>
          <div class="mode-tabs" role="tablist" aria-label="Type of reservation">
            <button type="button" role="tab" class="mt on" aria-selected="true" data-service="transfer">One way</button>
            <button type="button" role="tab" class="mt" aria-selected="false" data-service="hourly">By the hour</button>
          </div>
        </div>
        <div class="quote-bar">
          <label class="field"><span class="field-l">Pickup</span>
            <select id="q-from" required aria-describedby="q-err">{_place_options('Pickup area or airport', origin)}</select></label>
          <label class="field" data-for="transfer"><span class="field-l">Destination</span>
            <select id="q-to">{_place_options('Destination', destination)}</select></label>
          <label class="field" data-for="hourly" hidden><span class="field-l">Duration</span>
            <select id="q-hours">{hours}</select></label>
          <label class="field"><span class="field-l">Pickup date</span>
            <input id="q-date" type="date" required></label>
        </div>
        <input type="hidden" id="q-when">
        <div class="quote-party">
          <div class="steppers">{_stepper('q-pax', 'Guests', 1, 1, data.VEHICLE['max_passengers'])}
            {_stepper('q-bags', 'Large', 1, 0, 8)}{_stepper('q-carry', 'Carry-on', 1, 0, 8)}</div>
          <div class="fit" id="q-fit" aria-live="polite">
            <div class="fit-bar"><i id="q-fit-bar"></i></div>
            <p class="fit-tx"><span id="q-fit-tx">Fits comfortably</span>
              <button type="button" class="link" id="q-fit-help" aria-expanded="false" aria-controls="q-guide">What fits?</button></p>
          </div>
          <div class="guide" id="q-guide" hidden>{luggage_guide()}</div>
        </div>
        <div class="slots">
          <p class="slots-msg" id="q-slots-msg" aria-live="polite">Choose your journey and date to see available pickup times.</p>
          <div class="slot-grid" id="q-slot-grid" role="group" aria-label="Available pickup times, New York time"></div>
          <p class="slots-legend" id="q-slots-legend" hidden>Times marked <b>on request</b> sit close to another
            trip — we confirm them personally, usually within the hour.</p>
          <p class="limited">{e(data.OPERATIONS['availability_note'])}</p>
        </div>
        <p class="err" id="q-err" role="alert" hidden></p>
        <div class="quote-go">
          {pay_trust()}
          <button class="btn btn-dark btn-lg" type="submit" data-track="quote_submit">Reserve</button>
        </div>
      </form>

      <div class="result" id="quote-result" hidden aria-live="polite">
        <div class="result-tx">
          <p class="result-route" id="r-route"></p>
          <p class="result-price num"><span id="r-price"></span> <s class="was" id="r-was"></s></p>
          <p class="offer" id="r-offer" hidden></p>
          <p class="result-meta" id="r-meta"></p>
          <ul class="result-msgs" id="r-msgs"></ul>
          <div class="alts" id="r-alts"></div>
        </div>
        <div class="result-go">
          <button class="btn btn-dark btn-block btn-lg" id="r-book" type="button" data-track="reserve_start">Reserve</button>
          <button class="btn btn-line btn-block" id="r-edit" type="button">Change details</button>
          {pay_trust()}
        </div>
      </div>
    </div>"""


def _close() -> str:
    return f'<div class="panel-hd"><button class="x" type="button" data-close aria-label="Close">{icon("plus", 22, "ic x-ic")}</button></div>'


def reserve_dialog(points: list[str], preset: tuple[str, str] = ("", "")) -> str:
    """The reservation card and, beneath it, the page's short reassurances (each already HTML-safe), in a panel
    over the page. Reserve in the header and every link to #reserve open it (static/site.js), so the page
    itself opens on its photographs. A journey we arrange personally continues in the same panel."""
    items = "".join(f"<li>{p}</li>" for p in points)
    return f"""
<dialog class="panel panel-wide" id="reserve-sheet" aria-labelledby="quote-h">
  {_close()}
  <div class="booking" id="booking">
    {quote_panel(preset)}
    <ul class="points">{items}</ul>
  </div>
  {arrange_form()}
</dialog>"""


def contact_dialog() -> str:
    """Contact us: the reservations line and inbox, a tap away, in a small panel over the page."""
    b = data.BRAND
    return f"""
<dialog class="panel panel-contact" id="contact-sheet" aria-labelledby="contact-h">
  {_close()}
  <div class="contact">
    <p class="kicker">{e(data.OPERATIONS['hours_label'])}</p>
    <h2 id="contact-h" class="h2">Contact Us</h2>
    <ul class="contact-list">
      <li><a href="tel:{e(b['phone_raw'])}">{icon('phone', 20, stroke=1.4)}<span><small>Call</small>{e(b['phone_display'])}</span></a></li>
      <li><a href="mailto:{e(b['email'])}">{icon('mail', 20, stroke=1.4)}<span><small>Email</small>{e(b['email'])}</span></a></li>
    </ul>
  </div>
</dialog>"""


def _slide(slot: str, first: bool) -> str:
    """One hero slide: its photograph (breathing slowly, site.css) and, if it has one, its caption."""
    photo = images.SLOTS[slot]
    caption = f'<figcaption class="caption">{e(photo.caption)}</figcaption>' if photo.caption else ""
    return f'<figure class="hero-slide">{images.img(slot, priority=first)}{caption}</figure>'


def hero() -> str:
    # The H1 carries the descriptive phrase (small line) and the brand line (large): Google reads both,
    # the reader sees the eyebrow over the headline.
    slides = "".join(_slide(s, i == 0) for i, s in enumerate(images.hero_slides()))
    return f"""
<section class="hero frame paused" aria-labelledby="hero-h">
  <div class="hero-copy">
    <h1 id="hero-h"><span class="eyebrow">Private Chauffeur Service · <span class="nw">Tri-State Area</span></span> First Class, <br><em>Door&nbsp;to&nbsp;Door.</em></h1>
    <p class="lede">A Cadillac Escalade and a chauffeur who follows your flight. Tolls, parking and gratuity are in the price. <span class="nw">The quote is the receipt.</span></p>
    <div class="hero-go"><a class="btn btn-line" href="#reserve" data-track="hero_price">See your price</a>{_airport_from()}</div>
  </div>
  <div class="hero-visual">{slides}</div>
</section>"""


def _airport_from() -> str:
    """"Airport rides from $150" beside the hero's button; '' if none is priced instantly."""
    fare = prices.airport_from()
    if not fare:
        return ""
    now, later = (f"Airport rides from {_money(c)}" for c in (fare.cents, fare.list_cents))
    return f'<span class="hero-from">{copy_html(prices.Copy(now, later, fare.offer["ends"] if fare.offer else ""))}</span>'


def services() -> str:
    """Services with a photo slot (images.py) as cards, in data.SERVICES order; the rest listed beneath."""
    cards, more = [], []
    for code, title, text, how in data.SERVICES:
        href, cta = ("#contact", "Open an account") if how == "inquiry" else ("#reserve", "Reserve")
        slot = images.service_slot(code)
        (cards if slot else more).append(
            f'<li><a class="svc" href="{href}" data-service="{how}" data-kind="{code}">'
            f'{images.img(slot) if slot else ""}<h3>{e(title)}</h3><p>{e(text)}</p>'
            f'<span class="more">{cta}</span></a></li>')
    rest = f'<ul class="svc-more">{"".join(more)}</ul>' if more else ""
    return f"""
<section class="sec" id="services" aria-labelledby="svc-h">
  {head("Services", "svc-h", "Wherever the Day Takes You.")}
  <ul class="svc-cards">{"".join(cards)}</ul>{rest}
  <p class="svc-links">Flying? See how pickups work at <a href="/airport-transfers/newark">Newark</a>,
    <a href="/airport-transfers/jfk">JFK</a>, <a href="/airport-transfers/laguardia">LaGuardia</a> and
    <a href="/airport-transfers/teterboro">Teterboro</a>.</p>
</section>"""


def escalade_showcase() -> str:
    """Homepage-only showcase, preserving the approved imagery beneath live, readable text."""
    return f"""
<section class="escalade-reference" id="cabin" aria-labelledby="cabin-h">
  <div class="cabin-head">
    <p class="kicker">The Celeste Escalade</p>
    <h2 id="cabin-h" class="h2">A Private Lounge That Happens to Move.</h2>
    <p class="lede">Step into a quiet, panoramic cabin built like a private suite between destinations. Individual leather captain’s chairs put onboard Wi-Fi, fast charging, and first-class amenities right at your armrest—whether you’re prepping for a meeting or decompressing after a flight. Traveling with family or heavy bags? Generous third-row seating and a spacious cargo area fit everyone comfortably without sacrificing an inch of legroom.</p>
  </div>
  <div class="escalade-editorial escalade-editorial-original">
    <figure class="escalade-hires escalade-hires-cabin">
      {images.img("escalade.cabin")}
      <figcaption>The Celeste Escalade</figcaption>
    </figure>
    <figure class="escalade-hires escalade-hires-exterior">
      {images.img("escalade.exterior")}
      <figcaption>Seating &amp; luggage</figcaption>
    </figure>
    <figure class="escalade-hires escalade-hires-cargo">
      {images.img("escalade.cargo")}
      <figcaption>Cargo · Third row folded</figcaption>
    </figure>
    <div class="escalade-copy-grid escalade-cabin-type">
      <div>
        <h3>A private lounge, <em>curb to curb.</em></h3>
        <p>Every Celeste journey takes place in a Cadillac Escalade ESV—outfitted with individual leather captain’s chairs, high-speed Wi-Fi, and a dual-pane panoramic roof. Quiet, spacious, and configured so you never travel in a cramped backseat.</p>
        <a class="escalade-reference-reserve" href="#reserve" data-track="cabin_cta">Check rates &amp; reserve <span aria-hidden="true">→</span></a>
      </div>
      <dl>
        <div><dt>First-class amenities</dt><dd>Complimentary snacks and VOSS water at your seat.</dd></div>
        <div><dt>Wi-Fi &amp; fast charging</dt><dd>High-speed onboard connectivity and at-seat power to work or unwind.</dd></div>
        <div><dt>Tailored environment</dt><dd>Climate and audio prepared to your preference.</dd></div>
      </dl>
    </div>
    <div class="escalade-copy-grid escalade-fit-type">
      <div>
        <h3>Room for <em>up to six.</em></h3>
        <p>Built on Cadillac’s extended ESV wheelbase, with full third-row comfort and expansive cargo. The third row folds flat for extra luggage when traveling with fewer guests.</p>
        <p class="escalade-fit-note">Bringing strollers, golf clubs, or winter gear? Add them to your reservation notes.</p>
      </div>
      <table aria-label="Seating and luggage capacity">
        <thead><tr><th scope="col">Guests</th><th scope="col">Large suitcases</th><th scope="col">Carry-ons</th></tr></thead>
        <tbody>
          <tr><th scope="row">1–3</th><td>6</td><td>4</td></tr>
          <tr><th scope="row">4</th><td>4</td><td>4</td></tr>
          <tr><th scope="row">5–6</th><td>2</td><td>3</td></tr>
        </tbody>
      </table>
    </div>
  </div>
</section>"""


def _cabin_photo() -> str:
    """Show one static cabin photo, without gallery navigation."""
    return f'<figure class="gallery cabin-photo">{images.img("cabin.1")}</figure>'


def _fit_cards() -> str:
    """What fits for each party (data.VEHICLE["luggage_guide"]), the counts set large."""
    cards = []
    for guests, fits, setup in data.VEHICLE["luggage_guide"]:
        large, carry = re.findall(r"\d+", fits)
        cards.append(f'<li><h4>{e(guests)}</h4><p><b class="num">{large}</b> large <i>+</i> '
                     f'<b class="num">{carry}</b> carry-ons</p><small>{e(setup)}</small></li>')
    return "".join(cards)


def _amenities() -> str:
    """Everything on board (data.AMENITIES), folded away until asked for."""
    groups = []
    for g in data.AMENITY_GROUPS:
        items = "".join(f'<li>{e(a["label"])}</li>'
                        for a in data.AMENITIES.values() if a["available"] and a["group"] == g)
        if items:
            groups.append(f'<div><h3 class="kicker">{e(g)}</h3><ul>{items}</ul></div>')
    return (f'<details class="amenities"><summary>See every onboard amenity</summary>'
            f'<div class="amen-grid">{"".join(groups)}</div></details>')


def cabin() -> str:
    """The Escalade (the Cabin First design, docs/design-drafts/celeste-cabin-first): the heading centred over the
    cabin's photographs, then its signatures, what fits and every amenity. On every landing page too."""
    feats = "".join(f'<li><h3>{e(t)}</h3><p>{e(d)}</p></li>' for _, t, d in data.VEHICLE["features"])
    return f"""
<section class="sec cabin" id="cabin" aria-labelledby="cabin-h">
  <div class="cabin-head">
    <p class="kicker">The Celeste Escalade</p>
    <h2 id="cabin-h" class="h2">A Private Lounge That Happens to Move.</h2>
    <p class="lede">Step into a quiet, panoramic cabin built like a private suite between destinations. Individual leather captain’s chairs put onboard Wi-Fi, fast charging, and first-class amenities right at your armrest—whether you’re prepping for a meeting or decompressing after a flight. Traveling with family or heavy bags? Generous third-row seating and a spacious cargo area fit everyone comfortably without sacrificing an inch of legroom.</p>
    <div class="cabin-go"><a class="btn btn-dark" href="#reserve" data-track="cabin_cta">Reserve your Escalade</a>
      <a class="more" href="#fits">See what fits</a></div>
  </div>
  {_cabin_photo()}
  <ul class="pillars row">{feats}</ul>
  <div class="fits" id="fits">
    <div class="sec-head"><div><p class="kicker">Seating &amp; Luggage</p><h3 class="h2">What Fits.</h3></div>
      <div class="sec-aside"><p>The more seats you need, the less room there is for luggage.</p></div></div>
    <ul class="fit-cards">{_fit_cards()}</ul>
    <p class="fit-note">Large cases are checked bags up to about 28 in. Carry-ons are cabin-size roll-aboards or holdalls.
      Bringing golf clubs, skis or a stroller? Add them in your reservation notes so we can confirm the fit.</p>
    <figure class="fit-cargo">
      {images.img("cargo")}
      <figcaption><span class="kicker">Cargo Space</span>
        <span class="fit-cargo-note">Shown with the third row folded. Illustrative photo.</span></figcaption>
    </figure>
  </div>
  {_amenities()}
</section>"""


def step_items(steps: list[tuple[str, str]]) -> str:
    """Numbered steps from (title, text) pairs, both already HTML-safe."""
    return "".join(f'<li><span class="n num">{i:02d}</span><h3>{t}</h3><p>{d}</p></li>'
                   for i, (t, d) in enumerate(steps, 1))


ESTIMATE_NOTE = ("" if P["approved"] else
                 " These are estimated fares. We confirm your price before you pay.")


# The introductory offer on built pages. Pages are generated ahead of time, so every offer price carries its
# end date (data-offer-ends) and site.js puts the regular price back once it has passed, even before the
# next build; words that quote a price do the same (copy_html). Every price here is marketing/prices.py's.
def _offer_price(fare: prices.Fare) -> str:
    if not fare.offer:
        return f'<b class="num">{_money(fare.list_cents)}</b>'
    return (f'<b class="num" data-offer>{_money(fare.cents)}</b>'
            f'<s class="num" data-regular>{_money(fare.list_cents)}</s>')


def _offer_attr(offer: dict | None) -> str:
    return f' data-offer-ends="{e(offer["ends"])}"' if offer else ""


def offer_note(pairs=(), *, hourly: bool = False) -> str:
    """One line explaining the introductory offer (HTML) beside the prices it applies to: the journeys `pairs`, and
    the hourly rate if shown. '' when none of them carries it (no offer runs, or none of them is priced instantly).
    Once per page: a page that strikes a regular price through says why exactly once (the fare map relies on it)."""
    fares = [prices.journey(a, b) for a, b in pairs] + ([prices.hourly()] if hourly else [])
    offer = next((f.offer for f in fares if f and f.offer), None)
    if not offer:
        return ""
    return f' <span data-offer-note{_offer_attr(offer)}>{e(prices.offer_sentence(offer))}</span>'


def price_tag(origin: str, destination: str) -> str:
    """'from $X' markup for a journey, with the launch offer if one is running; '' if not instantly priced."""
    fare = prices.journey(origin, destination)
    if not fare:
        return ""
    return f'<span class="jr-p"{_offer_attr(fare.offer)}><small>from</small>{_offer_price(fare)}</span>'


def route(origin: str, destination: str) -> str:
    """'Newark → Midtown' with a drawn arrow (the fonts carry no arrow glyph)."""
    places = {p["code"]: p for p in data.PLACES}
    return (f'{e(places[origin]["short"])} {icon("arrow", 14, "ic to")}<span class="sr">to</span> '
            f'{e(places[destination]["short"])}')


def journey_items(pairs) -> str:
    """Tappable journeys: each pre-fills the form and shows the live price."""
    out = []
    for a, b in pairs:
        tag = price_tag(a, b)
        if tag:
            out.append(f'<li><a class="jr" href="#reserve" data-from="{a}" data-to="{b}">'
                       f'<span>{route(a, b)}</span>{tag}</a></li>')
    return "".join(out)


def fares_note() -> str:
    """What every price includes, and the introductory offer while one runs (HTML): the Pricing page's lede."""
    return (f"Every price includes tolls, congestion charges and gratuity.{e(ESTIMATE_NOTE)}"
            f"{offer_note(data.POPULAR_JOURNEYS, hourly=True)}")


def fares() -> str:
    """The hourly rate beside the popular journeys, each tappable for its live price: the Pricing page's fares."""
    hour = prices.hourly()
    return f"""<div class="pricing-in">
    <div class="hourly-card">
      <p class="kicker">By the hour</p>
      <p class="hourly-price num"{_offer_attr(hour.offer)}>{_offer_price(hour)}<span>/hour</span></p>
      <p>All-inclusive, {P['hourly_min_hours']}-hour minimum. Your chauffeur stays with you between appointments.</p>
      <a class="btn btn-dark" href="#reserve" data-service="hourly" data-track="hourly_cta">Reserve by the hour</a>
    </div>
    <ul class="journeys">{journey_items(data.POPULAR_JOURNEYS)}</ul>
  </div>"""


def insurance() -> str:
    """Customer-facing summary of standard TLC for-hire insurance minimums."""
    policy = data.INSURANCE
    cards = "".join(
        f'<li><h3>{e(limit)}</h3><p>{e(label)}</p></li>'
        for limit, label in policy["limits"]
    )
    return f"""
<section class="sec" id="insurance" aria-labelledby="insurance-h">
  {head("Travel with peace of mind", "insurance-h", "Commercially Insured.", centered=True)}
  <p class="lede" style="max-width:52ch;margin:0 auto 32px;text-align:center">The Celeste Escalade is covered by commercial for-hire insurance. New York City TLC sets these minimums for black cars carrying 1–7 passengers.</p>
  <ul class="pillars row">{cards}</ul>
  <p class="fine">Coverage is subject to policy terms, conditions and exclusions. <a href="{e(policy['source'], quote=True)}">View NYC TLC insurance requirements.</a></p>
</section>"""


def secure() -> str:
    """Book with confidence: how payment is protected, in the words clients know from checkout pages."""
    p = data.PAYMENT
    logo_files = {
        "Stripe": "stripe.svg", "Klarna": "klarna.svg", "Apple Pay": "apple-pay.svg",
        "Google Pay": "google-pay.svg", "Visa": "visa.svg", "Mastercard": "mastercard.svg",
        "American Express": "amex.svg", "Discover": "discover.jpg",
    }

    def mark(name: str, *, inline: bool = False) -> str:
        asset = logo_files.get(name)
        if not asset:
            return "" if inline else e(name)
        alt = "" if inline else e(name)
        cls = "pay-logo-inline" if inline else "pay-logo"
        width, height = (44, 19) if inline else (56, 36)
        return (f'<img class="{cls}" src="/static/payments/{asset}" alt="{alt}" '
                f'width="{width}" height="{height}" loading="lazy" decoding="async">')

    pay_later = p.get("pay_later")
    later = (f" {e(pay_later)}{mark(pay_later, inline=True)} appears at checkout when available."
             if pay_later else "")
    items = [   # (title, text) as HTML; the cancellation card is worded from the policy in force
        (e(f"Secure Checkout With {p['processor']}") + mark(p["processor"], inline=True),
         e(f"{p['processor']} processes your payment. Celeste never receives your card number.")),
        ("Payment Methods",
         "Checkout shows the cards and wallets available for your trip." + later),
        (policy_text.span("title"),
         policy_text.span("summary") + " Cancel online from your trip page; refunds go straight back to your "
         "original payment method."),
        ("Your Confirmation",
         "Your fare includes tolls, congestion charges and gratuity. Your confirmation and receipt arrive by "
         "email the moment you pay."),
    ]
    cards = "".join(f'<li><h3>{t}</h3><p>{d}</p></li>' for t, d in items)
    marks = "".join(f"<li>{mark(m)}</li>" for m in p["wallets"] + p["cards"])
    return f"""
<section class="sec" id="secure" aria-labelledby="secure-h">
  {head("Book with confidence", "secure-h", "Payment and Cancellation.", centered=True)}
  <ul class="pillars row">{cards}</ul>
  <ul class="pay-marks" aria-label="Accepted payment methods">{marks}</ul>
</section>"""


def realtime() -> str:
    return f"""
<section class="sec split" id="realtime" aria-labelledby="rt-h">
  {head("On the day", "rt-h", "Follow Your Chauffeur’s Arrival.", centered=True)}
  <div class="split-tx">
    <p class="lede">Find your chauffeur’s name and license plate on your private trip page. Once your chauffeur is on the way,
      the map shows the latest location and when it was updated.</p>
    <ul class="ticks">
      <li>Send a location-only link to someone meeting you</li>
      <li>Add the pickup to your calendar in one tap</li>
      <li>Location is visible only during your journey, then deleted</li>
    </ul>
  </div>
  <figure class="phone" aria-label="Example of a trip page">
    <span class="example">Example</span>
    <div class="ph-top"><b>Chauffeur on the Way</b><span class="live"><i></i>Live</span></div>
    <svg class="ph-map" viewBox="0 0 300 200" aria-hidden="true">
      <path class="road" d="M-10 150 C 60 140, 90 90, 150 95 S 250 60, 310 40"/>
      <path class="road thin" d="M40 -10 C 60 60, 80 120, 70 210"/><path class="road thin" d="M200 -10 C 210 70, 230 140, 260 210"/>
      <circle class="me" cx="232" cy="66" r="7"/>
      <g class="carpin" transform="translate(132 98)"><circle r="15"/><path d="M-7 3h14M-8 0l1.5-4.5h13L8 0v4h-16z"/></g>
    </svg>
    <div class="ph-meta"><span>Updated 6 s ago</span><span>Cadillac Escalade</span></div>
    <div class="ph-card"><span class="av">A</span><div><b>Your chauffeur</b><small>Arriving at your door</small></div>
      <span class="plate">ABC·123</span></div>
  </figure>
</section>"""


def arrange_form() -> str:
    """A journey we cannot reserve online is arranged personally: site.js writes the trip into the details,
    the guest adds how to reach them, and it goes to /api/inquiries. Shown in the reservation panel in place
    of the card."""
    return """<form class="custom arrange" id="arrange" novalidate aria-labelledby="arrange-h" hidden>
      <h2 class="quote-h" id="arrange-h">Arrange This Journey</h2>
      <p class="arrange-lede">We will plan the timing, the route and the details, and reply personally with a firm price.</p>
      <label>Occasion<select name="topic">
        <option>An event or occasion</option>
        <option>A long-distance journey</option>
        <option>A multi-stop day</option>
        <option>Something else</option></select></label>
      <label>Name<input name="name" autocomplete="name" maxlength="100"></label>
      <label>Email<input name="email" type="email" autocomplete="email" required maxlength="254"></label>
      <label>Phone<input name="phone" type="tel" autocomplete="tel" maxlength="25"></label>
      <label>Details<textarea name="message" rows="3" maxlength="1500" required
        placeholder="Dates, times, places, number of guests"></textarea></label>
      <input name="website" class="hp" tabindex="-1" autocomplete="off" aria-hidden="true" readonly>
      <button class="btn btn-dark btn-block" type="submit">Send</button>
      <p class="form-out" role="status"></p>
      <button class="link" type="button" id="arrange-back">Back to your journey</button>
    </form>"""


def faq_items(items: list[tuple[str, str | prices.Copy]]) -> str:
    """Questions that open to their answers, the first one open."""
    def answer(a: str | prices.Copy) -> str:
        return copy_html(a) if isinstance(a, prices.Copy) and a.ends else \
            policy_text.answer(a.now if isinstance(a, prices.Copy) else a)
    return "".join(f'<details{" open" if i == 0 else ""}><summary>{e(q)}</summary><p>{answer(a)}</p>'
                   '</details>' for i, (q, a) in enumerate(items))


def anything_else() -> str:
    """The line under the questions (HTML)."""
    return f'Anything else? <a href="mailto:{e(data.BRAND["email"])}">{e(data.BRAND["email"])}</a>'


def faq(items: list[tuple[str, str | prices.Copy]], heading: str = "Before You Reserve.") -> str:
    """A landing page's own questions. The site's questions (data.FAQS) are the FAQ page."""
    return f"""
<section class="sec questions" id="faq" aria-labelledby="faq-h">
  <div><p class="kicker">Questions</p><h2 id="faq-h" class="h2">{e(heading)}</h2>
    <p class="lede">{anything_else()}</p></div>
  <div class="faq">{faq_items(items)}</div>
</section>"""


def closing() -> str:
    return f"""
<section class="last" aria-labelledby="cta-h">
  <h2 id="cta-h" class="h2">{e(V['tagline'])}</h2>
  <a class="btn btn-dark btn-lg" href="#reserve" data-track="closing_cta">Reserve</a>
</section>"""


FOOTER_GROUPS = [
    ("Airports", ["/airport-transfers/newark", "/airport-transfers/jfk", "/airport-transfers/laguardia",
                  "/airport-transfers/teterboro"]),
    ("Chauffeur Service", ["/nyc-chauffeur-service", "/nj-limo-service", "/airport-transfers"]),
]


def footer(local: frozenset = HOME_IDS) -> str:
    b = data.BRAND
    authority = f'<p>{e(b["authority_display"])}</p>' if b.get("authority_display") else ""
    groups = "".join(
        f'<div><p class="foot-h">{e(title)}</p><ul>'
        + "".join(f'<li><a href="{path}">{e(landing_pages.BY_PATH[path]["link"])}</a></li>' for path in paths)
        + "</ul></div>" for title, paths in FOOTER_GROUPS)
    # The Stars link carries no address in the page: /stars answers only while the programme is on, and a crawler
    # reads a hidden link's address all the same (a broken link on every page). site.js gives it one when it's on.
    return f"""
<footer class="foot frame">
  <div class="foot-top">
    <a class="foot-logo" href="/" aria-label="{e(b['name'])} home">{brand.lockup("primary", motion="reveal", ids="ft")}</a>
    <nav aria-label="Footer"><a href="{_to('services', local)}">Services</a><a href="/pricing">Pricing</a>
      <a data-stars-link hidden>{e(data.STARS['name'])}</a>
      <a href="#contact">Contact</a><a href="/faq">FAQ</a><a href="/terms">Terms</a>
      <a href="/privacy">Privacy</a><a href="/accessibility">Accessibility</a></nav>
    <address id="contact"><a href="tel:{e(b['phone_raw'])}">{e(b['phone_display'])}</a><a href="mailto:{e(b['email'])}">{e(b['email'])}</a></address>
  </div>
  <div class="foot-base">
    <div class="foot-links">{groups}</div>
    <div class="foot-fine">
      {authority}
      <p class="areas">{e(b['descriptor'])} across New Jersey, New York City, Westchester, Long Island, Fairfield County
        and Philadelphia.</p>
      <p class="fine">© <span data-year></span> {e(b['name'])}. {e(data.OPERATIONS['hours_label'])}.</p>
    </div>
  </div>
</footer>
<nav class="mbar" id="mbar" aria-label="Reserve"><a class="btn btn-dark btn-block" href="#reserve" data-track="mobile_cta">Reserve</a></nav>"""
