"""Inline SVG icons for controls and cues: a 24px grid, round line ends, drawn in currentColor.

The editorial design carries its sections with type and photographs, so icons appear only where they
do a job: buttons (menu, close, steppers, motion, the cabin's photographs), direction (arrows), reassurance (the lock) and the ways
to reach us (phone, mail).
"""
from __future__ import annotations

_PATHS = {
    "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "arrow-ne": '<path d="M4.5 19.5 19.5 4.5M9 4.5h10.5V15"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "chevron-left": '<path d="M15.5 4.5 8 12l7.5 7.5"/>',
    "chevron-right": '<path d="m8.5 4.5 7.5 7.5-7.5 7.5"/>',
    "lock": '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3.5 6.5 8.5 6.5 8.5-6.5"/>',
    "menu": '<path d="M2 8h20M2 16h15"/>',
    "minus": '<path d="M5 12h14"/>',
    "phone": '<rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M11 18h2"/>',
    "pause": '<path d="M9 6v12M15 6v12"/>',
    "play": '<path d="M9 6l9 6-9 6z"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
}


def icon(name: str, size: int = 24, cls: str = "ic", stroke: float = 1.75) -> str:
    return (f'<svg class="{cls}" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="{stroke:g}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            f'{_PATHS[name]}</svg>')
