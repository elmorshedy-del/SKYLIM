"""Every email's wording, editable by the owner in /admin → Emails.

An email is a template: a subject, a heading for the designed version, and a message written with {placeholders}
(the rider's name, the trip at a glance, the links) that services/notifications fills in for each trip. The wording
that ships is data.EMAILS; each save in /admin is a new version in email_templates (migrations/013), the newest
winning, and "Back to the original wording" saves an empty one.

Two rules keep a template simple to write:
  • A line holding an optional placeholder with nothing to show for this trip is left out: no parking line for a
    pickup away from the airport, no Stars lines while the programme is off.
  • Only the placeholders listed for an email can be used, and a few must stay: the link to pay, the sign-in code.
A template is checked when it is saved; should a saved one ever fail when an email is written, the original
wording is used instead, so an email is never lost to a typo.

The designed (HTML) version is drawn from the same lines (templates/email/message.html): paragraphs, the trip at a
glance as a table, and a link that ends a line as a button. The receipt keeps a design of its own
(templates/email/confirmed.html), whose wording is edited alongside its message.
"""
from __future__ import annotations

import logging
import re
import string
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urlsplit

import psycopg
from markupsafe import Markup, escape
from psycopg.types.json import Json

import data

from ..config import get_settings

log = logging.getLogger("celeste.email")
_FMT = string.Formatter()


class TemplateError(ValueError):
    """Wording that can't be used, with the reason in words for the owner."""


# ---------------------------------------------------------------------------------------------- placeholders
# name: (what it is, for the owner's list), and whether it is optional — a line holding an optional placeholder
# with nothing to show is left out of the email.
PLACEHOLDERS: dict[str, tuple[str, bool]] = {
    # the trip, for the rider
    "first_name": ("the rider’s first name", False),
    "ref": ("the booking reference", False),
    "pickup": ("the pickup date and time", False),
    "pickup_address": ("where the chauffeur picks the rider up", False),
    "summary": ("the trip at a glance: reference, pickup, route, guests and price, a fact a line (a table in the "
                "designed version). Keep it on a line of its own", False),
    "trip_url": ("the link to the rider’s private trip page", False),
    "change_url": ("the link that opens the change on the trip page", False),
    "cancel_url": ("the link that opens “Cancel this trip” on the trip page", False),
    "policy": ("your cancellation terms in a sentence, as this trip was booked", False),
    "refund_schedule": ("the dated refunds still ahead for this trip", True),
    "site_url": ("the website’s address", False),
    "signature": ("the sign-off: your team’s name, phone and email (the designed version has it at the foot)",
                  False),
    "hold_until": ("when the hold on the car ends", False),
    "new_price": ("the new price, when you changed it on approval", True),
    "first_price": ("the price first quoted, when you changed it on approval", True),
    "price_change_reason": ("your reason for changing the price", True),
    "price_note": ("your note about the price, when you left one without changing it", True),
    "paid": ("the amount paid", False),
    "stars_name": ("the programme’s name, “Celeste Stars”", False),
    "stars_heading": ("“Celeste Stars” as a heading, when this trip has Stars to report", True),
    "stars_earn":("the Stars this trip earns once it is complete", True),
    "stars_balance": ("the rider’s Stars balance", True),
    "stars_url": ("the link to the rider’s Stars page", True),
    "chauffeur": ("the chauffeur’s name, or “Your chauffeur”", False),
    "vehicle": ("what to look for: the car’s colour, model and plate", True),
    "wait_minutes": ("the minutes of waiting the price includes", False),
    "stars_lines": ("what the ride earned in Stars, and the rider’s balance", True),
    "stars_earned": ("the Stars the ride earned", False),
    "referral_line": ("what a friend gets, and what the rider gets", True),
    "referral_url": ("the rider’s referral link, to share", True),
    "review_url": ("your Google review link (set in data.BRAND)", True),
    "reason": ("“: ” and your reason for declining, or nothing when you gave none", False),
    "stars_returned": ("the Stars used on this trip, now back in the rider’s balance", True),
    "cancel_line": ("who cancelled and, when it was you, your reason — worked out for each trip", False),
    "refund_line": ("what happens to the money: the refund and when it arrives, or why none is due — worked out "
                    "for each trip", False),
    "payment": ("the amount that reached you", False),
    "arrived_when": ("when the payment arrived, like “after this trip was cancelled”", False),
    "refund_action": ("“have refunded”, or “are refunding” while the refund is still being sent", False),
    "refund_timing": ("when the refund arrives, in a sentence", False),
    "refund": ("the amount refunded", False),
    "change": ("what changed, like “A stop at 1 Bridge Plaza, Fort Lee was added”", False),
    "change_money": ("what the change did to the fare, in a sentence", False),
    "change_price": ("what the change costs or saves, in a sentence", False),
    "confirm_by": ("the time by which the rider confirms", False),
    # for the owner
    "rider": ("the rider’s name, phone and email", False),
    "flight": ("the flight number, or —", False),
    "notes": ("the rider’s notes, or —", False),
    "review_flag": ("what the booking check noticed, or —", False),
    "lot": ("where to park for an airport pickup met inside", True),
    "admin_url": ("the link to your dashboard", False),
    "cancel_reason": ("the rider’s reason for cancelling, or —", False),
    "old_fare": ("the fare before the change", False),
    "new_fare": ("the fare after the change", False),
    "money_moved": ("what moved: paid more, refunded, or no charge", False),
    "calendar_until": ("when your calendar holds the trip until", False),
    # Celeste Stars, about a rider rather than a trip
    "code": ("the one-time code", False),
    "code_minutes": ("how many minutes the code works", False),
    "link_days": ("how many days the link works", False),
    "balance": ("the rider’s Stars balance", False),
    "expiry_short": ("the day the Stars expire, short", False),
    "expiry_date": ("the day the Stars expire, in full", False),
    "earned": ("the Stars earned", False),
    "brand_short": ("your short name", False),
    # a message from the website
    "inquiry_kind": ("what kind of message it is", False),
    "name": ("the sender’s name, or —", False),
    "email": ("the sender’s email", False),
    "phone": ("the sender’s phone, or —", False),
    "message": ("what they wrote", True),
}
OPTIONAL = frozenset(n for n, (_, opt) in PLACEHOLDERS.items() if opt)
BLOCKS = frozenset({"summary"})                 # drawn as a table in the designed version
LINKS = frozenset({"trip_url", "change_url", "cancel_url", "site_url", "admin_url", "stars_url", "referral_url",
                   "review_url"})
