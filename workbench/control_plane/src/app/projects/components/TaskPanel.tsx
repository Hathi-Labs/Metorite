"use client";

/**
 * Projects · the task detail panel — the HOST of the shared task body.
 *
 * ## Composition (S5, then S6e)
 *
 * The standing ruling on the two task surfaces is "Projects is canonical,
 * Tasks conforms". This surface was the exception in S5 — its grammar was
 * taken from `/tasks`' `ItemDetail` (a header carrying the chip row and the
 * title, a grouped details block of bordered field cells, then discrete
 * labelled sections), because that was the designed one.
 *
 * **S6e (my_tasks_cutover.md §4.8 point 3) went one step further: the field
 * blocks are now ONE component, `TaskBody`, and this file is a host.** It
 * draws the header — the task ref, the copy-link, the width stops, the
 * close, the title and the chip row — and everything under the header is
 * `TaskBody`: status, priority, assignees, due and start dates, the
 * estimate and time spent, the watch toggle, description, tags, custom
 * fields, links and subtasks, files, and the discussion with its composer.
 * D77 moved the watch toggle out of this header into the body, so My Tasks
 * can watch a task too. `ItemDetail` in My Tasks hosts the same
 * body under its own header and its overlay strip, so a member meets the
 * same fields in the same order in both apps. Neither host writes a field
 * block of its own.
 *
 * Everything Projects has and Tasks does not is IN the body, so both hosts
 * have it: the ref, tags, relations and links, watchers, recurrence, custom
 * fields, attachments, the activity timeline and comments. Nothing
 * Tasks-only is here either — context, energy and the founder priority
 * matrix live on `pm_task_personal` and are My Tasks' strip. The one
 * exception is the VIEWER's own disposition chip (§4.8 point 4): under the
 * lens the header says what I filed this task as in My Tasks, and nothing
 * about anybody else's overlay, because the route it reads resolves the
 * caller from the session.
 *
 * ⚠️ **The SURFACE decides the column count, never the viewport.** `mode`
 * is this panel's OWN width stop: at `full` (max-w-3xl, 768px) the body's
 * sections pair up, and at Peek (320px) and Side (`max-w-sm`, 384px) they do not.
 * `/tasks`' detail takes the same decision through its `focused` flag.
 *
 * ## Peek → side → full (WS-27ab item 1)
 *
 * The width is a per-user preference with three stops, owned by
 * `lib/panelMode.ts` — this file renders the switch and asks the page to
 * store the choice. Only the class on the `<aside>` and, at `full`, where
 * the page mounts it, differ between the three.
 *
 * **Escape gives the keyboard back.** Closing returns focus to whatever was
 * focused when the panel opened — on the board and the list that is the
 * `tabIndex={0}` canvas holding WS-27y's cursor.
 */

import Button from "@/components/ui/Button";
import { useStartFocus } from "@/app/tasks/lib/focusStart";
import Badge from "@/components/ui/Badge";
import { useToast } from "@/components/ui/Toast";
import { StatusChip } from "@/components/StatusChip";
import { EditableTaskTitle, TaskHeaderRow, type TaskWhere } from "@/components/TaskPanelHeader";
import { shouldIntercept, taskOfPlainLink } from "@/lib/controlLink";
import { type ReactNode, useEffect, useState } from "react";

import { lensMyOverlay } from "@/app/tasks/lib/lens";
import { filedByMe, focusPatch, lensPatchItem, overlayOf } from "@/app/tasks/lib/lens";
import { MyFocusRow } from "./MyFocusRow";
import { AgentPill } from "./AgentPill";
import {
  type FieldRow,
  type StatusRow,
  type TagRow,
  type TaskRow,
  projectsApi,
} from "../lib/api";
import { taskDeepLink, taskRef } from "../lib/card";
import { PANEL_WIDTH_CLASS, type PanelMode, panelEscape } from "../lib/panelMode";
import { TaskBody, resolveStatus } from "./TaskBody";
import { useTaskUndo } from "./useTaskUndo";
import { MineDispositionStrip } from "./MineDispositionStrip";
import { MyWorkStrip } from "./MyWorkStrip";
import { TaskCardMenu } from "./TaskCardMenu";
import { myWorkEnabled, pickMine, showMyWorkStrip, statusDrifted } from "../lib/myWork";
import { useTaskStore } from "@/app/tasks/lib/taskStore";
import { shortDispositionWord } from "@/app/tasks/lib/viewTitles";
import { useAccess } from "@/components/AccessProvider";
import { taskRefResolverFor } from "@/lib/taskRefs";

