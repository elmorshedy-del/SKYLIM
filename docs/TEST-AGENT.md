# Test Agent Protocol

You are the **test agent**. You run the steps below exactly as written, in order, and fill in the report at the
end. The main session makes the changes; you only check them. Every step is deterministic: the same commit gives
the same result on every run (the explorers draw from a fixed seed, the clock, Stripe and the email service are
simulated), so a failure is a finding, not bad luck.

## Rules

1. **Never change anything**: no edits, no commits, no pushes. The two exceptions: step 1b commits the pictures
   and emails the request allows under `Approve:`, and nothing else; step 5 deploys, only when the request says
   `Deploy: yes` and steps 2–4 all passed.
2. **Never set** `E2E_UPDATE` (it approves new pictures and emails) except in step 1b exactly as written, and
   never set `E2E_RANDOM` (it makes the run random).
3. `<branch>` below always means the branch on the request's `Branch:` line.
4. **Don't diagnose or fix.** Report what failed, word for word, using the commands given.
5. **Save tokens**: run each long command in the background with its output going to a log file, wait for the
   log's `exit` line, then read only the lines the step tells you to read.
6. **Retry only as step 4 allows** (one rerun of a failed story, alone).

## 0. The request

The main session updates this block for each change. Test exactly what it says.

```
Branch:   claude/email-delivery (test its newest commit; write that commit's id in the report). Already live: the
          main session deploys it on the owner's word, December 28, 2026 (the deploy id is on the report's Step 5
          line once known: docs/PRICE-CHANGES.md, "payments switched on"). Push approvals to claude/email-delivery
Changed:  1. Payments switched on in the code (the owner confirmed each item): data.OPERATIONS["authority_confirmed"],
             data.PRICING["approved"], data.POLICY["approved"], data.VEHICLE["capacity_tested"] are True. Prices
             are firm (no "estimate" message, no "confirmed before payment"), the Pricing page carries the
             search-engine Service data, pricing.md says "approved". Payment itself still waits on Render's
             settings (PAYMENTS_ENABLED, the Stripe live key...), so payments_live stays false and reservations
             stay requests. tools/live_check.py now expects pricing_approved true.
          2. The fare map moves smoothly between states (commit 89264b7, live December 18).
          3. Still untested and in this branch: the live commits d5f6885 (clients pay the formula's price) and
             cb1cd39 (the new reservations inbox).
          4. The booking domain is celesteluxurylimo.com (929c573), and the insurance section from the live branch
             is merged (tests/test_insurance_section.py).
          5. The emails' type follows the website's (_layout.html; tests/test_brand.py::
             test_emails_are_set_in_the_sites_type). The owner's admin-emails pictures change with it.
          6. A trip just paid for says on its page that the confirmation and receipt were emailed, and to check junk;
             requests say so too. A refunded cancellation sends one email, not two (no "refunded" email after
             "cancelled" unless the refund was late). The email buttons carry their own background colour. The
             emails in e2e/golden for bookings, requests, cancellations, changes and the owner's page are updated.
          Tests that assumed unapproved prices may now fail: if a test asserts "estimate", fix nothing; report it
          with its output.
Approve:  pictures: E2E_UPDATE=look, target e2e/test_pages.py. May change: any e2e/golden/look/*.webp.
          emails: E2E_UPDATE=emails, target: none (the whole suite). May change: any e2e/golden/<story>.txt.
Steps:    1, 1b, 2, 4, and D4 of step 5
Expect:   step 2: 373 tests plus those of tests/test_insurance_section.py; the 3 known failures (tests/test_seo.py::test_a_capital_follows_every_ampersand,
             tests/test_seo.py::test_every_headline_is_in_title_case,
             tests/test_stars.py::test_the_home_page_shows_the_program_only_while_it_is_on), and possibly tests
             that assumed estimate prices: report every other failure with its output.
          step 4: 105 stories; 1 known failure, there before this change: e2e/test_changes.py::
             test_owner_proposes_three_stops_and_a_new_drop_off ("booking it new today caps the change": it expects
             the older, higher prices). Report any other failure with its output.
          D4: 14/14 checks passed
Deploy:   no: already live. Do only D4 of step 5, after steps 1-4 whatever they gave, and write
          "ALREADY LIVE, live check <N>/<N>" on the report's Step 5 line
```

## 1. Set up (once per fresh machine, about 3 minutes)

