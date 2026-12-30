import { create } from "zustand";
import { dropIndexFor } from "@/lib/boardDrop";
import type { PanelAnchor } from "@/components/ui/AnchoredPanel";
import { closesTask, landingLane, stageLanes } from "@/lib/statusCategory";
import {
  type CascadeChange,
  archiveReceipt,
  bulkSubtaskSummary,
  bulkSummaryLine,
  completeReceipt,
  openSubtasks,
  revertCascade,
  revertSummary,
} from "@/lib/subtaskCascade";
import {
  LensPartialFailure,
  type LensLane,
  type LensLedProject,
  type LensMoveRequest,
  lensFetchToday,
  lensGetItem,
  lensSetStatusId,
} from "./lens";
import {
  type NextCategory,
  nextCategoryOf,
  noLaneMessage,
} from "./statusCategory";
import { type ReceiptPlace, doneReceipt, moveReceipt } from "./statusReceipt";
import { ProjectsApiError, projectsApi } from "@/app/projects/lib/api";
import { startOfAdd } from "@/app/projects/lib/myTasks";
import { dueInstantForDay } from "@/app/projects/lib/quickAdd";
import {
  type DeferredCommit,
  type PromoteOutcome,
  PROMOTE_UNDO_MS,
  deferCommit,
  promoteToast,
} from "./promote";
import type { InboxSource } from "./inbox";
import { parentFactOf } from "./subtaskRows";
import { type TaskPlace, VIEW_TITLES, removalReceipt } from "./viewTitles";
import { type RemovalScope, canPurge, placeOf, purgeable } from "./removal";
import { type CaptureLineState, type Filed, type FilingWords, filingBody, filingManyWords, filingRefused, filingWords, homeOf, keptManyWords, manyRefused } from "./captureLine";
import { type CaptureDestination, parseProjectToken } from "./quickAdd";
import {
  allSelected,
  clickSelect,
  prune,
  type SelectionState,
} from "@/lib/selection";
import {
  Disposition,
  Energy,
  TaskContext,
  MyTask,
  MyTasksProject,
  Person,
  OrgPerson,
  OrgPersonWrite,
  ProviderKind,
  Target,
  ViewKey,
} from "./types";
import {
  CONNECTED_PROVIDERS,
  MOCK_CONTEXTS,
  MOCK_ITEMS,
  MOCK_PEOPLE,
  MOCK_PROJECTS,
  type ConnectedProvider,
} from "./mockData";
import { isInToday } from "./today";
import { browserTimeZone, isCalendarItem, isTickled, localDate } from "./utils";
import { rememberMemberZone } from "@/lib/shell/memberZone";
import { zoneToSave } from "@/lib/shell/saveZone";
import {
  clarifyChangesSharedTask,
  clarifyQueue,
  isClarifiable,
  isPersonalTask,
  weightPatch,
} from "./clarify";
import { type SyncState, canPush } from "./syncState";
import {
  DEFAULT_FILTERS,
  DEFAULT_SORT,
  rankForDrop,
  type GroupBy,
  type TaskFilters,
  type TaskSort,
} from "./ordering";
import {
  apiBulkDispose,
  apiBulkArchive,
  apiArchiveItem,
  apiArchiveCascade,
  apiCompleteCascade,
  apiSetStatusCascade,
  apiAddSubtasks,
  apiListSubtasks,
  apiCapture,
  apiCaptureBatch,
  apiCaptureLines,
  apiDeleteItem,
  apiRestoreItem,
  apiPurgeItem,
  apiOrganize,
  apiMergeInto,
  apiFileUnder,
  apiSetParent,
  apiPatchItem,
  apiAtomize,
  apiEnrichItem,
  apiBackfillContext,
  apiDelegateItem,
  apiMoveTask,
  fetchTaskSettings,
  updateTaskSettings,
  type TaskSettings,
  fetchItems,
  fetchLedProjects,
  fetchPeople,
  fetchUntriaged,
  fetchOrgPeople,
  updatePerson,
  uploadResume,
  fetchProjects,
  fetchMyTaskLanes,
  apiCreateLocalProject,
  fetchAreas,
  fetchMyRoot,
  apiCreateArea,
  apiRenameArea,
  apiDeleteArea,
  type LocalHierarchy,
  type OrganizeBody,
  type LensArea,
  type LensAreaRemoval,
} from "./api";

/** The live writes of one act, while `collectSyncs` runs. The act then
 *  waits for them itself, and reports its own failure (UXD-1). */
let _collected: Promise<unknown>[] | null = null;

/** Run `fn` and give back the live writes that it fired through `sync`. */
function collectSyncs(fn: () => void): Promise<unknown>[] {
  const outer = _collected;
  const mine: Promise<unknown>[] = [];
  _collected = mine;
  try {
    fn();
  } finally {
    _collected = outer;
  }
  return mine;
}

/** The words of a live write that did not land, with no act name. */
export const SYNC_FAILURE_TEXT =
  "A change did not save. The list shows what the server holds.";

/** Fire a live-backend write after the optimistic local update. A write that
 *  fails is never silent (UXD-1): the list is read back, so the optimistic
 *  change rolls back, and the failure toast says so. A caller that expects a
 *  refusal adds its own `.catch`. */
function sync(promise: Promise<unknown>): void {
  if (_collected) {
    _collected.push(promise);
    void promise.catch(() => {});
    return;
  }
  void promise.catch(async () => {
    await refetchAfterFailure(useTaskStore.setState);
    useTaskStore.getState().reportSyncFailure(SYNC_FAILURE_TEXT);
  });
}

type Setter = (partial: Partial<TaskState> | ((s: TaskState) => Partial<TaskState>)) => void;
type Getter = () => TaskState;

/** `disposeLive`'s answer for a refused write. An empty answer alone does not
 *  say that: the write can land and the read after it fail. */
const REFUSED: MyTask[] = [];

/** MW-1. The gateway refused a Done, so the toast must not say "Marked done"
 *  beside the failure. Take this act's Undo down. A later act's Undo stays, and
 *  it must not draw the refused Done again. */
function withdrawDone(set: Setter, id: string, snap: UndoSnapshot | null): void {
  if (!snap) return;
  const before = snap.items.find((i) => i.id === id);
  set((s) => {
    // An Undo got there first, and it put the counts back.
    if (!s.clarifiedThisSession.has(id)) return {};
    const clarifiedThisSession = new Set(s.clarifiedThisSession);
    clarifiedThisSession.delete(id);
    const patch = {
      clarifiedThisSession,
      processedThisSession: Math.max(0, s.processedThisSession - 1),
    };
    const current = s.undoSnapshot;
    if (current === snap) return { ...patch, undoSnapshot: null };
    if (before && current?.items.find((i) => i.id === id)?.disposition === "DONE") {
      // In place: the writes of that act know their snapshot by identity.
      current.items = current.items.map((i) => (i.id === id ? before : i));
      current.processed -= 1;
    }
    return patch;
  });
}

// MW-1. A list read that started before a Done (or before its Undo) landed
// holds the old row. These say which rows such a read may not draw over.
let _reads = 0;
const _held = new Map<string, { writing: number; landed: number }>();

/** Hold the row of `id` until `write` answers, and against older reads. */
function holdRow(id: string, write: Promise<unknown>): void {
  const row = _held.get(id) ?? { writing: 0, landed: 0 };
  row.writing += 1;
  _held.set(id, row);
  const land = () => {
    row.writing -= 1;
    row.landed = ++_reads;
  };
  void write.then(land, land);
}

/** The whole list, with each held row as the store has it now. A read that
 *  starts after the write landed wins. */
async function readItems(get: Getter): Promise<MyTask[]> {
  const since = ++_reads;
  const read = await fetchItems("all");
  const held = new Set<string>();
  for (const [id, row] of _held) if (row.writing > 0 || row.landed > since) held.add(id);
  if (!held.size) return read;
  const local = new Map(get().items.filter((i) => held.has(i.id)).map((i) => [i.id, i]));
  const ids = new Set(read.map((i) => i.id));
  return [
    ...read.map((i) => local.get(i.id) ?? i),
    ...[...local.values()].filter((i) => !ids.has(i.id)),
  ];
}

/** After a live write is refused: read the truth back, best-effort. */
async function refetchAfterFailure(set: Setter): Promise<void> {
  try {
    set({ items: await fetchItems("all") });
  } catch {
    /* the next hydrate reconciles */
  }
}

/**
 * The live half of a disposition change, for one item or a selection.
 *
 * Under the lens a bulk DONE is N completions, and some can be refused while
 * the rest go through (`LensPartialFailure`). The ones that landed are swapped
 * in from the error itself; the count that did not is said out loud through
 * the toast seam, and the list is re-read so nothing optimistic outlives a
 * refusal.
 */
function disposeLive(
  set: Setter,
  get: Getter,
  ids: string[],
  disposition: Disposition,
): Promise<MyTask[]> {
  return apiBulkDispose(ids, disposition).then(
    (rows) => {
      if (!rows.length) return rows;
      const byId = new Map(rows.map((r) => [r.id, r]));
      set((s) => ({ items: s.items.map((i) => byId.get(i.id) ?? i) }));
      return rows;
    },
    async (err: unknown) => {
      if (err instanceof LensPartialFailure) {
        const byId = new Map(err.items.map((r) => [r.id, r]));
        set((s) => ({ items: s.items.map((i) => byId.get(i.id) ?? i) }));
      }
      await refetchAfterFailure(set);
      get().reportSyncFailure(
        err instanceof Error && err.message
          ? err.message
          : `Couldn't file ${ids.length === 1 ? "the item" : "the selection"}.`,
      );
      return REFUSED;
    },
  );
}

/**
 * D-PM-38 decision 4 (S5) — archive `ids` WITH their subtasks, live.
 *
 * The gateway answers the ids of the subtasks it shelved. They join the
 * snapshot's `archivedIds`, so Undo restores EXACTLY the tasks this archive
 * shelved (unarchive does not cascade), and the ones on my lists leave them.
 */
function shelveWithSubtasks(
  set: Setter,
  get: Getter,
  ids: string[],
  snap: UndoSnapshot | null,
): void {
  sync(
    apiArchiveCascade(ids).then(
      (shelved) => {
        const nowIso = new Date().toISOString();
        const gone = new Set(shelved);
        set((s) => ({
          items: s.items.map((i) =>
            gone.has(i.id) ? { ...i, archivedAt: nowIso, updatedAt: nowIso } : i,
          ),
        }));
        if (snap && get().undoSnapshot === snap) {
          set({
            undoSnapshot: {
              ...snap,
              label: archiveReceipt(shelved.length),
              archivedIds: [...(snap.archivedIds ?? []), ...shelved],
            },
          });
        }
      },
      async (err: unknown) => {
        await refetchAfterFailure(set);
        get().reportSyncFailure(
          err instanceof Error && err.message ? err.message : "Couldn't archive that.",
        );
      },
    ),
  );
}

/**
 * D79 rule 2 — Mark done never asks, and its receipt names the Done status
 * it chose when the set holds more than one. The dispose answers first, then
 * this reads the lanes and retitles the SAME undo snapshot. A newer change in
 * between keeps its own title.
 */
async function nameTheDoneStatus(
  set: Setter,
  get: Getter,
  id: string,
  snap: UndoSnapshot | null,
): Promise<void> {
  if (!snap) return;
  const item = snap.items.find((i) => i.id === id);
  if (!item) return;
  let lanes: readonly LensLane[];
  try {
    lanes = await fetchMyTaskLanes(id);
  } catch {
    return;
  }
  const label = doneReceipt(stageLanes(lanes, "done"), receiptPlace(item, get()));
  if (label !== snap.label && get().undoSnapshot === snap) {
    set({ undoSnapshot: { ...snap, label } });
  }
}

/** Finalize any soft delete still pending in a snapshot — purge the rows (and
 *  propagate the ClickUp deletion). Called when a snapshot is superseded by a
 *  new one so a rapid second delete can't orphan the first's purge. Returns the
 *  same snapshot for convenient chaining; no-op if there's nothing pending. */
function flushPendingPurge(
  snap: UndoSnapshot | null,
  backend: "live" | "demo",
  scope: RemovalScope,
): void {
  if (snap?.softDeletedIds?.length && backend === "live") {
    purgeSoftDeleted(snap, scope);
  }
}

/**
 * Finalise a soft delete — ONLY for rows in my personal tree (S6g, P0).
 *
 * `purgeable` refuses, before any request, every id whose snapshot row is not
 * mine. `deleteItems` already keeps board tasks out of `softDeletedIds`, so a
 * refusal here means a code path broke that rule. The refused row stays
 * TRASH on my overlay, which is the safe end state.
 */
function purgeSoftDeleted(snap: UndoSnapshot, scope: RemovalScope): void {
  const { allowed } = purgeable(snap.softDeletedIds ?? [], snap.items, scope);
  sync(
    Promise.all(
      allowed.map(async (id) => {
        // A refused delete is back on the member's list. Never purge it.
        if (await trashLanded(id)) await apiPurgeItem(id).catch(() => {});
      }),
    ),
  );
}

/** One soft delete of one id: did it reach the server, and did its Undo run? */
/**
 * PF-3 — what `fileCapture` did. "filing": the filing toast speaks. "filed": the
 * task is in the Area. "kept": the task is in To sort. "failed": nothing is
 * saved, and the failure toast speaks.
 */
export type FileResult = "filing" | "filed" | "kept" | "failed";

interface Trashed {
  landed: Promise<boolean>;
  undone: boolean;
}

/** The newest soft delete of each id. */
const _trash = new Map<string, Trashed>();

/** Wait for the soft delete of `id`. True when the server holds it as TRASH. */
function trashLanded(id: string): Promise<boolean> {
  return _trash.get(id)?.landed ?? Promise.resolve(true);
}

/**
 * The live half of a soft delete (task 6726). A refused write is never silent.
 *
 * The row comes back on the list, it leaves the Undo, and the member reads
 * that it was not deleted. The purge waits for this answer (`trashLanded`),
 * so it cannot delete a task that the member still sees.
 *
 * An error does not prove a refusal: the write can land and its answer be
 * lost. So the server's own row decides. With no answer, the delete counts as
 * refused, because a row too many is safe and a lost row is not. A 404 says
 * that the task is gone, so there is nothing to bring back.
 *
 * The lists cannot decide. The server's list leaves out the done tasks too, and
 * a re-read can put a refused row back on the screen before its answer.
 */
function trashLive(set: Setter, get: Getter, ids: string[], snap: UndoSnapshot | null): void {
  const acts = new Map<string, Trashed>();
  const refused = Promise.allSettled(ids.map((id) => apiDeleteItem(id))).then(async (writes) => {
    const failed = ids.filter((_, i) => writes[i].status === "rejected");
    if (!failed.length) return new Set<string>();
    const before = new Map((snap?.items ?? []).map((i) => [i.id, i]));
    const read = await Promise.all(
      failed.map((id) =>
        lensGetItem(id).catch((err: unknown) =>
          err instanceof ProjectsApiError && err.status === 404 ? undefined : before.get(id),
        ),
      ),
    );
    const rows = read.filter((r): r is MyTask => !!r && r.disposition !== "TRASH");
    const back = rows.map((r) => r.id);
    // An Undo can be first. The member has the rows, so there is no news.
    const lost = back.filter((id) => !acts.get(id)?.undone);
    if (lost.length) {
      putBack(set, rows, snap);
      const one = lost.length === 1;
      get().reportSyncFailure(
        `Could not delete ${one ? "the task. It is" : `${lost.length} tasks. They are`} still in your list.`,
        () => get().deleteItems(lost),
      );
    }
    return new Set(back);
  });
  for (const id of ids) {
    const act = { landed: refused.then((back) => !back.has(id)), undone: false };
    acts.set(id, act);
    _trash.set(id, act);
  }
}

/**
 * The live half of an Undo of a soft delete. It waits for the delete, so the
 * two writes cannot land in the wrong order. A refused restore is never
 * silent: the screen shows the task, and the server still holds it as TRASH.
 */
function restoreLive(
  get: Getter,
  ids: string[],
  prior: (id: string) => Disposition | null | undefined,
): void {
  const writes = ids.map((id) => trashLanded(id).then(() => apiRestoreItem(id, prior(id))));
  void Promise.allSettled(writes).then((done) => {
    const failed = ids.filter((_, i) => done[i].status === "rejected");
    if (!failed.length) return;
    get().reportSyncFailure(
      `Could not bring back ${failed.length === 1 ? "the task" : `${failed.length} tasks`}. Retry before you leave this page.`,
      () => restoreLive(get, failed, prior),
    );
  });
}

/** Draw refused rows again, and take them out of the Undo of their delete. */
function putBack(set: Setter, rows: MyTask[], snap: UndoSnapshot | null): void {
  const back = new Set(rows.map((r) => r.id));
  const missing = (items: MyTask[]) => {
    const held = new Set(items.map((i) => i.id));
    return [...items, ...rows.filter((r) => !held.has(r.id))];
  };
  set((s) => {
    const items = missing(s.items);
    const current = s.undoSnapshot;
    // An Undo got there first, or a later act holds the toast. That act must
    // not take the rows away again when it is undone.
    if (!current || current !== snap) {
      if (current) current.items = missing(current.items);
      return { items };
    }
    const mine = (current.softDeletedIds ?? []).filter((id) => !back.has(id));
    const gone = new Set([...mine, ...(current.removedIds ?? [])]);
    if (!gone.size) return { items, undoSnapshot: null };
    const place = placeOf(current.items.filter((i) => gone.has(i.id)), removalScope(s));
    return {
      items,
      undoSnapshot: { ...current, softDeletedIds: mine, label: removalReceipt(place, gone.size) },
    };
  });
}

/** My root and my Areas, as the purge rule reads them. */
function removalScope(s: { personalRootId: string | null; areas: { id: string }[] }): RemovalScope {
  return { personalRootId: s.personalRootId, areaIds: s.areas.map((a) => a.id) };
}

/** Sentinel @context for tasks that have none yet — the "@no context" bucket
 *  under My tasks. Synced ClickUp tasks arrive here (Clarify never ran),
 *  where they can be re-clarified or have their context auto-assigned. */
export const NO_CONTEXT = "@no context";

/** Fields shared by clarified items that can be stored on a PM tool. */
interface SyncFields {
  /** Local vs a connected PM tool (§5.1). */
  dest?: Target;
  projectId?: string;
  /** the tool's stage/status, e.g. "Backlog" | "To-do". */
  status?: string;
  /** due date / timeline (ISO). */
  dueAt?: string;
  /** the tool's assignee/owner. */
  assignee?: Person;
  /** S6g — the destination's required fields, from `promotePlan`. */
  customFields?: Record<string, unknown>;
  /** D-PM-38 decision 4 (S5) — the promote's ticked "Include N subtasks". */
  includeSubtasks?: boolean;
}

/** The outcome of clarifying an inbox item — the GTD decision tree (F2). */
export type ClarifyDecision =
  | { kind: "trash" }
  | { kind: "reference" }
  | { kind: "do-now" } // 2-minute rule → done
  | ({ kind: "someday" } & Pick<
      SyncFields,
      "dest" | "projectId" | "status" | "customFields" | "includeSubtasks"
    >)
  | ({ kind: "delegate"; person: Person; nextAction: string } & Pick<
      SyncFields,
      "dest" | "projectId" | "status" | "dueAt" | "customFields" | "includeSubtasks"
    >)
  | ({
      kind: "next";
      nextAction: string;
      context: string;
      energy?: Energy;
      timeEstimateMins?: number;
      /** break this task into concrete child subtasks (local or ClickUp). */
      subtasks?: string[];
      /** PF-4 — what the member did with the guess, for the log. */
      filed?: Filed;
    } & SyncFields)
  | ({ kind: "calendar"; nextAction: string; dueAt: string; context?: string } & Omit<
      SyncFields,
      "dueAt"
    >)
  | ({
      // turn the item into a new project's first next action (GTD: outcome + next action)
      kind: "project";
      outcome: string;
      nextAction: string;
      context?: string;
      energy?: Energy;
      /** additional steps beyond the first next action, created as subtasks. */
      subtasks?: string[];
    } & SyncFields);

/** The editable metadata of a task (post-clarify edit). Every field optional —
 *  only what's provided changes. Maps to the gateway PATCH /items/{id}. Nulls
 *  aren't used; pass "" to clear a string field, undefined to leave it. */
export interface ItemMetaPatch {
  title?: string;
  notes?: string;
  nextAction?: string;
  context?: string;
  energy?: Energy;
  timeEstimateMins?: number;
  dueAt?: string;              // ISO; "" clears
  /** timeboxing (calendar_timeboxing.md §3) — ISO; "" clears (unschedule) */
  scheduledStart?: string;
  scheduledEnd?: string;
  /** false = FIXED block (meeting) the auto-mover leaves put; true = flexible */
  flexible?: boolean;
  /** actuals (focus timer + completion) — ISO; "" clears */
  actualStart?: string;
  actualEnd?: string;
  providerStatus?: string;    // the tool's stage
  workflowStage?: string;     // the local Kanban stage (board move)
  sortKey?: number;           // manual (drag) rank within a group/column
  assignee?: Person | null;   // null → unassign
  /** the full owner set — [] unassigns everyone; takes precedence over assignee
   *  and keeps the primary `assignee` (= assignees[0]) in step. */
  assignees?: Person[] | null;
  /** personal "My tasks" membership (My tasks = NEXT & isMine).
   *  false drops a handed-off/unassigned task from my list without deleting it
   *  on ClickUp; a LOCAL overlay only — never back-synced. */
  isMine?: boolean;
  /** prioritization matrix flags (local overlay; urgent is derived, not here) */
  important?: boolean;
  leveraged?: boolean;
  /** needs an unbroken flow state (deep/creative/builder work) */
  deepWork?: boolean;
  /** dismiss the delegate/schedule suggestion ("this one's mine") */
  keptMine?: boolean;
  /** the date the person we're waiting on actually PROMISED — ISO; "" clears
   *  it back to null ("no promise was made", and the Waiting-For overdue line
   *  then reads dueAt live). Lands on the item's open waiting-for record, not
   *  on the task; local only, never back-synced. See lib/waiting.ts. */
  expectedBy?: string;
}

/** Resolve a storage target into item source/provider/syncState fields.
 *  SYNCED items start 'pending' — the actual write to ClickUp/Jira is
 *  Action-Broker-gated, so they queue until pushed (or finished later). */
function targetFields(
  t?: Target,
): {
  source: "LOCAL" | "SYNCED";
  provider: ProviderKind;
  /** Narrowed through `Extract` rather than re-typed as a local union: the two
   *  values a NEW item can be born with are a subset of the one vocabulary
   *  (`lib/syncState.ts`), never a second one. A spelling change there fails to
   *  compile here instead of quietly leaving this literal behind. */
  syncState: Extract<SyncState, "local" | "pending">;
  accountId?: string;
} | null {
  if (!t) return null;
  return {
    source: t.source,
    provider: t.source === "LOCAL" ? "local" : t.provider ?? "clickup",
    syncState: t.source === "SYNCED" ? "pending" : "local",
    accountId: t.source === "SYNCED" ? t.accountId : undefined,
  };
}

