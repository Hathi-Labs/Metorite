/**
 * The end of a run of the rules over older mail (WS-17 EM-S11, D-EM-73,
 * `email_app_master_plan.md` §14.4.6b), and of a cleaner sweep (EM-S11b,
 * status `GET /email/cleanup/status`).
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
import type { ReconnectAction } from "./connect";
import type { EmailAccount, RulesJob } from "./types";

/** How a run ended, as far as the page knows. */
export type SortEnd =
  /** Done. `left` is the mail that the run could not decide. */
  | { kind: "done"; sorted: number; matched: number; left: number; since?: string }
  /** Done, and the range held nothing to sort. */
  | { kind: "nothing" }
  /** Done, and the AI could decide no email. */
  | { kind: "unavailable" }
  /** A sweep is done. It labels mail, and it moves none. */
  | { kind: "swept"; labelled: number; noMatch: number; failed: number; gone?: number; since?: string }
  /** `signIn`: the next step is to reconnect the mailbox. */
  | { kind: "failed"; cause: string; signIn: boolean; sweep?: true; labelled?: number; since?: string }
  /** The run is gone with no end: a restart of the gateway. `total` is 0
   *  when the page never saw a count. */
  | { kind: "stopped"; processed: number; total: number; sweep?: true };

/** The two runs that the sync banner watches. */
export type RunKind = "rules" | "sweep";
export const RUN_KINDS: ReadonlyArray<RunKind> = ["rules", "sweep"];

/** The job in flight of one kind, from its own field of the mailbox. */
export function runJob(account: Pick<EmailAccount, "rulesJob" | "sweepJob">, run: RunKind) {
  return run === "sweep" ? account.sweepJob : account.rulesJob;
}

/** The key of one run of one mailbox. */
export const runKey = (accountId: string, run: RunKind) => `${accountId}:${run}`;

export function endRun(end: SortEnd): RunKind {
  return end.kind === "swept" || ("sweep" in end && end.sweep) ? "sweep" : "rules";
}

/** The status answer of either run. */
export type RunStatus = Omit<Partial<ProcessPastStatus>, "status" | "phase"> & {
  status?: string;
  categorized?: number;
  no_evidence?: number;
  failed?: number;
  gone?: number;
};

/** The cause for a failed run with no sentence of its own. It never shows the
 *  raw `error` text, which can hold an exception or an address. */
export const SORT_CAUSE_UNKNOWN = "something went wrong while it ran";

export const SORT_HISTORY_LINK = "See what changed";
export const SORT_RUN_AGAIN = "Run it again in AI settings.";
export const SORT_SKIPS = "It skips the mail that is already sorted.";
export const SWEEP_RUN_AGAIN = "Run it again in the Email Cleaner.";
export const SWEEP_SKIPS = "It skips the mail that it already labelled.";
/** The step after a refused sign-in, in the words of the reconnect banner. */
export const SORT_RECONNECT = "Reconnect to sign in again, then run it again in AI settings.";
export const SWEEP_RECONNECT = "Reconnect to sign in again, then run it again in the Email Cleaner.";

/**
 * The step after a refused sign-in of one mailbox. `action` is what the
 * reconnect banner draws for it (`reconnectAction`). A mailbox with no
 * reconnect button gets the line of that banner.
 */
export function sortSignInStep(action: ReconnectAction, run: RunKind = "rules"): string {
  const sweep = run === "sweep";
  if (action.kind === "button") return sweep ? SWEEP_RECONNECT : SORT_RECONNECT;
  return `${action.text} After that, run it again in ${sweep ? "the Email Cleaner" : "AI settings"}.`;
}

/**
 * The end that a status answer proves, for the run that the page last saw as
 * `last`. `"running"` says that a run that applies is still in flight. `null`
 * says that the answer proves nothing: a test run took over the tracker.
 */
