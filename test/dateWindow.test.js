import { test } from 'node:test';
import assert from 'node:assert/strict';
import { computeWindow, ymdInTz } from '../src/dateWindow.js';

test('explicit target date produces a 24h UTC window for that tz-day', () => {
  const w = computeWindow({ timezone: 'America/New_York', targetDate: '2026-05-28', windowDays: 1 });
  assert.equal(w.targetYmd, '2026-05-28');
  // EDT is UTC-4 in May -> local midnight = 04:00Z
  assert.equal(w.startISO, '2026-05-28T04:00:00.000Z');
  assert.equal(w.endISO, '2026-05-29T04:00:00.000Z');
});

test('default target is yesterday in tz', () => {
  const now = new Date('2026-05-29T12:00:00Z');
  const w = computeWindow({ timezone: 'UTC', targetDate: '', windowDays: 1 }, now);
  assert.equal(w.targetYmd, '2026-05-28');
});

test('windowDays widens the start but keeps the end boundary', () => {
  const w = computeWindow({ timezone: 'UTC', targetDate: '2026-05-28', windowDays: 3 });
  assert.equal(w.startISO, '2026-05-26T00:00:00.000Z');
  assert.equal(w.endISO, '2026-05-29T00:00:00.000Z');
});

test('ymdInTz formats correctly', () => {
  assert.equal(ymdInTz(new Date('2026-05-29T03:00:00Z'), 'America/New_York'), '2026-05-28');
});
