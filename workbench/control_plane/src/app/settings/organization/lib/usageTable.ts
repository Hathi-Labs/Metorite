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
import { filenameFromDisposition, saveCsv } from "@/lib/export";

/** The capability that opens the Usage tab (§12.4). No new grant word. */
export const USAGE_CAPABILITY = "admin:audit:read";

/** The browser read. A literal path, so the chat parity fence can read it. */
export const USAGE_URL = "/api/admin/usage/members";

/** A chosen range: two India days, `YYYY-MM-DD`, both inside (ORG-USAGE-2d). */
export interface UsageRange {
  start: string;
  end: string;
}

/**
 * The read of one range, or of the default 7 days for null. The tab sends
 * both dates or none, never one (ORG-USAGE-2d). The chat parity fence reads
 * this builder as the path of `USAGE_URL`.
 */
export function usageReportUrl(range: UsageRange | null): string {
  if (range === null) return USAGE_URL;
  const qs = new URLSearchParams({ start: range.start, end: range.end }).toString();
  return `${USAGE_URL}?${qs}`;
}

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
export function companyLine(
  report: UsageReport,
  period = "this week",
): {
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
    used: `${company.used} of ${company.members} members used the app ${period}`,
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

/** An India day as "1 Nov 2025". Noon in India, so no browser zone moves it. */
function indiaDay(iso: string): string {
  return new Date(`${iso}T12:00:00+05:30`).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "Asia/Kolkata",
  });
}

/** A date that a reader in India and in the US read as the same day. */
export function windowLabel(report: UsageReport): string {
  return `${indiaDay(report.window.start)} to ${indiaDay(report.window.end)}, India time`;
}

// ── The range of the tab (ORG-USAGE-2d) ─────────────────────────────────────

/** The longest range, in days. `usage.py` `USAGE_MAX_DAYS` is the same number. */
export const USAGE_MAX_DAYS = 365;

/** The first day that the gateway takes (`usage.py`, `RANGE_FIRST_DAY`). */
export const RANGE_FIRST_DAY = "2000-01-01";

/** Today in India, as `YYYY-MM-DD`. The end input takes no later day. */
export function indiaToday(now: Date = new Date()): string {
  // The en-CA locale writes a date as YYYY-MM-DD.
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(now);
}

/**
 * Today for the range check and the inputs' max (ORG-USAGE-2d fix round 1).
 * The tab reads it at each use, never once at mount, so a tab open past
 * midnight in India takes the new day. It is the later of the clock's day and
 * the end day of the default report, so a clock that runs behind the server
 * does not refuse the day that the server calls today. The end day of a chosen
 * range is not the server's today: a link can name a later day. So a chosen
 * range gives the clock's day.
 */
export function rangeToday(now: Date, report: UsageReport | null, chosen: boolean): string {
  const today = indiaToday(now);
  const end = chosen ? "" : (report?.window.end ?? "");
  return /^\d{4}-\d{2}-\d{2}$/.test(end) && end > today ? end : today;
}

/** The day number of an ISO day, or null for text that is not a real day. */
function dayNumber(iso: string): number | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return null;
  const [y, m, d] = iso.split("-").map(Number);
  // setUTCFullYear keeps a year below 100, which Date.UTC would move to 19xx.
  const day = new Date(0);
  day.setUTCFullYear(y, m - 1, d);
  // A day that rolled over, such as 31 Feb, is not a real day.
  if (day.getUTCFullYear() !== y || day.getUTCMonth() !== m - 1 || day.getUTCDate() !== d) return null;
  return day.getTime() / 86_400_000;
}

/**
 * The range that a link names with `start` and `end` (ORG-USAGE-4b), or null.
 * Both must be present and real days, with `start` on or before `end`. The
 * other rules stay with the server (`usage.py`, `requested_window`), which
 * answers 422 with its reason: a range of at most 365 days, a start on or
 * after 2000-01-01, and an end at most 365 days after today. So the server
 * takes an end after today. Fence: `usageRangeFromSearch.test.ts`.
 */
export function usageRangeFromSearch(search: string): UsageRange | null {
  const params = new URLSearchParams(search);
  const start = params.get("start") ?? "";
  const end = params.get("end") ?? "";
  const a = dayNumber(start);
  const b = dayNumber(end);
  return a === null || b === null || b < a ? null : { start, end };
}

/**
 * The `key` of the tab: the last good range that a link named, or `last` when
 * the query names none. So only a new range in a link remounts the tab, and
 * the sort and the filter stay when the query drops its range.
 */
export function usageTabKey(search: string, last: string): string {
  const linked = usageRangeFromSearch(search);
  return linked ? `${linked.start}/${linked.end}` : last;
}

/**
 * The check of two days in the client, before any read. It holds the rules
 * of the gateway (`requested_window`), so a bad range sends no request. A
 * range comes back only when both days pass. Else the reason says what is
 * wrong and what to do.
 */
