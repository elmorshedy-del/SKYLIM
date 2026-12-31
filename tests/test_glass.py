"""Regression checks for the approved Celeste light-glass visual release."""
from pathlib import Path
import re

import landing_pages
from marketing import page

ROOT = Path(__file__).resolve().parents[1]


def test_light_glass_uses_live_booking_forms_on_every_marketing_page():
    docs = [page.render()]
    docs.extend(page.render_landing(p) for p in landing_pages.PAGES)
    docs.extend(page.render_menu(p) for p in landing_pages.MENU_PAGES)
    for doc in docs:
        assert '<body class="celeste-glass">' in doc
        assert re.search(r'<script type="module" src="/static/glass.js\?v=[0-9a-f]{12}"></script>', doc)
        assert '<script src="/static/site.js?v=' in doc
        for key in ('quote-form', 'reserve-sheet', 'contact-sheet', 'book-form'):
            assert doc.count(f'id="{key}"') == 1
        assert 'Design preview only' not in doc
    assert page.render().count('class="svc-copy"') == 4


def test_reference_mobile_photo_and_original_service_tile_grid():
    css = (ROOT / 'static/glass.css').read_text()
    assert 'aspect-ratio:0.88' in css
    assert 'object-position:100% 78%' in css
    assert 'margin-top:-124px' in css
    assert 'grid-template-columns:repeat(4,minmax(0,1fr))' in css
    assert 'grid-template-columns:repeat(2,minmax(0,1fr))' in css
    assert 'prefers-reduced-transparency' in css


def test_new_optics_script_is_presentation_only():
    js = (ROOT / 'static/glass.js').read_text()
    assert 'MIT License' in js
    assert 'feDisplacementMap' in js
    for prohibited in ('fetch(', 'XMLHttpRequest', 'new FormData(', 'localStorage', 'checkout.stripe.com'):
        assert prohibited not in js


def test_app_template_uses_shared_material():
    template = (ROOT / 'app/templates/base.html').read_text()
    assert 'class="celeste-app-glass"' in template
    assert '/static/glass-app.css' in template
    assert '/static/glass.js' in template
    assert 'href="/#reserve"' in template
    assert 'href="/#contact"' in template


def test_public_navigation_scrolls_and_mobile_reserve_remains_fixed():
    css = (ROOT / 'static/glass.css').read_text()
    app_css = (ROOT / 'static/glass-app.css').read_text()
    template = (ROOT / 'app/templates/base.html').read_text()
    assert '.celeste-glass .nav{position:relative;' in css
    assert '.celeste-app-glass .public-glass-nav{position:relative;' in app_css
    assert '.celeste-app-glass .public-glass-reserve{position:fixed;' in app_css
    assert 'id="public-glass-reserve"' in template
    assert 'href="/#reserve">Reserve</a>' in template
    for doc in [page.render(), *(page.render_landing(p) for p in landing_pages.PAGES), *(page.render_menu(p) for p in landing_pages.MENU_PAGES)]:
        assert 'id="top"' in doc
        assert 'class="mbar" id="mbar"' in doc
    assert "mbar.classList.toggle('show', !es[0].isIntersecting)" in (ROOT / 'static/site.js').read_text()


def test_marketing_closing_is_one_brand_signoff():
    docs = [page.render(), *(page.render_landing(p) for p in landing_pages.PAGES), *(page.render_menu(p) for p in landing_pages.MENU_PAGES)]
    for doc in docs:
        footer = re.search(r'<footer\b[^>]*>.*?</footer>', doc, re.S).group()
        assert 'id="cta-h"' in footer
        assert 'class="foot-logo"' in footer
        assert 'data-track="closing_cta"' in footer
        assert doc.count('id="cta-h"') == doc.count('data-track="closing_cta"') == 1
        assert '<section class="last"' not in doc
        assert 'id="mbar"' in doc
        for url in ('/pricing','/faq','/terms','/privacy','/accessibility'):
            assert f'href="{url}"' in footer
        assert 'data-stars-link hidden' in footer


def test_booking_mode_selector_has_balanced_touch_targets():
    css = (ROOT / 'static/glass.css').read_text()
    assert '.celeste-glass .panel .mode-tabs' in css
    assert re.search(r'\.celeste-glass \.panel \.mode-tabs[^\{]*\{[^}]*grid-template-columns:repeat\(2,minmax\(0,1fr\)\)', css)
    assert re.search(r'\.celeste-glass \.panel \.mode-tabs \.mt\{[^}]*min-height:(4[4-9]|[5-9][0-9])px', css)
    doc = page.render()
    assert 'role="tab" class="mt on" aria-selected="true" data-service="transfer"' in doc
    assert 'role="tab" class="mt" aria-selected="false" data-service="hourly"' in doc
    assert 'data-for="hourly" hidden' in doc


