// Which tier and which vendor model served each call of one customer (task 156).
//
// 🔴 A model keeps its whole id. The same model of two vendors has one short
// name, and this page is here to tell the vendors apart.
//
// ⚠️ Pure functions only. `calls.test.ts` is the fence.

import { KIND_LABEL, type ModelKind } from "./contract";
import { formatCredits, formatUsd } from "./format";
import { moduleWords } from "./peopleUse";
import { consoleQuery, type UsageRange } from "./range";
import { tierName } from "./tierTable";

export type CallTotal = { key: string | null; calls: number; credits: string; costUsd: string | null };

export type Call = {
  id: string;
  at: string;
  tier: string | null;
  model: string | null;
  task: string | null;
  rank: number | null;
  module: string | null;
  credits: string;
  costUsd: string | null;
  costSource: string | null;
  byok: boolean;
  inputTokens: number;
  outputTokens: number;
  cachedTokens: number;
  quantity: string | null;
  unit: string | null;
};

export type Calls = {
  /** Null on a later page: the Console counts the period once. */
  tiers: CallTotal[] | null;
  models: CallTotal[] | null;
  calls: Call[];
  nextCursor: string | null;
};

/** What the list shows. The URL holds it. */
export type CallFilter = { tier: string; model: string; cursor: string };

type Params = Record<string, string | string[] | undefined>;

export function filterFrom(sp: Params): CallFilter {
  const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v)?.trim() ?? "";
  return { tier: one(sp.tier), model: one(sp.model), cursor: one(sp.cursor) };
}

const filled = (o: Record<string, string>) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== ""));

/** The query that the Console takes. */
export const callsQuery = (range: UsageRange, f: CallFilter): string =>
  [consoleQuery(range), new URLSearchParams(filled(f)).toString()].filter(Boolean).join("&");

/** The address of the tab with a filter. A new filter starts at the newest call. */
export function callsHref(slug: string, range: UsageRange, f: Partial<CallFilter>): string {
  const period: Record<string, string> =
    range.key === "30d" ? {} : { range: range.key, ...(range.key === "custom" ? { from: range.from ?? "", to: range.to ?? "" } : {}) };
  return `/customers/${encodeURIComponent(slug)}?${new URLSearchParams(filled({ tab: "calls", ...period, ...f }))}`;
}

const isTotals = (v: unknown): boolean =>
  v === null || (Array.isArray(v) && v.every((t) => t && (t.key === null || typeof t.key === "string") && typeof t.calls === "number"));

/** The answer, or null when it is not one. */
export function readCalls(body: unknown): Calls | null {
  const b = body as Partial<Calls> | null;
  if (!b || !Array.isArray(b.calls) || !isTotals(b.tiers) || !isTotals(b.models)) return null;
  if (!b.calls.every((c) => c && typeof c.id === "string" && typeof c.at === "string")) return null;
  return b as Calls;
}

export const NOT_RECORDED = "Not recorded";

export const tierWords = (slug: string | null): string => (slug ? tierName({ slug, label: slug }) : NOT_RECORDED);
export const modelWords = (id: string | null): string => id || NOT_RECORDED;

/** "Backup 1" when the first model of the tier did not serve the call. */
export const backupWords = (rank: number | null): string | null => (rank !== null && rank > 1 ? `Backup ${rank - 1}` : null);

/** The share of all calls, such as "12%". A small share is not "0%". */
export function shareWords(calls: number, all: number): string {
  const pct = all > 0 ? (calls / all) * 100 : 0;
  return pct > 0 && pct < 1 ? "<1%" : `${Math.round(pct)}%`;
}

const count = (n: number): string => n.toLocaleString("en-IN");

/** The words of one call, for its panel. */
export function callFacts(c: Call): [string, string][] {
  const job = c.task ? (KIND_LABEL[c.task as ModelKind] ?? c.task) : NOT_RECORDED;
  return [
    ["Tier", tierWords(c.tier)],
    ["Vendor model", modelWords(c.model)],
    ["Served by", c.rank === null ? NOT_RECORDED : (backupWords(c.rank) ?? "First model")],
    ["Job", job],
    ["App", moduleWords(c.module)],
    ["Credits", formatCredits(c.credits)],
    ["Our cost", c.costUsd === null ? NOT_RECORDED : `${formatUsd(c.costUsd)}${c.costSource === "computed" ? ", estimate" : ""}`],
    ...(c.byok ? ([["Key", "The customer's own"]] as [string, string][]) : []),
    ["Input tokens", c.cachedTokens > 0 ? `${count(c.inputTokens)}, ${count(c.cachedTokens)} cached` : count(c.inputTokens)],
    ["Output tokens", count(c.outputTokens)],
    ...(c.quantity !== null && c.unit && c.unit !== "tokens"
      ? ([["Amount", `${formatCredits(c.quantity)} ${c.unit}`]] as [string, string][])
      : []),
  ];
}
