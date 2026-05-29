import { test } from 'node:test';
import assert from 'node:assert/strict';
import { allocateVisit, roundSharesToCents, sumSharesByRep } from '../src/attribution/attribute.js';

const config = {
  attribution: { trainingMode: 'jobber_tag', missingTimeBehavior: 'needs_review' },
};
const evenSplitConfig = {
  attribution: { trainingMode: 'jobber_tag', missingTimeBehavior: 'even_split' },
};

const rep = (over = {}) => ({
  name: 'Tara',
  matched: true,
  isTrainer: false,
  isTrainee: false,
  onsiteMinutes: 60,
  hasTicking: false,
  hasUnapproved: false,
  missingTime: false,
  timeRetrievalFailed: false,
  ...over,
});

test('rounding leftover goes to the largest share and reconciles exactly', () => {
  // $100.00 split across 3 equal weights -> 33.33/33.33/33.34
  const cents = roundSharesToCents([1, 1, 1], 10000);
  assert.equal(cents.reduce((a, b) => a + b, 0), 10000);
  assert.deepEqual([...cents].sort((a, b) => a - b), [3333, 3333, 3334]);
});

test('single rep gets 100%', () => {
  const res = allocateVisit({ preTax: 250.55, reps: [rep({ name: 'Alia' })] }, config);
  assert.equal(res.allocated, true);
  assert.equal(res.shares[0].name, 'Alia');
  assert.equal(res.shares[0].amount, 250.55);
});

test('two reps split proportional to on-site minutes and sum to total', () => {
  const res = allocateVisit(
    { preTax: 100, reps: [rep({ name: 'Tara', onsiteMinutes: 90 }), rep({ name: 'Emma', onsiteMinutes: 30 })] },
    config
  );
  assert.equal(res.allocated, true);
  const total = res.shares.reduce((a, s) => a + s.amount, 0);
  assert.equal(Math.round(total * 100), 10000);
  const tara = res.shares.find((s) => s.name === 'Tara');
  assert.equal(tara.amount, 75);
});

test('training visit credits trainer 100% and trainee $0', () => {
  const res = allocateVisit(
    {
      preTax: 200,
      reps: [
        rep({ name: 'Ashley', isTrainer: true, onsiteMinutes: 120 }),
        rep({ name: 'Emma', isTrainee: true, onsiteMinutes: 120 }),
      ],
    },
    config
  );
  assert.equal(res.allocated, true);
  const ashley = res.shares.find((s) => s.name === 'Ashley');
  const emma = res.shares.find((s) => s.name === 'Emma');
  assert.equal(ashley.amount, 200);
  assert.equal(emma.amount, 0);
  assert.match(emma.note, /no revenue credit/);
});

test('trainer working with a non-trainee uses normal time-weighted split', () => {
  const res = allocateVisit(
    {
      preTax: 100,
      reps: [
        rep({ name: 'Ashley', isTrainer: true, onsiteMinutes: 50 }),
        rep({ name: 'Tara', onsiteMinutes: 50 }),
      ],
    },
    config
  );
  assert.equal(res.allocated, true);
  assert.equal(res.shares.length, 2);
  assert.equal(res.shares[0].amount, 50);
});

test('missing on-site time on a split routes to review by default', () => {
  const res = allocateVisit(
    { preTax: 100, reps: [rep({ name: 'Tara', onsiteMinutes: 0, missingTime: true }), rep({ name: 'Emma' })] },
    config
  );
  assert.equal(res.allocated, false);
  assert.equal(res.reason, 'rep_missing_onsite_time');
});

test('missing on-site time with even_split splits evenly', () => {
  const res = allocateVisit(
    { preTax: 100, reps: [rep({ name: 'Tara', onsiteMinutes: 0, missingTime: true }), rep({ name: 'Emma', onsiteMinutes: 0, missingTime: true })] },
    evenSplitConfig
  );
  assert.equal(res.allocated, true);
  assert.equal(res.shares[0].amount + res.shares[1].amount, 100);
});

test('ticking entries always route to review even with even_split', () => {
  const res = allocateVisit(
    { preTax: 100, reps: [rep({ name: 'Tara', hasTicking: true }), rep({ name: 'Emma' })] },
    evenSplitConfig
  );
  assert.equal(res.allocated, false);
  assert.equal(res.reason, 'ticking_time_entries');
});

test('unmapped rep in a split routes to review', () => {
  const res = allocateVisit(
    { preTax: 100, reps: [rep({ name: 'Tara' }), rep({ name: 'Bob', matched: false })] },
    config
  );
  assert.equal(res.allocated, false);
  assert.equal(res.reason, 'unmapped_rep_in_split');
});

test('ambiguous training tags route to review', () => {
  const res = allocateVisit(
    { preTax: 100, ambiguousTraining: true, reps: [rep({ name: 'Tara' }), rep({ name: 'Emma' })] },
    config
  );
  assert.equal(res.allocated, false);
  assert.equal(res.reason, 'training_tags_present_but_trainer_not_identifiable');
});

test('sumSharesByRep aggregates across visits', () => {
  const merged = sumSharesByRep([
    { allocated: true, visitId: 'v1', shares: [{ name: 'Tara', amount: 40, note: 'a' }] },
    { allocated: true, visitId: 'v2', shares: [{ name: 'Tara', amount: 10, note: 'b' }, { name: 'Emma', amount: 5, note: '' }] },
  ]);
  const tara = merged.find((m) => m.name === 'Tara');
  assert.equal(tara.amount, 50);
  assert.deepEqual(tara.visitIds.sort(), ['v1', 'v2']);
});
