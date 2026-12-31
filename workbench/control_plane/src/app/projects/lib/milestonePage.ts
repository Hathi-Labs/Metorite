/**
 * The page of a milestone, in the task card (WS-39 SP-8b,
 * `project_management_app.md` §13.10.4). Pure: no React and no fetch.
 *
 * The gateway computes the state and the counts. This file words them and
 * builds the save. It never computes a state.
 *
 * **The form loses nothing.** `PUT` replaces the whole contract. So
 * `contractBody` starts from the last contract that the server gave, copies
 * each part that the card does not show, and changes only the one thing that
 * the member changed.
 */

/** One acceptance check, as the server keeps it. */
import { failureWords } from "@/lib/failureWords";

import type { MilestoneState } from "./api";
import type { EpicRollup } from "./epicRollup";
import { flagFromTypes } from "./planView";
import { isResolved } from "./relations";

export interface ContractCheck {
  id: string;
  text: string;
  done: boolean;
  evidence: string | null;
}

/** The contract as `GET` gives it. `updated_by` and `updated_at` are read only. */
export interface MilestoneContract {
  outcome: string | null;
  acceptance: ContractCheck[];
  out_of_scope: string | null;
  risk_tier: string | null;
  appetite_credits: number | null;
  appetite_review_hours: number | null;
  workstream: string | null;
  spec_link: string | null;
  updated_by?: string | null;
  updated_at?: string | null;
}

export interface ContractRead {
  task_id: string;
  is_epic: boolean;
  epic_contract: MilestoneContract | null;
  /** The version of the task, for `If-Match`. */
  version: string;
}

/** The body of `PUT`. A check that the card adds has no id yet. */
export interface ContractBody {
  epic_contract: Omit<MilestoneContract, "updated_by" | "updated_at" | "acceptance"> & {
    acceptance: (Omit<ContractCheck, "id"> & { id?: string })[];
  };
}

export const MAX_OUTCOME_CHARS = 500;
export const MAX_CHECK_CHARS = 300;
export const MAX_EVIDENCE_CHARS = 1000;
export const MAX_OUT_OF_SCOPE_CHARS = 2000;

// ── The gate ────────────────────────────────────────────────────────────────

export interface MilestoneRollup {
  slices: { done: number; total: number };
  hidden: number;
  state: MilestoneState | null;
  estimate_mins?: EpicRollup["estimate_mins"];
  waits?: EpicRollup["waits"];
}

/**
 * True when the card draws the page of a milestone.
 *
 * The gateway puts the `state` KEY in the roll-up only for a milestone, and
 * only where `PROJECTS_PLAN_VIEW_ORGS` is on (`tasks.get_task`). The value can
 * be null: open tasks and no date. So the test is the key, never the value.
 * The roll-up of a Goal has `slices` and no `state`.
 */
export function isMilestoneRollup(rollup: unknown): rollup is MilestoneRollup {
  return (
    typeof rollup === "object" && rollup !== null && "state" in rollup && "slices" in rollup
  );
}

// The types that are a milestone while the flag is on. A card of such a type
// waits from its first paint, so nothing moves under the pointer
// (`DESIGN_SYSTEM.md` M1). The browser keeps them for the next page load.
const TYPES_KEY = "projects.milestoneTypes";

function storedTypes(): string[] {
  try {
    const kept: unknown = JSON.parse(globalThis.localStorage?.getItem(TYPES_KEY) ?? "[]");
    // Another value under the key must not stop the module from loading.
    return Array.isArray(kept) ? kept.filter((id): id is string => typeof id === "string") : [];
  } catch {
    return [];
  }
}

const milestoneTypes = new Set<string>(storedTypes());

export function rememberMilestoneType(typeId: string | null | undefined, is: boolean): void {
  if (!typeId) return;
  if (milestoneTypes.has(typeId) === is) return;
  if (is) milestoneTypes.add(typeId);
  else milestoneTypes.delete(typeId);
  try {
    globalThis.localStorage?.setItem(TYPES_KEY, JSON.stringify([...milestoneTypes]));
  } catch {
    // A full or closed store costs one move of the card, and nothing else.
  }
}

