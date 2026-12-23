#!/usr/bin/env python3
"""
Malaysia Running & Trail Events Aggregator (zero-dependency Python 3).

Pulls live upcoming event listings directly from publicly accessible Malaysian
running/trail registration sites, normalizes them into a unified schema,
deduplicates overlapping listings, and writes:
  - data/events.json
  - data/sync_report.json

Sources returning HTTP 403 / bot protection (e.g. CheckPointSpot, Ticket2U) are
deliberately NOT bypassed; they are logged in the sync report so you can add
official API feeds, organizer submissions, or CSV imports later.
"""

from __future__ import annotations

import datetime as dt
import html as html_mod
import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT = "Mozilla/5.0 (compatible; MalaysiaRunCalendar/1.0)"
TIMEOUT = 15
TODAY = dt.date.today()

ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"

MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

STATE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Virtual", re.compile(r"\b(anywhere|anytime|virtual|online)\b", re.I)),
    ("Putrajaya", re.compile(r"\b(putrajaya|dataran putrajaya|anjung floria|wetland)\b", re.I)),
    ("Kuala Lumpur", re.compile(r"\b(kuala lumpur|klcc|dataran merdeka|dataran dbkl|padang merbok|bukit jalil|bukit kiara|kepong|ttdi|alam damai|\bkl\b)\b", re.I)),
    ("Selangor", re.compile(r"\b(selangor|shah alam|cyberjaya|klang|gombak|kajang|subang|petaling|puncak alam|sungai besar|semenyih|selayang|kemensah|frim|bukit lagong|bukit jelutong|sepang|batu caves|setia alam)\b", re.I)),
    ("Penang", re.compile(r"\b(penang|pulau pinang|georgetown|george town|butterworth|batu kawan|nibong tebal|permatang pauh|bukit mertajam|straits quay|gertak sanggul|youth park|penang hill)\b", re.I)),
    ("Johor", re.compile(r"\b(johor|jb\b|skudai|muar|kluang|batu pahat|pasir gudang|iskandar|lambak|angsana)\b", re.I)),
    ("Kedah", re.compile(r"\b(kedah|alor setar|alor star|langkawi|jerai|pendang|jitra|yan\b|pulau tuba|sungai petani|guar chempedak)\b", re.I)),
    ("Perlis", re.compile(r"\b(perlis|kangar|arau)\b", re.I)),
    ("Perak", re.compile(r"\b(perak|ipoh|taiping|kuala kangsar|batu gajah|selama|pangkor|parit buntar|seri manjung|teluk intan)\b", re.I)),
    ("Melaka", re.compile(r"\b(melaka|malacca|klebang|ayer keroh)\b", re.I)),
    ("Negeri Sembilan", re.compile(r"\b(negeri sembilan|seremban|port dickson|kuala pilah|seri menanti|nilai)\b", re.I)),
    ("Pahang", re.compile(r"\b(pahang|cameron|fraser|janda baik|bentong|taman negara|merapoh|kuantan|pekan|jerantut)\b", re.I)),
    ("Terengganu", re.compile(r"\b(terengganu|kuala nerus|gong badak|kemaman|marang)\b", re.I)),
    ("Kelantan", re.compile(r"\b(kelantan|kota bharu)\b", re.I)),
    ("Sabah", re.compile(r"\b(sabah|kota kinabalu|kota belud|kadamaian|kundasang|tawau|sandakan|lahad datu)\b", re.I)),
    ("Sarawak", re.compile(r"\b(sarawak|kuching|miri|bintulu|sibu|samarahan|saradise|mbks|jagoi|bau/stass|borneo)\b", re.I)),
    ("Labuan", re.compile(r"\blabuan\b", re.I)),
]

NON_MALAYSIA_RE = re.compile(
    r"\b(singapore|davao|los angeles|manila|jakarta|bangkok|vietnam|cambodia|thailand|indonesia|philippines|hong kong|tokyo|taiwan|london|australia)\b",
    re.I,
)


def fetch_html(url: str, retries: int = 2) -> str:
    import time

    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-MY,en;q=0.9",
    }
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return resp.read().decode("utf-8", errors="ignore")
        except urllib.error.HTTPError as err:
            last_err = err
            if err.code in (429, 502, 503, 504) and attempt < retries:
                time.sleep(2.5 * (attempt + 1))
                continue
            raise
        except Exception as err:
            last_err = err
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
    raise last_err  # type: ignore[misc]


