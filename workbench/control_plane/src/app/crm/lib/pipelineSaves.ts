/**
 * What each control of the pipeline settings decides when it saves
 * (CRM-U17b-2b, `crm_platform.md` §20.21): the value that Undo puts back, the
 * spec, when the control is off, and what the mark gets. `PipelineSettings`
 * only calls these and draws. The specs themselves are in `./saveUndo.ts`.
 *
 * `moved` and `written` hold what the screen wrote until a re-read brings new
 * rows. So when a re-read fails, the next Undo still puts back what the server
 * holds, and not the older served value.
 */

import type { ActionSpec } from "@/lib/useAction";

import * as api from "./api";
import {
  reasonHideSpec,
  reasonOrderSpec,
  reasonRenameSpec,
  stageOrderSpec,
  type SettingsWrite,
} from "./saveUndo";
import { reorder } from "./settings";
import { useCrmStore } from "./store";
import type { LostReason, StatusKind } from "./types";

/** The write of each settings control: the store, at the time of the write. */
export const settingsWrite: SettingsWrite = (work) => useCrmStore.getState().settingsWrite(work);

/** A control is off while any settings write runs, or while its own act runs. */
export function writeBusy(saving: boolean, phase: string): boolean {
  return saving || phase === "running";
}

/** The order that the screen wrote. `ids` null: the Zoho order. */
export type MovedOrder = { ids: string[] | null } | null;

export type StageOrderView = {
  /** Every id of the kind, in the order on screen. */
  fullIds: string[];
  /** The order that Undo puts back. Null: the Zoho order. */
  stored: string[] | null;
  /** A saved order exists. */
  saved: boolean;
};

export function stageOrderView(opts: {
  mode: "mirror" | "native";
  moved: MovedOrder;
  /** A row carries `admin_order`. */
  adminOrder: boolean;
  /** The ids of the served rows, in board order. */
  servedIds: string[];
}): StageOrderView {
  const { mode, moved, adminOrder, servedIds } = opts;
  const fullIds = moved?.ids ?? servedIds;
  const saved = moved ? moved.ids !== null : adminOrder;
  const zoho = moved ? moved.ids === null : mode === "mirror" && !adminOrder;
  return { fullIds, stored: zoho ? null : fullIds, saved };
}

/** One order save of a stage list: a move, "Custom" or "Same as Zoho". */
export function stageSave(opts: {
  kind: StatusKind;
  mode: "mirror" | "native";
  stored: string[] | null;
  ids: string[] | null;
  moved: MovedOrder;
  setMoved: (next: MovedOrder) => void;
}): ActionSpec<void> {
  const { kind, mode, stored, ids, moved, setMoved } = opts;
  return stageOrderSpec({
    api,
    write: settingsWrite,
    kind,
    mode,
    before: stored,
    after: ids,
    optimistic: { apply: () => setMoved({ ids }), rollback: () => setMoved(moved) },
  });
}

/** A drop in the lost reasons, or null when it writes nothing. */
export function reasonDrop(opts: {
  /** The rows on screen. */
  rows: LostReason[];
  moved: LostReason[] | null;
  from: number | null;
  to: number;
  busy: boolean;
  setMoved: (next: LostReason[] | null) => void;
}): ActionSpec<void> | null {
  const { rows, moved, from, to, busy, setMoved } = opts;
  if (from === null || busy) return null;
  const plan = reorder(rows, from, to);
  if (plan.patches.length === 0) return null;
  return reasonOrderSpec({
    api,
    write: settingsWrite,
    before: rows.map((r) => r.id),
    after: plan.items.map((r) => r.id),
    patches: plan.patches,
    optimistic: { apply: () => setMoved(plan.items), rollback: () => setMoved(moved) },
  });
}

/** What one lost reason row wrote, over its served row. */
export type WrittenReason = { label?: string; hidden?: boolean };

export function hideSave(opts: {
  /** The served row with `written` over it. */
  current: LostReason;
  hidden: boolean;
  written: WrittenReason;
  setWritten: (next: WrittenReason) => void;
}): ActionSpec<void> {
  const { current, hidden, written, setWritten } = opts;
  return reasonHideSpec({
    api,
    write: settingsWrite,
    reason: current,
    hidden,
    optimistic: { apply: () => setWritten({ ...written, hidden }), rollback: () => setWritten(written) },
  });
}

/** The store key of the typed name of one lost reason. */
export const reasonDraftKey = (id: string): string => `reason:${id}`;

/**
 * The rename of one lost reason. When it lands, the saved draft leaves the
 * store. Text that the member typed after a failed save stays.
 */
export function renameSave(opts: {
  current: LostReason;
  next: string;
  written: WrittenReason;
  setWritten: (next: WrittenReason) => void;
}): ActionSpec<void> {
  const { current, next, written, setWritten } = opts;
  return reasonRenameSpec({
    api,
    write: settingsWrite,
    reason: current,
    label: next,
    onSaved: () => {
      const store = useCrmStore.getState();
      const key = reasonDraftKey(current.id);
      const typed = store.settingsDrafts[key]?.value;
      if (typeof typed !== "string" || typed.trim() === next) store.setSettingsDraft(key, null);
      setWritten({ ...written, label: next });
    },
  });
}

/** One mark serves a row. After a rename, Try again saves the text on screen. */
export function rowMark<T extends object>(action: T, renamed: boolean, save: () => void): T {
  return renamed ? { ...action, retry: save } : action;
}

/**
 * The room of the row mark. At `sm` and wider it keeps a column. Below, it
 * lies over the right end of the name box, so a row is as high as before. Only
 * a failure takes its own line.
 */
export function rowMarkClass(phase: string): string {
  if (phase === "failed") return "w-full sm:w-32";
  const over = "w-auto max-sm:absolute max-sm:right-1 max-sm:top-1/2 max-sm:-translate-y-1/2 sm:w-32";
  return phase === "idle"
    ? `${over} max-sm:pointer-events-none`
    : `${over} max-sm:rounded-md max-sm:bg-card max-sm:px-1.5`;
}

/**
 * The room of a list mark, beside the title. Below `sm` it lies at the right
 * end of the title line, so a button beside the title never pushes it to a new
 * line. Only a failure takes its own line.
 */
export function headMarkClass(phase: string): string {
  if (phase === "failed") return "-my-0.5";
  const over = "-my-0.5 w-auto max-sm:absolute max-sm:right-0 max-sm:top-1/2 max-sm:-translate-y-1/2 sm:w-48";
  return phase === "idle" ? `${over} max-sm:pointer-events-none` : over;
}
