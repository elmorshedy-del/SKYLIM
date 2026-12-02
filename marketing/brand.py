"""Celeste's supplied Horizon artwork, shared by marketing, app and image builds."""
from __future__ import annotations

from html import escape
from pathlib import Path

BRAND_DIR = Path(__file__).resolve().parent.parent / "static" / "brand"


def wordmark(cls: str = "wm") -> str:
    """Compact SVG for headers; its parent link provides the accessible name."""
    return (f'<img class="{escape(cls)}" src="/static/brand/celeste-compact-navy.svg" '
            'width="834" height="217" alt="">')


def lockup(cls: str = "lockup", *, alt: str = "") -> str:
    """Full navy logo, including the Private Chauffeurs descriptor."""
    return (f'<img class="{escape(cls)}" src="/static/brand/celeste-primary-navy.svg" '
            f'width="834" height="258" alt="{escape(alt)}">')


def monogram_svg() -> str:
    """Browser icon: the Horizon kit's North Star."""
    return (BRAND_DIR / "celeste-icon-navy.svg").read_text()