interface Props {
  /** WS-AP AP-9a — see `TaskBody`. The page owns the move card and the key `W`. */
  personalTask?: boolean;
  onMoveToProject?: () => void;
  /** EM-3 — open the milestone picker for this task. */
  onPutInMilestone?: () => void;
  /** WS-39 EM-3. A new number reads the card again (`TaskBody.reread`). */
  reread?: number;
  waitRequest?: number;
  /** AP-9c: the decision block took request `n`. The page drops it. */
  onWaitTaken?: (n: number) => void;
  task: TaskRow;
  statuses: StatusRow[];
  onClose: () => void;
  onChanged: (task: TaskRow) => void;
  /**
   * Fired when this panel adds a row the surrounding list does not know about.
   * `onChanged` merges one task; a new subtask is a task the board has never
   * seen, so it needs a real reload rather than a merge.
   */
  onTaskAdded?: () => void;
  /**
   * Task 7308: the member deleted THIS task from the card's menu. The host
   * closes the card, or goes back to the card before it, and reads its list
   * again. Without it, the panel closes and calls `onTaskAdded`.
   */
  onTaskDeleted?: (taskId: string) => void;
  /**
   * WS-27l — the project's custom field definitions. Passed in rather than
   * fetched here: they belong to the root project, the page already holds them
   * for the selected node, and re-fetching per panel open would be a request
   * per click for data that does not change between clicks.
   */
  fields?: FieldRow[];
  /** WS-27m — the project's registered tags, for the picker's suggestions. */
  tags?: TagRow[];
  /**
   * WS-27p — open another task by id, for a subtask or a linked task. The page
   * owns it because opening one has to resolve ITS project's statuses, which is
   * a decision the panel does not have the tree to make.
   */
  onOpenTask?: (taskId: string) => void;
  /**
   * Task 7023 — a plain click on a task link INSIDE the panel: a `#123` pill
   * in the title, the description or a comment, and a written in-app link.
   * Absent, the link navigates as it does everywhere else.
   */
  onTaskLink?: (taskId: string) => void;
  /**
   * WS-27ab — how much room the panel takes. The page owns it because the page
   * decides where a `full` panel is MOUNTED (over the board rather than docked
   * beside it) and because the choice is persisted per user, which is a page
   * concern, not a per-task one.
   */
  mode?: PanelMode;
  /**
   * Absent means "no escalation control here" — the phone branch, where the
   * panel already IS the screen and three width buttons would be a lie.
   */
  onMode?: (next: PanelMode) => void;
  /** See TaskBoard's prop of the same name. */
  personLabels?: ReadonlyMap<string, string>;
  /** WS-55 EA-13d (EA3-50) — the viewer, so the pill reads "Needs you" to the run's member. */
  me?: string;
  /**
   * Addresses this panel has seen that the board may not have.
   *
   * A comment's author is very often not an assignee, and `personLabels` is
   * built from assignees. Without this the byline over somebody's own words
   * is the local part of their email.
   */
  onPeopleSeen?: (who: string[]) => void;
  /**
   * Where the task lives, from its space down to its project. The page owns
   * it because the page holds the tree, and opening a crumb selects a node.
   */
  where?: TaskWhere;
  /**
   * WS-64 OP-2b (`one_projects_app.md` §4.3) — the panel was opened from a My
   * work view. The overlay strip then sits above the fields. In a company view
   * it shows only when I hold an overlay row.
   */
  myWork?: boolean;
  /**
   * WS-64 OP-11 fix round, item 9: the panel opened from My tasks. Its strip
   * then writes to the server (`MineDispositionStrip`), never the store, so
   * the My tasks rows move to the new chip after a pick.
   */
  serverOverlay?: boolean;
  /**
   * PK-1 — the host's own icon buttons in the header, before the expand and
   * the close (`TaskHeaderRow`'s `actions`). My Day puts "Open in Projects"
   * here. The Projects page passes none.
   */
  actions?: ReactNode;
  /** Task 7022: the way back after a jump from inside the panel. */
  back?: { label: string; onBack: () => void };
}

/** The viewer's own overlay on this task, or null when they hold none. */
type MyOverlay = Awaited<ReturnType<typeof lensMyOverlay>>;

