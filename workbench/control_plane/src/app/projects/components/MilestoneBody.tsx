"use client";

/**
 * Projects · the page of a milestone (WS-39 SP-8b,
 * `project_management_app.md` §13.10.4, "The page of a milestone").
 *
 * It is no second page. `TaskBody` draws these two blocks inside the task card:
 *
 *   - `MilestoneSummary`, above the Add row: the state and its line, the
 *     counts, the date and "Mark it done".
 *   - `MilestoneSections`, at the top of Overview: the tasks, the outcome and
 *     "Done when", with "Not included" behind "More details".
 *
 * `useMilestonePage` answers null for each other task, and while
 * `PROJECTS_PLAN_VIEW_ORGS` is off. The state and the counts are the
 * gateway's. The rules of the save are in `lib/milestonePage.ts`.
 *
 * ⚠️ A control is never `disabled` while its own save runs. A disabled control
 * drops the focus of a keyboard member.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import { Input, Textarea } from "@/components/ui/Input";
import SaveMark from "@/components/ui/SaveMark";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { useUndo } from "@/components/UndoProvider";
import { failureWords } from "@/lib/failureWords";
import type { UndoEntry } from "@/lib/undo";
import { PENDING_DELAY_MS, SAVED_MS } from "@/lib/useAction";

import { type StatusRow, type TaskRow, projectsApi } from "../lib/api";
import { estimatePart, waitsPart } from "../lib/epicRollup";
import {
  type ContractCheck,
  type ContractEdit,
  type ContractSnapshot,
  type MilestoneRollup,
  MAX_CHECK_CHARS,
  MAX_EVIDENCE_CHARS,
  MAX_OUTCOME_CHARS,
  MAX_OUT_OF_SCOPE_CHARS,
  NOT_READ_TEXT,
  STALE_TEXT,
  canMarkDone,
  checksText,
  isMilestoneRollup,
  rememberMilestoneType,
  saveEdit,
} from "../lib/milestonePage";
import { MAX_CHECKS, milestoneDay, progressText } from "../lib/planView";
import { dueDayOf, dueInstantForDay } from "../lib/quickAdd";
import type { SubtaskRow } from "../lib/relations";
import { FieldCell } from "./FieldCell";
import { MilestoneStateChip, MilestoneStateLine } from "./MilestoneState";
import { SubtaskList } from "./RelationsBlock";
import { useDraft } from "./useDraft";
import { useTaskUndo } from "./useTaskUndo";

type ContractStatus = "loading" | "ready" | "off" | "error";

interface ContractState {
  status: ContractStatus;
  snapshot: ContractSnapshot;
  /** The last read failed. With `ready`, the form stays as it was. */
  error?: string;
  /** Counts the saves of this task, so an older read never undoes one. */
  writes: number;
}

const NOTHING: ContractSnapshot = { contract: null, version: "" };
const UNREAD: ContractState = { status: "loading", snapshot: NOTHING, writes: 0 };

const messageOf = (err: unknown) => failureWords(err, "The gateway did not answer.");

type SavePart = "outcome" | "checks" | "outOfScope";

interface SaveState {
  taskId: string;
  part: SavePart;
  phase: "running" | "done" | "idle";
  pending: boolean;
}

interface SaveAnswer {
  message: string | null;
  snapshot: ContractSnapshot;
  /** After a save that worked: the contract that it changed. */
  sentOn?: ContractSnapshot["contract"];
}

export interface MilestonePageInput {
  task: TaskRow;
  /** The roll-up of the task read, of any shape. */
  rollup: unknown;
  /** Keeps the card's roll-up fresh. */
  setRollup: (rollup: NonNullable<TaskRow["rollup"]> | null) => void;
  /** True while the card shows this task. */
  shown: (taskId: string) => boolean;
  /** The type of the task is a top-level one, such as a milestone. */
  typeIsEpic: boolean;
  /** The category of the status of the milestone. */
  category: string | null | undefined;
  /** Read the task again. It refreshes the state and the counts. */
  reload: () => Promise<void>;
  onChanged: (task: TaskRow) => void;
  onTaskAdded?: () => void;
  onMarkDone: (() => Promise<void>) | null;
  /** A new number: a write beside the card (`TaskBody.reread`). */
  reread: number;
}

