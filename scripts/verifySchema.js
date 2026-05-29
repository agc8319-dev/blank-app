// Step 0 verifier: introspects the LIVE Jobber schema (read-only) and prints a
// short summary of what resolved and what did not. Run this BEFORE going live:
//   node scripts/verifySchema.js
//
// It checks the types/fields this pipeline depends on so you can confirm the
// assumed paths (Invoice->jobs->visits, tags, assignedUsers) against YOUR
// account's API version before trusting the attribution output.

import { loadConfig } from '../src/config.js';
import { createJobberClient } from '../src/jobber/client.js';
import { TYPE_FIELDS_QUERY } from '../src/jobber/queries.js';

const CHECKS = [
  { type: 'Invoice', fields: ['invoiceNumber', 'invoiceStatus', 'amounts', 'updatedAt', 'jobs'] },
  { type: 'InvoiceAmounts', fields: ['subtotal', 'total', 'taxAmount', 'discountAmount'] },
  { type: 'InvoiceStatusTypeEnum', fields: [] }, // enum values printed below
  { type: 'Job', fields: ['visits'] },
  { type: 'Visit', fields: ['assignedUsers', 'tags', 'timeSheetEntries'] },
  { type: 'TimeSheetEntry', fields: ['finalDuration', 'approved', 'ticking', 'user', 'visit'] },
];

async function main() {
  const config = loadConfig();
  const client = createJobberClient(config);

  console.log('=== Jobber schema verification (read-only) ===');
  console.log(`API version: ${config.jobber.apiVersion}\n`);

  for (const check of CHECKS) {
    let data;
    try {
      data = await client.request(TYPE_FIELDS_QUERY, { name: check.type });
    } catch (err) {
      console.log(`[ERROR] ${check.type}: ${err.message}`);
      continue;
    }
    const t = data?.__type;
    if (!t) {
      console.log(`[MISSING] type "${check.type}" not found in schema`);
      continue;
    }
    if (t.kind === 'ENUM') {
      console.log(`[OK] enum ${t.name}: ${(t.enumValues || []).map((e) => e.name).join(', ')}`);
      continue;
    }
    const present = new Set((t.fields || []).map((f) => f.name));
    const ok = check.fields.filter((f) => present.has(f));
    const missing = check.fields.filter((f) => !present.has(f));
    console.log(`[${missing.length ? 'PARTIAL' : 'OK'}] ${t.name}: present=[${ok.join(', ')}]${missing.length ? ` MISSING=[${missing.join(', ')}]` : ''}`);
  }

  console.log('\nReview any MISSING/PARTIAL lines and adjust src/jobber/queries.js + invoices.js accessors before go-live.');
}

main().catch((err) => {
  console.error('Verification failed:', err.message);
  process.exitCode = 1;
});