export function sortEndOf(
  status: RunStatus | null | undefined,
  last: RulesJob,
  run: RunKind = "rules",
): SortEnd | "running" | null {
  if (run === "sweep") return sweepEndOf(status, last);
  if (status?.dry_run === true) return null;
  if (status?.status === "running") return "running";
  if (status?.status === "error") {
    return {
      kind: "failed",
      cause: status.error_cause || SORT_CAUSE_UNKNOWN,
      signIn: status.error_code === "sign_in",
    };
  }
  if (status?.status === "done") {
    const sorted = status.processed ?? 0;
    const total = status.total ?? 0;
    if (sorted <= 0) return total > 0 ? { kind: "unavailable" } : { kind: "nothing" };
    return { kind: "done", sorted, matched: status.applied ?? 0, left: Math.max(0, total - sorted), ...sinceOf(status) };
  }
  // Idle, or an empty answer. In `downloading` the total is not the total of
  // the run yet, so it claims no count.
  const counted = last.phase === "processing";
  return { kind: "stopped", processed: counted ? last.processed : 0, total: counted ? last.total : 0 };
}

/** The start of the run, for the History link. No time, no link. */
function sinceOf(status: RunStatus): { since?: string } {
  return status.started_at ? { since: status.started_at } : {};
}

/** The same, for a cleaner sweep. A preview starts no row, so no answer of
 *  the status route is a preview. */
function sweepEndOf(status: RunStatus | null | undefined, last: RulesJob): SortEnd | "running" {
  if (status?.status === "running") return "running";
  if (status?.status === "error") {
    return {
      kind: "failed",
      cause: status.error_cause || SORT_CAUSE_UNKNOWN,
      signIn: status.error_code === "sign_in",
      sweep: true,
      labelled: status.categorized ?? status.applied ?? 0,
      ...sinceOf(status),
    };
  }
  if (status?.status === "done") {
    return {
      kind: "swept",
      labelled: status.categorized ?? status.applied ?? 0,
      noMatch: status.no_evidence ?? 0,
      failed: status.failed ?? 0,
      ...(status.gone ? { gone: status.gone } : {}),
      ...sinceOf(status),
    };
  }
  const processed = last.phase === "processing" ? last.processed : 0;
  return { kind: "stopped", processed, total: 0, sweep: true };
}

export interface SortLineOptions {
  locale?: string;
  /** The step after a refused sign-in (`sortSignInStep`). */
  signInStep?: string;
}

/** The words of an end line. The sync banner and AI settings both read it. */
export function sortEndLine(end: SortEnd, opts: SortLineOptions = {}): string {
  const fmt = new Intl.NumberFormat(opts.locale);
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
    case "swept": {
      const gone = end.gone ?? 0;
      // Mail that the provider no longer holds got no label, and the sweep
      // found no fault in it. So it never reads as "no label to add".
      if (end.labelled <= 0 && end.failed <= 0 && end.noMatch <= 0 && gone > 0) {
        return `Cleaning finished. ${emails(gone)} ${gone === 1 ? "was" : "were"} no longer in your mailbox.`;
      }
      const none = end.labelled <= 0 && end.failed <= 0;
      const labelled = end.labelled > 0 ? ` Labelled ${emails(end.labelled)}.` : "";
      const noMatch =
        !none && end.noMatch > 0
          ? ` ${emails(end.noMatch)} had no match, so ${end.noMatch === 1 ? "it has" : "they have"} no label.`
          : "";
      const failed = end.failed > 0 ? ` ${emails(end.failed)} could not be labelled. ${SWEEP_RUN_AGAIN}` : "";
      return `Cleaning finished.${none ? " It found no label to add." : ""}${labelled}${noMatch}${failed}`;
    }
    case "failed": {
      const cause = end.cause.replace(/\.+$/, "");
      if (end.sweep) {
        const before = end.labelled ? ` It labelled ${emails(end.labelled)} before that.` : "";
        return `Cleaning stopped: ${cause}.${before} ${end.signIn ? (opts.signInStep ?? SWEEP_RECONNECT) : SWEEP_RUN_AGAIN}`;
      }
      return `Sorting stopped: ${cause}. ${end.signIn ? (opts.signInStep ?? SORT_RECONNECT) : SORT_RUN_AGAIN}`;
    }
    case "stopped": {
      if (end.sweep) {
        const least = end.processed > 0 ? ` It labelled at least ${emails(end.processed)}.` : "";
        return `Cleaning stopped.${least} ${SWEEP_RUN_AGAIN} ${SWEEP_SKIPS}`;
      }
      const at = end.total > 0 ? ` at ${fmt.format(end.processed)} of ${fmt.format(end.total)}` : "";
      return `Sorting stopped${at}. ${SORT_RUN_AGAIN} ${SORT_SKIPS}`;
    }
  }
}

