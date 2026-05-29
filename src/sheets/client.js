// Google Sheets client backed by a service account.
//
// Setup reminder (see README): create a service account, download its JSON key,
// and SHARE the target spreadsheet with the service account's client_email
// (Editor) — otherwise every call returns 403.

import { readFile } from 'node:fs/promises';
import { google } from 'googleapis';

const SCOPES = ['https://www.googleapis.com/auth/spreadsheets'];

async function loadCredentials(config) {
  if (config.google.serviceAccountJson) {
    return JSON.parse(config.google.serviceAccountJson);
  }
  if (config.google.credentialsPath) {
    return JSON.parse(await readFile(config.google.credentialsPath, 'utf8'));
  }
  throw new Error('Provide GOOGLE_SERVICE_ACCOUNT_JSON or GOOGLE_APPLICATION_CREDENTIALS');
}

export async function createSheetsClient(config) {
  const creds = await loadCredentials(config);
  const auth = new google.auth.GoogleAuth({ credentials: creds, scopes: SCOPES });
  const sheets = google.sheets({ version: 'v4', auth: await auth.getClient() });
  const spreadsheetId = config.google.spreadsheetId;

  return {
    serviceAccountEmail: creds.client_email,

    async getValues(rangeA1) {
      const res = await sheets.spreadsheets.values.get({ spreadsheetId, range: rangeA1 });
      return res.data.values || [];
    },

    // APPEND ONLY — never overwrites existing rows (insertDataOption INSERT_ROWS).
    async appendRows(tab, rows) {
      if (!rows.length) return 0;
      await sheets.spreadsheets.values.append({
        spreadsheetId,
        range: `${tab}!A1`,
        valueInputOption: 'RAW',
        insertDataOption: 'INSERT_ROWS',
        requestBody: { values: rows },
      });
      return rows.length;
    },

    // Used ONLY to recompute the derived Daily Summary tab from Raw rows.
    async clearAndWrite(tab, rows) {
      await sheets.spreadsheets.values.clear({ spreadsheetId, range: `${tab}!A:Z` });
      if (rows.length) {
        await sheets.spreadsheets.values.update({
          spreadsheetId,
          range: `${tab}!A1`,
          valueInputOption: 'RAW',
          requestBody: { values: rows },
        });
      }
    },
  };
}
