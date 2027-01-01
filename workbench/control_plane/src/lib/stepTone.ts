/**
 * How loud a failed step of the trail is (task 6982).
 *
 * A failed call read red also when the assistant tried again at once and it worked. Red now means
 * one thing: this work did not get done. Two calmer looks stand before it.
 *
 *   * `retried`: a later call did the same work, and it worked.
 *   * `open`: the turn still runs, so the assistant can still try again. While a card waits on the
 *     member, this look does not apply (`lib/cardWaits.tsx`): the member must know before they decide.
 *
 * The rule leans to red. A later call must hold the same arguments, with two exceptions, and both
 * need an order in time. A read that Metorite knows by name may change its sort or its size, and it
 * may widen or narrow its search words. A Python script may change its code when it reads the same
 * inputs and keeps at least half of its words. A connected tool gets no exception: the name alone
 * does not say if it writes, and a saved row does not say that the tool is a connected one.
 */
import type { ToolEvent } from "@/components/MarkdownMessage";
import { cardOutcomeOf } from "@/lib/cardOutcomes";
import { isComputeRunTool } from "@/lib/computeRun";
import { bareToolName, describeToolStep, eventFailed, isKnownRead } from "@/lib/toolSteps";

export type FailedTone = "retried" | "open";

/** A call of the trail, or a call of a hand-off. */
type Call = Pick<ToolEvent, "id" | "name" | "args" | "status" | "result" | "subAgentName" | "mcp" | "startedAt" | "endedAt">;

/** What a known read may change between two tries of the same work. A page is not in the list:
 *  page 3 does not give page 2. */
const TUNABLE = new Set([
  "limit", "per_page", "page_size", "top", "max_results", "fields", "columns",
  "sort", "sort_by", "order_by",
]);

/** The search words of a read. */
const SEARCH_KEYS = ["query", "q", "search", "pattern"] as const;
const LOOSE: ReadonlySet<string> = new Set([...TUNABLE, ...SEARCH_KEYS]);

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

function wordsOf(value: unknown): Set<string> {
  return new Set(typeof value === "string" ? value.toLowerCase().match(/[\p{L}\p{N}_]+/gu) ?? [] : []);
}

/** The search words of a call, from each of its search keys. */
function searchWords(args: Record<string, unknown>): Set<string> {
  return new Set(SEARCH_KEYS.flatMap((k) => [...wordsOf(args[k])]));
}

/** Does one search hold every word of the other? "Lutz" and "Lutz orders" do. Two names do not. */
function sameSearch(a: Set<string>, b: Set<string>): boolean {
  const [small, big] = a.size <= b.size ? [a, b] : [b, a];
  if (small.size === 0) return big.size === 0;
  return [...small].every((w) => big.has(w));
}

/** Is *later* a repair of the script *first*: the same inputs, and half of its words or more? */
function sameScript(first: Record<string, unknown>, later: Record<string, unknown>): boolean {
  if (canon(first.inputs ?? [], NONE) !== canon(later.inputs ?? [], NONE)) return false;
  const old = wordsOf(first.code);
  const now = wordsOf(later.code);
  return old.size > 0 && [...old].filter((w) => now.has(w)).length * 2 >= old.size;
}

/** Did the row of this call read as failed? */
function failed(call: Call): boolean {
  return eventFailed(call) || describeToolStep(call).status === "failed";
}

/** Did *call* do its work? A card that the member declined did nothing, and a batch that stopped or
 *  that lost a row did not do all of it. */
function didWork(call: Call): boolean {
  if (call.status !== "done" || failed(call)) return false;
  const card = cardOutcomeOf(call.result);
  if (card !== null && card !== "approved") return false;
  const text = call.result ?? "";
  return !/^\s*Cancelled —/.test(text) && !/^\s*(stopped:\s*\S|unknown:\s*row\s)/im.test(text);
}

/** Does *later* do the work of the failed call *first*? */
function sameWork(first: Call, later: Call): boolean {
  const bare = bareToolName(first.name);
  if (bare !== bareToolName(later.name)) return false;
  if (first.mcp?.server !== later.mcp?.server) return false;
  const timed = typeof first.endedAt === "number" && typeof later.startedAt === "number";
  // The steps of a hand-off come after the steps of the turn in a mixed list, with no time.
  if ((typeof first.endedAt === "number") !== (typeof later.startedAt === "number")) return false;
  // Two calls that ran side by side are two pieces of work.
  if (timed && later.startedAt! < first.endedAt!) return false;
  const a = first.args ?? {};
  const b = later.args ?? {};
  const known = !first.mcp && isKnownRead(bare);
  if (canon(a, NONE) === canon(b, NONE)) {
    // An act with no arguments in the stream cannot be told from another act.
    return known || Object.keys(a).length > 0;
  }
  // The steps of a hand-off hold no time, so nothing says that one came after the other.
  if (!timed) return false;
  if (isComputeRunTool(bare)) return sameScript(a, b);
  return known && canon(a, LOOSE) === canon(b, LOOSE) && sameSearch(searchWords(a), searchWords(b));
}

/** The tone of each failed call that is not red, by the id of the call. */
export function failedTones(calls: readonly Call[], isActive: boolean): ReadonlyMap<string, FailedTone> {
  const tones = new Map<string, FailedTone>();
  calls.forEach((call, i) => {
    if (!failed(call)) return;
    const again = calls.slice(i + 1).some((c) => didWork(c) && sameWork(call, c));
    if (again) tones.set(call.id, "retried");
    else if (isActive) tones.set(call.id, "open");
  });
  return tones;
}

/** How many steps of the trail did not get done, for its header. It counts each red row. */
export function undoneSteps(calls: readonly Call[], tones: ReadonlyMap<string, FailedTone>): number {
  return calls.filter((c) => failed(c) && !tones.has(c.id)).length;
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