def clean_text(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw)
    text = html_mod.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def detect_state(text: str) -> str:
    for state, pattern in STATE_PATTERNS:
        if pattern.search(text):
            return state
    return "Malaysia"


def classify_event(title: str, venue: str, extra: str = "") -> str:
    combined = f"{title} {venue} {extra}"
    if re.search(r"\b(virtual|anywhere|anytime)\b", combined, re.I):
        return "Virtual"
    if re.search(r"\b(trails?|ultra|skyrace|skyclimb|utmb|hiking|mountain|trans\s+\w+|backyard|georace|100k)\b", combined, re.I):
        return "Trail / Ultra"
    if re.search(r"\b(cycling|ride|duathlon|triathlon|aquathlon|oceanman|swim|hyrox|hybrid)\b", combined, re.I):
        return "Multi-sport / Ride"
    if re.search(r"\b(marathon|half marathon|samarathon|seremban half|kangar half|42\.?\d*km|21\.?\d*km|hm|fm)\b", combined, re.I):
        return "Marathon / Half"
    if re.search(r"\b(walk|briskwalk|pet walk)\b", combined, re.I):
        return "Walk / Fun Run"
    return "Road / Fun Run"


def extract_distances(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for m in re.finditer(r"\b(\d+(?:\.\d+)?)\s*(km|k)\b", text, re.I):
        val = m.group(1)
        try:
            num = float(val)
        except ValueError:
            continue
        if num <= 0 or num > 350:
            continue
        label = f"{int(num)}KM" if num.is_integer() else f"{num}KM"
        if label not in seen:
            seen.add(label)
            found.append(label)
    if re.search(r"\bhalf marathon\b", text, re.I) and "21KM" not in seen and "21.1KM" not in seen:
        found.append("21KM")
    if re.search(r"\b(?<!half )marathon\b", text, re.I) and not any(k in seen for k in ("42KM", "42.2KM", "42.195KM")):
        found.append("42KM")
    return found[:6]


def parse_full_date(text: str) -> str | None:
    """Parse dates like '12th Dec 2026', 'Fri, 26 Mar 2027', '4th Jul 2027 (Sunday)'."""
    m = re.search(
        r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})",
        text,
    )
    if not m:
        return None
    day = int(m.group(1))
    month = MONTH_MAP.get(m.group(2).lower())
    year = int(m.group(3))
    if not month or not (1 <= day <= 31):
        return None
    try:
        return dt.date(year, month, day).isoformat()
    except ValueError:
        return None


def infer_howei_date(month_abbr: str, day_num: str) -> str | None:
    month = MONTH_MAP.get(month_abbr.lower().strip())
    if not month or not day_num.isdigit():
        return None
    day = int(day_num)
    for year in (TODAY.year, TODAY.year + 1):
        try:
            candidate = dt.date(year, month, day)
        except ValueError:
            continue
        if candidate >= TODAY - dt.timedelta(days=30):
            return candidate.isoformat()
    return None


def make_slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    return re.sub(r"\b(2026|2027|powered|by|jomrun|virtual|run|the)\b", " ", s).strip()


def fetch_racexasia() -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for page in (1, 2, 3):
        url = "https://www.racexasia.com/events" if page == 1 else f"https://www.racexasia.com/events/page/{page}"
        try:
            page_html = fetch_html(url)
        except Exception:
            break
        parts = page_html.split('<div class="event-content">')[1:]
        if not parts:
            break
        for part in parts:
            title_m = re.search(r'<a[^>]*href="([^"]*)"[^>]*class="title"[^>]*>(.*?)</a>', part, re.S)
            if not title_m:
                continue
            href, raw_title = title_m.group(1).strip(), title_m.group(2)
            reg_url = href if href.startswith("http") else f"https://www.racexasia.com{href}"
            if reg_url in seen_urls:
                continue
            seen_urls.add(reg_url)

            title = clean_text(raw_title)
            loc_m = re.search(r'<div class="location">(.*?)</div>', part, re.S)
            venue = clean_text(loc_m.group(1)) if loc_m else ""
            date_m = re.search(r'<div class="date">(.*?)</div>', part, re.S)
            date_str = clean_text(date_m.group(1)) if date_m else ""
            iso_date = parse_full_date(date_str)

            status = "Closed" if "status closed" in part.lower() else "Open"
            state = detect_state(f"{title} {venue}")
            events.append({
                "title": title,
                "date": iso_date,
                "date_display": date_str,
                "time": "",
                "venue": venue or state,
                "state": state,
                "type": classify_event(title, venue),
                "distances": extract_distances(title),
                "price": "",
                "status": status,
                "source": "RaceXasia",
                "registration_url": reg_url,
            })
    return events


