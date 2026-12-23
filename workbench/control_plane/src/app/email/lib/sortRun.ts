/**
 * The end of a run of the rules over older mail (WS-17 EM-S11, D-EM-73,
 * `email_app_master_plan.md` §14.4.6b).
 *
 * `GET /email/accounts` names a run only while it is in flight
 * (`rulesJob`). When the field goes from present to absent, the page reads
 * `GET /email/rules/process-past/status` once, and that answer says how the
 * run ended. The tracker lives in the memory of the gateway, so a restart
 * answers `idle`, and the page calls that a stop. A read that fails claims
 * no end at all.
 *
 * Pure decisions and one small watcher. `syncBanners` in `onboarding.ts`
 * draws the row of a run in flight.
 *
 * Fence: `onboarding.test.ts`.
 */

import type { ProcessPastStatus } from "./api";
import type { EmailAccount, RulesJob } from "./types";

/** How a run ended, as far as the page knows. */
export type SortEnd =
  /** Done. `left` is the mail that the run could not decide. */
  | { kind: "done"; sorted: number; matched: number; left: number }
  /** Done, and the range held nothing to sort. */
  | { kind: "nothing" }
  /** Done, and the AI could decide no email. */
  | { kind: "unavailable" }
  | { kind: "failed"; cause: string }
  /** The run is gone with no end: a restart of the gateway. `total` is 0
   *  when the page never saw a count. */
  | { kind: "stopped"; processed: number; total: number };

/** The cause for a failed run with no sentence of its own. It never shows the
 *  raw `error` text, which can hold an exception or an address. */
export const SORT_CAUSE_UNKNOWN = "something went wrong while it ran";

export const SORT_HISTORY_LINK = "See what changed";
export const SORT_RUN_AGAIN = "Run it again in AI settings.";
export const SORT_SKIPS = "It skips the mail that is already sorted.";

/**
 * The end that a status answer proves, for the run that the page last saw as
 * `last`. `"running"` says that a run that applies is still in flight. `null`
 * says that the answer proves nothing: a test run took over the tracker.
 */
export function sortEndOf(
  status: Partial<ProcessPastStatus> | null | undefined,
  last: RulesJob,
): SortEnd | "running" | null {
  if (status?.dry_run === true) return null;
  if (status?.status === "running") return "running";
  if (status?.status === "error") return { kind: "failed", cause: status.error_cause || SORT_CAUSE_UNKNOWN };
  if (status?.status === "done") {
    const sorted = status.processed ?? 0;
    const total = status.total ?? 0;
    if (sorted <= 0) return total > 0 ? { kind: "unavailable" } : { kind: "nothing" };
    return { kind: "done", sorted, matched: status.applied ?? 0, left: Math.max(0, total - sorted) };
  }
  // Idle, or an empty answer. In `downloading` the total is not the total of
  // the run yet, so it claims no count.
  const counted = last.phase === "processing";
  return { kind: "stopped", processed: counted ? last.processed : 0, total: counted ? last.total : 0 };
}

/** The words of an end line. */
export function sortEndLine(end: SortEnd, locale?: string): string {
  const fmt = new Intl.NumberFormat(locale);
  const emails = (n: number) => `${fmt.format(n)} ${n === 1 ? "email" : "emails"}`;
  switch (end.kind) {
    case "done": {
      const matched = end.matched > 0 ? fmt.format(end.matched) : "none";
      const left = end.left > 0 ? ` ${emails(end.left)} could not be sorted. ${SORT_RUN_AGAIN}` : "";
      return `Sorted ${emails(end.sorted)}. Your rules matched ${matched}.${left}`;
    }
    case "nothing":
      return "No email needed sorting.";
    case "unavailable":
      return `Sorting stopped: the AI was not available. ${SORT_RUN_AGAIN}`;
    case "failed":
      return `Sorting stopped: ${end.cause.replace(/\.+$/, "")}. ${SORT_RUN_AGAIN}`;
    case "stopped": {
      const at = end.total > 0 ? ` at ${fmt.format(end.processed)} of ${fmt.format(end.total)}` : "";
      return `Sorting stopped${at}. ${SORT_RUN_AGAIN} ${SORT_SKIPS}`;
    }
  }
}

/** The waits before the second and the third try of the one status read. */
export const SORT_END_RETRY_MS: ReadonlyArray<number> = [2_000, 6_000];

/** The most times a `running` answer may send the page back to the mailbox
 *  list for one run. It stops a loop if the two reads ever disagree. */
export const SORT_REREAD_MAX = 3;

export interface SortWatcherDeps {
  /** `GET /email/rules/process-past/status`. */
  status(accountId: string): Promise<Partial<ProcessPastStatus> | null | undefined>;
  /** Reads the mailboxes again. */
  reread(): void;
  /** The end lines to show, each time they change. */
  emit(ends: ReadonlyMap<string, SortEnd>): void;
  wait?(ms: number): Promise<void>;
}

type Watched = Pick<EmailAccount, "id" | "rulesJob">;

/**
 * Watches the mailbox list for runs that end. Call `observe` with each new
 * list, and `dismiss` when the member closes a line.
 */
export function sortRunWatcher(deps: SortWatcherDeps) {
  const wait = deps.wait ?? ((ms: number) => new Promise<void>((done) => setTimeout(done, ms)));
  const running = new Map<string, RulesJob>();
  const ends = new Map<string, SortEnd>();
  // One number for each run that the page sees. A late answer about an older
  // run compares it and drops.
  const serial = new Map<string, number>();
  const rereads = new Map<string, number>();
  const emit = () => deps.emit(new Map(ends));

  const settle = async (id: string, last: RulesJob) => {
    const mine = serial.get(id);
    let answer: Partial<ProcessPastStatus> | null | undefined;
    for (let attempt = 0; ; attempt++) {
      try {
        answer = await deps.status(id);
        break;
      } catch {
        // No answer is no proof. After the last try the page claims no end.
        if (attempt >= SORT_END_RETRY_MS.length) return;
        await wait(SORT_END_RETRY_MS[attempt]);
      }
      if (serial.get(id) !== mine || running.has(id)) return;
    }
    if (serial.get(id) !== mine || running.has(id)) return;
    const end = sortEndOf(answer, last);
    if (end === "running") {
      const n = (rereads.get(id) ?? 0) + 1;
      if (n > SORT_REREAD_MAX) return;
      rereads.set(id, n);
      running.set(id, last);
      deps.reread();
      return;
    }
    if (!end) return;
    ends.set(id, end);
    emit();
  };

  return {
    observe(accounts: ReadonlyArray<Watched>): void {
      const listed = new Set<string>();
      let changed = false;
      for (const account of accounts) {
        const id = account.id;
        listed.add(id);
        if (account.rulesJob) {
          if (!running.has(id)) serial.set(id, (serial.get(id) ?? 0) + 1);
          running.set(id, account.rulesJob);
          if (ends.delete(id)) changed = true;
          continue;
        }
        const last = running.get(id);
        if (!last) continue;
        running.delete(id);
        void settle(id, last);
      }
      // A mailbox that left the list takes its run and its line with it.
      for (const id of [...running.keys(), ...ends.keys()]) {
        if (listed.has(id)) continue;
        running.delete(id);
        serial.set(id, (serial.get(id) ?? 0) + 1);
        if (ends.delete(id)) changed = true;
      }
      if (changed) emit();
    },
    dismiss(id: string): void {
      if (ends.delete(id)) emit();
    },
  };
}