export function useMilestonePage(input: MilestonePageInput) {
  const { task, rollup, setRollup, reload, shown, typeIsEpic, reread } = input;
  const milestone: MilestoneRollup | null = isMilestoneRollup(rollup) ? rollup : null;
  const on = milestone !== null;
  const taskId = task.id;

  // ── The state and the counts ──────────────────────────────────────────────
  const [stale, setStale] = useState<{ taskId: string; message: string } | null>(null);
  const [listKey, setListKey] = useState(0);
  const rollupReads = useRef(0);

  const readRollup = useCallback(async () => {
    const at = ++rollupReads.current;
    try {
      const row = await projectsApi.task(taskId);
      if (at !== rollupReads.current || !shown(taskId)) return;
      if (!row.parent_task_id) rememberMilestoneType(row.type_id, isMilestoneRollup(row.rollup));
      if (on || isMilestoneRollup(row.rollup)) setRollup(row.rollup ?? null);
      setStale(null);
    } catch (err) {
      if (on && shown(taskId)) setStale({ taskId, message: messageOf(err) });
    }
  }, [taskId, on, shown, setRollup]);

  // The first read is the card's. A change of the type, of the row or of the
  // tasks reads again. With the flag off no card is a milestone, so only a
  // change to a top-level type asks.
  const seen = useRef({ id: taskId, type: task.type_id, at: task.updated_at, list: listKey });
  useEffect(() => {
    const before = seen.current;
    seen.current = { id: taskId, type: task.type_id, at: task.updated_at, list: listKey };
    if (before.id !== taskId) return;
    const typed = before.type !== task.type_id;
    const moved = before.at !== task.updated_at || before.list !== listKey;
    if ((typed && (on || typeIsEpic)) || (on && moved)) void readRollup();
  }, [taskId, task.type_id, task.updated_at, listKey, on, typeIsEpic, readRollup]);

  // The newest `reload` of each task, for a save that ends later.
  const reloads = useRef(new Map<string, () => Promise<void>>());
  useEffect(() => {
    reloads.current.set(taskId, reload);
  });
  const refreshTask = useCallback(
    async (id: string) => {
      try {
        await reloads.current.get(id)?.();
        if (shown(id)) setStale(null);
      } catch (err) {
        if (shown(id)) setStale({ taskId: id, message: messageOf(err) });
      }
    },
    [shown],
  );

  // ── Read-only ─────────────────────────────────────────────────────────────
  // An archived project opens read-only (`one_projects_app.md` §9b.6). No
  // editing control shows before the answer is here.
  const [project, setProject] = useState<{ id: string; archived: boolean } | null>(null);
  useEffect(() => {
    if (!on) return;
    let live = true;
    const id = task.project_id;
    void projectsApi
      .node(id)
      .then((node) => {
        if (live) setProject({ id, archived: Boolean(node?.archived_at) });
      })
      // The server still refuses a write, and its words show.
      .catch(() => {
        if (live) setProject({ id, archived: false });
      });
    return () => {
      live = false;
    };
  }, [on, task.project_id]);
  const answered = project?.id === task.project_id;
  const checking = on && !task.archived_at && !answered;
  const readOnly = Boolean(task.archived_at) || checking || Boolean(answered && project?.archived);

  // ── The contract, one entry for each task ─────────────────────────────────
  const all = useRef(new Map<string, ContractState>());
  const [held, setHeld] = useState<ReadonlyMap<string, ContractState>>(new Map());
  const keep = useCallback((id: string, next: Partial<ContractState>) => {
    const map = new Map(all.current);
    map.set(id, { ...(map.get(id) ?? UNREAD), ...next });
    all.current = map;
    setHeld(map);
  }, []);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    if (!on) return;
    let live = true;
    const writesOf = () => all.current.get(taskId)?.writes ?? 0;
    // A read that started before a save must not undo it.
    const at = writesOf();
    void projectsApi
      .milestoneContract(taskId)
      .then((read) => {
        if (!live || at !== writesOf()) return;
        keep(taskId, {
          status: "ready",
          snapshot: { contract: read.epic_contract, version: read.version },
          error: undefined,
        });
      })
      .catch((err: unknown) => {
        if (!live || at !== writesOf()) return;
        // A failed second read keeps the form and what the member typed.
        if (all.current.get(taskId)?.status === "ready") {
          keep(taskId, { error: messageOf(err) });
          return;
        }
        // 404: EPIC_CONTRACT_ORGS does not hold the org.
        const off = (err as { status?: number }).status === 404;
        keep(taskId, {
          status: off ? "off" : "error",
          error: off ? undefined : messageOf(err),
        });
      });
    return () => {
      live = false;
    };
  }, [on, taskId, task.updated_at, retry, keep]);

  const contract = held.get(taskId) ?? UNREAD;

  // ── The save ──────────────────────────────────────────────────────────────
  // "Saving…" and "Saved" beside the section of the last save (§12, "Know").
  // A refusal shows at its field, so the mark goes away then.
  const [mark, setMark] = useState<SaveState | null>(null);
  const fade = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(
    () => () => {
      if (fade.current) clearTimeout(fade.current);
    },
    [],
  );

  // One save at a time for each task, each on the answer of the one before.
  const queues = useRef(new Map<string, Promise<unknown>>());
  const save = useCallback(
    (edit: ContractEdit): Promise<SaveAnswer> => {
      const run = async (): Promise<SaveAnswer> => {
        const entry = all.current.get(taskId);
        // Never write without a read of this task.
        if (entry?.status !== "ready") {
          return { message: NOT_READ_TEXT, snapshot: entry?.snapshot ?? NOTHING };
        }
        const from = entry.snapshot;
        keep(taskId, { writes: entry.writes + 1 });
        const part: SavePart =
          edit.kind === "outcome" || edit.kind === "outOfScope" ? edit.kind : "checks";
        const running = { taskId, part, phase: "running" as const, pending: false };
        if (fade.current) clearTimeout(fade.current);
        setMark(running);
        // A fast save shows no "Saving…" at all.
        const slow = setTimeout(() => setMark({ ...running, pending: true }), PENDING_DELAY_MS);
        const result = await saveEdit(
          {
            read: () => projectsApi.milestoneContract(taskId),
            write: (body, version) => projectsApi.saveMilestoneContract(taskId, body, version),
          },
          from,
          edit,
        );
        clearTimeout(slow);
        setMark(result.ok ? { ...running, phase: "done" } : null);
        if (result.ok) {
          fade.current = setTimeout(() => setMark({ ...running, phase: "idle" }), SAVED_MS);
        }
        keep(taskId, {
          writes: (all.current.get(taskId)?.writes ?? 0) + 1,
          // A refusal that read nothing new must not undo a newer read.
          ...(result.snapshot === from ? {} : { snapshot: result.snapshot, error: undefined }),
        });
        // The answer of the save does not wait for the read of the task.
        if (result.ok) void refreshTask(taskId);
        return result.ok
          ? { message: null, snapshot: result.snapshot, sentOn: result.sentOn }
          : { message: result.message, snapshot: result.snapshot };
      };
      const before = queues.current.get(taskId) ?? Promise.resolve();
      const next = before.then(run, run);
      queues.current.set(taskId, next);
      return next;
    },
    [taskId, keep, refreshTask],
  );

  // ── The tasks ─────────────────────────────────────────────────────────────
  const [list, setList] = useState<{ taskId: string; rows: SubtaskRow[] | null; error?: string }>({
    taskId: "",
    rows: null,
  });
  useEffect(() => {
    if (!on) return;
    let live = true;
    void projectsApi
      .relations(taskId)
      .then((read) => {
        if (live) setList({ taskId, rows: read.subtasks ?? [] });
      })
      .catch((err: unknown) => {
        if (!live) return;
        const error = messageOf(err);
        setList((was) =>
          was.taskId === taskId ? { ...was, error } : { taskId, rows: [], error },
        );
      });
    return () => {
      live = false;
    };
  }, [on, taskId, task.updated_at, listKey, reread]);

  if (!milestone) return null;
  return {
    ...input,
    milestone,
    readOnly,
    checking,
    contract,
    retryContract: () => setRetry((n) => n + 1),
    mark: mark?.taskId === taskId ? mark : null,
    stale: stale?.taskId === taskId ? stale.message : null,
    /** A read beside a save failed, or it worked again. */
    markStale: (message: string | null) =>
      setStale(message === null ? null : { taskId, message }),
    refresh: () => refreshTask(taskId),
    retryTasks: () => setListKey((n) => n + 1),
    save,
    tasks: list.taskId === taskId ? list.rows : null,
    tasksError: list.taskId === taskId ? list.error : undefined,
    /** A task of the milestone was added, moved or deleted. */
    tasksChanged: async () => {
      setListKey((n) => n + 1);
      await refreshTask(taskId);
      input.onTaskAdded?.();
    },
  };
}