export function TaskPanel({
  task,
  statuses,
  onClose,
  onChanged: hostChanged,
  onTaskAdded,
  onTaskDeleted,
  fields = [],
  tags = [],
  onOpenTask,
  onTaskLink,
  mode = "side",
  onMode,
  personLabels,
  me,
  onPeopleSeen,
  where,
  myWork = false,
  serverOverlay = false,
  personalTask,
  onMoveToProject,
  onPutInMilestone,
  reread,
  waitRequest,
  onWaitTaken,
  actions,
  back,
}: Props) {
  // The answer of a write carries no `can_delete`, and a missing flag reads as
  // "may delete". So the card keeps the one that its read gave (task 7308).
  const onChanged = (fresh: TaskRow) =>
    hostChanged(
      fresh.id === task.id && fresh.can_delete === undefined && task.can_delete !== undefined
        ? { ...fresh, can_delete: task.can_delete }
        : fresh,
    );
  // A copied link names this organization, so it opens in the right account.
  const orgId = useAccess().access.organization?.id ?? null;
  /**
   * Two columns, decided by the SURFACE rather than the viewport. `full` is
   * `max-w-3xl` (768px), the first stop with room for two readable columns.
   */
  const twoColumn = mode === "full";

  const toast = useToast();
  const startFocus = useStartFocus();
  const taskUndo = useTaskUndo();
  // S6e — the way back (§4.8 point 4): what I filed this task as in My
  // Tasks. Null with the lens off, and null when I hold no overlay row.
  const [mine, setMine] = useState<MyOverlay>(null);
  // SW-121e3: nobody can answer the open question of the run, for the pill.
  // It lives here and not in the task row, so a save of the row keeps it.
  const [gone, setGone] = useState<{ id: string; gone: boolean }>({ id: "", gone: false });
  // FORGE-10c: the run panel says that the agent stopped before it finished.
  const [stopped, setStopped] = useState<{ id: string; stopped: boolean }>({ id: "", stopped: false });
  // FORGE-4c-2: the run panel says that the machine of the agent is silent.
  const [silent, setSilent] = useState<{ id: string; silent: boolean }>({ id: "", silent: false });
  const [taken, setTaken] = useState<{ id: string; taken: boolean }>({ id: "", taken: false });
  const { current: currentStatus, tone: statusTone } = resolveStatus(task, statuses);
  // OP-2b — the store's row for this task, when the one task store holds it.
  // The strip writes through the store, so the My work list moves with it.
  const stored = useTaskStore((s) => s.items.find((i) => i.id === task.id));
  // Fix round 1 — the flag gates both. The store is a singleton that a
  // `/tasks` visit hydrates, so holding the task proves nothing here.
  const enabled = myWorkEnabled();
  // A board task that I removed still exists. A host that does not know the
  // task's home (the My Day peek) passes nothing, and the state reads "Removed".
  const place = personalTask === undefined ? "unknown" : personalTask ? "mine" : "board";
  const strip = showMyWorkStrip({
    enabled,
    stored: !!stored,
    myWork,
    filedByMe: filedByMe(mine),
    serverOverlay,
  }) ? (
    <MyWorkStrip taskId={task.id} place={place} />
  ) : null;
  // WS-64 OP-11 — opened from My tasks, the store does not hold the task (My
  // tasks runs no hydrate). The same row then writes to the server, and the
  // page reads the task again, so the My tasks rows follow the new chip.
  const serverStrip =
    !strip && enabled && myWork && mine ? (
      <MineDispositionStrip
        disposition={mine.disposition}
        place={place}
        onPick={(next) => {
          setMine((m) => (m ? { ...m, disposition: next, isTriaged: true } : m));
          void lensPatchItem(task.id, { disposition: next })
            .then((item) => {
              setMine(overlayOf(item));
              return projectsApi.task(task.id);
            })
            .then((fresh) => onChanged(fresh))
            .catch((err: unknown) => {
              // Say so, then show what the server holds (item 9).
              toast.show({
                variant: "error",
                title: `Could not change the disposition. ${String((err as Error).message)}`,
              });
              void lensMyOverlay(task.id).then(setMine);
            });
        }}
      />
    ) : null;
  const shownMine = pickMine({
    myWork,
    serverOverlay,
    enabled,
    stored,
    mine,
    fromStore: () => overlayOf(stored!),
  });
  // A strip write can move the status. The store learns the new one from the
  // server's answer, and the panel's task is read again so its badge follows.
  const drifted = strip !== null && statusDrifted(stored, task.status_id);
  useEffect(() => {
    if (!drifted) return;
    let live = true;
    void projectsApi
      .task(task.id)
      .then((fresh) => {
        if (live) onChanged(fresh);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [drifted, stored?.statusId, task.id]);

  /**
   * WS-27ab — hand the keyboard back on close.
   *
   * Captured on MOUNT, not per task: opening a linked task from inside the
   * panel must still return to the row on the board that started the trail.
   * `document.contains` is the guard that matters: the board reloads while a
   * panel is open, and focusing a detached node silently moves focus to
   * `<body>`, which is the state this exists to avoid.
   */
  useEffect(() => {
    const opener = typeof document === "undefined" ? null : document.activeElement;
    return () => {
      if (
        opener instanceof HTMLElement &&
        opener !== document.body &&
        document.contains(opener)
      )
        opener.focus();
    };
  }, []);

  useEffect(() => {
    let live = true;
    // The rule below wants this derived from `task.id` during render. It
    // cannot be: the read writes it too.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setMine(null);
    void lensMyOverlay(task.id).then((got) => {
      if (live) setMine(got);
    });
    return () => {
      live = false;
    };
  }, [task.id]);

  /**
   * The title, renamed in place — the way My Tasks does it, and through the
   * write the board's own inline rename uses (`patchTask` with `title`). No
   * new endpoint. A failure says so and leaves the old title on screen.
   */
  async function rename(title: string) {
    try {
      const prior = task;
      const fresh = await projectsApi.patchTask(task.id, { title });
      onChanged(fresh);
      // UNDO-1 — a rename can be taken back.
      taskUndo.edited(prior, { title }, fresh, {
        label: `renamed ${prior.title}`,
        receipt: "Task renamed",
        after: async () => onChanged(await projectsApi.task(prior.id)),
      });
    } catch {
      toast.show({
        key: `projects:task-title:${task.id}`,
        variant: "error",
        title: "Couldn't rename the task",
      });
    }
  }

  return (
    // `bg-background` under a `bg-card` header, which is ItemDetail's
    // arrangement and the reason the field cells below read as cards at all.
    // ⚠️ The root must stay an `<aside>`: `projects/page.tsx`'s phone branch
    // lifts the width cap with `[&>aside]:max-w-none`, and the `full` overlay
    // rounds its corners the same way. In glass it is one opaque card
    // surface: it lies over the board, and the board's text must not show
    // through (owner, 2026-11-01).
    <aside
      className={`flex h-full w-full ${PANEL_WIDTH_CLASS[mode]} flex-col border-l border-border bg-background glass:bg-card`}
      // Before the link's own handler, which would push the route and lose
      // the way back. One place, so each link of the panel does the same. A
      // modified click still opens a new tab, and a control inside a link
      // keeps its own click.
      onClickCapture={(event) => {
        if (!onTaskLink || !shouldIntercept(event)) return;
        const hit = (event.target as HTMLElement | null)?.closest?.("a[href], button, input");
        if (!hit || !event.currentTarget.contains(hit)) return;
        const id = taskOfPlainLink(hit.getAttribute("href"));
        if (!id || id === task.id) return;
        event.preventDefault();
        event.stopPropagation();
        onTaskLink(id);
      }}
      // Escape belongs to the panel, not to the window: a global listener
      // would also fire for the search palette and the four dialogs that can
      // be open over it, closing two things with one key.
      onKeyDown={(event) => {
        const target = event.target as HTMLElement | null;
        // React sends a key from a menu or a dialog that this panel opened
        // here too, although it draws outside the panel. That Escape closes
        // the menu or the dialog only (task 7308).
        if (target && !event.currentTarget.contains(target)) return;
        const action = panelEscape(event, target);
        if (!action) return;
        event.stopPropagation();
        if (action === "blur") target?.blur();
        else onClose();
      }}
    >
      <header className="shrink-0 border-b border-border bg-card px-3 py-3">
        {/* The shared header (`components/TaskPanelHeader.tsx`), the one My
            Tasks' ItemDetail renders: the reference and its copy-link, this
            app's chips, then expand, then close. The expand is ONE toggle,
            the side panel or the same panel as a full card (owner,
            2026-09-23), hidden where the page passed no `onMode` (the phone,
            where the panel is always the whole screen). */}
        <TaskHeaderRow
          back={back}
          where={where}
          taskRef={taskRef(task) ?? "Task"}
          linkFor={() => taskDeepLink(task, window.location.origin, orgId)}
          expand={
            onMode
              ? {
                  expanded: mode === "full",
                  onToggle: () => onMode(mode === "full" ? "side" : "full"),
                }
              : undefined
          }
          actions={
            <>
              {actions}
              <TaskCardMenu
                task={task}
                onMoveToProject={onMoveToProject}
                onPutInMilestone={onPutInMilestone}
                onDeleted={() => {
                  if (onTaskDeleted) return onTaskDeleted(task.id);
                  onClose();
                  onTaskAdded?.();
                }}
              />
            </>
          }
          onClose={onClose}
        />
        {/* Wraps rather than truncates: the title is the one thing on the
            panel nobody can afford to have cut off. Click it to rename. */}
        {/* WS-57 TR-5 — a `#123` in it draws as the task pill, read in this
            task's root only. */}
        <EditableTaskTitle value={task.title} onSave={(t) => void rename(t)}
          refResolver={taskRefResolverFor(task.root_project_id, task.id)} />
        {/* The chip row. The status is drawn through the shared `StatusChip`,
            in the accent `accentForStatus` resolves; the Details block in the
            body carries the CONTROL that changes it. */}
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          {currentStatus ? (
            <StatusChip accent={statusTone} label={currentStatus.name} />
          ) : null}
          {/* WS-55 EA-12c — the agent run's state. Nothing without a run. */}
          <AgentPill
            state={task.agent_state}
            size="sm"
            clientVia={task.agent_client_via}
            memberEmail={task.agent_member_email}
            note={task.agent_note}
            waiting={task.agent_waiting}
            gone={gone.id === task.id && gone.gone}
            stopped={stopped.id === task.id && stopped.stopped}
            silent={silent.id === task.id && silent.silent}
            taken={taken.id === task.id && taken.taken}
            viewerEmail={me}
            labels={personLabels}
          />
          {task.completed_at ? (
            <Badge tone="success" icon="Check">
              Completed
            </Badge>
          ) : null}
          {/* S6e — the viewer's OWN disposition in My Tasks, when they hold
              one. Never anybody else's: `/my/tasks/{id}` answers for the
              session's caller only. */}
          {shownMine && filedByMe(shownMine) ? (
            <Badge
              tone="neutral"
              icon="UserRound"
              title="How you filed this task in My work"
            >
              {shownMine.isTriaged ? shortDispositionWord(shownMine.disposition, place) : "Untriaged"}
              {shownMine.context ? ` · ${shownMine.context}` : ""}
            </Badge>
          ) : null}
          {/* CC-4: start focus on this task. One session at a time, and a
              to-do task moves to In progress with an Undo. */}
          {task.archived_at || task.completed_at ? null : (
            <Button
              variant="secondary"
              size="sm"
              icon="Play"
              className="ml-auto"
              onClick={() => void startFocus(task.id)}
              data-testid="task-start-focus"
            >
              Start focus
            </Button>
          )}
        </div>
        {/* My own focus on this task, private to me. Only when the task is
            in MY lens — `mine` is null for anybody else's task, so a
            colleague's card carries no row of mine. Since D78 it holds Deep
            work only: the shared Priority is in the body below. */}
        {mine ? (
          <MyFocusRow
            overlay={mine}
            onChange={(patch) => {
              // Optimistic, then the server's answer. A failed write re-reads
              // rather than leaving a flag drawn that was never saved.
              setMine((m) => (m ? { ...m, ...patch } : m));
              // `focusPatch`, not `patch`: the controls say `deepWork` and
              // the lens takes `deep_work`, and throws on the other spelling.
              void lensPatchItem(task.id, focusPatch(patch))
                .then((next) => setMine(overlayOf(next)))
                .catch(() => {
                  void lensMyOverlay(task.id).then(setMine);
                });
            }}
          />
        ) : null}
      </header>

      <TaskBody
        task={task}
        statuses={statuses}
        onChanged={onChanged}
        reread={reread}
        onRunGone={(id, g) => setGone({ id, gone: g })}
        onRunStopped={(id, s) => setStopped({ id, stopped: s })}
        onRunSilent={(id, s) => setSilent({ id, silent: s })}
        onRunTaken={(id, t) => setTaken({ id, taken: t })}
        onTaskAdded={onTaskAdded}
        fields={fields}
        tags={tags}
        onOpenTask={onOpenTask}
        personLabels={personLabels}
        onPeopleSeen={onPeopleSeen}
        twoColumn={twoColumn}
        above={strip ?? serverStrip}
        personalTask={personalTask}
        onMoveToProject={onMoveToProject}
        waitRequest={waitRequest}
        onWaitTaken={onWaitTaken}
      />
    </aside>
  );
}
