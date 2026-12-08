"""Problems the run has found and the owner has been told about, not fixed yet.

A known problem doesn't fail the run: where it shows up, the story notes it instead ("Worth a look" in the
report), so a run stays green until something *new* goes wrong. Each entry says what is wrong in plain words.
When the site is fixed the problem stops showing up: delete its entry here (the report lists entries that no
story met, so a fixed problem is noticed).
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class Known:
    key: str
    pattern: str          # matched against a problem's text
    words: str            # what is wrong, for the owner


KNOWN: list[Known] = []      # every problem found so far is fixed

_seen: set[str] = set()


def sort(problems: list[str], tally: Counter) -> list[str]:
    """Take the known problems out of `problems`, counting each in `tally`; return the new ones."""
    new = []
    for p in problems:
        k = next((k for k in KNOWN if re.search(k.pattern, p)), None)
        if k is None:
            new.append(p)
        else:
            tally[k.key] += 1
            _seen.add(k.key)
    return new


def notes(tally: Counter) -> list[str]:
    """One note per known problem a story met, however many ways it was met."""
    return [f"Known problem (not fixed yet): {k.words} Seen {tally[k.key]}×." for k in KNOWN if tally[k.key]]


def unseen() -> list[Known]:
    """Known problems no story met in this run: fixed, perhaps (or not exercised)."""
    return [k for k in KNOWN if k.key not in _seen]
