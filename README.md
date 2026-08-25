# 🏈 Slab Scanner

Scan a PSA slab barcode, pull the verified card details from PSA's public API,
and get a ready-to-paste search string (plus a deep link) for Card Ladder.

Built for live-selling intake: scan, glance, paste, next slab.

## Setup

```
$ ./run.sh
```

That creates a virtualenv, installs everything, and launches the app. Paste
your PSA token into the sidebar when it opens — done.

Get a token at [psacard.com/publicapi](https://www.psacard.com/publicapi).
Tokens don't expire. To avoid re-pasting it each session, put it in
`.streamlit/secrets.toml` (gitignored, created for you on first run) or set the
`PSA_API_TOKEN` environment variable.

## Using it

### Bulk — the fast path

Scan a whole stack into the **Bulk** tab, one cert per line. A scanner sends
Enter after each read, so you just keep scanning until the box is full, then
hit **Look up all** once.

Before it runs, it tells you how many certs it found, how many are already
cached (free), and how many PSA calls the batch will actually cost — so a
50-slab stack never surprises you against a 100-call daily limit. Duplicates
and junk lines are dropped automatically.

You get back a table with every card, its query, and a clickable Card Ladder
link, plus a CSV.

### Single scan

The **Scan** tab is for working one slab at a time. It submits on Enter and
clears itself, so you can scan continuously without the mouse. It accepts a
bare cert number or a pasted `psacard.com/cert/...` URL.

Each lookup shows four query phrasings, broad to narrow, each with a copy
button and an **Open ↗** link. Start with the standard phrasing; fall back to
the broader ones if Card Ladder doesn't match.

## Comps that don't drift

eBay silently broadens a search that returns too few exact matches — the
**"Results matching fewer words"** banner. That is how a search for a Field
Pass /49 ends up showing an Old Glory /25 at a similar price, and two sales at
the same number read as agreement when they are one data point and a
coincidence.

The **Comps** section over-constrains the search instead: key phrases quoted,
the serial number forced in as a required token, and every sibling parallel
from the same product family explicitly excluded. Exclusions go inline in the
keyword string as `-term`, since eBay's `_ex_kw` parameter is widely reported
as unreliable. The link opens sold and completed listings only.

It also flags the card types where a single comp is least trustworthy — low
serial runs, patches, autos — so a thin result doesn't get mistaken for a
price.

The expander lists exactly which parallels were excluded, so you can see what
the search ruled out.

## The PSA quota

The free tier allows roughly **100 calls per day** and returns no rate-limit
headers, so the app tracks usage itself (shown in the sidebar).

Cert records never change once graded, so every lookup is cached permanently in
`data/scans.db`. Re-scanning a slab you've already seen costs nothing. The
sidebar shows the cache size and can clear it.

Note: PSA's public API returns `TotalPopulation` and `PopulationHigher` as
`null`, so pop counts aren't available here — check the pop report in Card
Ladder instead.

## Card Ladder links

Card Ladder has no public API, and their site was unreachable from the
environment this was built in, so the search URL could not be verified at build
time. The app works it out on your machine instead — two ways, both one-time
and both saved to disk:

- **Paste any Card Ladder search URL** into the sidebar. Search for anything,
  copy the address bar, paste. The app finds whichever part holds the search
  term and turns it into a template. Handles query strings (`?q=`, `?search=`,
  any key), extra parameters, and path-based URLs.
- **Auto-detect** probes a list of likely patterns and ranks them by what
  actually responds, favouring a 2xx whose redirect keeps the search term.

The **query template** is editable in the sidebar too — default
`{year} {brand} {variety} {subject} #{card_number}`, with `{year} {brand}
{variety} {subject} {card_number} {grade} {category} {attributes}
{cert_number}` available.

Both persist in `data/scans.db`, so you set this once. The copy-paste string
works regardless; only the deep link depends on the URL template.

## Layout

| File | Purpose |
|---|---|
| `streamlit_app.py` | UI: scan form, result panel, history |
| `psa_api.py` | PSA Public API client, response parsing, error mapping |
| `card_ladder.py` | Query and deep-link builders |
| `store.py` | SQLite cert cache, scan history, quota tracking, settings |
| `detect.py` | Works out Card Ladder's search URL on your machine |
| `comps.py` | Over-constrained eBay sold + 130point comp searches |
| `run.sh` | One-command setup and launch |

## Scan history

Every lookup is logged and exportable as CSV — cert, card, grade, and the query
used. That CSV is the bridge into Card Ladder's bulk import, and the seed for
the inventory and pricing work that comes next.