# What a link that ends a line says as a button in the designed version. A referral link stays written out, to share.
BUTTONS = {"trip_url": "Open your trip page", "change_url": "Review the change", "cancel_url": "Open your trip page",
           "site_url": "Reserve a ride", "admin_url": "Open your dashboard", "stars_url": "See your Stars",
           "review_url": "Write a short review"}
WHY_KEEP = {"trip_url": "it is how the rider reaches their trip page: to pay, to follow the car, to cancel",
            "change_url": "it is how the rider confirms the change",
            "code": "it is the code the rider asked for",
            "stars_url": "it is the link the rider asked for"}

_RIDER = ("first_name", "ref", "pickup", "pickup_address", "summary", "trip_url", "policy", "site_url", "signature")
_OWNER = ("ref", "pickup", "pickup_address", "summary", "rider", "flight", "notes", "review_flag", "lot", "admin_url")
_STARS = ("first_name", "stars_name", "site_url", "signature")
RECEIPT_FIELDS = ("preheader", "kicker", "intro", "paid_label", "paid_note", "button", "trip_note",
                  "cancel_heading", "cancel_link", "cancel_note", "stars_link")


@dataclass(frozen=True)
class Email:
    key: str                          # its name here and in data.EMAILS
    kind: str                         # what it is sent as (outbox.kind)
    label: str                        # what the owner calls it
    group: str                        # rider | owner | stars
    when: str                         # when it goes
    names: tuple[str, ...]            # the placeholders it can use
    required: tuple[str, ...] = ()
    buttons: dict = field(default_factory=dict)       # a link's button words, where this email words it its own way
    design: str = "message"           # templates/email/<design>.html

    @property
    def to(self) -> str:
        return "owner" if self.group == "owner" else "rider"

    @property
    def fields(self) -> tuple[str, ...]:
        return ("subject", "heading", "body") + (RECEIPT_FIELDS if self.design == "confirmed" else ())


