// ── The targets of the CRM (CRX rung 9c, task 6151) ────────────────────────
//
// Spec: crm_complete.md §15 9c. "Are we on plan?" has no answer, so a CRM
// admin sets a won amount for a month or a quarter, for the company or one
// owner, in CRM settings → Targets (`components/TargetsCard.tsx`). The CRM
// Home shows "62% of target" and the Owners report shows one column.
//
// ⚠️ This file computes no number. The server sends the won side of each line,
// with the rule of Win/loss, and the percent. It decides who reads a line too:
// a member reads the company line and their own, and an admin reads each one.
// This file holds the calls, the words, the Undo of a write and the tiles.
// Each rule is pure, so a test drives it with no browser.
//
// Fence: `components/crmTargets.test.ts`.

import { invalidate } from "@/lib/dataCache";
import type { ActionSpec } from "@/lib/useAction";

import { CrmError, call } from "./api";
import type { CrmOwner } from "./filterBar";
import type { DealPipeline } from "./types";
import { keepInScope } from "./undoScope";

export type TargetPeriod = "month" | "quarter";

/** Won deals of a line in another currency. They add nothing to the percent. */
export type WonApart = { currency: string; amount: number; deals: number };

export type TargetLine = {
  id: string;
  /** Null: the company. */
  owner_email: string | null;
  owner_name?: string | null;
  /** Null: each deal pipeline. */
  pipeline_id: string | null;
  pipeline_name?: string | null;
  currency: string;
  amount: number;
  won_amount: number;
  won_deals: number;
  /** Whole percent, rounded down by the server. */
  percent: number;
  apart: WonApart[];
};

/** The body of `GET /crm/targets` and of `PUT /crm/targets`. */
export type TargetsBody = {
  period: TargetPeriod;
  /** The first and the last day of the period, `YYYY-MM-DD`. */
  start: string;
  end: string;
  zone: string;
  today: string;
  /** True for a CRM admin, who may set a target. */
  can_edit: boolean;
  /** The lines that the caller reads. Empty: no target in this period. */
  lines: TargetLine[];
  /** A write only: the Change history row that it logged. None: nothing changed. */
  change_id?: string | null;
  /** A write only: what the server did, for the Undo label. */
  action?: TargetAction | null;
};

/** What one write did: `create` set a target, `change` changed it, `delete` cleared it. */
export type TargetAction = "create" | "change" | "delete";

/**
 * The read of this month for the column of "By owner" (`useMonthTargets`).
 * `body` is null until the first read lands. `error` holds the words of a
 * failed read, and `retry` reads again.
 */
export type MonthTargets = {
  body: TargetsBody | null;
  loading: boolean;
  error: string | null;
  retry: () => void;
};

/** The `targets` key of `GET /crm/home`: the company and the member's own lines. */
export type HomeTargets = {
  month_start: string;
  quarter_start: string;
  month: TargetLine[];
  quarter: TargetLine[];
};

/** The money formatter of the page: `useCompactMoney()`. */
export type Money = (amount: number | null | undefined, currency?: string) => string;

// ── The calls ──────────────────────────────────────────────────────────────

/** The cache key of one read. `start` empty: the period of today. */
export function targetsKey(period: TargetPeriod, start: string | null): string {
  return `crm:targets:${period}:${start ?? "now"}`;
}

export function readTargets(period: TargetPeriod, start: string | null): Promise<TargetsBody> {
  const day = start ? `&start=${encodeURIComponent(start)}` : "";
  return call<TargetsBody>(`/targets?period=${period}${day}`);
}

/** One key of a target: the period, the owner, the pipeline and the currency. */
export type TargetKey = {
  period: TargetPeriod;
  start: string;
  owner_email: string | null;
  pipeline_id: string | null;
  currency: string;
};

/**
 * Set, change or clear one target. `null` clears it. `expect` is the amount
 * that the screen read (null: no target). When the server holds another
 * amount, it changes nothing and answers 409 `changed_since`. It wakes each
 * CRM read.
 */
