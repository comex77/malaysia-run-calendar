# Malaysia Running & Trail Calendar

A public, zero-backend running and trail event calendar for Malaysia that aggregates upcoming races directly from local registration platforms.

## Features
- **Explore view** — Flagship 2027 highlights, race-bib date cards, live countdowns, month jump bar, and search/state/type/platform filters.
- **Famous tab** — Curated marquee events (*KLSCM*, *SCORE Marathon*, *BOOM+Run*, *Garmin Run Malaysia*, *Penang Bridge International Marathon*, *Malaysia Ultra-Trail by UTMB*, *Cameron Ultra (CULTRA)*, *Ultimate Trails of Penang*, *Borneo International Marathon*, *Kuching Marathon*, *Twincity Marathon*, *Taman Negara Ultra*).
- **Categories tab** — Auto-separated by distance & format (*Full Marathon 42KM*, *Half Marathon 21KM*, *Trail & Ultra*, *10KM*, *5KM / Fun Run*, *Virtual*, *Multi-sport & Ride*).
- **Month Grid** — Interactive monthly calendar with today indicator and per-day race agenda.
- **Saved Races & Export** — Bookmark races locally (`localStorage`), export **CSV** / **JSON**, or add any event to **Google Calendar** / `.ics`.
- **Auto-Sync** — GitHub Actions runs [`fetch_events.py`](fetch_events.py) and [`build_site.py`](build_site.py) daily at midnight MYT.

## Data Sources
- **Live HTTP sync:** RaceXasia, Howei, JomRun, NR Global (ExperienceNR), UTMB World, and Info Larian Malaysia.
- **Skipped (HTTP 403 / SPA):** CheckPointSpot, Ticket2U, HeyJom, LGRA Running (note: many CheckPointSpot, Ticket2U, and HeyJom links are still surfaced via Info Larian Malaysia).

## Local Usage
```bash
python3 fetch_events.py
python3 build_site.py
```
Then open `index.html` in your browser.

## Deploy to Cloudflare Pages
1. Go to **Cloudflare Dashboard → Workers & Pages → Create → Pages → Connect to Git**.
2. Select **`comex77/malaysia-run-calendar`**.
3. Use:
   - **Framework preset:** `None`
   - **Build command:** *(leave empty)*
   - **Build output directory:** `.`
4. Click **Save and Deploy**. Every daily GitHub Actions commit will auto-redeploy!
