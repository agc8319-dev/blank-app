# ⚡ Whatnot Snap-Value

Instant buy/pass decisions for graded cards on Whatnot live auctions.

Screenshot the stream → drop it into the app → it reads the slab label (grader,
grade, cert #, year/set/player), pulls market comps, and flashes your **max bid
(70% of market value by default)** in a big green banner. If the card isn't a
graded slab, you get a loud red **RAW CARD — PASS** alarm instead.

Covers NFL, NBA, baseball, and Pokémon (and anything else with an eBay market).

## How it works

1. **Identify** — a Claude vision call reads the slab label from your
   screenshot: grader (PSA/BGS/SGC/CGC/TAG), grade, cert number, year, set,
   player/character, card number, parallel, rookie flag.
2. **Price** — market value comes from, in order of preference:
   - **PriceCharting API** (optional paid key): real eBay *sold* prices,
     broken down by grade, for sports cards and Pokémon.
   - **eBay Browse API** (free dev key): live fixed-price listings; the app
     trims outliers and takes the median of the cheapest half as a
     sold-price proxy.
   - **Fallback links**: one-tap eBay sold-listings and 130point searches for
     a human double-check.
3. **Decide** — big banner: `MAX BID $X` (your % × market), plus per-grade
   values, live comps, and a cert-verification link.

## Setup

```
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Copy `.streamlit/secrets.example.toml` to `.streamlit/secrets.toml` and fill in:

| Key | Needed for | Where to get it |
|---|---|---|
| `ANTHROPIC_API_KEY` | Screenshot reading (required) | console.anthropic.com |
| `EBAY_CLIENT_ID` / `EBAY_CLIENT_SECRET` | Live eBay comps (free) | developer.ebay.com → production keyset |
| `PRICECHARTING_KEY` | True sold prices by grade (optional, paid) | pricecharting.com/api-documentation |

Keys can also be pasted into the sidebar at runtime. Deploy free on
Streamlit Community Cloud and add the same keys under app **Secrets**.

## The in-auction workflow (phone)

1. Watch the stream, card comes up.
2. Screenshot (side button + volume up).
3. Switch to the app tab (keep it open in Safari), tap the uploader, pick the
   screenshot from Recents, hit **Value it**.
4. Green banner = your max bid. Red banner = raw card, pass.

Faster variant: run the app on a laptop/tablet next to you while you watch on
the phone, or watch on desktop whatnot.com and keep the app in a split window.

## Honest limitations

- eBay **sold**-comp data via API requires eBay's restricted Marketplace
  Insights program; until then PriceCharting is the best legal sold-price
  source, with active-listing medians as the fallback.
- A true "overlay on top of the Whatnot app" isn't possible on iOS — apps
  can't draw over other apps. The screenshot flow above is the practical
  equivalent; on desktop, a browser extension over whatnot.com is the phase-2
  path to a real overlay.
- Vision identification is very reliable on clear slab labels but always shows
  its confidence — double-check comps on expensive cards.
