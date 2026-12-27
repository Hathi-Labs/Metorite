/**
 * The mail history of a mailbox, as pure decisions (WS-17 HIST-3, task 5264).
 *
 * Spec: `project-docs/specs/email_app_master_plan.md` §14.4.5b, "Two doors,
 * one dialog". Owner decision D-EM-74. The routes are HIST-2
 * (`transport/import_history.py`) and HIST-1 (`transport/import_estimate.py`).
 *
 * Two doors open one dialog: the mailbox menu of the left rail, and the
 * section "What your AI can read" in AI settings. Both draw the line of
 * `historyLine` and open `ImportOlderMailDialog`. This module decides each
 * word and each state, and the components only draw what it returns.
 *
 * ⚠️ **The gate.** HIST-2 exposes `EMAIL_HISTORY_EXTEND` one way only: the
 * extend route answers 404 while the flag is off, and also for a mailbox
 * that the member does not manage. So the UI asks that route, with the body
 * `{}` (`HISTORY_PROBE_BODY`). With the flag on and a mailbox that the member
 * manages, the route answers 422 with `ONE_START_DETAIL`, before any lock
 * and with no write. Each other answer reads as off. No second flag exists.
 *
 * ⚠️ **The estimate.** `GET .../import/estimate` counts each window from its
 * start to now, and it answers 404 while `EMAIL_SYNC_WINDOW_CHOICE` is off.
 * The dialog asks it with `since` = the current start, so the custom choice
 * of the answer is the mail that the mailbox holds now. The new history of a
 * choice is its count less that count. A 404 shows no estimate and says
 * nothing about one (§14.4.5b, "The estimate"). The size is the new count
 * times the mean size of a stored mail (the meter over the stored count).
 *
 * Fence: `mailHistory.test.ts`.
 */

import { BYTES_PER_MB, atStorageLimit } from "./storage";
import type { EmailAccount } from "./types";
import { shortDate } from "./utils";
import { productName } from "@/lib/brand";

// ── The window (the rules of `import_window.py`) ────────────────────────────

/** A month is 30 days, as the gateway counts it (`DAYS_PER_MONTH`). */
export const DAYS_PER_MONTH = 30;
/** The floor of a mailbox with no chosen window (`CEILING_DAYS`). */
export const CEILING_DAYS = 180;
/** The longest window (`MAX_WINDOW_DAYS`, D-EM-56). */
export const MAX_WINDOW_DAYS = 730;
/** The presets of the dialog (D-EM-74 adds 24 months). */
export const HISTORY_CHOICE_MONTHS: readonly number[] = [3, 6, 12, 24];
/** A window longer than this shows the warning of D-EM-56. */
export const LONG_WINDOW_DAYS = 365;
/** The client waits this long for the estimate. The route itself stops its
 *  counts at 20 s, so 25 s leaves room for the proxy. */
export const ESTIMATE_TIMEOUT_MS = 25_000;

const DAY_MS = 86_400_000;

/** The body of the gate request. It names no start, so it never writes. */
export const HISTORY_PROBE_BODY: Readonly<Record<string, never>> = Object.freeze({});
/** `ONE_START_DETAIL` of `import_history.py`, word for word. */
export const ONE_START_DETAIL = "Send months or since, and not both.";

/**
 * True when the answer to `HISTORY_PROBE_BODY` says that the extend act is on
 * for this mailbox and this member: 422 with `ONE_START_DETAIL`. A 404 is
 * the flag off, or a mailbox that the member does not manage.
 */
export function historyProbeOn(status: number | undefined, detail: unknown): boolean {
  return status === 422 && detail === ONE_START_DETAIL;
}

type WindowFields = Pick<EmailAccount, "importSince">;

/**
 * The start of the mail that the mailbox holds today: `importSince`, else
 * the floor of 180 days (`import_history.current_start`). An extend must
 * start earlier than this.
 */
export function currentStart(account: WindowFields, now: Date): Date {
  const since = account.importSince ? new Date(account.importSince) : null;
  if (since && !Number.isNaN(since.getTime())) return since;
  return new Date(now.getTime() - CEILING_DAYS * DAY_MS);
}

/** `YYYY-MM-DD` of a day in UTC, the form of `since` in both routes. */
export function isoDay(d: Date): string {
  return d.toISOString().slice(0, 10);
}

/** The start of a preset: `months * 30` days before now. */
export function presetStart(months: number, now: Date): Date {
  return new Date(now.getTime() - months * DAYS_PER_MONTH * DAY_MS);
}

