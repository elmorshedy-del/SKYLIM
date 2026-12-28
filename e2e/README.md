# End-to-End Run

One command plays the whole site the way riders and the owner use it — in a real browser, on a desktop
and on a phone — and checks that everything goes exactly right: every page, button and link, every booking
path and its emails, payments and refunds, the trip day, the shared trip link and the car on the map.

```
python3 -m e2e
```

It ends with a short summary and a report to open in a browser: `reports/e2e/index.html`. The same report in
one file, to open on a phone or send on, is `reports/e2e/summary.html` (it leaves out the pictures of each step).

## What it needs

- **PostgreSQL** with a database the run may wipe. By default
  `postgresql://meridian:meridian@localhost/meridian_e2e`; the command makes it if it's missing and the user
  may make databases (otherwise: `createdb -O meridian meridian_e2e`). Point `E2E_DATABASE_URL` elsewhere
  to use another. **Never point it at a database you want to keep** — every story starts by emptying it.
- **The tools**: `pip install -r requirements-dev.txt`, then `python3 -m playwright install chromium`.

Nothing leaves the machine. Stripe, the email service (Postmark), the car's tracker and the chauffeur's
phone are stand-ins the stories steer; the clock is frozen at Friday, November 20 2026, 10:00 AM in
New York and moves only when a story says time passes.

## What it covers

| File | What it plays |
|---|---|
| `test_addresses.py` | The address box: an address typed on a phone, all the way to the receipt; places that need a choice or their town; a terminal typed with the airport; pages that name a county and a town of the price map; the area list when the lookup is down |
| `test_booking.py` | Reserving and paying on desktop and phone, hourly hire, a flight, every cabin choice and going Back in the booking window, a declined card, coming back from Stripe unpaid and the reminder, a hold lapsing without payment, a payment arriving after the hold lapsed, the calendar file |
| `test_requests.py` | Requests the owner approves (at the price or a new one), declines, never-paid approvals, released holds, instant booking paused and resumed |
| `test_cancelling.py` | Cancelling by the rider and by the owner, full, part and no refunds, a deadline passing while the page is open, a refund Stripe refuses |
| `test_changes.py` | Changing a ride after it is booked: a nearby stop at no charge, a stop out of the way paid through Stripe (and backing out, then paying from the trip page), a new drop-off with the difference back, stops planned in the card, more hours on an hourly ride, the airport meeting point, changes closing two hours before pickup, a change paid after it was replaced, and the owner proposing changes the rider confirms |
| `test_trip_day.py` | The chauffeur's buttons from setting off to drop-off, undoing, one trip at a time, sharing the car's location |
| `test_tracking.py` | The car on the map and the shared trip link from start to end: the chauffeur's phone and the car's tracker reporting (and reports refused), a late report not moving the car back, the map following the car, the shared link before, during and after the trip, links ending on cancellation, tracking switched off, how long locations are kept, the owner's test trip |
| `test_stars.py` | Celeste Stars: switching on, earning, spending with the emailed code, referral links and typed codes, Stars coming back on a cancellation, expiry; the owner changing the rules (preview, mistakes, saving), adjusting a balance, switching a rider's code off and on, combining two emails, correcting one, and using a rider's Stars on a request; "Not you?" on My Stars |
| `test_admin.py` | The owner's page: signing in and out, too many wrong passwords, blocking time, terms changing while a rider books, the test trip, vehicle details, rewording an email (a misspelt placeholder, the preview, saving, the next email in the new words, back to the original), the email service stumbling or refusing, personal journeys, the Google Ads download |
| `test_edges.py` | Two riders after one time, a price left open too long, Stripe down, forged and replayed payment messages, broken and altered links, mistakes on the card, bots, the owner pressing a button on an out-of-date page |
| `test_explore.py` | **Explorers** — paths nobody planned (below) |
| `test_pages.py` | **Every page** as a rider (desktop and phone) and as the owner (below) |
| `test_zz_coverage.py` | **Coverage**: anything the site has that the run never exercised (below) |

### After every story, the run also checks

- every email the story caused: delivered, to the right person, from the right sender, with the right
  reference, every link in it working, and the words exactly as approved in `golden/<story>.txt`; the
  designed copy is pictured as a mail app shows it, on a desktop and on a phone, and must fit the screen;
- no page showed a script error or a refusal the story didn't expect, and nothing tried to reach an address
  outside the site;
- the site never answered with a server error.

### The explorers

- `test_explore_lifecycle`: random histories of riders, the owner, Stripe and the clock (book, pay, pay
  late, cancel, approve, decline, the chauffeur's buttons, hours passing, Stripe resending or failing, the
  email service stumbling, sharing, the tracker reporting…). After every step it checks the rules that must
  always hold: every status change allowed; money held only for trips going ahead, refunded, or flagged to the
  owner; the site's money agreeing with Stripe's; the calendar held exactly by the trips that hold it; every
  rider told of every change once; the car's location kept only while a trip is under way; a shared link
  working exactly while it should and telling nothing private. When a rule breaks, the history is shrunk to
  the shortest one that still breaks it and printed step by step.
