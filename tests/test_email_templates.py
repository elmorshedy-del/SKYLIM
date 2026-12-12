"""Every email the site sends, in the owner's words (services/email_templates.py, /admin → Emails).

The wording ships in data.EMAILS; the owner changes it in /admin/emails, and each save is kept as a version. These
tests hold the list of emails to the ones the code really sends, the checks to what can't be sent, the writing to
its rules (a line with nothing to show is left out, a link that ends a line becomes a button, what a rider typed
stays words), and the owner's editor from preview to save to reset.
"""
from __future__ import annotations

import html
import logging
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from psycopg.types.json import Json

import data
from app.db import tx
from app.domain.catalog import get_catalog
from app.domain.preferences import JourneyPreferences
from app.services import bookings, notifications, policy
from app.services import email_templates as templates
from tests.conftest import NOW
from tests.helpers import quote, request
from tests.test_seo import BANNED, title_cased

ROOT = Path(__file__).resolve().parent.parent


def _kinds_the_code_sends() -> set[str]:
    found = set()
    for path in (ROOT / "app").rglob("*.py"):
        found |= set(re.findall(r'enqueue(?:_customer)?\(\s*conn,\s*"([a-z_]+)"', path.read_text()))
    # a chauffeur's progress sends the status it moves to (en_route, arrived); the website's messages go on their own
    return found | {"en_route", "arrived", "inquiry"}


def _outbox(kind: str) -> dict:
    with tx() as conn:
        return conn.execute("SELECT * FROM outbox WHERE kind = %s ORDER BY id DESC LIMIT 1", (kind,)).fetchone()


# ------------------------------------------------------------------ the list of emails
def test_every_email_the_site_sends_has_wording_the_owner_can_change():
    assert set(templates.kinds()) == _kinds_the_code_sends()
    assert set(data.EMAILS) == set(templates.EMAILS)
    labels = [e.label for e in templates.EMAILS.values()]
    assert len(set(labels)) == len(labels), "each email has a name of its own in the owner's list"
    for key, email in templates.EMAILS.items():
        words = templates.original(key)
        assert set(words) == set(email.fields), key
        assert templates.check(email, words) == words, f"{key} ships as it would be saved"
        assert title_cased(email.label) and title_cased(words["heading"]), key
        said = " ".join(words.values()).lower()
        assert [w for w in BANNED if re.search(rf"\b{re.escape(w)}\b", said)] == [], key
        for name in email.required:
            assert name in templates.placeholders_in(words["body"] + words["subject"]), (key, name)


@pytest.mark.parametrize("key", sorted(templates.EMAILS))
def test_every_email_writes_plain_and_designed_versions(key):
    """Each email, about a sample trip: first in its original wording, then in a message that uses every
    placeholder it offers the owner — each one has something to show."""
    email = templates.EMAILS[key]
    every = {**templates.original(key), "body": "\n".join("{" + n + "}" for n in email.names) + "\n"}
    assert templates.check(email, every)
    for words in (templates.original(key), every):
        with tx() as conn:
            out = notifications.preview(conn, key, words, NOW)
        assert out["subject"] and out["text"].endswith("\n"), key
        for leftover in ("{", "}", "None"):
            assert leftover not in out["subject"] + out["text"], (key, leftover)
        page = out["html"]
        assert f"<title>{html.escape(out['subject'], quote=False)}</title>" in page, key
        assert "<script" not in page.lower(), key            # the preview frame is sandboxed: no scripts run
        shown = re.sub(r"<style\b.*?</style>", "", page, flags=re.S)
        assert "{" not in shown and "}" not in shown and "None" not in shown, key
        for href in re.findall(r'href="([^"]+)"', page):
            href = html.unescape(href)
            assert href.startswith(("https://test.example", "tel:", "mailto:")), (key, href)
        assert len(page.encode()) < 102_000, key
    assert set(email.names) <= set(out["facts"]), key


