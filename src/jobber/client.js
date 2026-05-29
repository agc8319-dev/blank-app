// Read-only Jobber GraphQL client.
//
// Responsibilities:
//   - Authenticate with an access token; refresh via the stored refresh token
//     when the token is missing/expired (handles rotation).
//   - Retry on Jobber's two rate-limit signals:
//       * HTTP 429 (DDoS middleware: 2500 req / 5 min)
//       * GraphQL "Throttled" errors (query-cost leaky bucket). The error
//         carries extensions.throttleStatus { currentlyAvailable, restoreRate }
//         which we use to wait exactly long enough for the bucket to refill.
//
// SAFETY: this client only ever sends queries. It refuses to send any document
// containing a `mutation` operation, as a hard guardrail against writes.

import { loadStoredTokens, saveTokens } from './tokenStore.js';
import { log } from '../logger.js';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const MAX_RETRIES = 6;

export function createJobberClient(config) {
  const { jobber } = config;
  let accessToken = jobber.accessToken;
  let refreshToken = jobber.refreshToken;
  let tokensLoaded = false;

  async function ensureLoadedTokens() {
    if (tokensLoaded) return;
    const stored = await loadStoredTokens(jobber.tokenStorePath);
    if (stored) {
      // Prefer persisted tokens — they reflect the latest rotation.
      accessToken = stored.accessToken || accessToken;
      refreshToken = stored.refreshToken || refreshToken;
      log.debug('Loaded Jobber tokens from store');
    }
    tokensLoaded = true;
  }

  async function refreshAccessToken() {
    log.info('Refreshing Jobber access token');
    const body = new URLSearchParams({
      client_id: jobber.clientId,
      client_secret: jobber.clientSecret,
      grant_type: 'refresh_token',
      refresh_token: refreshToken,
    });
    const res = await fetch(jobber.oauthTokenUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body,
    });
    if (!res.ok) {
      const text = await res.text().catch(() => '');
      throw new Error(`Jobber token refresh failed (${res.status}): ${text}`);
    }
    const json = await res.json();
    accessToken = json.access_token;
    // Refresh tokens may rotate; keep whatever Jobber returns (or the old one).
    refreshToken = json.refresh_token || refreshToken;
    await saveTokens(jobber.tokenStorePath, { accessToken, refreshToken });
  }

  // Compute how long to wait when throttled, from the throttleStatus payload.
  function throttleWaitMs(extensions, requestedCost) {
    const ts = extensions?.throttleStatus;
    if (ts && ts.restoreRate > 0) {
      const need = (requestedCost ?? ts.maximumAvailable) - (ts.currentlyAvailable || 0);
      if (need > 0) return Math.ceil((need / ts.restoreRate) * 1000) + 250;
    }
    return null;
  }

  async function request(query, variables = {}, { _attempt = 0, _refreshed = false } = {}) {
    await ensureLoadedTokens();

    if (/\bmutation\b/.test(query)) {
      throw new Error('Refusing to execute a mutation — this client is read-only.');
    }
    if (!accessToken) await refreshAccessToken();

    let res;
    try {
      res = await fetch(jobber.graphqlUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${accessToken}`,
          'X-JOBBER-GRAPHQL-VERSION': jobber.apiVersion,
        },
        body: JSON.stringify({ query, variables }),
      });
    } catch (err) {
      // Network error — backoff and retry.
      if (_attempt < MAX_RETRIES) {
        const wait = 2 ** _attempt * 1000;
        log.warn('Jobber network error; backing off', { error: err.message, wait });
        await sleep(wait);
        return request(query, variables, { _attempt: _attempt + 1, _refreshed });
      }
      throw err;
    }

    // 401/403 → token likely expired; refresh once then retry.
    if ((res.status === 401 || res.status === 403) && !_refreshed) {
      await refreshAccessToken();
      return request(query, variables, { _attempt, _refreshed: true });
    }

    // 429 → DDoS limiter. Respect Retry-After, else exponential backoff.
    if (res.status === 429 && _attempt < MAX_RETRIES) {
      const retryAfter = Number(res.headers.get('retry-after'));
      const wait = Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter * 1000 : 2 ** _attempt * 1000;
      log.warn('Jobber 429; backing off', { wait, attempt: _attempt });
      await sleep(wait);
      return request(query, variables, { _attempt: _attempt + 1, _refreshed });
    }

    if (!res.ok) {
      const text = await res.text().catch(() => '');
      throw new Error(`Jobber GraphQL HTTP ${res.status}: ${text}`);
    }

    const json = await res.json();

    if (json.errors && json.errors.length) {
      const throttled = json.errors.find(
        (e) => e.extensions?.code === 'THROTTLED' || /throttle/i.test(e.message || '')
      );
      if (throttled && _attempt < MAX_RETRIES) {
        const wait =
          throttleWaitMs(throttled.extensions, json.extensions?.cost?.requestedQueryCost) ??
          2 ** _attempt * 1000;
        log.warn('Jobber GraphQL throttled; waiting for bucket refill', { wait, attempt: _attempt });
        await sleep(wait);
        return request(query, variables, { _attempt: _attempt + 1, _refreshed });
      }
      throw new Error(`Jobber GraphQL errors: ${JSON.stringify(json.errors)}`);
    }

    return json.data;
  }

  return { request };
}