def _e(key, label, group, when, extra=(), *, kind=None, required=(), buttons=None, design="message",
       base=None) -> Email:
    base = {"rider": _RIDER, "owner": _OWNER, "stars": _STARS}[group] if base is None else base
    names = tuple(dict.fromkeys(base + tuple(extra)))
    return Email(key, kind or key, label, group, when, names, tuple(required), buttons or {}, design)


EMAILS: dict[str, Email] = {e.key: e for e in (
    _e("request_received", "Request Received", "rider",
       "When a rider asks for a trip that needs your approval."),
    _e("payment_link", "Approved: Complete Payment", "rider",
       "When you approve a request: the car is held and the rider pays from the trip page.",
       ("hold_until", "new_price", "first_price", "price_change_reason", "price_note"),
       required=("trip_url",), buttons={"trip_url": "Pay securely"}),
    _e("finish_payment", "Finish Reserving", "rider",
       "A reminder a little after a rider started an instant reservation but hasn't paid yet.",
       ("hold_until",), required=("trip_url",), buttons={"trip_url": "Finish paying"}),
    _e("confirmed", "Confirmed: The Receipt", "rider",
       "The moment payment clears. It is the rider’s receipt, with the cancellation terms.",
       ("paid", "refund_schedule", "cancel_url", "stars_heading", "stars_earn", "stars_balance", "stars_url"),
       required=("trip_url",), design="confirmed"),
    _e("en_route", "Chauffeur on the Way", "rider",
       "When you press “En route”.", ("chauffeur", "vehicle"), required=("trip_url",),
       buttons={"trip_url": "Follow the car"}),
    _e("en_route_undone", "Correction: Not on the Way Yet", "rider",
       "When you take back an “En route” pressed by mistake, after its email went."),
    _e("arrived", "Car Outside", "rider",
       "When you press “Arrived”.", ("chauffeur", "vehicle", "wait_minutes")),
    _e("review_request", "Thank You After the Ride", "rider",
       "When the ride is complete and it earned no Stars.",
       ("stars_lines", "referral_line", "referral_url", "review_url")),
    _e("review_request_stars", "Thank You After the Ride, With Stars Earned", "rider",
       "When the ride is complete and it earned Stars.",
       ("stars_lines", "stars_earned", "referral_line", "referral_url", "review_url"), kind="review_request"),
    _e("declined", "Request Declined", "rider",
       "When you decline a request.", ("reason", "stars_returned")),
    _e("expired", "Hold Lapsed", "rider",
       "When the hold on an approved trip ends unpaid.", ("stars_returned",)),
    _e("cancelled", "Trip Cancelled", "rider",
       "When a trip is cancelled, by the rider or by you.", ("cancel_line", "refund_line", "stars_returned")),
    _e("refunded", "Refund Issued", "rider",
       "When you refund a payment from Stripe yourself.", ("refund", "stars_returned")),
    _e("late_payment_refunded", "Late Payment Refunded", "rider",
       "When a payment reaches you after the trip was cancelled, declined or released: it goes straight back.",
       ("payment", "arrived_when", "refund_action", "refund_timing")),
    _e("second_payment_refunded", "Second Payment Refunded", "rider",
       "When a trip is paid for twice: the second payment goes straight back.",
       ("payment", "refund_action", "refund_timing"), kind="late_payment_refunded"),
    _e("ride_changed", "Ride Changed", "rider",
       "When a change to the ride is made, by the rider or confirmed from your proposal.",
       ("change", "change_money")),
    _e("change_proposed", "A Change to Confirm", "rider",
       "When you propose a change to a ride from your dashboard.",
       ("change", "change_price", "confirm_by", "change_url"), required=("change_url",),
       buttons={"change_url": "Review and confirm"}),
    _e("change_not_applied", "Change Couldn’t Be Made: Refunded", "rider",
       "When a rider pays for a change after it could no longer be made: the payment goes straight back.",
       ("payment", "change", "refund_timing")),
    _e("owner_new_request", "New Request", "owner",
       "To you, when a rider asks for a trip that needs your approval.", buttons={"admin_url": "Approve or decline"}),
    _e("owner_confirmed", "Confirmed and Paid", "owner",
       "To you, when a trip is paid for.", ("paid",)),
    _e("owner_cancelled", "Rider Cancelled", "owner",
       "To you, when a rider cancels from their trip page.", ("cancel_reason", "refund_line")),
    _e("owner_ride_changed", "Rider Changed the Ride", "owner",
       "To you, when a rider changes their ride, or confirms a change you proposed.",
       ("change", "old_fare", "new_fare", "money_moved", "calendar_until")),
    _e("inquiry", "Message From the Website", "owner",
       "To you, when someone writes from the website or asks for a custom journey. Pressing Reply answers them.",
       ("inquiry_kind", "name", "email", "phone", "message", "brand_short", "admin_url"), base=()),   # no trip
    _e("stars_code", "Sign-In Code", "stars",
       "When a rider asks for a code to use their Stars while reserving.", ("code", "code_minutes"),
       required=("code",)),
    _e("stars_link", "Link to My Stars", "stars",
       "When a rider asks for the link to their Stars page.", ("stars_url", "link_days"), required=("stars_url",)),
    _e("stars_expiry_reminder", "Expiry Reminder", "stars",
       "About a month before a rider’s Stars expire.", ("balance", "expiry_short", "expiry_date", "stars_url")),
    _e("stars_referral", "A Friend Rode", "stars",
       "When a friend a rider referred completes their first ride.",
       ("earned", "balance", "stars_url", "brand_short")),
)}
GROUPS = (("rider", "To Riders"), ("owner", "To You"), ("stars", data.STARS["name"]))
FIELD_LABELS = {"subject": "subject", "heading": "heading", "body": "message", "preheader": "preview line",
                "kicker": "label above the heading", "intro": "opening line", "paid_label": "“Paid” label",
                "paid_note": "note under the amount paid", "button": "button", "trip_note": "note under the button",
                "cancel_heading": "cancellation heading", "cancel_link": "cancellation link",
                "cancel_note": "note after the cancellation link", "stars_link": "Stars link"}
