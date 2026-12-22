/**
 * usageTable: the rules of the Usage tab of Organisation (ORG-USAGE-1).
 *
 * Owning spec: `project-docs/specs/launch_surface.md` §12 (D273). The read
 * is `GET /api/admin/usage/members`, which the gateway answers from the
 * session (`routes/admin/usage.py`).
 *
 * The rules that live here, so a test can reach them:
 *
 * 1. **A sortable table is the only order** (§12.2). No rank column, no score,
 *    and no mark on a person. The table opens sorted by name (§12.5 rule 4).
 * 2. **A credit that the Console did not give is not a zero.** It reads
 *    "Not available", and it sorts after every number in both directions.
 * 3. **The rupee value shows only on the company line** (D273 point 5). The
 *    rows show credits. `RUPEES_PER_CREDIT` is the one rate, from Billing.
 * 4. **One set of people on one screen** (fix round 1). The company line, the
 *    "Not active this week" filter and the empty notice count the members
 *    with status `active` only. An invited or a suspended member keeps a row,
 *    under the set, and no count holds it. The line says "used the app", so
 *    it never reads like the status count of the Members tab.
 *
 * Fence: `usageTable.test.ts`.
 */

import {
  creditsToRupees,
  formatCredits,
  formatRupees,
} from "@/app/settings/billing/lib/billing";

/** The capability that opens the Usage tab (§12.4). No new grant word. */
export const USAGE_CAPABILITY = "admin:audit:read";

/** The browser read. A literal path, so the chat parity fence can read it. */
export const USAGE_URL = "/api/admin/usage/members";

/**
 * The CSV of the report (ORG-USAGE-2c). The BFF route relays the gateway's
 * file, and the server names it `usage-<start>-to-<end>.csv`. Its columns are
 * `USAGE_COLUMNS` (`usage.py`, `CSV_HEADINGS`). Chat parity: EXEMPT, kind
 * `download`.
 */
export const USAGE_CSV_URL = "/api/admin/usage/members.csv";

/** The CSV of one range: two India days, `YYYY-MM-DD`, both inside. */
export function usageCsvUrl(start: string, end: string): string {
  const qs = new URLSearchParams({ start, end }).toString();
  return `${USAGE_CSV_URL}?${qs}`;
}

/** The check that draws the tab. It runs no SQL on the gateway. */
export const USAGE_STATUS_URL = "/api/admin/usage/status";

/** The days that the last-active read looks back (`usage.py`). */
export const LAST_ACTIVE_DAYS = 90;

export interface UsageRow {
  email: string;
  name: string;
  status: string;
  days_active: number;
  questions: number;
  /** Credits as a decimal string, or null when the Console gave no answer. */
  credits: string | null;
  apps: string[];
  /**
   * The India day (`YYYY-MM-DD`) of the latest question or task made by hand
   * in the last 90 days, or null. Never a time (§12.2).
   */
  last_active: string | null;
}

export interface UsageReport {
  window: { start: string; end: string; days: number; tz: string };
  rows: UsageRow[];
  /**
   * The set of the line: the members with status `active`. `members` is M,
   * `used` is N, and `questions` sums their rows. `credits` is the whole
   * company, so the rows and the rest line add up to it.
   */
  company: { members: number; used: number; questions: number; credits: string | null };
  rest: { credits: string | null };
  ai: { available: boolean };
}

export type UsageSortKey =
  | "name"
  | "days_active"
  | "questions"
  | "credits"
  | "apps"
  | "last_active";

export type SortDirection = "asc" | "desc";

export interface UsageColumn {
  key: UsageSortKey;
  label: string;
  /** A number column aligns right. */
  numeric: boolean;
}