/** Map a UI ClarifyDecision to the gateway's organize body (live mode). */
function decisionToOrganizeBody(d: ClarifyDecision): OrganizeBody {
  const body: OrganizeBody = { kind: d.kind };
  const dest = "dest" in d ? d.dest : undefined;
  if (dest?.source === "SYNCED" && dest.accountId) body.account_id = dest.accountId;
  if ("projectId" in d && d.projectId) body.project_id = d.projectId;
  if ("status" in d && d.status) body.status = d.status;
  if ("dueAt" in d && d.dueAt) body.due_at = d.dueAt;
  if ("nextAction" in d && d.nextAction) body.next_action = d.nextAction;
  if ("context" in d && d.context) body.context = d.context;
  if ("energy" in d && d.energy) body.energy = d.energy;
  if ("timeEstimateMins" in d && d.timeEstimateMins)
    body.time_estimate_mins = d.timeEstimateMins;
  if ("subtasks" in d && d.subtasks && d.subtasks.length)
    body.subtasks = d.subtasks;
  // S6g — the promote answers, built by `promotePlan` in Clarify.
  if ("customFields" in d && d.customFields && Object.keys(d.customFields).length)
    body.custom_fields = d.customFields;
  if ("includeSubtasks" in d && d.includeSubtasks) body.include_subtasks = true;
  if (d.kind === "project") body.outcome = d.outcome;
  if (d.kind === "next" && d.filed) body.filed = d.filed;
  if (d.kind === "delegate")
    body.assignee = {
      name: d.person.name,
      email: d.person.email,
      provider_user_id: d.person.providerUserId,
    };
  else if ("assignee" in d && d.assignee)
    body.assignee = {
      name: d.assignee.name,
      email: d.assignee.email,
      provider_user_id: d.assignee.providerUserId,
    };
  return body;
}

function applyDecision(
  item: MyTask,
  d: Exclude<ClarifyDecision, { kind: "project" }>,
): MyTask {
  const now = new Date().toISOString();
  const base: MyTask = { ...item, updatedAt: now, clarifiedAt: now };
  switch (d.kind) {
    case "trash":
      return { ...base, disposition: "TRASH" };
    case "reference":
      return { ...base, disposition: "REFERENCE" };
    case "someday":
      return {
        ...base,
        disposition: "SOMEDAY",
        projectId: d.projectId ?? base.projectId,
        providerStatus: d.status ?? base.providerStatus,
        ...(targetFields(d.dest) ?? {}),
      };
    case "do-now":
      return { ...base, disposition: "DONE", isTwoMinute: true, completedAt: now };
    case "delegate":
      return {
        ...base,
        disposition: "WAITING",
        isMine: false,
        nextAction: d.nextAction,
        waitingOn: d.person,
        delegatedAt: now,
        projectId: d.projectId ?? base.projectId,
        providerStatus: d.status ?? base.providerStatus,
        dueAt: d.dueAt ?? base.dueAt,
        ...(targetFields(d.dest) ?? {}),
      };
    case "next": {
      // OWNER is independent of SIZE (Sort→Shape): a plain "next" decision
      // delegates too when it carries an assignee — same rule as the backend.
      const delegated = !!d.assignee;
      return {
        ...base,
        disposition: delegated ? "WAITING" : "NEXT",
        isMine: !delegated,
        waitingOn: delegated ? d.assignee : base.waitingOn,
        delegatedAt: delegated ? now : base.delegatedAt,
        nextAction: d.nextAction,
        context: d.context,
        energy: d.energy,
        timeEstimateMins: d.timeEstimateMins,
        projectId: d.projectId ?? base.projectId,
        providerStatus: d.status ?? base.providerStatus,
        dueAt: d.dueAt ?? base.dueAt,
        assignee: d.assignee ?? base.assignee,
        ...(targetFields(d.dest) ?? {}),
      };
    }
    case "calendar": {
      const delegated = !!d.assignee;
      return {
        ...base,
        disposition: delegated ? "WAITING" : "NEXT",
        isMine: !delegated,
        waitingOn: delegated ? d.assignee : base.waitingOn,
        delegatedAt: delegated ? now : base.delegatedAt,
        nextAction: d.nextAction,
        context: d.context,
        dueAt: d.dueAt,
        isHardDate: true,
        projectId: d.projectId ?? base.projectId,
        providerStatus: d.status ?? base.providerStatus,
        assignee: d.assignee ?? base.assignee,
        ...(targetFields(d.dest) ?? {}),
      };
    }
  }
}

// The clarify AI proposal lives in lib/clarify.ts (proposeClarification).

// UI-first build: the store is seeded from bundled mock data (see mockData.ts).
// Capture writes to local state only. When the gateway `/tasks` API lands, these
// mutators get an async API call behind them; the component API stays the same.

let idCounter = 1000;

// S6g — the one pending promote, outside the store because a timer is not
// state a component should render from. `pendingPromote` is its mirror.
let pendingCommit: DeferredCommit | null = null;
let pendingCancel: (() => void) | null = null;
let promoteSeq = 0;
const nextId = () => `local-${idCounter++}`;

function makeCaptureItem(
  title: string,
  dates?: import("./api").CaptureDates,
): MyTask {
  const ts = new Date().toISOString();
  return {
    id: nextId(),
    source: "LOCAL",
    provider: "local",
    title,
    disposition: "INBOX",
    isMine: true,
    createdAt: ts,
    updatedAt: ts,
    deferUntil: dates?.deferUntil,
    dueAt: dates?.dueAt,
    isHardDate: dates?.isHardDate,
  };
}

/** A restorable snapshot taken *before* a dispose/clarify, for one-level undo. */
interface UndoSnapshot {
  items: MyTask[];
  projects: MyTasksProject[];
  processed: number;
  selectedItemId: string | null;
  /** human label for the toast, e.g. "Deleted" / "Moved to Maybe later". */
  label: string;
  /** which item ids the change touched (live mode reverts these server-side). */
  changedIds?: string[];
  /** Items HARD-DELETED by this change. Undo re-creates them server-side
   *  (a new row/id) via capture, since delete is permanent — unlike a
   *  disposition change, which undo reverts in place via changedIds. */
  deletedItems?: MyTask[];
  /** Ids SOFT-DELETED by this change (the current delete path). While the undo
   *  toast is up the rows are only tombstoned server-side, so Undo restores
   *  them LOSSLESSLY (apiRestoreItem) — provider linkage/history intact. When
   *  the toast dismisses without an undo, they're purged (apiPurgeItem), which
   *  also propagates the deletion to ClickUp for synced tasks. */
  softDeletedIds?: string[];
  /** S6g — board tasks REMOVED FROM MY LISTS by this change: my overlay
   *  says TRASH, and the board keeps the task. Undo writes back what my
   *  overlay said before, and never purges (`removal.ts`). */
  removedIds?: string[];
  /** Ids (bulk-)ARCHIVED or -restored by this change; undo flips them back
   *  upstream. archivedTo is the direction that was applied (true = archived). */
  archivedIds?: string[];
  archivedTo?: boolean;
  /** Ids whose SCHEDULING (time block / pin) this change touched — an
   *  unschedule, drag/resize, roll-over, plan-apply or focus-mode reflow.
   *  Undo re-patches their scheduled_start/end + flexible from the snapshot
   *  rows, so a mis-drag on the calendar is always one tap from safe. */
  scheduleRevertIds?: string[];
  /** PF-4 — the writes of a sorted card. An Undo waits for them, so it is the last word. Never rejects. */
  sent?: Promise<unknown>;
  /** PF-4 — put the place and the date of a sorted card back, after the disposition. */
  restore?: () => Promise<void>;
  /** The member undid it, so a write that did not go yet stays away. */
  undone?: boolean;
  /** The live writes of this change have not all answered yet. The Undo
   *  toast waits, so it never offers Undo for a write that failed (UXD-1). */
  pending?: boolean;
  /** Board rows ("From Projects") whose triage this change stated. Undo puts
   *  them back into the group and CLEARS the stated disposition (`null`),
   *  because the value before it was derived, and writing the derived value
   *  back would state a triage the member never made. */
  untriagedIds?: string[];
  /** Set when the change also wrote the SHARED task (a move, a reassign or a
   *  due date). Undo cannot reverse that from here, so the toast offers to
   *  open the task instead, and `undoLastChange` refuses. */
  sharedChangeTaskId?: string;
  /** D-PM-38 S4 — "File as subtask" moved this task under a parent. Undo
   *  moves it back to `parentId` (null = the top level) on the server. The
   *  local rows come back from the snapshot. */
  refiled?: { id: string; parentId: string | null };
  /** D79 — this change MOVED a task's status (a status pick, a drag, Mark
   *  done, a reopen). `plan` resolves to what the SERVER had before our
   *  write and what our write set, or null when the status did not move.
   *  Undo puts the prior status back FIRST, and only while the task is
   *  still in the status our write set. See `revertStatus`.
   *
   *  `wasClosed` resolves true when the SERVER row was closed before our
   *  write, whether or not the status then moved. A teammate may have
   *  closed it after the hydrate. Undo then never writes an open
   *  disposition or DONE to my list, because either one moves the status
   *  again (review of #480). */
  statusRevert?: {
    id: string;
    plan: Promise<StatusRevert | null>;
    wasClosed?: Promise<boolean>;
  };
  /** D-PM-38 decision 2 (S5) — the subtasks a complete closed with the
   *  parent, each with its status before and after. Undo puts each back
   *  AFTER the parent's own status, and only while it still holds the status
   *  the cascade set (`revertCascade`, If-Match). */
  cascadeRevert?: Promise<CascadeChange[]>;
}

/**
 * D-PM-38 (S5) — the subtask question the store is waiting on.
 *
 * `complete`: "3 subtasks are still open. Complete them too?" Escape means
 * "Only this task", and the parent still completes.
 * `archive`: the archive dialog with the pre-ticked "Include N subtasks"
 * box. Cancel archives nothing.
 */
export interface SubtaskPrompt {
  kind: "complete" | "archive";
  ids: string[];
  /** Open subtasks (complete), or subtasks the tasks hold (archive). */
  count: number;
  title?: string;
  /** A complete through a later Done status, picked by id (`setStatus`). */
  statusId?: string;
  lanes?: readonly LensLane[];
  /** The archive, or the Done, came from the bulk bar. */
  bulk?: boolean;
  /** The bulk bar's line: "includes 2 parents with 5 open subtasks". */
  summary?: string;
}

/** An item's open subtasks, from its chip (D-PM-38). */
const openStepsOf = (item: MyTask | undefined): number =>
  openSubtasks({ done: item?.subtaskDone ?? 0, total: item?.subtaskCount ?? 0 });

/** D79 — one status write, as Undo needs it. */
export interface StatusRevert {
  /** The status id the server had before our write. */
  prior: string;
  /** Its name, for "Could not restore In review". */
  priorName?: string;
  /** The status id our write set. Undo reverts only while it still holds. */
  set: string;
  /** The prior status CLOSES a task. After Undo puts it back, an open
   *  disposition would reopen the task again (`reopen_if_closed`), and
   *  DONE would move it to the first Done status. So Undo then writes
   *  neither to my list. */
  priorClosed?: boolean;
}

/** The plan from the server row before our write, and the status after it. */
export function statusRevertPlan(
  before: Pick<MyTask, "statusId" | "workflowStage" | "statusCategory"> | null | undefined,
  after: string | null | undefined,
): StatusRevert | null {
  if (!before?.statusId || !after || before.statusId === after) return null;
  return {
    prior: before.statusId,
    priorName: before.workflowStage,
    set: after,
    priorClosed: closesTask(before.statusCategory ?? ""),
  };
}

/** The dispositions the gateway reopens a closed task for (D77 choice 3,
 *  `personal.OPEN_DISPOSITIONS`). */
const REOPENING: ReadonlySet<Disposition> = new Set<Disposition>(["INBOX", "NEXT", "WAITING"]);

/**
 * Can this one-tap disposition move the task's SHARED status? DONE completes
 * an open task, and an open disposition reopens a closed one. Someday,
 * Reference and Trash never touch the status, so their Undo must never
 * write one: the local row may be as old as the last hydrate, and a status
 * written back from it would silently revert a teammate's move (D79).
 */
export function dispositionMovesStatus(
  item: Pick<MyTask, "statusCategory"> | undefined,
  disposition: Disposition,
): boolean {
  const closed = closesTask(item?.statusCategory ?? "");
  if (disposition === "DONE") return !closed;
  return REOPENING.has(disposition) && closed;
}

/**
 * Can this disposition move a status on SOME task? DONE and the open ones
 * can. It asks nothing of the row, because the local row can be stale: a
 * teammate may have closed the task since the hydrate. So a quick move
 * that can move a status reads the SERVER row first, and
 * {@link dispositionMovesStatus} then asks that row, not the local one.
 */
export function dispositionCanMoveStatus(disposition: Disposition): boolean {
  return disposition === "DONE" || REOPENING.has(disposition);
}

/** Undo may write this disposition back after it put a CLOSED status back. */
const safeOnClosed = (disposition: Disposition | null | undefined): boolean =>
  !!disposition && disposition !== "DONE" && !REOPENING.has(disposition);

/** What Undo says when the status moved again after our write. */
export const STATUS_MOVED_SINCE =
  "Someone changed the status since, so it was not undone.";

/** What Undo says when it kept a teammate's close: my list said the task
 *  was open, and writing that back would reopen it. */
export const STAYS_CLOSED = "Undone, and it stays closed: a teammate closed it.";

const errText = (err: unknown): string =>
  err instanceof Error && err.message ? err.message : String(err);

/**
 * Put back the status our write replaced (D79), before any overlay write.
 *
 * It reads the task first and reverts only while the task is still in the
 * status OUR write set. The PATCH carries that read's `updated_at` as
 * If-Match, so a move that lands between the read and the write answers
 * 412 and is kept. Any failure is said through the toast, and the row is
 * re-read so the screen matches the server.
 *
 * Resolves `"go"` when the other undo writes for this task may go ahead,
 * `"blocked"` when they may not, and `"closed"` when the task is closed
 * after the undo: the status it put back closes it, or the server row was
 * closed before our write and nothing moved. Then only a disposition that
 * neither reopens nor completes may follow it (`safeOnClosed`).
 */
async function revertStatus(
  get: Getter,
  revert: UndoSnapshot["statusRevert"],
): Promise<"go" | "blocked" | "closed"> {
  if (!revert) return "go";
  const plan = await revert.plan.catch(() => null);
  if (!plan) {
    const wasClosed = await (revert.wasClosed ?? Promise.resolve(false)).catch(() => false);
    return wasClosed ? "closed" : "go";
  }
  const { id } = revert;
  const restore = plan.priorName ?? "the earlier status";
  const refuse = async (message: string): Promise<"blocked"> => {
    get().reportSyncFailure(message);
    await get().refreshItem(id);
    return "blocked";
  };
  let now: MyTask;
  try {
    now = await lensGetItem(id);
  } catch (err) {
    return refuse(`Could not restore ${restore}: ${errText(err)}`);
  }
  if (now.statusId !== plan.set) return refuse(STATUS_MOVED_SINCE);
  try {
    await lensSetStatusId(id, plan.prior, { ifMatch: now.updatedAt || undefined });
  } catch (err) {
    if (err instanceof ProjectsApiError && err.status === 412) return refuse(STATUS_MOVED_SINCE);
    return refuse(`Could not restore ${restore}: ${errText(err)}`);
  }
  return plan.priorClosed ? "closed" : "go";
}

/** D79 — a drag that landed on a stage with two or more statuses, waiting
 *  for the member to pick one. The card draws in `stage` meanwhile. */
export interface StagePrompt {
  taskId: string;
  stage: NextCategory;
  /** Every status of the task's set, from `my/tasks/{id}/lanes`. */
  lanes: readonly LensLane[];
  projectName?: string;
  /** Where the menu hangs: the card, looked up when it draws. */
  anchor?: () => PanelAnchor | null;
  /** The drag's rank, run only if the member picks. */
  onLanded?: () => void;
}

/** Where a task lives, for a receipt (`statusReceipt.ts`). */
function receiptPlace(
  item: Pick<MyTask, "projectId" | "projectName">,
  s: { personalRootId: string | null; areas: { id: string }[] },
): ReceiptPlace {
  return {
    projectName: item.projectName,
    personal: isPersonalTask(item, s.personalRootId, s.areas.map((a) => a.id)),
  };
}

/** The demo backend has no statuses. One per stage stands in, keyed by the
 *  stage itself, so the status menu and the drag work the same way. */
export const DEMO_LANES: readonly LensLane[] = (
  [
    ["todo", "To do", 10],
    ["in_progress", "In progress", 20],
    ["done", "Done", 30],
  ] as const
).map(([category, name, position]) => ({
  id: category,
  project_id: "",
  name,
  color: "",
  position,
  category,
}));

/** Friendly past-tense label for a one-tap disposition (undo toast). TRASH is
 *  not here: its word depends on the task (`removalReceipt`). */
const DISPOSE_LABEL: Partial<Record<Disposition, string>> = {
  SOMEDAY: `Moved to ${VIEW_TITLES.someday}`,
  REFERENCE: "Kept as a note",
  DONE: "Marked done",
  NEXT: `Moved to ${VIEW_TITLES.next}`,
  WAITING: `Moved to ${VIEW_TITLES.waiting}`,
};

/** Where the tasks of `ids` live, as far as the store knows (`removal.ts`). */
function placeOfIds(
  s: { items: MyTask[]; personalRootId: string | null; areas: { id: string }[] },
  ids: readonly string[],
): TaskPlace {
  const picked = new Set(ids);
  return placeOf(s.items.filter((i) => picked.has(i.id)), removalScope(s));
}

/** Friendly label for a clarify decision (undo toast). */
function clarifyLabel(d: ClarifyDecision, place: TaskPlace): string {
  switch (d.kind) {
    case "trash": return removalReceipt(place);
    case "reference": return "Kept as a note";
    case "someday": return `Moved to ${VIEW_TITLES.someday}`;
    case "do-now": return "Marked done";
    case "delegate": return `Delegated to ${d.person.name}`;
    // OWNER is independent of SIZE — any of these delegates when it carries
    // an assignee (Sort→Shape), same rule the store/backend both apply.
    case "next": return d.assignee ? `Delegated to ${d.assignee.name}` : `Moved to ${VIEW_TITLES.next}`;
    case "calendar": return d.assignee ? `Delegated to ${d.assignee.name}` : "Scheduled";
    case "project": return d.assignee ? `Made a Project — delegated to ${d.assignee.name}` : "Made a Project";
  }
}

const DATE_STAYED = "The task is sorted, but its date did not change. Open the task and set the date.";

/** The due instant of a line: the task's own when the day did not change, else the end of the picked day. */
const dueOf = (line: CaptureLineState): string | undefined =>
  line.dueAt ?? (line.day ? dueInstantForDay(line.day) : undefined);

/**
 * File ONE saved task into a company project (PF-3, PF-4). The project answers
 * first, because it can ask for a field. *land* runs with that answer, for a
 * capture that is not in the list yet.
 */
async function fileOne(
  get: Getter,
  id: string,
  line: CaptureLineState,
  opts: { note?: Promise<string | undefined>; land?: () => void; /** Runs when the server filed it. */ filed?: () => void } = {},
): Promise<FileResult> {
  const body = filingBody(line);
  if (!body || !line.project) return "failed";
  const project = line.project;
  const [plan, note] = await Promise.all([
    projectsApi
      .previewMove({ task_ids: [id], destination_project_id: project.id })
      .catch((err: unknown) => err as Error),
    opts.note,
  ]);
  opts.land?.();
  if (plan instanceof Error) {
    get().reportSyncFailure(filingRefused(project.name, plan, homeOf(line)));
    return "kept";
  }
  if ((plan.required_missing ?? []).length > 0) {
    get().openPromote(id, project.id, line, opts.filed);
    return "kept";
  }
  get().schedulePromote({
    id,
    projectName: project.name,
    words: filingWords(line, note),
    commit: async () => {
      const outcome = await get().sendFiling(id, project.name, body, line);
      opts.filed?.();
      return outcome;
    },
  });
  return "filing";
}

/**
 * PF-3c — the box of My tasks (§9f.6 item 2). The task is in its list at once,
 * so it is never in To sort. The project comes after that, as for a capture.
 */
async function fileInList(
  set: Setter,
  get: Getter,
  line: CaptureLineState,
  opts?: { filed?: () => void },
): Promise<FileResult> {
  const { project, list } = line;
  if (!list) return "failed";
  let server: MyTask;
  try {
    server = await apiCapture(line.title, undefined, undefined, {
      disposition: list.disposition,
      startDate: startOfAdd(list, line.day ?? undefined),
      ...(line.day ? { dueAt: dueInstantForDay(line.day) } : {}),
      ...(filingBody(line) ? {} : { filed: line.filed }),
    });
  } catch (err) {
    get().reportSyncFailure(err instanceof Error && err.message ? `Couldn't add it: ${err.message}` : "Couldn't add it.");
    return "failed";
  }
  set((s) => ({ items: [server, ...s.items.filter((i) => i.id !== server.id)] }));
  if (!project) return "kept";
  if (project.kind === "project") return fileOne(get, server.id, line, { filed: opts?.filed });
  try {
    await apiMoveTask(server.id, { projectId: project.id });
  } catch (err) {
    get().reportSyncFailure(filingRefused(project.name, err, homeOf(line)));
    return "kept";
  }
  void get().refreshItem(server.id);
  void get().loadAreas();
  return "filed";
}

/** Apply a one-tap disposition (shared by quick + bulk dispose). */
function disposeOne(item: MyTask, disposition: Disposition): MyTask {
  const now = new Date().toISOString();
  return {
    ...item,
    disposition,
    updatedAt: now,
    clarifiedAt: now,
    ...(disposition === "DONE" ? { completedAt: now, isTwoMinute: true } : {}),
  };
}

interface TaskState {
  items: MyTask[];
  projects: MyTasksProject[];
  contexts: TaskContext[];
  people: Person[];
  /** Full HR roster behind the People view (lazy-loaded on open). */
  orgPeople: OrgPerson[];
  /** 'demo' = bundled mock data (no gateway); 'live' = the /tasks API. */
  backend: "demo" | "live";
  /** True until the first hydrate() resolves — the UI shows a spinner instead
   *  of the (empty) initial state, so production never flashes mock data. */
  loading: boolean;
  /** Destination entries for Clarify.
   *
   *  ⚠️ Always exactly ONE entry, "Local", since D52 retired the connectors
   *  (WS-39 S3a-client slice 4). Kept as a list rather than collapsed away
   *  because the Clarify UI's destination picker still renders it, and
   *  deleting a picker is a product decision this slice did not take — see
   *  H-33. `accounts` and `providerStatuses` are GONE: both were derived from
   *  `task_accounts`, both could only ever be empty, and an always-empty field
   *  is one the next reader spends an afternoon proving is empty. */
  providers: ConnectedProvider[];

  selectedView: ViewKey;
  /** The member's date ("YYYY-MM-DD") from `GET /projects/my/today`, which the
   *  Today view reads (`today.ts`). Null until `loadMyToday` answers. */
  myToday: string | null;
  /** The member's IANA zone from the same answer. `isInToday` reads instants in it. */
  myTimezone: string | null;
  loadMyToday: () => Promise<void>;
  /** when drilled into a single @context under Next Actions */
  selectedContext: string | null;
  selectedItemId: string | null;
  /** A task opened FULL-PAGE (focused overlay) — the ClickUp/Linear-style
   *  maximized view over the same editable detail. null = closed. */
  focusedItemId: string | null;
  openFocus: (id: string) => void;
  closeFocus: () => void;
  /** A task the "Schedule" affordance is scheduling (pill / card button / context
   *  menu) — drives the global SchedulePopup. null = closed. */
  scheduleItemId: string | null;
  openSchedule: (id: string) => void;
  closeSchedule: () => void;
  /** A task the "Eliminate" affordance is disposing (delete or Someday) — drives
   *  the global EliminatePopup. null = closed. */
  eliminateItemId: string | null;
  openEliminate: (id: string) => void;
  closeEliminate: () => void;
  /** A task the "Delegate" affordance is handing off (the nudge pill / column) —
   *  drives the global DelegatePopup (eligible people only). null = closed. */
  delegateItemId: string | null;
  openDelegate: (id: string) => void;
  closeDelegate: () => void;
  /** The Focus-Mode SESSION (the "Do" room + its timer). Store-held so the room
   *  can MINIMIZE to a compact dock that stays visible across the whole control
   *  plane (the component stays mounted in AppShell, so the pomodoro segment
   *  survives minimize/navigation). null = no session. Distinct from
   *  `focusedItemId` (the task-detail modal). */
  focusSessionId: string | null;
  focusMinimized: boolean;
  /** `minimized` starts the session as the dock, for a start from My Day,
   *  where the Now card shows the timer (CC-4). */
  enterFocusSession: (id: string, opts?: { minimized?: boolean }) => void;
  /** Put one task row into `items`, or replace the row it already holds. A
   *  session started where the store never hydrated (My Day, a Projects
   *  panel) reads its task by id and adopts it here (CC-4). */
  adoptItem: (item: MyTask) => void;
  /** Hydrate once when the store still holds the demo rows, so a write from a
   *  page that never hydrated reaches the gateway (CC-4). */
  ensureLive: () => Promise<void>;
  minimizeFocusSession: () => void;
  expandFocusSession: () => void;
  /** Remove the session UI. The component stops the remote timer (actualEnd)
   *  before calling this when the timer is still running. */
  clearFocusSession: () => void;
  /** The Inbox's source filter (S6g): both kinds, my captures only, or the
   *  board rows only. It narrows the Inbox list and nothing else. The sidebar
   *  badge and the header count stay the whole Inbox (`inbox.ts`). */
  sourceFilter: InboxSource;
  setSourceFilter: (f: InboxSource) => void;
  /** Toolbar filters (search / context / assignee) applied to the active view
   *  in both list and board modes. */
  filters: TaskFilters;
  setFilters: (patch: Partial<TaskFilters>) => void;
  clearFilters: () => void;
  /** Ordering of the active view. "manual" enables drag-to-reorder; a field
   *  sort overrides manual position and disables dragging. */
  sort: TaskSort;
  setSort: (patch: Partial<TaskSort>) => void;
  /** The list "lens" — how the current view is sliced into sections. "" defers
   *  to the view's built-in grouping (context on Next Actions, flat elsewhere);
   *  a chosen value overrides it (priority / mode / energy / context / none). */
  groupBy: GroupBy | "";
  setGroupBy: (g: GroupBy | "") => void;

