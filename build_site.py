#!/usr/bin/env python3
"""Inject data/events.json and data/sync_report.json into index.html and generate data/malaysia-races.ics."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
INDEX_PATH = ROOT / "index.html"
ICS_PATH = DATA_DIR / "malaysia-races.ics"

START_MARKER = "/*__PAYLOAD_START__*/"
END_MARKER = "/*__PAYLOAD_END__*/"


def ics_escape(val: str) -> str:
    return (
        val.replace("\\", "\\\\")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def generate_ics(events: list[dict[str, Any]]) -> str:
    now_stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    today_iso = dt.date.today().isoformat()
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Malaysia Running & Trail Calendar//lari.wanji.my//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:Malaysia Running & Trail Calendar",
        "X-WR-TIMEZONE:Asia/Kuala_Lumpur",
        "REFRESH-INTERVAL;VALUE=DURATION:P1D",
        "X-PUBLISHED-TTL:P1D",
    ]
    for ev in events:
        date_iso = ev.get("date")
        if not date_iso or date_iso < today_iso:
            continue
        try:
            start_d = dt.date.fromisoformat(date_iso)
        except ValueError:
            continue
        end_d = start_d + dt.timedelta(days=1)
        uid_hash = hashlib.sha1(f"{date_iso}|{ev.get('title', '')}".encode("utf-8")).hexdigest()[:16]
        desc_parts = [f"Register / Info: {ev.get('registration_url', '')}"]
        if ev.get("distances"):
            desc_parts.append(f"Distances: {', '.join(ev['distances'])}")
        if ev.get("cutoff_display"):
            desc_parts.append(f"Cut-off Times: {ev['cutoff_display']}")
        if ev.get("price"):
            desc_parts.append(f"Fee: {ev['price']}")
        if ev.get("reg_close_date"):
            desc_parts.append(f"Registration Closes: {ev['reg_close_date']}")
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{uid_hash}@lari.wanji.my",
            f"DTSTAMP:{now_stamp}",
            f"DTSTART;VALUE=DATE:{start_d.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{end_d.strftime('%Y%m%d')}",
            f"SUMMARY:{ics_escape(ev.get('title', 'Running Event'))}",
            f"LOCATION:{ics_escape(ev.get('venue') or ev.get('state') or 'Malaysia')}",
            f"DESCRIPTION:{ics_escape(chr(10).join(desc_parts))}",
            f"URL:{ev.get('registration_url', 'https://lari.wanji.my')}",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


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

    ics_content = generate_ics(events)
    ICS_PATH.write_text(ics_content, encoding="utf-8")
    print(f"Updated {INDEX_PATH} with {len(events)} events ({len(updated)} bytes)")
    print(f"Generated {ICS_PATH} ({len(ics_content)} bytes)")


if __name__ == "__main__":
    main()