/** The columns, in order. No rank and no score column (§12.2). */
export const USAGE_COLUMNS: readonly UsageColumn[] = [
  { key: "name", label: "Member", numeric: false },
  { key: "days_active", label: "Days active", numeric: true },
  { key: "questions", label: "Questions", numeric: true },
  { key: "credits", label: "AI used", numeric: true },
  { key: "apps", label: "Apps used", numeric: true },
  { key: "last_active", label: "Last active", numeric: false },
];

/** The words of an app that the report counts. */
const APP_NAMES: Record<string, string> = {
  chat: "Chat",
  projects: "Projects",
  studio: "AI Studio",
};

export function appNames(apps: readonly string[]): string {
  return apps.map((a) => APP_NAMES[a] ?? a).join(", ");
}

/** The name a row shows, and sorts by: the display name, else the email. */
export function displayName(row: UsageRow): string {
  return row.name.trim() || row.email;
}

function sortValue(row: UsageRow, key: UsageSortKey): number | string | null {
  switch (key) {
    case "name":
      return displayName(row).toLocaleLowerCase();
    case "days_active":
      return row.days_active;
    case "questions":
      return row.questions;
    case "credits":
      return row.credits === null ? null : Number(row.credits);
    case "apps":
      return row.apps.length;
    case "last_active":
      return row.last_active === null ? null : Date.parse(row.last_active);
  }
}

/**
 * The rows in the order of one column. A second click turns the order round.
 * A null value (no credit answer, never active) sorts last in both
 * directions, so "Not available" never reads as the least AI used. Ties
 * fall back to the name, so the order is stable.
 */
export function sortUsageRows(
  rows: readonly UsageRow[],
  key: UsageSortKey,
  direction: SortDirection,
): UsageRow[] {
  const sign = direction === "asc" ? 1 : -1;
  const byName = (a: UsageRow, b: UsageRow) =>
    displayName(a).localeCompare(displayName(b), undefined, { sensitivity: "base" });
  return [...rows].sort((a, b) => {
    const va = sortValue(a, key);
    const vb = sortValue(b, key);
    if (va === null && vb === null) return byName(a, b);
    if (va === null) return 1;
    if (vb === null) return -1;
    if (key === "name") return sign * byName(a, b);
    if (va < vb) return -sign;
    if (va > vb) return sign;
    return byName(a, b);
  });
}

/** The next sort after a click on a header: the same column turns round. */
export function nextSort(
  current: { key: UsageSortKey; direction: SortDirection },
  clicked: UsageSortKey,
): { key: UsageSortKey; direction: SortDirection } {
  if (current.key === clicked) {
    return { key: clicked, direction: current.direction === "asc" ? "desc" : "asc" };
  }
  return { key: clicked, direction: "asc" };
}

/** The sort pills of a phone, where the table has no header row. */
export const SORT_LABELS: Record<UsageSortKey, string> = {
  name: "Name",
  days_active: "Days active",
  questions: "Questions",
  credits: "AI used",
  apps: "Apps used",
  last_active: "Last active",
};

/** The default order: by name, A to Z (§12.5 rule 4). */
export const DEFAULT_SORT = { key: "name" as UsageSortKey, direction: "asc" as SortDirection };

/** A member of the set of the company line: status `active`. */
export function counted(row: UsageRow): boolean {
  return row.status === "active";
}

/** The rows of the set, and the rows that no count holds (invited, suspended). */
export function splitRows(rows: readonly UsageRow[]): {
  members: UsageRow[];
  others: UsageRow[];
} {
  return {
    members: rows.filter(counted),
    others: rows.filter((r) => !counted(r)),
  };
}

/** "Not active this week": a member of the set with 0 days active. */
export function notActive(rows: readonly UsageRow[]): UsageRow[] {
  return rows.filter((r) => counted(r) && r.days_active === 0);
}

/** A credit cell. Never a rupee value (D273 point 5). */
export function creditCell(credits: string | null): string {
  if (credits === null) return "Not available";
  return formatCredits(Number(credits));
}

