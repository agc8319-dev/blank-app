// Tiny structured logger + a mutable run-summary accumulator.
// No external deps so the nightly job stays lightweight.

const LEVELS = { error: 0, warn: 1, info: 2, debug: 3 };
const activeLevel = LEVELS[(process.env.LOG_LEVEL || 'info').toLowerCase()] ?? LEVELS.info;

function emit(level, msg, meta) {
  if (LEVELS[level] > activeLevel) return;
  const line = {
    ts: new Date().toISOString(),
    level,
    msg,
    ...(meta && Object.keys(meta).length ? { meta } : {}),
  };
  const sink = level === 'error' ? console.error : console.log;
  sink(JSON.stringify(line));
}

export const log = {
  error: (msg, meta) => emit('error', msg, meta),
  warn: (msg, meta) => emit('warn', msg, meta),
  info: (msg, meta) => emit('info', msg, meta),
  debug: (msg, meta) => emit('debug', msg, meta),
};

// Accumulates the structured run summary the prompt asks for.
export function createRunSummary() {
  const summary = {
    invoicesScanned: 0,
    invoicesPaidInWindow: 0,
    rowsWritten: 0,
    duplicatesSkipped: 0,
    visitsToNeedsReview: 0,
    unmappedTechnicians: new Set(),
    reasons: {}, // reason -> count
    errors: 0,
  };
  return {
    data: summary,
    addReason(reason) {
      summary.reasons[reason] = (summary.reasons[reason] || 0) + 1;
    },
    addUnmapped(name) {
      if (name) summary.unmappedTechnicians.add(name);
    },
    print(dryRun) {
      const out = {
        ...summary,
        unmappedTechnicians: [...summary.unmappedTechnicians],
        dryRun,
      };
      log.info('RUN SUMMARY', out);
      return out;
    },
  };
}