export type MilestonePage = NonNullable<ReturnType<typeof useMilestonePage>>;

/** The place of a part while its read runs, so nothing moves later. */
export function MilestonePlaceholder({ rows }: { rows: number }) {
  return (
    <div className="px-3 pt-3">
      <SkeletonRows count={rows} label="Loading the milestone" />
    </div>
  );
}

/** A refusal, under the field that it is about. */
function FieldError({ message, quiet = false }: { message: string; quiet?: boolean }) {
  // A field at the foot of the card would keep its refusal out of sight. A
  // failed read in the background does not move the card.
  const box = useRef<HTMLParagraphElement | null>(null);
  useEffect(() => {
    if (!quiet) box.current?.scrollIntoView({ block: "nearest" });
  }, [message, quiet]);
  return (
    <p
      ref={box}
      role="alert"
      className="mt-1 flex items-start gap-1.5 rounded border border-destructive/40 bg-destructive/10 px-2 py-1 text-[11px] text-foreground"
    >
      <Icon name="AlertTriangle" className="mt-0.5 h-3 w-3 shrink-0 text-destructive" />
      <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{message}</span>
    </p>
  );
}

/** A read that failed, with the way to try it again. */
export function ReadError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div>
      <FieldError message={message} quiet />
      <Button className="mt-1" variant="secondary" size="sm" icon="RefreshCw" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

