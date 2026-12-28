"""The people in the stories, pressing what a person presses.

A Rider uses the public site in a browser: the reservation card, Stripe's page, the trip page, the links in
their emails. The Owner uses /admin. Neither ever calls the site's code directly: what they can do is what
the site lets a person do, so a story passing means a person could have done it.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from playwright.sync_api import expect

from .browser import Window
from .stage import HOME, Person


class Rider:
    def __init__(self, win: Window, person: Person):
        self.win, self.page, self.person, self.stage = win, win.page, person, win.stage

    # ------------------------------------------------------------------ the reservation card
    def open_card(self, path: str = "/") -> None:
        self.win.go(path)
        # the Reserve a person can see: the header's on a computer, the bar along the bottom on a phone
        self.page.locator("header a[href='#reserve'], #mbar a[href='#reserve'], .tabs a[href='#reserve']") \
            .locator("visible=true").first.click()
        expect(self.page.locator("#reserve-sheet")).to_have_attribute("open", "")
        self.win.look()

    def _count(self, output: str, n: int) -> None:
        out = self.page.locator(output)
        stepper = self.page.locator(f"[data-stepper]:has({output})")
        for _ in range(12):
            have = int(out.inner_text())
            if have == n:
                return
            stepper.locator(f".step-b[data-step='{1 if n > have else -1}']").click()
        raise AssertionError(f"couldn't set {output} to {n}")

    def address(self, end: str, typed: str) -> None:
        """Type the pickup ("from") or the destination ("to") and move on: the box takes the place the text names."""
        box = self.page.locator(f"#q-{end}-addr")
        box.fill(typed)
        box.press("Tab")
        expect(self.page.locator(f"#q-{end}")).not_to_have_value("")

    def plan(self, *, origin: str, destination: str | None, date: str, guests: int = 2, bags: int = 2,
             carry_ons: int = 0, hourly: int | None = None) -> list[str]:
        """Fill in the journey, its ends as typed ("12 Prospect Ave, Hackensack, NJ", "jfk"); returns the pickup times
        offered (local, e.g. 2026-11-25T06:30)."""
        p = self.page
        if hourly:
            p.click("#reserve-sheet .mt[data-service='hourly']")
            p.select_option("#q-hours", str(hourly))
        self.address("from", origin)
        if destination:
            self.address("to", destination)
        self._count("#q-pax", guests)
        self._count("#q-bags", bags)
        self._count("#q-carry", carry_ons)
        # the times for *this* date (changing the service or hours also asks, for the date already there)
        with p.expect_response(lambda r: r.url.endswith("/api/slots")
                               and f'"date":"{date}"' in (r.request.post_data or "")) as resp:
            p.fill("#q-date", date)
            p.dispatch_event("#q-date", "change")
        self.last_slots = resp.value.json()
        p.wait_for_function("""(d) => document.querySelector(`#q-slot-grid .slot[data-local^="${d}"]`) ||
            (!document.querySelector('#q-slot-grid .slot') &&
             !/Checking/.test(document.querySelector('#q-slots-msg').textContent))""", arg=date)
        self.win.look()
        return self.times()

    def slots_message(self) -> str:
        return self.page.inner_text("#q-slots-msg") if self.page.is_visible("#q-slots-msg") else ""

    def times(self) -> list[str]:
        return self.page.eval_on_selector_all("#q-slot-grid .slot", "els => els.map(e => e.dataset.local)")

    def pick(self, local: str) -> str:
        """Choose a pickup time; returns the price shown."""
        self.page.click(f"#q-slot-grid .slot[data-local='{local}']")
        expect(self.page.locator("#quote-result")).to_be_visible()
        self.win.look()
        return self.page.inner_text("#r-price")

    def details(self, *, pickup: str | None = None, dropoff: str | None = None, flight: str | None = None,
                notes: str | None = None, meeting: str | None = None, terminal: str | None = None) -> None:
        """Press Reserve, then fill in step 1, Your Details. An address typed on the card is there already: `pickup` and
        `dropoff` are typed over it. (At an airport pickup, where to meet: `meeting` is "meet" or "curbside",
        `terminal` one of the airport's terminals.)"""
        p = self.page
        p.click("#r-book")
        expect(p.locator("#book")).to_have_attribute("open", "")
        f = p.locator("#book-form")
        # The window puts the cursor in its first box a moment after it opens; a person can't type sooner, but a
        # test can — and what it typed in the meantime would land wherever the cursor jumped to.
        expect(f.locator("[name=pickup_address]")).to_be_focused()
        if pickup or not f.locator("[name=pickup_address]").input_value():
            f.locator("[name=pickup_address]").fill(pickup or HOME)
        if dropoff is not None and f.locator("[name=dropoff_address]").is_visible():
            f.locator("[name=dropoff_address]").fill(dropoff)
        if flight and f.locator("[name=flight_number]").is_visible():
            f.locator("[name=flight_number]").fill(flight)
        if meeting:
            expect(f.locator("[data-meet]")).to_be_visible()
            self.tap("pickup_style", meeting)
        if terminal:
            f.locator("select[name=terminal]").select_option(terminal)
        f.locator("[name=name]").fill(self.person.name)
        f.locator("[name=phone]").fill(self.person.phone)
        f.locator("[name=email]").fill(self.person.email)
        if notes:
            f.locator("[name=notes]").fill(notes)
        self.win.look()
        p.click("#book-next")
        self._moved_on_to("Your Cabin")
        self.win.look()

    def _moved_on_to(self, heading: str) -> None:
        """The booking window shows the step `heading`; if it stayed put, say what it objected to."""
        try:
            expect(self.page.locator("#book-h")).to_have_text(heading)
        except AssertionError:
            p = self.page
            bad = p.eval_on_selector_all("#book-form .bad", "els => els.map(e => `${e.name}=${JSON.stringify(e.value)}`)")
            err = p.locator("#book-err")
            said = err.inner_text() if err.count() and err.is_visible() else "no message"
            raise AssertionError(f"the booking window stayed on “{p.inner_text('#book-h')}” instead of moving on to "
                                 f"“{heading}”: it said “{said}”; boxes marked: {bad or 'none'}") from None

    def cabin(self, *, mode: str | None = None, remember: bool = False) -> None:
        """Step 2, Your Cabin: choose a mode, or skip it."""
        p = self.page
        if mode or remember:
            if mode:
                p.click(f"label[for=mode-{mode}]")       # the card a person taps (the radio itself is hidden)
                expect(p.locator(f"#mode-{mode}")).to_be_checked()
            if remember:
                box = p.locator("#book-form [name=remember_preferences]")
                if not box.is_checked():
                    p.locator("#book-form label:has([name=remember_preferences])").click()
                expect(box).to_be_checked()
            p.click("#book-next")
        else:
            p.click("#book-skip")
        expect(p.locator("#book-h")).to_have_text("Review")
        self.win.look()

    def tap(self, name: str, value: str) -> None:
        """Tap one choice in Your Cabin: a kind of ride (mode) or a temperature, music or conversation setting.
        The round button itself is hidden; a person taps the card or word beside it."""
        self.page.click(f"#book-form label[for={name}-{value}]")
        expect(self.page.locator(f"#{name}-{value}")).to_be_checked()

    def chosen(self, name: str) -> str:
        """What is chosen in one of Your Cabin's groups (mode, temperature, music, conversation)."""
        return self.page.locator(f"#book-form input[name={name}]:checked").get_attribute("value")

    def back(self, heading: str) -> None:
        """Press Back in the booking window, which then shows the step `heading`."""
        self.page.click("#book-back")
        self._moved_on_to(heading)
        self.win.look()

    def review(self) -> str:
        """Step 3, Review: accept the terms. Returns the button's words (e.g. 'Reserve & Pay $245')."""
        p = self.page
        p.check("#book-form [name=accept]")
        expect(p.locator("#book-next")).not_to_have_text(re.compile("Checking"))
        self.win.look()
        return p.inner_text("#book-next")

    def send(self) -> None:
        """Press Reserve & Pay (or Send request)."""
        self.page.click("#book-next")

    def done(self) -> dict:
        """After Send request: the Done step's heading, words and trip link."""
        p = self.page
        expect(p.locator("#book-h")).to_have_text("Done")
        self.win.look()
        return {"heading": p.inner_text("#done-h"), "text": p.inner_text("#done-text"),
                "trip_url": p.get_attribute("#done-link", "href")}

    def booking_error(self) -> str:
        """The message the booking window shows under its button (empty if none)."""
        err = self.page.locator("#book-err")
        expect(err).to_be_visible()
        return err.inner_text()

    def total(self) -> str:
        """The Review step's total line (e.g. '$245 all-inclusive')."""
        return self.page.locator("#book-price dd").last.inner_text()

    # ------------------------------------------------------------------ Celeste Stars on the Review step
    def use_stars(self) -> None:
        """Tick 'Use my Stars' (on a new device this sends the 6-digit code)."""
        p = self.page
        expect(p.locator("#stars-use-row")).to_be_visible()
        with p.expect_response(lambda r: r.url.endswith("/api/stars/preview")):
            p.check("#stars-use")
        self.win.look()

    def enter_code(self, code: str) -> str:
        """Type the emailed code and press Confirm; returns what the card says after."""
        p = self.page
        p.fill("#stars-code-in", code)
        with p.expect_response(lambda r: r.url.endswith("/api/stars/verify")):
            p.click("#stars-verify")
        # Confirm stays disabled until the card has checked the code and repainted the Stars box (site.js verifyCode).
        p.wait_for_function("() => !document.querySelector('#stars-verify').disabled")
        self.win.look()
        return p.inner_text("#stars-code-msg") if p.is_visible("#stars-code-msg") else ""

    def apply_referral(self, code: str) -> str:
        p = self.page
        p.fill("#ref-in", code)
        with p.expect_response(lambda r: r.url.endswith("/api/stars/preview")):
            p.click("#ref-apply")
        self.win.look()
        return p.inner_text("#ref-msg") if p.is_visible("#ref-msg") else ""

    def choose(self, *, origin=HOME, destination="jfk", date="2026-11-25", local="2026-11-25T06:30",
               guests=2, bags=2, carry_ons=0, hourly=None, path="/") -> str:
        """Open the card, plan the journey and pick the time. Returns the price shown."""
        self.open_card(path)
        offered = self.plan(origin=origin, destination=destination, date=date, guests=guests, bags=bags,
                            carry_ons=carry_ons, hourly=hourly)
        assert local in offered, (f"{local} is not offered; times offered: {offered}; "
                                  f"message: {self.slots_message()!r}; answer: {self.last_slots}")
        return self.pick(local)

    def reserve(self, *, origin=HOME, destination="jfk", date="2026-11-25", local="2026-11-25T06:30",
                guests=2, bags=2, carry_ons=0, pickup=None, dropoff="JFK Terminal 4", hourly=None, flight=None,
                notes=None, mode=None, remember=False, path="/", meeting=None, terminal=None) -> str:
        """The whole card, start to finish, with the usual answers. Returns the price that was shown."""
        price = self.choose(origin=origin, destination=destination, date=date, local=local, guests=guests,
                            bags=bags, carry_ons=carry_ons, hourly=hourly, path=path)
        self.details(pickup=pickup, dropoff=None if hourly else dropoff, flight=flight, notes=notes, meeting=meeting,
                     terminal=terminal)
        self.cabin(mode=mode, remember=remember)
        self.review()
        self.send()
        return price

    # ------------------------------------------------------------------ Stripe's page
    def on_stripe(self) -> dict:
        """Wait for Stripe's Checkout page; return what it shows."""
        self.page.wait_for_url("https://checkout.stripe.com/**")
        return {"amount": self.page.inner_text("[data-testid=amount]"),
                "email": self.page.inner_text("[data-testid=email]"),
                "terms": self.page.inner_text("[data-testid=submit-text]"),
                "session": urlparse(self.page.url).path.rsplit("/", 1)[-1]}

    def pay(self) -> None:
        self.page.click("[data-testid=pay]")
        self.page.wait_for_url(re.compile(re.escape(self.stage.base) + r"/trip/.*checkout=returned"))
        self.win.look()

    def card_declined(self) -> str:
        self.page.click("[data-testid=decline]")
        return self.page.inner_text("[data-testid=error]")

    def stripe_tab(self):
        """Stripe's page as it is now, kept open in another tab while the rider carries on in this one."""
        tab = self.win.ctx.new_page()
        tab.goto(self.page.url, wait_until="load")
        return tab

    @staticmethod
    def press_pay(tab) -> str:
        """Press Pay on a Stripe page left open in another tab. Returns what Stripe says if the payment doesn't go
        through, or "back on the trip page" if it does."""
        tab.click("[data-testid=pay]")
        tab.wait_for_load_state("load")
        return tab.inner_text("h1") if tab.url.startswith("https://checkout.stripe.com/") else "back on the trip page"

    def back_from_stripe(self) -> None:
        self.page.click("[data-testid=back]")
        self.page.wait_for_url(re.compile(re.escape(self.stage.base) + r"/trip/.*checkout=cancelled"))
        self.win.look()

    # ------------------------------------------------------------------ the trip page
    def open(self, url: str) -> None:
        """Open a link (from an email, say) in this browser: a fresh page, as a link from an email opens, even when this
        tab already shows that page (going to the same address with only a different #part wouldn't reload it)."""
        full = url if url.startswith("http") else self.stage.base + url
        if self.page.url.split("#")[0] == full.split("#")[0]:
            self.page.goto("about:blank")
        self.win.go(url)

    def status(self) -> str:
        return self.page.inner_text("#status-pill").strip()

    def text(self, selector: str = "body") -> str:
        return self.win.text(selector)

    def sees(self, *phrases: str, selector: str = "main") -> None:
        """Each phrase is on the page as a person sees it (letter case aside: some labels are set in capitals,
        and line breaks aside)."""
        shown = self.text(selector)
        seen = " ".join(shown.split()).casefold()
        for phrase in phrases:
            assert " ".join(phrase.split()).casefold() in seen, f"the page doesn't show {phrase!r}; it shows:\n{shown}"

    def notice(self) -> str:
        """The message at the top of the trip page (after Stripe, or a payment problem)."""
        n = self.page.locator("main .notice, .notice").first
        return n.inner_text() if n.count() and n.is_visible() else ""

    def row(self, label: str) -> str:
        """The value beside a label on the trip page ('All-in price', 'Guests', 'You pay'...)."""
        row = self.page.locator(f".row:has(> span:text-is('{label}'))").first
        expect(row).to_be_visible()
        return row.locator("b").inner_text()

    def wait_for_status(self, label: str) -> None:
        """Reload the trip page until it shows this status (as the page's own refresh would)."""
        for _ in range(20):
            if label in self.status():
                return
            self.page.wait_for_timeout(250)
            self.page.reload()
        raise AssertionError(f"the trip page still says {self.status()!r}, not {label!r}")

    def pay_from_trip_page(self) -> None:
        """Press Pay securely; Stripe's page opens (or the story fails with what the trip page said instead)."""
        self.page.click("a[href$='/pay']")
        self.page.wait_for_url(lambda u: u.startswith("https://checkout.stripe.com/")
                               or ("/trip/" in u and not urlparse(u).path.endswith("/pay")))
        if not self.page.url.startswith("https://checkout.stripe.com/"):
            raise AssertionError(f"Pay securely went to {self.page.url}, which says: {self.notice()!r}")

    def cancel(self) -> tuple[str, str]:
        """Open 'Need to cancel?' and cancel. Returns (the question asked, the answer shown)."""
        p = self.page
        box = p.locator("#cancel-box")
        if box.get_attribute("open") is None:
            p.click("#cancel-box summary")
        self.win.look()
        asked = len(self.win.dialogs)
        p.click("#cancel-btn")
        expect(p.locator("#cancel-out")).not_to_be_empty()
        answer = p.inner_text("#cancel-out")
        question = self.win.dialogs[asked] if len(self.win.dialogs) > asked else ""
        return question, answer

    # ------------------------------------------------------------------ changing the ride (the trip page's card)
    def open_change(self, url: str) -> None:
        """Open the trip page at its change card (#change, where the emails' links go) and see the card open."""
        self.open(url.split("#")[0] + "#change")
        expect(self.page.locator("#change-box")).to_have_attribute("open", "")
        self.win.look()

    def stops(self) -> list[tuple[str, str]]:
        """The stops in the change card, in order: (area chosen, address typed)."""
        return [(li.locator("select").input_value(), li.locator("input").input_value())
                for li in self.page.locator("#stops [data-stop]").all()]

    def add_stop(self, place: str, address: str) -> None:
        """Press Add a stop, choose its area and type its address."""
        p = self.page
        p.click("#add-stop")
        row = p.locator("#stops [data-stop]").last
        expect(row.locator("select")).to_be_focused()
        row.locator("select").select_option(place)
        row.locator("input").fill(address)
        self.win.look()

    def _stop_tool(self, n: int, tool: str) -> None:
        self.page.locator("#stops [data-stop]").nth(n - 1).locator(f"[data-{tool}]").click()
        self.win.look()

    def move_stop_earlier(self, n: int) -> None:
        self._stop_tool(n, "up")

    def move_stop_later(self, n: int) -> None:
        self._stop_tool(n, "down")

    def remove_stop(self, n: int) -> None:
        self._stop_tool(n, "remove")

    def change_dropoff(self, *, place: str | None = None, address: str | None = None) -> None:
        box = self.page.locator("#change-box")
        if place:
            box.locator("select[name=dropoff_place]").select_option(place)
        if address is not None:
            box.locator("input[name=dropoff_address]").fill(address)

    def change_hours(self, hours: float) -> None:
        self.page.locator("#change-box select[name=hours]").select_option(f"{hours:g}" if hours % 1 else f"{hours:.1f}")

    def change_meeting(self, style: str, terminal: str | None = None) -> None:
        """Where the chauffeur meets the rider: tap 'Inside, at baggage claim' (meet) or 'At the curb' (curbside)."""
        p = self.page
        p.click(f"#change-box label[for=chg-{style}]")
        expect(p.locator(f"#chg-{style}")).to_be_checked()
        if terminal is not None:
            p.locator("#change-box select[name=terminal]").select_option(terminal)

    def see_new_total(self) -> dict:
        """Press See the new total. Returns what the card shows: summary, current, new, difference and the button's
        words — or {"message": ...} when it can't be priced."""
        p = self.page
        p.click("#change-price-btn")
        p.wait_for_function("""() => !document.querySelector('#change-quote').hidden ||
            (document.querySelector('#change-out').textContent.trim() &&
             !/Working out/.test(document.querySelector('#change-out').textContent))""")
        self.win.look()
        if p.locator("#change-quote").is_hidden():
            return {"message": p.inner_text("#change-out").strip()}
        return {"summary": p.inner_text("#change-summary"), "current": p.inner_text("#change-old"),
                "new": p.inner_text("#change-new"), "difference": p.inner_text("#change-diff"),
                "button": p.inner_text("#change-confirm-btn")}

    def _confirmed(self, button: str, out: str) -> str:
        """Press a change's confirm button. A change that costs more opens Stripe's page ("Stripe"); one at no
        charge or with a refund is made at once: returns what the card says, after the page has refreshed."""
        p = self.page
        p.click(button)
        p.wait_for_function("""([out]) => location.href.startsWith('https://checkout.stripe.com/') ||
            (document.querySelector(out) && document.querySelector(out).textContent.trim() &&
             !/Opening secure payment/.test(document.querySelector(out).textContent))""", arg=[out])
        if p.url.startswith("https://checkout.stripe.com/"):
            return "Stripe"
        said = p.inner_text(out).strip()
        if said.startswith("Done."):
            with p.expect_navigation(timeout=10_000):
                pass                                        # the page refreshes itself to show the ride as changed
            self.win.look()
        return said

    def confirm_change(self) -> str:
        return self._confirmed("#change-confirm-btn", "#change-out")

    def confirm_waiting_change(self) -> str:
        """Press the button on a change waiting for the rider (one the owner proposed, or one not paid yet)."""
        return self._confirmed("#change-pending-btn", "#change-pending-out")

    def pay_for_change(self) -> None:
        """On Stripe's page for a change: press Pay and come back to the trip page."""
        self.page.click("[data-testid=pay]")
        self.page.wait_for_url(re.compile(re.escape(self.stage.base) + r"/trip/.*change=returned"))
        self.win.look()

    def back_from_stripe_change(self) -> None:
        self.page.click("[data-testid=back]")
        self.page.wait_for_url(re.compile(re.escape(self.stage.base) + r"/trip/.*change=cancelled"))
        self.win.look()

    def wait_for_change_to_show(self) -> None:
        """Back from paying for a change, the trip page follows by itself once Stripe has confirmed (it asks every
        couple of seconds, then refreshes)."""
        self.page.wait_for_url(lambda u: "change=returned" not in u, timeout=15_000)
        self.page.wait_for_load_state("load")
        self.win.look()

    def stop_rows(self) -> list[str]:
        """The stops on the trip card, in order."""
        return [t.strip() for t in self.page.locator(".row:has(> span:text-is('Stop')) b").all_inner_texts()]

    def share(self) -> str:
        p = self.page
        p.click("#share-btn")
        link = p.locator("#share-out a")
        expect(link).to_be_visible()
        return link.get_attribute("href")

    def stop_sharing(self) -> None:
        with self.page.expect_navigation():
            self.page.click("#unshare-btn")
        self.win.look()

    def email_my_stars(self) -> str:
        self.page.click("#stars-link-btn")
        out = self.page.locator("#stars-link-out")
        expect(out).not_to_have_text(re.compile("For your privacy"))
        return out.inner_text()

    def calendar(self) -> str:
        """Press Add to calendar; return the file it downloads."""
        with self.page.expect_download() as d:
            self.page.click("a[href$='/calendar.ics']")
        return open(d.value.path(), encoding="utf-8").read()

    def map_status(self) -> str:
        """The live map's line under it ('Live', 'Last known position', 'Waiting for location…')."""
        el = self.page.locator("#pos-status")
        expect(el).not_to_have_text(re.compile(r"^\s*$"))
        return el.inner_text().strip()

    def refresh_map(self) -> None:
        """The map asks for the car's position now, as it does every 8 seconds or when the rider comes back to the
        tab (the story doesn't wait 8 seconds of real time for it)."""
        with self.page.expect_response(lambda r: "/position" in r.url):
            self.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")

    def wait_for_map(self, words: str) -> str:
        for _ in range(40):
            if words in self.map_status():
                return self.map_status()
            self.page.wait_for_timeout(250)
        raise AssertionError(f"the map says {self.map_status()!r}, not {words!r}")

    # ------------------------------------------------------------------ My Stars
    def my_stars(self) -> str:
        """Open My Stars (after following an emailed link, this device is verified)."""
        self.win.go("/stars/me")
        return self.page.inner_text("main")

    def ask_for_my_stars(self, email: str) -> str:
        """On My Stars, signed out: type an email and press 'Email me a link'. Returns what the page says."""
        p = self.page
        p.fill("#stars-email", email)
        with p.expect_response(lambda r: r.url.endswith("/api/stars/link")):
            p.click("#stars-link-form button[type=submit]")
        out = p.locator("#stars-link-out")
        expect(out).not_to_have_text(re.compile(r"^\s*$"))
        self.win.look()
        return out.inner_text()

    def not_me(self) -> None:
        """Press 'Not you?' on My Stars: this device stops showing whose Stars it was."""
        with self.page.expect_navigation():
            self.page.click("#forget")
        self.win.look()


class Owner:
    def __init__(self, win: Window, password: str):
        self.win, self.page, self.password, self.stage = win, win.page, password, win.stage
        self.signed_in_again = 0          # times the owner's page asked them to sign in again (after 12 hours)

    def sign_in(self) -> None:
        self.win.go("/admin/login")
        self.page.fill("#pw", self.password)
        with self.page.expect_navigation():
            self.page.click("button[type=submit]")
        assert urlparse(self.page.url).path == "/admin", self.page.url
        self.win.look()

    def home(self) -> None:
        self.win.go("/admin")
        if urlparse(self.page.url).path == "/admin/login":
            self.signed_in_again += 1                     # the sign-in lasts 12 hours: sign in again, as a person would
            self.sign_in()

    def notice(self) -> str:
        n = self.page.locator(".notice")
        return n.first.inner_text() if n.count() else ""

    def _press(self, form_selector: str, *, fill: dict | None = None, select: dict | None = None,
               open_details: bool = False) -> str:
        """Submit one of the owner's forms and return the message the page shows after."""
        form = self.page.locator(form_selector)
        if urlparse(self.page.url).path != "/admin" or not form.count():
            self.home()                                   # the owner opens (or refreshes) their page first
        expect(form).to_have_count(1)
        if open_details:
            details = form.locator("xpath=ancestor::details[1]")
            if details.count() and details.get_attribute("open") is None:
                details.locator("summary").first.click()
        for name, value in (fill or {}).items():
            el = form.locator(f"[name={name}]")
            if not el.is_visible():
                form.locator("summary").first.click()
            el.fill(value)
        for name, value in (select or {}).items():
            form.locator(f"select[name={name}]").select_option(value)
        with self.page.expect_navigation():
            form.locator("button[type=submit]").click()
        if urlparse(self.page.url).path == "/admin/login":
            # the 12-hour sign-in ran out while the page sat open, so the press didn't count: sign in, press again
            self.signed_in_again += 1
            self.sign_in()
            return self._press(form_selector, fill=fill, select=select, open_details=open_details)
        self.win.look()
        return self.notice()

    def approve(self, booking: dict, *, amount: str | None = None, reason: str | None = None,
                use_stars: bool = False) -> str:
        fill = {}
        if amount:
            fill = {"amount": amount, "reason": reason or ""}
        if use_stars:
            self.page.locator(f"form[action='/admin/bookings/{booking['id']}/approve'] [name=use_stars]").check()
        return self._press(f"form[action='/admin/bookings/{booking['id']}/approve']", fill=fill)

    def decline(self, booking: dict, reason: str = "") -> str:
        return self._press(f"form[action='/admin/bookings/{booking['id']}/decline']", fill={"reason": reason})

    def advance(self, booking: dict, expect_label: str | None = None) -> str:
        sel = (f"form[action='/admin/bookings/{booking['id']}/advance']:has(button.btn-primary)")
        if urlparse(self.page.url).path != "/admin" or not self.page.locator(sel).count():
            self.home()
        if expect_label:
            expect(self.page.locator(sel + " button")).to_contain_text(expect_label)
        return self._press(sel)

    def undo_en_route(self, booking: dict) -> str:
        return self._press(f"form[action='/admin/bookings/{booking['id']}/advance']:has(input[value=confirmed])",
                           open_details=True)

    def cancel(self, booking: dict, *, refund: str = "policy", reason: str = "") -> str:
        sel = f"form[action='/admin/bookings/{booking['id']}/cancel']:has(select)"
        return self._press(sel, fill={"reason": reason}, select={"refund": refund}, open_details=True)

    def cancel_choices(self, booking: dict) -> list[str]:
        """The refund choices on a trip's Cancel form (under More), as the owner reads them."""
        self.home()
        form = self.page.locator(f"form[action='/admin/bookings/{booking['id']}/cancel']:has(select)")
        details = form.locator("xpath=ancestor::details[1]")
        if details.get_attribute("open") is None:
            details.locator("summary").first.click()
        self.win.look()
        return [" ".join(t.split()) for t in form.locator("select[name=refund] option").all_text_contents()]

    def propose_change(self, booking: dict, *, stops: list[tuple[str, str]] = (), dropoff_place: str | None = None,
                       dropoff_address: str | None = None, hours: float | None = None, meeting: str | None = None,
                       terminal: str | None = None) -> str:
        """Upcoming Trips → the trip's "Propose a change": fill it in and press "Price it and send to the rider"."""
        fill, select = {}, {}
        for i, (place, address) in enumerate(stops, 1):
            select[f"stop_place_{i}"] = place
            fill[f"stop_address_{i}"] = address
        if dropoff_place:
            select["dropoff_place"] = dropoff_place
        if dropoff_address is not None:
            fill["dropoff_address"] = dropoff_address
        if hours is not None:
            select["hours"] = f"{hours:g}" if hours % 1 else f"{hours:.1f}"
        if meeting:
            select["pickup_style"] = meeting
        if terminal is not None:
            select["terminal"] = terminal
        return self._press(f"form[action='/admin/bookings/{booking['id']}/propose-change']", fill=fill,
                           select=select, open_details=True)

    def release_hold(self, booking: dict) -> str:
        return self._press(f"form[action='/admin/bookings/{booking['id']}/cancel']:has(input[value=none])")

    def clear_flag(self, booking: dict) -> str:
        return self._press(f"form[action='/admin/bookings/{booking['id']}/clear-flag']")

    def fleet(self, *, plate: str, color: str) -> str:
        return self._press("form[action='/admin/fleet']", fill={"plate": plate, "color": color})

    def instant(self) -> str:
        """Press Pause (or Resume) on instant booking."""
        return self._press("form[action='/admin/instant']")

    def card(self, booking: dict) -> str:
        """The text of the booking's card on the owner's page."""
        self.home()
        return self.page.locator(f"section.card:has(form[action^='/admin/bookings/{booking['id']}/'])").first.inner_text()

    def ride_changes(self, booking: dict) -> list[str]:
        """Tap 'Ride changes' on the trip's card and read each change: when, what, and the fare before → after."""
        self.home()
        card = self.page.locator(f"section.card:has(form[action^='/admin/bookings/{booking['id']}/'])").first
        summary = card.locator("summary", has_text="Ride changes")
        summary.click()
        self.win.look()
        rows = summary.locator("xpath=..").locator(".row")
        return [" ".join(t.split()) for t in rows.all_inner_texts()]

    def checklist(self, booking: dict) -> list[str]:
        """Tap 'Cabin checklist' on the trip's card and read the list (empty if the card has none)."""
        self.home()
        card = self.page.locator(f"section.card:has(form[action^='/admin/bookings/{booking['id']}/'])").first
        summary = card.locator("summary", has_text="Cabin checklist")
        if not summary.count():
            return []
        summary.click()
        self.win.look()
        return [" ".join(t.split()) for t in card.locator("details ul.check li").all_inner_texts()]

    def section(self, heading: str) -> str:
        """The text of one part of the owner's page, from its heading to the next ('Needs Your Attention'...)."""
        self.home()
        return self.page.evaluate("""(h) => {
          const sec = [...document.querySelectorAll('.sec h2')].find(e => e.textContent.trim() === h);
          if (!sec) return '';
          let out = '', el = sec.parentElement.nextElementSibling;
          while (el && !el.classList.contains('sec')) { out += el.innerText + '\\n'; el = el.nextElementSibling; }
          return out;
        }""", heading)

    def sign_out(self) -> None:
        if urlparse(self.page.url).path != "/admin":
            self.home()
        with self.page.expect_navigation():
            self.page.click("form[action='/admin/logout'] button")
        self.win.look()

    def wrong_password(self, password: str) -> str:
        self.win.go("/admin/login")
        self.page.fill("#pw", password)
        with self.win.expecting(401), self.page.expect_navigation():
            self.page.click("button[type=submit]")
        self.win.look()
        return self.page.inner_text("main")

    # ------------------------------------------------------------------ Celeste Stars
    def stars_page(self) -> str:
        self.win.go("/admin/stars")
        return self.page.inner_text("main")

    def stars_switch(self, key: str, on: bool = True) -> str:
        """Turn one of the three Stars switches on or off ('stars', 'stars_spend', 'referrals')."""
        if urlparse(self.page.url).path != "/admin/stars":
            self.stars_page()
        form = self.page.locator(f"form[action='/admin/stars/switch']:has(input[name=key][value={key}])")
        button = form.locator(f"button[name=on][value={'on' if on else 'off'}]")
        if not button.count():
            return ""                                   # already as asked
        with self.page.expect_navigation():
            button.click()
        self.win.look()
        return self.notice()

    def stars_on(self, *, spend: bool = True, referrals: bool = True) -> None:
        self.stars_switch("stars")
        if spend:
            self.stars_switch("stars_spend")
        if referrals:
            self.stars_switch("referrals")

    def find_rider(self, q: str) -> None:
        self.stars_page()
        self.page.fill("form[action='/admin/stars'] input[name=q]", q)
        with self.page.expect_navigation():
            self.page.click("form[action='/admin/stars'] button")
        with self.page.expect_navigation():
            self.page.locator("a[href^='/admin/stars/customers/']").first.click()
        self.win.look()

    def stars_rules(self, values: dict[str, str] | None = None, *, ticks: dict[str, bool] | None = None,
                    save: bool = False) -> str:
        """In 'Change the Rules', type `values` (by box name) and set `ticks`, then press Preview, or Save the new
        rules. Returns the message the page shows after ('' after a preview that went through)."""
        if urlparse(self.page.url).path not in ("/admin/stars", "/admin/stars/settings"):
            self.stars_page()
        f = self.page.locator("form[action='/admin/stars/settings']")
        for name, value in (values or {}).items():
            f.locator(f"[name={name}]").fill(value)
        for name, on in (ticks or {}).items():
            f.locator(f"[name={name}]").set_checked(on)
        with self.page.expect_navigation():
            f.locator(f"button[name=action][value={'save' if save else 'preview'}]").click()
        self.win.look()
        return self.notice()

    def saved_versions(self) -> list[tuple[str, list[str]]]:
        """On the Stars page, open each saved version of the rules: (when it was saved, its rules), newest first."""
        if urlparse(self.page.url).path not in ("/admin/stars", "/admin/stars/settings"):
            self.stars_page()
        out = []
        for d in self.page.locator("xpath=//section[p[normalize-space(.)='Saved Versions']]//details").all():
            d.locator("summary").click()
            expect(d).to_have_attribute("open", "")
            out.append((" ".join(d.locator("summary").inner_text().split()), d.locator("li").all_inner_texts()))
        self.win.look()
        return out

    def referral_code(self, on: bool) -> str:
        """On a rider's page in the Stars section: switch their referral code on or off."""
        with self.page.expect_navigation():
            self.page.click(f"form[action$='/code'] button[name=active][value={'on' if on else 'off'}]")
        self.win.look()
        return self.notice()

    def combine(self, other_email: str) -> str:
        """On a rider's page: combine another email's Stars and trips into this rider."""
        f = self.page.locator("form[action$='/merge']")
        f.locator("[name=other_email]").fill(other_email)
        with self.page.expect_navigation():
            f.locator("button[type=submit]").click()
        self.win.look()
        return self.notice()

    def correct_email(self, new_email: str) -> str:
        """On a rider's page: change the rider's email."""
        f = self.page.locator("form[action$='/email']")
        f.locator("[name=new_email]").fill(new_email)
        with self.page.expect_navigation():
            f.locator("button[type=submit]").click()
        self.win.look()
        return self.notice()

    def adjust_stars(self, email: str, stars: int, reason: str) -> str:
        self.find_rider(email)
        f = self.page.locator("form[action$='/adjust']")
        f.locator("[name=stars]").fill(str(stars))
        f.locator("[name=reason]").fill(reason)
        with self.page.expect_navigation():
            f.locator("button[type=submit]").click()
        self.win.look()
        return self.notice()

    # ------------------------------------------------------------------ calendar, terms, test trip, inbox
    def block(self, starts: str, ends: str, note: str = "") -> str:
        """Block the car from `starts` until `ends` (New York times, e.g. 2026-11-25T05:00)."""
        return self._press("form[action='/admin/blocks']", fill={"starts": starts, "ends": ends, "note": note})

    def remove_block(self) -> str:
        return self._press("form[action^='/admin/blocks/'][action$='/remove']")

    # ------------------------------------------------------------------ Emails
    def open_email(self, label: str) -> None:
        """Dashboard → Emails ("Change the wording") → the email by its name in the list."""
        self.home()
        with self.page.expect_navigation():
            self.page.click("a[href='/admin/emails']")
        self.win.look()
        with self.page.expect_navigation():
            self.page.locator("a.email-row", has_text=label).first.click()
        self.win.look()

    def word_email(self, *, subject: str | None = None, heading: str | None = None, body: str | None = None,
                   press: str = "preview") -> str:
        """Change the open email's wording and press Preview or Save; returns the message the page shows."""
        f = self.page.locator("form.email-form")
        for name, value in (("subject", subject), ("heading", heading), ("body", body)):
            if value is not None:
                f.locator(f"[name={name}]").fill(value)
        with self.page.expect_navigation():
            f.locator(f"button[value={press}]").click()
        self.win.look()
        return self.notice()

    def email_preview(self) -> dict:
        """What Preview shows: who it goes to, the subject, the plain copy, and the designed copy as a reader sees
        it (its words, and the words on its buttons)."""
        box = self.page.locator("#preview")
        expect(box).to_be_visible()
        frame = self.page.frame_locator("#preview iframe.email-frame")
        return {"to": box.locator("p.small").first.inner_text(), "subject": box.locator("p b").first.inner_text(),
                "text": box.locator("pre.email-text").inner_text(), "designed": frame.locator("body").inner_text(),
                "buttons": [" ".join(t.split()) for t in frame.locator("td.btn a").all_inner_texts()]}

    def email_list(self) -> dict[str, str]:
        """The Emails list: each email's name and whether it is in the owner's wording or the original."""
        self.win.go("/admin/emails")
        rows = self.page.locator("a.email-row")
        return {rows.nth(i).locator("b").inner_text(): rows.nth(i).locator(".pill").inner_text()
                for i in range(rows.count())}

    def email_back_to_original(self) -> str:
        with self.page.expect_navigation():
            self.page.click("form[action$='/reset'] button")
        self.win.look()
        return self.notice()

    def policy(self, rows: list[tuple[int, int]], *, save: bool = True) -> str:
        """Set the refund windows (hours before pickup, percent) in the policy editor; returns its message."""
        self.win.go("/admin/policy")
        f = self.page.locator("form[action='/admin/policy']")
        for i in range(f.locator("input[name^=hours_]").count()):
            h, pct = rows[i] if i < len(rows) else ("", "")
            f.locator(f"[name=hours_{i}]").fill(str(h))
            f.locator(f"[name=percent_{i}]").fill(str(pct))
        with self.page.expect_navigation():
            f.locator("button[value=preview]").click()
        self.win.look()
        if save:
            with self.page.expect_navigation():
                self.page.locator("form[action='/admin/policy'] button[value=save]").click()
            self.win.look()
        return self.notice()

    def test_trip(self) -> None:
        """Press 'Start a $1.00 test trip' (it goes straight to Stripe)."""
        if urlparse(self.page.url).path != "/admin":
            self.home()
        self.page.click("form[action='/admin/test-trip'] button")
        self.page.wait_for_url("https://checkout.stripe.com/**")

    def sent_by_hand(self) -> str:
        return self._press("form[action^='/admin/outbox/']")

    def inquiry_handled(self) -> str:
        return self._press("form[action^='/admin/inquiries/']")
