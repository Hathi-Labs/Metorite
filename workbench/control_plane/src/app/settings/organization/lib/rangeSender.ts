/**
 * rangeSender: the read of a chosen range waits until the inputs are quiet
 * (ORG-USAGE-2d fix round 2).
 *
 * Owning spec: `project-docs/specs/launch_surface.md`, "As built: ORG-USAGE-2d,
 * the tab".
 *
 * A key in a date input can make a full date that the admin did not mean,
 * such as `2026-01-17` on the way to `2026-12-17`. So an edit that passes the
 * check sends its read only after `RANGE_QUIET_MS` with no other edit, or at
 * once when the input loses focus. An edit with no range cancels the read
 * that waits. "Last 7 days" does not come here: it applies at once.
 *
 * The time comes from an injected scheduler, so a test uses no real timer.
 */

import type { UsageRange } from "./usageTable";

/** The quiet time after the last edit, before the read goes out. */
export const RANGE_QUIET_MS = 500;

/** Run *fn* after *ms*. It returns a cancel. */
export type Schedule = (fn: () => void, ms: number) => () => void;

export const timerSchedule: Schedule = (fn, ms) => {
  const id = setTimeout(fn, ms);
  return () => clearTimeout(id);
};

export interface RangeSender {
  /** One edit. A range waits for the quiet time. Null cancels the wait. */
  edit: (range: UsageRange | null, send: (range: UsageRange) => void) => void;
  /** The input lost focus: send the range that waits, at once. */
  flush: () => void;
  /** Drop the range that waits, with no read. */
  cancel: () => void;
  /** It goes up at each edit and each cancel, so an old answer can see it is old. */
  version: () => number;
}

export function createRangeSender(
  schedule: Schedule = timerSchedule,
  quietMs: number = RANGE_QUIET_MS,
): RangeSender {
  let stop: (() => void) | null = null;
  let waiting: (() => void) | null = null;
  let version = 0;

  const cancel = () => {
    version += 1;
    stop?.();
    stop = null;
    waiting = null;
  };

  return {
    edit: (range, send) => {
      cancel();
      if (!range) return;
      const go = () => {
        stop = null;
        waiting = null;
        send(range);
      };
      waiting = go;
      stop = schedule(go, quietMs);
    },
    flush: () => {
      const go = waiting;
      if (!go) return;
      stop?.();
      go();
    },
    cancel,
    version: () => version,
  };
}
