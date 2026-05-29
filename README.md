# Jobber → Google Sheets per-rep revenue pipeline

A nightly job that finds Jobber invoices marked **paid** that day, attributes each
invoice's **pre-tax** revenue to the cleaner(s) who did the work (weighted by
on-site time when a job is split, with a training override), and **appends**
per-rep rows to a Google Sheet. It replaces a manual 6pm data-entry step for a
pay-for-performance system.

Read-only against Jobber. Append-only against the Google Sheet.

---

## Contents

- [How it works](#how-it-works)
- [Project layout](#project-layout)
- [Step 0: schema verification summary](#step-0-schema-verification-summary)
- [Environment variables](#environment-variables)
- [Setup — Jobber OAuth app](#setup--jobber-oauth-app)
- [Setup — Google service account + Sheet sharing](#setup--google-service-account--sheet-sharing)
- [Run it: dry-run first, then schedule](#run-it-dry-run-first-then-schedule)
- [Attribution rules](#attribution-rules)
- [Safety guardrails](#safety-guardrails)
- [Real-time webhook alternative](#real-time-webhook-alternative)

---

## How it works

1. Compute the target window — yesterday's calendar day in `TIMEZONE` (overridable).
2. Query Jobber (read-only) for invoices updated in that window and keep the **paid** ones.
3. For each invoice, resolve its underlying **visit(s)**, the **assigned reps**, and each rep's
   **visit-linked timesheet** on-site minutes.
4. Attribute pre-tax revenue per visit (training override → single-rep → time-weighted split),
   round to the cent so per-rep shares reconcile exactly, then sum per rep across the invoice.
5. **Idempotency:** skip any invoice already present in the Raw tab.
6. Append per-rep rows to **Raw Revenue**, route problem visits to **Needs Review**, and
   recompute the derived **Daily Summary** from the Raw rows.

A structured run summary is logged at the end: invoices scanned, rows written,
duplicates skipped, visits routed to review, and any unmapped technicians.

## Project layout

```
src/
  index.js              entry point (nightly run) + webhook docs
  config.js             load + validate env vars (nothing hardcoded)
  dateWindow.js         tz-aware "paid that day" window math
  logger.js             structured logging + run summary
  jobber/
    client.js           read-only GraphQL client: OAuth refresh, 429/throttle backoff
    tokenStore.js       persists rotated refresh tokens between runs
    queries.js          centralized GraphQL documents (assumptions flagged)
    invoices.js         fetch paid invoices -> clean internal model
  attribution/
    normalizeRep.js     map raw names -> payroll roster (variants handled)
    attribute.js        per-visit attribution + exact-cent rounding (pure)
  sheets/
    client.js           service-account auth; append-only + summary recompute
    tabs.js             tab headers, idempotency reads, row writers
  pipeline.js           orchestration: scan -> attribute -> dedupe -> write
scripts/
  verifySchema.js       Step 0: introspect the LIVE Jobber schema
test/                   unit tests for the pay-critical pure logic
```

## Step 0: schema verification summary

Field/path names were verified against Jobber's public developer documentation
and GraphQL schema notes. **Before go-live, run `node scripts/verifySchema.js`**
(it introspects *your* account's API version) and reconcile anything it flags.

**Confirmed**

| Area | Result |
|---|---|
| GraphQL endpoint | `https://api.getjobber.com/api/graphql`, with `X-JOBBER-GRAPHQL-VERSION` header |
| OAuth refresh | `POST https://api.getjobber.com/api/oauth/token`, `grant_type=refresh_token`; access token ~60 min; **refresh tokens may rotate** |
| Rate limits | DDoS limiter → HTTP **429**; query-cost leaky bucket → **`Throttled`** error with `extensions.throttleStatus { maximumAvailable, currentlyAvailable, restoreRate }` |
| Invoice status | `Invoice.invoiceStatus : InvoiceStatusTypeEnum!` |
| Pre-tax amount | `Invoice.amounts : InvoiceAmounts`; **subtotal** is the pre-tax figure (the field is `subtotal`, not literally `preTaxAmount`) |
| Timesheets | `Visit.timeSheetEntries : TimeSheetEntryConnection`; `TimeSheetEntry.finalDuration` (Seconds, `0` while ticking), `.ticking`, `.approved`, `.user`, `.visit` — visit-linked entries isolate on-site time |

**Could not fully verify from public docs — flagged in code and re-checked by `verifySchema.js`**

| Area | Status / handling |
|---|---|
| Exact `InvoiceStatusTypeEnum` value for "paid" | Assumed `paid` (also accepts `PAID`). Set in `src/jobber/invoices.js → PAID_STATUSES`. The verifier prints the real enum values. |
| `Invoice → jobs → visits` traversal | **Assumed** path. Isolated in `queries.js`. If your schema links invoices to visits differently, adjust the query + the transform in `invoices.js`. Invoices that can't be mapped to per-visit revenue are routed to Needs Review (never guessed). |
| `Visit.assignedUsers` | Assumed. Adjust accessor in `invoices.js` if named differently. |
| Trainer/Trainee **tag** object | Assumed readable as labeled tags, **per-user** (`assignedUsers.nodes[].tags`) so we know *which* rep is the trainer, with `visit.tags` as a fallback signal. If your account tags a different object, update `buildReps()` in `invoices.js`. When trainer/trainee tags appear but the trainer can't be identified per-rep, the visit goes to Needs Review rather than guessing who gets 100%. |
| Multi-visit per-visit revenue split | No reliable line-item→visit mapping assumed; multi-visit invoices are routed to Needs Review with pre-tax recorded unallocated. |
| Paid date field | No dedicated paid-at field assumed; "Date Paid" is derived from the invoice `updatedAt` (the day it transitioned within our window), formatted in `TIMEZONE`. |

## Environment variables

| Variable | Description |
|---|---|
| `JOBBER_CLIENT_ID` | Jobber app OAuth client id |
| `JOBBER_CLIENT_SECRET` | Jobber app OAuth client secret |
| `JOBBER_ACCESS_TOKEN` | Optional starting access token; refreshed automatically if missing/expired |
| `JOBBER_REFRESH_TOKEN` | **Required** refresh token from the OAuth code exchange |
| `JOBBER_API_VERSION` | Schema version date for the `X-JOBBER-GRAPHQL-VERSION` header |
| `TOKEN_STORE_PATH` | File where rotated tokens are persisted between runs (default `./.jobber-tokens.json`) |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Service-account key as raw JSON (use this **or** the path below) |
| `GOOGLE_APPLICATION_CREDENTIALS` | Path to the service-account key file |
| `SPREADSHEET_ID` | Target Google Spreadsheet id |
| `RAW_TAB` | Raw Revenue tab name (default `Raw Revenue`) |
| `SUMMARY_TAB` | Daily Summary tab name (default `Daily Summary`) |
| `REVIEW_TAB` | Needs Review tab name (default `Needs Review`) |
| `TRAINING_DETECTION_MODE` | `jobber_tag` |
| `TRAINER_TAG` | Trainer tag label (default `Trainer`) |
| `TRAINEE_TAG` | Trainee tag label (default `Trainee`) |
| `MISSING_TIME_BEHAVIOR` | `needs_review` (default) or `even_split` |
| `DRY_RUN` | `true` (default) reads + computes + logs but writes nothing; `false` writes |
| `TIMEZONE` | IANA tz defining the nightly day boundary (default `UTC`) |
| `TARGET_DATE` | Optional explicit `YYYY-MM-DD`; defaults to yesterday in `TIMEZONE` |
| `RUN_WINDOW_DAYS` | Widen the scan window to catch late status flips (default `1`) |
| `LOG_LEVEL` | `error` / `warn` / `info` / `debug` |

Copy `.env.example` → `.env` and fill it in. **Never commit `.env`, the service-account
key, or the token file** (already in `.gitignore`).

## Setup — Jobber OAuth app

1. In the **Jobber Developer Center → Manage Apps**, create an app. Request **read** scopes
   for clients/jobs/invoices/visits/timesheets. (This pipeline never writes to Jobber.)
2. Set a redirect URI and note the **client id** and **client secret**.
3. Do the one-time OAuth code exchange to obtain an **access token** and **refresh token**
   (`grant_type=authorization_code` against `https://api.getjobber.com/api/oauth/token`).
4. Put the **refresh token**, client id/secret into `.env`. The job refreshes the access
   token automatically and persists rotated tokens to `TOKEN_STORE_PATH`.
5. Pick an API version you tested in GraphiQL and set `JOBBER_API_VERSION`.
6. Run `node scripts/verifySchema.js` and reconcile anything flagged.

## Setup — Google service account + Sheet sharing

1. In Google Cloud Console, enable the **Google Sheets API**.
2. Create a **service account** and download its **JSON key**.
3. Provide the key via `GOOGLE_SERVICE_ACCOUNT_JSON` (raw JSON) or
   `GOOGLE_APPLICATION_CREDENTIALS` (file path).
4. Open the target Spreadsheet → **Share** → add the service account's
   `client_email` (ends in `…iam.gserviceaccount.com`) as **Editor**.
   Without this share, every call returns 403.
5. Create three tabs (names must match the env vars):
   - **Raw Revenue** — `Date Paid · Invoice ID · Rep Name · Pre-Tax Revenue · Source Visit/Job ID(s) · Notes/Flags`
   - **Needs Review** — `Date · Invoice ID · Visit ID · Assigned Reps · Pre-Tax (unallocated) · Reason`
   - **Daily Summary** — `Date · Rep Name · Total Pre-Tax Revenue`
   The job writes headers automatically if a tab is empty.

## Run it: dry-run first, then schedule

```bash
npm install

# 1) Verify the live schema
node scripts/verifySchema.js

# 2) DRY RUN — reads + full attribution, logs every row it WOULD write, writes nothing
DRY_RUN=true npm start          # (DRY_RUN defaults to true anyway)
#   inspect the logged RAW / REVIEW / SUMMARY rows and the RUN SUMMARY

# 3) Backfill / spot-check a specific day
DRY_RUN=true TARGET_DATE=2026-05-28 npm start

# 4) Go live
DRY_RUN=false npm start

# unit tests for the pay math
npm test
```

Schedule the nightly run (example cron, 2:30am local):

```cron
30 2 * * *  cd /app && DRY_RUN=false node src/index.js >> /var/log/jobber-revenue.log 2>&1
```

Equivalent on any scheduler (GitHub Actions `schedule`, cloud Scheduler → Cloud Run/Lambda,
etc.): set the env vars as secrets, run `node src/index.js` once per night. Ensure
`TOKEN_STORE_PATH` points at durable storage so rotated refresh tokens survive between runs
(or re-seed `JOBBER_REFRESH_TOKEN` from your secret store after each rotation).

## Attribution rules

Per visit, then summed per rep across the invoice:

- **Training override** (tags): if one assigned member is **Trainer** and another is **Trainee**,
  credit **100%** to the trainer and **$0** to the trainee(s) — trainees are still written at
  `$0` with a *"training visit, no revenue credit"* note. A trainer working alone or with
  non-trainees uses the normal logic.
- **Single rep:** 100% to that rep.
- **Two or more reps (real split):** allocate in proportion to on-site minutes:
  `rep_share = visit_pre_tax × (rep_minutes / total_minutes)`.
- **Rounding:** each share is rounded to the cent and the leftover remainder is assigned to the
  rep with the largest share, so shares reconcile exactly to the visit pre-tax amount.

## Safety guardrails

- **Read-only Jobber:** the client refuses to send any document containing a `mutation`.
- **Append-only Sheets:** Raw and Needs Review rows are only ever appended (`INSERT_ROWS`).
  Existing raw rows are never edited or deleted. Daily Summary is the only tab rewritten,
  and only as a pure recomputation from Raw rows.
- **Idempotency:** invoices already present in Raw are skipped; Needs Review rows are
  de-duplicated by invoice+visit — re-runs and overlapping windows never double-count.
- **No hardcoded secrets:** all credentials, IDs, and tab names come from `process.env`.
- **Data-quality routing → Needs Review** (revenue recorded, *unallocated*, with a reason)
  on a split visit when: a rep has no/zero visit-linked time, entries are unapproved or still
  ticking, time can't be retrieved, an unmapped name is paired with the roster, or a multi-visit
  invoice can't be mapped to per-visit revenue. Never silently zeros a rep or even-splits;
  `MISSING_TIME_BEHAVIOR=even_split` opts into even splitting *only* for the missing-time case.
- **Token rotation:** rotated refresh tokens are persisted so the unattended job keeps working.
- **Rate limits:** exponential backoff on 429, and on GraphQL `Throttled` it waits for the
  leaky bucket to refill using `restoreRate`; pages results to keep query cost low.

## Real-time webhook alternative

The nightly cron is primary. To go real-time later, drive the same attribution path from a
Jobber `INVOICE_UPDATE` webhook filtered to paid status. The full recipe — HMAC-SHA256
signature validation against the raw body, immediate 200 ACK, then re-fetch the invoice by id
and reuse the pipeline — is documented in the header comment of `src/index.js`. Idempotency
makes webhook + nightly runs safe to overlap.
