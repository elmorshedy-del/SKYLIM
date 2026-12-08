"""What the coverage test (test_zz_coverage.py) may find unexercised, and why.

Every entry needs its reason. Anything the site has that no story or explorer touched, and that isn't named
here, fails a full run: so a page, button, email or status change added later fails the run until a story covers
it — or until it is named here, with the reason, for someone to read.

Keys are as the coverage test prints them.
"""

# (method, address) the run never requests
ROUTES: dict[tuple[str, str], str] = {}

# kinds of email the run never sends
EMAILS: dict[str, str] = {}

# status changes the run never makes: (from, to)
TRANSITIONS: dict[tuple[str | None, str], str] = {}

# controls seen on a page but never pressed: (page, control key)
BUTTONS: dict[tuple[str, str], str] = {}

# links seen but never followed
LINKS: dict[str, str] = {}