def fetch_experiencenr() -> list[dict[str, Any]]:
    page_html = fetch_html("https://experiencenr.com/events")
    events: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for m in re.finditer(r'<a\s+href="(/events/[^"]+)"\s+class="card-hover[^"]*">(.*?)</a>', page_html, re.S):
        href, body = m.group(1), m.group(2)
        reg_url = f"https://experiencenr.com{href}"
        if reg_url in seen_urls:
            continue
        seen_urls.add(reg_url)

        tokens = [clean_text(t) for t in re.split(r"<[^>]+>", body)]
        tokens = [t for t in tokens if t]
        if not tokens:
            continue

        status = "Open" if "Open" in tokens else ("Closed" if "Closed" in tokens else "Check Site")
        distances = [t.upper() for t in tokens if re.fullmatch(r"\d+(?:\.\d+)?KM", t, re.I)]
        price = next((t for t in tokens if "RM" in t), "")
        date_str = next((t for t in tokens if parse_full_date(t)), "")
        iso_date = parse_full_date(date_str) if date_str else None

        skip = {status, "Register", price, date_str, *distances}
        text_candidates = [t for t in tokens if t not in skip and t.upper() not in distances]
        title = text_candidates[0] if text_candidates else href.split("/")[-1]
        venue = text_candidates[1] if len(text_candidates) > 1 else ""

        events.append({
            "title": title,
            "date": iso_date,
            "date_display": date_str,
            "time": "",
            "venue": venue,
            "state": detect_state(f"{title} {venue}"),
            "type": classify_event(title, venue, " ".join(distances)),
            "distances": distances,
            "price": price,
            "status": status,
            "source": "NR Global (ExperienceNR)",
            "registration_url": reg_url,
        })
    return events


def fetch_howei() -> list[dict[str, Any]]:
    page_html = fetch_html("https://howei.com/events")
    events: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    non_run_re = re.compile(
        r"\b(hrdf|recruitment|ai-driven|scaling your business|e-tickets|stem|entrepreneur|mastery|athletic conditioning|free trial|training session)\b",
        re.I,
    )

    # Split at card wrappers containing event_details links.
    # Each card emits an image link (no text tokens) followed by a text link with title/date/venue/time.
    blocks = re.split(r'(?=<a\s+href="https?://howei\.com/event_details/)', page_html)
    for block in blocks[1:]:
        link_m = re.match(r'<a\s+href="(https?://howei\.com/event_details/[^"]+)"', block)
        if not link_m:
            continue
        reg_url = link_m.group(1).strip()
        if reg_url in seen_urls:
            continue

        end_idx = block.find("REGISTER")
        snippet = block[: end_idx + 40] if end_idx > 0 else block[:3000]
        if "ENQUIRE NOW" in snippet:
            continue

        tokens = [clean_text(t) for t in re.split(r"<[^>]+>", snippet)]
        tokens = [t for t in tokens if t and len(t) < 140 and t != "×"]
        if len(tokens) < 4:
            continue

        # Find Month + Day pair: e.g. ['Alor Setar 10', 'Jul', '24', 'Sat', 'Ukir Arena...', '5.00 AM']
        month_idx = -1
        for i in range(1, len(tokens) - 1):
            if tokens[i].lower()[:3] in MONTH_MAP and len(tokens[i]) <= 4 and tokens[i + 1].isdigit():
                month_idx = i
                break
        if month_idx == -1:
            continue

        title = tokens[month_idx - 1]
        if title in ("REGISTER", "Closed") or non_run_re.search(title):
            continue

        iso_date = infer_howei_date(tokens[month_idx], tokens[month_idx + 1])
        day_of_week = tokens[month_idx + 2] if month_idx + 2 < len(tokens) and len(tokens[month_idx + 2]) == 3 else ""
        date_display = f"{day_of_week + ', ' if day_of_week else ''}{tokens[month_idx + 1]} {tokens[month_idx]} {iso_date[:4] if iso_date else ''}".strip()

        after = tokens[month_idx + 3 : month_idx + 8]
        time_str = next(
            (t for t in after if re.search(r"\b\d{1,2}[:.]\d{2}\s*(AM|PM)?\b", t, re.I) or t.lower() == "anytime"),
            "",
        )
        venue = ""
        for t in after:
            if t in ("REGISTER", "Closed", time_str) or re.match(r"^\d{1,2}[:.]\d{2}", t) or t.lower() == "anytime":
                continue
            venue = t
            break

        if NON_MALAYSIA_RE.search(f"{title} {venue}") or non_run_re.search(venue):
            continue

        seen_urls.add(reg_url)
        status = "Closed" if "Closed" in tokens[: month_idx + 1] or "Closed" in after else "Open"
        state = detect_state(f"{title} {venue}")
        events.append({
            "title": title,
            "date": iso_date,
            "date_display": date_display,
            "time": time_str,
            "venue": venue or state,
            "state": state,
            "type": classify_event(title, venue),
            "distances": extract_distances(title),
            "price": "",
            "status": status,
            "source": "Howei",
            "registration_url": reg_url,
        })
    return events