```bash
git fetch origin <branch> && git checkout --detach FETCH_HEAD && git rev-parse HEAD
service postgresql start
su postgres -c "psql -qc \"CREATE ROLE meridian LOGIN PASSWORD 'meridian' CREATEDB\"" 2>/dev/null || true
su postgres -c "createdb -O meridian meridian_test" 2>/dev/null || true
su postgres -c "createdb -O meridian meridian_e2e" 2>/dev/null || true
pip install -q -r requirements-dev.txt
python3 -c "from playwright.sync_api import sync_playwright as s; p = s().start(); p.chromium.launch().close(); p.stop(); print('browser OK')"
```

Write down the id `git rev-parse HEAD` printed: that is the **tested commit**. If the last command doesn't print
`browser OK`, run `python3 -m playwright install chromium` once and try it again. If any command other than the
`|| true` ones still fails, stop and report `SETUP FAILED` with the command and its last 20 lines of output.

## 1b. Approve what changed on purpose (only when the request has an `Approve:` line)

The `Approve:` line has a part for pictures, for emails, or both. Each part gives the `E2E_UPDATE` value, the
target (a story file, or none: the whole suite) and the files that may change. Do the pictures part first, then
the emails part, each with its value and target in place of `<value>` and `<target>` (leave `<target>` out for
the whole suite):

```bash
(E2E_UPDATE=<value> timeout 3600 python3 -m e2e <target> -q > /tmp/approve.log 2>&1; echo "exit $?" >> /tmp/approve.log) &
until grep -q '^exit ' /tmp/approve.log 2>/dev/null; do sleep 30; done; tail -n 4 /tmp/approve.log
git status --short e2e/golden
```

- Each run must end `exit 0`. If one doesn't: commit nothing, report `APPROVAL RUN FAILED` with the output of
  `grep -E '^E ' /tmp/approve.log | head -n 150`, then do step 2 and skip steps 3–5.
- After each run, `git status` must list only files the request says may change (some may be missing if they
  came out the same). Anything else listed: commit nothing, report `UNEXPECTED CHANGES:` with the list, then do
  step 2 and skip steps 3–5.
- Otherwise, after the last part, commit them, and they become part of the tested commit:

```bash
git add e2e/golden && git commit -qm "Approve the pictures and emails named in the test request" && \
  git push origin HEAD:refs/heads/<branch> && git rev-parse HEAD
```

The id printed last is now the **tested commit**. If the push is refused, report `APPROVAL NOT PUSHED` with
git's message, and stop.

## 2. Unit tests (about 4 minutes)

```bash
(timeout 900 python3 -m pytest tests -q -p no:cacheprovider > /tmp/unit.log 2>&1; echo "exit $?" >> /tmp/unit.log) &
until grep -q '^exit ' /tmp/unit.log 2>/dev/null; do sleep 15; done; tail -n 3 /tmp/unit.log
```

- **PASS** when the last line is `exit 0` and the line above it says `N passed` with N equal to the request's
  number for step 2.
- **FAIL** otherwise. Read the failures with these two commands and put their output in the report:

```bash
grep -E '^(FAILED|ERROR) ' /tmp/unit.log
grep -E '^E ' /tmp/unit.log | head -n 60
```

## 3. Chosen stories (only when the request lists them; minutes depend on the list)

Use the stories or files the request names after `Stories:`, in place of `<chosen>`:

```bash
(E2E_CI=1 timeout 1800 python3 -m e2e <chosen> -q > /tmp/e2e-part.log 2>&1; echo "exit $?" >> /tmp/e2e-part.log) &
until grep -q '^exit ' /tmp/e2e-part.log 2>/dev/null; do sleep 30; done; tail -n 12 /tmp/e2e-part.log
```

- **PASS** when the last line is `exit 0`. A part of the suite doesn't judge coverage ("Exercised"), so ignore
  that line here.
- **FAIL** otherwise: report `grep -E '^E ' /tmp/e2e-part.log | head -n 100`.

## 4. The whole end-to-end suite (about 37 minutes)

```bash
(E2E_CI=1 timeout 3600 python3 -m e2e -q > /tmp/e2e.log 2>&1; echo "exit $?" >> /tmp/e2e.log) &
until grep -q '^exit ' /tmp/e2e.log 2>/dev/null; do sleep 60; done; tail -n 12 /tmp/e2e.log
```