def test_original_bodoni_optical_cuts_survive_visual_overrides():
    """The December 3 type system uses optical size 18 / 12 for legible hairlines."""
    css = (ROOT / 'static/glass.css').read_text()
    app = (ROOT / 'static/glass-app.css').read_text()
    site = (ROOT / 'static/site.css').read_text()
    for styles, selector, weight, opsz in (
        (css, '.celeste-glass .hero h1', 430, 18),
        (css, '.celeste-glass .escalade-editorial-original h3', 465, 12),
        (css, '.celeste-glass .brand-slogan', 465, 12),
        (app, '.celeste-app-glass .legal h1', 430, 18),
        (app, '.celeste-app-glass .legal h2', 465, 12),
    ):
        rule = re.search(re.escape(selector) + r'\{([^}]+)\}', styles).group(1)
        assert f'font:{weight} ' in rule
        assert 'font-optical-sizing:none' in rule
        assert f'font-variation-settings:"opsz" {opsz}' in rule
    assert '.stars-home .h2{color:inherit}' in site
    assert not re.search(r'\.stars-home \.h2\{[^}]*font:', site)
    assert not re.search(r'\.stars-home \.h2\{[^}]*font-size:', site)
    assert '<em>' not in (ROOT / 'marketing/stars_section.py').read_text()
    assert '<em>' not in (ROOT / 'marketing/sections.py').read_text()


def test_dialog_motion_uses_shared_native_responsive_presentation():
    css = (ROOT / 'static/glass.css').read_text()
    assert '--dialog-motion-duration:200ms' in css
    assert '--dialog-motion-duration:500ms' in css
    assert 'cubic-bezier(.32,.72,0,1)' in css
    assert 'scale(.95)' in css
    assert 'translate3d(0,100%,0)' in css
    assert '@starting-style' in css and 'overlay' in css and 'allow-discrete' in css
    assert 'celeste-dialog-enter' in css
    assert 'prefers-reduced-motion:reduce' in css and 'animation:none!important' in css
    for doc in [page.render(), *(page.render_landing(p) for p in landing_pages.PAGES), *(page.render_menu(p) for p in landing_pages.MENU_PAGES)]:
        for key in ('reserve-sheet', 'contact-sheet', 'book'):
            assert re.search(r'<dialog\b[^>]*id="' + key + '"', doc)


def test_booking_flow_progress_and_motion_preserve_native_forms():
    doc = page.render()
    css = (ROOT / 'static/glass.css').read_text()
    js = (ROOT / 'static/site.js').read_text()
    assert 'id="book-progress"' in doc
    assert 'aria-current="step"' in doc
    assert 'id="r-title"' in doc
    assert 'celeste-flow-enter' in css
    assert '250ms cubic-bezier(0,0,0,1)' in css
    assert 'function swapFlow(' in js
    assert 'result.hidden = false' not in js
    assert 'progress.hidden = n === 4' in js
    for pane in range(1, 5):
        assert doc.count(f'data-pane="{pane}"') == 1
    assert '/api/bookings' in js and 'window.location.assign(r.checkout_url)' in js
    assert 'id="book-next"' in doc and 'name="accept" required' in doc


def test_nyc_landing_preserves_search_intent_and_live_quote_paths():
    from marketing import landing, seo
    from html import escape
    import json
    doc = page.render_landing(landing_pages.NYC)
    assert doc.count("<h1 ") == 1
    assert 'data-slot="nyc.hero"' in doc and 'fetchpriority="high" data-slot="nyc.hero"' in doc
    assert 'data-slot="nyc.hero"' not in page.render()
    assert 'data-slot="nyc.hero"' not in page.render_landing(landing_pages.NEW_JERSEY)
    for a, b in landing_pages.NYC["routes"]:
        assert f'data-from="{a}" data-to="{b}"' in doc
    assert doc.count('class="jr" href="#reserve"') == len(landing_pages.NYC["routes"])
    graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', doc, re.S).group(1))["@graph"]
    faq = next(node for node in graph if node["@type"] == "FAQPage")
    assert [q["name"] for q in faq["mainEntity"]] == [q for q, _ in landing.faqs(landing_pages.NYC)]
    assert f'<link rel="canonical" href="{seo.SITE}/nyc-chauffeur-service">' in doc
    for target in ('services', 'prices', 'cabin', 'secure', 'faq'):
        assert doc.count(f'id="{target}"') == 1
    assert [doc.index(f'id="{x}"') for x in ('hero-h', 'services', 'prices', 'cabin', 'secure', 'faq')] == sorted(doc.index(f'id="{x}"') for x in ('hero-h', 'services', 'prices', 'cabin', 'secure', 'faq'))
    for q, a in landing.faqs(landing_pages.NYC):
        assert escape(q) in doc and '{hourly_today}' not in doc


def test_nyc_complete_centered_service_and_directional_fares():
    from marketing import prices
    doc = page.render_landing(landing_pages.NYC)
    for target in ("airports", "child-seats", "realtime", "insurance"):
        assert doc.count(f'id="{target}"') == 1
    for a,b in landing_pages.NYC["routes"]:
        if b != "brooklyn": assert b == "manhattan"
        x,y=prices.journey(a,b),prices.journey(b,a)
        assert x and y and (x.cents,x.list_cents)==(y.cents,y.list_cents)
    assert doc.count('to or from</span>') == len(landing_pages.NYC["routes"])
    assert doc.count('class="svc-copy"') == 4
    assert 'data-service="hourly" data-kind="events"' in doc
    assert '45 minutes of complimentary airport waiting time' in doc