/** What a surface draws for an end. The inbox and the Email Cleaner read it,
 *  so a sweep that failed on part of the mail warns in both. */
export function sortEndTone(end: SortEnd): "success" | "warning" | "failed" | "stopped" {
  if (end.kind === "stopped") return "stopped";
  if (end.kind === "failed" || end.kind === "unavailable") return "failed";
  return end.kind === "swept" && end.failed > 0 ? "warning" : "success";
}

/** True when History holds rows that this run wrote, and the page knows its
 *  start. Else there is no "See what changed". */
export function sortEndHasHistory(end: SortEnd): boolean {
  const since = "since" in end ? end.since : undefined;
  if (!since) return false;
  if (end.kind === "done") return true;
  return (end.kind === "swept" || (end.kind === "failed" && !!end.sweep)) && (end.labelled ?? 0) > 0;
}

/** What the banner of AI settings draws for a run that ended. */
export interface PastJobEnd {
  line: string;
  /** False for a run that failed or that the AI could not do. */
  ok: boolean;
}

/** `error_code` of a status that the page made itself, after five lost reads. */
export const SORT_LOST_CONTACT = "lost_contact";

/**
 * The line of the banner of AI settings for a run that is `done` or `error`
 * (EM-S11). A run that applies reads the same end model as the sync banner,
 * so the two never disagree. A test run keeps its own words. Neither shows
 * the raw `error` text.
 */
export function pastJobEnd(job: ProcessPastStatus, opts: SortLineOptions = {}): PastJobEnd {
  if (job.error_code === SORT_LOST_CONTACT) {
    return { ok: false, line: "The page lost contact with the server, so the end of this run is not known." };
  }
  const total = job.total ?? 0;
  const already = job.already_processed ?? 0;
  const skipped = already > 0 ? ` ${already} already done, skipped.` : "";
  if (job.dry_run) {
    if (job.status === "error") {
      return { ok: false, line: `Processing failed: ${job.error_cause || SORT_CAUSE_UNKNOWN}.` };
    }
    if (total === 0 && already > 0) {
      return {
        ok: true,
        line: `Nothing new to process — ${already} email${already === 1 ? " was" : "s were"} already done.`,
      };
    }
    return {
      ok: true,
      line: `Processed ${total} email${total === 1 ? "" : "s"} — ${job.applied ?? 0} would match a rule.${skipped}`,
    };
  }
  const end = sortEndOf(job, { phase: "processing", processed: job.processed ?? 0, total });
  // `done` and `error` always give an end for a run that applies.
  if (!end || end === "running") return { ok: true, line: "" };
  const ok = end.kind === "done" || end.kind === "nothing";
  return { ok, line: `${sortEndLine(end, opts)}${ok ? skipped : ""}` };
}

/** The waits before the second and the third try of the one status read. */
export const SORT_END_RETRY_MS: ReadonlyArray<number> = [2_000, 6_000];

/** The most times a `running` answer may send the page back to the mailbox
 *  list for one run. It stops a loop if the two reads ever disagree. */
export const SORT_REREAD_MAX = 3;

export interface SortWatcherDeps {
  /** The status route of the run: process-past, or cleanup. */
  status(accountId: string, run: RunKind): Promise<RunStatus | null | undefined>;
  /** Reads the mailboxes again. */
  reread(): void;
  /** The end lines to show, keyed by `runKey`, each time they change. */
  emit(ends: ReadonlyMap<string, SortEnd>): void;
  /**
   * The list that the store held when the page mounted. It can be from an
   * earlier visit, so a run that it names is no proof that the member saw it.
   */
  atMount?: ReadonlyArray<Watched>;
}

type Watched = Pick<EmailAccount, "id" | "rulesJob" | "sweepJob">;

