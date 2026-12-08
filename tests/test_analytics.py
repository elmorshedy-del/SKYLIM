"""Conversion tracking: one server-side purchase per paid reservation, safe tag injection."""
from __future__ import annotations

from dataclasses import replace

import pytest

from app.db import tx
from app.web.site import analytics_snippet
from tests.test_payments import approved_booking, session_event, signed, status_of


def test_purchase_recorded_once_with_attribution(now, gw):
    b, _, _ = approved_booking(now, gw)
    with tx() as conn:
        conn.execute("""UPDATE bookings SET attribution = '{"ga_client_id": "123.456", "utm_source": "google"}'
                        WHERE id = %s""", (b["id"],))
    event = session_event("cs_test_1", status_of(b["id"]))
    from app.services import payments
    payments.handle_event(*signed(event), now=now)
    event["id"] = "evt_retry_other_id"
    payments.handle_event(*signed(event), now=now)
    with tx() as conn:
        rows = conn.execute("SELECT payload FROM analytics_outbox").fetchall()
    assert len(rows) == 1
    payload = rows[0]["payload"]
    assert payload["client_id"] == "123.456"
    purchase = payload["events"][0]
    assert purchase["name"] == "purchase" and purchase["params"]["transaction_id"] == b["ref"]
    assert purchase["params"]["value"] == b["amount_cents"] / 100
    assert purchase["params"]["campaign_source"] == "google"


def test_tag_ids_are_validated_before_injection(settings):
    assert analytics_snippet(replace(settings, gtm_container_id="", ga4_measurement_id="")) == ""
    evil = replace(settings, gtm_container_id="GTM-ABC'</script><script>alert(1)//")
    assert analytics_snippet(evil) == ""
    gtm = analytics_snippet(replace(settings, gtm_container_id="GTM-ABC1234"))
    assert "GTM-ABC1234" in gtm and "consent" in gtm and "globalPrivacyControl" in gtm
    ga4 = analytics_snippet(replace(settings, gtm_container_id="", ga4_measurement_id="G-XYZ12345"))
    assert "gtag/js?id=G-XYZ12345" in ga4 and "__mrDirectGA" in ga4
    assert "allow_google_signals:false" in ga4 and "allow_ad_personalization_signals:false" in ga4
    assert "page_location:location.origin+location.pathname" in ga4


def test_homepage_served_compressed(client):
    r = client.get("/", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip"
    assert "<!--ANALYTICS-->" not in r.text


def test_analytics_is_told_no_address_but_keeps_campaign_tags(settings):
    """What Google Analytics would be told, run in a real browser: a booking link's pickup and drop-off and a
    referral code never reach it, the tags that credit a campaign or an ad do, and of the page before (here a
    private trip page) only the site."""
    sync_api = pytest.importorskip("playwright.sync_api")
    snippet = analytics_snippet(replace(settings, gtm_container_id="", ga4_measurement_id="G-XYZ12345"))
    site = "https://celesteluxurylimo.com"
    pages = {f"{site}/trip/private-token": f'<a id="go" href="{site}/airport-transfers/newark?from=1%20Crawl%20Way'
                                           f'%2C%20Teaneck&to=Terminal%204&utm_source=google&utm_campaign=newark'
                                           f'&gclid=abc123&ref=SAM-KBSG">Book</a>'}

    def answer(route):
        url = route.request.url
        if url.startswith(site):
            route.fulfill(status=200, content_type="text/html",
                          body=f"<!doctype html><html><head>{snippet}</head><body>{pages.get(url, '')}</body></html>")
        else:
            route.fulfill(status=204, body="")                      # gtag.js and anything else: nothing leaves

    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.route("**/*", answer)
            page.goto(f"{site}/trip/private-token")
            page.click("#go")
            page.wait_for_url(lambda url: "/airport-transfers/newark" in url)
            told = page.evaluate("() => { for (const a of window.dataLayer) if (a[0] === 'config') return a[2]; }")
        finally:
            browser.close()
    assert told["page_location"] == f"{site}/airport-transfers/newark?utm_source=google&utm_campaign=newark&gclid=abc123"
    assert told["page_referrer"] == site
    assert told["allow_google_signals"] is False and told["allow_ad_personalization_signals"] is False
