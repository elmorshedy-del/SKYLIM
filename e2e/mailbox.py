"""The stand-in for Postmark, and the checks every email gets.

The site queues each email in its outbox and the minute loop hands it to Postmark (services/notifications._send).
Here that hand-over is caught: the Mailbox records exactly what would have gone to Postmark — sender, recipient,
subject, the text and the designed HTML — and checks each message as it arrives:

  * it went to the right person (the rider on the booking, or the owner for the owner's three);
  * nothing in it is unfinished: no "None", no {placeholders}, no "$-1.00", no lines too long for email;
  * none of the words the brand never uses;
  * every link is a full address on this site (or a phone number or email address), and opening it as a
    stranger's device would works: the page loads, and a #section it points at exists;
  * the designed HTML has no scripts, every image has its words, it is small enough that Gmail shows it
    whole, and it states the same reference and amounts as the plain-text copy beside it.

At the end of a story the emails it sent are written out as plain text (golden/<story>.txt), with the parts
that change every run (references, private link tokens, codes) replaced by names. The next run must send
exactly the same words: a change shows up as a difference to approve, never silently.
"""
from __future__ import annotations

import html as htmllib
import os
import re
import threading
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urldefrag

import httpx

import data
from app.config import get_settings
from app.services import notifications

from .ledger import OWNER_KINDS

GOLDEN = Path(__file__).resolve().parent / "golden"
GMAIL_CLIP_BYTES = 102_000
BANNED = ("cheap", "deal", "luxury", "elevate", "vip", "seamless", "world-class")
BRAND_PHRASES = ("Celeste Luxury Limo", "Luxury Limousine", "LUXURY LIMOUSINE", "celesteluxurylimousine")
STAR_KINDS = {"stars_code", "stars_link", "stars_expiry_reminder", "stars_referral"}


# Trip emails name the booking reference — every one of them, so that a reply says which trip it is about.
NO_REFERENCE_NEEDED: set[str] = set()


@dataclass
class Message:
    n: int
    story: str
    kind: str
    booking_id: str | None
    dedupe: str
    sender: str
    to: str
    reply_to: str
    subject: str
    text: str
    html: str | None
    at: str
    problems: list = field(default_factory=list)
    shots: dict = field(default_factory=dict)
    checked: bool = False

    @property
    def shown_subject(self) -> str:
        """The subject as the rider sees it in production (outside production the site adds [TEST])."""
        return re.sub(r"^\[[A-Z]+\] ", "", self.subject)

    @property
    def text_links(self) -> list[str]:
        return unique(re.findall(r"(?:https?://|mailto:|tel:)[^\s<>()\"']+[^\s<>()\"'.,;:!?]", self.text))

    @property
    def html_links(self) -> list[str]:
        if not self.html:
            return []
        return unique(htmllib.unescape(u) for u in re.findall(r'(?:href|src)="([^"]+)"', self.html))

    @property
    def links(self) -> list[str]:
        return unique(self.text_links + self.html_links)

    def link(self, contains: str) -> str:
        found = [u for u in self.links if contains in u]
        assert found, f"no link containing {contains!r} in the {self.kind} email: {self.links}"
        return found[0]

    def says(self, *phrases: str) -> None:
        """Assert the plain-text copy contains each phrase, and the designed copy too, as a reader sees it (the
        spaces that line up the plain copy's columns are the designed copy's layout)."""
        shown = " ".join(visible_text(self.html).split()) if self.html else ""
        for p in phrases:
            assert p in self.text, f"the {self.kind} email doesn't say {p!r}:\n{self.text}"
            if self.html:
                assert " ".join(p.split()) in shown, f"the designed {self.kind} email doesn't show {p!r}:\n{shown}"

    def row(self, label: str, value: str) -> None:
        """Assert both copies give this line of the trip at a glance: "Stop:      1 Bridge Plaza, Fort Lee" in the
        plain copy, a row of the table (label, then value) in the designed one."""
        self.says_text(f"{label + ':':<11}{value}")
        if self.html:
            self.shows(f"{label} {value}")

    def says_text(self, *phrases: str) -> None:
        """Assert the plain-text copy contains each phrase (where the designed copy words it its own way)."""
        for p in phrases:
            assert p in self.text, f"the {self.kind} email doesn't say {p!r}:\n{self.text}"

    def shows(self, *phrases: str) -> None:
        """Assert the designed copy shows each phrase, as a reader sees it."""
        assert self.html, f"the {self.kind} email has no designed copy"
        shown = " ".join(visible_text(self.html).split())
        for p in phrases:
            assert p in shown, f"the designed {self.kind} email doesn't show {p!r}:\n{shown}"


