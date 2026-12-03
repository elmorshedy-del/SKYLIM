"""Cancellation wording on the built pages, swapped for the policy in force when a page is served.

Pages are built ahead of time with the default policy (data.POLICY). The owner can change the refund windows in
/admin at any time, so every cancellation phrase in the HTML sits in a marked span, and app/web/site.py swaps the
words for the policy in force as it serves the page (`live`). The FAQ's structured data and the page config carry
the same phrases as JSON strings, and are swapped too.
"""
from __future__ import annotations

import json
import re
from html import escape

import data
from app.domain.cancellation import CancellationPolicy

DEFAULT = CancellationPolicy.build(data.POLICY["version"], data.POLICY["refund_tiers"])
SPAN = re.compile(r'<span data-policy="(\w+)">(.*?)</span>', re.S)


def texts(terms: CancellationPolicy) -> dict[str, str]:
    return {"headline": terms.headline(), "title": terms.title(), "summary": terms.summary(),
            "details": terms.details()}


def span(key: str) -> str:
    """Build time: the default wording, marked so it can be swapped when served."""
    return f'<span data-policy="{key}">{escape(texts(DEFAULT)[key])}</span>'


def answer(text: str) -> str:
    """An FAQ answer as HTML: the policy answer marked for swapping, any other answer escaped."""
    return span("details") if text == DEFAULT.details() else escape(text)


def _json(text: str) -> str:
    return json.dumps(text)[1:-1]


def config_version(version: str) -> str:
    """How the page config (marketing.page.page_config) writes the policy version."""
    return f'"policyVersion":{json.dumps(version)}'


def live(html: str, terms: CancellationPolicy) -> str:
    """Serve time: put the policy in force into a page built with the default."""
    if terms == DEFAULT:
        return html
    new, old = texts(terms), texts(DEFAULT)
    html = SPAN.sub(lambda m: f'<span data-policy="{m.group(1)}">{escape(new[m.group(1)])}</span>', html)
    for key in ("details", "summary", "headline"):          # JSON strings (the FAQ's structured data)
        html = html.replace(_json(old[key]), _json(new[key]))
    return html.replace(config_version(DEFAULT.version), config_version(terms.version))
