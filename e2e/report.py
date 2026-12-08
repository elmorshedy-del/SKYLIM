"""The run's report: reports/e2e/index.html (filled in below)."""
from __future__ import annotations

import json
from pathlib import Path


def write(report_dir: Path) -> Path:
    stories = json.loads((report_dir / "stories.json").read_text())
    out = report_dir / "index.html"
    out.write_text("<!doctype html><meta charset=utf-8><title>End-to-end run</title><pre>"
                   + json.dumps([{k: s[k] for k in ("name", "outcome", "problems")} for s in stories], indent=1)
                   + "</pre>")
    return out