# The receipt's own words, as the editor labels them.
FORM_LABELS = {"preheader": "Preview Line in the Inbox", "kicker": "Label Above the Heading",
               "intro": "Opening (After “Hi Jordan,”)", "paid_label": "Label for the Amount Paid",
               "paid_note": "Note Under the Amount Paid", "button": "Button", "trip_note": "Note Under the Button",
               "cancel_heading": "Cancellation Heading", "cancel_link": "Cancellation Link",
               "cancel_note": "Note After the Cancellation Link", "stars_link": "Link to the Rider’s Stars"}
MAX_LENGTH = {"subject": 160, "heading": 80, "body": 6000}


def kinds() -> list[str]:
    """Every kind of email the site sends."""
    return sorted({e.kind for e in EMAILS.values()})


# ---------------------------------------------------------------------------------------------- the wording
def original(key: str) -> dict[str, str]:
    """The wording that ships (data.EMAILS)."""
    return dict(data.EMAILS[key])


def latest(conn: psycopg.Connection, key: str) -> dict | None:
    """The owner's newest save for one email: {fields, created_at}, or None. Empty fields mean the original."""
    return conn.execute("SELECT fields, created_at FROM email_templates WHERE key = %s ORDER BY id DESC LIMIT 1",
                        (key,)).fetchone()


def edited(conn: psycopg.Connection) -> dict[str, datetime]:
    """The emails whose wording the owner has changed, with when."""
    rows = conn.execute("""SELECT DISTINCT ON (key) key, fields, created_at FROM email_templates
                           ORDER BY key, id DESC""").fetchall()
    return {r["key"]: r["created_at"] for r in rows if r["fields"]}


