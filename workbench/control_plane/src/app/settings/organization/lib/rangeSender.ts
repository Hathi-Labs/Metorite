/**
 * rangeSender: the read of a chosen range, and the reason of a bad one, wait
 * until the inputs are quiet (ORG-USAGE-2d fix rounds 2 and 3).
 *
 * Owning spec: `project-docs/specs/launch_surface.md`, "As built: ORG-USAGE-2d,
 * the tab".
 *
 * A key in a date input can make a day that the admin did not mean, such as
 * `2026-01-23` on the way to `2026-12-20`. That day can be a real day that
 * the check refuses. So the sender rules both outputs of an edit:
 *
 * 1. **A good range** clears a reason on screen at once. Its read goes out
 *    after `RANGE_QUIET_MS` with no other edit, or at once on blur.
 * 2. **A bad range** shows its reason only after the same quiet time, or at
 *    once on blur. A reason on screen stays until then, so it does not
 *    flicker at each key.
 * 3. **On blur** the strict check of the gateway decides, so a cleared input
 *    says "Choose a start day and an end day.". The quiet time keeps the year
 *    guard: a year below 1000 still shows nothing.
 *
 * "Last 7 days" calls `cancel`, which drops both. The time comes from an
 * injected scheduler, so a test uses no real timer.
 */

import { checkDraft, checkUsageRange, type UsageRange } from "./usageTable";

/** The quiet time after the last edit, before the read or the reason. */
export const RANGE_QUIET_MS = 500;

/** Run *fn* after *ms*. It returns a cancel. */
export type Schedule = (fn: () => void, ms: number) => () => void;

export const timerSchedule: Schedule = (fn, ms) => {
  const id = setTimeout(fn, ms);
  return () => clearTimeout(id);
};

export interface RangeSender {
  /** One edit of the inputs, checked against *today*. */
  edit: (draft: UsageRange, today: string, send: (range: UsageRange) => void) => void;
  /** An input lost focus, or Download was pressed: act at once. */
  flush: () => void;
  /** "Last 7 days": drop the read and the reason that wait, and clear the reason. */
  cancel: () => void;
  /** It goes up at each edit and each cancel, so an old answer can see it is old. */
  version: () => number;
}

export function createRangeSender(
  showReason: (reason: string) => void,
  schedule: Schedule = timerSchedule,
  quietMs: number = RANGE_QUIET_MS,
): RangeSender {
  let stop: (() => void) | null = null;
  let waiting: (() => void) | null = null;
  let last: { draft: UsageRange; today: string } | null = null;
  let version = 0;

  const drop = () => {
    stop?.();
    stop = null;
    waiting = null;
  };

  return {
    edit: (draft, today, send) => {
      version += 1;
      drop();
      last = { draft, today };
      const { range, reason } = checkDraft(draft.start, draft.end, today);
      let act: () => void;
      if (range) {
        // A good value clears a reason on screen at once.
        showReason("");
        act = () => send(range);
      } else {
        // A bad value waits, and the reason on screen stays until then.
        act = () => showReason(reason);
      }
      const go = () => {
        stop = null;
        waiting = null;
        act();
      };
      waiting = go;
      stop = schedule(go, quietMs);
    },
    flush: () => {
      const go = waiting;
      if (go) {
        stop?.();
        go();
      }
      if (!last) return;
      // The admin left the field, so the strict check of the gateway speaks.
      const strict = checkUsageRange(last.draft.start, last.draft.end, last.today);
      if (!strict.range) showReason(strict.reason);
    },
    cancel: () => {
      version += 1;
      drop();
      last = null;
      showReason("");
    },
    version: () => version,
  };
}
