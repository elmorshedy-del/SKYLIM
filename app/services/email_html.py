"""Branded HTML emails: every email goes with a designed version beside its plain text, from the same wording.

Two designs, in app/templates/email/: confirmed.html, the receipt, and message.html for every other email — its
heading, the message's paragraphs, the trip at a glance as a table and its links as buttons (services/
email_templates turns the wording into those blocks). The page is written with classes in a <style> block, and
css_inline copies those rules onto each element (the form Gmail and Outlook read), keeping the block for the mail
apps that also honour it: the brand web fonts and the narrow-screen layout.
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


def render(design: str, subject: str, *, copy: dict, preheader: str = "", **facts) -> str:
    """The finished HTML for one email: `design` is "confirmed" or "message", `copy` the email's wording."""
    html = _env.get_template(f"{design}.html").render(
        subject=subject, base=get_settings().public_base_url.rstrip("/"), brand=data.BRAND, copy=copy,
        preheader=preheader, **facts)
    return _inliner.inline(html)
