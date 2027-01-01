/**
 * The application's undo/redo stack — the arithmetic half.
 *
 * One seam for every app (owner directive, 2026-08-31: *"we made it in a way in
 * which the undo/redo system we can do across the entire application for other
 * future apps as well"*). This module knows nothing about tasks, projects or
 * the network. It moves entries between two lists, and each app supplies what
 * an entry actually does.
 *
 * ── The model: a COMMAND, not a snapshot ──────────────────────────────────
 *
 * `/tasks` already had undo, built the other way: a snapshot of the rows before
 * a change, restored wholesale, one level deep, expiring after seven seconds.
 * That works for "I just deleted the wrong thing" and cannot become a history —
 * a second snapshot has to overwrite the first, because two snapshots of
 * overlapping state cannot both be true.
 *
 * A command carries its own inverse instead, so N of them compose. The app
 * captures the previous VALUE when it makes the change, and the inverse is
 * "put it back to that". Two edits to different fields of one task undo
 * independently and in order; two edits to the SAME field undo to the value
 * each one replaced, which is what a user means by pressing undo twice.
 *
 * ── What this deliberately does NOT do ────────────────────────────────────
 *
 * **No conflict detection.** Undo re-applies a value that was true when you
 * made the change. If somebody else has edited that field since, undo wins, the
 * same way any other write would. Making it safe would need a version on every
 * write path and a merge story for the refusal — real work, and not obviously
 * an improvement, since the alternative is an undo that sometimes refuses.
 * This is what Linear and Notion do, and it is a decision rather than an
 * oversight.
 *
 * **No persistence.** The stack lives in memory for the session. A reload
 * clears it, because the inverse of a change is a closure over state that no
 * longer exists after one.
 *
 * **No cross-scope undo.** See `SCOPE` on the provider: pressing undo must
 * never revert something you cannot see.
 */

/**
 * The patch that puts `before` back, given the patch that changed it.
 *
 * The inverse of a field patch is the SAME KEYS with the values they had — so
 * this reads only the keys the change touched and leaves the rest alone. An
 * undo that sent the whole record back would revert fields the user never
 * altered, including any a colleague changed in between.
 *
 * **A missing key inverts to `null`, not to absent.** Setting a start date on a
 * task that had none must undo to *no start date*; omitting the key would leave
 * the new value in place and make undo look like it silently did nothing. This
 * is the single most common way a hand-written inverse is wrong.
 */
export function inversePatch<V>(
  before: object,
  patch: Record<string, V>,
): Record<string, V | null> {
  const source = before as Record<string, unknown>;
  const out: Record<string, V | null> = {};
  for (const key of Object.keys(patch)) {
    const had = source[key];
    out[key] = had === undefined ? null : (had as V);
  }
  return out;
}

export interface UndoEntry {
  /**
   * What this entry did, in the past tense and lower case — "moved Landing
   * page A/B". Rendered as *"Undo moved …"*, so it must read as a completed
   * action rather than a command.
   */
  label: string;
  undo: () => Promise<void> | void;
  redo: () => Promise<void> | void;
  /**
   * True when the step was refused for good, so it can go neither back nor
   * forward. The runner asks after each run, and then drops the entry. Else it
   * stays as a step that does nothing, and one Ctrl+Z is lost on it (7427).
   */
  spent?: () => boolean;
}

/** The stack without *entry*. */
export function without(stack: UndoStack, entry: UndoEntry): UndoStack {
  return {
    past: stack.past.filter((e) => e !== entry),
    future: stack.future.filter((e) => e !== entry),
  };
}

export interface UndoStack {
  past: readonly UndoEntry[];
  future: readonly UndoEntry[];
}

export const EMPTY_UNDO: UndoStack = { past: [], future: [] };

/**
 * How many steps back you can go.
 *
 * Bounded because every entry holds closures over the values it needs to
 * restore, and an unbounded history is an unbounded retention of rows the user
 * may have deleted. Deep enough that reaching the end is a surprise.
 */
export const UNDO_DEPTH = 50;

/**
 * Push a newly performed action.
 *
 * **The future is discarded**, which is the classic rule and the right one: you
 * undid three steps, then did something new, and the three you undid are no
 * longer reachable — they described a state that branched away. Keeping them
 * would let redo jump you onto a timeline you left.
 */
export function record(
  stack: UndoStack,
  entry: UndoEntry,
  depth = UNDO_DEPTH,
): UndoStack {
  const past = [...stack.past, entry];
  return {
    past: past.length > depth ? past.slice(past.length - depth) : past,
    future: [],
  };
}

export function canUndo(stack: UndoStack): boolean {
  return stack.past.length > 0;
}

export function canRedo(stack: UndoStack): boolean {
  return stack.future.length > 0;
}

/** What the next undo would revert, for the button's tooltip. */
export function undoLabel(stack: UndoStack): string | null {
  return stack.past.at(-1)?.label ?? null;
}

/** What the next redo would repeat. */
export function redoLabel(stack: UndoStack): string | null {
  return stack.future.at(-1)?.label ?? null;
}

