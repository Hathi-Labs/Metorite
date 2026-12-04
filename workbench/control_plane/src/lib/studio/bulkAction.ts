/**
 * The bulk bar of a table workspace (`specs/studio_layouts.md` §4 L2, STU-LY-2b, task 3356).
 * Pure: no React.
 *
 * The owner chose declared actions only (answer `5e83e927`). A page names action ids in `bulk`.
 * A2 (`_check_bulk` of `studio_manifest.py`) holds the rules. This file reads them again and
 * fails closed: an id that it cannot read draws no button.
 *
 * - Two kinds of action run on one record id: an update of the table's object that has its own
 *   `set`, and the delete of that object.
 * - A viewer who may not write gets none. The door still checks each run.
 * - A button only asks. One Confirm sends one `door.run(action, {id})` for each selected record,
 *   one at a time. A failed record does not stop the next one. A second Confirm sends nothing.
 * - After the run the reads of the door drop once. A done record and a record that waits for an
 *   approval leave the selection, so a second press does not ask for them again. A failed record
 *   stays selected.
 *
 * Fence: `bulkAction.test.ts`.
 */
import { invalidate } from "@/lib/dataCache";
import { refusalText } from "./boardMove";
import { doorPrefix, type StudioDataDoor } from "./dataDoor";
import { MAX_BULK_ACTIONS } from "./manifest";
import { WAITING_SENTENCE, type DeclaredAction } from "./realDoor";
import { ACTION_FAILED, pressOnce } from "./TypedActionButton";

export interface BulkAction {
  /** The id of a declared action. */
  action: string;
  label: string;
  /** True for the delete of the object. The words of the question then say so. */
  remove: boolean;
}