/** True after the component is gone. */
function useLeft() {
  const left = useRef(false);
  useEffect(() => {
    left.current = false;
    return () => {
      left.current = true;
    };
  }, []);
  return left;
}

/**
 * A refusal that arrives after the member left the field. The toast stays, it
 * names the milestone and it holds the text.
 */
function useLost(page: MilestonePage) {
  const toast = useToast();
  const { id, title } = page.task;
  return (what: string) => (text: string, message: string) =>
    toast.show({
      key: `milestone-lost:${id}:${what}`,
      variant: "error",
      title: `Not saved on ${title}`,
      description: `${message === STALE_TEXT ? "Somebody else changed this." : message} Your text: ${text}`,
      action: {
        label: "Copy my text",
        onClick: () => void navigator.clipboard?.writeText(text),
      },
    });
}

/** The result of the last save of one section. */
function Mark({ page, part }: { page: MilestonePage; part: SavePart }) {
  const mark = page.mark;
  if (mark?.part !== part) return null;
  return (
    <SaveMark
      className="w-24"
      action={{
        phase: mark.phase,
        pending: mark.pending,
        error: null,
        saved: mark.phase !== "running",
        canUndo: false,
      }}
    />
  );
}

// ── The summary ─────────────────────────────────────────────────────────────

export function MilestoneSummary({ page }: { page: MilestonePage }) {
  const { task, milestone, readOnly, contract, onChanged, onMarkDone, category } = page;
  const state = milestone.state;
  const checks = checksText(contract.snapshot.contract?.acceptance ?? []);
  const estimate = estimatePart(milestone.estimate_mins);
  const waiting = waitsPart(milestone.waits);
  const [marking, setMarking] = useState(false);
  const box = useRef<HTMLDivElement | null>(null);

  async function markDone() {
    if (!onMarkDone || marking) return;
    setMarking(true);
    try {
      await onMarkDone();
      // The button goes away, so the focus stays on the summary.
      box.current?.focus();
    } finally {
      setMarking(false);
    }
  }

  return (
    <div
      ref={box}
      tabIndex={-1}
      className="space-y-1.5 px-3 pt-3"
      data-testid="milestone-summary"
    >
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Badge size="sm" icon="Diamond">
          Milestone
        </Badge>
        <MilestoneStateChip state={state} />
        {/* "No tasks yet" says it already. */}
        {state?.code === "no_tasks" && milestone.hidden === 0 ? null : (
          <span className="text-xs text-muted-foreground" data-testid="milestone-progress">
            {progressText(milestone)}
          </span>
        )}
        {estimate ? <span className="text-xs text-muted-foreground">{estimate}</span> : null}
        {waiting ? <span className="text-xs text-muted-foreground">{waiting}</span> : null}
        {checks ? <span className="text-xs text-muted-foreground">{checks}</span> : null}
        {canMarkDone(state, category, readOnly) && onMarkDone ? (
          <Button
            className="ml-auto"
            size="sm"
            icon="Check"
            loading={marking}
            onClick={() => void markDone()}
          >
            Mark it done
          </Button>
        ) : null}
      </div>
      <MilestoneStateLine state={state} />
      {page.stale ? (
        <ReadError
          message={`Could not refresh the state and the counts. ${page.stale}`}
          onRetry={() => void page.refresh()}
        />
      ) : null}
      <FieldCell label="Date" icon="CalendarClock">
        <MilestoneDate page={page} task={task} onChanged={onChanged} />
      </FieldCell>
    </div>
  );
}

