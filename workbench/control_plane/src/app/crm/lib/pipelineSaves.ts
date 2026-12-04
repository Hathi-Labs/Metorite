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

/** `bare`: a mark inside a block that has its own padding (CRM-U17b-2c). */
export type MarkAt = "row" | "list" | "bare";

/**
 * The line of a mark, under its row or at the foot of its list. A mark lies
 * over nothing, and it moves no control above it. Idle, the line has no height,
 * no padding and no border, so the screen is as it was with no mark.
 * `h-0 overflow-hidden` keeps the mark mounted, unlike `hidden`.
 */
export function markLineClass(phase: string, at: MarkAt): string {
  if (phase === "idle") return "h-0 overflow-hidden";
  const line =
    at === "row" ? "flex px-4 pb-2" : at === "list" ? "flex border-t border-border px-4 py-2" : "flex pt-1";
  // The shell's ask bar floats over the foot of the page. The margin makes the
  // scroll of a failure (`revealFailedMark`) stop above it.
  return phase === "failed" ? `${line} scroll-mb-20` : line;
}

/**
 * A long list can put a failed mark off the screen, so its line scrolls into
 * view. Only a failure scrolls. The caller runs this on a change of phase, so
 * one failure scrolls once. "instant" never animates, for each motion setting.
 */
export function revealFailedMark(phase: string, line: Pick<Element, "scrollIntoView"> | null): void {
  if (phase === "failed") line?.scrollIntoView({ block: "nearest", behavior: "instant" });
}