export function checkUsageRange(
  start: string,
  end: string,
  today: string,
): { range: UsageRange | null; reason: string } {
  const a = dayNumber(start);
  const b = dayNumber(end);
  const refuse = (reason: string) => ({ range: null, reason });
  if (a === null || b === null) return refuse("Choose a start day and an end day.");
  if (start < RANGE_FIRST_DAY) {
    return refuse("The start day is before 1 Jan 2000. Choose a later start day.");
  }
  if (end > today) return refuse("The end day is after today. Choose today or an earlier day.");
  if (b < a) {
    return refuse("The end day is before the start day. Choose an end day on or after the start day.");
  }
  if (b - a + 1 > USAGE_MAX_DAYS) {
    return refuse(`The range is longer than ${USAGE_MAX_DAYS} days. Choose a shorter range.`);
  }
  return { range: { start, end }, reason: "" };
}

/**
 * True while a date input is still being typed (fix round 2). An empty input
 * is one, and so is a year below 1000, such as the `0002` that a browser
 * gives after one key of the year. The tab shows no reason for it and sends
 * no read. A full year below 2000 is not one: the check refuses it.
 */
export function stillTyping(day: string): boolean {
  if (day === "") return true;
  const year = /^(\d+)-/.exec(day);
  return year !== null && Number(year[1]) < 1000;
}

/**
 * The check of the draft of the inputs. A day that is still being typed gives
 * no range and no reason. Else `checkUsageRange` decides, with the rules of
 * the gateway.
 */
export function checkDraft(
  start: string,
  end: string,
  today: string,
): { range: UsageRange | null; reason: string } {
  if (stillTyping(start) || stillTyping(end)) return { range: null, reason: "" };
  return checkUsageRange(start, end, today);
}

/**
 * One edit of a date input. The tab keeps the two inputs as a draft, and it
 * sends a range only when both days pass the check. So it sends both dates
 * or none, and never one.
 */
export function editRange(
  draft: UsageRange,
  field: "start" | "end",
  value: string,
  today: string,
): { draft: UsageRange; send: UsageRange | null; reason: string } {
  const next = { ...draft, [field]: value };
  const { range, reason } = checkDraft(next.start, next.end, today);
  return { draft: next, send: range, reason };
}

/** The words of a 422 of the server. The gateway's `detail` is its reason. */
export function rangeRefusalText(body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && detail.trim()) {
    return `The server refused this range: ${detail.trim()}. Choose two other days.`;
  }
  return "The server refused this range. Choose two other days.";
}

/** The heading of a chosen range: "1 Nov 2025 to 30 Nov 2025 · 30 days". */
export function rangeHeading(report: UsageReport): string {
  const { start, end, days } = report.window;
  return `${indiaDay(start)} to ${indiaDay(end)} · ${days} ${days === 1 ? "day" : "days"}`;
}

/**
 * The words of the period in the line, the filter and the notices. The
 * default 7 days keep "this week". A chosen range names its length.
 */
export function periodWords(report: UsageReport, chosen: boolean): string {
  if (!chosen) return "this week";
  return report.window.days === 1 ? "on this day" : `in these ${report.window.days} days`;
}

/**
 * The answer of a download. `message` is "" when the file saved, else the
 * words of the fault. `range` is true only when the words are a reason about
 * the range (a 422), so only then do the date inputs read as invalid.
 */
export interface UsageDownloadResult {
  message: string;
  range: boolean;
}

/**
 * The words of a download that this account may not make (a 403 or a 404).
 * A 403 means that the role changed, and a 404 means that the report is off
 * for the organisation. A reload shows the page as it is now, and the owner
 * can give the access back. Try again cannot help, so the words do not say it.
 */
export const DOWNLOAD_REFUSED_TEXT =
  "Could not download the file. The usage report is not available to this account. " +
  "Reload the page. If it still fails, ask the owner of the organisation for access.";

/**
 * Download the CSV of one range, and save the file with the name that the
 * server chose. A 422 gives the server's reason (ORG-USAGE-2d). A 403 or a 404
 * says that the report is not available, because Try again cannot help.
 */
export async function downloadUsageCsv(
  range: UsageRange,
  fetchImpl: typeof fetch = fetch,
  save: (body: Blob, filename: string) => void = saveCsv,
): Promise<UsageDownloadResult> {
  try {
    const res = await fetchImpl(usageCsvUrl(range.start, range.end), { cache: "no-store" });
    if (res.status === 422) {
      return { message: rangeRefusalText(await res.json().catch(() => null)), range: true };
    }
    if (res.status === 403 || res.status === 404) {
      return { message: DOWNLOAD_REFUSED_TEXT, range: false };
    }
    if (!res.ok) {
      return {
        // A member sees no bare HTTP code (J4), only what it means.
        message: "Could not download the file. The server may be busy or restarting. Try again.",
        range: false,
      };
    }
    const name = filenameFromDisposition(res.headers.get("content-disposition"), "usage.csv");
    save(await res.blob(), name);
    return { message: "", range: false };
  } catch {
    return { message: "Could not download the file. The connection failed. Try again.", range: false };
  }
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
        : "The server may be busy or restarting.";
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
