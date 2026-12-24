"use client";

/**
 * `useAction`: the four beats of one write (`DESIGN_SYSTEM.md` §12, UXD-5
 * items 1 and 2, CRM-U17b-1).
 *
 *     const save = useAction();
 *     void save.run({
 *       write: () => api.setHidden(stage.id, next),
 *       optimistic: { apply: () => setHidden(next), rollback: () => setHidden(!next) },
 *       undo: { label: "hid Won", undo: () => api.setHidden(stage.id, !next), redo: () => api.setHidden(stage.id, next) },
 *       failure: "Could not save the stage. Try again.",
 *     });
 *     <SaveMark action={save} />
 *
 * One `useAction` serves one control. The rules live in the pure
 * `createActionRunner` below, so a test drives them with fake timers and no
 * DOM (`vitest.config.ts` runs in `node`). The hook only wires the runner to
 * React and to the one undo stack.
 *
 * The rules:
 *
 * 1. **One write at a time (M3).** A call while a write runs does nothing
 *    and gives `{ status: "skipped" }`. A double click saves once.
 * 2. **The 300 ms pending (M2).** `pending` turns true only after
 *    `PENDING_DELAY_MS`. A fast write shows no "Saving…" at all. Once it
 *    shows, it stays for `PENDING_HOLD_MS`, so it never flickers.
 *    ⚠️ This rule lives HERE. `Button loading` still shows at once, because
 *    every caller of `Button` depends on that.
 * 3. **Saved, then the mark fades.** `done` holds for `SAVED_MS` (the
 *    Confirm motion of §4b), or for `SAVED_UNDO_MS` when the write offers
 *    Undo, so a member has time to press it. That is the success toast time
 *    (M10).
 * 4. **Undo through the one stack.** A reversible write records its
 *    `UndoEntry` with `useUndo().record`, into the stack of
 *    `components/UndoProvider.tsx`. This file holds no stack. The Undo
 *    button runs the entry through `useUndo().undoEntry`, the same
 *    one-at-a-time gate as Ctrl+Z.
 * 5. **A failure keeps the input.** The runner rolls back the optimistic
 *    value and touches nothing else. The reason comes from `failureWords`,
 *    and `retry` runs the same write again.
 *
 * 6. **Each undo entry must be idempotent.** The Undo of the mark runs its
 *    entry through `stepBackTo` (`lib/undo.ts`). An entry that is no longer
 *    the newest runs in place and stays in the stack, so a later Ctrl+Z can
 *    run it again. "Put the value back to X" is safe to run twice. "Add one
 *    back" is not.
 * 7. **Ctrl+Z closes the Undo of the mark.** The stack holds a wrapper of
 *    the entry. When the wrapper runs, the mark stops offering Undo.
 * 8. **A throwing undo builder costs the Undo only.** The write landed, so
 *    the mark shows "Saved ✓" with no Undo, and nothing writes twice.
 *
 * Fence: `src/lib/useAction.test.ts`.
 */

import { useEffect, useState, useSyncExternalStore } from "react";

import { useUndo } from "@/components/UndoProvider";
import { failureWords } from "@/lib/failureWords";
import { SUCCESS_TIMEOUT } from "@/lib/toast";
import type { UndoEntry } from "@/lib/undo";

/** A write faster than this shows no "Saving…" (M2). */
export const PENDING_DELAY_MS = 300;
/** A "Saving…" that showed stays at least this long (M2). */
export const PENDING_HOLD_MS = 400;
/** How long "Saved ✓" shows before it fades (§4b Confirm). */
export const SAVED_MS = 1_500;
/** How long "Saved ✓" and its Undo show for a reversible write (M10). */
export const SAVED_UNDO_MS = SUCCESS_TIMEOUT;
/** The words when an undo fails and says nothing a member can use. */
export const UNDO_FAILED = "Could not undo the change. Try again.";

export type ActionPhase = "idle" | "running" | "done" | "failed";