def fetch_jomrun() -> list[dict[str, Any]]:
    page_html = fetch_html("https://www.jomrun.com/events")
    events: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for m in re.finditer(
        r'<a\s+href="(https://www\.jomrun\.com/event/[^"]+)"[^>]*>\s*<div class="col-lg-4[^"]*">(.*?)</div>\s*</a>',
        page_html,
        re.S,
    ):
        reg_url, body = m.group(1).strip(), m.group(2)
        if reg_url in seen_urls:
            continue
        title_m = re.search(r"<h3[^>]*>(.*?)</h3>", body, re.S)
        title = clean_text(title_m.group(1)) if title_m else ""
        if not title:
            alt_m = re.search(r'alt="([^"]+)"', body)
            title = clean_text(alt_m.group(1)) if alt_m else ""
        if not title or NON_MALAYSIA_RE.search(title):
            continue
        seen_urls.add(reg_url)

        body_text = clean_text(body)
        date_m = re.search(r"\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\s+\d{4}", body_text)
        date_str = date_m.group(0) if date_m else ""
        iso_date = parse_full_date(date_str) if date_str else None
        time_m = re.search(r"\d{1,2}:\d{2}\s*(?:AM|PM)", body_text, re.I)
        time_str = time_m.group(0) if time_m else ""

        state = detect_state(title)
        events.append({
            "title": title,
            "date": iso_date,
            "date_display": date_str,
            "time": time_str,
            "venue": state if state != "Malaysia" else "Malaysia (check event page)",
            "state": state,
            "type": classify_event(title, ""),
            "distances": extract_distances(title),
            "price": "",
            "status": "Open",
            "source": "JomRun",
            "registration_url": reg_url,
        })
    return events


INFOLARIAN_URL = "https://infolarianmalaysia.blogspot.com/2026/07/2027-malaysia-event-running-calendar.html"


def source_from_url(url: str) -> str:
    low = url.lower()
    if "checkpointspot.asia" in low:
        return "CheckPointSpot (via Info Larian)"
    if "ticket2u.com" in low:
        return "Ticket2U (via Info Larian)"
    if "howei.com" in low:
        return "Howei"
    if "racexasia.com" in low:
        return "RaceXasia"
    if "jomrun.com" in low:
        return "JomRun"
    if "experiencenr.com" in low:
        return "NR Global (ExperienceNR)"
    if "heyjom.com" in low or "helocity.io" in low:
        return "HeyJom (via Info Larian)"
    if "utmb.world" in low:
        return "UTMB World"
    if "getbiib.com" in low:
        return "GetBIIb (via Info Larian)"
    if "absolutego.my" in low:
        return "AbsoluteGo (via Info Larian)"
    if "naisc2go.com" in low:
        return "NAISC2GO (via Info Larian)"
    return "Info Larian Malaysia"