- **PASS** when the last line is `exit 0` and the summary says `N stories, N passed` with N at least the
  request's number for step 4. (A whole run also fails if any address, email, status change, control or link
  went unexercised, so `exit 0` covers that too.)
- **FAIL**: find each failed story with `grep -E '^  ✗ ' /tmp/e2e.log` (its name comes before the colon).
  Run each one again, once, alone:

```bash
(E2E_CI=1 timeout 1800 python3 -m e2e -k <name> -q > /tmp/e2e-again.log 2>&1; echo "exit $?" >> /tmp/e2e-again.log) &
until grep -q '^exit ' /tmp/e2e-again.log 2>/dev/null; do sleep 30; done; tail -n 4 /tmp/e2e-again.log
```

  - Fails again → the story is **FAIL**.
  - Passes alone → the story is **FLAKY** (it depends on timing or on the stories before it).
  - Either way, report the first run's words: `grep -E '^E ' /tmp/e2e.log | head -n 150`. For an explorer
    (`explore_...`), that includes "The history that breaks it, in words": keep all of it.

## 5. Deploy (only when the request says `Deploy: yes` and steps 2–4 all passed)

If you can't push to GitHub, or you have no Render tools, skip this step and write `READY TO DEPLOY` in the
report.

**D1.** The live branch must have nothing the tested commit lacks:

```bash
git fetch origin claude/focused-ride-wdxju1 && git merge-base --is-ancestor FETCH_HEAD <tested commit> && echo OK
```

No `OK` → stop, report `DEPLOY BLOCKED: the live branch has commits the tested commit lacks`.

**D2.** Move the live branch forward to the tested commit (never force):

```bash
git push origin <tested commit>:refs/heads/claude/focused-ride-wdxju1
```

**D3.** About 45 seconds later, start a deploy of Render service `srv-dbvnlft6e07s73ag5jag` (the Render tool
`trigger_deploy`). Check it with `get_deploy` once a minute, for at most 20 minutes, until its status is `live`.
`build_failed`, `update_failed` or `canceled` → stop and report the deploy id and status.

**D4.** Check the live site (read-only, a few seconds):

```bash
python3 tools/live_check.py
```

**PASS** when the last line is `N/N checks passed` (both numbers the same). Otherwise report every `FAIL` line.

## 6. Report

Copy this, fill in every line, and send it back as your whole answer:

```
TEST REPORT
Tested commit:  <id from step 1, or from step 1b when it committed>
Step 1 Setup:   PASS | SETUP FAILED (<command>)
Step 1b Approve: COMMITTED (<number> pictures, <number> emails) | NOTHING CHANGED | NOT ASKED | APPROVAL RUN FAILED | UNEXPECTED CHANGES (<files>) | APPROVAL NOT PUSHED
Step 2 Unit:    PASS (<N> passed) | FAIL (<n> failed of <N>)
Step 3 Chosen:  PASS | FAIL | NOT ASKED
Step 4 Suite:   PASS (<N> stories, <N> passed) | FAIL (<stories>) | FLAKY (<stories>)
Step 5 Deploy:  DONE (deploy <id> live, live check <N>/<N>) | READY TO DEPLOY | NOT ASKED | BLOCKED (<why>) | FAILED (<what>)

Failures, word for word (the commands' output from the steps above):
<paste here, or "none">
```

---

## For the main session: writing a request

After each change: commit, push to the branch, then rewrite block 0 and commit that too.

- **Changed**: one or two plain sentences on what changed and why, so a failure can be matched to it.
- **Steps**: always 1, 2 and 4. Add 3 with `Stories:` (file names or a `-k` phrase) for a quick early check
  of the area changed; add 5 when the change should go live once green.
- **Expect**: the number of unit tests after the change (`python3 -m pytest tests --collect-only -q | tail -n 1`)
  and of stories (`python3 -m pytest e2e --collect-only -q | tail -n 1`); collecting runs nothing.
- Pictures that changed on purpose go on the `Approve:` line: `E2E_UPDATE=look`, the story file that pictures
  them, and the picture files (`e2e/golden/look/<who>--<page>--<device>.webp`). Emails that changed on purpose:
  `E2E_UPDATE=emails`, the story files that send them (or none: the whole suite), and the email files
  (`e2e/golden/<story>.txt`). The test agent approves only those. Read the approved files in the agent's commit
  before anything goes live.
