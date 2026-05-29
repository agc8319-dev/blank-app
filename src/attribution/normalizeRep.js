// Maps a raw Jobber team-member name to exactly one payroll roster name.
//
// Returns { name, matched }:
//   - matched=true  -> `name` is the canonical roster name
//   - matched=false -> `name` is the cleaned raw input; caller must route the
//     work to Needs Review and log it as an unmapped technician (never crash,
//     never silently drop the work).

export const ROSTER = ['Alia', 'Ashley', 'Destiny', 'Tara', 'Makenzie', 'Denayia', 'Jashlyn', 'Emma'];

// Known variants / aliases -> canonical. Keys are normalized (lowercase, first
// token only where helpful). Extend this map as new spellings show up in logs.
const ALIASES = {
  kenzie: 'Makenzie',
  mckenzie: 'Makenzie',
  mackenzie: 'Makenzie',
  makenzie: 'Makenzie',
  makensie: 'Makenzie',
  mak: 'Makenzie',
  ali: 'Alia',
  alia: 'Alia',
  aliyah: 'Alia',
  ash: 'Ashley',
  ashley: 'Ashley',
  ashlee: 'Ashley',
  ashleigh: 'Ashley',
  destiny: 'Destiny',
  tara: 'Tara',
  tarah: 'Tara',
  denayia: 'Denayia',
  denaya: 'Denayia',
  jashlyn: 'Jashlyn',
  jaslyn: 'Jashlyn',
  emma: 'Emma',
  ema: 'Emma',
};

function clean(raw) {
  return String(raw ?? '')
    .normalize('NFKD')
    .replace(/[^a-zA-Z\s'-]/g, '')
    .trim()
    .replace(/\s+/g, ' ');
}

export function normalizeRep(raw) {
  const cleaned = clean(raw);
  if (!cleaned) return { name: '', matched: false };

  const lower = cleaned.toLowerCase();
  const firstToken = lower.split(' ')[0];

  // 1) exact roster match (case-insensitive)
  const exact = ROSTER.find((r) => r.toLowerCase() === lower);
  if (exact) return { name: exact, matched: true };

  // 2) alias on the full string or the first name token
  if (ALIASES[lower]) return { name: ALIASES[lower], matched: true };
  if (ALIASES[firstToken]) return { name: ALIASES[firstToken], matched: true };

  // 3) first-name-only roster match (e.g. "Tara Smith" -> "Tara")
  const byFirst = ROSTER.find((r) => r.toLowerCase() === firstToken);
  if (byFirst) return { name: byFirst, matched: true };

  // No confident mapping — caller handles as unmapped.
  return { name: cleaned, matched: false };
}
