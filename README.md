# 9001 C E King Pkwy — 5 Acres Commercial, Houston TX 77044

For-sale-by-owner marketing kit for a 5.0-acre (217,800 SF) commercial parcel. List price $1,500,000.

- **`index.html`** — the lead-capture landing page (self-contained, no build step)
- **`PLAYBOOK.md`** — the full 30-day sale plan: platform costs, launch sequence, listing copy, Google/Meta ad campaigns, lead automation, and legal notes

## Put the landing page live (free, ~10 minutes)

1. Merge this branch to `main`.
2. On GitHub: **Settings → Pages → Source: Deploy from a branch → `main` / root → Save.**
   The page goes live at `https://<username>.github.io/blank-app/` within a couple of minutes.
3. (Recommended) Buy a domain (~$12/yr, e.g. `cekingland.com`) and add it under **Settings → Pages → Custom domain** — a clean URL performs better in ads and on the yard sign.

## Before sharing the link — placeholders to replace in `index.html`

The checklist also sits in a comment at the top of the file:

1. **Formspree ID** — free account at [formspree.io](https://formspree.io) → New Form → copy the ID into the form `action`. Until then, the form falls back to opening the visitor's email app (no lead is lost, but Formspree is what makes it hands-off).
2. **Phone number** — `(XXX) XXX-XXXX` and `+1XXXXXXXXXX` (2 spots each). Use the number from your AI receptionist (Rosie ~$49/mo or Goodcall ~$45/mo — PLAYBOOK §7) so every call and text is answered 24/7 and emailed to you as a qualified lead.
3. **Photos** — drop drone shots into a `photos/` folder and swap the six gallery placeholder tiles for `<img>` tags.
4. **Road frontage + flood zone** — currently say "per survey / info pack" (safe to publish as-is). Replace with real figures once you check the survey and [FEMA's flood map](https://msc.fema.gov/portal/search).

## Everything else

Open **`PLAYBOOK.md`** — it starts with this week's checklist and the launch order (Crexi → flat-fee MLS → LoopNet → Land.com → ads).

---

*This repo began as a Streamlit blank-app template; `streamlit_app.py` is unused and can be deleted.*
