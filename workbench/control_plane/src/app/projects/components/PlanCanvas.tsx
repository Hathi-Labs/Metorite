"use client";

/**
 * The Plan tab (WS-39 EM-4, `project_management_app.md` §13.10.6).
 *
 * One question: what do we reach, and by when? The milestones come by date with
 * the ones with no date after them, as the gateway orders them. "Other tasks"
 * comes last. A milestone that a person closed folds under "Closed".
 *
 * The gateway computes each number and each state. This file only draws them.
 * A change from the task card drops the cached reads, so the tab reads again.
 */
import { useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import { ControlLink } from "@/components/ControlLink";
import { QuickAdd } from "@/components/QuickAdd";
import { TaskMeta } from "@/components/TaskMeta";
import { useToast } from "@/components/ui/Toast";
import Badge, { BADGE_SHAPE } from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import ProgressBar from "@/components/ui/ProgressBar";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { MILESTONE_STATES, milestoneStateAccent } from "@/lib/statusAccent";
import { useCachedResource } from "@/lib/useCachedResource";

import { type PlanMilestone, type PlanRead, type PlanTaskRef, projectsApi, projectsKey } from "../lib/api";
import { taskMeta } from "@/lib/taskCard";

import { taskDeepLink } from "../lib/card";
import {
  MILESTONE_LINE,
  OTHER_TASKS_LINE,
  progressPercent,
  progressText,
  splitMilestones,
  subProjectName,
  walkPlanPages,
} from "../lib/planView";
import { isResolved } from "../lib/relations";
import { laneFor } from "../lib/taskMenu";
import type { PutTask } from "./PutInMilestoneDialog";
import { usePlanRead } from "./usePlanRead";
import { useSubtaskComplete } from "./useSubtaskComplete";
import { useTaskUndo } from "./useTaskUndo";

/** A day as the member reads it: "15 Jan", with the year when it is not this one. */
export function planDay(iso: string): string {
  const at = new Date(iso);
  const sameYear = at.getFullYear() === new Date().getFullYear();
  return at.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    ...(sameYear ? {} : { year: "numeric" }),
  });
}

/** One row of a task: the tick, the title, the date. */
function Row({
  id,
  title,
  done,
  due,
  subtasks,
  readOnly,
  busy,
  onTick,
  onOpen,
  onPut,
}: {
  id: string;
  title: string;
  done: boolean;
  due: string | null;
  subtasks?: { done: number; total: number };
  readOnly: boolean;
  busy: boolean;
  onTick: () => void;
  onOpen: (id: string) => void;
  onPut?: () => void;
}) {
  // The same chips as a board card: the date, and "1/3" for its subtasks.
  const chips = taskMeta({ dueAt: due, completedAt: done ? due : null, subtasks })
    .filter((c) => c.key === "due" || c.key === "subtasks");
  return (
    <li
      className="flex min-h-9 items-center gap-2 border-b border-border px-2 py-1 last:border-0 hover:bg-muted"
      data-plan-task={title}
      data-task-row={id}
    >
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label={done ? `Reopen ${title}` : `Mark ${title} done`}
        aria-pressed={done}
        disabled={readOnly || busy}
        onClick={onTick}
        className="shrink-0"
      >
        <span
          className={`flex h-4 w-4 items-center justify-center rounded-full border-2 ${
            done ? "border-success bg-success/15 text-success" : "border-border text-transparent"
          }`}
        >
          <Icon name="Check" size={10} strokeWidth={3} aria-hidden />
        </span>
      </Button>
      <span
        className={`min-w-0 flex-1 text-sm text-foreground [overflow-wrap:anywhere] ${
          done ? "line-through opacity-60" : ""
        }`}
      >
        <ControlLink href={taskDeepLink({ id })} onActivate={() => onOpen(id)}>
          {title}
        </ControlLink>
      </span>
      {onPut && !readOnly ? (
        <Button
          variant="ghost"
          size="sm"
          icon="Diamond"
          aria-label={`Put in a milestone: ${title}`}
          title="Put in a milestone"
          onClick={onPut}
          className="shrink-0"
        >
          <span className="hidden sm:inline">Put in a milestone</span>
        </Button>
      ) : null}
      <span className="shrink-0">
        <span className="flex items-center gap-1">
          {chips.length ? <TaskMeta chips={chips} /> : null}
          {due ? null : <span className="text-[11px] text-muted-foreground">No date</span>}
        </span>
      </span>
    </li>
  );
}