/**
 * The date. It saves when the member leaves it or presses Enter, never on each
 * key: a year that is half typed is a real date too.
 */
function MilestoneDate({
  page,
  task,
  onChanged,
}: {
  page: MilestonePage;
  task: TaskRow;
  onChanged: (task: TaskRow) => void;
}) {
  const day = task.due_at ? dueDayOf(task.due_at) : "";
  const taskUndo = useTaskUndo();
  const lost = useLost(page);
  const [adding, setAdding] = useState(false);
  const [partial, setPartial] = useState(false);
  const draft = useDraft(
    day,
    async (text, base) => {
      if (text && Number(text.slice(0, 4)) < 2000) {
        return { message: "Check the year of the date.", next: base };
      }
      const payload = { due_at: text ? dueInstantForDay(text) : null };
      try {
        const fresh = await projectsApi.patchTask(task.id, payload);
        onChanged(fresh);
        taskUndo.edited(task, payload, fresh, {
          label: `edited ${task.title}`,
          receipt: "Saved",
          after: page.refresh,
        });
        void page.refresh();
        return { message: null, next: text };
      } catch (err) {
        return { message: `Could not save the date. ${messageOf(err)}`, next: base };
      }
    },
    lost("date"),
  );

  if (page.readOnly) {
    return (
      <span className={day ? "" : "text-muted-foreground"}>{day ? milestoneDay(day) : "No date"}</span>
    );
  }
  return (
    <div>
      {draft.value || day || adding ? (
        <Input
          type="date"
          inputSize="sm"
          aria-label="Date of the milestone"
          aria-invalid={draft.error ? true : undefined}
          autoFocus={adding}
          value={draft.value}
          onChange={(e) => {
            setPartial(false);
            draft.change(e.target.value);
          }}
          onBlur={(e) => {
            setAdding(false);
            // A half-typed date reads as empty, and would clear the date.
            if (e.target.validity?.badInput) {
              draft.discard();
              setPartial(true);
            } else draft.blur();
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              draft.commit();
            }
          }}
        />
      ) : (
        <Button variant="ghost" size="sm" icon="CalendarPlus" onClick={() => setAdding(true)}>
          Add a date
        </Button>
      )}
      {partial ? (
        <FieldError message="That date is not complete, so it is not saved. Type the day, month and year." />
      ) : null}
      <DraftError draft={draft} saved={day} />
    </div>
  );
}

// ── A text that saves itself ────────────────────────────────────────────────

/** The refusal of a draft, with the two ways out. */
function DraftError({ draft, saved }: { draft: ReturnType<typeof useDraft>; saved: string }) {
  if (!draft.error) return null;
  return (
    <div>
      <FieldError message={draft.error} />
      {saved && saved !== draft.value ? (
        <p className="mt-1 text-[11px] text-muted-foreground [overflow-wrap:anywhere]">
          Saved now: {saved}
        </p>
      ) : null}
      <div className="mt-1 flex items-center gap-1">
        <Button size="sm" loading={draft.saving} onClick={draft.commit}>
          Save
        </Button>
        <Button variant="ghost" size="sm" onClick={draft.discard}>
          Discard my text
        </Button>
      </div>
    </div>
  );
}

/** The outcome, or what is not included. */
function ContractText({
  page,
  kind,
  label,
  placeholder,
  max,
  saved,
  onRefused,
}: {
  page: MilestonePage;
  kind: "outcome" | "outOfScope";
  label: string;
  placeholder: string;
  max: number;
  saved: string;
  onRefused?: (refused: boolean) => void;
}) {
  const lost = useLost(page);
  const draft = useDraft(
    saved,
    async (text, base) => {
      const { message, snapshot } = await page.save({ kind, text, base });
      const contract = snapshot.contract;
      const next = (kind === "outcome" ? contract?.outcome : contract?.out_of_scope) ?? "";
      return { message, next };
    },
    lost(kind),
  );
  const refused = draft.error !== null;
  useEffect(() => {
    onRefused?.(refused);
  }, [refused, onRefused]);
  if (page.readOnly) {
    return (
      <p
        className={`whitespace-pre-wrap text-sm [overflow-wrap:anywhere] ${
          saved ? "text-foreground" : "text-muted-foreground"
        }`}
      >
        {saved || "Nothing written."}
      </p>
    );
  }
  return (
    <div>
      <Textarea
        aria-label={label}
        aria-invalid={draft.error ? true : undefined}
        rows={2}
        maxLength={max}
        placeholder={placeholder}
        value={draft.value}
        onChange={(e) => draft.change(e.target.value)}
        onBlur={draft.blur}
      />
      <DraftError draft={draft} saved={saved} />
    </div>
  );
}

