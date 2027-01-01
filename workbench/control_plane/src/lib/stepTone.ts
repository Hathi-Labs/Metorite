/**
 * How loud a failed step of the trail is (task 6982).
 *
 * A failed call read red also when the assistant tried again at once and it worked. Red now means
 * one thing: the turn ended, and this work did not get done. Two calmer looks stand before it.
 *
 *   * `retried`: a later call did the same work, and it worked.
 *   * `open`: the turn still runs, so the assistant can still try again.
 *
 * The rule leans to red. A failed send to one person, then a good send to another person, is no
 * retry. So an act counts as retried only when a later call holds the same arguments. A read or a
 * search may change its words and its page, but not what it reads. A Python script of the chat runs
 * in a closed sandbox, so a later script that worked replaces one that failed.
 */
import type { ToolEvent } from "@/components/MarkdownMessage";
import { isComputeRunTool } from "@/lib/computeRun";
import { bareToolName, describeToolStep, eventFailed } from "@/lib/toolSteps";

export type FailedTone = "retried" | "open";

/** A call of the trail, or a call of a hand-off. */
type Call = Pick<ToolEvent, "id" | "name" | "args" | "status" | "result" | "subAgentName" | "mcp" | "startedAt" | "endedAt">;

/** What a read or a search may change between two tries of the same work. */
const TUNABLE = new Set([
  "query", "q", "search", "pattern", "limit", "offset", "page", "per_page", "page_size", "top",
  "max_results", "cursor", "fields", "columns", "sort", "sort_by", "order", "order_by",
]);

/** A value as text, with sorted keys, and without the keys that *drop* names. */
function canon(value: unknown, drop: ReadonlySet<string>): string {
  if (Array.isArray(value)) return `[${value.map((v) => canon(v, drop)).join(",")}]`;
  if (value && typeof value === "object") {
    const o = value as Record<string, unknown>;
    return `{${Object.keys(o).filter((k) => !drop.has(k) && o[k] !== undefined).sort()
      .map((k) => `${JSON.stringify(k)}:${canon(o[k], drop)}`).join(",")}}`;
  }
  return JSON.stringify(value) ?? "null";
}

const NONE: ReadonlySet<string> = new Set();

/** Did the row of this call read as failed? */
function failed(call: Call): boolean {
  return eventFailed(call) || describeToolStep(call).status === "failed";
}

/** Does *later* do the work of the failed call *first*? */
function sameWork(first: Call, later: Call): boolean {
  if (bareToolName(first.name) !== bareToolName(later.name)) return false;
  if (first.mcp?.server !== later.mcp?.server) return false;
  // Two calls that ran side by side are two pieces of work.
  if (first.endedAt !== undefined && later.startedAt !== undefined && later.startedAt < first.endedAt) return false;
  if (isComputeRunTool(bareToolName(first.name))) return true;
  const { kind } = describeToolStep(first);
  const reads = kind === "read" || kind === "search";
  // An act with no arguments in the stream cannot be told from another act.
  if (!reads && Object.keys(first.args ?? {}).length === 0) return false;
  const drop = reads ? TUNABLE : NONE;
  return canon(first.args ?? {}, drop) === canon(later.args ?? {}, drop);
}

/** The tone of each failed call that is not red, by the id of the call. */
export function failedTones(calls: readonly Call[], isActive: boolean): ReadonlyMap<string, FailedTone> {
  const tones = new Map<string, FailedTone>();
  calls.forEach((call, i) => {
    if (!failed(call)) return;
    const again = calls.slice(i + 1).some((c) => c.status === "done" && !failed(c) && sameWork(call, c));
    if (again) tones.set(call.id, "retried");
    else if (isActive) tones.set(call.id, "open");
  });
  return tones;
}

/** How many steps of the trail did not get done, for its header. */
export function undoneSteps(calls: readonly Call[], tones: ReadonlyMap<string, FailedTone>): number {
  return calls.filter((c) => eventFailed(c) && !tones.has(c.id)).length;
}

/** The words beside a failed step. */
export function failedWords(tone: FailedTone | undefined): string {
  return tone === "retried" ? "tried again" : "didn't work";
}

/** The words of the header: "1 step didn't work". */
export function undoneWords(n: number): string {
  return `${n} ${n === 1 ? "step" : "steps"} didn't work`;
}

/**
 * The calls whose receipts a message draws. The receipt of a try that a later call replaced goes:
 * the later receipt shows the result, and the trail still lists the first try. While the turn is
 * live, the receipt of a failure waits for the end of the turn, because a later call can replace it.
 */
export function receiptCalls<T extends Call>(calls: T[], isLive: boolean): T[] {
  const tones = failedTones(calls, isLive);
  return tones.size === 0 ? calls : calls.filter((c) => !tones.has(c.id));
}