- `test_explore_trip_day`: the same on the day of two paid trips, minute by minute.
- `test_explore_api`: Schemathesis sends every endpoint of the site's API the strangest requests its
  schema allows (and some it doesn't); none may get a server error.
- `test_explore_awkward_text`: every box of the reservation and the enquiry filled with awkward text (an
  invisible zero character, a script, HTML, a database trick, right-to-left and zero-width characters, emoji,
  accents, nothing but spaces, far too much). The site must refuse with a message or keep the text exactly
  (the invisible zero character, which the database can't store, is left behind), and show what it keeps as
  plain text — never run as code — on the trip page, the owner's page and in emails.

How long they walk: `E2E_EXPLORE_EXAMPLES` (histories, default 60), `E2E_EXPLORE_STEPS` (steps each,
default 40), `E2E_FUZZ_EXAMPLES` (requests per API endpoint, default 30). Longer walks find rarer problems.

They walk the same paths on every run (a fixed seed), so the same code always gets the same result, whoever
runs it: the test agent's protocol, [docs/TEST-AGENT.md](../docs/TEST-AGENT.md), depends on that. `E2E_RANDOM=1`
walks new paths instead, remembers any that fail in `.e2e-cache/` to try first next time, and shrinks a failing
path to the shortest one that still fails.

### Every page

On each page, opened as a rider on a desktop and on a phone and as the owner, the crawl follows every link
(and checks that a link to a part of a page finds it), presses every control that changes nothing for real
(tabs, questions, the photo carousel, menus, dialogs) and checks each does something visible, checks that
nothing spills sideways and every picture and font loads, runs the accessibility checks of axe-core (WCAG 2.2
A and AA), and compares the page with its approved picture in `golden/look/`. It also checks that
`robots.txt` names the sitemap, keeps every crawler it names (search engines and AI assistants alike) out of
private pages and lets them read every page the sitemap lists, and that the health check the host polls
(`/healthz`) answers.

### Coverage

The run reads from the site's own code what it has — every address it answers, every kind of email, every
status change its rules allow — and, from the pages, every control and link. On a run of the whole suite
(`python3 -m e2e` with nothing after it), anything never exercised fails the run, unless
`ledger_exclusions.py` excuses it with a reason.

Controls count per page, except in the three windows every page that has them shares (one template each): the
reservation card, the booking window and Contact us. Their controls count once, wherever they are pressed, so a
landing page that opens the booking window doesn't need its own copy of every cabin choice pressed.

## Reading the report

`reports/e2e/index.html` opens with the verdict, then:

- **Needs fixing**: what failed, in plain words.
- **Worth a look**: things that work as built but deserve a second look; they don't fail the run.
- **Known problems**: problems already reported and not fixed yet (`known.py`). They don't fail the run;
  the report says when one stops showing up, so a fix is noticed. The list is empty now: every problem the
  run has found so far is fixed, and each fix has a story or check that fails if the problem comes back.
- **Coverage**: how much of the site the run exercised.
- **Stories**: each one — what it checks, what it found, its emails (pictured, with their words), its pictures
  and what Stripe sent.
- **How each page looks**: every page's picture, with the differences marked where one changed.

## Approving a change

The approved emails, pictures and accessibility results are files in `golden/`, kept with the code. When the
site changes on purpose, the run shows what differs; read it in the report, and if it's right, approve it:

```
E2E_UPDATE=emails python3 -m e2e -k <story>              # the story's emails, as they are now
E2E_UPDATE=look,axe python3 -m e2e e2e/test_pages.py      # the pages' pictures and accessibility results
```

A new story writes its approved emails on its first passing run. Set `E2E_CI=1` on a build server so a missing
approved copy fails instead.

## Running part of it

```
python3 -m e2e e2e/test_tracking.py        # one file
python3 -m e2e -k cancel                   # stories whose names mention "cancel"
python3 -m e2e -x                          # stop at the first failure
```

Anything after `python3 -m e2e` goes to pytest. `python3 -m pytest e2e` works too.

## Writing a story

A story is a test that takes `story` and plays people, in plain steps:

```python
def test_rider_cancels_for_a_full_refund(story):
    """Two days before pickup Jordan cancels from the trip page. Before pressing anything the page says what comes
    back and until when; the question asked names the amount; Stripe refunds exactly that. ..."""
    jordan, b = _paid_trip(story)                           # Jordan reserves and pays, in the browser
    story.stage.at("2026-11-23T09:00")                      # the clock moves to Monday morning
    jordan.open(story.stage.trip_url(b) + "#cancel")        # where the receipt's "Cancel this trip" link goes
    jordan.sees(f"Cancel now and {money(FARE)}, your full fare, goes straight back to your original payment method.")
    question, answer = jordan.cancel()
    assert answer == f"Cancelled. {money(FARE)} is on its way back to you, and a confirmation is in your inbox."
    assert [r["amount"] for r in story.stripe.refunds] == [FARE]
    story.tick()                                            # Stripe's refund message arrives
    story.mail.one("refunded").says(f"A refund of {money(FARE)} has been issued", b["ref"])
```

Amounts come from `fares.py`, from the code that prices the site: `FARE` is Jordan's usual trip as booked,
`money(FARE)` the way Stripe, the trip page and emails write it ("$245.00"), `shown(FARE)` the way the reservation
card does ("$245"), and `quoted`, `listed`, `changed` and `STARS` price any other journey, change or Stars balance.
So a change of prices needs no story edited, only the approved emails (`E2E_UPDATE=emails`). A story that needs a
fare of a certain kind checks it at its start and says so.

`story.rider(SAM, device="phone")` is another rider on a phone, `story.owner()` the owner, signed in;
`story.note("…")` records something worth a look. `stage.py` has the
stand-ins and the clock, `actors.py` the riders' and the owner's steps, `mailbox.py` the email checks,
`browser.py` the browser windows and their checks, `ledger.py` the coverage.

## When something goes wrong

- *"needs an empty PostgreSQL database"*: see "What it needs".
- *A page picture differs*: open the report's side-by-side picture; approve with `E2E_UPDATE=look` if the
  change is meant.
- *A story fails only now and then*: run it alone a few times (`for i in 1 2 3; do python3 -m e2e -k <name>;
  done`); the report pictures the page at the moments the story names, and the failure says which step broke.