export async function putTarget(
  key: TargetKey,
  amount: number | null,
  expect: number | null,
): Promise<TargetsBody> {
  try {
    return await call<TargetsBody>("/targets", {
      method: "PUT",
      body: JSON.stringify({ ...key, amount, expect }),
    });
  } finally {
    invalidate("crm:");
  }
}

/**
 * The Undo of one write: the one Undo of the Change history, for a row of
 * the targets only (`POST /crm/targets/{id}/undo`). A newer change of the
 * target is 409 `changed_since`, in words. A row that is undone already is
 * done: an Undo entry must be safe to run twice (`useAction` rule 6).
 */
export async function undoTarget(changeId: string): Promise<void> {
  try {
    await call(`/targets/${encodeURIComponent(changeId)}/undo`, { method: "POST" });
  } catch (err) {
    if (!(err instanceof CrmError && err.code === "already_undone")) throw err;
  } finally {
    invalidate("crm:");
  }
}

// ── The words ──────────────────────────────────────────────────────────────

export const TARGETS_TITLE = "Targets";
export const TARGETS_NOTE =
  "A won amount for a month or a quarter, for the company or for one owner. Each member sees the company target and their own. An admin sees each target.";
export const NO_TARGET = "No target";
export const NO_TARGETS =
  "No target in this period. Set one below, and the CRM Home shows how far the team is.";
export const SET_LABEL = "Set target";
export const CLEAR_LABEL = "Clear";
export const COMPANY = "Company";
export const ALL_PIPELINES = "All pipelines";
export const HIDDEN_TIP = "Only a CRM admin sees the target of another person.";
/** The first words under "By owner" when the read of the targets failed. */
export const TARGETS_FAILED = "The targets did not load.";
export const PERIOD_OPTIONS: ReadonlyArray<{ value: TargetPeriod; label: string }> = [
  { value: "month", label: "Month" },
  { value: "quarter", label: "Quarter" },
];

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

/** "December 2026" or "Q4 2026", from the first day of the period. */
export function periodLabel(period: TargetPeriod, start: string): string {
  const [year, month] = start.split("-").map(Number);
  if (!year || !month) return start;
  return period === "month" ? `${MONTHS[month - 1]} ${year}` : `Q${Math.floor((month - 1) / 3) + 1} ${year}`;
}

/** "this month" or "this quarter". */
export function periodWords(period: TargetPeriod): string {
  return period === "month" ? "this month" : "this quarter";
}

/** The first day of the period before or after the one that starts on `start`. */
export function shiftPeriod(period: TargetPeriod, start: string, step: -1 | 1): string {
  const [year, month] = start.split("-").map(Number);
  const index = year * 12 + (month - 1) + step * (period === "month" ? 1 : 3);
  const y = Math.floor(index / 12);
  const m = (index % 12) + 1;
  return `${y}-${String(m).padStart(2, "0")}-01`;
}

/** Who a line is for: "Company", or the name of the owner. */
export function whoText(line: Pick<TargetLine, "owner_email" | "owner_name">): string {
  if (!line.owner_email) return COMPANY;
  return line.owner_name?.trim() || line.owner_email;
}

export function pipelineText(line: Pick<TargetLine, "pipeline_id" | "pipeline_name">): string {
  return line.pipeline_id ? line.pipeline_name || "One pipeline" : ALL_PIPELINES;
}

/** "62% of target, ₹3.1 L of ₹5 L". The numbers are the server's. */
export function targetSentence(line: TargetLine, money: Money): string {
  return `${line.percent}% of target, ${money(line.won_amount, line.currency)} of ${money(line.amount, line.currency)}`;
}

/** "USD 5.3K and EUR 70": the wins in other currencies, or null. */
function apartWords(line: Pick<TargetLine, "apart">, money: Money): string | null {
  if (line.apart.length === 0) return null;
  return line.apart.map((a) => money(a.amount, a.currency)).join(" and ");
}