export interface ActionState {
  phase: ActionPhase;
  /** True only after the write ran for `PENDING_DELAY_MS`. */
  pending: boolean;
  /** The reason of the last failure, in words a member reads. */
  error: string | null;
  /** The last write saved. An idle mark then fades "Saved ✓" out. */
  saved: boolean;
  /** The Undo of the last write is open. */
  canUndo: boolean;
  /** What the open Undo reverts, such as "hid Won". */
  undoLabel: string | null;
}

export const IDLE_ACTION: ActionState = {
  phase: "idle",
  pending: false,
  error: null,
  saved: false,
  canUndo: false,
  undoLabel: null,
};

export interface ActionSpec<T = unknown> {
  /** The write. It throws on a failure. */
  write: () => Promise<T>;
  /** A value the screen shows before the write lands, and how to put it back. */
  optimistic?: { apply: () => void; rollback: () => void };
  /** The undo of a reversible write, or a function that builds it from the result. */
  undo?: UndoEntry | ((result: T) => UndoEntry | null);
  /** The caller's own words for a failure that says nothing useful. */
  failure?: string;
}

export type ActionResult<T> =
  | { status: "done"; value: T }
  | { status: "failed"; error: string }
  | { status: "skipped" };

/** Where the runner sends an undo entry. `useUndo()` is the real host. */
export interface ActionHost {
  record: (entry: UndoEntry) => void;
  undoEntry: (entry: UndoEntry) => Promise<void>;
}

export interface ActionRunner {
  get: () => ActionState;
  subscribe: (listener: () => void) => () => void;
  run: <T>(spec: ActionSpec<T>) => Promise<ActionResult<T>>;
  /** Run the failed act again. It does nothing unless the last act failed. */
  retry: () => Promise<ActionResult<unknown>>;
  /** Undo the last write while its Undo is open. */
  undo: () => Promise<ActionResult<unknown>>;
  /** Point the runner at another host, such as a new undo API. */
  setHost: (next: ActionHost) => void;
  /** Stop the timers. The runner still works after it. */
  dispose: () => void;
}

