// ── Display formatting — pure, so it is testable and shared ───────────────
//
// Every number and instant this app renders goes through here. Fracktal sells
// in INR only (specs/crm_app.md §1 non-goals: a `currency` column exists so
// multi-currency is additive later), which is why the money helpers take the
// currency rather than assuming it — the assumption belongs in the data, not
// in the formatter.

import { compactNumber } from "@/lib/numberFormat.mjs";

/**
 * ₹1,20,000 — the Indian digit grouping, not the western one.
 *
 * `Intl` with `en-IN` produces lakh/crore grouping natively; hand-rolling it
 * is the classic place a CRM shows ₹120,000 to a team that reads ₹1,20,000.
 */
export function money(
  amount: number | null | undefined,
  currency = "INR",
  /** True shows the decimals that the amount has. An approval card must not round what it saves. */
  exact = false,
): string {
  if (amount === null || amount === undefined || Number.isNaN(amount)) return "—";
  const code = (currency || "").trim().toUpperCase() || "INR";
  const digits = exact && !Number.isInteger(amount) ? 2 : 0;
  try {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: code,
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(amount);
  } catch {
    // The gateway keeps a free text code, and Intl throws a RangeError for
    // one that is not three letters ("US", "RUPEES"). A bad code on any deal
    // must not blank the board, so the code is printed as it is.
    return `${code} ${new Intl.NumberFormat("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(amount)}`;
  }
}

/**
 * A lane header's total: ₹12.4 L / ₹3.2 Cr, because a kanban column is 220px
 * wide and "₹1,24,00,000" wraps.
 *
 * The digits come from `compactNumber`, the product's ONE short-number
 * formatter (`lib/numberFormat.mjs`), which the charts use too. `system`
 * defaults to "indian", the default of every org. The CRM screens do not
 * pass the member's preference yet.
 */
export function compactMoney(
  amount: number | null | undefined,
  currency = "INR",
  system: "indian" | "international" = "indian",
): string {
  if (amount === null || amount === undefined || Number.isNaN(amount)) return "—";
  const code = (currency || "").trim().toUpperCase();
  const symbol = code === "INR" || !code ? "₹" : `${code} `;
  // Whole rupees below a thousand, as before: a lane total is never ₹600.45.
  const abs = Math.abs(amount) < 1e3 ? Math.round(Math.abs(amount)) : Math.abs(amount);
  const sign = amount < 0 ? "-" : "";
  return `${sign}${symbol}${compactNumber(abs, system)}`;
}

/**
 * How long a deal has sat where it is (§3.4's stage-age clock).
 *
 * Returns null rather than "0d" when there is no timestamp: zero days is a
 * measurement and "we were never told" is not one — the same rule the
 * gateway's `_dwell_seconds` follows.
 */
export function stageAgeDays(
  since: string | null | undefined,
  now: Date = new Date()
): number | null {
  if (!since) return null;
  const at = new Date(since);
  if (Number.isNaN(at.getTime())) return null;
  const days = Math.floor((now.getTime() - at.getTime()) / 86_400_000);
  return days < 0 ? 0 : days;
}

/** "today" / "3d" / "5w" — a card badge, not a sentence. */
export function stageAgeLabel(
  since: string | null | undefined,
  now: Date = new Date()
): string {
  const days = stageAgeDays(since, now);
  if (days === null) return "—";
  if (days === 0) return "today";
  if (days < 7) return `${days}d`;
  if (days < 60) return `${Math.floor(days / 7)}w`;
  return `${Math.floor(days / 30)}mo`;
}

/** "sat in Proposal for 11 days" — the part of a timeline a human reads. */
export function dwellLabel(seconds: number | null | undefined): string | null {
  if (seconds === null || seconds === undefined) return null;
  if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))} min`;
  if (seconds < 86_400) return `${Math.round(seconds / 3600)} hr`;
  const days = Math.round(seconds / 86_400);
  return days === 1 ? "1 day" : `${days} days`;
}

/** A short absolute date — CRM history is scanned, not read line by line. */
export function shortDate(value: string | null | undefined): string {
  if (!value) return "—";
  const at = new Date(value);
  if (Number.isNaN(at.getTime())) return "—";
  return at.toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: at.getFullYear() === new Date().getFullYear() ? undefined : "numeric",
  });
}

export function dateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const at = new Date(value);
  if (Number.isNaN(at.getTime())) return "—";
  return `${shortDate(value)}, ${at.toLocaleTimeString("en-IN", {
    hour: "numeric",
    minute: "2-digit",
  })}`;
}

/** The bit of an email address a card has room for. */
export function shortEmail(email: string | null | undefined): string {
  if (!email) return "—";
  return email.split("@")[0] || email;
}

/**
 * A person's name from an address (CRM clean-up 1c): "asha.rao@x.in" reads
 * "Asha Rao". One person has one name on the list, the board, the record and
 * the report. A name part that already holds a capital stays as it is. The
 * full address belongs in a tooltip, never in the cell.
 */
export function nameFromEmail(email: string | null | undefined): string {
  const local = (email ?? "").trim().split("@")[0] ?? "";
  const words = local.split(/[._\-+]+/).filter(Boolean);
  if (words.length === 0) return "—";
  return words.map((w) => (/[A-Z]/.test(w) ? w : w[0]!.toUpperCase() + w.slice(1))).join(" ");
}

/** Two letters for an avatar chip; never blank, never longer. */
export function initials(...parts: (string | null | undefined)[]): string {
  const letters = parts
    .map((p) => (p || "").trim())
    .filter(Boolean)
    .map((p) => p[0]!.toUpperCase());
  return letters.slice(0, 2).join("") || "?";
}

/**
 * The day an activity falls on, as days from the member's local today:
 * -1 is yesterday, 0 is today, 1 is tomorrow. Null for no date.
 *
 * ONE day rule for the CRM (crm_platform.md §19.7). A task's `due_at` holds a
 * date at 00:00 UTC, because the Zoho sync and the composer both write it so.
 * So for `allDay` the rule reads the UTC date of `at`. For a call or a
 * meeting it reads the local date. Either one is compared with the local
 * date of `now`. A compare of instants calls a task due today "overdue" in
 * India for the whole day, since 00:00 UTC is 05:30 there.
 */
export function dueDay(
  at: string | null | undefined,
  allDay: boolean,
  now: Date = new Date()
): number | null {
  if (!at) return null;
  const when = new Date(at);
  if (Number.isNaN(when.getTime())) return null;
  const day = allDay
    ? Date.UTC(when.getUTCFullYear(), when.getUTCMonth(), when.getUTCDate())
    : Date.UTC(when.getFullYear(), when.getMonth(), when.getDate());
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((day - today) / 86_400_000);
}