# ------------------------------------------------------------------ the checks
@pytest.mark.parametrize("change, message", [
    ({"subject": "   "}, "The subject can’t be empty."),
    ({"subject": "x" * 161}, "The subject is too long"),
    ({"body": "Hi {first_name.upper}, pay here: {trip_url}"}, "{first_name.upper} isn’t a placeholder."),
    ({"body": "Hi {nickname}, pay here: {trip_url}"}, "{nickname} isn’t a placeholder this email can use."),
    ({"body": "Thank you, {first_name}."}, "Keep {trip_url} in the message: it is how the rider reaches"),
    ({"body": "Hi {first_name, pay here: {trip_url}"}, "A brace is open or unmatched"),
    ({"body": "Hi {}, pay here: {trip_url}"}, "There are empty braces {}."),
    ({"body": "Hi {first_name!r}: {trip_url}"}, "{first_name!r} isn’t a placeholder."),
    ({"subject": "Pay by {hold_until:>9}"}, "{hold_until:>9} isn’t a placeholder."),
    ({"subject": "Pay here: {trip_url}"}, "{trip_url} isn’t a placeholder this email can use in the subject"),
    ({"heading": "{price_note}"}, "{price_note} isn’t a placeholder this email can use in the subject"),
    ({"subject": "{summary}"}, "in the subject or heading"),
])
def test_wording_that_cant_be_sent_is_refused_in_plain_words(change, message):
    with pytest.raises(templates.TemplateError) as refused:
        templates.check(templates.EMAILS["payment_link"], {**templates.original("payment_link"), **change})
    assert message in str(refused.value)


def test_the_receipts_own_words_hold_no_placeholders():
    words = {**templates.original("confirmed"), "kicker": "Receipt for {first_name}"}
    with pytest.raises(templates.TemplateError, match="plain wording: it can’t hold placeholders"):
        templates.check(templates.EMAILS["confirmed"], words)


def test_checking_tidies_what_was_typed():
    email = templates.EMAILS["request_received"]
    typed = {**templates.original("request_received"), "subject": "  We have   your request \r\n— {ref} ",
             "body": "Hi {first_name},\r\n\r\nWe have it: {{not a placeholder}}.\r\n\r\n{signature}\r\n\r\n\r\n"}
    tidy = templates.check(email, typed)
    assert tidy["subject"] == "We have your request — {ref}"
    assert tidy["body"] == "Hi {first_name},\n\nWe have it: {{not a placeholder}}.\n\n{signature}\n"
    assert templates.text(tidy["body"], {"first_name": "Jordan", "signature": "— Us"}) == \
        "Hi Jordan,\n\nWe have it: {not a placeholder}.\n\n— Us\n"


# ------------------------------------------------------------------ writing
def test_a_line_with_nothing_to_show_is_left_out():
    facts = {"first_name": "Jordan", "price_note": "", "ref": "CL-1"}
    assert templates.text("Hi {first_name},\n\n{price_note}\n\nYour reference is {ref}.\n", facts) == \
        "Hi Jordan,\n\nYour reference is CL-1.\n"
    assert templates.text("{price_note}\nHi {first_name}", facts) == "Hi Jordan"
    facts["price_note"] = "Your returning-client rate."
    assert "Your returning-client rate." in templates.text("Hi\n\n{price_note}\n", facts)


def test_a_link_that_ends_a_line_becomes_a_button_and_one_inside_a_sentence_stays_a_link():
    email = templates.EMAILS["payment_link"]
    url = "https://test.example/trip/abc123"
    facts = {"first_name": "Jordan", "trip_url": url}
    out = templates.blocks(email, "Hi {first_name},\n\nTrip page: {trip_url}\n\nTo keep the car, please pay from your "
                                  "trip page: {trip_url}\nOr open {trip_url} later.\n", facts)
    assert out[0] == {"p": "Hi Jordan,"}
    assert out[1] == {"button": "Pay securely", "url": url}             # the short "Trip page:" gives way
    assert out[2] == {"p": "To keep the car, please pay from your trip page"}
    assert out[3] == {"button": "Pay securely", "url": url}
    assert out[4] == {"p": f'Or open <a class="link" href="{url}">test.example/trip/abc123</a> later.'}


def test_a_referral_link_stays_written_out_to_be_shared():
    email = templates.EMAILS["review_request_stars"]
    url = "https://test.example/r/JORDAN7"
    [block] = templates.blocks(email, "Your link: {referral_url}\n", {"referral_url": url})
    assert block == {"p": f'Your link: <a class="link" href="{url}">test.example/r/JORDAN7</a>'}