const ACTION_ID = /^[a-z][a-z0-9_]{0,47}$/;
const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** "mark_done" reads "Mark done" when the action has no title. */
export function plainActionName(id: string): string {
  const words = id.replace(/_+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : id;
}

/**
 * The bulk actions that this member may run on a table of `object`, in the order of the page.
 * A viewer gets none, and so does an id that the door of the page does not hold, or an action
 * that one record id is not enough to run.
 */
export function bulkActionsFor(
  ids: readonly string[] | null | undefined,
  ctx: { actions: readonly DeclaredAction[]; owner: boolean },
  object: string,
): BulkAction[] {
  if (!ctx.owner || !Array.isArray(ids)) return [];
  const out: BulkAction[] = [];
  for (const id of [...new Set(ids)]) {
    // The door runs the first action of an id, so the first one wins here too.
    const a = ctx.actions.find((x) => x.id === id) as (DeclaredAction & { title?: unknown }) | undefined;
    if (!a) continue;
    const hasSet = isObject(a.set) && Object.keys(a.set).length > 0;
    const noSet = a.set === undefined || a.set === null || (isObject(a.set) && Object.keys(a.set).length === 0);
    const remove = a.uses === `object:${object}.delete` && noSet;
    if (!remove && !(a.uses === `object:${object}.update` && hasSet)) continue;
    const title = typeof a.title === "string" ? a.title.trim() : "";
    out.push({ action: a.id, label: title || plainActionName(a.id), remove });
    if (out.length >= MAX_BULK_ACTIONS) break;
  }
  return out;
}

/** Read the bulk actions back from the data of a table node. A bad item is dropped. */
export function parseBulkActions(raw: unknown): BulkAction[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((x): BulkAction[] => {
    if (!isObject(x) || typeof x.action !== "string" || !ACTION_ID.test(x.action)) return [];
    if (typeof x.label !== "string" || !x.label.trim() || typeof x.remove !== "boolean") return [];
    return [{ action: x.action, label: x.label, remove: x.remove }];
  }).slice(0, MAX_BULK_ACTIONS);
}

/** One record of a run: its id and the words that name it. */
export interface BulkTarget {
  id: string;
  name: string;
}

/** A record that the run did not finish: it failed, or it waits for an approval. */
export interface BulkProblem extends BulkTarget {
  waiting: boolean;
  /** The words of the door. */
  message: string;
}

export interface BulkResult {
  label: string;
  total: number;
  done: number;
  problems: BulkProblem[];
}

export interface BulkState {
  selected: ReadonlySet<string>;
  /** The open question: the action and the records that Confirm runs it on. */
  asking: { action: BulkAction; targets: BulkTarget[] } | null;
  running: boolean;
  /** The records that the door has answered in the run in flight. */
  answered: number;
  /** The result of the last run, until the member closes it or asks again. */
  result: BulkResult | null;
}

export interface BulkStore {
  getState(): BulkState;
  subscribe(fn: () => void): () => void;
  toggle(id: string): void;
  /** Drop the selection. */
  clear(): void;
  /** A new read: drop each selected id that is not in `present`. */
  keep(present: ReadonlySet<string>): void;
  /** A button was pressed: ask. `rows` are the rows of the read, in its order. Sends nothing. */
  ask(action: BulkAction, rows: readonly BulkTarget[]): void;
  /** Cancel, Escape or the close button. Sends nothing. A run in flight keeps the question. */
  cancel(): void;
  /** Confirm. Resolves with the result, or null when this press sent nothing. */
  confirm(): Promise<BulkResult | null>;
  /** Close the result. */
  dismiss(): void;
}

export function createBulkStore(door: StudioDataDoor): BulkStore {
  let state: BulkState = { selected: new Set(), asking: null, running: false, answered: 0, result: null };
  const listeners = new Set<() => void>();
  const busy = { current: false };
  const set = (next: Partial<BulkState>) => {
    state = { ...state, ...next };
    listeners.forEach((fn) => fn());
  };
  return {
    getState: () => state,
    subscribe(fn) {
      listeners.add(fn);
      return () => { listeners.delete(fn); };
    },
    toggle(id) {
      if (state.running) return;
      const selected = new Set(state.selected);
      if (!selected.delete(id)) selected.add(id);
      set({ selected });
    },
    clear() {
      if (!state.running) set({ selected: new Set() });
    },
    keep(present) {
      const selected = new Set([...state.selected].filter((id) => present.has(id)));
      if (selected.size === state.selected.size) return;
      // An open question follows the selection. A run in flight keeps the records that it was asked for.
      if (!state.asking || state.running) { set({ selected }); return; }
      const targets = state.asking.targets.filter((t) => present.has(t.id));
      set({ selected, asking: targets.length ? { ...state.asking, targets } : null });
    },
    ask(action, rows) {
      if (state.running) return;
      const seen = new Set<string>();
      const targets = rows.filter((r) => state.selected.has(r.id) && !seen.has(r.id) && !!seen.add(r.id));
      if (targets.length) set({ asking: { action, targets }, result: null, answered: 0 });
    },
    cancel() {
      if (!state.running) set({ asking: null });
    },
    dismiss: () => set({ result: null }),
    async confirm() {
      let result: BulkResult | null = null;
      await pressOnce(busy, async () => {
        const asked = state.asking;
        if (!asked) return;
        set({ running: true, answered: 0 });
        const problems: BulkProblem[] = [];
        const gone = new Set<string>();
        let done = 0;
        for (const target of asked.targets) {
          try {
            const res = await door.run(asked.action.action, { id: target.id });
            if (res && res.ok === true) {
              done += 1;
              gone.add(target.id);
            } else if (res && res.message === WAITING_SENTENCE) {
              // A 202: a card waits and nothing is written. It is not done, and it must not be asked twice.
              gone.add(target.id);
              problems.push({ ...target, waiting: true, message: WAITING_SENTENCE });
            } else {
              problems.push({ ...target, waiting: false, message: refusalText(res) });
            }
          } catch {
            problems.push({ ...target, waiting: false, message: ACTION_FAILED });
          }
          set({ answered: state.answered + 1 });
        }
        invalidate(doorPrefix(door));
        result = { label: asked.action.label, total: asked.targets.length, done, problems };
        set({
          running: false, asking: null, result,
          selected: new Set([...state.selected].filter((id) => !gone.has(id))),
        });
      });
      return result;
    },
  };
}

const records = (n: number): string => `${n} ${n === 1 ? "record" : "records"}`;

/** The count line of the bar. `hidden` rows are selected and the "Filter rows" box hides them. */
export function bulkCountLine(selected: number, hidden: number): string {
  return `${selected} selected${hidden > 0 ? `, ${hidden} hidden by the filter box` : ""}`;
}

/** The words of the question. They name the action and the count, and a delete says that it stays done. */
export function bulkCopy(action: BulkAction, count: number, hidden: number): {
  heading: string; body: string; note: string | null; confirmLabel: string;
} {
  return {
    heading: `${action.label}?`,
    body: action.remove
      ? `This deletes ${records(count)} for good. You cannot undo it.`
      : `This runs “${action.label}” on ${records(count)}, one at a time. The app checks each change before it keeps it.`,
    note: hidden > 0
      ? `The filter box hides ${records(hidden)} of this selection. The action runs on ${hidden === 1 ? "it" : "them"} too.`
      : null,
    confirmLabel: action.remove ? `Delete ${records(count)}` : action.label,
  };
}

/** The one line of a result: what is done, what waits and what failed. */
export function bulkSummary(r: BulkResult): string {
  const waiting = r.problems.filter((p) => p.waiting).length;
  const failed = r.problems.length - waiting;
  return [
    `${r.label}: ${r.done} of ${records(r.total)} done.`,
    waiting ? `${waiting} waiting for approval.` : "",
    failed ? `${failed} failed.` : "",
  ].filter(Boolean).join(" ");
}
