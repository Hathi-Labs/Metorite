/**
 * The saves and the Undo of the CRM settings cards (CRM-U17b-2a and U17b-3,
 * `crm_platform.md` §20.21). Pure, so a test with no DOM drives each rule.
 *
 * A settings control saves a whole value, such as the access rule or the map
 * of record names. Its Undo writes the OLD value again through the SAME
 * write path, and its redo writes the new one. Each entry puts a value in
 * place and adds nothing, so it is idempotent: `useAction` may run it twice
 * (rule 6 of `lib/useAction.ts`). A failed write throws, and the SaveMark
 * shows `UNDO_FAILED`.
 *
 * ⚠️ There is no conflict check. When another admin changes the same value
 * between the save and the Undo, the Undo wins and overwrites that change.
 * `lib/undo.ts` says the same ("undo wins"), and Projects works the same way.
 */

import type { ActionSpec } from "@/lib/useAction";
import type { UndoEntry } from "@/lib/undo";

import type { CrmAccess } from "./access";
import { CrmError } from "./api";
import { orderLanes } from "./board";
import { labelsBody, rowsOf, type NameRows } from "./recordNames";
import { ruleError, type BusinessRule, type RuleScope } from "./rules";
import { applyPatches, renumber, type PositionPatch } from "./settings";
import type { LostReason, Status, StatusKind } from "./types";
import { keepInScope } from "./undoScope";
import type { SourceLabels } from "./views";

export function putBack<T>(
  put: (value: T) => Promise<unknown>,
  before: T,
  after: T,
  label: string,
): UndoEntry {
  return {
    label,
    undo: async () => {
      await put(before);
    },
    redo: async () => {
      await put(after);
    },
  };
}

export type AccessValue = { access: CrmAccess; access_groups: string[] };

/**
 * The one write path of the Access card. The save, the Undo and the redo all
 * run it: the write first, then the mode read is dropped so the page sees it.
 */
export function accessPut(
  api: { saveAccess: (value: AccessValue) => Promise<unknown> },
  invalidate: () => void,
): (value: AccessValue) => Promise<void> {
  return async (value) => {
    await api.saveAccess(value);
    invalidate();
  };
}

/** The select and the groups are off while a write runs. */
export function accessSelectDisabled(phase: string): boolean {
  return phase === "running";
}

/** The rule as the card shows it. A missing or unknown value reads "admins only". */
export function storedAccess(
  access: string | undefined | null,
  groups: readonly string[] | undefined | null,
): AccessValue {
  const known = access === "everyone" || access === "groups" ? access : "admins";
  return { access: known, access_groups: [...(groups ?? [])] };
}

/** The save of the Access card: Undo writes the STORED rule back. */
export function accessSaveSpec(opts: {
  put: (value: AccessValue) => Promise<unknown>;
  stored: AccessValue;
  next: AccessValue;
}): ActionSpec<unknown> {
  const { put, stored, next } = opts;
  return keepInScope({
    write: () => put(next),
    undo: putBack(put, stored, next, "the access rule"),
    failure: "The access did not save. Try again.",
  });
}

/**
 * The save of the Record names card. `rows` are the typed boxes and `stored`
 * the last saved names. Undo writes the STORED names back, never the draft.
 */
export function namesSaveSpec(opts: {
  put: (body: ReturnType<typeof labelsBody>) => Promise<unknown>;
  rows: NameRows;
  stored: SourceLabels | null | undefined;
}): ActionSpec<unknown> {
  const { put, rows, stored } = opts;
  const after = labelsBody(rows);
  const before = labelsBody(rowsOf(stored));
  return keepInScope({
    write: () => put(after),
    undo: putBack(put, before, after, "the record names"),
    failure: "The record names did not save. Try again.",
  });
}

// ── Business rules (CRM-U17b-3) ────────────────────────────────────────────

export const REMOVE_FAILED = "That rule was not removed. Try again.";
export const RESTORE_FAILED = "The rule did not come back. Try again.";

