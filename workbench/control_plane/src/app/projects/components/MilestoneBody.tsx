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
import { StatusChip } from "@/components/StatusChip";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import SaveMark from "@/components/ui/SaveMark";
import { Input, Textarea } from "@/components/ui/Input";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { failureWords } from "@/lib/failureWords";
import { milestoneStateAccent } from "@/lib/statusAccent";
import { PENDING_DELAY_MS, SAVED_MS } from "@/lib/useAction";

import { type StatusRow, type TaskRow, projectsApi } from "../lib/api";
import {
  type ContractCheck,
  type ContractEdit,
  type ContractSnapshot,
  type MilestoneRollup,
  MAX_CHECKS,
  MAX_CHECK_CHARS,
  MAX_EVIDENCE_CHARS,
  MAX_OUTCOME_CHARS,
  MAX_OUT_OF_SCOPE_CHARS,
  canMarkDone,
  checksText,
  isMilestoneRollup,
  progressText,
  saveEdit,
} from "../lib/milestonePage";
import { shortDate } from "../lib/outlook";
import { dueDayOf, dueInstantForDay } from "../lib/quickAdd";
import type { SubtaskRow } from "../lib/relations";
import { SubtaskList } from "./RelationsBlock";
import { FieldCell } from "./TaskBody";
import { useTaskUndo } from "./useTaskUndo";

type ContractStatus = "loading" | "ready" | "off" | "error";

interface ContractState {
  taskId: string;
  status: ContractStatus;
  snapshot: ContractSnapshot;
  error?: string;
}

const NOTHING: ContractSnapshot = { contract: null, version: "" };

const messageOf = (err: unknown) => failureWords(err, "The gateway did not answer.");

type SavePart = "outcome" | "checks" | "outOfScope";

interface SaveState {
  taskId: string;
  part: SavePart;
  phase: "running" | "done" | "idle";
  pending: boolean;
}

export interface MilestonePageInput {
  task: TaskRow;
  /** The roll-up of the task read, of any shape. */
  rollup: unknown;
  /** Keeps the card's roll-up fresh after a change of the type. */
  setRollup: (rollup: NonNullable<TaskRow["rollup"]> | null) => void;
  /** The category of the status of the milestone. */
  category: string | null | undefined;
  /** Read the task again. It refreshes the state and the counts. */
  reload: () => Promise<void>;
  onChanged: (task: TaskRow) => void;
  onTaskAdded?: () => void;
  onMarkDone: (() => Promise<void>) | null;
}