def wording(conn: psycopg.Connection | None, key: str) -> dict[str, str]:
    """The wording in force for one email: the owner's newest save over the original."""
    base = original(key)
    row = latest(conn, key) if conn is not None else None
    return {**base, **row["fields"]} if row and row["fields"] else base


def save(conn: psycopg.Connection, key: str, fields: dict[str, str], now: datetime) -> bool:
    """Save a checked wording as the newest version (back to the original when it equals it). Returns whether
    anything changed."""
    fields = {} if fields == original(key) else fields
    row = latest(conn, key)
    if (row["fields"] if row else {}) == fields:
        return False
    conn.execute("INSERT INTO email_templates (key, fields, created_at) VALUES (%s, %s, %s)",
                 (key, Json(fields), now))
    return True


# ---------------------------------------------------------------------------------------------- checking
def placeholders_in(text: str) -> list[str]:
    """The placeholders a piece of wording uses, in order; raises TemplateError on a malformed one."""
    names = []
    for line in text.split("\n"):
        try:
            parts = list(_FMT.parse(line))
        except ValueError:
            raise TemplateError(f"A brace is open or unmatched in “{line.strip()[:60]}”. Placeholders look like "
                                "{first_name}; to write a brace itself, double it: {{ or }}.")
        for _, name, spec, conversion in parts:
            if name is None:
                continue
            if not name:
                raise TemplateError("There are empty braces {}. Write a placeholder’s name inside them, like "
                                    "{first_name}, or double them to write a brace: {{}}.")
            if spec or conversion or not re.fullmatch(r"[a-z_]+", name):
                shown = "{" + name + (f"!{conversion}" if conversion else "") + (f":{spec}" if spec else "") + "}"
                raise TemplateError(f"{shown} isn’t a placeholder. Write each one plainly, like {{first_name}}.")
            names.append(name)
    return names


def check(email: Email, given: dict[str, str]) -> dict[str, str]:
    """The owner's wording, tidied and checked; raises TemplateError, in words, on what can't be used."""
    out = {}
    for f in email.fields:
        value = (given.get(f) or "").replace("\r\n", "\n").replace("\r", "\n")
        value = value.rstrip() + "\n" if f == "body" else " ".join(value.split())
        label = FIELD_LABELS[f]
        if not value.strip():
            raise TemplateError(f"The {label} can’t be empty.")
        if len(value) > MAX_LENGTH.get(f, 300):
            raise TemplateError(f"The {label} is too long: keep it under {MAX_LENGTH.get(f, 300):,} characters.")
        names = placeholders_in(value)
        if f in RECEIPT_FIELDS:
            if names or "{" in value or "}" in value:
                raise TemplateError(f"The receipt’s {label} is plain wording: it can’t hold placeholders.")
        else:
            allowed = email.names if f == "body" else tuple(
                n for n in email.names if n not in OPTIONAL and n not in BLOCKS and n not in LINKS
                and n != "signature")
            for n in names:
                if n not in allowed:
                    where = "" if f == "body" or n not in email.names else " in the subject or heading"
                    raise TemplateError(f"{{{n}}} isn’t a placeholder this email can use{where}. The ones it can "
                                        "use are listed under the message.")
        out[f] = value
    used = set(placeholders_in(out["body"])) | set(placeholders_in(out["subject"]))
    for n in email.required:
        if n not in used:
            raise TemplateError(f"Keep {{{n}}} in the message: {WHY_KEEP.get(n, 'this email needs it')}.")
    return out


# ---------------------------------------------------------------------------------------------- writing
def _lines(template: str, facts: dict) -> list[list[tuple[str, str | None]]]:
    """The template's lines as (wording, placeholder) pieces, leaving out each line that holds an optional
    placeholder with nothing to show."""
    out = []
    for line in template.split("\n"):
        pieces = [(lit, name) for lit, name, _, _ in _FMT.parse(line)]
        if any(name in OPTIONAL and not facts[name] for _, name in pieces if name):
            continue
        out.append(pieces)
    return out