/** The start of a date that the member picked, at 00:00 UTC, as the route
 *  reads it. Null for a value that is not a real day. */
export function dateStart(value: string): Date | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value.trim());
  if (!m) return null;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return isoDay(d) === value.trim() ? d : null;
}

// ── Words and numbers ───────────────────────────────────────────────────────

/** "640 MB", "2 GB", "1.5 GB". A size under 1 MB reads "less than 1 MB". */
export function formatSize(bytes: number, locale?: string): string {
  const b = Number.isFinite(bytes) && bytes > 0 ? bytes : 0;
  if (b > 0 && b < BYTES_PER_MB) return "less than 1 MB";
  const mb = b / BYTES_PER_MB;
  if (mb < 1024) return `${new Intl.NumberFormat(locale).format(Math.round(mb))} MB`;
  return `${new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(mb / 1024)} GB`;
}

/** A rough count: two figures from 100 up, so "about 4,200" and not
 *  "about 4,213". */
export function roughCount(n: number, locale?: string): string {
  const v = Math.max(0, Math.round(n));
  if (v < 100) return new Intl.NumberFormat(locale).format(v);
  const step = 10 ** (Math.floor(Math.log10(v)) - 1);
  return new Intl.NumberFormat(locale).format(Math.round(v / step) * step);
}

function mails(n: number, locale?: string): string {
  return `${new Intl.NumberFormat(locale).format(n)} ${n === 1 ? "mail" : "mails"}`;
}

/** What the stored mail of a mailbox counts: the answer of
 *  `GET .../storage/older` with `before` = now. Null before it answers. */
export interface HistoryStats {
  messages: number | null;
}

type LineFields = WindowFields & Pick<EmailAccount, "storedBytes" | "storageLimitBytes">;

/**
 * "Mail history: since 3 Jun 2026 · 4,210 mails · 640 MB of 2 GB". A part
 * with no value leaves the line: no count before the read answers, and no
 * size before the meter ran.
 */
export function historyLine(
  account: LineFields,
  stats: HistoryStats | null,
  now: Date,
  locale?: string,
): string {
  const parts = [`Mail history: since ${shortDate(currentStart(account, now), new Date(0))}`];
  if (stats && typeof stats.messages === "number") parts.push(mails(stats.messages, locale));
  const stored = account.storedBytes;
  const limit = account.storageLimitBytes;
  if (typeof stored === "number" && typeof limit === "number" && limit > 0) {
    parts.push(`${formatSize(stored, locale)} of ${formatSize(limit, locale)}`);
  }
  return parts.join(" · ");
}

/** The mean size of one stored mail, or null when it is not known. */
export function meanMailBytes(account: LineFields, stats: HistoryStats | null): number | null {
  const stored = account.storedBytes;
  const n = stats?.messages;
  if (typeof stored !== "number" || stored <= 0 || typeof n !== "number" || n <= 0) return null;
  return stored / n;
}

// ── The estimate ────────────────────────────────────────────────────────────

/** One choice of the estimate answer, as `api.ts` maps it. */
export interface EstimateChoice {
  months: number | null;
  since: string;
  messages: number | null;
}

/** The answer of the estimate route, as `api.ts` maps it. */
export interface ImportEstimate {
  maxDays: number;
  choices: EstimateChoice[];
}

/** The read of the estimate in the dialog. */
export type EstimateRead =
  /** The route answered 404: the dialog shows no count and says nothing. */
  | { kind: "none" }
  | { kind: "loading" }
  | { kind: "timeout" }
  | { kind: "failed" }
  | {
      kind: "ready";
      maxDays: number;
      /** The mail that the mailbox holds now: the custom choice of the answer. */
      base: number | null;
      /** The count of each preset, from its start to now. */
      presets: Record<number, number | null>;
    };

/** The read of a ready answer that the dialog asked with `since` = the
 *  current start. */
export function estimateReady(answer: ImportEstimate): EstimateRead {
  const presets: Record<number, number | null> = {};
  let base: number | null = null;
  for (const c of answer.choices) {
    if (c.months === null) base = c.messages;
    else presets[c.months] = c.messages;
  }
  return { kind: "ready", maxDays: answer.maxDays, base, presets };
}

/** The bound of a new start, in days back.
 *
 * - A ready estimate names it (`max_days`).
 * - `none` is the 404 of the estimate route: the window flag is off, so the
 *   bound of today holds, 180 days.
 * - While loading, and after a timeout or a failure, the bound is unknown.
 *   Every preset stays open, and the route answers 409 for one that is past
 *   its bound (F1 of the review, 2026-12-06). */
