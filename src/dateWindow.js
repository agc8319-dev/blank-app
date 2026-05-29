// Computes the "paid that day" scan window as an ISO8601 UTC range, anchored to
// a wall-clock calendar day in the configured timezone.

// Returns YYYY-MM-DD for a Date as seen in `timeZone`.
export function ymdInTz(date, timeZone) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(date);
  const get = (t) => parts.find((p) => p.type === t).value;
  return `${get('year')}-${get('month')}-${get('day')}`;
}

// Offset (ms) between the given timeZone and UTC at `date`.
function tzOffsetMs(date, timeZone) {
  const dtf = new Intl.DateTimeFormat('en-US', {
    timeZone,
    hour12: false,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
  const parts = dtf.formatToParts(date);
  const get = (t) => Number(parts.find((p) => p.type === t).value);
  const asUTC = Date.UTC(get('year'), get('month') - 1, get('day'), get('hour'), get('minute'), get('second'));
  return asUTC - date.getTime();
}

// Convert a wall-clock midnight (YYYY-MM-DD 00:00:00 in tz) to a UTC Date.
function tzMidnightToUtc(ymd, timeZone) {
  const [y, m, d] = ymd.split('-').map(Number);
  const guess = new Date(Date.UTC(y, m - 1, d, 0, 0, 0));
  const offset = tzOffsetMs(guess, timeZone);
  return new Date(guess.getTime() - offset);
}

// Build the inclusive-start / exclusive-end UTC window for the target day(s).
// targetDate empty => "yesterday" in tz. windowDays>1 extends the start earlier
// to catch late status flips while keeping the same end-of-target-day boundary.
export function computeWindow({ timezone, targetDate, windowDays = 1 }, now = new Date()) {
  let endYmd;
  if (targetDate) {
    endYmd = targetDate;
  } else {
    // yesterday in tz
    const todayYmd = ymdInTz(now, timezone);
    const [y, m, d] = todayYmd.split('-').map(Number);
    const yesterday = new Date(Date.UTC(y, m - 1, d) - 24 * 3600 * 1000);
    endYmd = ymdInTz(yesterday, timezone);
  }

  const startOfTarget = tzMidnightToUtc(endYmd, timezone);
  const startUtc = new Date(startOfTarget.getTime() - (windowDays - 1) * 24 * 3600 * 1000);
  const endUtc = new Date(startOfTarget.getTime() + 24 * 3600 * 1000); // exclusive

  return {
    targetYmd: endYmd,
    startISO: startUtc.toISOString(),
    endISO: endUtc.toISOString(),
  };
}
