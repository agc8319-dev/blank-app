import { test } from 'node:test';
import assert from 'node:assert/strict';
import { normalizeRep } from '../src/attribution/normalizeRep.js';

test('exact roster names match case-insensitively', () => {
  assert.deepEqual(normalizeRep('makenzie'), { name: 'Makenzie', matched: true });
  assert.deepEqual(normalizeRep('EMMA'), { name: 'Emma', matched: true });
});

test('known variants standardize to roster', () => {
  assert.equal(normalizeRep('kenzie').name, 'Makenzie');
  assert.equal(normalizeRep('Mckenzie').name, 'Makenzie');
  assert.equal(normalizeRep('Mackenzie').name, 'Makenzie');
});

test('first name extracted from full name', () => {
  assert.deepEqual(normalizeRep('Tara Smith'), { name: 'Tara', matched: true });
});

test('unknown names are returned cleaned but unmatched', () => {
  const r = normalizeRep('Jordan');
  assert.equal(r.matched, false);
  assert.equal(r.name, 'Jordan');
});

test('empty / junk input does not crash', () => {
  assert.deepEqual(normalizeRep(''), { name: '', matched: false });
  assert.deepEqual(normalizeRep(null), { name: '', matched: false });
});