  /** ids of the most recent capture batch (for undo). */
  lastCaptureIds: string[];
  /** global quick-capture palette (ubiquitous capture). */
  quickCaptureOpen: boolean;
  quickCaptureMode: "single" | "sweep";
  /** Words the box opens with, from the command bar's coordinator. */
  quickCaptureSeed: string;
  /** The seed came from the AI, so the box says "Filled by AI" (§6.4 rule 2). */
  quickCaptureSeedFromAI: boolean;
  /** The box opens on the AI split's review of the seed (My Day, CC-1). */
  quickCaptureReview: boolean;
  /** the focused clarify overlay (keyboard-driven inbox processing). */
  clarifyModalOpen: boolean;
  // ⚠️ `workspacesModalOpen` / `openWorkspaces` / `closeWorkspaces` were
  // removed 2026-08-25 with the modal they drove (D52, WS-39 S1 repair round 1)
  // — the connect flow could only end in 400 "Unknown provider".
  /** count of items processed out of the inbox this session (momentum). */
  processedThisSession: number;
  /** The ids decided in this session, by Clarify or a quick dispose. The
   *  Clarify walk never returns to one, whatever a stale re-read of
   *  `fromProjectIds` says (review of PR #440, P1). Undo takes its ids back
   *  out. */
  clarifiedThisSession: ReadonlySet<string>;
  /** one-level undo for the most recent dispose/clarify — the safety net that
   *  makes rapid triage feel safe (GTD: the system must be trusted). */
  undoSnapshot: UndoSnapshot | null;

  // actions
  selectView: (view: ViewKey) => void;
  selectContext: (context: string | null) => void;
  selectItem: (id: string | null) => void;
  /** Capture a new inbox item (frictionless quick-add). */
  capture: (title: string, attachments?: import("./types").TaskAttachment[], dates?: import("./api").CaptureDates) => void;
  /** Capture many items at once (mind sweep) — one per non-empty line. */
  captureMany: (text: string) => void;
  /** Group-context quick-add (WS-27y pattern): create a clarified NEXT action
   *  directly in a board column / list group, carrying the group's prefill
   *  (stage / @context / energy / deep-work) so it LANDS there — unlike
   *  `capture`, which always files into the Inbox. Returns the optimistic id
   *  (for the landing flash), or null for a blank title. */
  quickAddNext: (
    title: string,
    prefill: import("./quickAdd").QuickAddPrefill,
  ) => string | null;
  /** Undo the most recent capture batch (only items still in the inbox). */
  undoLastCapture: () => void;
  /** Clarify an inbox item — apply the GTD decision and advance to the next. */
  clarify: (
    id: string,
    decision: ClarifyDecision,
    /** the confirmed prioritization flags (from the clarify card's Weight
     *  toggles). Applied as a local overlay alongside the GTD decision. */
    weight?: { important: boolean; leveraged: boolean; deepWork: boolean },
    /** `reclarify: true` is an in-place edit from ItemDetail or the
     *  Re-clarify modal. It never walks the inbox, moves `selectedItemId`
     *  or counts as processed — even on a row still in "From Projects". */
    opts?: {
      reclarify?: boolean;
      /** S6g — the decision is a deferred promote. The walk already moved on
       *  (`deferClarify`), and D62 means no Undo after the send. */
      promoted?: boolean;
    },
  ) => Promise<MyTask | undefined> | undefined;
  /**
   * S6g — a Clarify decision that moves a PERSONAL task onto a company board.
   * The walk moves on at once. The decision is sent after `PROMOTE_UNDO_MS`
   * through `schedulePromote`, and the toast's Undo cancels it before then.
   */
  deferClarify: (
    id: string,
    decision: ClarifyDecision,
    weight: { important: boolean; leveraged: boolean; deepWork: boolean } | undefined,
    projectName: string,
  ) => void;
  /**
   * S6g — the one deferred promote. Both doors (the Move dialog and Clarify)
   * and the capture chip call it. `commit` is the request. It waits
   * `PROMOTE_UNDO_MS`, and `undoPromote` cancels it until then. After it
   * runs there is no Undo, because D62 refuses a move back into my tree.
   * A second schedule sends the first one at once.
   *
   * `commit` reports its own failure (the toast seam). This only clears the
   * pending toast.
   */
  schedulePromote: (input: {
    id: string;
    /** PF-3b — a batch: every task that waits. *id* is the first one. */
    ids?: readonly string[];
    projectName: string;
    /** Gets the tasks that still wait. A delete in the window takes one out of a batch. */
    commit: (ids: readonly string[]) => Promise<PromoteOutcome & { done?: FilingWords["done"] }>;
    dropped?: readonly string[] | null;
    onCancel?: () => void;
    /** PF-3 — the words of a filing from a capture line, in place of the words of a move. */
    words?: FilingWords;
    /** PF-3b — the words for a part of the batch, after one task left it. */
    wordsOf?: (ids: readonly string[]) => FilingWords;
  }) => void;
  /**
   * PF-3b — save the pasted lines in ONE transaction and file them with one
   * Undo (§9f.6 item 9). A line with no project, or whose project asks for a
   * field, stays in To sort.
   */
  fileMany: (lines: readonly CaptureLineState[]) => Promise<FileResult>;
  /** PF-3 — the one request of a filing. A refusal says so and leaves the task in To sort. */
  sendFiling: (id: string, projectName: string, body: OrganizeBody, line?: Pick<CaptureLineState, "dueAfter" | "list" | "person">) => Promise<PromoteOutcome>;
  /**
   * Cancel the pending promote. True when nothing was sent. With *key*, only
   * that one: a toast of an older promote must not cancel the newer one.
   */
  undoPromote: (key?: string) => boolean;
  /**
   * S6g repair (P1-a). Cancel — never flush — the pending promote when a
   * later gesture targets the same task: a delete, a dispose, a clarify, an
   * archive. Without this a trashed private capture was published to a board
   * when the 5 s window closed. Also runs when the row leaves `items`.
   * True when a promote was cancelled.
   */
  cancelPromoteFor: (ids: readonly string[]) => boolean;
  /** The promote waiting to be sent, for the toast. */
  pendingPromote: {
    id: string;
    /** PF-3b — every task that waits, for a batch. */
    ids?: readonly string[];
    projectName: string;
    key: string;
    sending: boolean;
    /** PF-3 — a filing from a capture line. To sort hides the row while it waits. */
    filing?: FilingWords;
    wordsOf?: (ids: readonly string[]) => FilingWords;
  } | null;
  /** The last promote's outcome, for the toast. `PromoteToast` clears it. */
  promoteNotice:
    /** No `taskId` for a batch: it has no one board to open. */
    | { key: string; taskId?: string; title: string; description?: string }
    | { key: string; failed: true }
    /** PF-3 — Undo of a filing. The task is in To sort, and the toast says so. */
    | { key: string; kept: true; title?: string }
    | null;
  clearPromoteNotice: () => void;
  /** PF-4 — the tasks whose filing is on its way to the server. To sort hides them until the answer. */
  sendingIds: ReadonlySet<string>;
  /**
   * S6g — capture straight onto a destination (the `#` token or the chip).
   * The capture lands in my root first, so a failed move loses nothing. An
   * Area is a move inside my tree (D62 allows it). A company project runs the
   * one promote path. When the project has required fields the capture does
   * not carry, the answer is `needsFields`, and the Inbox opens the promote
   * dialog on that destination.
   */
  captureTo: (
    title: string,
    dest: CaptureDestination,
    attachments?: import("./types").TaskAttachment[],
    dates?: import("./api").CaptureDates,
  ) => Promise<{ needsFields?: { taskId: string; destinationId: string }; /** Where the task is now, for an Area. */ landed?: "nowhere" | "inbox" | "there" }>;
  /**
   * S6g — ONE capture line, for every capture box (the Inbox's and the mobile
   * sheet's). A destination from the chip wins. Otherwise a `#Name` token
   * (`parseProjectToken`) names one and leaves the title. With a destination
   * the line goes through `captureTo`. A project that needs fields opens the
   * one promote dialog (`promoteDialog`). Answers the destination it used.
   */
  captureLine: (
    raw: string,
    opts: {
      targets: readonly CaptureDestination[];
      dest?: CaptureDestination | null;
      attachments?: import("./types").TaskAttachment[];
      dates?: import("./api").CaptureDates;
    },
  ) => CaptureDestination | null;
  /**
   * PF-3 — save the line of a capture box and file it (`one_projects_app.md`
   * §9f.6). The capture saves at once, so no text is lost. The filing waits in
   * `schedulePromote`, and it is ONE organize request with the disposition of
   * D274. A line with no project stays in To sort, and an Area takes the path
   * of `captureTo`. `note` goes in the toast, such as a reminder that was set.
   * Answers {@link FileResult}.
   */
  fileCapture: (
    line: CaptureLineState,
    opts?: { attachments?: import("./types").TaskAttachment[]; note?: Promise<string | undefined>; /** PF-3c — runs when the project took the task. */ filed?: () => void },
  ) => Promise<FileResult>;
  /**
   * PF-3 and PF-4 — file a task that is in To sort already, with one Undo
   * window. A project that asks for a field opens the one promote dialog.
   */
  fileTask: (id: string, line: CaptureLineState) => Promise<FileResult>;
  /**
   * PF-4 — the main button of the sort card (§9f.7 items 2 and 3). A company
   * project takes the path of `fileTask`. My own lists, and the project that
   * the task is in already, take the path of Clarify, because nothing is published.
   */
  fileSorted: (id: string, line: CaptureLineState) => Promise<FileResult>;
  /** S6g — the ONE promote dialog, hosted once (`PromoteHost`). `filing` is the
   *  PF-3 line whose project needs a field: the dialog then sends that request.
   *  `filed` runs when the server took it. */
  promoteDialog: { id: string; destination?: string; filing?: CaptureLineState; filed?: () => void } | null;
  openPromote: (id: string, destination?: string, filing?: CaptureLineState, filed?: () => void) => void;
  closePromote: () => void;
  /** Skip the current item (leave it in the inbox to process later) and move on. */
  skipToNextInbox: () => void;
  /** One-tap disposition (hover / keyboard triage) — no full decision tree.
   *  D-PM-38 (S5): DONE on a parent with open subtasks ASKS first
   *  (`subtaskPrompt`) unless `opts.includeSubtasks` already answers. */
  quickDispose: (
    id: string,
    disposition: Disposition,
    opts?: { includeSubtasks?: boolean },
  ) => void;
  /** D-PM-38 (S5) — the open subtask question, or null. */
  subtaskPrompt: SubtaskPrompt | null;
  /** The member answered: complete (or archive) with the subtasks, or not. */
  answerSubtaskPrompt: (includeSubtasks: boolean) => void;
  /** The archive dialog was cancelled: nothing is archived. */
  cancelSubtaskPrompt: () => void;
  /** Apply the same disposition to many items at once (multi-select). */
  /** D-PM-38 (S5): a bulk DONE over parents with open subtasks ASKS once
   *  for the batch, as the Projects bulk bar does. */
  bulkDispose: (
    ids: string[],
    disposition: Disposition,
    opts?: { includeSubtasks?: boolean },
  ) => void;
  /** Archive (hide from active views) or un-archive a task — independent of
   *  DONE. Optimistic; the row moves to / from the Archive view.
   *  D-PM-38 (S5): a task with subtasks asks first, with the box ticked. */
  archiveItem: (
    id: string,
    archived: boolean,
    opts?: { includeSubtasks?: boolean },
  ) => void;
  /** Archive (or un-archive) many tasks at once (multi-select). Optimistic +
   *  undoable; local overlay only (never touches the connected tool). */
  bulkArchive: (
    ids: string[],
    archived: boolean,
    opts?: { includeSubtasks?: boolean },
  ) => void;
  /** Lazily pull archived tasks into the store (they're excluded from the
   *  normal hydrate) — called when the Archive view is opened. */
  loadArchive: () => Promise<void>;
  /** Lazily pull DONE tasks into the store (excluded from the normal hydrate)
   *  — called when the Done view is opened. */
  loadDone: () => Promise<void>;
  /** Ids awaiting a delete confirmation (null = no dialog open). The delete
   *  becomes real only on confirmPendingDelete. */
  pendingDeleteIds: string[] | null;
  /** Request deletion of one or more items. Fresh inbox captures delete right
   *  away (undo covers them); ClickUp-synced OR already-clarified tasks open an
   *  "Are you sure?" confirm first (real consequences — the ClickUp task is
   *  ARCHIVED upstream, not hard-deleted, once the undo window passes). */
  requestDelete: (ids: string[]) => void;
  /** Confirm the pending delete (the dialog's primary action). */
  confirmPendingDelete: () => void;
  /** Dismiss the confirm dialog without deleting. */
  cancelPendingDelete: () => void;
  /**
   * True exactly when something is selected — i.e. when the bulk bar is up.
   *
   * ⚠️ **This is a DERIVED mirror of `selectedIds.size > 0`, not a mode**
   * (owner ruling 2026-08-10: /projects is canonical, /tasks conforms). It used
   * to be a mode you entered from a "Select" button, and entering it changed
   * what a click MEANT — the same row opened a task before the button and
   * toggled a checkbox after it. /projects never had that, and neither does
   * this app now: every list surface draws its checkbox unconditionally, beside
   * the row rather than over it, so clicking the row still opens it.
   *
   * It survives only because `TaskBoard` / `TaskCard` / `WaitingForView` still
   * read it while their own checkbox move lands. **Nothing may gate an
   * affordance on it again**; the invariant and the three surfaces that must
   * not consult it are pinned by `selectionParity.test.ts`.
   */
  selectMode: boolean;
  selectedIds: Set<string>;
  /** The last row picked WITHOUT shift — what a shift-click measures from.
   *
   *  WS-27ad: /tasks had no anchor at all, so shift did nothing here while it
   *  swept a range on /projects. The grammar is now one shared transition
   *  (`@/lib/selection.clickSelect`), so a member who learns shift-click on one
   *  surface has learnt it on both. */
  selectAnchor: string | null;
  /**
   * Pick one id.
   *
   * `visible` is the surface's OWN render order — the board walks columns, the
   * grouped list walks sections, and "between these two" means between them on
   * screen. The store cannot know it, so the surface passes it; a shift-click
   * with no order to measure against falls back to a plain toggle.
   */
  toggleSelected: (
    id: string,
    shift?: boolean,
    visible?: readonly string[],
  ) => void;
  /** Replace the selection outright — Shift+Arrow's swept superset. */
  extendSelection: (ids: readonly string[]) => void;
  /**
   * Select every row the view is currently showing, or clear if they already
   * all are — the header checkbox, /projects' `onToggleAll` (page.tsx) written
   * once here instead of at the call site.
   *
   * `visible` is the FILTERED set, never the whole store: "select all" on a
   * screen showing three of forty tasks has to mean those three, or the next
   * click archives thirty-seven rows nobody could see.
   */
  selectAllVisible: (visible: readonly string[]) => void;
  /**
   * Drop selected ids that are no longer on screen.
   *
   * A selection that outlives its filter is how a bulk action hits rows nobody
   * can see: select forty, type a search that leaves three, press Archive
   * believing you are acting on the three in front of you. /projects prunes on
   * every change of its visible set (`page.tsx`, `@/lib/selection.prune`); this
   * is the same rule on this side.
   */
  pruneSelection: (visible: readonly string[]) => void;
  /** Clear the selection (which also takes the bulk bar down). */
  clearSelection: () => void;
  /** Delete an item. SOFT delete (tombstone) → lossless Undo within the window,
   *  then purge (+ ClickUp propagation for synced tasks) on dismiss. */
  deleteItem: (id: string) => void;
  /** Delete many items at once (multi-select). Same soft-delete + undo model. */
  deleteItems: (ids: string[]) => void;
  /** Defer (tickler): hide from the active inbox until a date, then resurface. */
  deferItem: (id: string, dateIso: string) => void;
  /** Bring a deferred item back into the active inbox now. */
  undeferItem: (id: string) => void;
  /** Edit a task's editable fields — works for inbox captures AND clarified
   *  items (context/energy/estimate/due/stage/assignee/next action/notes).
   *  For a SYNCED ClickUp task, the mapped fields also back-sync upstream. */
  updateItem: (id: string, patch: ItemMetaPatch) => void;
  /** Apply one or many SCHEDULING changes (timebox / unschedule / move /
   *  resize / pin / plan-apply / roll-over / reflow) as a single UNDOABLE
   *  step: one snapshot, one undo-toast entry, however many blocks moved.
   *  `label` is the toast text ("Removed from calendar", "Planned 5 blocks"). */
  applySchedule: (
    label: string,
    changes: {
      id: string;
      patch: Pick<
        ItemMetaPatch,
        "scheduledStart" | "scheduledEnd" | "flexible"
      >;
    }[],
  ) => void;
  /** Drag-reorder: move `id` to `toIndex` within `groupItems` (the destination
   *  group's items in their current manual order), optionally re-filing it to a
   *  new workflow stage / provider status. Computes a fractional sortKey between
   *  the neighbours and patches sortKey (+ the stage change) in one write. */
  reorderItem: (
    id: string,
    groupItems: MyTask[],
    toIndex: number,
    refile?: { workflowStage?: string; providerStatus?: string },
  ) => void;
  /** Fetch a task's child subtasks (local rows) — the detail panel calls this
   *  on open. Not held in the main items list (subtasks are nested). */
  loadSubtasks: (id: string) => Promise<MyTask[]>;
  /** Add child subtasks to a task; returns the full ordered child list and
   *  bumps the parent's subtaskCount optimistically. */
  addSubtasks: (id: string, titles: string[]) => Promise<MyTask[]>;
  /** Inline-rename a captured item (fix a typo without clarifying). */
  renameItem: (id: string, title: string) => void;
  /** Fold an inbox capture INTO an existing synced task (dedup "add to the
   *  existing ClickUp task") instead of creating a duplicate: the capture is
   *  removed locally and its info is appended to the target (back-synced). */
  mergeIntoExisting: (id: string, targetId: string) => Promise<void>;
  /** Rename an existing task (the dedup match) to a more descriptive title
   *  taken from the inbox capture, then drop the capture. For a SYNCED target
   *  the new name back-syncs to the connected tool (ClickUp). */
  renameExistingFromCapture: (
    captureId: string,
    existingId: string,
    newTitle: string,
  ) => Promise<void>;
  /** File an inbox capture as a SUB-STEP of an existing task (clarify "this is
   *  a step of X"): it becomes a nested child of the parent and leaves the
   *  flat inbox/next lists. A SYNCED parent's child pushes to ClickUp. */
  fileUnderParent: (id: string, parentId: string) => Promise<void>;
  /** Undo the most recent dispose/clarify — restores the item(s) to the inbox. */
  undoLastChange: () => void;
  /** Dismiss the undo affordance without undoing (e.g. after a timeout). */
  dismissUndo: () => void;
  /** Load live data from the gateway; silently stays on mock data if absent. */
  hydrate: () => Promise<void>;
  /** The LOCAL Space→Folder→Project tree (Projects view). Loaded lazily when
   *  the Projects view opens; null until then. Under the lens it is a flat
   *  mirror of `areas` (S6b) — read `areas` instead. */
  localHierarchy: LocalHierarchy | null;
  loadLocalHierarchy: () => Promise<void>;
  /**
   * My Areas (WS-39 S6b) — a member's own categories under one store, flat
   * by D65. Empty on the demo backend.
   *
   * Every write is optimistic and lands through the S6a failure path: on a
   * refusal the list is re-read and `syncFailure` carries the reason, so the
   * sidebar shows the truth and the toast says why it moved back.
   */
  areas: LensArea[];
  loadAreas: () => Promise<void>;
  /** My personal root's id under the lens (S6b repair), read once on
   *  hydrate through `fetchMyRoot`. Null before a first capture.
   *  `isPersonalTask` reads it to keep Areas off a team task's Where picker. */
  personalRootId: string | null;
  /** Read `personalRootId` again when it is still null. A member's first
   *  capture creates the root, and a failed `fetchMyRoot` leaves it null
   *  too. Clarify reads the id, so a null that lingers after the root exists
   *  misreads every capture (audit 2026-09-24, repair P1). */
  refreshPersonalRoot: () => Promise<void>;
  /** Mint one. Resolves with the row, or `undefined` when refused (the
   *  reason is on `syncFailure`). */
  createArea: (name: string) => Promise<LensArea | undefined>;
  renameArea: (id: string, name: string) => Promise<void>;
  /** Remove one. Resolves with what the server DID — deleted, or archived
   *  with its tasks kept — or `undefined` when refused. The caller says which. */
  deleteArea: (id: string) => Promise<LensAreaRemoval | undefined>;
  /** The Area the lists are narrowed to, or null for all. Persists across
   *  views like `sourceFilter` — it is a scope, not a per-view filter. */
  selectedAreaId: string | null;
  selectArea: (id: string | null) => void;
  /**
   * S6e — "From Projects" (my_tasks_cutover.md §4.8 point 2). The ids of
   * tasks a colleague assigned to me on a board that I have not looked at:
   * `/my/inbox?untriaged=true`, rows with no overlay row of mine. The Inbox
   * draws them in a group at the top until I triage one.
   *
   * A STATED disposition is the triage — what Clarify and a quick dispose
   * write. A context, a defer or a planner block is not (the gateway's
   * `UNTRIAGED_CLAUSE` says why). `markTriaged` drops the ids at once so
   * the group answers the gesture, then re-reads the server's set AFTER the
   * write resolves — a re-read fired before the PATCH lands sees the
   * pre-write state and puts the id straight back. A refused write restores
   * the ids before that re-read.
   */
  fromProjectIds: ReadonlySet<string>;
  loadFromProjects: () => Promise<void>;
  markTriaged: (ids: readonly string[], write: Promise<unknown>) => void;
  /** S6e — the projects I lead (`/my/led`), with their open counts and my
   *  own open tasks in each. Empty on the demo backend. */
  ledProjects: LensLedProject[];
  loadLedProjects: () => Promise<void>;
  /** The led project the `projects` view is showing, or null. */
  selectedLedProjectId: string | null;
  selectLedProject: (id: string) => void;
  /** S6e — re-read ONE task through the lens after the shared body wrote
   *  to it on the board's routes, so the card and the strip agree with the
   *  board. A no-op on the demo backend. */
  refreshItem: (id: string) => Promise<void>;
  /** Re-read the whole list quietly (live backend only). WS-64 live refresh:
   *  My work calls it when a chat write or another process changed tasks. */
  reloadItems: () => Promise<void>;
  /**
   * D79 — put a task in ONE exact status of its own status set, and say so
   * in a receipt with Undo (`statusReceipt.ts`). `lanes` saves a second read
   * when the caller already holds them. Undo restores the prior status id.
   */
  setStatus: (
    id: string,
    statusId: string,
    opts?: { lanes?: readonly LensLane[]; includeSubtasks?: boolean },
  ) => Promise<void>;
  /**
   * D79 — move a task into a STAGE (a status category) of Next Actions.
   * With one status in that stage it writes at once. With two or more it
   * ASKS: `stagePrompt` holds the question, the card shows in the new
   * column, and `StagePromptHost` draws the status menu at `anchor`.
   * `noAsk` takes the first status without asking (quick-add). Done with
   * one Done status is Mark done. `onLanded` runs just before the write,
   * and never when the member backs out (the drag's rank).
   */
  setStage: (
    id: string,
    stage: NextCategory,
    opts?: {
      anchor?: () => PanelAnchor | null;
      onLanded?: () => void;
      noAsk?: boolean;
    },
  ) => Promise<"written" | "asked" | "none">;
  /** The open drag prompt, or null. See `setStage`. */
  stagePrompt: StagePrompt | null;
  /** The member picked a status in the drag prompt. */
  confirmStagePrompt: (statusId: string) => void;
  /** Escape or a click outside: the card goes back, and nothing is written. */
  cancelStagePrompt: () => void;
  /** People view: lazy roster load + edit + résumé ingestion. A person enters only through Organisation (owner directive 2026-09-21), so there is no create. */
  loadPeople: (opts?: { q?: string; includeInactive?: boolean }) => Promise<void>;
  savePerson: (id: string, body: OrgPersonWrite) => Promise<OrgPerson>;
  uploadPersonResume: (
    id: string,
    file: File
  ) => Promise<{ addedSkills: string[] }>;
  /** Create a local project (an Area); refreshes the tree + projects. */
  createLocalProject: (req: {
    outcome: string;
    spaceId?: string;
    folderId?: string;
  }) => Promise<void>;
  /** Duplicate-capture notice: the AI found the just-captured item is the
   *  same as (verdict "duplicate" — auto-skipped, undoable) or similar to
   *  (verdict "similar" — the user decides) an existing open item. */
  dupNotice: {
    verdict: "duplicate" | "similar";
    /** the freshly captured item (already removed when verdict=duplicate) */
    title: string;
    itemId: string | null;
    matchTitle: string;
    matchId: string;
    /** where the match already lives — its GTD disposition + source (local vs
     *  ClickUp) — so the notice can say "already in My tasks". */
    matchDisposition?: string;
    matchSource?: string;
  } | null;
  /** Resolve the dup notice: keep both / treat as the same (remove new) /
   *  rename the existing match to a clearer title (from the new capture, back-
   *  syncs for a SYNCED match) then drop the new copy / dismiss. */
  resolveDupNotice: (
    action: "keep" | "same" | "dismiss" | "rename",
    newTitle?: string,
  ) => void;
  /** A live write that did not land, after the optimistic row already moved.
   *  `SyncFailureToast` hands it to the toast seam; the store has re-fetched
   *  by the time it is set, so the list already shows the truth. */
  syncFailure: { message: string; at: number; retry?: () => void } | null;
  reportSyncFailure: (message: string, retry?: () => void) => void;
  clearSyncFailure: () => void;
  /**
   * S6c — the promote door. Move a task into a company project through ONE
   * request (`apiMoveTask`: destination, required fields, assignees), then
   * read it back through the lens so the card shows the row the server holds.
   *
   * ⚠️ Nothing optimistic. A refusal (D62, the assign guard, a blank required
   * field) THROWS with the gateway's sentence, and the caller says it through
   * the toast seam. The row does not move until the server says it did.
   * Under the lens a personal task that lands on a board is a PROMOTION
   * (D53.4): same row, new `project_id`, so the card's project label follows.
   */
  promoteItem: (id: string, req: LensMoveRequest) => Promise<PromoteOutcome>;
  /** Per-user task-manager settings (AI tiers + toggles). Defaults render
   *  immediately; hydrate() refreshes from the gateway. */
  settings: TaskSettings;
  /** True once `hydrate` read the saved settings. Before that, `settings.timezone` is the
   *  placeholder "UTC", and no client may judge the saved zone by it (RX-7). */
  settingsLoaded: boolean;
  /** Patch settings (optimistic; persisted via PUT /tasks/settings). */
  /** False when the server did not take the change. The next hydrate reconciles. */
  updateSettings: (patch: Partial<TaskSettings>) => Promise<boolean>;
  settingsModalOpen: boolean;
  openSettings: () => void;
  closeSettings: () => void;
  /** `seed` types words into the box first, for a member to check (NS-4b). */
  openQuickCapture: (mode: "single" | "sweep", seed?: string, fromAI?: boolean, review?: boolean) => void;
  closeQuickCapture: () => void;
  /** Open/close the clarify overlay for an item. */
  openClarify: (id: string) => void;
  closeClarify: () => void;
  /** Re-clarify an ALREADY-processed task (synced ClickUp task that skipped
   *  Clarify, or one that needs breaking down). Opens the same wizard seeded
   *  from the item's current state; a SYNCED task keeps its ClickUp binding. */
  reclarifyItemId: string | null;
  openReclarify: (id: string) => void;
  closeReclarify: () => void;
  /** Ask the assistant to fill a task's MISSING fields; returns the proposed
   *  values (the caller confirms, then applies via updateItem). */
  enrichItem: (id: string) => Promise<import("./api").EnrichFields>;
  /** Auto-assign @context to actionable tasks that have none; re-hydrates. */
  backfillContext: () => Promise<{ scanned: number; updated: number }>;
  /** Hand a task to a teammate: they become the owner, it moves to MY
   *  Waiting-For, and the server stamps the since-when (`delegated_at`, which
   *  migration 188 CHECKs). Renamed from `delegateLocalToClickUp` and stripped
   *  of `accountId`/`projectId`/`status` (D52, WS-39 S3a-client slice 4) —
   *  there is one store, so a teammate is assigned where the task already is
   *  rather than promoted into a second system. */
  delegateToPerson: (
    id: string,
    req: { assignee: Person; nextAction?: string; dueAt?: string },
  ) => Promise<void>;
}

