// ── "Leads by month" and "Which source pays" (CRX 5d, task 6126) ──────────
//
// `GET /crm/reports/cohorts` and `GET /crm/reports/sources`, behind
// `CRM_COHORTS_ORGS`. The module docstring of `routes/crm/cohorts.py` owns the
// rules. ⚠️ **No figure is worked out here**, and two currencies never add up.
//
// Pure, so the wording has tests without a browser.

import { money } from "./format";

export type MonthRow = {
  /** `YYYY-MM`. */
  month: string;
  entered: number;
  deals: number;
  won: number;
  days_to_deal: number | null;
  deal_samples: number;
  days_to_won: number | null;
  won_samples: number;
};

export type MonthsReport = {
  date_from: string | null;
  date_to: string | null;
  zone: string;
  undated: number;
  months: MonthRow[];
};

export type SourceMoney = { currency: string; amount: number };

export type SourceNumbers = { leads: number; deals: number; won: number; won_amounts: SourceMoney[] };

export type SourceRow = SourceNumbers & { key: string; name: string; group: boolean };

export type SourcesReport = {
  date_from: string | null;
  date_to: string | null;
  zone: string;
  /** Null for a company that keeps no touch. The switch does not show then. */
  touch: Touch | null;
  undated: number;
  total: SourceNumbers;
  rows: SourceRow[];
};

export type Touch = "first" | "latest";

export type ReportRecord = {
  id: string;
  kind: "lead" | "deal";
  name: string;
  owner_email: string | null;
  stage: string;
  entered_at: string | null;
  amount: number | null;
  currency: string | null;
};

export type ReportRecords = { total: number; page: number; page_size: number; rows: ReportRecord[] };

/** The dates of a read. Empty strings mean "not set". */
export type ReportDates = { from: string; to: string };

/** The query string of a read. Only a set input goes in. */
export function reportParams(inputs: Record<string, string | number>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(inputs)) if (v !== "") p.set(k, String(v));
  const text = p.toString();
  return text ? `?${text}` : "";
}

/** "2026-10" as "Oct 2026". */
export function monthText(month: string): string {
  const [y, m] = month.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
}

function days(value: number): string {
  return `${value} ${value === 1 ? "day" : "days"}`;
}

/** "Usually 6 days to a deal, 20 days to won". Null when the route sent no median. */
export function usualTime(row: MonthRow): string | null {
  const parts = [
    row.days_to_deal === null ? "" : `${days(row.days_to_deal)} to a deal`,
    row.days_to_won === null ? "" : `${days(row.days_to_won)} to won`,
  ].filter(Boolean);
  return parts.length > 0 ? `Usually ${parts.join(", ")}` : null;
}

/** The won amount, each currency on its own. Empty with none. */
export function wonText(amounts: readonly SourceMoney[]): string {
  return amounts.map((m) => money(m.amount, m.currency)).join(" + ");
}

/** The line about the leads with no entry date. Null with none. */
export function undatedLine(undated: number, dated: boolean): string | null {
  if (undated === 0) return null;
  const one = undated === 1;
  return `${undated} ${one ? "record has" : "records have"} no entry date, so ${dated ? `the dates leave ${one ? "it" : "them"} out` : `${one ? "it is" : "they are"} in no month`}.`;
}

/** The link of a record behind a number. */
export function reportRecordHref(r: Pick<ReportRecord, "kind" | "id">): string {
  return `/crm?${r.kind}=${encodeURIComponent(r.id)}`;
}