/**
 * The parts of the company line: "N of M members used the app this week",
 * the questions of those members, and the credits of the whole company with
 * their rupee value. The ONLY place a rupee value shows.
 */
export function companyLine(report: UsageReport): {
  used: string;
  questions: string;
  credits: string;
} {
  const { company } = report;
  const questions = new Intl.NumberFormat("en-IN").format(company.questions);
  let credits = "AI used: Not available";
  if (company.credits !== null) {
    const n = Number(company.credits);
    credits = `${formatCredits(n)} credits for the whole company (${formatRupees(creditsToRupees(n))})`;
  }
  return {
    used: `${company.used} of ${company.members} members used the app this week`,
    questions: `${questions} ${company.questions === 1 ? "question" : "questions"} from them`,
    credits,
  };
}

/** The rest line under the table, or null when the Console gave no answer. */
export function restLine(report: UsageReport): string | null {
  if (report.rest.credits === null) return null;
  return (
    `${formatCredits(Number(report.rest.credits))} credits with no member, ` +
    "or of people who are not on the roster"
  );
}

/** A date that a reader in India and in the US read as the same day. */
export function windowLabel(report: UsageReport): string {
  const fmt = (iso: string) =>
    new Date(`${iso}T12:00:00+05:30`).toLocaleDateString("en-IN", {
      day: "numeric",
      month: "short",
      year: "numeric",
      timeZone: "Asia/Kolkata",
    });
  return `${fmt(report.window.start)} to ${fmt(report.window.end)}, India time`;
}

/** Last active, as a day in India, or "Not in 90 days" when the read found none. */
export function lastActiveCell(day: string | null): string {
  const none = `Not in ${LAST_ACTIVE_DAYS} days`;
  if (day === null || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return none;
  // Noon in India, so no time zone of the browser moves the day.
  const at = new Date(`${day}T12:00:00+05:30`);
  if (Number.isNaN(at.getTime())) return none;
  return at.toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "Asia/Kolkata",
  });
}

/** The answers that take the Usage tab off the screen (§12.7: fail closed). */
export const FAIL_CLOSED_STATUSES: readonly number[] = [401, 403, 404];

/**
 * What the tab does after one read of the report (fix round 2).
 *
 * - `show`: a report to draw.
 * - `close`: a 401, a 403 or a 404. The right went away, or the flag is off,
 *   so the tab leaves the strip (§12.7).
 * - `error`: any other fault, such as a 502 at a gateway restart. The tab
 *   stays, and it says what happened, with Try again (DESIGN_SYSTEM.md §10).
 *   With a report on screen, the report stays under the error.
 */
export function afterRead(
  status: number | null,
  parsed: UsageReport | null,
): "show" | "close" | "error" {
  if (parsed) return "show";
  if (status !== null && FAIL_CLOSED_STATUSES.includes(status)) return "close";
  return "error";
}

/**
 * The words of a failed read: what happened, why, and what to do next. A 200
 * comes here only when its body has a shape that the tab cannot read, so the
 * server is not busy (task 6272).
 */
export function readErrorText(status: number | null, hasReport: boolean): string {
  const why =
    status === null
      ? "The connection failed."
      : status === 200
        ? "The server sent an answer that this page cannot read."
        : `The server answered ${status}, so it may be busy or restarting.`;
  const now = hasReport ? " The table shows the last counts." : "";
  // An old page reads the same answer again, so a 200 needs a reload.
  const next = status === 200 ? "Reload the page." : "Try again.";
  return `Could not load the usage counts. ${why}${now} ${next}`;
}

/**
 * Read a 200 answer into a report, or null for a shape the tab cannot draw.
 * A malformed answer must not white-screen the page.
 */
export function readUsageReport(body: unknown): UsageReport | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Partial<UsageReport>;
  if (!Array.isArray(b.rows) || !b.company || !b.window || !b.rest || !b.ai) return null;
  return b as UsageReport;
}
