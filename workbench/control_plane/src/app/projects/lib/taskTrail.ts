/**
 * The trail of the task panel (task 7022): the tasks the reader left by a jump
 * from INSIDE the panel, oldest first. The panel's Back arrow walks it.
 *
 * Only a jump from the panel adds a step. A task opened from the board, the
 * list, the bell or a link starts a new trail, and a close clears it.
 *
 * Pure: the page holds the state and passes the loader in.
 */

export interface TrailStep {
  id: string;
  /** "#42", or null for a task with no number. */
  ref: string | null;
  title: string;
}

export type Trail = readonly TrailStep[];

/** A long walk drops its oldest steps. */
export const TRAIL_LIMIT = 50;

export const EMPTY_TRAIL: Trail = [];

/** The reader leaves `from` by a jump from inside the panel. */
export function pushStep(trail: Trail, from: TrailStep): Trail {
  return [...trail, from].slice(-TRAIL_LIMIT);
}

/**
 * The panel now shows `openedId`. A step that names the open task is no way
 * back, so it leaves the end of the trail. That covers a merge hop which
 * lands on the task the reader came from.
 */
export function arriveAt(trail: Trail, openedId: string): Trail {
  let end = trail.length;
  while (end > 0 && trail[end - 1].id === openedId) end -= 1;
  return end === trail.length ? trail : trail.slice(0, end);
}

/** The name of the arrow: the task it returns to. */
export function backLabel(step: TrailStep): string {
  return `Back to ${step.ref ? `${step.ref} ` : ""}${step.title}`;
}

/**
 * One step back. `load` answers null for a task that is gone (deleted, or no
 * access), and that step is skipped. So is a step that now leads to the open
 * task (it was merged into it). `task: null` means no step is left to open.
 *
 * Any other failure of `load` throws, and the caller keeps its trail.
 */
export async function stepBack<T extends { id: string }>(
  trail: Trail,
  openId: string,
  load: (id: string) => Promise<T | null>,
): Promise<{ task: T | null; rest: Trail }> {
  for (let i = trail.length - 1; i >= 0; i -= 1) {
    const task = await load(trail[i].id);
    if (task && task.id !== openId) return { task, rest: trail.slice(0, i) };
  }
  return { task: null, rest: EMPTY_TRAIL };
}