/**
 * The one place a selection transition becomes store state.
 *
 * Every selection write goes through here so `selectMode` cannot drift from
 * `selectedIds.size > 0` — the drift is what made it a *mode* rather than a
 * fact about the bulk bar, and a mode is what changed the meaning of a click.
 * Keeping the derivation in one function is why the invariant is testable in
 * one place (`selectionParity.test.ts`) instead of at five call sites.
 */
function applySelection(next: SelectionState): Pick<
  TaskState,
  "selectedIds" | "selectAnchor" | "selectMode"
> {
  const selected = new Set(next.selected);
  return {
    selectedIds: selected,
    selectAnchor: next.anchor,
    selectMode: selected.size > 0,
  };
}

/** The one in-flight `ensureLive` hydrate, shared by every caller. */
let liveBoot: Promise<void> | null = null;

export const useTaskStore = create<TaskState>((set, get) => ({
  // Start EMPTY + loading. hydrate() fills from the gateway (live) or, only if
  // the gateway is truly absent, falls back to the bundled mocks (demo/local
  // dev). This is what stops production briefly flashing dummy tasks on load.
  items: [],
  projects: [],
  contexts: MOCK_CONTEXTS,
  people: [],
  orgPeople: [],
  backend: "demo",
  loading: true,
  providers: CONNECTED_PROVIDERS,
  localHierarchy: null,
  areas: [],
  personalRootId: null,
  refreshPersonalRoot: async () => {
    if (get().backend !== "live" || get().personalRootId !== null) return;
    try {
      const root = await fetchMyRoot();
      if (root?.id) set({ personalRootId: root.id });
    } catch {
      /* the next capture or hydrate tries again */
    }
  },
  selectedAreaId: null,
  fromProjectIds: new Set(),
  ledProjects: [],
  selectedLedProjectId: null,

  selectedView: "inbox",
  myToday: null,
  myTimezone: null,
  loadMyToday: async () => {
    try {
      const res = await lensFetchToday();
      if (res.today) {
        set({ myToday: res.today, myTimezone: res.timezone || null });
        return;
      }
    } catch {
      /* fall through to the stored zone below */
    }
    // The gateway is out of reach: read the date in the zone the store holds,
    // which is the zone the gateway would have used.
    set({
      myToday: localDate(Date.now(), get().settings.timezone),
      myTimezone: get().settings.timezone || null,
    });
  },
  selectedContext: null,
  focusedItemId: null,
  openFocus: (id) => set({ focusedItemId: id, selectedItemId: id }),
  closeFocus: () => set({ focusedItemId: null }),
  scheduleItemId: null,
  openSchedule: (id) => set({ scheduleItemId: id }),
  closeSchedule: () => set({ scheduleItemId: null }),
  eliminateItemId: null,
  openEliminate: (id) => set({ eliminateItemId: id }),
  closeEliminate: () => set({ eliminateItemId: null }),
  delegateItemId: null,
  openDelegate: (id) => set({ delegateItemId: id }),
  closeDelegate: () => set({ delegateItemId: null }),
  focusSessionId: null,
  focusMinimized: false,
  // Entering the room also closes the task-detail modal (z-[80], which would
  // otherwise sit ON TOP of the z-[70] room it just launched).
  enterFocusSession: (id, opts) =>
    set({
      focusSessionId: id,
      focusMinimized: opts?.minimized ?? false,
      focusedItemId: null,
    }),
  adoptItem: (item) =>
    set((s) => ({
      items: s.items.some((i) => i.id === item.id)
        ? s.items.map((i) => (i.id === item.id ? item : i))
        : [...s.items, item],
    })),
  ensureLive: async () => {
    if (get().backend === "live") return;
    liveBoot ??= get()
      .hydrate()
      .finally(() => {
        liveBoot = null;
      });
    await liveBoot;
  },
  minimizeFocusSession: () => set({ focusMinimized: true }),
  expandFocusSession: () => set({ focusMinimized: false }),
  clearFocusSession: () => set({ focusSessionId: null, focusMinimized: false }),
  sourceFilter: "all",
  setSourceFilter: (f) => set({ sourceFilter: f }),
  pendingPromote: null,
  promoteNotice: null,
  sendingIds: new Set(),
  clearPromoteNotice: () => set({ promoteNotice: null }),

  schedulePromote: ({ id, ids, projectName, commit, dropped, onCancel, words, wordsOf }) => {
    // One pending promote at a time. A second one for ANOTHER task sends the
    // first now, so the member never has two Undo windows over two moves.
    // ⚠️ A second one for the SAME task replaces the first: cancel, never
    // flush (S6g round 3). A flush sent the task to board A and then moved
    // it to board B when Clarify or the Move dialog was used again.
    // A task of a waiting BATCH leaves the batch first, and the rest is sent.
    if ((get().pendingPromote?.ids?.length ?? 0) > 1) get().cancelPromoteFor([id]);
    const waiting = get().pendingPromote;
    // The replaced promote's Undo hook, kept for the new one (round 4). A
    // Clarify promote puts the task out of the walk. A Move-dialog re-promote
    // brings no hook, and an Undo of it must still put the task back. The old
    // hook is NOT run here: the task is still being moved.
    let carried: (() => void) | null = null;
    if (waiting && !waiting.sending && waiting.id === id) {
      pendingCommit?.cancel();
      pendingCommit = null;
      carried = pendingCancel;
      pendingCancel = null;
    } else {
      pendingCommit?.flush();
    }
    const key = `tasks-promote:${id}:${++promoteSeq}`;
    pendingCancel = onCancel ?? carried;
    set({ pendingPromote: { id, ...(ids ? { ids } : {}), projectName, key, sending: false, ...(words ? { filing: words } : {}), ...(wordsOf ? { wordsOf } : {}) } });
    pendingCommit = deferCommit(() => {
      pendingCommit = null;
      pendingCancel = null;
      const now = get().pendingPromote;
      const still = (now?.key === key ? now.ids : undefined) ?? ids ?? [id];
      // A second promote takes the place of this one while it is on its way, so
      // the ids are held apart. Without them the row shows in To sort again.
      set((s) => ({
        sendingIds: new Set([...s.sendingIds, ...still]),
        ...(s.pendingPromote?.key === key
          ? { pendingPromote: { ...s.pendingPromote, sending: true } }
          : {}),
      }));
      const clear = () =>
        set((s) => ({
          sendingIds: new Set([...s.sendingIds].filter((i) => !still.includes(i))),
          ...(s.pendingPromote?.key === key ? { pendingPromote: null } : {}),
        }));
      // A commit that throws, or returns no promise, is a failure, not a crash.
      let sent: ReturnType<typeof commit>;
      try {
        sent = Promise.resolve(commit(still));
      } catch (err) {
        sent = Promise.reject(err);
      }
      sent.then(
        (outcome) => {
          clear();
          if (!outcome) throw new Error("The move answered nothing.");
          // An Undo of an EARLIER act restores the rows of its snapshot. This
          // move is sent and has no Undo, so the snapshot takes its row. The
          // object stays the same, or the toast would start its time again.
          const snap = get().undoSnapshot;
          if (snap) {
            const now = new Map(get().items.filter((i) => still.includes(i.id)).map((i) => [i.id, i]));
            snap.items = snap.items.map((i) => (snap.changedIds?.includes(i.id) ? i : (now.get(i.id) ?? i)));
          }
          // Read AFTER the move: `promoteItem` re-reads the company list when
          // the destination is new to it.
          const projectId = outcome.left ? outcome.projectId : outcome.item.projectId;
          const name =
            get().projects.find((p) => p.id === projectId)?.outcome ?? projectName;
          set({
            promoteNotice: {
              key,
              ...(ids ? {} : { taskId: id }),
              ...(outcome.done ?? (words ? words.done : promoteToast(outcome, name, dropped ?? null))),
            },
          });
        },
      ).catch(() => {
        clear();
        set({ promoteNotice: { key, failed: true } });
      });
    }, PROMOTE_UNDO_MS);
  },

  cancelPromoteFor: (ids) => {
    const pending = get().pendingPromote;
    if (!pending || pending.sending) return false;
    const all = pending.ids ?? [pending.id];
    const left = all.filter((id) => !ids.includes(id));
    if (left.length === all.length) return false;
    if (!left.length) return get().undoPromote();
    // PF-3b — one task leaves the batch, and the others still go.
    set({ pendingPromote: { ...pending, id: left[0], ids: left, ...(pending.wordsOf ? { filing: pending.wordsOf(left) } : {}) } });
    return true;
  },

  undoPromote: (only) => {
    if (only && get().pendingPromote?.key !== only) return false;
    const cancelled = pendingCommit?.cancel() ?? false;
    if (!cancelled) return false;
    pendingCommit = null;
    const hook = pendingCancel;
    pendingCancel = null;
    const { key, filing } = get().pendingPromote ?? {};
    set({
      pendingPromote: null,
      promoteNotice: key ? (filing ? { key, kept: true, ...(filing.kept ? { title: filing.kept } : {}) } : { key, failed: true }) : null,
    });
    hook?.();
    return true;
  },

  deferClarify: (id, decision, weight, projectName) => {
    // The walk moves on now, the way a sent decision moves it. A task this
    // session already counted (a Clarify re-promote) is not counted twice.
    set((s) => {
      const counted = s.clarifiedThisSession.has(id);
      const clarifiedThisSession = new Set(s.clarifiedThisSession).add(id);
      const nextInbox = clarifyQueue(s.items, clarifiedThisSession)[0];
      return {
        clarifiedThisSession,
        selectedItemId: nextInbox?.id ?? null,
        processedThisSession: s.processedThisSession + (counted ? 0 : 1),
      };
    });
    get().schedulePromote({
      id,
      projectName,
      commit: async () => {
        const server = await get().clarify(id, decision, weight, {
          reclarify: true,
          promoted: true,
        });
        const item = server ?? get().items.find((i) => i.id === id);
        if (!item) return { left: true, assignees: [] };
        return { left: false, item };
      },
      // Undo: nothing was sent, so the capture is undecided again. The
      // count comes off once, and only when the walk still holds the task.
      onCancel: () =>
        set((s) => {
          if (!s.clarifiedThisSession.has(id)) return {};
          const clarifiedThisSession = new Set(s.clarifiedThisSession);
          clarifiedThisSession.delete(id);
          return {
            clarifiedThisSession,
            processedThisSession: Math.max(0, s.processedThisSession - 1),
          };
        }),
    });
  },

  promoteDialog: null,
  openPromote: (id, destination, filing, filed) =>
    set({ promoteDialog: { id, destination, ...(filing ? { filing } : {}), ...(filed ? { filed } : {}) } }),
  closePromote: () => set({ promoteDialog: null }),

  subtaskPrompt: null,
  answerSubtaskPrompt: (includeSubtasks) => {
    const prompt = get().subtaskPrompt;
    if (!prompt) return;
    set({ subtaskPrompt: null });
    const answer = { includeSubtasks };
    if (prompt.kind === "complete") {
      // "Only this task" still completes the parent: the member asked to.
      if (prompt.bulk) {
        get().bulkDispose(prompt.ids, "DONE", answer);
        return;
      }
      if (prompt.statusId) {
        void get().setStatus(prompt.ids[0], prompt.statusId, {
          lanes: prompt.lanes,
          ...answer,
        });
      } else {
        get().quickDispose(prompt.ids[0], "DONE", answer);
      }
      return;
    }
    if (prompt.bulk) get().bulkArchive(prompt.ids, true, answer);
    else get().archiveItem(prompt.ids[0], true, answer);
  },
  cancelSubtaskPrompt: () => set({ subtaskPrompt: null }),

  fileCapture: async (line, opts) => {
    const { project, title } = line;
    const attachments = opts?.attachments;
    const dates = line.day ? { dueAt: dueInstantForDay(line.day), isHardDate: true } : undefined;
    const body = filingBody(line);
    if (!title) return "failed";
    if (line.list && get().backend === "live") return fileInList(set, get, line, opts);
    // A task that no organize request files says its log word at the capture.
    const said = { ...dates, filed: line.filed };
    if (!project) {
      get().capture(title, attachments, said);
      return "kept";
    }
    if (!body || get().backend !== "live") {
      const { landed } = await get().captureTo(title, project, attachments, said);
      return landed === "nowhere" ? "failed" : landed === "there" ? "filed" : "kept";
    }
    let server: MyTask;
    try {
      server = await apiCapture(title, undefined, attachments, dates);
    } catch (err) {
      get().reportSyncFailure(
        err instanceof Error && err.message ? `Couldn't capture it: ${err.message}` : "Couldn't capture it.",
      );
      return "failed";
    }
    void get().refreshPersonalRoot();
    // From here the task is in To sort, whatever happens next. It lands with
    // the answer of the project, so it does not flash there first.
    return fileOne(get, server.id, line, {
      note: opts?.note,
      land: () =>
        set((s) => ({ items: [server, ...s.items.filter((i) => i.id !== server.id)], lastCaptureIds: [server.id] })),
    });
  },

  fileTask: (id, line) =>
    fileOne(get, id, line, { filed: () => set((s) => ({ processedThisSession: s.processedThisSession + 1 })) }),

  fileSorted: async (id, line) => {
    const item = get().items.find((i) => i.id === id);
    if (!item || !line.title) return "failed";
    // The member changed the date, and organize cannot write this change. It
    // goes AFTER the filing, so an Undo or a refusal leaves the date alone.
    const dueAfter = item.dueAt && !line.dueAt && (!line.day || line.person) ? (dueOf(line) ?? "") : undefined;
    const to = line.project;
    if (get().backend === "live" && to?.kind === "project" && to.id !== item.projectId) return get().fileTask(id, { ...line, dueAfter });
    const { areas, personalRootId } = get();
    const inArea = areas.some((a) => a.id === item.projectId);
    const moves = Boolean((to && to.id !== item.projectId) || (!to && inArea));
    const sent = get().clarify(id, {
      kind: "next",
      nextAction: line.title,
      context: item.context ?? "",
      dest: { source: "LOCAL", provider: "local" },
      // "My tasks" for a task in an Area takes it out of the Area.
      projectId: to?.id ?? (inArea ? (personalRootId ?? undefined) : undefined),
      dueAt: dueOf(line),
      subtasks: line.steps,
      filed: line.filed,
      ...(line.person ? { assignee: { name: line.person.name, email: line.person.email } } : {}),
    });
    if (get().backend !== "live") {
      if (dueAfter !== undefined) get().updateItem(id, { dueAt: dueAfter });
      return "filed";
    }
    const snap = get().undoSnapshot;
    const write = Promise.resolve(sent).then(
      async () => {
        if (dueAfter === undefined || snap?.undone) return;
        try {
          const server = await apiPatchItem(id, { due_at: dueAfter });
          if (!snap?.undone) set((s) => ({ items: s.items.map((i) => (i.id === id ? server : i)) }));
        } catch {
          get().reportSyncFailure(DATE_STAYED);
        }
      },
      // `clarify` said the refusal already.
      () => undefined,
    );
    if (!snap?.changedIds?.includes(id)) return "filed";
    // Another person has the task now, so there is no Undo here.
    if (line.person) snap.sharedChangeTaskId = id;
    snap.sent = write;
    const home = item.projectId ?? personalRootId;
    snap.restore = async () => {
      if (moves && home) await apiMoveTask(id, { projectId: home });
      if ((dueOf(line) ?? "") !== (item.dueAt ?? "")) await apiPatchItem(id, { due_at: item.dueAt ?? "" });
      await get().refreshItem(id);
      if (moves) void get().loadAreas();
    };
    return "filed";
  },

  fileMany: async (all) => {
    const lines = all.filter((l) => l.title);
    if (!lines.length) return "failed";
    if (get().backend !== "live") {
      for (const l of lines) await get().fileCapture(l);
      return "kept";
    }
    let rows: MyTask[];
    try {
      rows = await apiCaptureLines(
        lines.map((l) => ({
          title: l.title,
          ...(l.day ? { dueAt: dueInstantForDay(l.day) } : {}),
          // A task that an organize request files says its log word there.
          ...(filingBody(l) ? {} : { filed: l.filed }),
        })),
      );
    } catch (err) {
      get().reportSyncFailure(
        err instanceof Error && err.message ? `Couldn't add them: ${err.message}` : "Couldn't add them.",
      );
      return "failed";
    }
    void get().refreshPersonalRoot();
    const made = lines.flatMap((line, i) => (rows[i] ? [{ line, id: rows[i].id }] : []));
    let refused: { n: number; err: unknown } = { n: 0, err: null };
    const refuse = (n: number, err: unknown) => {
      refused = { n: refused.n + n, err: refused.err ?? err };
    };
    // An Area is inside my own tree, so nothing is published and it needs no window.
    const moved: string[] = [];
    const toArea = made.filter((m) => m.line.project?.kind === "area").map(async (m) => {
      try {
        await apiMoveTask(m.id, { projectId: m.line.project!.id });
        moved.push(m.id);
      } catch (err) {
        refuse(1, err);
      }
    });
    // One question for each project: does it ask for a field?
    const byProject = new Map<string, typeof made>();
    for (const m of made) {
      if (m.line.project?.kind !== "project") continue;
      byProject.set(m.line.project.id, [...(byProject.get(m.line.project.id) ?? []), m]);
    }
    const needs: string[] = [];
    const files: typeof made = [];
    const asked = [...byProject].map(async ([projectId, group]) => {
      try {
        const plan = await projectsApi.previewMove({ task_ids: group.map((m) => m.id), destination_project_id: projectId });
        if ((plan.required_missing ?? []).length > 0) needs.push(group[0].line.project!.name);
        else files.push(...group);
      } catch (err) {
        refuse(group.length, err);
      }
    });
    await Promise.all([...toArea, ...asked]);
    // Land them all at once, with the filing in the same tick, so no row flashes in To sort.
    const fresh = new Set(rows.map((r) => r.id));
    set((s) => ({
      items: [...rows, ...s.items.filter((i) => !fresh.has(i.id))],
      // One Undo: the toast has it while tasks wait, and the list has it when none does.
      lastCaptureIds: files.length ? [] : rows.map((r) => r.id),
    }));
    if (moved.length) {
      void Promise.allSettled(moved.map((id) => get().refreshItem(id)));
      void get().loadAreas();
    }
    if (refused.n) get().reportSyncFailure(manyRefused(refused.n, made.length, refused.err));
    const left = made.length - moved.length - files.length;
    if (!files.length) {
      // The rows named a project, and it asks for a field. Say why they stayed.
      if (needs.length) set({ promoteNotice: { key: "tasks-lines-stay", ...keptManyWords(left, needs) } });
      return "kept";
    }
    const wordsFor = (some: typeof files) => filingManyWords(some.map((m) => m.line), left, needs);
    get().schedulePromote({
      id: files[0].id,
      ids: files.map((m) => m.id),
      projectName: files[0].line.project!.name,
      words: wordsFor(files),
      wordsOf: (ids) => wordsFor(files.filter((m) => ids.includes(m.id))),
      commit: async (ids) => {
        const going = files.filter((m) => ids.includes(m.id));
        let dropped = 0;
        const done: typeof files = [];
        let item: MyTask | null = null;
        let failure: unknown = null;
        // One after the other, so 20 tasks never hold 20 connections.
        for (const m of going) {
          // The member deleted it while the ones before it were sent.
          if (!get().items.some((i) => i.id === m.id)) {
            dropped += 1;
            continue;
          }
          try {
            const next = await apiOrganize(m.id, filingBody(m.line)!);
            item = next;
            done.push(m);
            set((s) => ({ items: s.items.map((i) => (i.id === m.id ? next : i)) }));
          } catch (err) {
            failure ??= err;
          }
        }
        const failed = going.length - dropped - done.length;
        if (failed) get().reportSyncFailure(manyRefused(failed, going.length, failure));
        if (!item) throw failure ?? new Error("Every task was deleted.");
        return { left: false, item, done: wordsFor(done).done };
      },
    });
    return "filing";
  },

  sendFiling: async (id, projectName, body, line) => {
    try {
      let item = await apiOrganize(id, body);
      // What organize cannot write. The task is filed, so a refusal here is no refused filing.
      const waits = line?.list?.disposition === "WAITING" && !line.person;
      if (line?.dueAfter !== undefined || waits) {
        const rest = { ...(line?.dueAfter !== undefined ? { due_at: line.dueAfter } : {}), ...(waits ? { disposition: "WAITING" as const } : {}) };
        item = await apiPatchItem(id, rest).catch(() => {
          get().reportSyncFailure(waits ? `It is in ${projectName}, but it is not in ${VIEW_TITLES.waiting}.` : DATE_STAYED);
          return item;
        });
      }
      set((s) => ({ items: s.items.map((i) => (i.id === id ? item : i)) }));
      return { left: false, item };
    } catch (err) {
      get().reportSyncFailure(filingRefused(projectName, err, homeOf(line ?? {})));
      throw err;
    }
  },

  captureLine: (raw, { targets, dest, attachments, dates }) => {
    const line = raw.trim();
    if (!line) return null;
    const parsed = parseProjectToken(line, targets);
    const to = dest ?? parsed.match ?? null;
    const title = dest ? line : parsed.match ? parsed.title : line;
    if (to && title) {
      void get()
        .captureTo(title, to, attachments, dates)
        .then((res) => {
          // The project has required fields the capture does not carry.
          // Open the promote dialog on it, prefilled, rather than send a
          // refusal.
          if (res.needsFields) {
            get().openPromote(res.needsFields.taskId, res.needsFields.destinationId);
          }
        });
      return to;
    }
    get().capture(line, attachments, dates);
    return null;
  },

  captureTo: async (title, dest, attachments, dates) => {
    const t = title.trim();
    if (!t) return {};
    if (get().backend !== "live") {
      // The demo backend has no board. Capture, and file the row locally.
      get().capture(t, attachments, dates);
      const id = get().lastCaptureIds[0];
      if (id) {
        set((s) => ({
          items: s.items.map((i) => (i.id === id ? { ...i, projectId: dest.id, projectName: dest.name } : i)),
        }));
      }
      return {};
    }
    // The capture first, in my root. A failed move below leaves a private
    // capture in my Inbox, never nothing.
    let server: MyTask;
    try {
      server = await apiCapture(t, undefined, attachments, dates);
    } catch (err) {
      get().reportSyncFailure(
        err instanceof Error && err.message ? `Couldn't capture it: ${err.message}` : "Couldn't capture it.",
      );
      return { landed: "nowhere" };
    }
    set((s) => ({ items: [server, ...s.items], lastCaptureIds: [server.id] }));
    void get().refreshPersonalRoot();
    const failed = (err: unknown) =>
      get().reportSyncFailure(
        `Couldn't move it to ${dest.name}: ${
          err instanceof Error && err.message ? err.message : "the move was refused"
        }. It stays in ${VIEW_TITLES.inbox}.`,
      );
    if (dest.kind === "area") {
      // Inside my own tree, which D62 allows. Nothing is published, so it
      // needs no Undo window.
      try {
        await apiMoveTask(server.id, { projectId: dest.id });
        await get().refreshItem(server.id);
        void get().loadAreas();
      } catch (err) {
        failed(err);
        return { landed: "inbox" };
      }
      return { landed: "there" };
    }
    // A company project. Ask the server what the move needs before sending.
    try {
      const plan = await projectsApi.previewMove({
        task_ids: [server.id],
        destination_project_id: dest.id,
      });
      if ((plan.required_missing ?? []).length > 0) {
        return { needsFields: { taskId: server.id, destinationId: dest.id } };
      }
    } catch (err) {
      failed(err);
      return {};
    }
    get().schedulePromote({
      id: server.id,
      projectName: dest.name,
      // `assignees` untouched: a capture is self-assigned, so it stays mine.
      commit: () =>
        get()
          .promoteItem(server.id, { projectId: dest.id })
          .catch((err: unknown) => {
            failed(err);
            throw err;
          }),
    });
    return {};
  },
  filters: DEFAULT_FILTERS,
  setFilters: (patch) => set((s) => ({ filters: { ...s.filters, ...patch } })),
  clearFilters: () => set({ filters: DEFAULT_FILTERS }),
  sort: DEFAULT_SORT,
  setSort: (patch) => set((s) => ({ sort: { ...s.sort, ...patch } })),
  groupBy: "",
  setGroupBy: (g) => set({ groupBy: g }),
  selectedItemId: null,
  lastCaptureIds: [],
  quickCaptureOpen: false,
  quickCaptureMode: "single",
  quickCaptureSeed: "",
  quickCaptureSeedFromAI: false,
  quickCaptureReview: false,
  clarifyModalOpen: false,
  processedThisSession: 0,
  clarifiedThisSession: new Set(),
  undoSnapshot: null,
  stagePrompt: null,
  pendingDeleteIds: null,
  selectMode: false,
  selectedIds: new Set<string>(),
  selectAnchor: null,

  toggleSelected: (id, shift = false, visible = []) =>
    set((s) =>
      applySelection(
        clickSelect(
          { selected: s.selectedIds, anchor: s.selectAnchor },
          visible,
          id,
          shift,
        ),
      ),
    ),
  extendSelection: (ids) =>
    set((s) => applySelection({ selected: new Set(ids), anchor: s.selectAnchor })),
  selectAllVisible: (visible) =>
    set((s) =>
      applySelection({
        // Already all on? Then the box is ticked and clicking it unticks —
        // the same transition /projects' header checkbox makes.
        selected: allSelected(s.selectedIds, visible)
          ? new Set<string>()
          : new Set(visible),
        anchor: null,
      }),
    ),
  pruneSelection: (visible) =>
    set((s) => {
      const kept = prune(s.selectedIds, visible);
      // Referentially stable when nothing left the screen: this runs from an
      // effect keyed on the visible set, and returning a fresh Set every time
      // would re-render every subscriber on every filter keystroke.
      if (kept.size === s.selectedIds.size) return {};
      return applySelection({ selected: kept, anchor: s.selectAnchor });
    }),
  clearSelection: () =>
    set(applySelection({ selected: new Set(), anchor: null })),

  selectView: (view) =>
    set({
      selectedView: view,
      selectedContext: null,
      selectedItemId: null,
      // A search/filter is scoped to the view you set it in — reset on nav so a
      // stale query doesn't silently hide items in the next view.
      filters: DEFAULT_FILTERS,
      // A multi-selection is scoped to its view too — drop it on nav so you
      // don't archive/delete rows you can no longer see. Through the same
      // helper as every other selection write, so this one cannot be the site
      // that reintroduces a `selectMode` disagreeing with the selection.
      ...applySelection({ selected: new Set(), anchor: null }),
    }),

  selectContext: (context) =>
    set({ selectedView: "next", selectedContext: context,
          selectedItemId: null }),

  selectItem: (id) => set({ selectedItemId: id }),

  capture: (title, attachments, dates) => {
    const t = title.trim();
    if (!t) return;
    const item = { ...makeCaptureItem(t, dates), attachments };
    set((s) => ({ items: [item, ...s.items], lastCaptureIds: [item.id] }));
    if (get().backend === "live") {
      // Optimistic row already shown; swap in the server row (real id) when it lands.
      sync(
        apiCapture(t, undefined, attachments, dates).then((server) => {
          set((s) => ({
            items: s.items.map((i) => (i.id === item.id ? server : i)),
            lastCaptureIds: s.lastCaptureIds.map((x) =>
              x === item.id ? server.id : x,
            ),
            selectedItemId:
              s.selectedItemId === item.id ? server.id : s.selectedItemId,
          }));
          // A first capture creates my root. Learn its id now.
          void get().refreshPersonalRoot();
          // Background duplicate check (capture stays frictionless): the AI
          // compares the new capture against open items. Confident duplicate
          // → auto-remove with an undoable notice; similar → ask the user.
          if (!get().settings.captureDedup) return;
          apiAtomize(t, { excludeIds: [server.id] })
            .then(({ items: cands }) => {
              const c = cands[0];
              // The atomizer sees the just-created row too — a self-match
              // (same id) is not a duplicate.
              if (!c || c.verdict === "new" || !c.matchId || c.matchId === server.id) return;
              if (c.verdict === "duplicate") {
                set((s) => ({
                  items: s.items.filter((i) => i.id !== server.id),
                  dupNotice: {
                    verdict: "duplicate", title: server.title,
                    itemId: null, matchTitle: c.matchTitle ?? "",
                    matchId: c.matchId!,
                    matchDisposition: c.matchDisposition,
                    matchSource: c.matchSource,
                  },
                }));
                sync(apiDeleteItem(server.id));
              } else {
                set({
                  dupNotice: {
                    verdict: "similar", title: server.title,
                    itemId: server.id, matchTitle: c.matchTitle ?? "",
                    matchId: c.matchId!,
                    matchDisposition: c.matchDisposition,
                    matchSource: c.matchSource,
                  },
                });
              }
            })
            .catch(() => { /* dedup is best-effort */ });
        }),
      );
    }
  },

  dupNotice: null,

  syncFailure: null,
  reportSyncFailure: (message, retry) =>
    set({ syncFailure: { message, at: Date.now(), retry } }),
  clearSyncFailure: () => set({ syncFailure: null }),

  promoteItem: async (id, req) => {
    // One request, then the truth. `apiMoveTask` throws when the lens is off
    // (on purpose — the old store has no board to move onto), and the
    // gateway's refusals throw with their own sentence. Neither touches the
    // list: the card only changes once `my/tasks/{id}` says where it is.
    const answer = await apiMoveTask(id, req);
    let moved: MyTask;
    try {
      moved = await lensGetItem(id);
    } catch (err) {
      // The move COMMITTED. A 404 here is not a failure: `my/tasks/{id}`
      // reads through my membership, and a promote that handed the task to
      // a colleague (or from which I had already removed myself) takes it
      // out of my list. Reporting that as "couldn't move it" told the member
      // the opposite of what happened. Drop the row; the caller says where
      // it went.
      if (err instanceof ProjectsApiError && err.status === 404) {
        set((s) => ({ items: s.items.filter((i) => i.id !== id) }));
        return { left: true, projectId: req.projectId, assignees: req.assignees ?? [] };
      }
      throw err;
    }
    set((s) => ({ items: s.items.map((i) => (i.id === id ? moved : i)) }));
    // The label on the card reads `projects`, the company list. A destination
    // the list does not hold yet (a project created since the hydrate) would
    // leave a promoted task with no name, so re-read the list when it is
    // missing — and only then, so the common case stays one round trip.
    if (moved.projectId && !get().projects.some((p) => p.id === moved.projectId)) {
      try {
        set({ projects: await fetchProjects() });
      } catch {
        /* the next hydrate reconciles */
      }
    }
    return { left: false, item: moved, ...(answer?.finished_project ? { finished: true } : {}) };
  },

  resolveDupNotice: (action, newTitle) => {
    const n = get().dupNotice;
    if (!n) return;
    if (action === "keep" && n.verdict === "duplicate") {
      // Re-add the auto-skipped capture ("add anyway").
      get().capture(n.title);
    } else if (action === "same" && n.verdict === "similar" && n.itemId) {
      // The user confirmed it's the same item — remove the new copy.
      const id = n.itemId;
      set((s) => ({ items: s.items.filter((i) => i.id !== id) }));
      if (get().backend === "live") sync(apiDeleteItem(id));
    } else if (action === "rename") {
      // The new capture's title is clearer — rename the existing match to it
      // (back-syncs for a SYNCED match), then drop the new copy if it's still
      // around (verdict "similar"; a "duplicate" was already auto-removed).
      const title = (newTitle ?? n.title).trim();
      if (title) {
        set((s) => ({
          items: s.items.map((i) =>
            i.id === n.matchId
              ? { ...i, title, updatedAt: new Date().toISOString() }
              : i,
          ),
        }));
        if (get().backend === "live") sync(apiPatchItem(n.matchId, { title }));
        if (n.itemId) {
          const id = n.itemId;
          set((s) => ({ items: s.items.filter((i) => i.id !== id) }));
          if (get().backend === "live") sync(apiDeleteItem(id));
        }
      }
    }
    set({ dupNotice: null });
  },

  captureMany: (text) => {
    const lines = text
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    if (!lines.length) return;
    const newItems = lines.map((l) => makeCaptureItem(l));
    set((s) => ({
      items: [...newItems, ...s.items],
      lastCaptureIds: newItems.map((i) => i.id),
    }));
    if (get().backend === "live") {
      sync(
        apiCaptureBatch(lines).then((serverItems) => {
          // A first capture creates my root. Learn its id now.
          void get().refreshPersonalRoot();
          set((s) => {
            const byIndex = new Map(
              newItems.map((tmp, idx) => [tmp.id, serverItems[idx]]),
            );
            return {
              items: s.items.map((i) => byIndex.get(i.id) ?? i),
              lastCaptureIds: s.lastCaptureIds.map(
                (x) => byIndex.get(x)?.id ?? x,
              ),
            };
          });
        }),
      );
    }
  },

  quickAddNext: (title, prefill) => {
    const t = title.trim();
    if (!t) return null;
    const now = new Date().toISOString();
    // A quick-add into the Done group is a log entry, not a to-do (D73.9:
    // the groups are status categories).
    const lastStage = prefill.statusCategory === "done";
    // WS-27ad — a flat view's box says which bucket outright (`viewQuickAdd`:
    // Someday incubates, Done logs). The board's last-stage rule stands where
    // nothing was said.
    const disposition: Disposition =
      prefill.disposition ?? (lastStage ? "DONE" : "NEXT");
    const item: MyTask = {
      ...makeCaptureItem(t),
      // Born clarified: the group the add sits in already answered "what is
      // this?" — it is a next action ON that stage/context/energy, and the
      // title IS the next physical step.
      nextAction: t,
      clarifiedAt: now,
      ...prefill,
      disposition,
      // Stamped from the resolved disposition, not from the stage rule alone —
      // a Done logged from the Done list is as complete as one dropped in the
      // last column, and a completed row with no `completedAt` sorts as if it
      // finished in 1970.
      ...(disposition === "DONE" ? { completedAt: now } : {}),
    };
    set((s) => ({ items: [item, ...s.items] }));
    if (get().backend === "live") {
      sync(
        // Create + clarify as capture-then-patch: /items has no "born NEXT"
        // shape, and this is the same two-step Clarify itself rides.
        apiCapture(t).then(async (server) => {
          const body: Parameters<typeof apiPatchItem>[1] = {
            disposition: item.disposition,
            next_action: t,
          };
          if (prefill.context !== undefined) body.context = prefill.context;
          if (prefill.energy !== undefined) body.energy = prefill.energy;
          if (prefill.deepWork !== undefined) body.deep_work = prefill.deepWork;
          // If the clarify PATCH fails the capture still exists — keep the
          // server row (it will show in the Inbox, which is honest) rather
          // than inviting a duplicate-creating retry.
          const final = await apiPatchItem(server.id, body).catch(() => server);
          set((s) => ({
            items: s.items.map((i) => (i.id === item.id ? final : i)),
          }));
          // D79: a quick-add in the In progress group lands in the FIRST
          // In progress status of my root, with no question, and the
          // receipt names it.
          const want = prefill.statusCategory;
          if (want === "in_progress" && final.statusCategory !== want)
            await get().setStage(final.id, want, { noAsk: true });
        }),
      );
    }
    return item.id;
  },

  undoLastCapture: () => {
    const ids = get().lastCaptureIds;
    if (!ids.length) return;
    const remove = new Set(ids);
    set((s) => ({
      items: s.items.filter(
        (i) => !(remove.has(i.id) && i.disposition === "INBOX"),
      ),
      lastCaptureIds: [],
    }));
    if (get().backend === "live") {
      // `sync` reads the list at a failure, so each delete must answer first.
      sync(
        Promise.allSettled(ids.map((id) => apiDeleteItem(id))).then((writes) => {
          const failed = writes.find((w) => w.status === "rejected");
          if (failed) throw (failed as PromiseRejectedResult).reason;
        }),
      );
    }
  },

  openQuickCapture: (mode, seed = "", fromAI = false, review = false) =>
    set({
      quickCaptureReview: review && seed.trim() !== "",
      quickCaptureOpen: true,
      quickCaptureMode: mode,
      quickCaptureSeed: seed.slice(0, 500),
      quickCaptureSeedFromAI: fromAI && seed.trim() !== "",
    }),
  closeQuickCapture: () => set({ quickCaptureOpen: false }),
  openClarify: (id) => set({ selectedItemId: id, clarifyModalOpen: true }),
  closeClarify: () => set({ clarifyModalOpen: false }),
  reclarifyItemId: null,
  openReclarify: (id) => set({ selectedItemId: id, reclarifyItemId: id }),
  closeReclarify: () => set({ reclarifyItemId: null }),

  enrichItem: async (id) => {
    if (get().backend !== "live") return {};
    try {
      return await apiEnrichItem(id);
    } catch {
      return {};
    }
  },

  backfillContext: async () => {
    if (get().backend !== "live") return { scanned: 0, updated: 0 };
    const res = await apiBackfillContext();
    if (res.updated > 0) {
      // Contexts changed server-side — re-pull so the @context sidebar + the
      // Next Actions list reflect the new assignments.
      try {
        set({ items: await fetchItems("all") });
      } catch {
        /* next hydrate reconciles */
      }
    }
    return res;
  },

  delegateToPerson: async (id, req) => {
    if (get().backend !== "live") return;
    let server: MyTask;
    try {
      server = await apiDelegateItem(id, {
        assignee: { name: req.assignee.name, email: req.assignee.email },
        next_action: req.nextAction,
        due_at: req.dueAt,
      });
    } catch (err) {
      // The dialog shows the reason inline; the list must not keep showing
      // a hand-off that did not happen.
      await refetchAfterFailure(set);
      throw err;
    }
    // The row is now WAITING (no longer in My tasks). Swap in the
    // authoritative server row rather than patching locally: the server is
    // what stamped `delegated_at`, and a local guess at it would be the one
    // field the Waiting-For list sorts and ages by.
    set((s) => ({ items: s.items.map((i) => (i.id === id ? server : i)) }));
  },

  clarify: (id, decision, weight, opts) => {
    // A fresh decision on the same task replaces a waiting promote. The
    // promote's own commit passes `promoted`, and by then nothing is pending.
    if (!opts?.promoted) get().cancelPromoteFor([id]);
    flushPendingPurge(get().undoSnapshot, get().backend, removalScope(get()));
    // The confirmed matrix flags overlay the decision. Applied locally to the
    // clarified row and (live) patched after organize, independent of the GTD
    // disposition so the golden-eval organize path stays untouched.
    const applyWeight = (i: MyTask): MyTask =>
      weight ? { ...i, important: weight.important, leveraged: weight.leveraged, deepWork: weight.deepWork } : i;
    set((s) => {
      const snapshot: UndoSnapshot = {
        items: s.items,
        projects: s.projects,
        processed: s.processedThisSession,
        selectedItemId: s.selectedItemId,
        label: clarifyLabel(decision, placeOfIds(s, [id])),
        changedIds: [id],
      };
      // A "From Projects" row: undo clears the stated triage and puts it back
      // in the group — unless the decision also changed the shared task.
      const before = s.items.find((i) => i.id === id);
      if (s.fromProjectIds.has(id)) {
        if (before && clarifyChangesSharedTask(before, decision)) {
          snapshot.sharedChangeTaskId = id;
        } else {
          snapshot.untriagedIds = [id];
        }
      }
      let projects = s.projects;
      let items: MyTask[];
      if (decision.kind === "project") {
        // Create a project and make this item its first next action. OWNER is
        // independent of SIZE (Sort→Shape): a project can ALSO be delegated —
        // mirror that the same way applyDecision's "delegate" case does.
        const now = new Date().toISOString();
        const pid = nextId();
        const tf =
          targetFields(decision.dest) ??
          { source: "LOCAL" as const, provider: "local" as ProviderKind, syncState: "local" as const };
        const project: MyTasksProject = {
          id: pid,
          source: tf.source,
          provider: tf.provider,
          accountId: tf.accountId,
          outcome: decision.outcome,
          status: "ACTIVE",
          hasNextAction: true,
        };
        projects = [project, ...s.projects];
        const delegated = !!decision.assignee;
        items = s.items.map((i) =>
          i.id === id
            ? {
                ...i,
                disposition: delegated ? "WAITING" : "NEXT",
                isMine: !delegated,
                waitingOn: delegated ? decision.assignee : i.waitingOn,
                delegatedAt: delegated ? now : i.delegatedAt,
                nextAction: decision.nextAction,
                context: decision.context,
                energy: decision.energy,
                projectId: pid,
                source: tf.source,
                provider: tf.provider,
                accountId: tf.accountId,
                syncState: tf.syncState,
                providerStatus: decision.status,
                dueAt: decision.dueAt ?? i.dueAt,
                assignee: decision.assignee ?? i.assignee,
                updatedAt: now,
                clarifiedAt: now,
              }
            : i,
        );
      } else {
        items = s.items.map((i) => (i.id === id ? applyDecision(i, decision) : i));
      }
      // Overlay the confirmed matrix flags on the clarified row.
      if (weight) items = items.map((i) => (i.id === id ? applyWeight(i) : i));
      // Re-clarify (the item wasn't in the inbox) is an in-place edit — don't
      // walk the inbox, bump the session counter, or close the reclarify modal
      // out from under the wizard's own close handler.
      //
      // ⚠️ An untriaged "From Projects" row (S6e) is a FIRST clarify, not a
      // re-clarify. Its disposition is derived (NEXT, SOMEDAY or WAITING), so
      // a test on INBOX alone read it as an edit and the walk never advanced.
      const wasInbox = isClarifiable(
        s.items.find((i) => i.id === id) ?? { id, disposition: "" },
        s.fromProjectIds,
        s.clarifiedThisSession,
      );
      // An explicit Re-clarify is an edit whatever the row's state, so the
      // caller says so rather than the store guessing from the disposition.
      if (!wasInbox || opts?.reclarify) {
        // S6g — a promote has no Undo after the send (D62). Its toast offers
        // "Open board" instead, so the one-level undo keeps what it held.
        return { items, projects, undoSnapshot: opts?.promoted ? s.undoSnapshot : snapshot };
      }
      // Live: `markTriaged` below drops the id and re-reads the server's set
      // after the write lands. Demo: nothing re-reads, so drop it here.
      let fromProjectIds = s.fromProjectIds;
      if (s.backend !== "live" && fromProjectIds.has(id)) {
        const next = new Set(fromProjectIds);
        next.delete(id);
        fromProjectIds = next;
      }
      const clarifiedThisSession = new Set(s.clarifiedThisSession).add(id);
      // advance to the OLDEST remaining item of the walk — GTD processes FIFO
      const nextInbox = clarifyQueue(items, clarifiedThisSession)[0];
      return {
        items,
        projects,
        fromProjectIds,
        clarifiedThisSession,
        selectedItemId: nextInbox?.id ?? null,
        processedThisSession: s.processedThisSession + 1,
        undoSnapshot: snapshot,
      };
    });
    if (get().backend !== "live") return undefined;
    {
      const apply = apiOrganize(id, decisionToOrganizeBody(decision));
      // A clarify decision states a disposition: it is the triage (S6e).
      get().markTriaged([id], apply);
      // ⚠️ A refused decision is NOT swallowed (S6a repair). The row moved
      // optimistically above; a 4xx from organize (the assign guard, a
      // privacy refusal, a missing project) used to vanish into `sync`, and
      // the member watched the item leave the inbox while the server kept
      // it exactly where it was. Refetch, so the list tells the truth, and
      // say why through the toast seam.
      const onRefused = async (err: unknown) => {
        await refetchAfterFailure(set);
        // A refused kind=project may still have minted the Area before the
        // rest rolled back, or not — the list is the only honest answer.
        void get().loadAreas();
        get().reportSyncFailure(
          err instanceof Error && err.message
            ? `Couldn't organize it: ${err.message}`
            : "Couldn't organize it. The item is back where it was.",
        );
      };
      // Persist the confirmed matrix flags (best-effort; independent of
      // organize so a flag hiccup never blocks the decision). D78: Important
      // and Leveraged are the task's SHARED answer, so only a flag the member
      // actually changed is sent. Deep work is mine and always goes.
      if (weight) {
        const before = get().items.find((i) => i.id === id);
        sync(
          apply.then(
            async () => {
              const updated = await apiPatchItem(id, weightPatch(before, weight));
              set((s) => ({
                items: s.items.map((i) => (i.id === id ? updated : i)),
              }));
            },
            // A refused organize: `onRefused` already said it, once (UXD-1).
            () => undefined,
          ),
        );
      }
      if (decision.kind === "project") {
        // The server mints its own project id — reconcile both lists so the
        // optimistic local project/id drift doesn't linger.
        sync(
          apply.then(async () => {
            const [items, projects] = await Promise.all([
              fetchItems("all"),
              fetchProjects(),
            ]);
            set({ items, projects });
            // Under the lens kind=project minted an AREA (S6b). The sidebar
            // reads `areas`, not `projects`, so re-read it or the new Area
            // is invisible until a reload (S6b repair).
            void get().loadAreas();
          }, onRefused),
        );
      } else {
        sync(
          apply.then(async (server) => {
            set((s) => ({
              items: s.items.map((i) => (i.id === id ? server : i)),
            }));
            // The open counts on the Areas moved with this task (S6b).
            void get().loadAreas();
            // ⚠️ The push-on-accept arm was DELETED here (D52, WS-39
            // S3a-client slice 4). It pushed an accepted decision to the
            // connected tool when `syncState` said it was stageable — and
            // there is no connected tool, so `POST /tasks/items/{id}/push`
            // could do nothing but 400 and leave the item marked pending
            // behind a Push button that had also been deleted. Same class as
            // S1's auto-sync-on-open: a control that cannot succeed, firing
            // where nobody asked it to.
          }, onRefused),
        );
      }
      // S6g — the caller that waits (a deferred promote) reads the server row.
      // A refusal is already reported above, through the toast seam.
      return apply;
    }
  },

  /** LIVE member refresh for one workspace (delegate-picker freshness). */
  skipToNextInbox: () =>
    set((s) => {
      // The same walk Clarify advances through: the captures, oldest first
      // (D170, INB-1). A row opened from My tasks is off the walk, so skip
      // moves to the first capture.
      const inbox = clarifyQueue(s.items, s.clarifiedThisSession);
      const idx = inbox.findIndex((i) => i.id === s.selectedItemId);
      if (inbox.length === 0 || (idx >= 0 && inbox.length === 1)) return s; // nothing else to move to
      const next = inbox[(idx + 1) % inbox.length];
      return { selectedItemId: next.id };
    }),

  quickDispose: (id, disposition, opts) => {
    // D-PM-38 decision 2 (S5) — DONE on a parent with open subtasks ASKS,
    // and never blocks. The answer comes back through `answerSubtaskPrompt`.
    const asking = get().items.find((i) => i.id === id);
    if (
      disposition === "DONE" &&
      opts?.includeSubtasks === undefined &&
      asking &&
      asking.disposition !== "DONE" &&
      openStepsOf(asking) > 0
    ) {
      set({
        subtaskPrompt: {
          kind: "complete",
          ids: [id],
          count: openStepsOf(asking),
          title: asking.title,
        },
      });
      return;
    }
    get().cancelPromoteFor([id]);
    flushPendingPurge(get().undoSnapshot, get().backend, removalScope(get()));
    // D79 — only a gesture that can move the status reads the server's
    // status first, and only that one's Undo may write a status back.
    //
    // The plan comes from the SERVER: the row read before the write, and
    // the rows the write answered with. Never from the local category,
    // which is as old as the last hydrate. A teammate who closed the task
    // since then makes a NEXT here reopen it (`reopen_if_closed`), and the
    // local row cannot know that.
    //
    // DONE plans whenever the status moved, closed before or not. A task a
    // teammate put in Cancelled, or in a second Done status, is moved by
    // `/complete` to the FIRST Done status, and Undo must put it back.
    const live = get().backend === "live";
    const priorRead =
      live && dispositionCanMoveStatus(disposition) ? lensGetItem(id).catch(() => null) : null;
    // D-PM-38 (S5) — "Complete all": ONE request closes the parent and every
    // open descendant, each in its own set. Its Undo record rides along.
    const cascade =
      live && disposition === "DONE" && opts?.includeSubtasks
        ? (priorRead ?? Promise.resolve(null)).then(() => apiCompleteCascade(id))
        : null;
    const write = cascade
      ? cascade.then(
          (done) => {
            set((s) => ({ items: s.items.map((i) => (i.id === id ? (done.item ?? i) : i)) }));
            return done.item ? [done.item] : [];
          },
          async (err: unknown) => {
            await refetchAfterFailure(set);
            get().reportSyncFailure(
              err instanceof Error && err.message ? err.message : "Couldn't complete the task.",
            );
            return [] as MyTask[];
          },
        )
      : live
        ? (priorRead ?? Promise.resolve(null)).then(() =>
            disposeLive(set, get, [id], disposition),
          )
        : null;
    const statusRevert =
      priorRead && write
        ? {
            id,
            plan: Promise.all([priorRead, write]).then(async ([before, rows]) => {
              if (!before || !(disposition === "DONE" || dispositionMovesStatus(before, disposition)))
                return null;
              // MW-1. A Done can land and its read fail. Undo then asks again.
              const after =
                rows.find((r) => r.id === id) ??
                (disposition === "DONE" && rows !== REFUSED
                  ? await lensGetItem(id).catch(() => null)
                  : null);
              return statusRevertPlan(before, after?.statusId);
            }),
            wasClosed: priorRead.then((before) => closesTask(before?.statusCategory ?? "")),
          }
        : undefined;
    set((s) => {
      return {
        items: s.items.map((i) => (i.id === id ? disposeOne(i, disposition) : i)),
        processedThisSession: s.processedThisSession + 1,
        clarifiedThisSession: new Set(s.clarifiedThisSession).add(id),
        undoSnapshot: {
          items: s.items,
          projects: s.projects,
          processed: s.processedThisSession,
          selectedItemId: s.selectedItemId,
          label:
            disposition === "TRASH"
              ? removalReceipt(placeOfIds(s, [id]))
              : DISPOSE_LABEL[disposition] ?? "Filed",
          changedIds: [id],
          // D79 — DONE completes, and an open disposition reopens a closed
          // task. Only then does Undo put the server's prior status back.
          statusRevert,
          // A "From Projects" row was untriaged: undo CLEARS the stated
          // disposition and puts it back in the group, as Clarify's undo
          // does. Writing the displayed value back stated a triage.
          untriagedIds: s.fromProjectIds.has(id) ? [id] : undefined,
          cascadeRevert: cascade
            ? cascade.then((done) => done.changes, () => [])
            : undefined,
        },
      };
    });
    if (write) {
      if (disposition === "DONE") holdRow(id, write);
      get().markTriaged([id], write);
      const snap = get().undoSnapshot;
      if (cascade) {
        // The receipt counts what the SERVER closed ("Completed · and 3
        // subtasks"), and the closed subtasks on my lists are read again.
        void cascade.then(
          (done) => {
            const label = completeReceipt(done.cascaded);
            if (get().undoSnapshot === snap && snap) set({ undoSnapshot: { ...snap, label } });
            const mine = new Set(get().items.map((i) => i.id));
            return Promise.all(
              done.changes
                .filter((c) => mine.has(c.task_id))
                .map((c) => get().refreshItem(c.task_id)),
            );
          },
          () => withdrawDone(set, id, snap),
        );
      } else if (disposition === "DONE") {
        void write.then((rows) =>
          rows === REFUSED ? withdrawDone(set, id, snap) : nameTheDoneStatus(set, get, id, snap),
        );
      }
    }
  },

  bulkDispose: (ids, disposition, opts) => {
    // D-PM-38 decision 2 (S5) — a bulk Done over parents with open subtasks
    // asks ONCE for the batch. "Only this task" completes the selection.
    if (disposition === "DONE" && opts?.includeSubtasks === undefined) {
      const picked = new Set(ids);
      const summary = bulkSubtaskSummary(
        get()
          .items.filter((i) => picked.has(i.id) && i.disposition !== "DONE")
          .map((i) => ({
            id: i.id,
            subtasks: { done: i.subtaskDone ?? 0, total: i.subtaskCount ?? 0 },
          })),
        picked,
      );
      if (summary.open > 0) {
        set({
          subtaskPrompt: {
            kind: "complete",
            ids,
            count: summary.open,
            bulk: true,
            summary: bulkSummaryLine(summary) ?? undefined,
          },
        });
        return;
      }
    }
    get().cancelPromoteFor(ids);
    flushPendingPurge(get().undoSnapshot, get().backend, removalScope(get()));
    const cascade =
      get().backend === "live" && disposition === "DONE" && opts?.includeSubtasks
        ? Promise.allSettled(ids.map((id) => apiCompleteCascade(id))).then(async (settled) => {
            const done = settled.flatMap((r) => (r.status === "fulfilled" ? [r.value] : []));
            const failed = settled.find((r) => r.status === "rejected") as
              | PromiseRejectedResult
              | undefined;
            if (failed) {
              await refetchAfterFailure(set);
              get().reportSyncFailure(
                `${settled.length - done.length} of ${settled.length} could not be completed: ${errText(failed.reason)}`,
              );
            }
            return done;
          })
        : null;
    set((s) => {
      const set_ = new Set(ids);
      const affected = s.items.filter(
        (i) => set_.has(i.id) && i.disposition === "INBOX",
      ).length;
      return {
        items: s.items.map((i) =>
          set_.has(i.id) ? disposeOne(i, disposition) : i,
        ),
        processedThisSession: s.processedThisSession + affected,
        clarifiedThisSession: new Set([...s.clarifiedThisSession, ...ids]),
        undoSnapshot: {
          items: s.items,
          projects: s.projects,
          processed: s.processedThisSession,
          selectedItemId: s.selectedItemId,
          label:
            disposition === "TRASH"
              ? removalReceipt(placeOfIds(s, ids), s.items.filter((i) => set_.has(i.id)).length)
              : `${DISPOSE_LABEL[disposition] ?? "Filed"} ${affected} item${affected === 1 ? "" : "s"}`,
          changedIds: ids,
          cascadeRevert: cascade
            ? cascade.then((done) => done.flatMap((d) => d.changes))
            : undefined,
        },
      };
    });
    if (get().backend !== "live") return;
    if (cascade) {
      // "Complete all": each task through `/complete?include_subtasks=true`.
      // Settled, not raced, as `lensBulkDispose` does: one refusal must not
      // hide that the rest completed. Undo puts each subtask's exact prior
      // status back (`cascadeRevert`).
      const write = cascade.then((done) => {
        const rows = done.flatMap((d) => (d.item ? [d.item] : []));
        const byId = new Map(rows.map((r) => [r.id, r]));
        set((s) => ({ items: s.items.map((i) => byId.get(i.id) ?? i) }));
        const closed = done.reduce((sum, d) => sum + d.cascaded, 0);
        const snap = get().undoSnapshot;
        if (snap?.cascadeRevert && closed) {
          set({ undoSnapshot: { ...snap, label: `${snap.label} · and ${closed} subtask${closed === 1 ? "" : "s"}` } });
        }
        return rows;
      });
      get().markTriaged(ids, write);
      return;
    }
    get().markTriaged(ids, disposeLive(set, get, ids, disposition));
  },

  archiveItem: (id, archived, opts) => {
    // D-PM-38 decision 4 (S5) — a task with subtasks asks first, in the
    // archive dialog whose "Include N subtasks" box is ticked.
    const held = get().items.find((i) => i.id === id);
    if (archived && opts?.includeSubtasks === undefined && (held?.subtaskCount ?? 0) > 0) {
      set({
        subtaskPrompt: {
          kind: "archive",
          ids: [id],
          count: held?.subtaskCount ?? 0,
          title: held?.title,
        },
      });
      return;
    }
    get().cancelPromoteFor([id]);
    const nowIso = new Date().toISOString();
    const withSteps = archived && Boolean(opts?.includeSubtasks);
    set((s) => ({
      items: s.items.map((i) =>
        i.id === id
          ? { ...i, archivedAt: archived ? nowIso : undefined, updatedAt: nowIso }
          : i,
      ),
      // Close the pop-up if we're archiving the focused task.
      focusedItemId:
        archived && s.focusedItemId === id ? null : s.focusedItemId,
      // With its subtasks, the archive is one step Undo can take back: the
      // task and EXACTLY the ids the gateway shelved (added when it answers).
      ...(withSteps
        ? {
            undoSnapshot: {
              items: s.items,
              projects: s.projects,
              processed: s.processedThisSession,
              selectedItemId: s.selectedItemId,
              label: archiveReceipt(0),
              archivedIds: [id],
              archivedTo: true,
            },
          }
        : {}),
    }));
    if (get().backend !== "live") return;
    if (withSteps) {
      shelveWithSubtasks(set, get, [id], get().undoSnapshot);
      return;
    }
    sync(apiArchiveItem(id, archived));
  },

  loadArchive: async () => {
    if (get().backend !== "live") return;
    try {
      const archived = await fetchItems("archive");
      set((s) => {
        // Merge: replace any existing rows by id, add the rest.
        const byId = new Map(s.items.map((i) => [i.id, i]));
        for (const a of archived) byId.set(a.id, a);
        return { items: Array.from(byId.values()) };
      });
    } catch {
      /* keep current state */
    }
  },

  loadDone: async () => {
    // DONE tasks are excluded from the "all" hydrate (so a big completed
    // backlog can't swamp the board), so the Done view lazy-loads them the
    // same way Archive does.
    if (get().backend !== "live") return;
    try {
      const done = await fetchItems("done");
      set((s) => {
        const byId = new Map(s.items.map((i) => [i.id, i]));
        for (const d of done) byId.set(d.id, d);
        return { items: Array.from(byId.values()) };
      });
    } catch {
      /* keep current state */
    }
  },

  bulkArchive: (ids, archived, opts) => {
    // D-PM-38 decision 4 (S5) — a selection that holds subtasks asks ONCE,
    // in the archive dialog with the box ticked.
    const held = get()
      .items.filter((i) => ids.includes(i.id))
      .reduce((sum, i) => sum + (i.subtaskCount ?? 0), 0);
    if (archived && opts?.includeSubtasks === undefined && held > 0) {
      set({ subtaskPrompt: { kind: "archive", ids, count: held, bulk: true } });
      return;
    }
    get().cancelPromoteFor(ids);
    const nowIso = new Date().toISOString();
    const set_ = new Set(ids);
    const affected = get().items.filter(
      (i) => set_.has(i.id) && Boolean(i.archivedAt) !== archived,
    );
    if (!affected.length) return;
    flushPendingPurge(get().undoSnapshot, get().backend, removalScope(get()));
    set((s) => ({
      items: s.items.map((i) =>
        set_.has(i.id)
          ? { ...i, archivedAt: archived ? nowIso : undefined, updatedAt: nowIso }
          : i,
      ),
      focusedItemId:
        archived && s.focusedItemId && set_.has(s.focusedItemId)
          ? null
          : s.focusedItemId,
      undoSnapshot: {
        items: s.items,
        projects: s.projects,
        processed: s.processedThisSession,
        selectedItemId: s.selectedItemId,
        label: `${archived ? "Archived" : "Restored"} ${affected.length} item${affected.length === 1 ? "" : "s"}`,
        // Archive is a local overlay (not a disposition change and not a
        // delete), so undo restores the snapshot locally + flips the flag back
        // upstream via bulk-archive.
        archivedIds: affected.map((i) => i.id),
        archivedTo: archived,
      },
    }));
    if (get().backend !== "live") return;
    if (archived && opts?.includeSubtasks) {
      shelveWithSubtasks(set, get, ids, get().undoSnapshot);
      return;
    }
    sync(apiBulkArchive(ids, archived));
  },

  loadLocalHierarchy: async () => {
    if (get().backend !== "live") return;
    // The tree IS my Areas (S6b). One read fills both, so a panel that
    // still asks for the tree does not fetch `/my/areas` twice.
    return get().loadAreas();
  },

  // ── Areas (S6b) ───────────────────────────────────────────────────────────
  //
  // Each write moves the sidebar first and asks the server second, the way
  // every other write in this store does. What makes a refusal safe is the
  // pair after it: `loadAreas` reads the truth back, and `reportSyncFailure`
  // hands the reason to the toast seam. Without the second half a refused
  // rename would snap back with no word why — the failure S6a's repair
  // round closed for tasks, and would otherwise reopen for Areas.

  loadAreas: async () => {
    if (get().backend !== "live") return;
    try {
      const areas = await fetchAreas();
      set({
        areas,
        // The retiring tree's shape, for any reader that still speaks it.
        localHierarchy: {
          spaces: [],
          folders: [],
          projects: areas.map((a) => ({
            id: a.id,
            outcome: a.name,
            hasNextAction: a.openTasks > 0,
            status: a.archived ? "DONE" : "ACTIVE",
          })),
        },
      });
    } catch {
      /* keep current */
    }
  },

  createArea: async (name) => {
    const clean = name.trim();
    if (!clean || get().backend !== "live") return undefined;
    // A temporary row, so the sidebar answers the keystroke. Replaced by the
    // server's row (with its real id) the moment it lands.
    const tempId = `tmp-area-${Date.now()}`;
    set((s) => ({
      areas: [...s.areas, { id: tempId, name: clean, archived: false, openTasks: 0 }]
        .sort((a, b) => a.name.localeCompare(b.name)),
    }));
    try {
      const created = await apiCreateArea(clean);
      set((s) => ({
        areas: s.areas.map((a) => (a.id === tempId ? created : a)),
      }));
      return created;
    } catch (err) {
      await get().loadAreas();
      // A 409 ("You already have an area called X") is the common refusal,
      // and the server's sentence is the one to show.
      get().reportSyncFailure(
        err instanceof Error && err.message
          ? err.message
          : `Couldn't create the area "${clean}".`,
      );
      return undefined;
    }
  },

  renameArea: async (id, name) => {
    const clean = name.trim();
    if (!clean || get().backend !== "live") return;
    const before = get().areas.find((a) => a.id === id)?.name;
    if (before === clean) return;
    set((s) => ({
      areas: s.areas.map((a) => (a.id === id ? { ...a, name: clean } : a)),
    }));
    try {
      const after = await apiRenameArea(id, clean);
      set((s) => ({
        // The server's row carries no count; keep the one the list had.
        areas: s.areas.map((a) => (a.id === id ? { ...after, openTasks: a.openTasks } : a)),
      }));
    } catch (err) {
      await get().loadAreas();
      get().reportSyncFailure(
        err instanceof Error && err.message
          ? err.message
          : `Couldn't rename "${before ?? "the area"}".`,
      );
    }
  },

  deleteArea: async (id) => {
    if (get().backend !== "live") return undefined;
    const gone = get().areas.find((a) => a.id === id);
    set((s) => ({
      areas: s.areas.filter((a) => a.id !== id),
      // A scope on a row that is gone would show an empty list with no way
      // to see why. Drop it with the row.
      selectedAreaId: s.selectedAreaId === id ? null : s.selectedAreaId,
    }));
    try {
      const removal = await apiDeleteArea(id);
      // An archive keeps the tasks, and they keep their `projectId` — the
      // rows stay in the lists, only the Area row leaves the sidebar. Nothing
      // to re-read on either outcome.
      return removal;
    } catch (err) {
      await get().loadAreas();
      get().reportSyncFailure(
        err instanceof Error && err.message
          ? err.message
          : `Couldn't remove "${gone?.name ?? "the area"}".`,
      );
      return undefined;
    }
  },

  selectArea: (id) =>
    set((s) => ({
      // Same row again clears the scope; a second row swaps it.
      selectedAreaId: s.selectedAreaId === id ? null : id,
      selectedItemId: null,
    })),

  // ── Continuity with Projects (S6e) ────────────────────────────────────────

  loadFromProjects: async () => {
    if (get().backend !== "live") return;
    try {
      const rows = await fetchUntriaged();
      set({ fromProjectIds: new Set(rows.map((r) => r.id)) });
    } catch {
      /* keep current */
    }
  },

  markTriaged: (ids, write) => {
    // A refused write leaves the item undecided, so it rejoins the walk.
    void write.catch(() =>
      set((s) => {
        const clarifiedThisSession = new Set(s.clarifiedThisSession);
        for (const id of ids) clarifiedThisSession.delete(id);
        return { clarifiedThisSession };
      }),
    );
    const current = get().fromProjectIds;
    const dropped = ids.filter((id) => current.has(id));
    if (dropped.length === 0) return;
    const next = new Set(current);
    for (const id of dropped) next.delete(id);
    set({ fromProjectIds: next });
    const restore = () =>
      set((s) => ({ fromProjectIds: new Set([...s.fromProjectIds, ...dropped]) }));
    // The server's answer, AFTER the write lands — never before it.
    void write.then(
      () => get().loadFromProjects(),
      () => {
        restore();
        return get().loadFromProjects();
      },
    );
  },

  loadLedProjects: async () => {
    if (get().backend !== "live") return;
    try {
      set({ ledProjects: await fetchLedProjects() });
    } catch {
      /* keep current */
    }
  },

  selectLedProject: (id) => {
    get().selectView("projects");
    set({ selectedLedProjectId: id });
  },

  reloadItems: async () => {
    // A quiet re-read of the list, for a write made by another process or
    // tab. Unlike `hydrate` it never falls back to the demo mocks, so a
    // failed read on a wake leaves the real rows in place.
    if (get().backend !== "live") return;
    try {
      set({ items: await readItems(get) });
    } catch {
      /* keep current */
    }
  },

  refreshItem: async (id) => {
    if (get().backend !== "live") return;
    try {
      const fresh = await lensGetItem(id);
      set((s) => ({ items: s.items.map((i) => (i.id === id ? fresh : i)) }));
    } catch {
      /* keep current */
    }
  },

  setStatus: async (id, statusId, opts) => {
    const item = get().items.find((i) => i.id === id);
    if (!item || item.statusId === statusId) return;
    const live = get().backend === "live";
    let lanes = opts?.lanes;
    if (!lanes) {
      try {
        lanes = live ? await fetchMyTaskLanes(id) : DEMO_LANES;
      } catch (err) {
        get().reportSyncFailure(err instanceof Error ? err.message : String(err));
        return;
      }
    }
    const lane = lanes.find((l) => l.id === statusId);
    if (!lane) {
      get().reportSyncFailure("That status is not in this task's project any more.");
      return;
    }
    // The demo backend keys a status by its stage, and a demo task has no
    // status id. Compare the stage there instead.
    if (!live && nextCategoryOf(item) === lane.category) return;
    // D-PM-38 decision 2 (S5) — a Done status on a parent with open
    // subtasks asks first. Asked here for a LATER Done status; the first one
    // is Mark done, and `quickDispose` asks for it.
    const firstDone = lane.id === landingLane(lanes, "done")?.id;
    if (
      !firstDone &&
      lane.category === "done" &&
      opts?.includeSubtasks === undefined &&
      item.disposition !== "DONE" &&
      openStepsOf(item) > 0
    ) {
      set({
        subtaskPrompt: {
          kind: "complete",
          ids: [id],
          count: openStepsOf(item),
          title: item.title,
          statusId,
          lanes,
        },
      });
      return;
    }
    // The FIRST Done status is Mark done (D79 rule 2): it goes through
    // `/complete`, so my list says DONE and a mail thread closes too, and
    // its receipt names the status only when there was a choice.
    if (firstDone && item.disposition !== "DONE") {
      if (opts?.includeSubtasks === undefined) get().quickDispose(id, "DONE");
      else get().quickDispose(id, "DONE", { includeSubtasks: opts.includeSubtasks });
      return;
    }
    get().cancelPromoteFor([id]);
    flushPendingPurge(get().undoSnapshot, get().backend, removalScope(get()));
    const closes = closesTask(lane.category);
    // D79 — Undo needs the status the SERVER had, not the local row, which
    // is as old as the last hydrate. Read it, then write.
    const priorRead = live ? lensGetItem(id).catch(() => null) : null;
    // D-PM-38 (S5) — "Complete all" through a later Done status: the PATCH
    // door takes the flag, and answers each child's Undo record.
    const cascade =
      priorRead && opts?.includeSubtasks && lane.category === "done"
        ? priorRead.then(() => apiSetStatusCascade(id, lane.id))
        : null;
    const write = cascade
      ? cascade.then(() => undefined)
      : priorRead
        ? priorRead.then(() => lensSetStatusId(id, lane.id))
        : null;
    const plan =
      priorRead && write
        ? Promise.all([priorRead, write]).then(([before]) => statusRevertPlan(before, lane.id))
        : null;
    set((s) => ({
      items: s.items.map((i) =>
        i.id === id
          ? {
              ...i,
              statusId: live ? lane.id : i.statusId,
              workflowStage: lane.name,
              statusCategory: lane.category,
              statusColor: lane.color || undefined,
              // The lane decides completion (D77): a closing lane reads
              // DONE, and leaving one reads NEXT again.
              disposition: closes
                ? i.disposition === "TRASH"
                  ? i.disposition
                  : "DONE"
                : i.disposition === "DONE"
                  ? "NEXT"
                  : i.disposition,
            }
          : i,
      ),
      undoSnapshot: {
        items: s.items,
        projects: s.projects,
        processed: s.processedThisSession,
        selectedItemId: s.selectedItemId,
        label: moveReceipt(lane, receiptPlace(item, s)),
        statusRevert: plan ? { id, plan } : undefined,
        cascadeRevert: cascade ? cascade.catch(() => []) : undefined,
      },
    }));
    if (!write) return;
    const snap = get().undoSnapshot;
    try {
      await write;
    } catch (err) {
      await refetchAfterFailure(set);
      // Only this write's snapshot: a newer change keeps its own Undo.
      if (get().undoSnapshot === snap) set({ undoSnapshot: null });
      get().reportSyncFailure(err instanceof Error ? err.message : String(err));
      return;
    }
    await get().refreshItem(id);
    if (cascade) {
      const changes = await cascade.catch(() => [] as CascadeChange[]);
      const mine = new Set(get().items.map((i) => i.id));
      await Promise.all(
        changes.filter((c) => mine.has(c.task_id)).map((c) => get().refreshItem(c.task_id)),
      );
    }
  },

  setStage: async (id, stage, opts) => {
    // A newer gesture on the same task replaces an open question. Left open,
    // a late Enter on it would overwrite the status this gesture writes.
    if (get().stagePrompt?.taskId === id) set({ stagePrompt: null });
    const item = get().items.find((i) => i.id === id);
    if (!item) return "none";
    // Already there: compare the LANE's category, not the group. A task in a
    // `backlog` lane sits under To do (§4.9 point 5), and moving it to To do
    // still has a status to change.
    const done = item.disposition === "DONE";
    if (stage === "done" ? done : !done && item.statusCategory === stage) return "none";
    const live = get().backend === "live";
    let lanes: readonly LensLane[];
    try {
      lanes = live ? await fetchMyTaskLanes(id) : DEMO_LANES;
    } catch (err) {
      get().reportSyncFailure(err instanceof Error ? err.message : String(err));
      return "none";
    }
    const here = stageLanes(lanes, stage);
    if (here.length === 0) {
      get().reportSyncFailure(noLaneMessage(stage, item.projectName));
      return "none";
    }
    if (here.length > 1 && !opts?.noAsk) {
      set({
        stagePrompt: {
          taskId: id,
          stage,
          lanes,
          projectName: item.projectName,
          anchor: opts?.anchor,
          onLanded: opts?.onLanded,
        },
      });
      return "asked";
    }
    opts?.onLanded?.();
    await get().setStatus(id, here[0].id, { lanes });
    return "written";
  },

  confirmStagePrompt: (statusId) => {
    const prompt = get().stagePrompt;
    if (!prompt) return;
    set({ stagePrompt: null });
    prompt.onLanded?.();
    void get().setStatus(prompt.taskId, statusId, { lanes: prompt.lanes });
  },

  cancelStagePrompt: () => set({ stagePrompt: null }),

  loadPeople: async (opts) => {
    if (get().backend !== "live") return;
    try {
      set({ orgPeople: await fetchOrgPeople(opts) });
    } catch {
      /* keep current */
    }
  },

  savePerson: async (id, body) => {
    const saved = await updatePerson(id, body);
    set((s) => {
      const exists = s.orgPeople.some((p) => p.id === saved.id);
      return {
        orgPeople: exists
          ? s.orgPeople.map((p) => (p.id === saved.id ? saved : p))
          : [...s.orgPeople, saved],
      };
    });
    return saved;
  },

  uploadPersonResume: async (id, file) => {
    const res = await uploadResume(id, file);
    // Reflect the merged skills/profile in the roster immediately.
    set((s) => ({
      orgPeople: s.orgPeople.map((p) => (p.id === id ? res.person : p)),
    }));
    return { addedSkills: res.addedSkills };
  },

  createLocalProject: async (req) => {
    if (!req.outcome.trim() || get().backend !== "live") return;
    await apiCreateLocalProject({ ...req, outcome: req.outcome.trim() });
    // A new project shows in BOTH the tree and the flat projects list.
    await Promise.all([
      get().loadLocalHierarchy(),
      fetchProjects().then((projects) => set({ projects })).catch(() => {}),
    ]);
  },

  requestDelete: (ids) => {
    const items = get().items;
    const targets = ids
      .map((id) => items.find((i) => i.id === id))
      .filter((t): t is MyTask => !!t);
    if (!targets.length) return;
    // Confirm before deleting anything with real consequences: a ClickUp-synced
    // task (its upstream counterpart gets deleted too) or an already-clarified
    // task (it's real work, not a stray capture). Fresh inbox captures skip the
    // dialog — undo is enough for fast triage.
    const needsConfirm = targets.some(
      (t) => t.source !== "LOCAL" || t.disposition !== "INBOX",
    );
    if (needsConfirm) {
      set({ pendingDeleteIds: targets.map((t) => t.id) });
      return;
    }
    if (targets.length === 1) get().deleteItem(targets[0].id);
    else get().deleteItems(targets.map((t) => t.id));
  },

  confirmPendingDelete: () => {
    const ids = get().pendingDeleteIds;
    set({ pendingDeleteIds: null });
    if (!ids?.length) return;
    if (ids.length === 1) get().deleteItem(ids[0]);
    else get().deleteItems(ids);
  },

  cancelPendingDelete: () => set({ pendingDeleteIds: null }),

  deleteItem: (id) => get().deleteItems([id]),

  mergeIntoExisting: async (id, targetId) => {
    // The capture is absorbed into an existing synced task — drop it locally
    // right away; swap the enriched target row in when the server confirms.
    const removed = get().items.find((i) => i.id === id);
    set((s) => ({
      items: s.items.filter((i) => i.id !== id),
      selectedItemId: s.selectedItemId === id ? null : s.selectedItemId,
      undoSnapshot: removed
        ? {
            items: s.items,
            projects: s.projects,
            processed: s.processedThisSession,
            selectedItemId: s.selectedItemId,
            label: "Merged into existing task",
            deletedItems: [removed],
          }
        : s.undoSnapshot,
    }));
    if (get().backend !== "live") return;
    const target = await apiMergeInto(id, targetId);
    set((s) => ({
      items: s.items.map((i) => (i.id === target.id ? target : i)),
    }));
  },

  renameExistingFromCapture: async (captureId, existingId, newTitle) => {
    // The inbox capture is a duplicate whose title is clearer than the task
    // that already exists — rename the existing task to it (back-syncs to the
    // tool for a SYNCED target) and drop the now-absorbed capture.
    const title = newTitle.trim();
    if (!title) return;
    const capture = get().items.find((i) => i.id === captureId);
    set((s) => ({
      items: s.items
        .filter((i) => i.id !== captureId)
        .map((i) =>
          i.id === existingId
            ? { ...i, title, updatedAt: new Date().toISOString() }
            : i,
        ),
      selectedItemId: s.selectedItemId === captureId ? null : s.selectedItemId,
      undoSnapshot: capture
        ? {
            items: s.items,
            projects: s.projects,
            processed: s.processedThisSession,
            selectedItemId: s.selectedItemId,
            label: "Renamed existing task",
            deletedItems: [capture],
          }
        : s.undoSnapshot,
    }));
    if (get().backend !== "live") return;
    // Rename the existing task first (this is the write the user asked for);
    // patch back-syncs the new name upstream when the target is SYNCED.
    const updated = await apiPatchItem(existingId, { title });
    set((s) => ({
      items: s.items.map((i) => (i.id === updated.id ? updated : i)),
    }));
    // Then drop the absorbed capture.
    sync(apiDeleteItem(captureId));
  },

  fileUnderParent: async (id, parentId) => {
    // D-PM-38 (Subtasks S4, B8) — the task STAYS on my lists as a subtask. It
    // is still mine, and the gateway still serves it, so dropping it here
    // only lasted until the next reload, when it came back flat and unmarked.
    // It now carries its parent at once, and the list draws it under the
    // parent or with the "↳ Parent" crumb (`lib/subtaskRows`), before the
    // reload and after it alike.
    //
    // Undo moves it back on the server (`refiled`): to the parent it had
    // before, or to the top level. (The pre-S4 undo re-created a "deleted"
    // row, so it made a copy of the task.)
    const parent = get().items.find((i) => i.id === parentId);
    const moving = get().items.find((i) => i.id === id);
    const before = get().items;
    flushPendingPurge(get().undoSnapshot, get().backend, removalScope(get()));
    set((s) => ({
      items: s.items.map((i) =>
        i.id === id
          ? {
              ...i,
              parentItemId: parentId,
              parent: parent ? parentFactOf(parent) : { id: parentId },
            }
          : i.id === parentId
            ? { ...i, subtaskCount: (i.subtaskCount ?? 0) + 1 }
            : i,
      ),
      undoSnapshot: {
        items: s.items,
        projects: s.projects,
        processed: s.processedThisSession,
        selectedItemId: s.selectedItemId,
        label: "Filed as a subtask",
        refiled: { id, parentId: moving?.parentItemId ?? null },
      },
    }));
    if (get().backend !== "live") return;
    // The server answers with the parent (its count). The child is read
    // again too, so it carries the gateway's own parent fact and project.
    let fresh: MyTask;
    try {
      fresh = await apiFileUnder(id, parentId);
    } catch (err) {
      // The move was refused (a cycle, a parent I cannot see): put both rows
      // back as they were, drop the undo, and say why.
      set((s) => {
        const was = new Map(before.map((i) => [i.id, i]));
        return {
          items: s.items.map((i) =>
            (i.id === id || i.id === parentId) && was.has(i.id) ? was.get(i.id)! : i,
          ),
          undoSnapshot: s.undoSnapshot?.refiled?.id === id ? null : s.undoSnapshot,
        };
      });
      get().reportSyncFailure(err instanceof Error ? err.message : String(err));
      return;
    }
    set((s) => ({
      items: s.items.map((i) => (i.id === fresh.id ? fresh : i)),
    }));
    await get().refreshItem(id);
  },

  deleteItems: (ids) => {
    get().cancelPromoteFor(ids);
    const remove = new Set(ids);
    const targets = get().items.filter((i) => remove.has(i.id));
    if (!targets.length) return;
    // S6g, P0 — the rule in `removal.ts`. A task in my tree is soft-deleted
    // and purged when the Undo window closes. A board task is REMOVED FROM MY
    // LISTS: TRASH on my overlay, and never a purge.
    const scope = removalScope(get());
    const mine = targets.filter((t) => canPurge(t, scope)).map((t) => t.id);
    const board = targets.filter((t) => !canPurge(t, scope)).map((t) => t.id);
    flushPendingPurge(get().undoSnapshot, get().backend, scope);
    const label = removalReceipt(placeOf(targets, scope), targets.length);
    // A board task that leaves the Inbox is processed, as in `bulkDispose`.
    const decided = targets.filter((t) => t.disposition === "INBOX" && !canPurge(t, scope)).length;
    set((s) => ({
      items: s.items.filter((i) => !remove.has(i.id)),
      processedThisSession: s.processedThisSession + decided,
      selectedItemId:
        s.selectedItemId && remove.has(s.selectedItemId)
          ? null
          : s.selectedItemId,
      focusedItemId:
        s.focusedItemId && remove.has(s.focusedItemId)
          ? null
          : s.focusedItemId,
      undoSnapshot: {
        items: s.items,
        projects: s.projects,
        processed: s.processedThisSession,
        selectedItemId: s.selectedItemId,
        label,
        // Soft delete → lossless undo (restore) or a purge on dismiss.
        ...(mine.length ? { softDeletedIds: mine } : {}),
        ...(board.length ? { removedIds: board } : {}),
      },
    }));
    if (get().backend === "live") {
      if (mine.length) trashLive(set, get, mine, get().undoSnapshot);
      // The overlay write, the one-tap dispose's own path (`tasks/bulk`,
      // action `personal`). It touches my overlay and nothing the team sees.
      if (board.length) get().markTriaged(board, disposeLive(set, get, board, "TRASH"));
    }
  },

  deferItem: (id, dateIso) => {
    set((s) => ({
      items: s.items.map((i) =>
        i.id === id
          ? { ...i, deferUntil: dateIso, updatedAt: new Date().toISOString() }
          : i,
      ),
    }));
    if (get().backend === "live") sync(apiPatchItem(id, { defer_until: dateIso }));
  },

  undeferItem: (id) => {
    set((s) => ({
      items: s.items.map((i) =>
        i.id === id
          ? { ...i, deferUntil: undefined, updatedAt: new Date().toISOString() }
          : i,
      ),
    }));
    if (get().backend === "live") sync(apiPatchItem(id, { defer_until: "" }));
  },

  updateItem: (id, patch) => {
    set((s) => ({
      items: s.items.map((i) => {
        if (i.id !== id) return i;
        const title = patch.title !== undefined ? patch.title.trim() : i.title;
        if (!title) return i; // never allow an empty title
        return {
          ...i,
          title,
          notes: patch.notes !== undefined ? patch.notes : i.notes,
          nextAction:
            patch.nextAction !== undefined ? patch.nextAction : i.nextAction,
          context: patch.context !== undefined ? patch.context : i.context,
          energy: patch.energy !== undefined ? patch.energy : i.energy,
          timeEstimateMins:
            patch.timeEstimateMins !== undefined
              ? patch.timeEstimateMins || undefined
              : i.timeEstimateMins,
          dueAt: patch.dueAt !== undefined ? patch.dueAt || undefined : i.dueAt,
          expectedBy:
            patch.expectedBy !== undefined
              ? patch.expectedBy || undefined
              : i.expectedBy,
          scheduledStart:
            patch.scheduledStart !== undefined
              ? patch.scheduledStart || undefined
              : i.scheduledStart,
          scheduledEnd:
            patch.scheduledEnd !== undefined
              ? patch.scheduledEnd || undefined
              : i.scheduledEnd,
          flexible: patch.flexible !== undefined ? patch.flexible : i.flexible,
          actualStart:
            patch.actualStart !== undefined
              ? patch.actualStart || undefined
              : i.actualStart,
          actualEnd:
            patch.actualEnd !== undefined
              ? patch.actualEnd || undefined
              : i.actualEnd,
          providerStatus:
            patch.providerStatus !== undefined
              ? patch.providerStatus
              : i.providerStatus,
          workflowStage:
            patch.workflowStage !== undefined
              ? patch.workflowStage
              : i.workflowStage,
          sortKey:
            patch.sortKey !== undefined ? patch.sortKey : i.sortKey,
          disposition: i.disposition,
          // The full owner set takes precedence and keeps the primary in step;
          // else the single-assignee patch; else unchanged.
          assignees:
            patch.assignees !== undefined
              ? patch.assignees ?? []
              : patch.assignee !== undefined
                ? patch.assignee
                  ? [patch.assignee]
                  : []
                : i.assignees,
          assignee:
            patch.assignees !== undefined
              ? patch.assignees?.[0] ?? undefined
              : patch.assignee !== undefined
                ? patch.assignee ?? undefined
                : i.assignee,
          isMine: patch.isMine !== undefined ? patch.isMine : i.isMine,
          important:
            patch.important !== undefined ? patch.important : i.important,
          leveraged:
            patch.leveraged !== undefined ? patch.leveraged : i.leveraged,
          deepWork:
            patch.deepWork !== undefined ? patch.deepWork : i.deepWork,
          keptMine:
            patch.keptMine !== undefined ? patch.keptMine : i.keptMine,
          updatedAt: new Date().toISOString(),
        };
      }),
    }));
    if (get().backend === "live") {
      const body: Parameters<typeof apiPatchItem>[1] = {};
      if (patch.title !== undefined && patch.title.trim())
        body.title = patch.title.trim();
      if (patch.notes !== undefined) body.notes = patch.notes;
      if (patch.nextAction !== undefined) body.next_action = patch.nextAction;
      if (patch.context !== undefined) body.context = patch.context;
      if (patch.energy !== undefined) body.energy = patch.energy;
      if (patch.timeEstimateMins !== undefined)
        // D77: the task's ONE estimate. 0 was this app's "clear", and on a
        // shared column a clear is null — never "zero minutes of work".
        body.time_estimate_mins = patch.timeEstimateMins || null;
      if (patch.dueAt !== undefined) body.due_at = patch.dueAt;
      if (patch.expectedBy !== undefined) body.expected_by = patch.expectedBy;
      if (patch.scheduledStart !== undefined)
        body.scheduled_start = patch.scheduledStart;
      if (patch.scheduledEnd !== undefined)
        body.scheduled_end = patch.scheduledEnd;
      if (patch.flexible !== undefined) body.flexible = patch.flexible;
      if (patch.actualStart !== undefined)
        body.actual_start = patch.actualStart;
      if (patch.actualEnd !== undefined) body.actual_end = patch.actualEnd;
      if (patch.providerStatus !== undefined)
        body.provider_status = patch.providerStatus;
      if (patch.workflowStage !== undefined)
        body.workflow_stage = patch.workflowStage;
      if (patch.sortKey !== undefined) body.sort_key = patch.sortKey;
      if (patch.assignees !== undefined) {
        // The full set (may be []) — the backend keeps `assignee` in step.
        body.assignees = (patch.assignees ?? []).map((p) => ({
          name: p.name,
          email: p.email,
          provider_user_id: p.providerUserId,
        }));
      } else if (patch.assignee !== undefined) {
        if (patch.assignee === null) body.clear_assignee = true;
        else
          body.assignee = {
            name: patch.assignee.name,
            email: patch.assignee.email,
            provider_user_id: patch.assignee.providerUserId,
          };
      }
      if (patch.isMine !== undefined) body.is_mine = patch.isMine;
      if (patch.important !== undefined) body.important = patch.important;
      if (patch.leveraged !== undefined) body.leveraged = patch.leveraged;
      if (patch.deepWork !== undefined) body.deep_work = patch.deepWork;
      if (patch.keptMine !== undefined) body.kept_mine = patch.keptMine;
      if (Object.keys(body).length) {
        // Swap in the server row (authoritative — e.g. a ClickUp back-sync may
        // normalize the stage) so the optimistic edit reconciles.
        sync(
          apiPatchItem(id, body).then((server) =>
            set((s) => ({
              items: s.items.map((i) => (i.id === id ? server : i)),
            })),
          ),
        );
      }
    }
  },

  applySchedule: (label, changes) => {
    if (!changes.length) return;
    flushPendingPurge(get().undoSnapshot, get().backend, removalScope(get()));
    // Snapshot BEFORE applying, so undo restores the pre-change grid exactly;
    // the per-item writes then ride the normal updateItem path (optimistic +
    // server sync + authoritative-row swap).
    const live = get().backend === "live";
    const snap: UndoSnapshot = {
      items: get().items,
      projects: get().projects,
      processed: get().processedThisSession,
      selectedItemId: get().selectedItemId,
      label,
      scheduleRevertIds: changes.map((c) => c.id),
      // The Undo toast waits for the server (UXD-1).
      pending: live,
    };
    set({ undoSnapshot: snap });
    const writes = collectSyncs(() => {
      for (const c of changes) get().updateItem(c.id, c.patch);
    });
    if (!live) return;
    void Promise.allSettled(writes).then(async (results) => {
      const failed = results.some((r) => r.status === "rejected");
      const current = get().undoSnapshot === snap;
      if (!failed) {
        // Confirmed: now the toast may offer Undo.
        if (current) set({ undoSnapshot: { ...snap, pending: false } });
        return;
      }
      // Refused: no Undo for an act that did not happen. The rows of this
      // act are read back, so each block returns to the slot that the server
      // holds. Other rows keep their state: a newer change may be in flight.
      if (current) set({ undoSnapshot: null });
      const ids = new Set(changes.map((c) => c.id));
      try {
        const truth = new Map(
          (await fetchItems("all")).filter((i) => ids.has(i.id)).map((i) => [i.id, i]),
        );
        set((s) => ({ items: s.items.map((i) => truth.get(i.id) ?? i) }));
      } catch {
        /* the next hydrate reconciles */
      }
      get().reportSyncFailure(
        `${label}: this did not save, and the calendar shows what the server holds.`,
        () => get().applySchedule(label, changes),
      );
    });
  },

  reorderItem: (id, groupItems, toIndex, refile) => {
    const moving = get().items.find((i) => i.id === id);
    if (!moving) return;
    // `toIndex` is the gap index within `groupItems` (which may still include
    // the moved card, e.g. an intra-group drag). Translating that into an index
    // in the neighbour set is `@/lib/boardDrop.dropIndexFor` — shared with
    // /projects' board since WS-27ad, because the off-by-one it handles is
    // invisible in review and only bites on a downward intra-group drag.
    const others = groupItems.filter((i) => i.id !== id);
    const newKey = rankForDrop(others, dropIndexFor(groupItems, id, toIndex));
    // One patch carries the rank and any stage re-file, so a cross-column drag
    // that also repositions is a single write (and one optimistic update).
    const patch: ItemMetaPatch = { sortKey: newKey };
    if (refile?.workflowStage !== undefined)
      patch.workflowStage = refile.workflowStage;
    if (refile?.providerStatus !== undefined)
      patch.providerStatus = refile.providerStatus;
    get().updateItem(id, patch);
  },

  loadSubtasks: async (id) => {
    if (get().backend !== "live") return [];
    try {
      return await apiListSubtasks(id);
    } catch {
      return [];
    }
  },

  addSubtasks: async (id, titles) => {
    const clean = titles.map((t) => t.trim()).filter(Boolean);
    if (!clean.length) return [];
    if (get().backend !== "live") return [];
    const children = await apiAddSubtasks(id, clean);
    // Reflect the new count on the parent card without a full re-hydrate.
    set((s) => ({
      items: s.items.map((i) =>
        i.id === id ? { ...i, subtaskCount: children.length } : i,
      ),
    }));
    // D-PM-38 (Subtasks S4) — a new step is mine, so it is a row on my lists,
    // drawn under its parent. Read each new one through my own door, so it
    // carries my overlay (the checklist rows are project-shaped).
    const known = new Set(get().items.map((i) => i.id));
    const added = await Promise.all(
      children
        .filter((c) => !known.has(c.id))
        .map((c) => lensGetItem(c.id).catch(() => null)),
    );
    const mine = added.filter((c): c is MyTask => c !== null);
    if (mine.length) {
      set((s) => {
        const have = new Set(s.items.map((i) => i.id));
        return { items: [...s.items, ...mine.filter((c) => !have.has(c.id))] };
      });
    }
    return children;
  },

  renameItem: (id, title) => {
    const t = title.trim();
    if (!t) return;
    set((s) => ({
      items: s.items.map((i) =>
        i.id === id ? { ...i, title: t, updatedAt: new Date().toISOString() } : i,
      ),
    }));
    if (get().backend === "live") sync(apiPatchItem(id, { title: t }));
  },

  undoLastChange: () => {
    const snap = get().undoSnapshot;
    if (!snap) return;
    // The change wrote the shared task too. Restoring my overlay alone would
    // show a state the board does not have, so there is no undo here.
    if (snap.sharedChangeTaskId) return;
    snap.undone = true;
    const { items, projects, processed, selectedItemId, changedIds,
      deletedItems, softDeletedIds, removedIds, archivedIds, archivedTo,
      scheduleRevertIds, untriagedIds, statusRevert, refiled } = snap;
    set((s) => {
      // An undone decision is undecided again: it rejoins the walk.
      const clarifiedThisSession = new Set(s.clarifiedThisSession);
      for (const id of changedIds ?? []) clarifiedThisSession.delete(id);
      return {
        items,
        projects,
        processedThisSession: processed,
        selectedItemId,
        undoSnapshot: null,
        clarifiedThisSession,
        // The board row is untriaged again: back into "From Projects".
        fromProjectIds: untriagedIds?.length
          ? new Set([...s.fromProjectIds, ...untriagedIds])
          : s.fromProjectIds,
      };
    });
    if (get().backend !== "live") return;
    // D79 — the exact prior STATUS goes back first, and every overlay write
    // below waits for it. Written the other way round, a NEXT on a closed
    // task reopened it into the first To do status (`reopen_if_closed`),
    // and the status write then had to undo that move.
    //
    // When the status is NOT put back (someone moved it since, or the write
    // failed), my list is left alone for that task too. An open disposition
    // would reopen whatever closed status the task is in now.
    //
    // When the status put back CLOSES the task, my list gets back only a
    // disposition that neither reopens it nor completes it again. The local
    // row can say NEXT for a task a teammate closed, and writing that NEXT
    // back would undo the undo.
    const before = new Map(items.map((i) => [i.id, i]));
    const blocked = new Set<string>();
    const closedAgain = new Set<string>();
    const statusFirst: Promise<unknown> = revertStatus(get, statusRevert).then((result) => {
      if (!statusRevert) return;
      if (result === "blocked") blocked.add(statusRevert.id);
      if (result === "closed") closedAgain.add(statusRevert.id);
    });
    const after = (write: () => Promise<unknown>) => {
      const writes = statusFirst.then(() => snap.sent).then(write);
      if (statusRevert) holdRow(statusRevert.id, writes);
      sync(writes);
    };
    // D-PM-38 (S5) — the subtasks a complete closed with the parent go back
    // too, each to its EXACT prior status, after the parent's own status and
    // only while each still holds the status the cascade set (If-Match).
    const cascadeRevert = snap.cascadeRevert;
    if (cascadeRevert) {
      after(() =>
        cascadeRevert
          .then((changes) =>
            revertCascade(changes, {
              // ⚠️ The PROJECT door (`load_visible_task`), not `lensGetItem`.
              // The cascade closes subtasks that are not mine (unassigned, or
              // a colleague's), and `/my/tasks/{id}` answers 404 for those.
              read: async (taskId) => {
                const now = await projectsApi.task(taskId);
                return { status_id: now.status_id, updated_at: now.updated_at ?? null };
              },
              write: (taskId, prior, ifMatch) =>
                lensSetStatusId(taskId, prior, ifMatch ? { ifMatch } : undefined),
            }).then((outcome) => {
              const note = revertSummary(outcome);
              if (note) get().reportSyncFailure(note);
              const mine = new Set(get().items.map((i) => i.id));
              return Promise.all(
                changes
                  .filter((c) => mine.has(c.task_id))
                  .map((c) => get().refreshItem(c.task_id)),
              );
            }),
          ),
      );
    }
    if (removedIds?.length) {
      // S6g — a board task removed from my lists comes back as my overlay
      // said before. An unstated disposition (an untriaged row) is CLEARED,
      // not written, so the undo states no triage the member never made.
      const prev = new Map(items.map((i) => [i.id, i]));
      sync(
        Promise.all(
          removedIds.map((id) => {
            const p = prev.get(id);
            if (!p) return Promise.resolve();
            return apiPatchItem(id, {
              disposition: p.isTriaged === false ? null : p.disposition,
            }).catch(() => {});
          }),
        ).then(() => get().loadFromProjects()),
      );
    }
    if (softDeletedIds?.length) {
      // Lossless undo of a soft delete: the rows are only tombstoned, so just
      // clear the tombstone. Local state is already restored from the snapshot;
      // nothing was touched upstream (the ClickUp delete only happens on purge).
      // The overlay gets back what it said before the trash, from the
      // snapshot, so a reload agrees with the screen. An untriaged row is
      // cleared (null), never given a triage the member did not make.
      const before = new Map(items.map((i) => [i.id, i]));
      // Here, and not in `restoreLive`: its Retry can come after a new delete.
      for (const id of softDeletedIds) {
        const act = _trash.get(id);
        if (act) act.undone = true;
      }
      restoreLive(get, softDeletedIds, (id) => {
        const p = before.get(id);
        return p ? (p.isTriaged === false ? null : p.disposition) : undefined;
      });
    } else if (deletedItems?.length) {
      // Undo a HARD delete: the row is gone server-side, so re-create it (a
      // new id) and swap the restored local placeholder to the server row so
      // future edits target a real row. Local state is already restored.
      sync(
        Promise.all(
          deletedItems.map(async (d) => {
            try {
              const created = await apiCapture(d.title, d.notes ?? undefined);
              set((s) => ({
                items: s.items.map((i) => (i.id === d.id ? created : i)),
                selectedItemId:
                  s.selectedItemId === d.id ? created.id : s.selectedItemId,
              }));
            } catch {
              /* leave the local restore; a reload reconciles */
            }
          }),
        ),
      );
    } else if (archivedIds?.length) {
      // Flip the archive back the other way upstream (local state is already
      // restored from the snapshot).
      sync(apiBulkArchive(archivedIds, !archivedTo).catch(() => {}));
    } else if (scheduleRevertIds?.length) {
      // Revert the server rows' SCHEDULING to the snapshot values ("" clears a
      // block that the undone change had created). Local state is already
      // restored from the snapshot.
      const prev = new Map(items.map((i) => [i.id, i]));
      sync(
        Promise.all(
          scheduleRevertIds.map((id) => {
            const p = prev.get(id);
            return p
              ? apiPatchItem(id, {
                  scheduled_start: p.scheduledStart ?? "",
                  scheduled_end: p.scheduledEnd ?? "",
                  flexible: p.flexible ?? true,
                }).catch(() => {})
              : Promise.resolve();
          }),
        ),
      );
    } else if (untriagedIds?.length) {
      // CLEAR the stated disposition. The value before the clarify was
      // derived off the lane, and writing it back would state a triage.
      // Re-read the group only after the write lands (the S6e order).
      after(() =>
        Promise.all(
          untriagedIds.map((id) =>
            blocked.has(id)
              ? undefined
              : apiPatchItem(id, { disposition: null }).catch(() => {}),
          ),
        ).then(() => get().loadFromProjects()),
      );
    } else if (changedIds?.length) {
      // Revert the server rows to their pre-change disposition (the local
      // state is already fully restored from the snapshot). An untriaged
      // row is CLEARED (null): its shown value was derived, never stated.
      //
      // A task that is closed after the undo keeps only a disposition that
      // neither reopens nor completes it. When my list said it was open,
      // somebody else closed it: the undo says so, and re-reads the row so
      // the screen shows the close rather than the stale open row.
      const keptClosed: string[] = [];
      after(() =>
        Promise.all(
          changedIds.map((id) => {
            const p = before.get(id);
            const prior = p?.isTriaged === false ? null : p?.disposition;
            if (!p || blocked.has(id)) return Promise.resolve();
            if (closedAgain.has(id) && prior !== null && !safeOnClosed(prior)) {
              if (prior && REOPENING.has(prior)) keptClosed.push(id);
              return get().refreshItem(id);
            }
            // MW-1. An Undo can come before the write answers, and that late
            // answer draws the closed row again. So a status write is read back.
            return apiPatchItem(id, { disposition: prior ?? null })
              .catch(() => {})
              .then(() => (statusRevert ? get().refreshItem(id) : undefined));
          }),
        ).then(async () => {
          if (keptClosed.length) get().reportSyncFailure(STAYS_CLOSED);
          try {
            await snap.restore?.();
          } catch {
            get().reportSyncFailure("Not all of it came back. Open the task and look at its place and its date.");
            await Promise.all(changedIds.map((id) => get().refreshItem(id)));
          }
        }),
      );
    } else if (statusRevert) {
      // A status write alone (a pick, a drag): only the status goes back.
      after(() => get().refreshItem(statusRevert.id));
    } else if (refiled) {
      // D-PM-38 S4 — "File as subtask" undone: the task goes back to the
      // parent it had, or to the top level, on the server too. The snapshot
      // already put both rows back here. The task is then read again, so its
      // crumb is the server's.
      sync(
        apiSetParent(refiled.id, refiled.parentId)
          .then(() => get().refreshItem(refiled.id))
          .catch((err: unknown) => {
            get().reportSyncFailure(err instanceof Error ? err.message : String(err));
            return get().refreshItem(refiled.id);
          }),
      );
    }
  },

  dismissUndo: () => {
    // The undo window closed without an undo. Finalize any soft delete: purge
    // the rows and propagate the deletion to ClickUp for synced tasks. (Restore
    // is no longer offered once dismissed.)
    const snap = get().undoSnapshot;
    set({ undoSnapshot: null });
    if (snap?.softDeletedIds?.length && get().backend === "live") {
      purgeSoftDeleted(snap, removalScope(get()));
    }
  },

  hydrate: async () => {
    try {
      const [items, projects, orgPeople, myRoot] = await Promise.all([
        readItems(get),
        fetchProjects(),
        fetchPeople().catch(() => [] as Person[]),
        // S6b repair. The personal root's id, so Clarify can tell a task
        // in MY tree from one on a company board. Null
        // for a member who has never captured (no root yet).
        fetchMyRoot().catch(() => null),
      ]);
      // People: the org-knowledge layer (roles/skills, §6.1), or the bundled
      // mocks in demo mode. ⚠️ The middle rung — "provider workspace
      // members" — is GONE with the connectors (D52). It mattered: it was how
      // the delegate picker learned names for people who were in a ClickUp
      // workspace but not in the directory. Those people now have to be in
      // the directory, which is the correct answer under one store and is
      // worth saying out loud rather than discovering.
      const people = orgPeople.length ? orgPeople : MOCK_PEOPLE;
      set({
        backend: "live",
        loading: false,
        items,
        projects,
        people,
        personalRootId: myRoot?.id ?? null,
      });
      // My Areas (S6b) — the sidebar draws them on first paint under the
      // lens. Never a reason to stay loading.
      void get().loadAreas();
      // S6e — the two Projects facts: what landed on my plate unlooked-at,
      // and the projects I answer for. Same posture as the Areas.
      void get().loadFromProjects();
      void get().loadLedProjects();
      // Settings load in parallel — defaults already render, so the panes are
      // usable before they arrive.
      let read = true;
      const settings = await fetchTaskSettings().catch(() => {
        read = false;
        return get().settings;
      });
      set({ settings, settingsLoaded: read });
      // F5 — the gateway reads "today" for the start-date rule in the zone
      // stored here. RX-7: store this browser's zone only when the saved zone is
      // unset or the "UTC" default (`zoneToSave`, the shell's one rule), so a
      // zone the member chose in the Calendar settings is never overwritten on
      // an open. A failed read judges nothing.
      const zone = read ? zoneToSave(settings.timezone, browserTimeZone()) : null;
      if (zone) void get().updateSettings({ timezone: zone });
      // ⚠️ The auto-sync-on-open fire was REMOVED 2026-08-25 (D52, WS-39 S1
      // repair round 1). It ran `syncNow()` whenever any `task_accounts` row
      // survived — which, after the retirement, is the ONLY state it could be
      // in — and `POST /tasks/sync` builds a provider first, so it could do
      // nothing but 400 and stamp `sync_status='error'`/`sync_error` on the
      // row. That is the same "control that cannot succeed" as the deleted
      // Connect/Sync buttons, except nobody pressed this one: it fired on every
      // app open and re-earned the error the scheduler guard exists to prevent.
      // ✅ `syncNow` itself is now DELETED too (slice 4), with `pushItem`,
      // the accounts family and every store field derived from them.
    } catch {
      // Gateway absent/unreachable → demo mode on the bundled mocks (local
      // dev only). We seed the mocks HERE, not at init, so production (gateway
      // present) never shows them even for a frame.
      set({
        backend: "demo",
        loading: false,
        items: MOCK_ITEMS,
        projects: MOCK_PROJECTS,
        people: MOCK_PEOPLE,
      });
    }
  },

  settingsLoaded: false,
  settings: {
    chatModel: "tier-powerful",
    clarifyModel: "tier-balanced",
    atomizeModel: "tier-fast",
    emailCaptureModel: "tier-fast",
    captureDedup: true,
    autoSyncOnOpen: true,
    clarifyUseLlm: true,
    backgroundSync: true,
    mirrorDoneTasks: false,
    urgentWindowHours: 48,
    dayStartHour: 7,
    dayEndHour: 22,
    dailyCapacityMins: 360,
    bufferMins: 0,
    energyWindows: [],
    timezone: "UTC",
    autoRollover: true,
    planningPrompt: "",
    maxFocusRunMins: 90,
    breakMins: 10,
    lunchStartHour: null,
    lunchEndHour: null,
    dayTemplates: [],
  },

  updateSettings: async (patch) => {
    // Optimistic: the modal reflects the change instantly; the server is the
    // source of truth on response (and on the next hydrate if the PUT fails).
    set((s) => ({ settings: { ...s.settings, ...patch } }));
    if (get().backend !== "live") return true;
    try {
      set({ settings: await updateTaskSettings(patch) });
      // The page's one memory of the saved zone follows (`memberZone.ts`, RX-7).
      if (patch.timezone) rememberMemberZone(patch.timezone);
      return true;
    } catch {
      // The next hydrate reconciles. The caller can say that it did not save.
      return false;
    }
  },

  settingsModalOpen: false,
  openSettings: () => set({ settingsModalOpen: true }),
  closeSettings: () => set({ settingsModalOpen: false }),
}));