/**
 * The tick of a task, through the same door as each other tick. Each row is
 * busy by itself. The writes run one after the other, because the question
 * about open subtasks holds one caller at a time.
 */
export function useTick(after: () => void) {
  const toast = useToast();
  const taskUndo = useTaskUndo();
  const subtasks = useSubtaskComplete();
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set());
  const held = useRef(new Set<string>());
  const queue = useRef<Promise<void>>(Promise.resolve());
  const write = async (id: string, done: boolean) => {
    try {
      const task = await projectsApi.task(id);
      const lanes = (await projectsApi.statuses(task.project_id)).rows;
      const target = laneFor(lanes, done ? "open" : "closed");
      if (!target) {
        toast.show({ variant: "error", title: "This project has no status to move the task to." });
        return;
      }
      // D-PM-38: a single task read carries no subtask count, so the relations
      // give it, as the card and its menu do. A failed read stops the tick.
      let openCount: number | undefined;
      if (!done) {
        const { progress } = await projectsApi.relations(id);
        openCount = Math.max(0, (progress?.total ?? 0) - (progress?.done ?? 0));
      }
      if ((await subtasks.changeStatus(task, target.id, lanes, after, openCount)) === null) {
        const patch = { status_id: target.id };
        const fresh = await projectsApi.patchTask(id, patch);
        taskUndo.edited(task, patch, fresh, {
          label: `${done ? "reopened" : "completed"} ${task.title}`,
          receipt: done ? "Reopened" : "Done",
          after,
        });
        after();
      }
    } catch (err) {
      toast.show({ variant: "error", title: String((err as Error).message) });
    } finally {
      held.current.delete(id);
      setBusy(new Set(held.current));
    }
  };
  const tick = (id: string, done: boolean): Promise<void> => {
    if (held.current.has(id)) return queue.current;
    held.current.add(id);
    setBusy(new Set(held.current));
    queue.current = queue.current.then(() => write(id, done));
    return queue.current;
  };
  return { tick, busy, dialog: subtasks.dialog };
}

type Tick = ReturnType<typeof useTick>;