/** "Also won USD 5.3K, not counted.", or null. A sum never adds two currencies. */
export function apartText(line: Pick<TargetLine, "apart">, money: Money): string | null {
  const words = apartWords(line, money);
  return words ? `Also won ${words}, not counted.` : null;
}

/** "4 won deals" or "1 won deal". */
export function wonDealsText(count: number): string {
  return `${count.toLocaleString("en-US")} won ${count === 1 ? "deal" : "deals"}`;
}

// ── The CRM Home ───────────────────────────────────────────────────────────

/**
 * The words of the targets in the sentence of the CRM Home, or null with no
 * `targets` key (the flag is off), so the Home is the one of before. The
 * server sends the company line and the member's own line only, for each
 * pipeline. The number tiles stay four (`HOME_LIMITS.numbers`).
 *
 * The company line of this month, else of this quarter: "62% of target, ₹3.1 L
 * of ₹5 L, this month." With no company line: "No target this month.", never
 * 0%. Then the member's own line, when there is one: "Yours: 0% of ₹2 L, this
 * month." The wins of a line in another currency follow it in words: "Also won
 * USD 5.3K, not counted."
 */
export function homeTargetWords(targets: HomeTargets | undefined, money: Money): string | null {
  if (!targets) return null;
  const pick = (mine: boolean): { line: TargetLine; period: TargetPeriod } | null => {
    const of = (lines: TargetLine[]) => lines.find((l) => Boolean(l.owner_email) === mine) ?? null;
    const month = of(targets.month);
    if (month) return { line: month, period: "month" };
    const quarter = of(targets.quarter);
    return quarter ? { line: quarter, period: "quarter" } : null;
  };
  const company = pick(false);
  const words = [
    company
      ? `${targetSentence(company.line, money)}, ${periodWords(company.period)}.`
      : `${NO_TARGET} ${periodWords("month")}.`,
  ];
  const companyApart = company && apartText(company.line, money);
  if (companyApart) words.push(companyApart);
  const mine = pick(true);
  if (mine) {
    words.push(`Yours: ${mine.line.percent}% of ${money(mine.line.amount, mine.line.currency)}, ${periodWords(mine.period)}.`);
    const mineApart = apartWords(mine.line, money);
    if (mineApart) words.push(`You also won ${mineApart}, not counted.`);
  }
  return words.join(" ");
}

// ── The Owners report ──────────────────────────────────────────────────────

/**
 * The cell of one owner in the "Target, this month" column, or null for no
 * cell. `note` is a second line: the wins in other currencies.
 */
export type OwnerTargetCell = { text: string; title?: string; note?: string; percent: number | null };

/** The tip of an owner whose targets are each of one pipeline. */
export const ONE_PIPELINE_TIP =
  "This column shows the target of all pipelines. Open CRM settings, then Targets, to see the target of one pipeline.";

/**
 * The target of one owner row of "By owner": the line of all pipelines in the
 * currency of the row, else in another currency. With only a line of one
 * pipeline: "Only for Sales", with a tip. "No target" when the caller may read
 * the line and there is none. "—" when only an admin may read it. The
 * unassigned row has no target.
 */
export function ownerTargetCell(
  body: TargetsBody | null,
  ownerEmail: string | null,
  currency: string,
  me: string | null,
  money: Money,
): OwnerTargetCell | null {
  const owner = (ownerEmail ?? "").trim().toLowerCase();
  if (!body || !owner) return null;
  const mine = body.lines.filter((l) => l.owner_email === owner);
  const lines = mine.filter((l) => l.pipeline_id === null);
  const line = lines.find((l) => l.currency === currency) ?? lines[0];
  if (line) {
    const cell: OwnerTargetCell = { text: `${line.percent}% of ${money(line.amount, line.currency)}`, percent: line.percent };
    const note = apartWords(line, money);
    if (note) cell.note = `${note} not counted`;
    return cell;
  }
  const names = [...new Set(mine.map((l) => l.pipeline_name || "one pipeline"))];
  if (names.length > 0) {
    const text = names.length > 2 ? `Only for ${names.length} pipelines` : `Only for ${names.join(" and ")}`;
    return { text, title: ONE_PIPELINE_TIP, percent: null };
  }
  if (body.can_edit || owner === (me ?? "").trim().toLowerCase()) return { text: NO_TARGET, percent: null };
  return { text: "—", title: HIDDEN_TIP, percent: null };
}