const SKIPPED = { status: "skipped" } as const;

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** The rules of `useAction`, with no React. */
export function createActionRunner(first: ActionHost): ActionRunner {
  let host = first;
  let state: ActionState = IDLE_ACTION;
  const listeners = new Set<() => void>();
  let busy = false;
  let pendingTimer: ReturnType<typeof setTimeout> | null = null;
  let savedTimer: ReturnType<typeof setTimeout> | null = null;
  let pendingShownAt: number | null = null;
  let entry: UndoEntry | null = null;
  let again: (() => Promise<ActionResult<unknown>>) | null = null;

  const set = (patch: Partial<ActionState>) => {
    state = { ...state, ...patch };
    for (const listener of listeners) listener();
  };

  const stopTimers = () => {
    if (pendingTimer !== null) clearTimeout(pendingTimer);
    if (savedTimer !== null) clearTimeout(savedTimer);
    pendingTimer = null;
    savedTimer = null;
  };

  /**
   * One act: a write, or the undo of one. `body` gives the result and the
   * undo entry it recorded. `retryWith` runs the same act again.
   */
  const perform = async <T>(
    body: () => Promise<{ value: T; entry: UndoEntry | null }>,
    fallback: string | undefined,
    retryWith: () => Promise<ActionResult<unknown>>,
    showSaved: boolean,
  ): Promise<ActionResult<T>> => {
    if (busy) return SKIPPED;
    busy = true;
    stopTimers();
    entry = null;
    again = null;
    pendingShownAt = null;
    set({ phase: "running", pending: false, error: null, saved: false, canUndo: false, undoLabel: null });
    pendingTimer = setTimeout(() => {
      pendingTimer = null;
      pendingShownAt = Date.now();
      set({ pending: true });
    }, PENDING_DELAY_MS);

    let outcome: { ok: true; value: T; entry: UndoEntry | null } | { ok: false; error: string };
    try {
      const out = await body();
      outcome = { ok: true, value: out.value, entry: out.entry };
    } catch (err) {
      outcome = { ok: false, error: failureWords(err, fallback) };
    }

    if (pendingTimer !== null) clearTimeout(pendingTimer);
    pendingTimer = null;
    if (pendingShownAt !== null) {
      const left = PENDING_HOLD_MS - (Date.now() - pendingShownAt);
      if (left > 0) await wait(left);
    }
    busy = false;

    if (!outcome.ok) {
      again = retryWith;
      set({ phase: "failed", pending: false, error: outcome.error, saved: false, canUndo: false, undoLabel: null });
      return { status: "failed", error: outcome.error };
    }
    entry = outcome.entry;
    if (!showSaved) {
      set({ phase: "idle", pending: false, error: null, saved: false, canUndo: false, undoLabel: null });
      return { status: "done", value: outcome.value };
    }
    set({
      phase: "done",
      pending: false,
      error: null,
      saved: true,
      canUndo: entry !== null,
      undoLabel: entry?.label ?? null,
    });
    savedTimer = setTimeout(() => {
      savedTimer = null;
      set({ phase: "idle", canUndo: false, undoLabel: null });
    }, entry !== null ? SAVED_UNDO_MS : SAVED_MS);
    return { status: "done", value: outcome.value };
  };

  const run = <T>(spec: ActionSpec<T>): Promise<ActionResult<T>> =>
    perform<T>(
      async () => {
        spec.optimistic?.apply();
        let value: T;
        try {
          value = await spec.write();
        } catch (err) {
          // Only the optimistic value goes back. The member's input stays.
          spec.optimistic?.rollback();
          throw err;
        }
        // The write landed. A builder that throws costs the Undo only: a
        // failure here would make Try again send the write a second time.
        let made: UndoEntry | null = null;
        try {
          made = typeof spec.undo === "function" ? spec.undo(value) : spec.undo ?? null;
        } catch {
          made = null;
        }
        if (!made) return { value, entry: null };
        const original = made;
        // The stack holds this wrapper. When Ctrl+Z runs it, the mark closes
        // its own Undo, so it never offers an undo that already ran.
        const wrapped: UndoEntry = {
          label: original.label,
          undo: async () => {
            await original.undo();
            if (entry === wrapped && state.phase === "done") {
              stopTimers();
              entry = null;
              set({ phase: "idle", saved: false, canUndo: false, undoLabel: null });
            }
          },
          redo: original.redo,
        };
        host.record(wrapped);
        return { value, entry: wrapped };
      },
      spec.failure,
      () => run(spec),
      true,
    );

  const undoOf = (target: UndoEntry): Promise<ActionResult<unknown>> =>
    perform<unknown>(
      async () => {
        await host.undoEntry(target);
        return { value: undefined, entry: null };
      },
      UNDO_FAILED,
      () => undoOf(target),
      false,
    );

  return {
    get: () => state,
    subscribe: (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    run,
    retry: () => (state.phase === "failed" && again ? again() : Promise.resolve(SKIPPED)),
    undo: () => (state.phase === "done" && state.canUndo && entry ? undoOf(entry) : Promise.resolve(SKIPPED)),
    setHost: (next) => {
      host = next;
    },
    dispose: stopTimers,
  };
}

export interface UseAction extends ActionState {
  /** "Saved ✓" shows. */
  done: boolean;
  run: ActionRunner["run"];
  retry: ActionRunner["retry"];
  undo: ActionRunner["undo"];
}

/** One write at a time, with the four beats of §12. See the file note. */
export function useAction(): UseAction {
  const { record, undoEntry } = useUndo();
  // The runner is made once. The effect points it at the newest undo API.
  // Each write starts from an event, so it always runs after this effect.
  const [runner] = useState(() => createActionRunner({ record, undoEntry }));
  useEffect(() => {
    runner.setHost({ record, undoEntry });
  }, [runner, record, undoEntry]);
  useEffect(() => () => runner.dispose(), [runner]);
  const state = useSyncExternalStore(runner.subscribe, runner.get, runner.get);
  return { ...state, done: state.phase === "done", run: runner.run, retry: runner.retry, undo: runner.undo };
}