// S6g repair (P1-a) — a pending promote whose row left the list (deleted
// elsewhere, re-read away) is cancelled, never sent.
useTaskStore.subscribe((s, prev) => {
  const pending = s.pendingPromote;
  if (!pending || pending.sending || s.items === prev.items) return;
  const here = new Set(s.items.map((i) => i.id));
  const gone = (pending.ids ?? [pending.id]).filter((id) => !here.has(id));
  if (gone.length) s.cancelPromoteFor(gone);
});

// ── Derived selectors (pure; keep view logic in one place) ──────────────────

/**
 * The items that live in one Area (S6b) — or every item when no Area is
 * selected. Applied on top of `itemsForView` by every list, and by the
 * sidebar's counts, so the badges and the rows agree.
 *
 * ⚠️ Membership is `projectId` ALONE. A subtask made through the lens is
 * created in its parent's project (`lensAddSubtasks` sends the parent's
 * `project_id`), so it carries the Area's id itself and needs no walk. A row
 * that only names `parentItemId` and no `projectId` is not in any Area here:
 * `MyTask` carries no root-project fact to resolve it by, and inventing one
 * from the loaded list would answer wrong the moment the parent is not loaded.
 */
export function itemsInArea(items: MyTask[], areaId: string | null): MyTask[] {
  if (!areaId) return items;
  return items.filter((i) => i.projectId === areaId);
}