export function useMilestonePage(input: MilestonePageInput) {
  const { task, rollup, setRollup, reload } = input;
  const milestone: MilestoneRollup | null = isMilestoneRollup(rollup) ? rollup : null;
  const on = milestone !== null;
  const taskId = task.id;

  // The type control or "Make it a milestone" changes what this card is. The
  // roll-up is kept only when it is, or was, the one of a milestone. So with
  // the flag off nothing on the card changes.
  const typed = useRef({ id: taskId, type: task.type_id });
  useEffect(() => {
    const before = typed.current;
    typed.current = { id: taskId, type: task.type_id };
    if (before.id !== taskId || before.type === task.type_id) return;
    let live = true;
    void projectsApi
      .task(taskId)
      .then((row) => {
        if (live && (on || isMilestoneRollup(row.rollup))) setRollup(row.rollup ?? null);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [taskId, task.type_id, on, setRollup]);

  // An archived project opens read-only (`one_projects_app.md` §9b.6).
  const [archivedProject, setArchivedProject] = useState<string | null>(null);
  useEffect(() => {
    if (!on) return;
    let live = true;
    void projectsApi
      .node(task.project_id)
      .then((node) => {
        if (live) setArchivedProject(node?.archived_at ? task.project_id : null);
      })
      // The server still refuses a write, and its words show.
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [on, task.project_id]);
  const readOnly = Boolean(task.archived_at) || archivedProject === task.project_id;

  // ── The contract ──────────────────────────────────────────────────────────
  const [held, setHeld] = useState<ContractState>({
    taskId: "",
    status: "loading",
    snapshot: NOTHING,
  });
  const latest = useRef<ContractState>(held);
  const keep = useCallback((next: ContractState) => {
    latest.current = next;
    setHeld(next);
  }, []);
  const [retry, setRetry] = useState(0);
  // A read that started before a save must not undo it.
  const writes = useRef(0);

  useEffect(() => {
    if (!on) return;
    let live = true;
    const at = writes.current;
    void projectsApi
      .milestoneContract(taskId)
      .then((read) => {
        if (!live || at !== writes.current) return;
        keep({
          taskId,
          status: "ready",
          snapshot: { contract: read.epic_contract, version: read.version },
        });
      })
      .catch((err: unknown) => {
        if (!live || at !== writes.current) return;
        // 404: EPIC_CONTRACT_ORGS does not hold the org.
        const off = (err as { status?: number }).status === 404;
        keep({
          taskId,
          status: off ? "off" : "error",
          snapshot: NOTHING,
          error: off ? undefined : messageOf(err),
        });
      });
    return () => {
      live = false;
    };
  }, [on, taskId, task.updated_at, retry, keep]);

  const contract: ContractState =
    held.taskId === taskId ? held : { taskId, status: "loading", snapshot: NOTHING };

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

  // One save at a time, each on the answer of the one before it.
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const save = useCallback(
    (edit: ContractEdit): Promise<{ message: string | null; snapshot: ContractSnapshot }> => {
      const run = async () => {
        const from = latest.current.snapshot;
        writes.current += 1;
        const part: SavePart =
          edit.kind === "outcome" || edit.kind === "outOfScope" ? edit.kind : "checks";
        const shown = { taskId, part, phase: "running" as const, pending: false };
        if (fade.current) clearTimeout(fade.current);
        setMark(shown);
        // A fast save shows no "Saving…" at all.
        const slow = setTimeout(() => setMark({ ...shown, pending: true }), PENDING_DELAY_MS);
        const result = await saveEdit(
          {
            read: () => projectsApi.milestoneContract(taskId),
            write: (body, version) => projectsApi.saveMilestoneContract(taskId, body, version),
          },
          from,
          edit,
        );
        writes.current += 1;
        clearTimeout(slow);
        setMark(result.ok ? { ...shown, phase: "done" } : null);
        if (result.ok) {
          fade.current = setTimeout(() => setMark({ ...shown, phase: "idle" }), SAVED_MS);
        }
        if (latest.current.taskId === taskId) {
          keep({ taskId, status: "ready", snapshot: result.snapshot });
        }
        if (result.ok) await reload().catch(() => undefined);
        return { message: result.ok ? null : result.message, snapshot: result.snapshot };
      };
      const next = queue.current.then(run, run);
      queue.current = next;
      return next;
    },
    // `reload` is a new function on each render of the card, for one task.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [taskId, keep],
  );

  // ── The tasks ─────────────────────────────────────────────────────────────
  const [list, setList] = useState<{ taskId: string; rows: SubtaskRow[] | null; error?: string }>({
    taskId: "",
    rows: null,
  });
  const [listKey, setListKey] = useState(0);
  useEffect(() => {
    if (!on) return;
    let live = true;
    void projectsApi
      .relations(taskId)
      .then((read) => {
        if (live) setList({ taskId, rows: read.subtasks ?? [] });
      })
      .catch((err: unknown) => {
        if (live) setList({ taskId, rows: [], error: messageOf(err) });
      });
    return () => {
      live = false;
    };
  }, [on, taskId, task.updated_at, listKey]);

  if (!milestone) return null;
  return {
    ...input,
    milestone,
    readOnly,
    contract,
    retryContract: () => setRetry((n) => n + 1),
    mark: mark?.taskId === taskId ? mark : null,
    retryTasks: () => setListKey((n) => n + 1),
    save,
    tasks: list.taskId === taskId ? list.rows : null,
    tasksError: list.taskId === taskId ? list.error : undefined,
    /** A task of the milestone was added, moved or deleted. */
    tasksChanged: async () => {
      setListKey((n) => n + 1);
      await reload().catch(() => undefined);
      input.onTaskAdded?.();
    },
  };
}

export type MilestonePage = NonNullable<ReturnType<typeof useMilestonePage>>;

/** A refusal, under the field that it is about. */
function FieldError({ message }: { message: string }) {
  // A field at the foot of the card would keep its refusal out of sight.
  const box = useRef<HTMLParagraphElement | null>(null);
  useEffect(() => {
    box.current?.scrollIntoView({ block: "nearest" });
  }, [message]);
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
  const { task, milestone, readOnly, contract, reload, onChanged, onMarkDone, category } = page;
  const state = milestone.state;
  const accent = milestoneStateAccent(state?.code);
  const checks = checksText(contract.snapshot.contract?.acceptance ?? []);
  const taskUndo = useTaskUndo();
  const [adding, setAdding] = useState(false);
  const [dateError, setDateError] = useState<string | null>(null);
  const [marking, setMarking] = useState(false);
  const box = useRef<HTMLDivElement | null>(null);

  async function saveDate(day: string) {
    setDateError(null);
    const payload = { due_at: day ? dueInstantForDay(day) : null };
    try {
      const fresh = await projectsApi.patchTask(task.id, payload);
      onChanged(fresh);
      taskUndo.edited(task, payload, fresh, {
        label: `edited ${task.title}`,
        receipt: "Saved",
        after: reload,
      });
      await reload();
    } catch (err) {
      setDateError(`Could not save the date. ${messageOf(err)} Choose the date again.`);
    }
  }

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

  const day = task.due_at ? dueDayOf(task.due_at) : "";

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
        {/* The pill of the header's status. A `Badge` with a class of the
            accent loses its red and its blue to the Badge's own tone. */}
        {state ? (
          // The word of a state always shows whole. The chip cuts at 84 px.
          <StatusChip accent={accent} label={state.word} className="[&>span]:max-w-none" />
        ) : null}
        {/* "No tasks yet" says it already. */}
        {state?.code === "no_tasks" && milestone.hidden === 0 ? null : (
          <span className="text-xs text-muted-foreground" data-testid="milestone-progress">
            {progressText(milestone)}
          </span>
        )}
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
      {state?.line ? (
        <p className={`text-xs [overflow-wrap:anywhere] ${accent.text}`}>{state.line}</p>
      ) : null}
      <FieldCell label="Date" icon="CalendarClock">
        {readOnly ? (
          <span className={day ? "" : "text-muted-foreground"}>
            {day ? shortDate(day) : "No date"}
          </span>
        ) : day || adding ? (
          <Input
            type="date"
            inputSize="sm"
            aria-label="Date of the milestone"
            aria-invalid={dateError ? true : undefined}
            autoFocus={adding}
            value={day}
            onChange={(e) => void saveDate(e.target.value)}
            onBlur={() => setAdding(false)}
          />
        ) : (
          <Button variant="ghost" size="sm" icon="CalendarPlus" onClick={() => setAdding(true)}>
            Add a date
          </Button>
        )}
        {dateError ? <FieldError message={dateError} /> : null}
      </FieldCell>
    </div>
  );
}

// ── A text that saves itself ────────────────────────────────────────────────

/**
 * A field that saves when the member leaves it, as the description does.
 *
 * The draft keeps the saved text that it started from. After a refusal the
 * text stays, and only the Save button sends it again. So a focus that moves
 * away never writes over the change of another person.
 */
function useDraft(
  saved: string,
  send: (text: string, base: string) => Promise<{ message: string | null; next: string }>,
) {
  const [draft, setDraft] = useState<{ text: string; base: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const sent = useRef<string | null>(null);

  async function commit() {
    if (!draft || saving) return;
    if (draft.text.trim() === saved.trim()) {
      setDraft(null);
      setError(null);
      return;
    }
    setSaving(true);
    sent.current = draft.text;
    const { message, next } = await send(draft.text, draft.base);
    setSaving(false);
    setError(message);
    setDraft((now) => {
      if (!now) return now;
      if (message) return { text: now.text, base: next };
      // The member typed more while the save ran: keep the newer text.
      return now.text === sent.current ? null : { text: now.text, base: next };
    });
  }

  return {
    value: draft?.text ?? saved,
    error,
    saving,
    change: (text: string) => setDraft((now) => ({ text, base: now?.base ?? saved })),
    blur: () => {
      if (!error) void commit();
    },
    commit: () => void commit(),
    discard: () => {
      setDraft(null);
      setError(null);
    },
  };
}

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
}: {
  page: MilestonePage;
  kind: "outcome" | "outOfScope";
  label: string;
  placeholder: string;
  max: number;
  saved: string;
}) {
  const draft = useDraft(saved, async (text, base) => {
    const { message, snapshot } = await page.save({ kind, text, base });
    const contract = snapshot.contract;
    const next = (kind === "outcome" ? contract?.outcome : contract?.out_of_scope) ?? "";
    return { message, next };
  });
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

function Evidence({ page, check }: { page: MilestonePage; check: ContractCheck }) {
  const saved = check.evidence ?? "";
  const draft = useDraft(saved, async (text, base) => {
    const { message, snapshot } = await page.save({
      kind: "evidence",
      id: check.id,
      evidence: text,
      base,
    });
    const now = snapshot.contract?.acceptance.find((c) => c.id === check.id);
    return { message, next: now?.evidence ?? "" };
  });
  return (
    <div>
      <Input
        inputSize="sm"
        aria-label={`Evidence for ${check.text}`}
        aria-invalid={draft.error ? true : undefined}
        maxLength={MAX_EVIDENCE_CHARS}
        placeholder="What shows that it passed? (optional)"
        value={draft.value}
        onChange={(e) => draft.change(e.target.value)}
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

function Checks({ page }: { page: MilestonePage }) {
  const { readOnly, contract, save } = page;
  const checks = contract.snapshot.contract?.acceptance ?? [];
  const [text, setText] = useState("");
  const [addError, setAddError] = useState<string | null>(null);
  const [rowError, setRowError] = useState<{ id: string; message: string } | null>(null);
  const [asking, setAsking] = useState<ContractCheck | null>(null);
  const addBox = useRef<HTMLInputElement | null>(null);
  const adding = useRef(false);

  async function onRow(edit: ContractEdit & { id: string }) {
    setRowError(null);
    const { message } = await save(edit);
    if (message) setRowError({ id: edit.id, message });
  }

  async function add() {
    const value = text.trim();
    if (!value || adding.current) return;
    adding.current = true;
    setAddError(null);
    const { message } = await save({ kind: "addCheck", text: value });
    adding.current = false;
    if (message) setAddError(message);
    else setText((now) => (now.trim() === value ? "" : now));
  }

  async function remove(check: ContractCheck) {
    await onRow({ kind: "removeCheck", id: check.id });
    // The row and its button are gone.
    addBox.current?.focus();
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
          {checks.map((check) => (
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
                    onClick={() => void onRow({ kind: "tick", id: check.id, done: !check.done })}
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
                    onClick={() => setAsking(check)}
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
                    <Evidence page={page} check={check} />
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
        <div>
          <Input
            ref={addBox}
            icon="Plus"
            value={text}
            maxLength={MAX_CHECK_CHARS}
            placeholder="Add a check"
            aria-label="Add a check"
            aria-invalid={addError ? true : undefined}
            onChange={(e) => {
              setText(e.target.value);
              setAddError(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                void add();
              }
            }}
          />
          {addError ? <FieldError message={addError} /> : null}
        </div>
      )}
      <ConfirmDialog
        open={asking !== null}
        title="Remove this check?"
        subject={asking?.text}
        body={
          asking?.done || asking?.evidence
            ? "Its tick and its evidence go with it. This cannot be undone."
            : "The check leaves this milestone. This cannot be undone."
        }
        confirmLabel="Remove check"
        confirmVariant="destructive"
        icon="Trash2"
        onConfirm={() => {
          const check = asking;
          setAsking(null);
          if (check) void remove(check);
        }}
        onCancel={() => setAsking(null)}
      />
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
  const [title, setTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const adding = useRef(false);

  async function add() {
    const value = title.trim();
    if (!value || adding.current) return;
    adding.current = true;
    setError(null);
    try {
      await projectsApi.createTask({
        project_id: task.project_id,
        parent_task_id: task.id,
        title: value,
      });
      setTitle((now) => (now.trim() === value ? "" : now));
      await tasksChanged();
    } catch (err) {
      setError(`Could not add the task. ${messageOf(err)} Your text is still here.`);
    } finally {
      adding.current = false;
    }
  }

  return (
    <div className="space-y-2">
      {tasksError ? (
        <div>
          <FieldError message={`Could not read the tasks. ${tasksError}`} />
          <Button
            className="mt-1"
            variant="secondary"
            size="sm"
            icon="RefreshCw"
            onClick={page.retryTasks}
          >
            Try again
          </Button>
        </div>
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
      ) : readOnly ? (
        <p className="text-xs text-muted-foreground">No tasks.</p>
      ) : null}
      {readOnly ? null : (
        <div>
          <Input
            ref={addBox}
            icon="Plus"
            value={title}
            placeholder="Add a task"
            aria-label="Add a task"
            aria-invalid={error ? true : undefined}
            onChange={(e) => {
              setTitle(e.target.value);
              setError(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                void add();
              }
            }}
          />
          {error ? <FieldError message={error} /> : null}
        </div>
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
  const saved = contract.snapshot.contract;
  return (
    <>
      <CollapsibleSection label="Tasks" icon="ListChecks" count={page.tasks?.length ?? 0} keepMounted>
        <Tasks
          page={page}
          statuses={statuses}
          onOpenTask={onOpenTask}
          addBox={addBox}
        />
      </CollapsibleSection>

      {contract.status === "loading" ? (
        <SkeletonRows count={3} label="Loading the outcome and the checks" />
      ) : contract.status === "error" ? (
        <div>
          <FieldError message={`Could not read the outcome and the checks. ${contract.error}`} />
          <Button
            className="mt-1"
            variant="secondary"
            size="sm"
            icon="RefreshCw"
            onClick={retryContract}
          >
            Try again
          </Button>
        </div>
      ) : contract.status === "ready" ? (
        <>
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
              icon={more ? "ChevronDown" : "ChevronRight"}
              aria-expanded={more}
              onClick={() => setMore((v) => !v)}
            >
              More details
            </Button>
            {/* Mounted while closed, so a half-written text survives. */}
            <div className="mt-1 space-y-1" hidden={!more}>
              <p className="text-xs text-muted-foreground">Not included</p>
              <ContractText
                page={page}
                kind="outOfScope"
                label="Not included"
                placeholder="What this milestone does not cover."
                max={MAX_OUT_OF_SCOPE_CHARS}
                saved={saved?.out_of_scope ?? ""}
              />
              <Mark page={page} part="outOfScope" />
            </div>
          </div>
        </>
      ) : null}
    </>
  );
}
