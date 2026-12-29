// The clean start (OPC-8, task 7048): put a list of customers on a free trial
// with a given balance. The Console holds each rule. This file holds what the
// page says.
//
// ⚠️ Pure functions only. `cleanStart.test.ts` is the fence.

import { formatDay } from "./format";
import { statusWords } from "./lifecycle";
import { formatCr } from "./money";

export type Side = {
  status: string;
  subscription_status: string | null;
  trial_ends_at: string | null;
  provider: string | null;
  current_period_end: string | null;
  counts_from: string | null;
  balance: string;
  lots_left: string;
};

export type StartRow = {
  slug: string;
  outcome: "would_change" | "changed" | "already_done" | "skipped" | "failed";
  why: string | null;
  before: Side | null;
  after: Side | null;
};

export type StartAnswer = { run: string; dry_run: boolean; rows: StartRow[] };

export type StartForm = {
  slugs: string[];
  ends: string;
  from: string;
  credits: string;
  reason: string;
  suspended: boolean;
  paid: boolean;
};

export const CREDITS_MAX = 100_000;
/** The Console takes at most this many customers in one run. */
export const LIST_MAX = 200;

/** Why the form cannot go yet, or null. */
export function startBlocked(f: StartForm, today: string): string | null {
  if (f.slugs.length === 0) return "Pick a customer";
  if (f.slugs.length > LIST_MAX) return `At most ${LIST_MAX} customers`;
  if (!f.ends || f.ends <= today) return "Pick a later end date";
  if (!/^\d+$/.test(f.credits.trim()) || Number(f.credits) > CREDITS_MAX) return "Check the credits";
  if (!f.reason.trim()) return "Give a reason";
  return null;
}

/** The name of the run, from its own values.
 *
 * 🔴 The Console changes no customer twice for one name. So a second click, a
 * reload or a retry on the same day gives no credits again. ⚠️ On a later day the
 * start day changes, so it is a new run, and the preview says "Will change". */
export function runName(f: Pick<StartForm, "ends" | "from" | "credits">): string {
  return `${f.from}-to-${f.ends}-${Number(f.credits)}`;
}

export function startBody(f: StartForm, dryRun: boolean): Record<string, unknown> {
  return {
    org_slugs: f.slugs,
    run: runName(f),
    credits: Number(f.credits),
    trial_ends_on: f.ends,
    counts_from: f.from,
    reason: f.reason.trim(),
    include_suspended: f.suspended,
    include_paid: f.paid,
    dry_run: dryRun,
  };
}

const WHY: Record<string, string> = {
  suspended: "Suspended. Needs its tick",
  closed: "Closed. Left alone",
  paid_online: "Paid online. Needs its tick",
  not_found: "Not found",
  error: "Failed. Nothing changed",
};

export function resultWords(r: StartRow): { text: string; tone: "ok" | "warn" | "danger" | "muted" } {
  switch (r.outcome) {
    case "would_change":
      return { text: "Will change", tone: "ok" };
    case "changed":
      return { text: "Changed", tone: "ok" };
    case "already_done":
      return { text: "Done before", tone: "muted" };
    case "failed":
      return { text: WHY.error, tone: "danger" };
    default:
      return { text: WHY[r.why ?? ""] ?? "Left alone", tone: "warn" };
  }
}

const PAYER: Record<string, string> = { razorpay: "Razorpay", manual: "Bank" };

/** The cells of one row. The two sides are equal when nothing changes. */
export function startCells(r: StartRow, now: Date): { status: string; credits: string; ends: string; paid: string } | null {
  if (!r.before || !r.after) return null;
  const to = (a: string, b: string) => (a === b ? a : `${a} → ${b}`);
  const day = (iso: string | null) => (iso ? formatDay(iso, now) : "None");
  const status = (st: string) => statusWords({ slug: r.slug, status: st });
  const credits = (n: string) => formatCr(Number(n));
  return {
    status: to(status(r.before.status), status(r.after.status)),
    credits: to(credits(r.before.balance), credits(r.after.balance)),
    ends: to(day(r.before.trial_ends_at), day(r.after.trial_ends_at)),
    paid: r.before.current_period_end
      ? `${day(r.before.current_period_end)}, ${PAYER[r.before.provider ?? ""] ?? "not known"}`
      : r.before.provider
        ? (PAYER[r.before.provider] ?? r.before.provider)
        : "None",
  };
}

/** The line after the real run. A failure is never under a green line. */
export function finishedWords(rows: StartRow[]): { text: string; tone: "ok" | "danger" } {
  const n = (o: StartRow["outcome"]) => rows.filter((r) => r.outcome === o).length;
  const failed = n("failed");
  return failed
    ? { text: `${n("changed")} changed, ${failed} failed. Preview again for the rest.`, tone: "danger" }
    : { text: `${n("changed")} changed. Each row shows its result.`, tone: "ok" };
}

/** How many customers the real run changes. */
export const willChange = (rows: StartRow[]): number => rows.filter((r) => r.outcome === "would_change").length;
