"""How a rider meets the chauffeur at a commercial airport (data.AIRPORT_PICKUP).

Inside, at baggage claim, is the default — the site promises it — or at the curb, if the rider prefers. The terminal
is optional: the chauffeur follows the flight either way, and it names the lot the chauffeur uses. Airport parking
is part of the all-in fare, so neither choice changes the price. Private aviation (an FBO) and every other pickup
have no choice to make.
"""
from __future__ import annotations

from typing import Optional

import data

STYLES = {"meet": "Inside, at baggage claim", "curbside": "At the curb"}
DEFAULT = "meet"


class MeetingError(ValueError):
    """A meeting choice that doesn't fit the pickup; the message is the rider's."""


def terminals(origin: str) -> Optional[list[str]]:
    """The terminals of a commercial airport pickup, or None where there is no meeting choice."""
    rows = data.AIRPORT_PICKUP.get(origin)
    return [name for name, _ in rows] if rows else None


def lot(origin: str, terminal: Optional[str]) -> str:
    """Where the chauffeur parks to meet inside (for the owner), or '' when not known."""
    for name, where in data.AIRPORT_PICKUP.get(origin, ()):
        if name == terminal:
            return where
    return ""


def choose(origin: str, style: Optional[str], terminal: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """The (style, terminal) to store for a pickup: the default where the airport has a choice and none was made,
    nothing where it has none. A terminal must be one of the airport's; '' or None means "not sure yet"."""
    names = terminals(origin)
    if names is None:
        return None, None
    style = style or DEFAULT
    if style not in STYLES:
        raise MeetingError("Choose how to meet your chauffeur.")
    terminal = (terminal or "").strip() or None
    if len(names) == 1:
        terminal = names[0]
    elif terminal is not None and terminal not in names:
        raise MeetingError("Choose your terminal from the list, or 'Not sure yet'.")
    return style, terminal


def label(style: Optional[str], terminal: Optional[str]) -> str:
    """'Inside, at baggage claim · Terminal 4' — or '' for a pickup with no meeting choice."""
    if not style:
        return ""
    return " · ".join(x for x in (STYLES[style], terminal) if x)