// ── Done when ───────────────────────────────────────────────────────────────

/** Sends the unsent text of one evidence field (`useDraft.flush`). */
type FlushEvidence = () => Promise<boolean> | undefined;

function Evidence({
  page,
  check,
  register,
}: {
  page: MilestonePage;
  check: ContractCheck;
  register: (checkId: string, flush: FlushEvidence) => void;
}) {
  const saved = check.evidence ?? "";
  const lost = useLost(page);
  // The text of the check that the member writes about.
  const about = useRef(check.text);
  const draft = useDraft(
    saved,
    async (text, base) => {
      const { message, snapshot } = await page.save({
        kind: "evidence",
        id: check.id,
        evidence: text,
        base,
        checkText: about.current,
      });
      const now = snapshot.contract?.acceptance.find((c) => c.id === check.id);
      if (now) about.current = now.text;
      return { message, next: now?.evidence ?? "" };
    },
    lost(`evidence:${check.id}`),
  );
  const { flush } = draft;
  useEffect(() => register(check.id, flush), [register, check.id, flush]);
  return (
    <div>
      <Input
        inputSize="sm"
        aria-label={`Evidence for ${check.text}`}
        aria-invalid={draft.error ? true : undefined}
        maxLength={MAX_EVIDENCE_CHARS}
        placeholder="What shows that it passed? (optional)"
        value={draft.value}
        onChange={(e) => {
          if (!draft.dirty) about.current = check.text;
          draft.change(e.target.value);
        }}
        onBlur={draft.blur}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            draft.commit();
          }
        }}
      />
      <DraftError draft={draft} saved={saved} />
    </div>
  );
}

/**
 * The field that adds a check or a task. It empties at once, so a member can
 * type the next one. A refusal puts the text back, or names it.
 */
function AddField({
  page,
  label,
  what,
  maxLength,
  boxRef,
  add,
}: {
  page: MilestonePage;
  label: string;
  what: string;
  maxLength?: number;
  boxRef: React.RefObject<HTMLInputElement | null>;
  add: (value: string) => Promise<string | null>;
}) {
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const typed = useRef("");
  const left = useLeft();
  const lost = useLost(page);
  const put = (value: string) => {
    typed.current = value;
    setText(value);
  };

  async function send() {
    const value = text.trim();
    if (!value) return;
    put("");
    setError(null);
    const message = await add(value);
    if (!message) return;
    if (left.current) lost(what)(value, message);
    else if (typed.current) setError(`${message} Not added: ${value}`);
    else {
      put(value);
      setError(message);
    }
  }

  return (
    <div>
      <Input
        ref={boxRef}
        icon="Plus"
        value={text}
        maxLength={maxLength}
        placeholder={label}
        aria-label={label}
        aria-invalid={error ? true : undefined}
        onChange={(e) => {
          put(e.target.value);
          setError(null);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            void send();
          }
        }}
      />
      {error ? <FieldError message={error} /> : null}
    </div>
  );
}

