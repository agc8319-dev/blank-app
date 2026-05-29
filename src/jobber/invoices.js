// Fetches paid invoices in the run window and transforms the raw Jobber payload
// into the clean internal model the attribution engine consumes.
//
// Read-only: only the PAID_INVOICES_QUERY (a query) is issued here.

import { PAID_INVOICES_QUERY } from './queries.js';
import { normalizeRep } from '../attribution/normalizeRep.js';
import { ymdInTz } from '../dateWindow.js';
import { log } from '../logger.js';

// Invoice statuses that count as "paid". Jobber's enum is InvoiceStatusTypeEnum;
// confirm the exact value(s) in GraphiQL (commonly "paid"). Kept as a constant,
// not a literal sprinkled through the code, so it is trivial to adjust.
export const PAID_STATUSES = new Set(['paid', 'PAID']);

const PAGE_SIZE = 20;

// Safely pull labeled tag strings from a { nodes: [{ label }] } shape.
function tagLabels(tagsConn) {
  const nodes = tagsConn?.nodes || [];
  return nodes.map((n) => (n?.label ?? '').toString().trim().toLowerCase()).filter(Boolean);
}

// Build the per-rep model for one visit, merging assigned users with their
// visit-linked timesheet entries.
function buildReps(visitNode, { trainerTag, traineeTag }) {
  const trainer = trainerTag.toLowerCase();
  const trainee = traineeTag.toLowerCase();

  const users = visitNode.assignedUsers?.nodes || [];
  const entries = visitNode.timeSheetEntries?.nodes || [];

  // Aggregate visit-linked time per user id (these are on-site by construction;
  // general timers like travel/breaks are not linked to a visit).
  const timeByUser = new Map();
  for (const e of entries) {
    const uid = e?.user?.id;
    if (!uid) continue;
    const cur = timeByUser.get(uid) || { seconds: 0, hasTicking: false, hasUnapproved: false };
    if (e.ticking) cur.hasTicking = true;
    else cur.seconds += Number(e.finalDuration || 0); // finalDuration is 0 while ticking anyway
    if (e.approved === false) cur.hasUnapproved = true;
    timeByUser.set(uid, cur);
  }

  let anyVisitLevelTrainer = false;
  let anyVisitLevelTrainee = false;
  const visitTags = tagLabels(visitNode.tags);
  if (visitTags.includes(trainer)) anyVisitLevelTrainer = true;
  if (visitTags.includes(trainee)) anyVisitLevelTrainee = true;

  let anyUserTrainer = false;
  let anyUserTrainee = false;

  const reps = users.map((u) => {
    const raw = u?.name?.full || '';
    const { name, matched } = normalizeRep(raw);
    const utags = tagLabels(u.tags);
    const isTrainer = utags.includes(trainer);
    const isTrainee = utags.includes(trainee);
    if (isTrainer) anyUserTrainer = true;
    if (isTrainee) anyUserTrainee = true;
    const t = timeByUser.get(u.id) || { seconds: 0, hasTicking: false, hasUnapproved: false };
    return {
      rawName: raw,
      name,
      matched,
      isTrainer,
      isTrainee,
      onsiteMinutes: t.seconds / 60,
      hasTicking: t.hasTicking,
      hasUnapproved: t.hasUnapproved,
      missingTime: t.seconds <= 0 && !t.hasTicking,
      timeRetrievalFailed: false,
    };
  });

  // Visit-level training tags present but we couldn't attribute them per-user.
  const ambiguousTraining =
    anyVisitLevelTrainer && anyVisitLevelTrainee && !(anyUserTrainer && anyUserTrainee);

  return { reps, ambiguousTraining };
}

// Map a raw invoice node to the internal model.
function transformInvoice(node, timezone) {
  const preTax = Number(node?.amounts?.subtotal ?? NaN);
  const paidDate = node?.updatedAt ? ymdInTz(new Date(node.updatedAt), timezone) : '';

  const visits = [];
  const jobs = node.jobs?.nodes || [];
  for (const job of jobs) {
    for (const v of job.visits?.nodes || []) {
      const { reps, ambiguousTraining } = buildReps(v, {
        trainerTag: globalTags.trainerTag,
        traineeTag: globalTags.traineeTag,
      });
      visits.push({ id: v.id, jobId: job.id, title: v.title || '', reps, ambiguousTraining, preTax: null });
    }
  }

  // Per-visit pre-tax revenue:
  //  - exactly one visit  -> the whole invoice subtotal belongs to it
  //  - multiple visits    -> no reliable per-visit split available here, so the
  //    invoice is flagged for review (we do NOT guess an allocation)
  let mappingOk = true;
  if (visits.length === 1) {
    visits[0].preTax = preTax;
  } else {
    mappingOk = false;
  }

  return {
    id: node.id,
    invoiceNumber: node.invoiceNumber,
    status: node.invoiceStatus,
    paidDate,
    preTax,
    visits,
    visitMappingOk: mappingOk,
    raw: node,
  };
}

// Module-scoped tag config, set by fetchPaidInvoices (keeps transform pure-ish
// without threading config through every helper).
let globalTags = { trainerTag: 'Trainer', traineeTag: 'Trainee' };

// Fetch + filter paid invoices whose paid/update timestamp falls in the window.
// Pages newest-first and early-stops once we move past the window start.
export async function fetchPaidInvoices(client, config, window, summary) {
  globalTags = { trainerTag: config.attribution.trainerTag, traineeTag: config.attribution.traineeTag };
  const startMs = new Date(window.startISO).getTime();
  const endMs = new Date(window.endISO).getTime();

  const results = [];
  let after = null;
  let pages = 0;

  for (;;) {
    const data = await client.request(PAID_INVOICES_QUERY, { first: PAGE_SIZE, after });
    const conn = data?.invoices;
    if (!conn) break;
    pages += 1;

    let pagedPastWindow = false;
    for (const node of conn.nodes || []) {
      summary.data.invoicesScanned += 1;
      const updatedMs = node.updatedAt ? new Date(node.updatedAt).getTime() : NaN;

      // Sorted UPDATED_AT desc: once we see something older than the window we
      // can stop — nothing after will be newer.
      if (Number.isFinite(updatedMs) && updatedMs < startMs) {
        pagedPastWindow = true;
        continue;
      }
      if (Number.isFinite(updatedMs) && updatedMs >= endMs) continue; // newer than window
      if (!PAID_STATUSES.has(node.invoiceStatus)) continue;

      summary.data.invoicesPaidInWindow += 1;
      results.push(transformInvoice(node, config.run.timezone));
    }

    if (pagedPastWindow || !conn.pageInfo?.hasNextPage) break;
    after = conn.pageInfo.endCursor;
  }

  log.info('Fetched paid invoices', { pages, paidInWindow: results.length });
  return results;
}
