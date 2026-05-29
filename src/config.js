// Loads and validates all configuration from process.env.
// Nothing in this file is hardcoded with real credentials or IDs.

function bool(value, fallback) {
  if (value === undefined || value === '') return fallback;
  return ['1', 'true', 'yes', 'on'].includes(String(value).toLowerCase());
}

function required(name) {
  const v = process.env[name];
  if (!v || !String(v).trim()) {
    throw new Error(`Missing required environment variable: ${name}`);
  }
  return v;
}

export function loadConfig() {
  const missingTimeBehavior = (process.env.MISSING_TIME_BEHAVIOR || 'needs_review').toLowerCase();
  if (!['needs_review', 'even_split'].includes(missingTimeBehavior)) {
    throw new Error(`MISSING_TIME_BEHAVIOR must be "needs_review" or "even_split" (got "${missingTimeBehavior}")`);
  }

  const trainingMode = (process.env.TRAINING_DETECTION_MODE || 'jobber_tag').toLowerCase();

  return {
    jobber: {
      clientId: required('JOBBER_CLIENT_ID'),
      clientSecret: required('JOBBER_CLIENT_SECRET'),
      accessToken: process.env.JOBBER_ACCESS_TOKEN || '',
      refreshToken: required('JOBBER_REFRESH_TOKEN'),
      apiVersion: process.env.JOBBER_API_VERSION || '2025-01-20',
      tokenStorePath: process.env.TOKEN_STORE_PATH || './.jobber-tokens.json',
      graphqlUrl: 'https://api.getjobber.com/api/graphql',
      oauthTokenUrl: 'https://api.getjobber.com/api/oauth/token',
    },
    google: {
      // Either inline JSON or a file path; the sheets client resolves whichever is set.
      serviceAccountJson: process.env.GOOGLE_SERVICE_ACCOUNT_JSON || '',
      credentialsPath: process.env.GOOGLE_APPLICATION_CREDENTIALS || '',
      spreadsheetId: required('SPREADSHEET_ID'),
      rawTab: process.env.RAW_TAB || 'Raw Revenue',
      summaryTab: process.env.SUMMARY_TAB || 'Daily Summary',
      reviewTab: process.env.REVIEW_TAB || 'Needs Review',
    },
    attribution: {
      trainingMode,
      trainerTag: process.env.TRAINER_TAG || 'Trainer',
      traineeTag: process.env.TRAINEE_TAG || 'Trainee',
      missingTimeBehavior,
    },
    run: {
      dryRun: bool(process.env.DRY_RUN, true), // default true: never write unless explicitly enabled
      timezone: process.env.TIMEZONE || 'UTC',
      targetDate: process.env.TARGET_DATE || '', // YYYY-MM-DD; empty => yesterday in TZ
      windowDays: Math.max(1, parseInt(process.env.RUN_WINDOW_DAYS || '1', 10)),
    },
  };
}