/**
 * Move one step back.
 *
 * Returns the entry to run AND the stack that assumes it succeeded. The caller
 * runs the IO and restores the previous stack if it throws — this module stays
 * synchronous and pure so the ORDERING rules can be tested without a network.
 */
export function stepBack(
  stack: UndoStack,
): { stack: UndoStack; entry: UndoEntry } | null {
  const entry = stack.past.at(-1);
  if (!entry) return null;
  return {
    entry,
    stack: {
      past: stack.past.slice(0, -1),
      future: [...stack.future, entry],
    },
  };
}

/** Move one step forward. The exact mirror of `stepBack`. */
export function stepForward(
  stack: UndoStack,
): { stack: UndoStack; entry: UndoEntry } | null {
  const entry = stack.future.at(-1);
  if (!entry) return null;
  return {
    entry,
    stack: {
      past: [...stack.past, entry],
      future: stack.future.slice(0, -1),
    },
  };
}

/**
 * The step that undoes ONE named entry, for the Undo button of its own toast.
 *
 * The newest entry moves the stack the way Ctrl+Z does. An entry that is in
 * the future was undone already, so it gives null. Any other entry (an older
 * one, or one a scope change cleared) runs in place and leaves the stack. Its
 * own state makes a later Ctrl+Z on it do nothing.
 */
export function stepBackTo(
  stack: UndoStack,
  entry: UndoEntry,
): { stack: UndoStack; entry: UndoEntry } | null {
  if (stack.past.at(-1) === entry) return stepBack(stack);
  if (stack.future.includes(entry)) return null;
  return { stack, entry };
}

/**
 * The stack after a step FAILED. The step did not happen, so it goes back to
 * its place.
 *
 * *now* can hold steps that came in while the failed one ran. Each one is
 * applied, so it stays:
 * - A failed Undo goes back UNDER them, because its change is still applied.
 * - A failed Redo leaves, because a new step discards the future (`record`).
 */
export function putBack(
  now: UndoStack,
  before: UndoStack,
  step: { stack: UndoStack; entry: UndoEntry },
  direction: "back" | "forward",
  depth = UNDO_DEPTH,
): UndoStack {
  if (now === step.stack) return before;
  if (direction === "forward") return without(now, step.entry);
  // The toast of an older entry ran in place, so the entry never left.
  if (step.stack === before) return now;
  const known = new Set(step.stack.past);
  const at = now.past.findIndex((e) => !known.has(e));
  const place = at < 0 ? now.past.length : at;
  const past = [...now.past.slice(0, place), step.entry, ...now.past.slice(place)];
  return { past: past.slice(-depth), future: now.future };
}

/** Where a runner keeps the stack, and how it says that a step runs. */
export interface UndoHost {
  read: () => UndoStack;
  write: (stack: UndoStack) => void;
  busy: (on: boolean) => void;
  /**
   * A number that changes each time the host empties the history, such as at a
   * change of the scope. A step that fails after that never comes back.
   */
  epoch?: () => number;
}

export interface UndoRunner {
  undo: () => Promise<void>;
  redo: () => Promise<void>;
  /** The toast's Undo for its own entry. See `stepBackTo`. */
  undoEntry: (entry: UndoEntry) => Promise<void>;
}

/**
 * Runs the steps, ONE at a time, for Ctrl+Z, the buttons AND each toast.
 *
 * Every entry does IO. Two steps at once against one row let the slower one
 * win, and that corrupts the row the stack protects. So a step that starts
 * while another runs does nothing. Before UNDO-1 fix round 1 (finding 6) only
 * Ctrl+Z and the buttons came here. A toast's Undo called its entry directly,
 * so a toast click and Ctrl+Z in one round trip sent two writes.
 *
 * The stack moves first, so the buttons update at once. A step that throws
 * goes back to its place (`putBack`), so the failed step is still the next one
 * when nothing else came in. The error goes to the caller.
 */
export function createUndoRunner(host: UndoHost): UndoRunner {
  let running = false;
  const run = async (
    pick: (stack: UndoStack) => { stack: UndoStack; entry: UndoEntry } | null,
    direction: "back" | "forward",
  ): Promise<void> => {
    if (running) return;
    const before = host.read();
    const step = pick(before);
    if (!step) return;
    const epoch = host.epoch?.();
    running = true;
    host.busy(true);
    host.write(step.stack);
    try {
      await (direction === "back" ? step.entry.undo() : step.entry.redo());
      // The stack of NOW: a new step can have come in while this one ran.
      if (step.entry.spent?.()) host.write(without(host.read(), step.entry));
    } catch (err) {
      if (host.epoch?.() === epoch) host.write(putBack(host.read(), before, step, direction));
      throw err;
    } finally {
      running = false;
      host.busy(false);
    }
  };
  return {
    undo: () => run(stepBack, "back"),
    redo: () => run(stepForward, "forward"),
    undoEntry: (entry) => run((stack) => stepBackTo(stack, entry), "back"),
  };
}