export type RuleWrites = {
  addRule: (body: string, scope: RuleScope) => Promise<{ id: string }>;
  removeRule: (id: string) => Promise<unknown>;
};

/** A thrown failure with the words of `ruleError`, for the mark and the toast. */
async function worded<T>(work: () => Promise<T>, fallback: string): Promise<T> {
  try {
    return await work();
  } catch (err) {
    throw new Error(ruleError(err, fallback));
  }
}

/**
 * Remove one rule, with an Undo that writes it again.
 *
 * The create route takes the words and the scope only, so the rule that comes
 * back has a NEW id. `live` holds the id of the rule that stands now, or null
 * while it is removed. Each step reads it first, so a second Undo creates
 * nothing, and a redo removes the new id and never the old one. The steps run
 * in turn, so two calls at once also create one rule. A failed step leaves
 * `live` as it was, so the words stay for the next try.
 */
export function removeRuleSpec(opts: {
  api: RuleWrites;
  rule: Pick<BusinessRule, "id" | "body" | "scope">;
}): ActionSpec<void> {
  const { api, rule } = opts;
  const { body, scope } = rule;
  let live: string | null = rule.id;
  let queue: Promise<unknown> = Promise.resolve();
  const inTurn = (step: () => Promise<void>): Promise<void> => {
    const next = queue.then(step);
    queue = next.catch(() => {});
    return next;
  };

  const remove = () =>
    inTurn(async () => {
      if (live === null) return;
      const id = live;
      await worded(async () => {
        try {
          await api.removeRule(id);
        } catch (err) {
          // Someone removed the new copy already, so the redo has its result.
          const gone = id !== rule.id && err instanceof CrmError && err.code === "no_rule";
          if (!gone) throw err;
        }
      }, REMOVE_FAILED);
      live = null;
    });

  const restore = () =>
    inTurn(async () => {
      if (live !== null) return;
      live = (await worded(() => api.addRule(body, scope), RESTORE_FAILED)).id;
    });

  return keepInScope({
    write: remove,
    undo: { label: `removed the rule "${body}"`, undo: restore, redo: remove },
    failure: REMOVE_FAILED,
  });
}

// ── Pipeline settings (CRM-U17b-2b) ────────────────────────────────────────

export const ORDER_FAILED = "The order did not save. Try again.";
export const HIDE_FAILED = "The change did not save. Try again.";
export const RENAME_FAILED = "The name did not save. Try again.";

/** `useCrmStore().settingsWrite`: the write, then the re-read. It throws on a failed write. */
export type SettingsWrite = (work: () => Promise<unknown>) => Promise<void>;

/**
 * The order `wanted`, over the ids that exist now. An id that left the list is
 * dropped. An id that joined it stays, after the id it follows now. So an Undo
 * of an order never fails on a changed list, and never loses the new row.
 */
export function restoreOrder(wanted: readonly string[], current: readonly string[]): string[] {
  const now = new Set(current);
  const out = wanted.filter((id) => now.has(id));
  const placed = new Set(out);
  current.forEach((id, index) => {
    if (placed.has(id)) return;
    out.splice(index === 0 ? 0 : out.indexOf(current[index - 1]) + 1, 0, id);
    placed.add(id);
  });
  return out;
}

export type StageOrderApi = {
  listStatuses: (kind: StatusKind) => Promise<Status[]>;
  orderStatuses: (kind: StatusKind, ids: string[]) => Promise<unknown>;
  resetStatusOrder: (kind: StatusKind) => Promise<unknown>;
};

/**
 * A change of the stage order. A value is every id of the kind, in order, or
 * null for the Zoho order (no saved order, Mirror mode). Undo writes the value
 * that was STORED before. Undo and redo read the list first (`restoreOrder`).
 */
