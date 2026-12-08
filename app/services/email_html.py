"""Branded HTML emails: app/templates/email/<kind>.html, drawn from the same facts as the plain-text copy.

Only kinds with a template get an HTML part; the rest go as plain text. The page is written with classes in a
<style> block, and css_inline copies those rules onto each element (the form Gmail and Outlook read), keeping the
block for the mail apps that also honour it: the brand web fonts and the narrow-screen layout.
"""
from __future__ import annotations

from pathlib import Path

import css_inline
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

import data
from ..config import get_settings

DIR = Path(__file__).resolve().parent.parent / "templates" / "email"
_env = Environment(loader=FileSystemLoader(str(DIR)), autoescape=select_autoescape(["html"]),
                   undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
_inliner = css_inline.CSSInliner(keep_style_tags=True)


def designed(kind: str) -> bool:
    """Whether this kind of email has a designed HTML version."""
    return (DIR / f"{kind}.html").is_file()


def render(kind: str, subject: str, **facts) -> str | None:
    """The finished HTML for one email, or None if this kind has no design yet."""
    if not designed(kind):
        return None
    html = _env.get_template(f"{kind}.html").render(
        subject=subject, base=get_settings().public_base_url.rstrip("/"), brand=data.BRAND,
        copy=data.EMAILS[kind], preheader=data.EMAILS[kind].get("preheader", ""), **facts)
    return _inliner.inline(html)