function ReadFailed({ text, onRetry }: { text: string; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-2 px-3 py-2 text-xs text-destructive">
      <span>{text}</span>
      <Button size="sm" variant="secondary" icon="RefreshCw" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

/**
 * The pages of "Other tasks" after the first one. A new first page reads them
 * again, so a tick or a return to the window keeps them on screen.
 */
export function useMorePlanPages(projectId: string, plan: PlanRead | null) {
  const pages = useRef(0);
  const [extra, setExtra] = useState<{ rows: PlanTaskRef[]; next: string | null } | null>(null);
  const [loading, setLoading] = useState(false);
  const toast = useToast();
  const readPage = (cursor: string | null) => projectsApi.projectPlan(projectId, cursor);
  // "Load more" and the walk run one after the other, so neither overwrites.
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const asking = useRef(false);
  const shown = useRef<{ rows: PlanTaskRef[]; next: string | null } | null>(null);
  const keep = (value: { rows: PlanTaskRef[]; next: string | null }) => {
    shown.current = value;
    setExtra(value);
  };
  const inTurn = (job: () => Promise<void>) => {
    queue.current = queue.current.then(job, job);
    return queue.current;
  };

  useEffect(() => {
    if (!plan || (!pages.current && !asking.current)) return;
    let live = true;
    void inTurn(async () => {
      if (!live || !pages.current) return;
      const read = await walkPlanPages(readPage, plan.next_cursor, pages.current);
      if (live) keep(read);
      // The rows on screen stay. The next read of the plan tries again.
    }).catch(() => undefined);
    return () => {
      live = false;
    };
    // `readPage` follows `projectId`, and a new project mounts a new canvas.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plan]);

  const next = extra ? extra.next : (plan?.next_cursor ?? null);
  const first = new Set((plan?.tasks ?? []).map((t) => t.id));
  const rows = [...(plan?.tasks ?? []), ...(extra?.rows ?? []).filter((t) => !first.has(t.id))];

  const loadMore = async () => {
    if (!next || asking.current) return;
    asking.current = true;
    setLoading(true);
    await inTurn(async () => {
      try {
        const from = shown.current ? shown.current.next : next;
        if (!from) return;
        const page = await readPage(from);
        pages.current += 1;
        keep({ rows: [...(shown.current?.rows ?? []), ...page.tasks], next: page.next_cursor });
      } catch (err) {
        toast.show({ variant: "error", title: String((err as Error).message) });
      }
    });
    asking.current = false;
    setLoading(false);
  };

  return { rows, next, loading, loadMore };
}

/** The header and the tasks of one milestone. */
function Milestone({
  milestone: m,
  projectId,
  readOnly,
  archived,
  tick,
  onOpen,
}: {
  milestone: PlanMilestone;
  projectId: string;
  readOnly: boolean;
  /** An archived project: the read hides its tasks unless it asks for them. */
  archived: boolean;
  tick: Tick;
  onOpen: (id: string) => void;
}) {
  const tasks = useCachedResource(
    projectsKey("plan-tasks", { parent: m.id, archived }),
    () => projectsApi.tasks({
      parent_task_id: m.id, page_size: 100, include_archived: archived || undefined,
    }),
  );
  const lanes = useCachedResource(
    projectsKey(`plan-lanes/${m.project_id}`),
    () => projectsApi.statuses(m.project_id),
  );
  // That read also brings the tasks that a person archived one by one. The
  // count of the header leaves them out, so the rows do too.
  const found = tasks.data?.rows ?? [];
  const rows = found.filter((task) => !task.archived_at);
  const total = (tasks.data?.total ?? 0) - (found.length - rows.length);
  // The read holds one page. In an archived project the rest can hold tasks
  // that a person archived, so there the card claims no total.
  const cut = (tasks.data?.total ?? 0) > found.length;
  // With no lanes the app does not know which task is done, so no tick works.
  const lanesKnown = Boolean(lanes.data);
  const lane = new Map((lanes.data?.rows ?? []).map((s) => [s.id, s.category]));
  const state = m.state;
  const accent = milestoneStateAccent(state?.code);
  const icon = state ? MILESTONE_STATES[state.code]?.icon : undefined;
  const sub = subProjectName(m, projectId);
  const titleId = `milestone-${m.id}`;
  return (
    <section aria-labelledby={titleId} data-milestone={m.title} className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 px-1">
        {/* One box: the diamond never wraps away from its name. */}
        <div className="flex min-w-0 items-center gap-2">
          <Icon name="Diamond" className={`h-4 w-4 shrink-0 ${state ? accent.text : "text-muted-foreground"}`} aria-hidden />
          <h3 id={titleId} className="min-w-0 text-sm font-semibold text-foreground [overflow-wrap:anywhere]">
            <ControlLink href={taskDeepLink({ id: m.id })} onActivate={() => onOpen(m.id)}>
              {m.title}
            </ControlLink>
          </h3>
        </div>
        <span className="shrink-0 text-xs text-muted-foreground">{m.due_at ? planDay(m.due_at) : "No date"}</span>
        {state ? (
          // A span, not a `Badge`: a state takes its hue from `statusAccent`,
          // and a Badge tone has no violet. A class on a Badge loses to the tone.
          <span
            className={`${BADGE_SHAPE} px-1.5 py-0.5 text-[10px] font-medium glass:rounded-full glass:px-2.5 glass:text-footnote ${accent.chip}`}
            data-state={state.code}
          >
            <Icon name={icon ?? "CircleDashed"} size={11} aria-hidden />
            {state.word}
          </span>
        ) : null}
        {sub ? (
          <Badge size="sm" icon="FolderKanban">
            {sub}
          </Badge>
        ) : null}
        <div className="ml-auto flex shrink-0 items-center gap-2">
          <div className="hidden w-24 sm:block">
            <ProgressBar percent={progressPercent(m)} label={`Progress of ${m.title}`} size="sm" caption={false} />
          </div>
          <span className="text-xs text-muted-foreground">{progressText(m)}</span>
        </div>
      </div>
      {state?.line ? (
        <p className={`px-1 text-xs [overflow-wrap:anywhere] ${accent.text}`}>{state.line}</p>
      ) : null}
      <div className="overflow-hidden rounded-lg border border-border bg-card">
        {!tasks.data && tasks.error ? (
          <ReadFailed text={`Could not read the tasks. ${tasks.error}`} onRetry={tasks.refresh} />
        ) : !tasks.data || (!lanes.data && !lanes.error) ? (
          <SkeletonRows count={2} label={`Loading the tasks of ${m.title}`} className="p-2" />
        ) : (
          <ul>
            {rows.map((task) => {
              const done = isResolved(lane.get(task.status_id));
              return (
                <Row
                  key={task.id}
                  id={task.id}
                  title={task.title}
                  done={done}
                  due={task.due_at ?? null}
                  subtasks={task.subtasks}
                  readOnly={readOnly || !lanesKnown}
                  busy={tick.busy.has(task.id)}
                  onTick={() => void tick.tick(task.id, done)}
                  onOpen={onOpen}
                />
              );
            })}
          </ul>
        )}
        {!lanes.data && lanes.error ? (
          <ReadFailed
            text={`Could not read the statuses, so you cannot tick a task here. ${lanes.error}`}
            onRetry={lanes.refresh}
          />
        ) : null}
        {cut ? (
          <p className="px-3 py-2 text-xs text-muted-foreground" data-more-tasks="">
            {archived
              ? "There can be more tasks. Open the milestone to see them."
              : `Showing ${rows.length} of ${total} tasks. Open the milestone to see the others.`}
          </p>
        ) : null}
        {readOnly ? (
          rows.length === 0 && tasks.data && !cut ? (
            <p className="px-3 py-2 text-xs text-muted-foreground">No tasks.</p>
          ) : null
        ) : (
          <div className="px-1.5 py-1">
            <QuickAdd
              label={`Add a task to ${m.title}`}
              triggerLabel="Add a task"
              onAdd={async (title) => {
                // The task goes into the project of the milestone, which can be a sub-project.
                await projectsApi.createTask({ project_id: m.project_id, title, parent_task_id: m.id });
              }}
            />
          </div>
        )}
      </div>
    </section>
  );
}

export function PlanCanvas({
  projectId,
  projectName,
  archived,
  onOpenTask,
  onNewMilestone,
  onMira,
  onPut,
}: {
  projectId: string;
  projectName: (id: string) => string;
  archived: boolean;
  onOpenTask: (id: string) => void;
  onNewMilestone: () => void;
  onMira?: () => void;
  onPut: (tasks: PutTask[]) => void;
}) {
  const read = usePlanRead(projectId);
  const plan = read.data?.on ? read.data.plan : null;
  const readOnly = archived || Boolean(plan?.archived);
  const [closedOpen, setClosedOpen] = useState(false);
  const more = useMorePlanPages(projectId, plan);
  const tick = useTick(() => void read.refresh());

  if (!plan) {
    if (read.error) {
      return (
        <div className="p-4 text-sm text-muted-foreground" role="alert">
          <p>Could not read the plan. {read.error}</p>
          <Button size="sm" variant="secondary" icon="RefreshCw" className="mt-2" onClick={() => void read.refresh()}>
            Try again
          </Button>
        </div>
      );
    }
    return <SkeletonRows count={6} label="Loading the plan" className="p-4" />;
  }

  const { open, closed } = splitMilestones(plan.milestones);
  const others = more.rows;
  const empty = plan.milestones.length === 0;

  return (
    <div className="space-y-5 p-3 pb-24 sm:p-4 sm:pb-24" data-plan="">
      {tick.dialog}
      {empty ? (
        <div className="mx-auto flex max-w-sm flex-col items-center gap-3 py-8 text-center">
          <Icon name="Diamond" className="h-6 w-6 text-muted-foreground" aria-hidden />
          <h2 className="text-base font-semibold text-foreground">No milestones yet</h2>
          <p className="text-sm text-muted-foreground">{MILESTONE_LINE}</p>
          {readOnly ? null : (
            <div className="flex flex-wrap items-center justify-center gap-2">
              <Button size="sm" variant="secondary" icon="Plus" onClick={onNewMilestone}>
                New milestone
              </Button>
              {onMira ? (
                <Button size="sm" variant="secondary" icon="Sparkles" onClick={onMira}>
                  Set it up with Mira
                </Button>
              ) : null}
            </div>
          )}
        </div>
      ) : null}

      {open.map((m) => (
        <Milestone key={m.id} milestone={m} projectId={projectId} readOnly={readOnly} archived={readOnly} tick={tick} onOpen={onOpenTask} />
      ))}

      {!empty && !readOnly ? (
        <Button
          variant="ghost"
          size="sm"
          icon="Plus"
          layout="flex w-full items-center gap-1 text-left"
          className="border border-dashed border-border px-3 py-2 text-muted-foreground"
          onClick={onNewMilestone}
          data-add-milestone=""
        >
          Add a milestone
        </Button>
      ) : null}
      {plan.milestones_hidden > 0 ? (
        <p className="px-1 text-xs text-muted-foreground">
          {plan.milestones_hidden === 1
            ? "1 milestone that you cannot see."
            : `${plan.milestones_hidden} milestones that you cannot see.`}
        </p>
      ) : null}

      {closed.length ? (
        <div className="space-y-3">
          <Button
            variant="ghost"
            size="sm"
            icon={closedOpen ? "ChevronDown" : "ChevronRight"}
            aria-expanded={closedOpen}
            onClick={() => setClosedOpen((v) => !v)}
          >
            Closed ({closed.length})
          </Button>
          {closedOpen
            ? closed.map((m) => (
                <Milestone key={m.id} milestone={m} projectId={projectId} readOnly={readOnly} archived={readOnly} tick={tick} onOpen={onOpenTask} />
              ))
            : null}
        </div>
      ) : null}

      {others.length || plan.tasks_hidden > 0 ? (
        <section aria-labelledby="plan-other" className="space-y-1.5">
          <div className="flex flex-wrap items-baseline gap-x-2 px-1">
            <h3 id="plan-other" className="text-sm font-semibold text-foreground">
              Other tasks
            </h3>
            <span className="text-xs text-muted-foreground">{OTHER_TASKS_LINE}</span>
          </div>
          <div className="overflow-hidden rounded-lg border border-border bg-card">
            <ul>
              {others.map((task) => {
                const done = isResolved(task.category ?? undefined);
                return (
                  <Row
                    key={task.id}
                    id={task.id}
                    title={
                      task.project_id === projectId
                        ? task.title
                        : `${task.title} (${projectName(task.project_id)})`
                    }
                    done={done}
                    due={task.due_at}
                    readOnly={readOnly}
                    busy={tick.busy.has(task.id)}
                    onTick={() => void tick.tick(task.id, done)}
                    onOpen={onOpenTask}
                    onPut={() =>
                      onPut([
                        {
                          id: task.id,
                          title: task.title,
                          project_id: task.project_id,
                          parent_task_id: null,
                          parent: null,
                        },
                      ])
                    }
                  />
                );
              })}
            </ul>
          </div>
          {more.next ? (
            <Button size="sm" variant="secondary" loading={more.loading} onClick={() => void more.loadMore()}>
              Load more tasks
            </Button>
          ) : null}
          {plan.tasks_hidden > 0 ? (
            <p className="px-1 text-xs text-muted-foreground">
              {plan.tasks_hidden === 1 ? "1 task that you cannot see." : `${plan.tasks_hidden} tasks that you cannot see.`}
            </p>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}

export default PlanCanvas;