// ── The settings card ──────────────────────────────────────────────────────

/** "Company", then each active member. The value of the company is "". */
export function whoOptions(owners: ReadonlyArray<CrmOwner> | null): Array<{ value: string; label: string }> {
  const seen = new Set<string>();
  const out = [{ value: "", label: COMPANY }];
  for (const owner of owners ?? []) {
    const key = owner.email.trim().toLowerCase();
    if (!owner.member || !key || seen.has(key)) continue;
    seen.add(key);
    out.push({ value: key, label: owner.name?.trim() || owner.email });
  }
  return out;
}

/** "All pipelines", then each deal pipeline. The value of all is "". */
export function pipelineOptions(pipelines: ReadonlyArray<DealPipeline> | null): Array<{ value: string; label: string }> {
  const deal = (pipelines ?? []).filter((p) => (p.kind ?? "deal") === "deal");
  return [{ value: "", label: ALL_PIPELINES }, ...deal.map((p) => ({ value: p.id, label: p.name }))];
}

/**
 * The amount that a member typed, as a number of 2 places at most. "" is
 * null, which clears. Anything else that is not such a number is "bad".
 */
export function parseAmount(raw: string): number | null | "bad" {
  const text = raw.replace(/[\s,_]/g, "");
  if (text === "") return null;
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return "bad";
  const value = Number(text);
  return Number.isFinite(value) ? value : "bad";
}

export const AMOUNT_HINT = "Type an amount of 0 or more, such as 500000. Leave it empty to clear the target.";

/** The key of a line, for a change of its amount. */
export function keyOf(body: Pick<TargetsBody, "period" | "start">, line: TargetLine): TargetKey {
  return {
    period: body.period,
    start: body.start,
    owner_email: line.owner_email,
    pipeline_id: line.pipeline_id,
    currency: line.currency,
  };
}

/** The words of one key, for the Undo label. */
function keyWords(key: TargetKey, who: string): string {
  return `the target of ${periodLabel(key.period, key.start)} for ${who}`;
}

/** The verb of the Undo label, from what the server did. */
const VERBS: Record<TargetAction, string> = { create: "set", change: "changed", delete: "cleared" };

/** The two calls of one write and its Undo. Tests pass fakes. */
export type TargetCalls = { put: typeof putTarget; undo: typeof undoTarget };
export const TARGET_CALLS: TargetCalls = { put: putTarget, undo: undoTarget };

/**
 * Set a target to `amount` (null or 0 clears it). The write sends `before`,
 * the amount that the screen read, so a newer change by another admin is 409
 * and changes nothing. The label of the Undo says what the server did. A write
 * that changed nothing offers no Undo.
 *
 * Undo is the one Undo of the Change history, for the row that the write
 * logged. So a newer change of the target refuses it in words, and a cleared
 * target comes back with its id. Redo writes `amount` again, with `before` as
 * the amount that it expects, and the next Undo takes the row of the redo.
 */
export function setSpec(
  calls: TargetCalls,
  key: TargetKey,
  amount: number | null,
  before: number | null,
  who: string,
): ActionSpec<TargetsBody> {
  return keepInScope<TargetsBody>({
    write: () => calls.put(key, amount, before),
    undo: (done) => {
      if (!done?.change_id || !done.action) return null;
      let row = done.change_id;
      return {
        label: `${VERBS[done.action]} ${keyWords(key, who)}`,
        undo: () => calls.undo(row),
        redo: async () => {
          const again = await calls.put(key, amount, before);
          if (again.change_id) row = again.change_id;
        },
      };
    },
    failure: "Could not save the target. Try again.",
  });
}