function Checks({ page }: { page: MilestonePage }) {
  const { readOnly, contract, save, task } = page;
  const checks = contract.snapshot.contract?.acceptance ?? [];
  const [rowError, setRowError] = useState<{ id: string; message: string } | null>(null);
  const addBox = useRef<HTMLInputElement | null>(null);
  const toast = useToast();
  const undo = useUndo();

  async function onRow(edit: ContractEdit & { id: string }) {
    setRowError(null);
    const { message } = await save(edit);
    if (message) setRowError({ id: edit.id, message });
    return message;
  }

  // The evidence field of each check, so a removal can send its text first.
  const flushes = useRef(new Map<string, FlushEvidence>());
  const register = useCallback((checkId: string, flush: FlushEvidence) => {
    flushes.current.set(checkId, flush);
  }, []);
  const removing = useRef(new Set<string>());

  /** It runs at once, and Undo puts the same check back (M5). */
  async function remove(check: ContractCheck, index: number) {
    if (removing.current.has(check.id)) return;
    removing.current.add(check.id);
    try {
      await removeOnce(check, index);
    } finally {
      removing.current.delete(check.id);
    }
  }

  async function removeOnce(check: ContractCheck, index: number) {
    // The row and its button go away.
    addBox.current?.focus();
    // Text that the member typed goes first, so Undo can bring it back. A
    // refusal shows at the field, and the check stays.
    const sent = flushes.current.get(check.id)?.();
    if (sent && !(await sent)) return;
    setRowError(null);
    const answer = await save({ kind: "removeCheck", id: check.id, checkText: check.text });
    if (answer.message) {
      setRowError({ id: check.id, message: answer.message });
      return;
    }
    addBox.current?.focus();
    // The check as the server last held it, not as this row drew it.
    const rows = answer.sentOn?.acceptance ?? [];
    const found = rows.findIndex((c) => c.id === check.id);
    let removed = rows[found] ?? check;
    let place = found < 0 ? index : found;
    const run = async (edit: ContractEdit) => {
      const { message, sentOn } = await save(edit);
      if (message) throw new Error(message);
      return sentOn?.acceptance ?? [];
    };
    // A redo removes the check as it is then, so the next Undo brings that back.
    const again = async () => {
      const sent = flushes.current.get(check.id)?.();
      if (sent && !(await sent)) throw new Error("The evidence is not saved, so the check stays.");
      const before = await run({ kind: "removeCheck", id: check.id, checkText: check.text });
      const now = before.findIndex((c) => c.id === check.id);
      if (now < 0) return;
      removed = before[now];
      place = now;
    };
    const entry: UndoEntry = {
      label: `removed a check of ${task.title}`,
      undo: async () => void (await run({ kind: "restoreCheck", check: removed, index: place })),
      redo: again,
    };
    undo.record(entry);
    toast.show({
      key: `milestone-check:${task.id}:${check.id}`,
      variant: "success",
      title: "Removed the check",
      description: check.text,
      action: {
        label: "Undo",
        onClick: () =>
          void undo
            .undoEntry(entry)
            .catch((err: unknown) =>
              toast.show({ variant: "error", title: messageOf(err) }),
            ),
      },
    });
  }

  return (
    <div className="space-y-2">
      {readOnly ? null : (
        <p className="text-xs text-muted-foreground">
          Tick each one when somebody has checked it.
        </p>
      )}
      {checks.length ? (
        <ul className="space-y-0.5">
          {checks.map((check, index) => (
            <li key={check.id} data-check={check.text}>
              <div className="flex items-start gap-1">
                {readOnly ? (
                  <span className="flex h-6 w-6 shrink-0 items-center justify-center text-muted-foreground">
                    <Icon
                      name={check.done ? "CheckCircle2" : "Circle"}
                      size={12}
                      aria-label={check.done ? "Passed" : "Open"}
                    />
                  </span>
                ) : (
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    icon={check.done ? "CheckCircle2" : "Circle"}
                    aria-label={`${check.done ? "Untick" : "Tick"} ${check.text}`}
                    aria-pressed={check.done}
                    onClick={() =>
                      void onRow({
                        kind: "tick",
                        id: check.id,
                        done: !check.done,
                        checkText: check.text,
                      })
                    }
                  />
                )}
                <span className="min-w-0 flex-1 py-1 text-xs text-foreground [overflow-wrap:anywhere]">
                  {check.text}
                </span>
                {readOnly ? null : (
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    icon="X"
                    aria-label={`Remove the check ${check.text}`}
                    title="Remove this check"
                    onClick={() => void remove(check, index)}
                  />
                )}
              </div>
              {check.done || check.evidence ? (
                <div className="ml-7">
                  {readOnly ? (
                    check.evidence ? (
                      <p className="text-[11px] text-muted-foreground [overflow-wrap:anywhere]">
                        {check.evidence}
                      </p>
                    ) : null
                  ) : (
                    <Evidence page={page} check={check} register={register} />
                  )}
                </div>
              ) : null}
              {rowError?.id === check.id ? <FieldError message={rowError.message} /> : null}
            </li>
          ))}
        </ul>
      ) : readOnly ? (
        <p className="text-xs text-muted-foreground">No checks.</p>
      ) : null}
      {/* A refusal about a check that is gone still has a place. */}
      {rowError && !checks.some((c) => c.id === rowError.id) ? (
        <FieldError message={rowError.message} />
      ) : null}
      {readOnly ? null : checks.length >= MAX_CHECKS ? (
        <p className="text-xs text-muted-foreground">
          {MAX_CHECKS} checks is the most. Remove one to add another.
        </p>
      ) : (
        <AddField
          page={page}
          label="Add a check"
          what="add-check"
          maxLength={MAX_CHECK_CHARS}
          boxRef={addBox}
          add={async (value) => (await save({ kind: "addCheck", text: value })).message}
        />
      )}
    </div>
  );
}

