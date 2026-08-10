# AI Call Answering for Property Inquiries — Build Plan

Test case: Dad's property. Goal: never miss an inquiry call, capture the lead,
text them the listing page, and hand them to a human when they want one.

---

## The reframe that shapes everything

You said you expect most callers will want a live human. Take that seriously —
it changes what this thing is.

The AI is **not** replacing the conversation. It is:

1. Answering on the first ring, every time, including 9pm Sunday
2. Capturing name + callback number **before** any transfer is attempted
3. Screening the agent solicitations that FSBO listings attract
4. Giving Dad context before he says hello
5. Texting the listing page so the caller has something to look at

Measure success on **leads captured**, not calls handled without a human. A call
that transfers in 40 seconds with the name already logged is a win, not a failure.

---

## Architecture

```
Caller
  │
  ▼
Twilio number  ──────────►  Vapi assistant  ──────────►  warm transfer to Dad's cell
(BYO, not Vapi-native)      (prompt built from            (with spoken summary)
                             property.yaml)
                                  │
                                  ├──► SMS: listing page link (unique per call)
                                  │
                                  └──► webhook: end-of-call report
                                            │
                                            ▼
                                    small API + SQLite
                                            │
                        ┌───────────────────┴──────────────┐
                        ▼                                  ▼
              Streamlit dashboard                  alert SMS/email to Dad
              (this repo)
```

Two deployables, plus a static page:

| Piece | Tech | Host | Cost |
|---|---|---|---|
| Voice agent | Vapi (white-label) | managed | per-minute |
| Listing page | static HTML or Astro | Vercel | $0 |
| Lead API + dashboard | Streamlit + SQLite | Streamlit Cloud | $0 |

### Decision made in Phase 0 that is expensive to reverse

**Bring your own Twilio number. Do not buy the number inside Vapi.**

Vapi's `warm-transfer-with-summary` transfer mode only works on Twilio-based
telephony. On other providers the summary is passed as a SIP header instead of
being spoken — meaning Dad picks up to silence instead of "I've got Sarah asking
about the Maple Ridge house, she's pre-approved and wants to see it Saturday."

That spoken handoff is most of the value here. Get the telephony choice right on
day one.

---

## Phase 0 — Unblock the long poles

**Day 1, then mostly waiting.**

Only one item here consumes calendar time. Everything else is an afternoon.

- [ ] Twilio account; buy a local number in the property's area code
- [ ] **Start A2P 10DLC registration immediately** — sole proprietor brand is
      ~$4.50 and approves in minutes, but campaign approval runs 1–3 business
      days and has been stretching to 10–15 days under load
- [ ] Vapi account; import the Twilio number
- [ ] Write `properties/maple-ridge.yaml` — every fact about the property
- [ ] Confirm Dad's transfer number and the hours he'll *actually* pick up
- [ ] Decide the after-hours behavior (take message + text link)

**If 10DLC is slow, do not let it block Phase 1.** Fallback: the AI reads a short
URL aloud and Dad texts the real link manually. Swap in automated SMS the day the
campaign clears.

---

## Phase 1 — The call flow

**Week 1.** The entire product is one conversation. Order matters.

1. Greet and name the property — "Thanks for calling about the home on Maple Ridge"
2. Ask what they'd like to know
3. Answer from the property facts
4. **Capture name + callback number** — non-negotiable, and it happens *before*
   the transfer attempt, not after
5. Offer the text: "I can send you photos and the full details — is this the
   best number?"
6. Offer the human: "Want me to see if I can get Tom on the line?"
7. Warm transfer with summary
8. No answer or after hours → take the message, commit to a callback window,
   send the link

### Test before it goes anywhere near a sign

Call it twenty times yourself, as different people:

- Serious buyer with specific questions
- Someone who wants the price and nothing else
- An agent soliciting the listing
- Someone asking about a *different* property
- A bad cell connection with background noise
- Someone who interrupts mid-sentence
- Someone who refuses to give a name

That last one matters. Decide now whether the AI still transfers an anonymous
caller. (Recommendation: yes, but log it as unqualified.)

---

## Phase 2 — Listing page and the text message

**Week 1–2.**

Every single visitor will be on a phone, likely standing in front of the house.
Build mobile-first and keep it under a second to load.

- [ ] Photos, price, beds/baths/sqft/lot, year built, taxes, HOA, schools
- [ ] Map and a "get directions" link
- [ ] Showing-request form → same lead pipeline as the calls
- [ ] Direct call/text buttons for Dad
- [ ] Unique link per call (`?c=<callId>`) so clicks attribute back to a caller

**Don't build this in Streamlit.** Cold starts are slow and it will look like a
data app, not a property listing. A single static HTML file on Vercel is free and
better.

---

## Phase 3 — Lead capture and visibility

**Week 2.** This is where the repo earns its keep.

- [ ] Vapi `end-of-call-report` webhook → API endpoint
- [ ] Persist: transcript, summary, extracted name/phone/intent, transfer
      attempted, transfer connected, SMS sent, page clicked
- [ ] Instant alert to Dad on every new lead — SMS beats email here
- [ ] Streamlit dashboard: call list, transcript viewer, lead table, click log

Streamlit *is* the right tool for this part. Dashboard only — it never touches
the real-time audio path.

---

## Phase 4 — Live on the property

**Week 3–4.**

- [ ] Number goes on the yard sign, flyers, and listing
- [ ] **Listen to every recording** for the first two weeks