/**
 * Watches the mailbox list for runs that end. Call `observe` with each new
 * list, `expect` when a sweep starts, and `dismiss` when the member closes a
 * line. Each kind of run has its own field, so each ends on its own.
 */
export function sortRunWatcher(deps: SortWatcherDeps) {
  // The retry timers in flight. `stop` clears them.
  const timers = new Set<ReturnType<typeof setTimeout>>();
  let stopped = false;
  const wait = (ms: number) =>
    new Promise<void>((done) => {
      const timer = setTimeout(() => {
        timers.delete(timer);
        done();
      }, ms);
      timers.add(timer);
    });
  // Each map is keyed by `runKey`: one mailbox can hold both runs.
  const running = new Map<string, { id: string; run: RunKind; last: RulesJob }>();
  const ends = new Map<string, SortEnd>();
  // One number for each run that the page sees. A late answer about an older
  // run compares it and drops.
  const serial = new Map<string, number>();
  const rereads = new Map<string, number>();
  const emit = () => deps.emit(new Map(ends));

  /** Records a run in flight. True when it removed an old line. */
  const track = (id: string, run: RunKind, last: RulesJob, fresh: boolean): boolean => {
    const key = runKey(id, run);
    if (fresh || !running.has(key)) {
      // A new run, with its own count of re-reads.
      serial.set(key, (serial.get(key) ?? 0) + 1);
      rereads.delete(key);
    }
    running.set(key, { id, run, last });
    return ends.delete(key);
  };

  const settle = async (id: string, run: RunKind, last: RulesJob) => {
    const key = runKey(id, run);
    const mine = serial.get(key);
    let answer: RunStatus | null | undefined;
    for (let attempt = 0; ; attempt++) {
      try {
        answer = await deps.status(id, run);
        break;
      } catch {
        // No answer is no proof. After the last try the page claims no end.
        if (attempt >= SORT_END_RETRY_MS.length) return;
        await wait(SORT_END_RETRY_MS[attempt]);
      }
      if (stopped || serial.get(key) !== mine || running.has(key)) return;
    }
    if (stopped || serial.get(key) !== mine || running.has(key)) return;
    const end = sortEndOf(answer, last, run);
    if (end === "running") {
      const n = (rereads.get(key) ?? 0) + 1;
      if (n > SORT_REREAD_MAX) return;
      rereads.set(key, n);
      running.set(key, { id, run, last });
      deps.reread();
      return;
    }
    if (!end) return;
    ends.set(key, end);
    emit();
  };

  return {
    /** Starts, or starts again after `stop` (React mounts an effect twice). */
    start(): void {
      stopped = false;
    },
    /** The page left: no retry runs and no late answer draws a line. */
    stop(): void {
      stopped = true;
      for (const timer of timers) clearTimeout(timer);
      timers.clear();
    },
    /** A sweep that the member just started. It can end before any list
     *  names it. */
    expect(id: string, run: RunKind): void {
      if (track(id, run, { phase: "downloading", processed: 0, total: 0 }, true)) emit();
    },
    observe(accounts: ReadonlyArray<Watched>): void {
      if (accounts === deps.atMount) return;
      const listed = new Set<string>();
      let changed = false;
      for (const account of accounts) {
        const id = account.id;
        listed.add(id);
        for (const run of RUN_KINDS) {
          const job = runJob(account, run);
          if (job) {
            if (track(id, run, job, false)) changed = true;
            continue;
          }
          const key = runKey(id, run);
          const was = running.get(key);
          if (!was) continue;
          running.delete(key);
          void settle(id, run, was.last);
        }
      }
      // A mailbox that left the list takes its runs and its lines with it.
      for (const [key, { id }] of [...running]) {
        if (listed.has(id)) continue;
        running.delete(key);
        serial.set(key, (serial.get(key) ?? 0) + 1);
      }
      for (const key of [...ends.keys()]) {
        if (listed.has(key.slice(0, key.lastIndexOf(":")))) continue;
        ends.delete(key);
        changed = true;
      }
      if (changed) emit();
    },
    dismiss(id: string, run: RunKind = "rules"): void {
      if (ends.delete(runKey(id, run))) emit();
    },
  };
}