/** Items shown for a given view (+ optional context drill-down + source
 *  filter). ``source`` hides the connected-workspace mirror ("local") or shows
 *  only it ("synced"); "all" (default) shows both. */
export function itemsForView(
  items: MyTask[],
  view: ViewKey,
  context: string | null,
  source: "all" | "local" | "synced" = "all",
  today: string | null = null,
  timeZone?: string | null,
): MyTask[] {
  if (source === "local") items = items.filter((i) => i.source === "LOCAL");
  else if (source === "synced") items = items.filter((i) => i.source !== "LOCAL");
  // Archived tasks are hidden everywhere except the Archive view.
  if (view === "archive") return items.filter((i) => i.archivedAt);
  items = items.filter((i) => !i.archivedAt);
  switch (view) {
    case "inbox":
      return items.filter((i) => i.disposition === "INBOX");
    case "today":
      // WS-64 OP-2 — one rule (`today.ts`). No date yet means no rows.
      return today ? items.filter((i) => isInToday(i, today, timeZone ?? undefined)) : [];
    case "next":
      // "My tasks" = only tasks assigned to ME (isMine). This excludes
      // unassigned "team pool" tasks (synced as NEXT but is_mine=false) and, of
      // course, anything delegated to someone else (which is WAITING anyway).
      // Co-assigned tasks (me + others) keep is_mine=true, so they stay.
      // The "@no context" bucket (NO_CONTEXT) holds tasks with no @context yet —
      // e.g. synced ClickUp tasks that never went through Clarify.
      //
      // DONE tasks stay here too (until archived) so a card dropped on the board's
      // "Done" column doesn't vanish — it rests in that terminal column, from
      // which the user archives it. They were mine (isMine) when completed, so
      // they keep satisfying isMine; the board/grouped list files them into the
      // last stage (Done). The flat, ungrouped list still excludes DONE (that
      // filter lives in the caller via `includeDone`) so a plain list isn't
      // swamped by a completed pile.
      return items.filter(
        (i) =>
          ((i.disposition === "NEXT" && i.isMine) ||
            (i.disposition === "DONE" && i.isMine)) &&
          (!context
            ? true
            : context === NO_CONTEXT
              ? !i.context
              : i.context === context),
      );
    case "waiting":
      return items.filter((i) => i.disposition === "WAITING");
    case "someday":
      return items.filter((i) => i.disposition === "SOMEDAY");
    case "reference":
      return items.filter((i) => i.disposition === "REFERENCE");
    case "done":
      // Completed tasks live here until archived (they're filtered out of the
      // active board/lists). Most-recently-completed first.
      return items
        .filter((i) => i.disposition === "DONE")
        .sort((a, b) => (b.completedAt ?? "").localeCompare(a.completedAt ?? ""));
    case "priority":
      // The matrix map: every open, actionable task ASSIGNED TO ME on ClickUp
      // (isMine — my provider user id is among the task's assignees), whether
      // it's a NEXT action or a WAITING item I'm still on the hook for. Tasks
      // delegated to someone else (WAITING, is_mine=false) are NOT mine and drop
      // out. Excludes inbox (unclarified), done, reference, someday.
      return items.filter(
        (i) =>
          i.isMine &&
          (i.disposition === "NEXT" || i.disposition === "WAITING"),
      );
    case "engage":
      // "Right now": actionable work I can pick up (NEXT & mine). The Engage
      // surface filters this further by energy/time/context and ranks by the
      // matrix (see the Engage view component).
      return items.filter((i) => i.disposition === "NEXT" && i.isMine);
    case "calendar":
      return items
        .filter(isCalendarItem)
        .sort((a, b) => (a.dueAt ?? "").localeCompare(b.dueAt ?? ""));
    default:
      return [];
  }
}