That last line is the actual work of this phase. The prompt only gets good by
watching it fail against real callers. Budget an hour a day for it.

Track weekly:

| Metric | Why |
|---|---|
| Calls received | Baseline |
| Spam screened | Often the biggest immediate win |
| Name + number captured | The core success metric |
| Transfers attempted vs. connected | Reveals voicemail-hole problems |
| Page clicks | Did the text land |
| Showings booked | The only number that really matters |

---

## Phase 5 — Go / no-go

**Week 5–6.** Decide with the numbers, not vibes.

Suggested bar to continue:

- Name + callback number captured on **≥80%** of non-spam calls
- Dad says, unprompted, that it saved him time
- At least one showing traceable to a call the AI handled

If it clears, move to Phase 6. If it doesn't, you've spent roughly $40 and three
weekends to learn something real.

---

## Phase 6 — Productize *(only after a yes)*

**Month 2–4.**

- [ ] Multi-property: agent signs up → adds listing → number and page provisioned
- [ ] Config UI over `property.yaml` (the file already is the product's schema)
- [ ] Stripe billing — per-listing is the natural unit, matching how agents think
- [ ] Compliance hardening (see Risks)

Per-listing pricing is worth noting now: agents already budget per listing for
photography, staging, and signage. Slotting into that mental model is easier than
selling another monthly SaaS seat.

---

## On "fairly customizable"

You said you don't know what this looks like yet. Here's the mechanism that buys
you the most room for the least work: **one config file per property, and it
drives everything.**

```yaml
# properties/maple-ridge.yaml
property:
  nickname: "the home on Maple Ridge"
  address: "1420 Maple Ridge Dr"
  price: 485000
  beds: 4
  baths: 2.5
  sqft: 2840
  lot: "0.31 acres"
  year_built: 2004
  taxes_annual: 8900
  hoa_monthly: 45
  schools: "Katy ISD — Creech Elementary"

highlights:
  - "Renovated kitchen, 2023"
  - "No back neighbors, greenbelt lot"
  - "New roof 2022"

known_questions:
  - q: "Is it in a flood zone?"
    a: "No, Zone X. Never flooded."
  - q: "Why are you selling?"
    a: "Downsizing — no rush, flexible on closing."

transfer:
  name: "Tom"
  number: "+1713..."
  hours: "Mon-Sat 8am-8pm"
  attempt: always        # always | qualified_only | never
  voicemail_fallback: take_message

after_hours:
  behavior: take_message
  promise: "He'll call you back first thing tomorrow morning."

landing_page: "https://mapleridge.example.com"
```

Change behavior by editing a file, not code. Costs nothing today, and in Phase 6
this file *is* the config screen — you'd just be putting a form in front of it.

---

## What this actually costs

At the volume of one property, cost is not your constraint.

| Item | Rate | Monthly at ~30 calls × 3 min |
|---|---|---|
| Twilio number | $1.15/mo | $1.15 |
| Twilio inbound voice | ~$0.0085/min | ~$0.77 |
| 10DLC sole proprietor | $4.50 once + ~$2/mo | $2.00 |
| Vapi (all-in) | ~$0.13–0.15/min | ~$13.50 |
| Outbound SMS | ~$0.008 each | ~$0.25 |
| Vercel + Streamlit Cloud | free tier | $0 |
| **Total** | | **~$18–22/mo** |

The spread between the cheapest and most expensive platform on the market is
about **$4/month** at this volume. Don't spend a weekend optimizing it. Pick the
one with the best transfer behavior and ship.

Cost only becomes a real decision past roughly 50,000 minutes/month, which is a
Phase 6 problem you'd be lucky to have.

---

## Risks and things that will bite

**1. 10DLC campaign approval delay** — the single most likely schedule slip.
Start it day one. Have the manual-text fallback ready.

**2. Vapi warm transfer is Twilio-only** — locked in at Phase 0. Getting this
wrong means rebuilding the telephony layer.

**3. The voicemail hole** — Dad doesn't pick up, the transfer dumps to his
voicemail, and the caller hangs up. You lose the lead silently and never know.
Mitigate: capture contact info *before* transferring (already in the flow),
detect voicemail on the transfer leg, and fall back to message-taking.

**4. Agent solicitation** — FSBO listings attract heavy cold-calling from agents
wanting the listing. This is a feature, not a bug: screening those is an
immediate, obvious win Dad will notice in week one.

**5. Recording consent varies by state** — one-party consent states are simple;
two-party states (CA, FL, PA, WA, and others) require an announcement. Add the
disclosure line regardless. It costs one sentence and removes the question.

**6. Agency and license disclosure** — if a licensed agent is involved rather
than a pure FSBO, there may be state rules about how the property is represented
by a third party. Worth ten minutes with whoever holds the license before Phase 4,
and a real item to resolve before Phase 6.

---

## Timeline

| Phase | Duration | Gate to advance |
|---|---|---|
| 0 — Unblock | Day 1 + wait | Number live, 10DLC submitted |
| 1 — Call flow | Week 1 | Survives 20 self-test calls |
| 2 — Page + SMS | Week 1–2 | Link arrives during a live call |
| 3 — Capture | Week 2 | Every call produces a lead record |
| 4 — Live | Week 3–4 | Real calls, tuned daily |
| 5 — Decide | Week 5–6 | Metrics clear the bar |
| 6 — Product | Month 2–4 | Only on a yes |

**Roughly four weeks to a working system on one property**, with about a week of
that being 10DLC waiting you can build through.
