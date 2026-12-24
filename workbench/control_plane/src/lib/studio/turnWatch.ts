/**
 * The watch of a turn of Mira (STU-CF-R2, task 5548). No React and no chat code: the hook
 * (`useTurnMarks.ts`) gives the parts, so a test gives its own.
 *
 * It follows ONLY the runs of a build thread of this app. No event says that the agent saved a file,
 * so it reads the files again while such a run is live, and once when the run ends. The files before
 * the run are the base of each mark. A save of the member moves the base, so it makes no mark.
 */
import { afterOwnSave, turnMarks, type FileMark } from "./ideShell";

type Files = Readonly<Record<string, string>>;

/** How often the files are read while a run is live. */
export const FILES_POLL_MS = 4_000;

/** True when a build thread of the app has a live run. A run of another chat does not count. */
export function buildRunning(threads: readonly string[], active: ReadonlySet<string>): boolean {
  return threads.some((id) => active.has(id));
}

export interface TurnParts {
  running: () => boolean;
  subscribe: (check: () => void) => () => void;
  /** The stored files that the page holds now, or null before the first read. */
  stored: () => Files | null;
  refresh: () => Promise<Files | null>;
  onOwnSave: (fn: (was: Files, now: Files) => void) => () => void;
  /** Call `fn` each `ms`. It gives the stop. */
  every: (fn: () => void, ms: number) => () => void;
  marks: (marks: Record<string, FileMark>) => void;
  building: (building: boolean) => void;
}

export function watchTurns(p: TurnParts): () => void {
  let alive = true;
  let was = false;
  let before: Files | null = null;
  let stopPoll: (() => void) | null = null;
  const read = async () => {
    const after = await p.refresh();
    if (!alive || !after) return;
    // A run that was live before the first read: that read is the base.
    if (before === null) before = after;
    else p.marks(turnMarks(before, after));
  };
  const check = () => {
    const now = p.running();
    if (now === was) return;
    was = now;
    p.building(now);
    stopPoll?.();
    stopPoll = null;
    if (now) {
      before = p.stored();
      p.marks({});
      stopPoll = p.every(() => void read(), FILES_POLL_MS);
      return;
    }
    void read();
  };
  const stopSaves = p.onOwnSave((storedBefore, storedAfter) => {
    if (!alive || before === null) return;
    before = afterOwnSave(before, storedBefore, storedAfter);
    p.marks(turnMarks(before, storedAfter));
  });
  check();
  const stop = p.subscribe(check);
  return () => {
    alive = false;
    stopPoll?.();
    stopSaves();
    stop();
  };
}