def fetch_infolarian() -> list[dict[str, Any]]:
    page_html = fetch_html(INFOLARIAN_URL)
    m = re.search(
        r'<div[^>]*class=["\'][^"\']*post-body[^"\']*["\'][^>]*>(.*?)<div[^>]*class=["\']post-footer',
        page_html,
        re.S,
    )
    body = m.group(1) if m else page_html

    # Split at block boundaries while preserving inline <a> links inside each line
    raw_lines = re.split(r"(?:<br\s*/?>|</?(?:div|p|li)[^>]*>)", body, flags=re.I)
    events: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    year = 2027

    # Match lines starting with DD/MM or DD-DD/MM (optional space)
    date_prefix_re = re.compile(r"^\s*(\d{1,2})(?:\s*[-–&]\s*(\d{1,2}))?\s*/\s*(\d{1,2})(?:\s*/\s*(\d{2,4}))?\s+(.+)$")

    for raw in raw_lines:
        if not raw.strip():
            continue
        text = clean_text(raw)
        if not text:
            continue
        # Track section year if present (e.g. "November 2027", "January 2027")
        yr_m = re.fullmatch(r"(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+(202\d)", text, re.I)
        if yr_m:
            year = int(yr_m.group(1))
            continue

        dm = date_prefix_re.match(text)
        if not dm:
            continue
        start_day = int(dm.group(1))
        end_day = int(dm.group(2)) if dm.group(2) else None
        month = int(dm.group(3))
        yr_tok = dm.group(4)
        ev_year = int(yr_tok) if yr_tok and len(yr_tok) == 4 else (2000 + int(yr_tok) if yr_tok else year)

        if not (1 <= month <= 12 and 1 <= start_day <= 31):
            continue
        try:
            iso_date = dt.date(ev_year, month, start_day).isoformat()
            month_abbr = dt.date(ev_year, month, 1).strftime("%b")
            wk = dt.date(ev_year, month, start_day).strftime("%a")
        except ValueError:
            continue

        if end_day:
            date_display = f"{start_day}-{end_day} {month_abbr} {ev_year}"
        else:
            date_display = f"{wk}, {start_day:02d} {month_abbr} {ev_year}"

        # Extract registration link if present
        link_m = re.search(r'<a[^>]*href=["\'](https?://[^"\']+)["\'][^>]*>(.*?)</a>', raw, re.S | re.I)
        rest_text = dm.group(5)
        if link_m:
            reg_url = html_mod.unescape(link_m.group(1).strip())
            anchor_text = clean_text(link_m.group(2))
            short_platform = re.fullmatch(r"(?:cps|rxa|jr|hj|t2u|nr|howei|jomrun|heyjom|ticket2u|racexasia|checkpointspot|register|link|here|click here)", anchor_text, re.I)
            if short_platform or len(anchor_text) <= 4:
                # Strip trailing platform tags like "- CPS / RXA" or "(CPS)"
                title_raw = re.sub(r"\s*[\(\[]?\b(?:cps|rxa|jr|hj|t2u|nr|howei|jomrun|heyjom|ticket2u|racexasia|checkpointspot)\b(?:\s*/\s*\b(?:cps|rxa|jr|hj|t2u|nr|howei|jomrun|heyjom|ticket2u|racexasia|checkpointspot)\b)*[\)\]]?\s*$", "", rest_text, flags=re.I)
                title_raw = re.sub(r"\s*[-–/:|]+\s*$", "", title_raw).strip()
            else:
                title_raw = anchor_text
            status = "Open"
            source = source_from_url(reg_url)
        else:
            reg_url = INFOLARIAN_URL
            title_raw = rest_text
            status = "TBA"
            source = "Info Larian Malaysia"

        # Clean trailing annotations like (NEW), (SOLD OUT), (FULL), (POSTPONED)
        if re.search(r"\b(sold out|full|closed)\b", rest_text, re.I):
            status = "Closed"
        elif re.search(r"\b(cancelled|canceled|postponed)\b", rest_text, re.I):
            status = "Closed"

        title = re.sub(r"\s*\((?:new|updated|open|coming soon|early bird|sold out|full|closed|register.*)\)\s*$", "", title_raw, flags=re.I).strip()
        title = re.sub(r"\s*[-–|]+\s*$", "", title).strip()
        title = re.sub(r"^[-–•*]\s*", "", title).strip()
        if len(title) < 3:
            continue
        # Skip duplicate summary lines like "2027 HSL Samarathon (16/5)" (already filtered by prefix regex)
        if NON_MALAYSIA_RE.search(title):
            continue

        # Append year if helpful only? Keep original clean title from listing
        slug_key = (make_slug(title), iso_date)
        if slug_key in seen_keys:
            continue
        seen_keys.add(slug_key)

        state = detect_state(title)
        events.append({
            "title": title,
            "date": iso_date,
            "date_display": date_display,
            "time": "",
            "venue": state if state != "Malaysia" else "Malaysia (check event page)",
            "state": state,
            "type": classify_event(title, ""),
            "distances": extract_distances(title),
            "price": "",
            "status": status,
            "source": source,
            "registration_url": reg_url,
        })
    return events