/** Per-view counts for the sidebar badges. ``source`` mirrors itemsForView's
 *  source filter so the badges track the All / Mine / ClickUp toggle instead of
 *  always reporting the "All" totals. */
export function viewCounts(
  items: MyTask[],
  source: "all" | "local" | "synced" = "all",
  today: string | null = null,
  timeZone?: string | null,
): Record<ViewKey, number> {
  if (source === "local") items = items.filter((i) => i.source === "LOCAL");
  else if (source === "synced") items = items.filter((i) => i.source !== "LOCAL");
  const c = {
    inbox: 0, today: 0, next: 0, priority: 0, waiting: 0, calendar: 0, projects: 0,
    someday: 0, reference: 0, done: 0, engage: 0, archive: 0,
  } as Record<ViewKey, number>;
  for (const i of items) {
    if (i.archivedAt) continue; // archived rows never count toward active views
    if (i.disposition === "INBOX" && !isTickled(i)) c.inbox++;
    else if (i.disposition === "NEXT" && i.isMine) c.next++; // My tasks only
    else if (i.disposition === "WAITING") c.waiting++;
    else if (i.disposition === "SOMEDAY") c.someday++;
    else if (i.disposition === "REFERENCE") c.reference++;
    else if (i.disposition === "DONE") c.done++;
    // Priority = every open actionable task ASSIGNED TO ME (isMine) — NEXT or
    // WAITING; engage = the do-able-now subset (NEXT mine). Independent of the
    // above. Must mirror itemsForView's priority/engage filters exactly.
    if (i.isMine && (i.disposition === "NEXT" || i.disposition === "WAITING"))
      c.priority++;
    if (i.disposition === "NEXT" && i.isMine) c.engage++;
    if (isCalendarItem(i)) c.calendar++;
    if (today && isInToday(i, today, timeZone ?? undefined)) c.today++;
  }
  return c;
}

/** Count of MY NEXT items per context (for the expandable @context sub-list).
 *  Mirrors the "My tasks" filter — only tasks assigned to me count, so
 *  the subfolder badges match what the view actually shows. */
export function contextCounts(items: MyTask[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const i of items) {
    if (i.disposition !== "NEXT" || !i.isMine) continue;
    // Context-less "My tasks" (unprocessed synced tasks) fall into the
    // "@no context" bucket so they're visible and can be clarified/backfilled.
    const key = i.context || NO_CONTEXT;
    out[key] = (out[key] ?? 0) + 1;
  }
  return out;
}
