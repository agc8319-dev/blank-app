# 🏈 Slab Scanner

Scan a PSA slab barcode, pull the verified card details from PSA's public API,
and get a ready-to-paste search string (plus a deep link) for Card Ladder.

Built for live-selling intake: scan, glance, paste, next slab.

## Setup

1. Install the requirements

   ```
   $ pip install -r requirements.txt
   ```

2. Get a PSA API token

   Generate one at [psacard.com/publicapi](https://www.psacard.com/publicapi).
   Tokens don't expire, but you can regenerate at any time.

3. Add the token

   ```
   $ cp .streamlit/secrets.toml.example .streamlit/secrets.toml
   ```

   Paste your token into that file. It's gitignored. Alternatively set the
   `PSA_API_TOKEN` environment variable, or paste the token into the sidebar
   for a single session (it is never written to disk).

4. Run the app

   ```
   $ streamlit run streamlit_app.py
   ```

## Using it

A USB barcode scanner behaves like a keyboard: it types the cert number and
presses Enter. The scan box submits on Enter and clears itself, so you can work
through a stack of slabs without touching the mouse.

The input also accepts a pasted `psacard.com/cert/...` URL or a bare cert
number.

Each successful lookup shows the card details and four query phrasings, broad
to narrow. Each has a copy button and an **Open ↗** link. Start with the
standard phrasing; fall back to the broader ones if Card Ladder doesn't match.

## The PSA quota

The free tier allows roughly **100 calls per day** and returns no rate-limit
headers, so the app tracks usage itself (shown in the sidebar).

Cert records never change once graded, so every lookup is cached permanently in
`data/scans.db`. Re-scanning a slab you've already seen costs nothing. The
sidebar shows the cache size and can clear it.

Note: PSA's public API returns `TotalPopulation` and `PopulationHigher` as
`null`, so pop counts aren't available here — check the pop report in Card
Ladder instead.

## Card Ladder templates

Card Ladder has no public API, and their site and help centre were unreachable
from the environment this was built in, so the query grammar and search URL
could not be verified. Both are **editable templates** in the sidebar rather
than hard-coded values:

- **Query template** — default `{year} {brand} {variety} {subject} #{card_number}`.
  Available placeholders: `{year} {brand} {variety} {subject} {card_number}
  {grade} {category} {attributes} {cert_number}`.
- **Search URL template** — default `https://www.cardladder.com/search?q={query}`.
  If Card Ladder's real search URL differs, correct it here once.

The copy-paste string works regardless; only the deep link depends on the URL
template being right.

## Layout

| File | Purpose |
|---|---|
| `streamlit_app.py` | UI: scan form, result panel, history |
| `psa_api.py` | PSA Public API client, response parsing, error mapping |
| `card_ladder.py` | Query and deep-link builders |
| `store.py` | SQLite cert cache, scan history, quota tracking |

## Scan history

Every lookup is logged and exportable as CSV — cert, card, grade, and the query
used. That CSV is the bridge into Card Ladder's bulk import, and the seed for
the inventory and pricing work that comes next.
