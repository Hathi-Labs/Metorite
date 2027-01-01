/**
 * The work log of an agent session: the pure half (SRV-5d, task 7396).
 *
 * Spec: `project-docs/specs/metorite_forge.md` §23.5 B and E. The read is
 * `agentRunsApi.log` in `api.ts`. The card is `components/AgentWorkLog.tsx`.
 *
 * A machine sends what the agent said, and one step line with a closed word and
 * two counts. **The words of a step live here**, because a machine sends none.
 * The machine joins the steps of one kind, so this file joins nothing.
 *
 * ⚠️ **The text of a line is display data.** An agent wrote it. The card draws
 * it as plain text: no markdown, no link, no HTML.
 */

import { productName } from "@/lib/brand";

export type WorkLogLine =
  | { at: string; said: string }
  | { at: string; k: string; n: number; failed?: number };

/** One batch of one start order. `seq` numbers the batches of that order. */
export interface WorkLogRow {
  start_id: string;
  seq: number;
  lines: WorkLogLine[];
}

export interface WorkLogPage {
  /** False while the organization has the log off. */
  on: boolean;
  rows: WorkLogRow[];
  /** The value of `after` for the next read. */
  next: string | null;
  more: boolean;
  /** The key of the coding tool of the newest start order. Null before the take. */
  tool: string | null;
}

/** One line that the card draws. */
export type WorkLogItem =
  | { kind: "said"; key: string; text: string }
  | { kind: "step"; key: string; text: string; failed: string }
  | { kind: "gap"; key: string };

export const WORK_LOG_COPY = {
  title: "Work log",
  missing: "Some lines are missing.",
  noSteps: "This coding tool sends no steps.",
  showAll: (n: number) => `Show all ${n} lines`,
  showLess: "Show fewer lines",
  loadFailed: "The work log did not load.",
  tryAgain: "Try again",
} as const;

/** The lines that show before "Show all". */
export const WORK_LOG_TAIL = 5;

/** §23.5 B: the words for one, and for more. */
const STEP_WORDS: Readonly<Record<string, readonly [string, (n: number) => string]>> = {
  read: ["Read 1 file", (n) => `Read ${n} files`],
  change: ["Changed 1 file", (n) => `Changed ${n} files`],
  search: ["Searched 1 time", (n) => `Searched ${n} times`],
  test: ["Ran tests", (n) => `Ran tests ${n} times`],
  git: ["Used git 1 time", (n) => `Used git ${n} times`],
  command: ["Ran 1 command", (n) => `Ran ${n} commands`],
  web: ["Read 1 web page", (n) => `Read ${n} web pages`],
  metorite: [`Used ${productName()} 1 time`, (n) => `Used ${productName()} ${n} times`],
  agent: ["Started 1 sub-agent", (n) => `Started ${n} sub-agents`],
  other: ["Used 1 other tool", (n) => `Used ${n} other tools`],
};

/** The words of one step, or null for a kind that this client does not know. */
export function stepWords(kind: string, n: number): string | null {
  if (!Object.prototype.hasOwnProperty.call(STEP_WORDS, kind) || !(n >= 1)) return null;
  const [one, many] = STEP_WORDS[kind];
  return n === 1 ? one : many(n);
}

/** ", 2 failed", or "" when no step of the line failed. */
export function failedWords(failed: number | undefined): string {
  return failed && failed > 0 ? `, ${failed} failed` : "";
}

/** The answer of the read, or null for a body of another shape. */
export function readWorkLog(raw: unknown): WorkLogPage | null {
  const body = raw as Partial<WorkLogPage> | null;
  if (!body || typeof body.on !== "boolean" || !Array.isArray(body.rows)) return null;
  return {
    on: body.on,
    rows: body.rows.filter((r) => r && Array.isArray(r.lines)),
    next: typeof body.next === "string" ? body.next : null,
    more: body.more === true,
    tool: typeof body.tool === "string" ? body.tool : null,
  };
}

/** §23.5 A: only Claude Code sends steps. With no key, the card says nothing. */
export function sendsNoSteps(tool: string | null): boolean {
  return tool !== null && tool !== "claude";
}

/** The held rows, then each row of `next` that is not held. */
export function mergeLogRows(held: readonly WorkLogRow[], next: readonly WorkLogRow[]): WorkLogRow[] {
  const have = new Set(held.map((r) => `${r.start_id}:${r.seq}`));
  return [...held, ...next.filter((r) => !have.has(`${r.start_id}:${r.seq}`))];
}

/**
 * The lines to draw, oldest first. A jump in `seq` between two batches of one
 * order is a gap. The first batch is no gap, whatever its number: the server
 * keeps the newest batches only, and it hides those that are too old.
 */
export function workLogItems(rows: readonly WorkLogRow[]): WorkLogItem[] {
  const items: WorkLogItem[] = [];
  let before: WorkLogRow | null = null;
  for (const row of rows) {
    const batch = `${row.start_id}:${row.seq}`;
    if (before && before.start_id === row.start_id && row.seq > before.seq + 1) {
      items.push({ kind: "gap", key: `${batch}:gap` });
    }
    before = row;
    row.lines.forEach((line, i) => {
      const key = `${batch}:${i}`;
      if ("said" in line) {
        if (line.said) items.push({ kind: "said", key, text: String(line.said) });
        return;
      }
      const text = stepWords(line.k, line.n);
      if (text) items.push({ kind: "step", key, text, failed: failedWords(line.failed) });
    });
  }
  return items;
}

/**
 * The lines that show while the log is folded: the last `WORK_LOG_TAIL` lines.
 * A gap above them stays in view, so a folded log never hides that it has one.
 */
export function foldedItems(items: readonly WorkLogItem[]): WorkLogItem[] {
  let lines = 0;
  let from = items.length;
  while (from > 0 && lines < WORK_LOG_TAIL) {
    from -= 1;
    if (items[from].kind !== "gap") lines += 1;
  }
  const tail = items.slice(from);
  const hiddenGap = items.slice(0, from).find((i) => i.kind === "gap");
  return hiddenGap && tail[0]?.kind !== "gap" ? [hiddenGap, ...tail] : tail;
}