def unique(items) -> list:
    out = []
    for x in items:
        if x not in out:
            out.append(x)
    return out


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "title", "head"):
            self.skip += 1
        if tag in ("p", "br", "tr", "h1", "h2", "div"):
            self.parts.append("\n")
        elif tag in ("td", "th"):              # cells side by side read as separate words
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "title", "head"):
            self.skip -= 1

    def handle_data(self, d):
        if not self.skip:
            self.parts.append(d)


def visible_text(html: str) -> str:
    p = _Text()
    p.feed(html)
    return re.sub(r"[ \t ]+", " ", "".join(p.parts))


class Mailbox:
    def __init__(self, stage):
        self.stage = stage
        self.messages: list[Message] = []
        # Postmark answers to give instead of 200, in order: (status, body) for the next email to anyone, or
        # (status, body, address) for the next email to that address.
        self.fail_next: list[tuple] = []
        self._lock = threading.Lock()
        self._local = threading.local()
        self._link_cache: dict[str, str] = {}
        self.refused: list[tuple[int, str, str]] = []     # (status, to, subject) of every hand-over refused

    # ------------------------------------------------------------------ catching the hand-over
    def install(self) -> None:
        real_send = notifications._send
        box = self

        def send(row, s):
            box._local.row = row
            try:
                return real_send(row, s)
            finally:
                box._local.row = None

        def post(url, timeout=None, headers=None, json=None):
            return box._receive(url, headers or {}, json or {})

        notifications._send = send
        notifications.httpx = SimpleNamespace(post=post, HTTPError=httpx.HTTPError)

    def reset(self) -> None:
        with self._lock:
            self.messages.clear()
            self.fail_next.clear()
            self.refused.clear()

    def _receive(self, url: str, headers: dict, payload: dict):
        assert url == notifications.POSTMARK_URL, url
        assert headers.get("X-Postmark-Server-Token") == get_settings().postmark_token
        with self._lock:
            for i, answer in enumerate(self.fail_next):
                if len(answer) == 2 or answer[2] == payload.get("To"):
                    del self.fail_next[i]
                    self.refused.append((answer[0], payload.get("To", ""), payload.get("Subject", "")))
                    return SimpleNamespace(status_code=answer[0], text=answer[1])
            row = getattr(self._local, "row", None) or {}
            m = Message(n=len(self.messages) + 1, story=self.stage.story, kind=row.get("kind", "?"),
                        booking_id=str(row["booking_id"]) if row.get("booking_id") else None,
                        dedupe=row.get("dedupe_key", ""), sender=payload.get("From", ""), to=payload.get("To", ""),
                        reply_to=payload.get("ReplyTo", ""), subject=payload.get("Subject", ""),
                        text=payload.get("TextBody", ""), html=payload.get("HtmlBody"),
                        at=self.stage.clock.now().isoformat())
            self.messages.append(m)
        self.stage.ledger.email(m.kind, m.story)
        return SimpleNamespace(status_code=200, text='{"ErrorCode":0,"Message":"OK"}')

    # ------------------------------------------------------------------ reading
    def of(self, kind: str, to: str | None = None) -> list[Message]:
        return [m for m in self.messages if m.kind == kind and (to is None or m.to == to)]

    def one(self, kind: str, to: str | None = None) -> Message:
        found = self.of(kind, to)
        assert len(found) == 1, (f"expected one {kind} email{' to ' + to if to else ''}, got {len(found)}: "
                                 f"{[(m.kind, m.to) for m in self.messages]}")
        return found[0]

    def wait_for(self, kind: str, to: str | None = None, *, after: int = 0, seconds: float = 10) -> Message:
        """The newest email of this kind (to this address) among those after the first `after`, waiting while it is
        on its way: some go at once from the request that caused them (a Stars code), not with the minute loop."""
        deadline = time.monotonic() + seconds
        while True:
            found = [m for m in self.messages[after:] if m.kind == kind and (to is None or m.to == to)]
            if found:
                return found[-1]
            if time.monotonic() > deadline:
                raise AssertionError(f"no {kind} email arrived{' for ' + to if to else ''}; sent: {self.kinds()}")
            time.sleep(0.05)

    def kinds(self) -> list[tuple[str, str]]:
        return [(m.kind, m.to) for m in self.messages]

    def expect(self, *expected: tuple[str, str]) -> None:
        """The emails sent so far in this story are exactly these (kind, recipient), in this order."""
        assert self.kinds() == list(expected), (
            "emails sent differ from what this story expects:\n  sent:     "
            + "\n            ".join(f"{k} → {t}" for k, t in self.kinds())
            + "\n  expected: " + "\n            ".join(f"{k} → {t}" for k, t in expected))

    def stuck(self) -> list[dict]:
        """Outbox rows that never reached Postmark (and aren't meant to wait or to have been withdrawn)."""
        rows = self.stage.all("SELECT kind, to_email, status, attempts, last_error, send_after FROM outbox "
                              "WHERE status NOT IN ('sent', 'withdrawn') ORDER BY created_at")
        now = self.stage.clock.now()
        return [r for r in rows if not (r["status"] == "pending" and r["send_after"] and r["send_after"] > now)]

    # ------------------------------------------------------------------ checking
    def check_new(self) -> None:
        """Check the emails that have just arrived, as they are when they arrive. Their links are followed now, while
        the trip is as the email describes it: a receipt's 'Cancel' link is checked while the trip can still be
        cancelled, not after the story has cancelled it. (Stage.tick calls this after every minute loop.)"""
        for m in list(self.messages):
            if not m.checked:
                m.problems = self.check(m)
                m.checked = True

    def check_all(self) -> list[str]:
        """Every email of the story checked (any not yet checked, now); returns the problems found."""
        self.check_new()
        return [f"{m.kind} → {m.to}: {p}" for m in self.messages for p in m.problems]

    def check(self, m: Message) -> list[str]:
        s = get_settings()
        out = []
        booking = self.stage.one("SELECT * FROM bookings WHERE id = %s", m.booking_id) if m.booking_id else None
        if m.sender != s.email_from:
            out.append(f"sent from {m.sender!r}, not {s.email_from!r}")
        # a rider's message to the owner is answered by pressing Reply; everything else replies to the business
        writer = m.shown_subject.rsplit(" from ", 1)[-1] if m.kind == "inquiry" else data.BRAND["email"]
        if m.reply_to != writer:
            out.append(f"replies would go to {m.reply_to!r}, not {writer!r}")
        if m.kind in OWNER_KINDS:
            if m.to != s.owner_email:
                out.append(f"an owner email went to {m.to}")
        elif booking and m.to != booking["contact_email"]:
            out.append(f"went to {m.to}, but the rider on {booking['ref']} is {booking['contact_email']}")
        if booking and booking["ref"] not in m.shown_subject + m.text and m.kind not in NO_REFERENCE_NEEDED:
            out.append(f"doesn't name the booking reference {booking['ref']}")
        for where, txt in (("subject", m.shown_subject), ("text", m.text)):
            for bad in ("None", "{", "}", "$-", "-$", "nan", "  "):
                if bad == "  " and where == "text":
                    continue
                if re.search(r"(?<![A-Za-z])" + re.escape(bad) + r"(?![A-Za-z])", txt):
                    out.append(f"{where} contains {bad!r}")
        if any(len(line) > 998 for line in m.text.splitlines()):
            out.append("a line is longer than email allows (998 characters)")
        words = m.shown_subject + "\n" + m.text + "\n" + (visible_text(m.html) if m.html else "")
        for phrase in BRAND_PHRASES:
            words = words.replace(phrase, "")
        for w in BANNED:
            if re.search(rf"\b{re.escape(w)}\b", words, re.I):
                out.append(f"uses the word {w!r}")
        for u in m.links:
            problem = self.check_link(u, m)
            if problem:
                out.append(problem)
        if m.html:
            out += self.check_html(m)
        return out

    def check_link(self, url: str, m: Message) -> str | None:
        base = self.stage.base
        self.stage.ledger.saw_link(normal_link(url, base), f"email:{m.kind}", m.story)
        if url.startswith("tel:"):
            return None if re.fullmatch(r"tel:\+\d{10,15}", url) else f"phone link {url!r} is malformed"
        if url.startswith("mailto:"):
            return None if re.fullmatch(r"mailto:[^@\s]+@[^@\s]+\.[a-z]{2,}", url) else f"email link {url!r} is malformed"
        if not (url == base or url.startswith(base + "/")):
            return f"link {url!r} is not a full address on this site"
        if re.search(r"/trip/[^/]+/pay$", url):
            return None          # opens a payment session: the stories click it instead (and check where it goes)
        if url in self._link_cache:
            return self._link_cache[url] or None
        page, frag = urldefrag(url)
        with httpx.Client(follow_redirects=True, timeout=30) as fresh:        # a stranger's device: no cookies
            r = fresh.get(page)
        problem = None
        if r.status_code != 200:
            problem = f"link {url!r} answered {r.status_code}"
        elif frag and f'id="{frag}"' not in r.text:
            problem = f"link {url!r} points at #{frag}, which isn't on the page"
        self._link_cache[url] = problem or ""
        self.stage.ledger.link_result(normal_link(url, base), problem or f"{r.status_code} ok")
        return problem

    def check_html(self, m: Message) -> list[str]:
        out, h = [], m.html
        if len(h.encode()) > GMAIL_CLIP_BYTES:
            out.append(f"designed copy is {len(h.encode()) // 1000} KB; Gmail cuts off messages over 102 KB")
        if re.search(r"<script\b", h, re.I):
            out.append("designed copy contains a script")
        for img in re.findall(r"<img\b[^>]*>", h, re.I):
            if not re.search(r'\balt="[^"]+"', img):
                out.append(f"an image has no words for people who can't see it: {img[:80]}")
            if not re.search(r'\bsrc="https?://', img):
                out.append(f"an image is not a full address: {img[:80]}")
        if "<title>" not in h:
            out.append("designed copy has no title")
        shown = visible_text(h)
        amounts_text = set(re.findall(r"\$[\d,]+\.\d\d", m.text))
        amounts_html = set(re.findall(r"\$[\d,]+\.\d\d", shown))
        if amounts_text != amounts_html:
            out.append(f"the designed and plain copies state different amounts: {sorted(amounts_html)} vs "
                       f"{sorted(amounts_text)}")
        for word in ("None", "{{", "}}", "{%"):
            if word in shown:
                out.append(f"designed copy shows {word!r}")
        return out

    # ------------------------------------------------------------------ the written record
    def transcript(self) -> str:
        """The story's emails as plain text, with every-run values replaced by names."""
        names: dict[str, str] = {}

        def name(prefix, value):
            if value not in names:
                n = sum(1 for k in names.values() if k.startswith("{" + prefix + "-")) + 1
                names[value] = "{" + f"{prefix}-{n}" + "}"
            return names[value]

        def scrub(t: str) -> str:
            t = t.replace(self.stage.base, "{site}")
            t = re.sub(r"\bCL-[2-9A-HJ-NP-Z]{6}\b", lambda mm: name("ref", mm.group(0)), t)
            t = re.sub(r"/trip/([A-Za-z0-9_-]{20,})", lambda mm: "/trip/" + name("trip", mm.group(1)), t)
            t = re.sub(r"/s/([A-Za-z0-9_-]{20,})", lambda mm: "/s/" + name("share", mm.group(1)), t)
            t = re.sub(r"([?&]t=)([A-Za-z0-9_.-]{20,})", lambda mm: mm.group(1) + name("stars-link", mm.group(2)), t)
            t = re.sub(r"\b\d{6}\b(?= is your| — |\.?\s*$)", "{code}", t, flags=re.M)
            t = re.sub(r"(code is |code for [^:\n]{1,40}: )\d{6}\b", r"\1{code}", t)
            t = re.sub(r"(?<=[?&]ref=)[A-Za-z0-9-]{4,24}", lambda mm: name("referral", mm.group(0)), t)
            for value, placeholder in list(names.items()):       # a referral code also appears on its own
                if placeholder.startswith("{referral"):
                    t = t.replace(value, placeholder)
            return t

        out = []
        for m in self.messages:
            out.append(f"==== {m.n}. {m.kind} → {m.to}\nSubject: {scrub(m.shown_subject)}\n\n{scrub(m.text).rstrip()}\n")
        return "\n".join(out)

    def compare_golden(self, story: str, *, story_passed: bool = True) -> tuple[str, str | None]:
        """('same' | 'new' | 'updated' | 'changed' | 'missing' | 'not compared', diff).

        A story's first passing run writes its approved copy; E2E_UPDATE=emails accepts changes to it. A story
        that failed part-way neither writes nor updates one: its emails stop wherever it stopped."""
        import difflib

        path = GOLDEN / f"{story}.txt"
        now = self.transcript()
        if not path.exists():
            if not story_passed:
                return "not compared", None
            if os.environ.get("E2E_CI"):
                return "missing", None
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(now)
            return "new", None
        before = path.read_text()
        if before == now:
            return "same", None
        diff = "".join(difflib.unified_diff(before.splitlines(True), now.splitlines(True),
                                            f"golden/{story}.txt (approved)", "this run"))
        approving = os.environ.get("E2E_UPDATE_GOLDEN") or "emails" in os.environ.get("E2E_UPDATE", "").split(",")
        if approving and story_passed:
            path.write_text(now)
            return "updated", diff
        return "changed", diff


def normal_link(url: str, base: str) -> str:
    """A link as a kind of link, for the ledger: private tokens named, not listed one by one."""
    u = url.replace(base, "")
    u = re.sub(r"/(trip|s)/[A-Za-z0-9_-]{20,}", lambda m: f"/{m.group(1)}/{{token}}", u)
    u = re.sub(r"([?&]t=)[A-Za-z0-9_.-]{20,}", r"\1{token}", u)
    u = re.sub(r"[?&]v=[0-9a-f]+", "", u)
    return u
