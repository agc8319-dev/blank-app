// Per-visit revenue attribution. Pure functions (no I/O) so they are unit
// testable and so pay math is auditable.
//
// Each visit resolves to EITHER:
//   { allocated: true,  shares: [{ name, amount, note }] }   // sums to preTax
//   { allocated: false, reason, reps, preTax }               // -> Needs Review
//
// Money is handled in integer cents internally to avoid float drift, then
// returned as 2-dp numbers.

const toCents = (dollars) => Math.round(Number(dollars) * 100);
const toDollars = (cents) => Math.round(cents) / 100;

// Round proportional weights to integer cents summing EXACTLY to totalCents.
// Per spec: round each share to the cent, then assign the leftover remainder to
// the rep with the largest share so per-rep shares reconcile to the visit total.
export function roundSharesToCents(weights, totalCents) {
  const sum = weights.reduce((a, b) => a + b, 0);
  if (sum <= 0) return weights.map(() => 0);
  const rounded = weights.map((w) => Math.round((w / sum) * totalCents));
  const diff = totalCents - rounded.reduce((a, b) => a + b, 0);
  if (diff !== 0) {
    let largest = 0;
    for (let i = 1; i < weights.length; i++) if (weights[i] > weights[largest]) largest = i;
    rounded[largest] += diff;
  }
  return rounded;
}

// reps: [{ name, matched, isTrainer, isTrainee, onsiteMinutes,
//          hasTicking, hasUnapproved, missingTime }]
export function allocateVisit(visit, config) {
  const preTaxCents = toCents(visit.preTax);
  const reps = visit.reps || [];
  const repNames = reps.map((r) => r.name);
  const review = (reason) => ({ allocated: false, reason, reps: repNames, preTax: toDollars(preTaxCents) });

  if (reps.length === 0) return review('no_assigned_reps');

  // --- Training override (tag-based) ---------------------------------------
  if (config.attribution.trainingMode === 'jobber_tag') {
    const trainers = reps.filter((r) => r.isTrainer);
    const trainees = reps.filter((r) => r.isTrainee);
    const isTraining = trainers.length >= 1 && trainees.length >= 1;
    // Trainer & trainee tags seen on the visit but we cannot tell which rep is
    // which (no per-user tags). Never guess who gets 100% — send to review.
    if (!isTraining && visit.ambiguousTraining) {
      return review('training_tags_present_but_trainer_not_identifiable');
    }
    if (isTraining) {
      if (trainers.length > 1) return review('training_multiple_trainers_ambiguous');
      const trainer = trainers[0];
      if (!trainer.matched) return review('training_trainer_unmapped');
      const shares = [{ name: trainer.name, amount: toDollars(preTaxCents), note: 'training visit, trainer credited 100%' }];
      for (const r of reps) {
        if (r === trainer) continue;
        shares.push({ name: r.name, amount: 0, note: 'training visit, no revenue credit' });
      }
      return { allocated: true, shares };
    }
    // A trainer working alone or with non-trainees falls through to normal logic.
  }

  // --- Single assigned rep --------------------------------------------------
  if (reps.length === 1) {
    const r = reps[0];
    if (!r.matched) return review('single_rep_unmapped');
    return { allocated: true, shares: [{ name: r.name, amount: toDollars(preTaxCents), note: '' }] };
  }

  // --- Real split: two or more reps ----------------------------------------
  // Integrity guards that always block a confident split:
  if (reps.some((r) => !r.matched)) return review('unmapped_rep_in_split');
  if (reps.some((r) => r.hasTicking)) return review('ticking_time_entries');
  if (reps.some((r) => r.timeRetrievalFailed)) return review('time_retrieval_failed');
  if (reps.some((r) => r.hasUnapproved)) return review('unapproved_time_entries');

  const totalMinutes = reps.reduce((a, r) => a + (r.onsiteMinutes || 0), 0);
  const anyMissing = reps.some((r) => !r.onsiteMinutes || r.onsiteMinutes <= 0);

  if (anyMissing || totalMinutes <= 0) {
    // Time-based ambiguity: governed by MISSING_TIME_BEHAVIOR.
    if (config.attribution.missingTimeBehavior === 'even_split') {
      const weights = reps.map(() => 1);
      const cents = roundSharesToCents(weights, preTaxCents);
      return {
        allocated: true,
        shares: reps.map((r, i) => ({ name: r.name, amount: toDollars(cents[i]), note: 'even split (missing on-site time)' })),
      };
    }
    return review(totalMinutes <= 0 ? 'zero_total_onsite_time' : 'rep_missing_onsite_time');
  }

  // Time-weighted allocation.
  const weights = reps.map((r) => r.onsiteMinutes);
  const cents = roundSharesToCents(weights, preTaxCents);
  return {
    allocated: true,
    shares: reps.map((r, i) => ({
      name: r.name,
      amount: toDollars(cents[i]),
      note: `time-weighted ${r.onsiteMinutes}m of ${totalMinutes}m`,
    })),
  };
}

// Roll per-visit shares up to per-rep totals across an invoice's visits.
export function sumSharesByRep(visitResults) {
  const byRep = new Map(); // name -> { cents, notes:Set, visitIds:Set }
  for (const vr of visitResults) {
    if (!vr.allocated) continue;
    for (const s of vr.shares) {
      const cur = byRep.get(s.name) || { cents: 0, notes: new Set(), visitIds: new Set() };
      cur.cents += Math.round(s.amount * 100);
      if (s.note) cur.notes.add(s.note);
      if (vr.visitId) cur.visitIds.add(vr.visitId);
      byRep.set(s.name, cur);
    }
  }
  return [...byRep.entries()].map(([name, v]) => ({
    name,
    amount: v.cents / 100,
    note: [...v.notes].join('; '),
    visitIds: [...v.visitIds],
  }));
}
