/** The parts of report.json that the dashboard shows. The worker's run.py writes it. */

export const OUTCOMES = ["fail", "error", "inconclusive", "blocked", "pass"] as const;
export type Outcome = (typeof OUTCOMES)[number];

export type Attempt = {
  number: number;
  result: string;
  reason: string;
  actions: { id: string; summary: string; duration_ms: number; ok: boolean }[];
  requests: { method: string; path: string; status: number | null }[];
  page_errors: string[];
  alerts: string[];
  blocked_requests: unknown[];
  screenshot: string | null;
  browser_version: string;
};

export type CaseResult = {
  case: {
    key: string;
    page: string;
    viewport: string;
    category: string;
    expected: { check: string; source: string };
    severity: string;
  };
  outcome: Outcome;
  reason: string;
  attempts: Attempt[];
};

export type Report = {
  inventory: {
    pages: { url: string; source: string; found_on: string | null; status: string; reason: string | null }[];
    skipped: Record<string, string>;
    templates: string[];
  };
  cases: CaseResult[];
  specs: { case_key: string; status: string; reason: string; file: string | null }[];
};
