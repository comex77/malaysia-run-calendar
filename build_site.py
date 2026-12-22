#!/usr/bin/env python3
"""Inject data/events.json and data/sync_report.json into index.html."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
INDEX_PATH = ROOT / "index.html"

START_MARKER = "/*__PAYLOAD_START__*/"
END_MARKER = "/*__PAYLOAD_END__*/"


def main() -> None:
    events = json.loads((DATA_DIR / "events.json").read_text(encoding="utf-8"))
    report = json.loads((DATA_DIR / "sync_report.json").read_text(encoding="utf-8"))
    js_json = json.dumps(
        {"events": events, "report": report},
        separators=(",", ":"),
        ensure_ascii=False,
    ).replace("</", "<\\/")

    html = INDEX_PATH.read_text(encoding="utf-8")
    s_idx = html.index(START_MARKER) + len(START_MARKER)
    e_idx = html.index(END_MARKER)
    updated = html[:s_idx] + js_json + html[e_idx:]
    INDEX_PATH.write_text(updated, encoding="utf-8")
    print(f"Updated {INDEX_PATH} with {len(events)} events ({len(updated)} bytes)")


if __name__ == "__main__":
    main()