export function stageOrderSpec(opts: {
  api: StageOrderApi;
  write: SettingsWrite;
  kind: StatusKind;
  mode: "mirror" | "native";
  before: string[] | null;
  after: string[] | null;
  optimistic?: ActionSpec["optimistic"];
}): ActionSpec<void> {
  const { api, write, kind, mode, before, after, optimistic } = opts;
  const send = (ids: string[] | null) => (ids ? api.orderStatuses(kind, ids) : api.resetStatusOrder(kind));
  const put = (value: string[] | null) =>
    write(async () => {
      if (!value) return send(null);
      const rows = await api.listStatuses(kind);
      const lanes = orderLanes(rows.map((status) => ({ status, pipeline_position: null })), mode, new Map());
      return send(restoreOrder(value, lanes.map((lane) => lane.status.id)));
    });
  const what = kind === "deal" ? "the deal stages" : "the lead statuses";
  return keepInScope({
    write: () => write(() => send(after)),
    optimistic,
    undo: putBack(put, before, after, `moved ${what}`),
    failure: ORDER_FAILED,
  });
}

export type ReasonApi = {
  listLostReasons: () => Promise<LostReason[]>;
  patchLostReason: (id: string, body: { label?: string; hidden?: boolean; position?: number }) => Promise<unknown>;
};

/** Every patch is sent, then the first failure is thrown (`applyPatches`). */
async function sendPositions(api: ReasonApi, patches: PositionPatch[]): Promise<void> {
  const failures = await applyPatches(patches, (patch) =>
    api.patchLostReason(patch.id, { position: patch.position }),
  );
  if (failures.length) throw new Error(failures[0]);
}

/** A drag in the lost reasons. `before` and `after` are the ids in order. */
export function reasonOrderSpec(opts: {
  api: ReasonApi;
  write: SettingsWrite;
  before: string[];
  after: string[];
  patches: PositionPatch[];
  optimistic?: ActionSpec["optimistic"];
}): ActionSpec<void> {
  const { api, write, before, after, patches, optimistic } = opts;
  const put = (ids: string[]) =>
    write(async () => {
      const rows = [...(await api.listLostReasons())].sort((a, b) => a.position - b.position);
      const byId = new Map(rows.map((row) => [row.id, row]));
      const target = restoreOrder(ids, rows.map((row) => row.id)).map((id) => byId.get(id)!);
      await sendPositions(
        api,
        renumber(target)
          .filter((row) => row.position !== byId.get(row.id)!.position)
          .map((row) => ({ id: row.id, position: row.position })),
      );
    });
  return keepInScope({
    write: () => write(() => sendPositions(api, patches)),
    optimistic,
    undo: putBack(put, before, after, "moved the lost reasons"),
    failure: ORDER_FAILED,
  });
}

/** The Hidden box of one lost reason. Undo writes the stored value again. */
export function reasonHideSpec(opts: {
  api: ReasonApi;
  write: SettingsWrite;
  reason: Pick<LostReason, "id" | "label" | "hidden">;
  hidden: boolean;
  optimistic?: ActionSpec["optimistic"];
}): ActionSpec<void> {
  const { api, write, reason, hidden, optimistic } = opts;
  const put = (value: boolean) => write(() => api.patchLostReason(reason.id, { hidden: value }));
  return keepInScope({
    write: () => put(hidden),
    optimistic,
    undo: putBack(put, Boolean(reason.hidden), hidden, `${hidden ? "hid" : "showed"} "${reason.label}"`),
    failure: HIDE_FAILED,
  });
}

/** The rename of one lost reason. `onSaved` runs only when the write lands. */
export function reasonRenameSpec(opts: {
  api: ReasonApi;
  write: SettingsWrite;
  reason: Pick<LostReason, "id" | "label">;
  label: string;
  onSaved?: () => void;
}): ActionSpec<void> {
  const { api, write, reason, label, onSaved } = opts;
  const put = (value: string) => write(() => api.patchLostReason(reason.id, { label: value }));
  return keepInScope({
    write: async () => {
      await put(label);
      onSaved?.();
    },
    undo: putBack(put, reason.label, label, `renamed "${reason.label}"`),
    failure: RENAME_FAILED,
  });
}