// ── The sections ────────────────────────────────────────────────────────────

function Tasks({
  page,
  statuses,
  onOpenTask,
  addBox,
}: {
  page: MilestonePage;
  statuses: readonly StatusRow[];
  onOpenTask?: (taskId: string) => void;
  addBox: React.RefObject<HTMLInputElement | null>;
}) {
  const { task, tasks, tasksError, readOnly, tasksChanged } = page;

  async function add(value: string) {
    try {
      await projectsApi.createTask({
        project_id: task.project_id,
        parent_task_id: task.id,
        title: value,
      });
      await tasksChanged();
      return null;
    } catch (err) {
      return `Could not add the task. ${messageOf(err)}`;
    }
  }

  return (
    <div className="space-y-2">
      {tasksError ? (
        <ReadError message={`Could not read the tasks. ${tasksError}`} onRetry={page.retryTasks} />
      ) : null}
      {tasks === null ? (
        <SkeletonRows count={2} label="Loading the tasks" />
      ) : tasks.length ? (
        <SubtaskList
          subtasks={tasks}
          parentProjectId={task.project_id}
          statuses={statuses}
          onOpen={onOpenTask}
          onChanged={tasksChanged}
          readOnly={readOnly}
          showDue
        />
      ) : readOnly && !tasksError ? (
        <p className="text-xs text-muted-foreground">No tasks.</p>
      ) : null}
      {readOnly ? null : (
        <AddField page={page} label="Add a task" what="add-task" boxRef={addBox} add={add} />
      )}
    </div>
  );
}

export function MilestoneSections({
  page,
  statuses,
  onOpenTask,
  addBox,
}: {
  page: MilestonePage;
  statuses: readonly StatusRow[];
  onOpenTask?: (taskId: string) => void;
  addBox: React.RefObject<HTMLInputElement | null>;
}) {
  const { contract, retryContract } = page;
  const [more, setMore] = useState(false);
  // A refusal inside "More details" never hides.
  const [refused, setRefused] = useState(false);
  const open = more || refused;
  const saved = contract.snapshot.contract;
  // Nothing editable shows before the card knows that it may be edited.
  if (page.checking) return <MilestonePlaceholder rows={4} />;
  return (
    <>
      <CollapsibleSection
        label="Tasks"
        icon="ListChecks"
        count={page.tasks?.length ?? 0}
        keepMounted
      >
        <Tasks page={page} statuses={statuses} onOpenTask={onOpenTask} addBox={addBox} />
      </CollapsibleSection>

      {contract.status === "loading" ? (
        <SkeletonRows count={3} label="Loading the outcome and the checks" />
      ) : contract.status === "error" ? (
        <ReadError
          message={`Could not read the outcome and the checks. ${contract.error}`}
          onRetry={retryContract}
        />
      ) : contract.status === "ready" ? (
        <>
          {contract.error ? (
            <ReadError
              message={`Could not read the outcome and the checks again. ${contract.error}`}
              onRetry={retryContract}
            />
          ) : null}
          <CollapsibleSection label="Outcome" icon="Target" keepMounted>
            <ContractText
              page={page}
              kind="outcome"
              label="Outcome"
              placeholder="What is true when you reach it?"
              max={MAX_OUTCOME_CHARS}
              saved={saved?.outcome ?? ""}
            />
            <Mark page={page} part="outcome" />
          </CollapsibleSection>
          <CollapsibleSection label="Done when" icon="CircleCheckBig" keepMounted>
            <Checks page={page} />
            <Mark page={page} part="checks" />
          </CollapsibleSection>
          <div>
            <Button
              variant="ghost"
              size="sm"
              icon={open ? "ChevronDown" : "ChevronRight"}
              aria-expanded={open}
              onClick={() => setMore((v) => !v)}
            >
              More details
            </Button>
            {/* Mounted while closed, so a half-written text survives. */}
            <div className="mt-1 space-y-1" hidden={!open} data-testid="out-of-scope">
              <p className="text-xs text-muted-foreground">Not included</p>
              <ContractText
                page={page}
                kind="outOfScope"
                label="Not included"
                placeholder="What this milestone does not cover."
                max={MAX_OUT_OF_SCOPE_CHARS}
                saved={saved?.out_of_scope ?? ""}
                onRefused={setRefused}
              />
              <Mark page={page} part="outOfScope" />
            </div>
          </div>
        </>
      ) : null}
    </>
  );
}
