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
import { labelsBody, rowsOf, type NameRows } from "./recordNames";
import { ruleError, type BusinessRule, type RuleScope } from "./rules";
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
