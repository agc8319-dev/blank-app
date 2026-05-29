// Persists Jobber OAuth tokens between unattended runs.
//
// Why this exists: Jobber access tokens expire after ~60 minutes and refresh
// tokens may ROTATE on each refresh (refresh-token rotation). If we only ever
// read the refresh token from env, a rotated token would be lost and the next
// nightly run would fail to authenticate. So once we refresh, we write the
// latest tokens to a small JSON file and prefer it on subsequent runs.

import { readFile, writeFile } from 'node:fs/promises';
import { log } from '../logger.js';

export async function loadStoredTokens(path) {
  try {
    const raw = await readFile(path, 'utf8');
    const data = JSON.parse(raw);
    if (data && (data.accessToken || data.refreshToken)) return data;
  } catch (err) {
    if (err.code !== 'ENOENT') {
      log.warn('Could not read token store; falling back to env tokens', { path, error: err.message });
    }
  }
  return null;
}

export async function saveTokens(path, tokens) {
  try {
    await writeFile(path, JSON.stringify({ ...tokens, updatedAt: new Date().toISOString() }, null, 2), {
      mode: 0o600,
    });
  } catch (err) {
    // Non-fatal: the run can still complete, but warn loudly so rotation issues surface.
    log.warn('Failed to persist rotated Jobber tokens', { path, error: err.message });
  }
}