export function boundDays(read: EstimateRead): number {
  if (read.kind === "ready") return Math.min(MAX_WINDOW_DAYS, read.maxDays);
  return read.kind === "none" ? CEILING_DAYS : MAX_WINDOW_DAYS;
}

/** The count of new history from a total count to now, or null. */
function newCount(total: number | null | undefined, read: EstimateRead): number | null {
  if (read.kind !== "ready" || typeof total !== "number" || typeof read.base !== "number") return null;
  return Math.max(0, total - read.base);
}

// ── The choices of the dialog ───────────────────────────────────────────────

/** A choice: a preset of months, or the date that the member picks. */
export type HistoryChoiceKey = number | "date";

/** What the dialog draws for one choice. */
export interface HistoryChoiceView {
  key: HistoryChoiceKey;
  label: string;
  disabled: boolean;
  /** Why the choice is off, or null. */
  reason: string | null;
  /** "about 4,200 mails, about 640 MB", or a line that says why none shows.
   *  Null when the dialog says nothing about an estimate. */
  estimate: string | null;
  /** True when the estimate passes the storage limit. */
  overLimit: boolean;
  /** True when the window is longer than 12 months (D-EM-56). */
  long: boolean;
}

export const MAIL_HISTORY_COPY = {
  title: "Import older mail",
  body: (address: string) =>
    `Choose how far back ${productName()} keeps the mail of ${address}. The mail that is here stays.`,
  date: "A date",
  dateLabel: "Import mail from this date",
  already: "Already here",
  notYet: "Not available yet",
  estimating: "Estimating…",
  timeout: "The estimate took too long. You can still import.",
  failed: "No estimate right now. You can still import.",
  noCount: "No estimate for this choice",
  overLimit: (limit: string) =>
    `This passes the ${limit} limit. The import stops when the mailbox is full.`,
  long: "A longer window can use more AI credits.",
  noRules:
    "Imported older mail runs no rules until you ask. If Insights is on for this mailbox, it reads this mail too, and that can use AI credits. To sort this mail, use Process past emails.",
  processPast: "Process past emails",
  confirm: "Import older mail",
  cancel: "Cancel",
  badDate: "Pick a date inside the range.",
  started: "Older mail is coming in. The banner shows the progress.",
} as const;

type ChoiceFields = LineFields;

/**
 * The view of each choice: the four presets, then "A date".
 *
 * - A preset whose start is not earlier than the current start is off
 *   ("Already here"), because the route answers 422 for it.
 * - A preset past the bound is off ("Not available yet"), because the route
 *   answers 409 for it.
 * - Each choice that is on shows its estimate, when one is known.
 */
export function historyChoices(
  account: ChoiceFields,
  read: EstimateRead,
  stats: HistoryStats | null,
  now: Date,
  opts: { date?: string; dateCount?: number | null; locale?: string } = {},
): HistoryChoiceView[] {
  const start = currentStart(account, now);
  const bound = boundDays(read);
  const mean = meanMailBytes(account, stats);
  const views: HistoryChoiceView[] = HISTORY_CHOICE_MONTHS.map((months) => {
    const s = presetStart(months, now);
    const days = months * DAYS_PER_MONTH;
    const reason = s.getTime() >= start.getTime()
      ? MAIL_HISTORY_COPY.already
      : days > bound
        ? MAIL_HISTORY_COPY.notYet
        : null;
    const est = reason ? { estimate: null, overLimit: false } : estimateOf(read, read.kind === "ready" ? read.presets[months] : null, account, mean, opts.locale);
    return {
      key: months,
      label: months === 1 ? "1 month" : `${months} months`,
      disabled: reason !== null,
      reason,
      ...est,
      long: days > LONG_WINDOW_DAYS,
    };
  });
  const range = dateRange(account, read, now);
  const dateDay = opts.date ? dateStart(opts.date) : null;
  const dateOk = dateDay !== null && opts.date! >= range.min && opts.date! <= range.max;
  const dateEst = dateOk && opts.dateCount !== undefined
    ? estimateOf(read, opts.dateCount, account, mean, opts.locale)
    : { estimate: null, overLimit: false };
  views.push({
    key: "date",
    label: MAIL_HISTORY_COPY.date,
    disabled: range.min > range.max,
    reason: range.min > range.max ? MAIL_HISTORY_COPY.notYet : null,
    ...dateEst,
    long: dateOk && (now.getTime() - dateDay!.getTime()) / DAY_MS > LONG_WINDOW_DAYS,
  });
  return views;
}