def test_what_a_rider_typed_stays_words_in_the_designed_version(now):
    q = quote(now)
    note = '<script>alert("hi")</script> & <b>gate 4</b>'
    with tx() as conn:
        b, _ = bookings.create(
            conn, quote_id=q["quote_id"], contact=bookings.Contact("Jordan <Ellis>", "jordan@example.com",
                                                                   "+1 201 555 0147"),
            trip=bookings.TripDetails("12 Prospect Ave, Hackensack NJ", "JFK Terminal 4", notes=note),
            preferences=JourneyPreferences(), remember=False, accepted_policy_version=policy.current(conn).version,
            source="test", cat=get_catalog(), now=now)
    row = _outbox("owner_new_request")
    assert note in row["body_text"]
    assert "<script>" not in row["body_html"] and "<b>gate" not in row["body_html"]
    assert "&lt;script&gt;alert(" in row["body_html"] and "&lt;b&gt;gate 4&lt;/b&gt;" in row["body_html"]
    assert "Jordan &lt;Ellis&gt;" in row["body_html"]


def test_only_the_sites_own_addresses_become_links():
    """A message from the website or a rider's note may hold a web address: the designed version shows it as
    words, so no visitor can put a link into an email from us. The site's own addresses still become links."""
    facts = notifications._inquiry_facts({"kind": "custom_request", "name": "Pat Lee", "email": "pat@example.com",
                                          "phone": "", "message": "Our venue: https://venue.example/map?day=2 — "
                                          "or see https://test.example/pricing"})
    _, text, page = notifications.write("inquiry", templates.original("inquiry"), facts)
    assert "https://venue.example/map?day=2" in text and "https://venue.example/map?day=2" in page
    assert 'href="https://venue.example' not in page
    assert re.search(r'<a class="link" href="https://test.example/pricing"[^>]*>test.example/pricing</a>', page)
    assert str(templates.linked("http://test.example.evil/x")) == "http://test.example.evil/x"


# ------------------------------------------------------------------ the owner's wording in force
def test_the_next_email_goes_in_the_saved_wording_and_reset_brings_back_the_original(now):
    words = {**templates.original("request_received"), "subject": "Got it — {ref}",
             "body": "Hi {first_name}, we have your request.\n\n{summary}\n\nTrip page: {trip_url}\n\n{signature}\n"}
    with tx() as conn:
        assert templates.save(conn, "request_received", templates.check(templates.EMAILS["request_received"], words),
                              now)
        assert not templates.save(conn, "request_received", words, now), "the same words again change nothing"
        assert set(templates.edited(conn)) == {"request_received"}
    b, _ = request(now)
    row = _outbox("request_received")
    assert row["subject"] == f"[TEST] Got it — {b['ref']}"
    assert row["body_text"].startswith("Hi Jordan, we have your request.\n\nReference: ")
    assert 'href="https://test.example/trip/' in row["body_html"] and "Open your trip page" in row["body_html"]
    with tx() as conn:
        assert templates.save(conn, "request_received", templates.original("request_received"), now)
        assert templates.wording(conn, "request_received") == templates.original("request_received")
        assert templates.edited(conn) == {}
        versions = conn.execute("SELECT fields FROM email_templates ORDER BY id").fetchall()
    assert [bool(v["fields"]) for v in versions] == [True, False], "each save is kept; back to the original is {}"


def test_a_saved_wording_that_fails_goes_out_in_the_original(now, caplog):
    with tx() as conn:            # a wording that names a placeholder no longer offered (or a hand edit gone wrong)
        conn.execute("INSERT INTO email_templates (key, fields, created_at) VALUES (%s, %s, %s)",
                     ("request_received", Json({**templates.original("request_received"),
                                                "subject": "Hello {retired}"}), now))
    with caplog.at_level(logging.ERROR, logger="celeste.email"):
        b, _ = request(now)
    assert _outbox("request_received")["subject"] == f"[TEST] We received your request — {b['ref']}"
    assert "the saved wording of the request_received email failed" in caplog.text


# ------------------------------------------------------------------ the owner's editor
def test_the_emails_section_lists_every_email_and_the_dashboard_leads_to_it(admin):
    dashboard = admin.get("/admin").text
    assert 'href="/admin/emails"' in dashboard and "Each is in the original wording." in dashboard
    page = admin.get("/admin/emails")
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    text = html.unescape(page.text)
    for key, email in templates.EMAILS.items():
        assert f'href="/admin/emails/{key}"' in page.text and email.label in text
    for _, title in templates.GROUPS:
        assert title in text
    assert "Your wording" not in text


