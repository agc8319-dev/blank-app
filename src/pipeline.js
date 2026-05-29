// Orchestrates one run: scan paid invoices -> attribute -> dedupe -> write.

import { fetchPaidInvoices } from './jobber/invoices.js';
import { allocateVisit, sumSharesByRep } from './attribution/attribute.js';
import { readRawInvoiceIds, readReviewKeys, appendRaw, appendReview, recomputeSummary } from './sheets/tabs.js';
import { log } from './logger.js';

export async function runPipeline({ config, jobberClient, sheetsClient, summary, window }) {
  const { rawTab, reviewTab, summaryTab } = config.google;
  const dryRun = config.run.dryRun;

  const invoices = await fetchPaidInvoices(jobberClient, config, window, summary);

  // Idempotency: anything already recorded is skipped so re-runs / overlapping
  // windows never duplicate rows or double-count revenue.
  const existingInvoiceIds = await readRawInvoiceIds(sheetsClient, rawTab);
  const existingReviewKeys = await readReviewKeys(sheetsClient, reviewTab);

  const rawRows = [];
  const reviewRows = [];
  const seenReviewKeys = new Set();

  const addReview = (invoiceId, visitId, reps, preTax, reason) => {
    const key = `${invoiceId}::${visitId}`;
    if (existingReviewKeys.has(key) || seenReviewKeys.has(key)) return;
    seenReviewKeys.add(key);
    summary.data.visitsToNeedsReview += 1;
    summary.addReason(reason);
    reviewRows.push([
      window.targetYmd,
      invoiceId,
      visitId,
      reps.join(', '),
      Number.isFinite(preTax) ? preTax.toFixed(2) : '',
      reason,
    ]);
  };

  for (const inv of invoices) {
    if (existingInvoiceIds.has(String(inv.id))) {
      summary.data.duplicatesSkipped += 1;
      continue;
    }

    // Record every unmapped technician we encounter (regardless of outcome).
    for (const v of inv.visits) {
      for (const r of v.reps) if (!r.matched && r.rawName) summary.addUnmapped(r.rawName);
    }

    // Invoice could not be mapped to per-visit revenue -> review, unallocated.
    if (!inv.visitMappingOk) {
      const reason = inv.visits.length === 0 ? 'no_visits_on_invoice' : 'multi_visit_invoice_unmapped';
      const visitIds = inv.visits.map((v) => v.id).join(',') || '(none)';
      const reps = [...new Set(inv.visits.flatMap((v) => v.reps.map((r) => r.name)))];
      addReview(inv.id, visitIds, reps, inv.preTax, reason);
      continue;
    }

    // mappingOk implies a single visit carrying the invoice subtotal.
    const visitResults = inv.visits.map((v) => ({ ...allocateVisit(v, config), visitId: v.id, reps: v.reps }));

    const allocated = visitResults.filter((r) => r.allocated);
    const unallocated = visitResults.filter((r) => !r.allocated);

    for (const vr of unallocated) {
      const visit = inv.visits.find((v) => v.id === vr.visitId);
      addReview(inv.id, vr.visitId, vr.reps.map((r) => r.name), visit?.preTax ?? inv.preTax, vr.reason);
    }

    if (allocated.length) {
      const perRep = sumSharesByRep(allocated);
      for (const share of perRep) {
        rawRows.push([
          inv.paidDate || window.targetYmd,
          inv.id,
          share.name,
          share.amount.toFixed(2),
          share.visitIds.join(','),
          share.note,
        ]);
      }
    }
  }

  // Write (or, in DRY_RUN, log what would be written).
  const written = await appendRaw(sheetsClient, rawTab, rawRows, dryRun);
  await appendReview(sheetsClient, reviewTab, reviewRows, dryRun);
  summary.data.rowsWritten = written;

  // Recompute the derived summary from Raw (skip if nothing changed in dry-run
  // would be misleading; we still show what it would compute).
  if (summaryTab) {
    try {
      await recomputeSummary(sheetsClient, rawTab, summaryTab, dryRun);
    } catch (err) {
      log.warn('Daily Summary recompute failed (non-fatal)', { error: err.message });
    }
  }

  return { rawRows, reviewRows };
}