/** The type list of a project names its milestone types, where the flag is on. */
export function rememberEpicTypes(
  types: Parameters<typeof flagFromTypes>[0] & readonly { id: string }[],
): void {
  if (!flagFromTypes(types)) return;
  for (const type of types as readonly { id: string; is_epic?: boolean | null }[]) {
    if (type.is_epic) rememberMilestoneType(type.id, true);
  }
}

export function knownMilestoneType(typeId: string | null | undefined): boolean {
  return Boolean(typeId) && milestoneTypes.has(typeId as string);
}

// ── The words ───────────────────────────────────────────────────────────────

/** "1 of 3 checks passed", or null when there is no check. */
export function checksText(checks: readonly Pick<ContractCheck, "done">[]): string | null {
  if (checks.length === 0) return null;
  const passed = checks.filter((c) => c.done).length;
  return `${passed} of ${checks.length} ${checks.length === 1 ? "check" : "checks"} passed`;
}

/**
 * "Mark it done" shows when the server says Met and the milestone is still
 * open. Met with an open status means that each task and each check is closed
 * (§13.10.8 rule 4).
 */
export function canMarkDone(
  state: MilestoneState | null,
  category: string | null | undefined,
  readOnly: boolean,
): boolean {
  return !readOnly && state?.code === "met" && !isResolved(category);
}

// ── The save ────────────────────────────────────────────────────────────────

export type ContractEdit =
  /** `base` is the saved text that the member started from. */
  | { kind: "outcome"; text: string; base: string }
  | { kind: "outOfScope"; text: string; base: string }
  | { kind: "addCheck"; text: string }
  /** `checkText` is the text of the check that the member saw or wrote about. */
  | { kind: "removeCheck"; id: string; checkText?: string }
  | { kind: "tick"; id: string; done: boolean; checkText?: string }
  | { kind: "evidence"; id: string; evidence: string; base: string; checkText?: string }
  /** Undo of a removal: the same check, with the same id, in its place. */
  | { kind: "restoreCheck"; check: ContractCheck; index: number };

const orNull = (value: string) => value.trim() || null;

/** The whole contract to send: the server's own, plus the one change. */
export function contractBody(
  server: MilestoneContract | null,
  edit: ContractEdit,
): ContractBody {
  let acceptance: ContractBody["epic_contract"]["acceptance"] = (server?.acceptance ?? []).map(
    (c) => ({ id: c.id, text: c.text, done: c.done, evidence: c.evidence }),
  );
  if (edit.kind === "addCheck") {
    acceptance = [...acceptance, { text: edit.text.trim(), done: false, evidence: null }];
  } else if (edit.kind === "removeCheck") {
    acceptance = acceptance.filter((c) => c.id !== edit.id);
  } else if (edit.kind === "restoreCheck") {
    const { id, text, done, evidence } = edit.check;
    if (!acceptance.some((c) => c.id === id || c.text === text)) {
      acceptance = [...acceptance];
      acceptance.splice(edit.index, 0, { id, text, done, evidence });
    }
  } else if (edit.kind === "tick") {
    acceptance = acceptance.map((c) => (c.id === edit.id ? { ...c, done: edit.done } : c));
  } else if (edit.kind === "evidence") {
    acceptance = acceptance.map((c) =>
      c.id === edit.id ? { ...c, evidence: orNull(edit.evidence) } : c,
    );
  }
  return {
    epic_contract: {
      outcome: edit.kind === "outcome" ? orNull(edit.text) : (server?.outcome ?? null),
      acceptance,
      out_of_scope:
        edit.kind === "outOfScope" ? orNull(edit.text) : (server?.out_of_scope ?? null),
      risk_tier: server?.risk_tier ?? null,
      appetite_credits: server?.appetite_credits ?? null,
      appetite_review_hours: server?.appetite_review_hours ?? null,
      workstream: server?.workstream ?? null,
      spec_link: server?.spec_link ?? null,
    },
  };
}

/** Where a refusal shows. */
export type ContractField = "outcome" | "outOfScope" | "addCheck" | `check:${string}`;

export function fieldOf(edit: ContractEdit): ContractField {
  if (edit.kind === "outcome" || edit.kind === "outOfScope" || edit.kind === "addCheck") {
    return edit.kind;
  }
  if (edit.kind === "restoreCheck") return `check:${edit.check.id}`;
  return `check:${edit.id}`;
}

export const STALE_TEXT =
  "Somebody else changed this. We read the milestone again and kept your text. Check it, then save again.";