def test_owner_previews_saves_and_resets_an_email(admin, now):
    editor = admin.get("/admin/emails/payment_link")
    assert editor.status_code == 200
    text = html.unescape(editor.text)
    assert "The original wording." in text and "{price_change_reason}" in text and "Must stay" in text
    words = {**templates.original("payment_link"), "subject": "Approved — pay for {ref} by {hold_until}"}
    preview = admin.post("/admin/emails/payment_link", data={**words, "action": "preview"})
    assert preview.status_code == 200
    shown = html.unescape(preview.text)
    assert "Preview · A Sample Trip · Not Saved" in shown and "Approved — pay for CL-7KQ2MX by" in shown
    assert 'srcdoc="' in preview.text and 'sandbox="allow-same-origin"' in preview.text
    with tx() as conn:
        assert templates.latest(conn, "payment_link") is None, "a preview saves nothing"
    saved = admin.post("/admin/emails/payment_link", data={**words, "action": "save"}, follow_redirects=False)
    assert saved.status_code == 303
    assert unquote(saved.headers["location"]) == ("/admin/emails/payment_link?msg=Saved. The next “Approved: Complete "
                                                 "Payment” email uses this wording.")
    after = html.unescape(admin.get(saved.headers["location"]).text)
    assert "Your wording, saved" in after and "Back to the original wording" in after
    assert "Your wording ·" in html.unescape(admin.get("/admin/emails").text)
    assert "1 is in your own wording." in admin.get("/admin").text
    again = admin.post("/admin/emails/payment_link", data={**words, "action": "save"}, follow_redirects=False)
    assert "No change" in unquote(again.headers["location"])
    reset = admin.post("/admin/emails/payment_link/reset", follow_redirects=False)
    assert reset.status_code == 303 and "Back to the original wording." in unquote(reset.headers["location"])
    with tx() as conn:
        assert templates.wording(conn, "payment_link") == templates.original("payment_link")
    twice = admin.post("/admin/emails/payment_link/reset", follow_redirects=False)
    assert "already has the original wording" in unquote(twice.headers["location"])


def test_the_editor_explains_what_cant_be_sent_and_keeps_what_was_typed(admin):
    words = {**templates.original("payment_link"), "body": "Hi {nickname}, please pay."}
    r = admin.post("/admin/emails/payment_link", data={**words, "action": "save"})
    assert r.status_code == 422
    text = html.unescape(r.text)
    assert "{nickname} isn’t a placeholder this email can use." in text and "Hi {nickname}, please pay." in text
    with tx() as conn:
        assert templates.latest(conn, "payment_link") is None


def test_the_receipts_words_are_the_owners_too(admin, now):
    editor = html.unescape(admin.get("/admin/emails/confirmed").text)
    assert "The Designed Receipt" in editor and "Label Above the Heading" in editor
    words = {**templates.original("confirmed"), "kicker": "Your Receipt", "button": "See your trip",
             "heading": "Thank You, {first_name}"}
    r = admin.post("/admin/emails/confirmed", data={**words, "action": "save"}, follow_redirects=False)
    assert r.status_code == 303
    with tx() as conn:
        out = notifications.preview(conn, "confirmed", templates.wording(conn, "confirmed"), now)
    assert ">See your trip</a>" in out["html"] and "Your Receipt · CL-7KQ2MX" in out["html"]
    assert "Thank You, Jordan</h1>" in out["html"], "the heading's placeholder is filled in"


def test_the_emails_section_is_the_owners_alone(client, admin):
    assert admin.get("/admin/emails/nope").status_code == 404
    client.cookies.clear()
    for path in ("/admin/emails", "/admin/emails/confirmed"):
        r = client.get(path, follow_redirects=False)
        assert r.status_code == 303 and urlsplit(r.headers["location"]).path == "/admin/login", path
    r = client.post("/admin/emails/confirmed", data={"action": "save"}, follow_redirects=False)
    assert r.status_code == 303 and urlsplit(r.headers["location"]).path == "/admin/login"
    with tx() as conn:
        assert templates.latest(conn, "confirmed") is None
