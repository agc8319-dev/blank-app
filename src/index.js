// Entry point for the nightly run.
//
// TRIGGER MODEL
// -------------
// Primary: run this once nightly via cron / a scheduled serverless job, e.g.
//   30 2 * * *  cd /app && node src/index.js >> /var/log/jobber-revenue.log 2>&1
// It scans invoices that became paid during the target day (yesterday by
// default, in TIMEZONE) and appends per-rep rows.
//
// ALTERNATIVE (real-time, documented for later):
// Drive this from a Jobber INVOICE_UPDATE webhook filtered to paid status:
//   1. Subscribe to the INVOICE_UPDATE topic when creating the Jobber app.
//   2. Expose an HTTPS endpoint. On POST, FIRST validate the signature:
//        const digest = crypto.createHmac('sha256', process.env.JOBBER_WEBHOOK_SECRET)
//                             .update(rawRequestBody)            // raw bytes, pre-JSON-parse
//                             .digest('base64');
//        if (!crypto.timingSafeEqual(Buffer.from(digest),
//                                    Buffer.from(req.headers['x-jobber-hmac-sha256'])))
//          return res.status(401).end();
//   3. ACK with 200 immediately, then process async.
//   4. Re-fetch the invoice by id via GraphQL (webhook payloads are thin),
//      confirm invoiceStatus is paid, and feed that single invoice through the
//      same attribution + append path used here. Idempotency (Raw invoice-id
//      dedupe) makes webhook + nightly runs safe to overlap.

import { loadConfig } from './config.js';
import { createJobberClient } from './jobber/client.js';
import { createSheetsClient } from './sheets/client.js';
import { computeWindow } from './dateWindow.js';
import { runPipeline } from './pipeline.js';
import { createRunSummary, log } from './logger.js';

async function main() {
  const config = loadConfig();
  const summary = createRunSummary();

  const window = computeWindow(config.run);
  log.info('Starting run', {
    dryRun: config.run.dryRun,
    timezone: config.run.timezone,
    targetDate: window.targetYmd,
    windowStart: window.startISO,
    windowEnd: window.endISO,
  });

  const jobberClient = createJobberClient(config);
  const sheetsClient = await createSheetsClient(config);
  log.info('Google Sheets ready', {
    serviceAccount: sheetsClient.serviceAccountEmail,
    spreadsheetId: config.google.spreadsheetId,
  });

  await runPipeline({ config, jobberClient, sheetsClient, summary, window });

  summary.print(config.run.dryRun);
}

main().catch((err) => {
  log.error('Run failed', { error: err.message, stack: err.stack });
  process.exitCode = 1;
});
