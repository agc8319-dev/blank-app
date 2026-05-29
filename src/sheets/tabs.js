// Tab headers + read/write helpers for the three tabs.
// Column order here defines the canonical schema for each tab.

import { log } from '../logger.js';

export const RAW_HEADER = [
  'Date Paid',
  'Invoice ID',
  'Rep Name',
  'Pre-Tax Revenue',
  'Source Visit/Job ID(s)',
  'Notes/Flags',
];

export const REVIEW_HEADER = [
  'Date',
  'Invoice ID',
  'Visit ID',
  'Assigned Reps',
  'Pre-Tax (unallocated)',
  'Reason',
];

export const SUMMARY_HEADER = ['Date', 'Rep Name', 'Total Pre-Tax Revenue'];

// Ensure a tab has its header row. Appends the header only when the tab is empty
// (this is an append to an empty sheet, never an overwrite of existing data).
async function ensureHeader(sheetsClient, tab, header, dryRun) {
  const existing = await sheetsClient.getValues(`${tab}!A1:Z1`);
  if (existing.length === 0) {
    if (dryRun) {
      log.info('[DRY_RUN] would write header', { tab, header });
    } else {
      await sheetsClient.appendRows(tab, [header]);
    }
  }
}

// Idempotency source of truth: the set of Invoice IDs already in the Raw tab.
export async function readRawInvoiceIds(sheetsClient, rawTab) {
  const rows = await sheetsClient.getValues(`${rawTab}!A:F`);
  const ids = new Set();
  // skip header row if present
  for (let i = 0; i < rows.length; i++) {
    if (i === 0 && rows[i][1] === 'Invoice ID') continue;
    const id = rows[i][1];
    if (id) ids.add(String(id));
  }
  return ids;
}

// Keys already present in Needs Review, so re-runs don't pile up duplicates.
export async function readReviewKeys(sheetsClient, reviewTab) {
  const rows = await sheetsClient.getValues(`${reviewTab}!A:F`);
  const keys = new Set();
  for (let i = 0; i < rows.length; i++) {
    if (i === 0 && rows[i][1] === 'Invoice ID') continue;
    const invoiceId = rows[i][1];
    const visitId = rows[i][2] || '';
    if (invoiceId) keys.add(`${invoiceId}::${visitId}`);
  }
  return keys;
}

export async function appendRaw(sheetsClient, rawTab, rows, dryRun) {
  await ensureHeader(sheetsClient, rawTab, RAW_HEADER, dryRun);
  if (dryRun) {
    rows.forEach((r) => log.info('[DRY_RUN] would append RAW row', { tab: rawTab, row: r }));
    return rows.length;
  }
  return sheetsClient.appendRows(rawTab, rows);
}

export async function appendReview(sheetsClient, reviewTab, rows, dryRun) {
  await ensureHeader(sheetsClient, reviewTab, REVIEW_HEADER, dryRun);
  if (dryRun) {
    rows.forEach((r) => log.info('[DRY_RUN] would append REVIEW row', { tab: reviewTab, row: r }));
    return rows.length;
  }
  return sheetsClient.appendRows(reviewTab, rows);
}

// Recompute Daily Summary purely from existing Raw rows. Never edits Raw.
export async function recomputeSummary(sheetsClient, rawTab, summaryTab, dryRun) {
  const rows = await sheetsClient.getValues(`${rawTab}!A:F`);
  const totals = new Map(); // `${date}::${rep}` -> cents
  for (let i = 0; i < rows.length; i++) {
    if (i === 0 && rows[i][1] === 'Invoice ID') continue;
    const date = rows[i][0];
    const rep = rows[i][2];
    const amt = Number(rows[i][3]);
    if (!date || !rep || !Number.isFinite(amt)) continue;
    const key = `${date}::${rep}`;
    totals.set(key, (totals.get(key) || 0) + Math.round(amt * 100));
  }
  const out = [...totals.entries()]
    .map(([key, cents]) => {
      const [date, rep] = key.split('::');
      return [date, rep, (cents / 100).toFixed(2)];
    })
    .sort((a, b) => (a[0] === b[0] ? a[1].localeCompare(b[1]) : a[0].localeCompare(b[0])));

  const body = [SUMMARY_HEADER, ...out];
  if (dryRun) {
    log.info('[DRY_RUN] would recompute SUMMARY', { tab: summaryTab, rows: body.length });
    return body.length - 1;
  }
  await sheetsClient.clearAndWrite(summaryTab, body);
  return out.length;
}