function estimateOf(
  read: EstimateRead,
  total: number | null | undefined,
  account: ChoiceFields,
  mean: number | null,
  locale?: string,
): { estimate: string | null; overLimit: boolean } {
  if (read.kind === "none") return { estimate: null, overLimit: false };
  if (read.kind === "loading") return { estimate: MAIL_HISTORY_COPY.estimating, overLimit: false };
  if (read.kind === "timeout") return { estimate: MAIL_HISTORY_COPY.timeout, overLimit: false };
  if (read.kind === "failed") return { estimate: MAIL_HISTORY_COPY.failed, overLimit: false };
  const n = newCount(total, read);
  if (n === null) return { estimate: MAIL_HISTORY_COPY.noCount, overLimit: false };
  const parts = [`about ${roughCount(n, locale)} ${n === 1 ? "mail" : "mails"}`];
  let overLimit = false;
  if (mean !== null) {
    const bytes = n * mean;
    parts.push(`about ${formatSize(bytes, locale)}`);
    const stored = account.storedBytes ?? 0;
    const limit = account.storageLimitBytes;
    overLimit = typeof limit === "number" && limit > 0 && stored + bytes > limit;
  }
  return { estimate: parts.join(", "), overLimit };
}

/** The days a member may pick, as `YYYY-MM-DD` in UTC: from the bound up to
 *  the day before the current start. `min > max` means none. */
export function dateRange(account: WindowFields, read: EstimateRead, now: Date): { min: string; max: string } {
  const start = currentStart(account, now);
  const min = isoDay(new Date(now.getTime() - boundDays(read) * DAY_MS));
  const max = isoDay(new Date(start.getTime() - DAY_MS));
  return { min, max };
}

/** The choice the dialog selects when it opens: the first that is on. */
export function firstOpenChoice(views: ReadonlyArray<HistoryChoiceView>): HistoryChoiceKey | null {
  return views.find((v) => !v.disabled && v.key !== "date")?.key ?? null;
}

/** The body of the extend, or null when the choice cannot go. */
export function extendBody(
  key: HistoryChoiceKey | null,
  date: string,
  range: { min: string; max: string },
): { months: number } | { since: string } | null {
  if (key === null) return null;
  if (key !== "date") return { months: key };
  const d = dateStart(date);
  if (!d || date < range.min || date > range.max) return null;
  return { since: date };
}

/** The limit of the line "passes the limit", in words: "2 GB". */
export function limitWords(account: Pick<EmailAccount, "storageLimitBytes">, locale?: string): string {
  const limit = account.storageLimitBytes;
  return typeof limit === "number" && limit > 0 ? formatSize(limit, locale) : "storage";
}

// ── The run in the sync banner ──────────────────────────────────────────────

/** The phase of a run of older mail (HIST-2). */
export const HISTORY_PHASE = "history";

/** True while the run of older mail of a mailbox is open. */
export function historyRunning(account: Pick<EmailAccount, "importPhase">): boolean {
  return account.importPhase === HISTORY_PHASE;
}

/** How a run ended. */
export type HistoryEndKind = "done" | "stopped" | "limit";

/** The words of each end. */
export const HISTORY_END_LINES: Record<HistoryEndKind, string> = {
  done: "Older mail is imported",
  stopped: "You stopped the import of older mail",
  limit: "The import of older mail stopped at the storage limit",
};

/** The link of an end row. */
export const HISTORY_STORAGE_LINK = "Storage settings";
/** The button of a running row. */
export const HISTORY_STOP = "Stop";

/**
 * The runs that ended between two reads of the account list. A run ends
 * when its phase leaves `history`. The member's Stop wins, then the limit
 * (the meter is at or over it), else the run read down to its date.
 */
export function historyEnds<A extends Pick<EmailAccount, "id" | "importPhase" | "storedBytes" | "storageLimitBytes">>(
  before: ReadonlyArray<Pick<EmailAccount, "id" | "importPhase">>,
  after: ReadonlyArray<A>,
  stopped: ReadonlySet<string>,
): { account: A; kind: HistoryEndKind }[] {
  const was = new Set(before.filter(historyRunning).map((a) => a.id));
  const out: { account: A; kind: HistoryEndKind }[] = [];
  for (const a of after) {
    if (!was.has(a.id) || historyRunning(a)) continue;
    const kind: HistoryEndKind = stopped.has(a.id) ? "stopped" : atStorageLimit(a) ? "limit" : "done";
    out.push({ account: a, kind });
  }
  return out;
}