def text(template: str, facts: dict) -> str:
    """The plain-text email (or a one-line subject) from a template. Raises KeyError on a placeholder it lacks."""
    out = "\n".join("".join(lit + (str(facts[name]) if name else "") for lit, name in pieces)
                    for pieces in _lines(template, facts))
    return re.sub(r"\n{3,}", "\n\n", out).lstrip("\n")


def line(template: str, facts: dict) -> str:
    """A subject or heading: one line, its placeholders filled in."""
    return " ".join(text(template, facts).split())


def shown(url: str) -> str:
    """A link written out where it sits mid-sentence: no https://, and a long trip link cut short."""
    parts = urlsplit(url)
    out = parts.netloc + parts.path.rstrip("/") + (f"#{parts.fragment}" if parts.fragment else "")
    return out if len(out) <= 48 else out[:44] + "…"


def linked(value: str) -> Markup:
    """A fact for the designed version: line breaks kept, and any address on this site in it made a link. Other web
    addresses stay words: a message from the website or a rider's note can't put a link into an email from us."""
    site = get_settings().public_base_url.rstrip("/")
    out = Markup("")
    for i, part in enumerate(re.split(r"(https?://[^\s<>\"]+)", value)):
        ours = i % 2 and site and (part == site or part.startswith(site + "/"))
        out += (Markup('<a class="link" href="{}">{}</a>').format(part, shown(part)) if ours else
                Markup("<br>").join(escape(x) for x in part.split("\n")))
    return out


def blocks(email: Email, template: str, facts: dict, tables: dict | None = None) -> list[dict]:
    """The designed version's body, from the same lines as the plain text: paragraphs ({"p": html}), the trip at a
    glance ({"facts": rows}) and buttons ({"button": words, "url": link})."""
    tables = tables or {}
    out: list[dict] = []
    para: list[Markup] = []

    def close():
        if para:
            out.append({"p": Markup("<br>").join(para)})
            para.clear()

    for pieces in _lines(template, facts):
        names = [n for _, n in pieces if n]
        words = "".join(lit for lit, _ in pieces)
        if not names and not words.strip():                      # a blank line ends a paragraph
            close()
            continue
        if names == ["signature"] and not words.strip():         # the designed version signs off at its foot
            continue
        if len(names) == 1 and names[0] in BLOCKS and not words.strip():
            close()
            rows = tables.get(names[0])
            out.append({"facts": rows} if rows else {"p": linked(str(facts[names[0]]))})
            continue
        # a link that ends its line becomes a button (a referral link stays written out, to be shared)
        core = pieces[:-1] if pieces[-1][1] is None and not pieces[-1][0].strip() else pieces
        trailing = core[-1][1] if core and core[-1][1] in BUTTONS else None
        if trailing:
            core = core[:-1] + [(core[-1][0], None)]
        html = Markup("")
        for lit, name in (core if trailing else pieces):
            html += escape(lit)
            if not name or name == "signature":
                continue
            value = str(facts[name])
            html += (Markup('<a class="link" href="{}">{}</a>').format(value, shown(value)) if name in LINKS
                     else linked(value))
        if not trailing:
            para.append(html)
            continue
        before = str(html).rstrip()
        lead = before[:-1].rstrip() if before.endswith(":") else before
        if lead and not (before.endswith(":") and len(Markup(lead).striptags()) <= 30):
            para.append(Markup(lead))        # a short "Trip page:" gives way to the button, which says it
        close()
        out.append({"button": email.buttons.get(trailing) or BUTTONS[trailing], "url": str(facts[trailing])})
    close()
    return out


def preheader(body_text: str) -> str:
    """The line mail apps show beside the subject: the first thing the message says after the greeting."""
    paras = [p for p in body_text.split("\n\n") if p.strip()]
    if paras and re.match(r"(Hi|Hello|Dear)\b", paras[0]) and len(paras[0]) < 40:
        paras = paras[1:]
    first = " ".join(re.sub(r"https?://\S+", "", paras[0]).split()) if paras else ""
    return first if len(first) <= 110 else first[:107].rsplit(" ", 1)[0] + "…"