export const STALE_TICK =
  "Somebody else changed this check. We read the milestone again. Look at it, then try again.";
export const GONE_TEXT = "Somebody else removed this check. Nothing was saved.";

/** Why this edit no longer fits *server*, or null when it still does. */
export function conflictOf(
  before: MilestoneContract | null,
  server: MilestoneContract | null,
  edit: ContractEdit,
): string | null {
  if (edit.kind === "addCheck" || edit.kind === "restoreCheck") return null;
  if (edit.kind === "outcome") return (server?.outcome ?? "") === edit.base ? null : STALE_TEXT;
  if (edit.kind === "outOfScope") {
    return (server?.out_of_scope ?? "") === edit.base ? null : STALE_TEXT;
  }
  const now = server?.acceptance.find((c) => c.id === edit.id);
  if (!now) return edit.kind === "removeCheck" ? null : GONE_TEXT;
  const was = before?.acceptance.find((c) => c.id === edit.id);
  // A reworded check is another check: nothing of the member lands on it.
  if (was && was.text !== now.text) return STALE_TICK;
  // A save that waited in the queue starts from a newer read. So the text that
  // the member saw counts too.
  if (edit.checkText !== undefined && edit.checkText !== now.text) return STALE_TICK;
  if (edit.kind === "evidence") {
    return (now.evidence ?? "") === edit.base ? null : STALE_TEXT;
  }
  const same = was && was.done === now.done && was.evidence === now.evidence;
  return same ? null : STALE_TICK;
}

/** What the card last read. */
export interface ContractSnapshot {
  contract: MilestoneContract | null;
  version: string;
}

export interface ContractIo {
  read(): Promise<ContractRead>;
  write(body: ContractBody, version: string): Promise<ContractRead>;
}

export type SaveResult =
  /** `sentOn` is the contract that the saved body was built on. */
  | { ok: true; snapshot: ContractSnapshot; sentOn: MilestoneContract | null }
  | { ok: false; snapshot: ContractSnapshot; message: string };

const snapshotOf = (read: ContractRead): ContractSnapshot => ({
  contract: read.epic_contract,
  version: read.version,
});

const statusOf = (err: unknown) => (err as { status?: number } | null)?.status;
const messageOf = (err: unknown) => failureWords(err, "The gateway did not answer.");

export const NOT_READ_TEXT =
  "Not saved. The milestone is not read yet. Read it again, then try again.";

/**
 * Save one edit with `If-Match`.
 *
 * A 412 means that the version moved. A new date, a new name or a new status
 * moves it too, and none of those touches the contract. So the card reads the
 * contract again. When the thing that the member changed is as it was, the
 * card sends the edit once more, on the fresh contract. When somebody else
 * changed that same thing, nothing is sent: the card shows the new value, keeps
 * the text of the member and says so.
 */
export async function saveEdit(
  io: ContractIo,
  snapshot: ContractSnapshot,
  edit: ContractEdit,
): Promise<SaveResult> {
  // A save with no version has no `If-Match`, and could wipe the contract.
  if (!snapshot.version) return { ok: false, snapshot, message: NOT_READ_TEXT };
  const early = conflictOf(snapshot.contract, snapshot.contract, edit);
  if (early) return { ok: false, snapshot, message: early };
  let current = snapshot;
  for (let attempt = 0; ; attempt += 1) {
    try {
      const saved = await io.write(contractBody(current.contract, edit), current.version);
      return { ok: true, snapshot: snapshotOf(saved), sentOn: current.contract };
    } catch (err) {
      if (statusOf(err) !== 412) return { ok: false, snapshot: current, message: messageOf(err) };
      let fresh: ContractSnapshot;
      try {
        fresh = snapshotOf(await io.read());
      } catch (readErr) {
        return {
          ok: false,
          snapshot: current,
          message: `Somebody else changed this, and the new read failed. ${messageOf(readErr)} Try again.`,
        };
      }
      if (!fresh.version) return { ok: false, snapshot: current, message: NOT_READ_TEXT };
      const conflict = conflictOf(current.contract, fresh.contract, edit);
      if (conflict) return { ok: false, snapshot: fresh, message: conflict };
      if (attempt > 0) {
        return {
          ok: false,
          snapshot: fresh,
          message: "This milestone keeps changing. Your text is still here. Save it again.",
        };
      }
      current = fresh;
    }
  }
}