def curated_utmb_malaysia() -> list[dict[str, Any]]:
    # Verified from https://malaysia.utmb.world/runners/event-schedule
    return [
        {
            "title": "Malaysia Ultra-Trail by UTMB 2027",
            "date": "2027-09-04",
            "date_display": "Sat, 04 Sep 2027 - Sun, 05 Sep 2027",
            "time": "05:00 AM",
            "venue": "Jalan Kota / Dataran Warisan, Taiping, Perak",
            "state": "Perak",
            "type": "Trail / Ultra",
            "distances": ["100KM", "50KM", "25KM"],
            "price": "",
            "status": "Open",
            "source": "UTMB World",
            "registration_url": "https://malaysia.utmb.world/runners/event-schedule",
        }
    ]


def deduplicate(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for ev in events:
        key = (make_slug(ev["title"]), ev["date"] or ev["date_display"])
        if key not in by_key:
            ev["sources"] = [ev["source"]]
            by_key[key] = ev
        else:
            existing = by_key[key]
            if ev["source"] not in existing["sources"]:
                existing["sources"].append(ev["source"])
            # Prefer a real direct registration URL over the blogspot index URL
            if existing.get("registration_url") == INFOLARIAN_URL and ev.get("registration_url") != INFOLARIAN_URL:
                existing["registration_url"] = ev["registration_url"]
                existing["source"] = ev["source"]
            # Prefer Open/Closed over TBA
            if existing.get("status") == "TBA" and ev.get("status") in ("Open", "Closed"):
                existing["status"] = ev["status"]
            # Enrich missing fields
            for field in ("price", "time"):
                if not existing.get(field) and ev.get(field):
                    existing[field] = ev[field]
            if ("check event page" in existing.get("venue", "").lower() or existing.get("venue") in ("", "Malaysia")) and ev.get("venue") and "check event page" not in ev.get("venue", "").lower():
                existing["venue"] = ev["venue"]
            if len(ev.get("distances", [])) > len(existing.get("distances", [])):
                existing["distances"] = ev["distances"]
            if existing.get("state") == "Malaysia" and ev.get("state") != "Malaysia":
                existing["state"] = ev["state"]
    return list(by_key.values())


def enrich_event_detail(ev: dict[str, Any]) -> None:
    """Fetch RaceXasia / Howei detail page to extract distances, fee range, and reg close date."""
    url = ev.get("registration_url", "")
    if ev.get("status") != "Open":
        return
    if not ("racexasia.com/event/" in url or "howei.com/event_details/" in url):
        return
    try:
        page_html = fetch_html(url)
    except Exception:
        return
    text = re.sub(
        r"\s+",
        " ",
        html_mod.unescape(re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", page_html, flags=re.S)),
    )
    # Extract distances if missing or fewer than 2
    if len(ev.get("distances", [])) < 2:
        found: list[str] = []
        seen: set[str] = set()
        for m in re.finditer(r"\b(\d+(?:\.\d+)?)\s?km\b", text, re.I):
            try:
                num = float(m.group(1))
            except ValueError:
                continue
            if num < 1 or num > 250:
                continue
            lbl = f"{int(num)}KM" if num.is_integer() else f"{num}KM"
            if lbl not in seen:
                seen.add(lbl)
                found.append(lbl)
        if found:
            # Sort descending so flagship distance comes first
            found.sort(key=lambda d: float(d[:-2]), reverse=True)
            ev["distances"] = found[:6]

    # Extract starting fee (ignore tiny RM3 processing fees)
    if not ev.get("price"):
        fees: list[float] = []
        for m in re.finditer(r"\bRM\s?(\d{2,4}(?:\.\d{2})?)\b", text, re.I):
            try:
                val = float(m.group(1))
            except ValueError:
                continue
            if 10 <= val <= 1500:
                fees.append(val)
        if fees:
            low = min(fees)
            ev["price"] = f"From RM {int(low)}" if low.is_integer() else f"From RM {low:.2f}"

    # Extract registration close date (common on RaceXasia / Howei)
    if not ev.get("reg_close_date"):
        cm = re.search(
            r"(?:registration\s+close[sd]?|closing\s+date|registration\s+ends?)\s*:?\s*(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})",
            text,
            re.I,
        )
        if cm:
            parsed = parse_full_date(cm.group(1))
            if parsed:
                ev["reg_close_date"] = parsed

    # Extract distance-specific cut-off times, e.g. "21km (4Hrs), 10km (2Hrs), 5km (1.30Hrs)"
    if not ev.get("cutoffs"):
        cutoffs: dict[str, float] = {}
        # Pattern 1: "21km (4Hrs)" or "50KM: 12 hours" or "100km - 24 hrs"
        for m in re.finditer(
            r"\b(\d+(?:\.\d+)?)\s?km\b\s*[\(:–-]?\s*(\d{1,2}(?:[.:]\d{1,2})?)\s*(?:hrs?|hours?)\b",
            text,
            re.I,
        ):
            dist_val = float(m.group(1))
            if not (1 <= dist_val <= 250):
                continue
            dist_key = f"{int(dist_val)}KM" if dist_val.is_integer() else f"{dist_val}KM"
            raw_hr = m.group(2).replace(":", ".")
            try:
                hr_val = float(raw_hr)
            except ValueError:
                continue
            # Convert 1.30 (meaning 1h 30m) into 1.5
            if "." in raw_hr:
                whole, frac = raw_hr.split(".", 1)
                if len(frac) == 2 and int(frac) < 60:
                    hr_val = int(whole) + int(frac) / 60.0
            if 0.5 <= hr_val <= 100:
                cutoffs[dist_key] = round(hr_val, 2)

        if cutoffs:
            ev["cutoffs"] = dict(sorted(cutoffs.items(), key=lambda kv: float(kv[0][:-2]), reverse=True))
            ev["cutoff_max_hours"] = max(cutoffs.values())
            ev["cutoff_display"] = " · ".join(
                f"{k}: {int(v) if float(v).is_integer() else round(v, 1)}h"
                for k, v in ev["cutoffs"].items()
            )
        else:
            # Pattern 2: single mentioned cutoff like "cutoff time of 62hrs"
            single = re.search(
                r"(?:cut[\s-]?off(?:\s+time)?(?:\s+of)?)\s*:?\s*(\d{1,2}(?:[.:]\d{1,2})?)\s*(?:hrs?|hours?)\b",
                text,
                re.I,
            )
            if single:
                raw_hr = single.group(1).replace(":", ".")
                try:
                    hr_val = float(raw_hr)
                except ValueError:
                    hr_val = 0.0
                if 0.5 <= hr_val <= 100:
                    ev["cutoff_max_hours"] = round(hr_val, 2)
                    ev["cutoff_display"] = f"Max {int(hr_val) if hr_val.is_integer() else round(hr_val, 1)}h"


def enrich_events(events: list[dict[str, Any]], max_items: int = 60) -> int:
    from concurrent.futures import ThreadPoolExecutor

    targets = [
        ev
        for ev in events
        if ev.get("status") == "Open"
        and (
            "racexasia.com/event/" in ev.get("registration_url", "")
            or "howei.com/event_details/" in ev.get("registration_url", "")
        )
        and (not ev.get("distances") or not ev.get("price") or not ev.get("reg_close_date") or not ev.get("cutoff_display"))
    ][:max_items]
    if not targets:
        return 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(enrich_event_detail, targets))
    return len(targets)


def apply_overrides(events: list[dict[str, Any]]) -> int:
    overrides_path = DATA_DIR / "overrides.json"
    if not overrides_path.exists():
        return 0
    try:
        overrides = json.loads(overrides_path.read_text(encoding="utf-8"))
    except Exception:
        return 0
    applied = 0
    for rule in overrides:
        needle = str(rule.get("match_title", "")).lower().strip()
        if not needle:
            continue
        for ev in events:
            if needle in ev.get("title", "").lower():
                for k, v in rule.items():
                    if k == "match_title":
                        continue
                    ev[k] = v
                applied += 1
    return applied


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    events_path = DATA_DIR / "events.json"
    report_path = DATA_DIR / "sync_report.json"

    prev_events: list[dict[str, Any]] = []
    if events_path.exists():
        try:
            prev_events = json.loads(events_path.read_text(encoding="utf-8"))
        except Exception:
            prev_events = []

    report: dict[str, Any] = {
        "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "sources": [],
    }
    raw_events: list[dict[str, Any]] = []

    fetchers = [
        ("RaceXasia", "https://www.racexasia.com/events", fetch_racexasia),
        ("NR Global (ExperienceNR)", "https://experiencenr.com/events", fetch_experiencenr),
        ("Howei", "https://howei.com/events", fetch_howei),
        ("JomRun", "https://www.jomrun.com/events", fetch_jomrun),
        ("Info Larian Malaysia", INFOLARIAN_URL, fetch_infolarian),
        ("UTMB World", "https://malaysia.utmb.world/runners/event-schedule", curated_utmb_malaysia),
    ]

    for name, url, fn in fetchers:
        try:
            items = fn()
            raw_events.extend(items)
            report["sources"].append({"name": name, "url": url, "status": "ok", "count": len(items)})
            print(f"[OK] {name}: {len(items)} events")
        except Exception as exc:
            # Carry forward previous events for this source so transient 429s never wipe listings
            if name == "Info Larian Malaysia":
                carried = [
                    dict(e) for e in prev_events
                    if "Info Larian" in e.get("source", "")
                    or any("Info Larian" in s for s in e.get("sources", []))
                ]
            else:
                carried = [
                    dict(e) for e in prev_events
                    if e.get("source") == name or name in e.get("sources", [])
                ]
            raw_events.extend(carried)
            report["sources"].append({
                "name": name,
                "url": url,
                "status": "cached" if carried else "error",
                "error": str(exc),
                "count": len(carried),
                "note": f"Carried forward {len(carried)} cached events after transient error" if carried else str(exc),
            })
            print(f"[ERR->CACHED] {name}: {exc} (kept {len(carried)} cached events)")

    # Transparently record sites that block automated HTTP requests (HTTP 403)
    blocked_sources = [
        ("CheckPointSpot", "https://checkpointspot.asia/events", "HTTP 403 (bot protection) — add via organizer CSV/feed or manual sync"),
        ("Ticket2U", "https://www.ticket2u.com.my/event/list/?cc=sport&scc=running", "HTTP 403 (bot protection) — add via organizer CSV/feed or manual sync"),
        ("HeyJom", "https://www.heyjom.com/event/search?section=feature_event", "Client-rendered via Helocity JS app — needs API endpoint or headless browser integration"),
        ("LGRA Running", "https://www.lgrarunning.com/race-calendar", "Client-rendered SPA — needs API endpoint integration"),
    ]
    for name, url, note in blocked_sources:
        report["sources"].append({"name": name, "url": url, "status": "skipped", "note": note, "count": 0})
        print(f"[SKIP] {name}: {note}")

    deduped = deduplicate(raw_events)
    deduped.sort(key=lambda e: (e["date"] is None, e["date"] or "9999-99-99", e["title"].lower()))

    enriched_count = enrich_events(deduped)
    report["enriched_count"] = enriched_count
    print(f"[ENRICH] Checked {enriched_count} Open event detail pages (distances / fees / close dates)")

    overrides_applied = apply_overrides(deduped)
    report["overrides_applied"] = overrides_applied
    print(f"[OVERRIDES] Applied {overrides_applied} manual overrides from data/overrides.json")

    report["raw_count"] = len(raw_events)
    report["deduped_count"] = len(deduped)

    events_path.write_text(json.dumps(deduped, indent=2, ensure_ascii=False), encoding="utf-8")
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved {len(deduped)} unique events ({len(raw_events)} raw) to {events_path}")


if __name__ == "__main__":
    main()
