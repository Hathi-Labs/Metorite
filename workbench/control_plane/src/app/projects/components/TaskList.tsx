"use client";

/**
 * Projects · the list view.
 *
 * The same task set as the board, read from the same endpoint — Paca's lesson
 * that list and board are one query with different presentation, so growing a
 * second endpoint per surface is how the filters start disagreeing about what a
 * member may see.
 *
 * Grouping is that same presentation choice (WS-27k): the list draws the groups
 * the board would have drawn as columns, as headed sections. Switching between
 * board and list must not change which tasks are on screen or how they are
 * gathered, which is why both take the output of one `groupTasks` call.
 *
 * WS-27y: every group section ends in a quick-add pre-filled with the group's
 * value (`lib/quickAdd.ts` owns that mapping), and an arrow-key cursor walks
 * the rows — Shift extends the WS-27n selection, Enter opens the panel.
 *
 * WS-27ab item 6: **the Status and Assignees columns obey `shown_fields`** like
 * every other field on this surface. They rendered unconditionally from WS-27x
 * until now, which made the field picker a liar here — un-ticking *Status*
 * silenced its chip on the board and left the column standing on the list.
 * Which columns exist is `table.listColumns`, so the header, the group heading
 * and the quick-add row cannot disagree about the `colSpan`. No default moved:
 * both keys are in `DEFAULT_SHOWN`.
 *
 * D-PM-38 (S3): **subtasks follow the view's Subtasks setting.** Nested draws
 * them under their parent at any depth, and a parent can collapse. A new
 * filter opens every parent, so a matching subtask is never hidden under one.
 * Separate draws flat rows, and each subtask names its parent. Hidden leaves
 * them out. The rows come from `subtaskView.subtaskSections`, the same
 * function the table calls, so the two canvases draw one row set.
 */
import { ControlLink } from "@/components/ControlLink";
import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { EmptyState } from "@/components/EmptyState";
import Icon from "@/components/Icon";
import { StatusChip } from "@/components/StatusChip";
import {
  AvatarStack,
  NestedRowMark,
  ParentCrumb,
  TaskMeta,
} from "@/components/TaskMeta";
import { AgentPill } from "./AgentPill";
import { AgentReady } from "./AgentReady";
import { PausedLimitChip } from "./AgentSessionCard";
import { pausedLimitOf } from "../lib/agentRuns";
import { useMemo, useRef, useState } from "react";

import { accentForGroup, accentForStatus } from "../lib/accent";
import type { StatusRow, TagRow,
  TaskTypeRow, TaskRow } from "../lib/api";
import { projectsApi } from "../lib/api";
import {
  AGENT_WORK_EMPTY,
  AGENT_WORK_HINT,
  WAITING_ON_ME_EMPTY,
  WAITING_ON_ME_HINT,
} from "../lib/agentRuns";
import { buildColumnDropUpdate, sortForView } from "../lib/board";
import { LONG_PRESS_MS, pressMoved } from "../lib/compactChrome";
import { tagColours, taskDeepLink, taskRef, typeFacts, visibleChips } from "../lib/card";
import { clampCursor, stepCursor } from "../lib/cursor";
import { emptyStateCopy } from "../lib/emptyState";
import { ISSUES_EMPTY, ISSUES_EMPTY_HINT } from "../lib/githubRepo";
import {
  type Filters,
  type GroupBy,
  type SubtaskMode,
  type TaskGroup,
  isFiltered,
  labelWith,
  personLabel,
  toQuery,
} from "../lib/grouping";
import { PHONE_TICK_PX, phoneRowParts } from "../lib/listPhoneRow";
import { HIDDEN_MILESTONE, crumbRepeatsHeader } from "../lib/milestoneGroups";
import { quickAddPrefill } from "../lib/quickAdd";
import {
  type Fold,
  collapsedNow,
  drawnIds,
  selectAllDrawn,
  subtaskSections,
  toggleFold as toggleParentFold,
} from "../lib/subtaskView";
import { listColumns } from "../lib/table";
import { ProjectPathChip } from "./ProjectPathChip";
import { MilestoneGroupTitle } from "./MilestoneHeading";
import { useMilestoneView } from "./milestoneView";
import { QuickAdd } from "./QuickAdd";
import { useFlash } from "./useFlash";
import { useTaskUndo } from "./useTaskUndo";

const NOBODY: ReadonlySet<string> = new Set();

interface Props {
  groups: TaskGroup[];
  groupBy: GroupBy;
  /**
   * D-PM-38 — how this list draws a subtask: the canvas's effective mode,
   * resolved by the page (`subtaskView.effectiveSubtaskMode`).
   */
  subtasks: SubtaskMode;
  /**
   * S4 — the view's filters, for the empty state. S3 reads them for one more
   * rule: a new filter opens every collapsed parent.
   *
   * Required rather than optional: an unwired call site would silently draw
   * "no tasks here yet" over a filtered-to-nothing list, which is the exact
   * defect this props pair exists to end. `tsc` is the fence.
   */
  filters: Filters;
  onClearFilters: () => void;
  /**
   * WS-55 EA-12c — "Waiting on me" is on. An empty list then says that
   * nothing waits on the member, not that the project has no tasks.
   */
  waitingOnMe?: boolean;
  /** WS-55 EA-13e — "Agent work" is on. An empty list then says so. */
  agentWork?: boolean;
  /** SF-7a — the Issues filter is on. An empty list then says so. */
  fromIssues?: boolean;
  /** WS-55 EA-13d (EA3-50) — the viewer, so "Needs you" reads to the right person. */
  me?: string;
  statuses: StatusRow[];
  /** S6 — the project's tag registry, for the colour of a tag chip alone. */
  tags?: readonly TagRow[];
  /** WS-27bh — the root's task types, so a card can name what it IS. */
  taskTypes?: readonly TaskTypeRow[];
  /** WS-27y — where a quick-added task is created (the selected node). */
  projectId: string;
  /** WS-27x — the view's shown fields; chips a hidden field earned are not drawn. */
  shownFields: readonly string[];
  onCreated: (task: TaskRow) => void;
  /** WS-27n — ids currently multi-selected. */
  selected?: ReadonlySet<string>;
  onToggle?: (id: string, shift: boolean) => void;
  /**
   * The select-all box. It hands over the NEXT selection, built from the
   * rows this list draws (`subtaskView.selectAllDrawn`), so a collapsed
   * parent's subtasks are never selected unseen. The page only stores it.
   */
  onToggleAll?: (next: Set<string>) => void;
  /** WS-27y — Shift+Arrow grew the selection to exactly these ids. */
  onExtendSelection?: (ids: string[]) => void;
  onSelect: (task: TaskRow) => void;
  /**
   * Assignee value → the name to draw, already disambiguated for the set.
   *
   * Absent while the directory lookup is in flight, and for ever if it
   * fails: `labelWith` then falls back to the address's local part, which is
   * what every surface showed before 2026-09-21.
   */
  personLabels?: ReadonlyMap<string, string>;
  /**
   * WS-64 OP-11 — the path of the project a row sits in. My tasks passes it,
   * because its rows come from many projects. Absent, no row draws a chip.
   */
  projectPath?: (task: TaskRow) => readonly string[] | null;
  /** OP-12b — true when the task sits in the private space. The chip then wears a lock. */
  projectPrivate?: (task: TaskRow) => boolean;
  /**
   * WS-64 OP-11 fix round. False hides the per-group quick add: My tasks spans
   * many projects, so a group names no home for a new task. Its one add is
   * the top Capture. Default true.
   */
  canQuickAdd?: boolean;
  /**
   * MOB-2 — a phone, with the compact chrome. The list then draws a two-line
   * row (tick, title, project, due, status) and no table. It is the page's own
   * `phone` flag, never a second detector. The desktop table is unchanged.
   */
  phone?: boolean;
  /**
   * MOB-2 — the board's status write (`TaskBoard.onDrop`). The phone row's tick
   * calls it with the axis patch the board card's tick builds, so one tap is
   * one write with the page's own undo. Absent, the row has no tick.
   */
  onDrop?: (
    task: TaskRow,
    writes: [],
    patch: Record<string, string | number | null> | null
  ) => void;
  /** MOB-2 — a task's OWN project lanes, where rows span projects (My tasks). */
  statusesFor?: (task: TaskRow) => readonly StatusRow[];
}

export function TaskList({
  groups,
  groupBy,
  subtasks,
  filters,
  onClearFilters,
  waitingOnMe = false,
  agentWork = false,
  fromIssues = false,
  me,
  statuses,
  tags,
  taskTypes,
  projectId,
  shownFields,
  onCreated,
  selected,
  onToggle,
  onToggleAll,
  onExtendSelection,
  onSelect,
  personLabels,
  projectPath,
  projectPrivate,
  canQuickAdd = true,
  phone = false,
  onDrop,
  statusesFor,
}: Props) {
  const [cursor, setCursor] = useState(-1);
  const taskUndo = useTaskUndo();
  // MOB-2 — the finger resting on a phone row (selection by long press).
  const pressed = useRef<{
    fired: boolean;
    at: { x: number; y: number } | null;
    timer: ReturnType<typeof setTimeout> | undefined;
  }>({ fired: false, at: null, timer: undefined });
  const [anchor, setAnchor] = useState<number | null>(null);
  const { flash, attach, scrollTo } = useFlash();
  // Group sections collapse, /tasks-style (TaskListGrouped's grammar): a
  // chevron on the header, local state, the header row itself stays put.
  const [folded, setFolded] = useState<Set<string>>(new Set());
  const toggleFold = (key: string) =>
    setFolded((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  // D-PM-38 — the collapsed PARENTS (not the group sections above), stamped
  // with the filter they were collapsed under (`subtaskView.collapsedNow`).
  const [fold, setFold] = useState<Fold>({ key: "", ids: new Set() });
  const filterKey = JSON.stringify(toQuery(filters));
  const filtered = isFiltered(filters);
  const collapsed = collapsedNow(fold, filterKey, filtered);
  const toggleParent = (taskId: string) =>
    setFold((current) => toggleParentFold(current, filterKey, filtered, taskId));

  const statusById = new Map(statuses.map((s) => [s.id, s]));
  // Once per registry, not once per row.
  const tagHues = useMemo(() => tagColours(tags ?? []), [tags]);
  const typeHues = useMemo(() => typeFacts(taskTypes ?? []), [taskTypes]);

  // ⚠️ `subtaskSections` is the table's function too, so one input gives one
  // row set on both canvases (D-PM-38).
  const sections = useMemo(
    () => subtaskSections(groups, subtasks, collapsed, sortForView),
    [groups, subtasks, collapsed]
  );
  const total = sections.reduce((sum, section) => sum + section.count, 0);
  // WS-39 EM-7: the headers of the milestone groups, and the way to open one.
  const milestoneView = useMilestoneView();
  const headOf = (key: string) =>
    groupBy === "milestone" ? milestoneView.heads.find((h) => h.id === key) : undefined;
  // A project with milestones and no tasks shows the milestones, so that work
  // can be added to them.
  const headed = sections.some((section) => headOf(section.key));
  // The cursor's world: rendered order, each id once (a two-owner task is
  // drawn in two sections but is one row to the keyboard, as to WS-27n).
  // A folded section's rows are off-screen, so the cursor skips them — same
  // rule the board applies to a collapsed lane. A collapsed parent's subtree
  // is off-screen too. The select-all box reads the same list.
  const rows = useMemo(() => drawnIds(sections, folded), [sections, folded]);
  const allDrawnChecked =
    rows.length > 0 && rows.every((id) => (selected ?? NOBODY).has(id));
  const taskById = useMemo(() => {
    const map = new Map<string, TaskRow>();
    for (const section of sections)
      for (const row of section.rows) map.set(row.task.id, row.task);
    return map;
  }, [sections]);

  // Clamped at READ time rather than synced by an effect: the rows shrink
  // under the cursor on every reload, and a state write per reload is exactly
  // the cascading-render pattern the lint forbids.
  const cursorAt = clampCursor(rows.length, cursor);

  function onKeyDown(event: React.KeyboardEvent) {
    if (
      (event.target as HTMLElement).closest(
        "input, textarea, select, [contenteditable=true]"
      )
    )
      return;
    const picked = selected ?? NOBODY;
    const next = stepCursor(
      rows,
      { cursor: cursorAt, anchor, selection: picked },
      event.key,
      event.shiftKey
    );
    if (!next) return;
    event.preventDefault();
    setCursor(next.cursor);
    setAnchor(next.anchor);
    if (next.selection !== picked) onExtendSelection?.([...next.selection]);
    if (next.open) {
      const task = taskById.get(next.open);
      if (task) onSelect(task);
    }
    if (next.cursor >= 0) scrollTo(rows[next.cursor]);
  }

  async function quickAdd(title: string, groupKey: string) {
    const plan = quickAddPrefill(groupBy, groupKey, headOf(groupKey)?.project_id);
    const created = await projectsApi.createTask({
      project_id: projectId,
      title,
      ...plan.create,
    });
    if (plan.assignees?.length) {
      // Best-effort: the task exists; a failed PUT leaves it honestly in
      // Unassigned rather than inviting a duplicate-creating retry.
      try {
        await taskUndo.assignNew(created, plan.assignees, () => onCreated(created));
      } catch {
        /* the list will show where it actually landed */
      }
    }
    flash(created.id);
    onCreated(created);
  }

  if (total === 0 && waitingOnMe) {
    return (
      <EmptyState
        icon="Bot"
        message={WAITING_ON_ME_EMPTY}
        hint={WAITING_ON_ME_HINT}
      />
    );
  }

  if (total === 0 && agentWork) {
    return <EmptyState icon="Bot" message={AGENT_WORK_EMPTY} hint={AGENT_WORK_HINT} />;
  }

  // SF-7a: the Issues filter emptied the list. With other filters on, the
  // state below blames those and clears them.
  if (total === 0 && fromIssues && !isFiltered(filters)) {
    return <EmptyState icon="CircleDot" message={ISSUES_EMPTY} hint={ISSUES_EMPTY_HINT} />;
  }

  if (total === 0 && !headed) {
    // S4 — two states, never one. "No tasks here yet" told somebody who had
    // filtered the list that their project was empty; `isFiltered` is the same
    // predicate the toolbar's Clear button reads, so the state and the control
    // that caused it cannot disagree.
    const copy = emptyStateCopy({
      canvas: "list",
      filtered: isFiltered(filters),
      query: filters.q,
    });
    return (
      <EmptyState
        icon={copy.icon}
        message={copy.message}
        hint={copy.hint}
        action={
          copy.filtered
            ? { label: "Clear filters", icon: "X", onClick: onClearFilters }
            : undefined
        }
      />
    );
  }

  // ONE list of columns, so the header, every group heading's colSpan and the
  // quick-add row's colSpan are the same number by construction.
  const columns = listColumns(shownFields, Boolean(onToggle));
  const columnCount = columns.length;
  const showStatus = columns.includes("status");
  const showAssignees = columns.includes("assignees");

  if (phone) {
    const selectMode = Boolean(onToggle) && (selected?.size ?? 0) > 0;
    const phoneStatus = listColumns(shownFields, Boolean(onToggle)).includes("status");
    return (
      // P2-6: the list container carries a visible focus ring for the keyboard.
      <div
        tabIndex={0}
        onKeyDown={onKeyDown}
        className="page-card page-card-gap rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring glass:rounded-[max(var(--page-card-radius),var(--radius-md))] glass:[&>section:first-child>h3]:rounded-t-(--page-card-radius)"
        aria-label="Task list — arrow keys move, Shift extends the selection, Enter opens"
        data-list-phone=""
      >
        {sections.map((group, groupIndex) => {
          const isFolded = groupBy !== "none" && folded.has(group.key);
          const accent = accentForGroup(
            groupBy,
            group.key,
            groupIndex,
            sections.length,
            statuses
          );
          return (
            <section key={group.key}>
              {groupBy === "none" ? null : (
                <h3
                  className={`border-l-2 px-3 py-1.5 text-left text-xs font-medium ${accent.soft} ${accent.bar} ${accent.text}`}
                >
                  {headOf(group.key) ? (
                    <span className="flex min-h-8 min-w-0 items-center">
                      <MilestoneGroupTitle
                        head={headOf(group.key)!}
                        count={group.count}
                        folded={isFolded}
                        onToggle={() => toggleFold(group.key)}
                        onOpen={milestoneView.open}
                      />
                    </span>
                  ) : (
                  <button
                    type="button"
                    onClick={() => toggleFold(group.key)}
                    aria-expanded={!isFolded}
                    className="flex min-h-8 min-w-0 items-center gap-2 text-left"
                  >
                    <Icon
                      name="ChevronRight"
                      className={`h-3.5 w-3.5 shrink-0 transition-transform ${accent.text} ${
                        isFolded ? "" : "rotate-90"
                      }`}
                    />
                    <span className={`h-2 w-2 shrink-0 rounded-full ${accent.dot}`} />
                    <span className="truncate">{group.label}</span>
                    <span
                      className="shrink-0 rounded-full bg-background/60 px-1.5 py-0.5 text-[10px] font-semibold text-muted-foreground"
                      title={
                        groupBy === "milestone" && milestoneView.more && group.count > 0
                          ? `${group.count} loaded, more tasks can load`
                          : `${group.count} task${group.count === 1 ? "" : "s"} in ${group.label}`
                      }
                    >
                      {group.count}
                      {groupBy === "milestone" && milestoneView.more && group.count > 0 ? "+" : ""}
                    </span>
                  </button>
                  )}
                </h3>
              )}
              {isFolded ? null : (
                <ul>
                  {group.rows.map((row) => {
                    const task = row.task;
                    const atCursor = cursorAt >= 0 && rows[cursorAt] === task.id;
                    const parts = phoneRowParts({
                      task,
                      statuses: statusesFor?.(task) ?? statuses,
                      shownFields,
                      path: projectPath?.(task) ?? null,
                      selectMode,
                      selected: selected?.has(task.id) ?? false,
                      canComplete: Boolean(onDrop),
                    });
                    const stop = () => clearTimeout(pressed.current.timer);
                    return (
                      <li
                        key={task.id}
                        ref={attach(task.id)}
                        data-task-row={task.id}
                        data-phone-row=""
                        {...(DESIGN_REFRESH ? { "data-rf-row": selected?.has(task.id) ? "selected" : "" } : {})}
                        onClick={() => {
                          if (pressed.current.fired) {
                            pressed.current.fired = false;
                            return;
                          }
                          onSelect(task);
                        }}
                        // A finger that rests on a row starts a selection, as it
                        // opens the menu on a board card. The tick is the one tap.
                        onTouchStart={(event) => {
                          if (!onToggle) return;
                          const touch = event.touches[0];
                          pressed.current.fired = false;
                          pressed.current.at = { x: touch.clientX, y: touch.clientY };
                          stop();
                          pressed.current.timer = setTimeout(() => {
                            pressed.current.fired = true;
                            onToggle(task.id, false);
                          }, LONG_PRESS_MS);
                        }}
                        onTouchMove={(event) => {
                          const touch = event.touches[0];
                          const from = pressed.current.at;
                          if (from && pressMoved(touch.clientX - from.x, touch.clientY - from.y))
                            stop();
                        }}
                        onTouchEnd={stop}
                        onTouchCancel={stop}
                        className={`flex cursor-pointer items-start gap-1 border-b border-border py-1 pr-3 last:border-0 ${
                          selected?.has(task.id) ? "bg-accent/40" : ""
                        } ${atCursor ? "bg-muted/60 ring-2 ring-inset ring-ring" : ""}`}
                        style={{ paddingLeft: `${0.25 + row.depth * 0.75}rem` }}
                      >
                        {parts.tick.kind === "select" ? (
                          <label
                            className="flex shrink-0 items-center justify-center"
                            style={{ width: PHONE_TICK_PX, height: PHONE_TICK_PX }}
                            onClick={(e) => e.stopPropagation()}
                          >
                            <Checkbox
                              aria-label={parts.tick.label}
                              checked={parts.tick.checked}
                              onChange={() => onToggle?.(task.id, false)}
                            />
                          </label>
                        ) : parts.tick.kind === "complete" ? (
                          <Button
                            variant="ghost"
                            size="icon-sm"
                            type="button"
                            title={parts.tick.label}
                            aria-label={parts.tick.label}
                            aria-pressed={parts.tick.done}
                            data-phone-tick=""
                            className="shrink-0"
                            style={{ width: PHONE_TICK_PX, height: PHONE_TICK_PX }}
                            onClick={(event) => {
                              event.stopPropagation();
                              if (parts.tick.kind !== "complete") return;
                              onDrop?.(
                                task,
                                [],
                                buildColumnDropUpdate("status", parts.tick.toStatusId)
                              );
                            }}
                          >
                            <span
                              className={`flex h-6 w-6 items-center justify-center rounded-full border-2 ${
                                parts.tick.done
                                  ? "border-success bg-success/15 text-success"
                                  : "border-border text-transparent"
                              }`}
                            >
                              <Icon name="Check" size={14} strokeWidth={3} aria-hidden />
                            </span>
                          </Button>
                        ) : (
                          // The tick's own width, so a row with no tick (no done
                          // lane, or the statuses still load) lines its title up
                          // with its neighbours (verifier P3).
                          <span className="shrink-0" style={{ width: PHONE_TICK_PX }} aria-hidden />
                        )}
                        <div className="min-w-0 flex-1 py-2">
                          <div className="flex min-w-0 items-start gap-1">
                            {row.childCount > 0 ? (
                              <button
                                type="button"
                                aria-label={
                                  collapsed.has(task.id)
                                    ? `Expand ${row.descendantCount} subtasks of ${task.title}`
                                    : `Collapse subtasks of ${task.title}`
                                }
                                aria-expanded={!collapsed.has(task.id)}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  toggleParent(task.id);
                                }}
                                className="shrink-0 rounded p-0.5 text-muted-foreground"
                              >
                                <Icon
                                  name={collapsed.has(task.id) ? "ChevronRight" : "ChevronDown"}
                                  size={14}
                                  aria-hidden
                                />
                              </button>
                            ) : null}
                            <span
                              className={`line-clamp-2 min-w-0 text-sm text-foreground ${
                                task.completed_at ? "line-through opacity-60" : ""
                              }`}
                            >
                              <ControlLink
                                href={taskDeepLink(task)}
                                onActivate={() => onSelect(task)}
                              >
                                <span data-ux="member">{task.title}</span>
                              </ControlLink>
                            </span>
                          </div>
                          {row.crumb && !crumbRepeatsHeader(groupBy, task) ? <ParentCrumb parent={task.parent} /> : null}
                          <div className="mt-1 flex min-w-0 items-center gap-2">
                            {parts.project ? (
                              <span
                                data-project-chip=""
                                title={parts.project.title}
                                className="inline-flex min-w-0 flex-1 items-center gap-1 text-[11px] text-muted-foreground"
                              >
                                <Icon
                                  name="FolderKanban"
                                  className="h-3 w-3 shrink-0"
                                  aria-hidden
                                />
                                <span data-ux="member" className="truncate">{parts.project.label}</span>
                              </span>
                            ) : (
                              <span className="flex-1" />
                            )}
                            {parts.due ? (
                              <span data-phone-due="" className="shrink-0">
                                <TaskMeta chips={[parts.due]} />
                              </span>
                            ) : null}
                            {parts.status && phoneStatus ? (
                              <span data-phone-status="" className="shrink-0">
                                <StatusChip
                                  accent={accentForStatus(parts.status)}
                                  label={parts.status.name}
                                />
                              </span>
                            ) : null}
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
              {isFolded || !canQuickAdd || group.key === HIDDEN_MILESTONE ? null : (
                <div className="px-3 py-1">
                  <QuickAdd
                    label={groupBy === "none" ? "Add a task" : `Add to ${group.label}`}
                    onAdd={(title) => quickAdd(title, group.key)}
                    className="max-w-md"
                  />
                </div>
              )}
            </section>
          );
        })}
      </div>
    );
  }

  return (
    <div
      tabIndex={0}
      onKeyDown={onKeyDown}
      className="page-card page-card-gap glass:min-w-(--page-card-min) outline-none"
      aria-label="Task list — arrow keys move, Shift extends the selection, Enter opens"
    >
      <table className="w-full min-w-[640px] text-sm">
        <thead className="border-b border-border text-left text-xs text-muted-foreground">
          <tr>
            {onToggle ? (
              <th className="px-3 py-2 font-medium">
                <Checkbox
                  aria-label="Select every task on this page"
                  checked={allDrawnChecked}
                  onChange={() => onToggleAll?.(selectAllDrawn(rows, selected ?? NOBODY))}
                />
              </th>
            ) : null}
            <th className="px-3 py-2 font-medium">#</th>
            <th className="px-3 py-2 font-medium">Title</th>
            {showStatus ? (
              <th className="px-3 py-2 font-medium">Status</th>
            ) : null}
            {showAssignees ? (
              <th className="px-3 py-2 font-medium">Assignees</th>
            ) : null}
            {/* Was "Due", showing a bare locale date. The shared chip row
                (WS-27s) carries the due date *and* says when it is overdue,
                what is blocking, how far a checklist has got, what priority
                somebody gave it and which tags it wears (S6) — the same strip
                the board card draws, so the two views describe a task
                identically. Renamed because it is no longer only the date. */}
            <th className="px-3 py-2 font-medium">Details</th>
          </tr>
        </thead>
        {/* An empty status lane is kept on the board so a missing column reads
            as a missing state; a list has no columns, so an empty section is
            just a heading with nothing under it — `sections` dropped it. */}
        {sections.map((group, groupIndex) => {
          const isFolded = groupBy !== "none" && folded.has(group.key);
          // WS-27ad — the same accent the board's column for this group wears,
          // as the left bar /tasks' list-group headers already used. A grouped
          // list and a board are two drawings of one grouping; they must not
          // disagree about what colour "Done" is.
          const accent = accentForGroup(
            groupBy,
            group.key,
            groupIndex,
            sections.length,
            statuses
          );
          return (
          <tbody key={group.key}>
            {groupBy === "none" ? null : (
              <tr className={accent.soft}>
                <th
                  colSpan={columnCount}
                  className={`border-l-2 px-3 py-1.5 text-left text-xs font-medium ${accent.bar} ${accent.text}`}
                >
                  {/* The /tasks group-header grammar (TaskListGrouped):
                      chevron to collapse, label, then the count as a pill —
                      so the two apps' grouped lists read identically. */}
                  {headOf(group.key) ? (
                    <MilestoneGroupTitle
                      head={headOf(group.key)!}
                      count={group.count}
                      folded={isFolded}
                      onToggle={() => toggleFold(group.key)}
                      onOpen={milestoneView.open}
                    />
                  ) : (
                  <button
                    type="button"
                    onClick={() => toggleFold(group.key)}
                    aria-expanded={!isFolded}
                    className="flex min-w-0 items-center gap-2 text-left"
                  >
                    <Icon
                      name="ChevronRight"
                      className={`h-3.5 w-3.5 shrink-0 transition-transform ${accent.text} ${
                        isFolded ? "" : "rotate-90"
                      }`}
                    />
                    <span className={`h-2 w-2 shrink-0 rounded-full ${accent.dot}`} />
                    <span className="truncate">{group.label}</span>
                    {/* Every task in the group, whatever is collapsed — the
                        table's B7 rule, from the same `count`. */}
                    <span
                      className="shrink-0 rounded-full bg-background/60 px-1.5 py-0.5 text-[10px] font-semibold text-muted-foreground"
                      title={
                        groupBy === "milestone" && milestoneView.more && group.count > 0
                          ? `${group.count} loaded, more tasks can load`
                          : `${group.count} task${group.count === 1 ? "" : "s"} in ${group.label}`
                      }
                    >
                      {group.count}
                      {groupBy === "milestone" && milestoneView.more && group.count > 0 ? "+" : ""}
                    </span>
                  </button>
                  )}
                </th>
              </tr>
            )}
            {isFolded ? null : group.rows.map((row) => {
              const task = row.task;
              const status = statusById.get(task.status_id);
              const atCursor = cursorAt >= 0 && rows[cursorAt] === task.id;
              return (
                <tr
                  key={task.id}
                  ref={attach(task.id)}
                  data-task-row={task.id}
                  {...(DESIGN_REFRESH ? { "data-rf-row": selected?.has(task.id) ? "selected" : "" } : {})}
                  onClick={() => onSelect(task)}
                  className={`cursor-pointer border-b border-border last:border-0 hover:bg-muted ${
                    selected?.has(task.id) ? "bg-accent/40" : ""
                  } ${atCursor ? "bg-muted/60 ring-2 ring-inset ring-ring" : ""}`}
                >
                  {onToggle ? (
                    <td className="px-3 py-2">
                      <Checkbox
                        aria-label={`Select ${task.title}`}
                        checked={selected?.has(task.id) ?? false}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) =>
                          onToggle(
                            task.id,
                            (e.nativeEvent as MouseEvent).shiftKey,
                          )
                        }
                      />
                    </td>
                  ) : null}
                  <td className="px-3 py-2 text-muted-foreground">
                    {taskRef(task) ?? "—"}
                  </td>
                  <td className="px-3 py-2 text-foreground">
                    {/* D-PM-38 — a nested row: the indent, then a caret on a
                        parent or the nested-row mark on a leaf. The same
                        grammar the table draws. */}
                    <span
                      className="flex min-w-0 flex-col"
                      style={{ paddingLeft: `${row.depth * 1.25}rem` }}
                    >
                    <span className="flex min-w-0 items-center gap-1">
                    {row.childCount > 0 ? (
                      <button
                        type="button"
                        aria-label={
                          collapsed.has(task.id)
                            ? `Expand ${row.descendantCount} subtasks of ${task.title}`
                            : `Collapse subtasks of ${task.title}`
                        }
                        aria-expanded={!collapsed.has(task.id)}
                        onClick={(e) => {
                          e.stopPropagation();
                          toggleParent(task.id);
                        }}
                        className="rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                      >
                        <Icon
                          name={collapsed.has(task.id) ? "ChevronRight" : "ChevronDown"}
                          size={12}
                          aria-hidden
                        />
                      </button>
                    ) : (
                      <NestedRowMark depth={row.depth} />
                    )}
                    {/* WS-27al(1) — the title is a REAL link to the task's own
                        deep link, so cmd/ctrl/shift/middle-click open it in a
                        new tab the way they do everywhere else on the machine.
                        A plain click is intercepted and opens the docked panel,
                        exactly as the row's own `onClick` does. It lands in
                        this cell rather than around the row because an `<a>`
                        cannot wrap a `<tr>`; the row keeps its handler for
                        clicks anywhere else along it. */}
                    <ControlLink
                      href={taskDeepLink(task)}
                      onActivate={() => onSelect(task)}
                      className={task.completed_at ? "line-through opacity-60" : ""}
                    >
                      <span data-ux="member">{task.title}</span>
                    </ControlLink>
                    </span>
                    {/* An orphan, or a Separate subtask, names its parent. */}
                    {row.crumb && !crumbRepeatsHeader(groupBy, task) ? <ParentCrumb parent={task.parent} /> : null}
                    {/* WS-64 OP-11 — My tasks names the project of each row. */}
                    {projectPath ? <ProjectPathChip path={projectPath(task)} isPrivate={projectPrivate?.(task) ?? false} /> : null}
                    </span>
                  </td>
                  {showStatus ? (
                    <td className="px-3 py-2 text-muted-foreground">
                      {/* WS-27ad — the shared status pill, coloured by the
                          owner's stored colour / the status category. It used
                          to be a bare grey word while the same status on the
                          /tasks side was a coloured pill. */}
                      {status ? (
                        <StatusChip
                          accent={accentForStatus(status)}
                          label={status.name}
                        />
                      ) : (
                        "—"
                      )}
                    </td>
                  ) : null}
                  {showAssignees ? (
                    <td className="px-3 py-2 text-muted-foreground">
                      {task.assignees?.length ? (
                        <AvatarStack people={task.assignees} label={labelWith(personLabels)} />
                      ) : (
                        "—"
                      )}
                    </td>
                  ) : null}
                  <td className="px-3 py-2 text-muted-foreground">
                    <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      {/* WS-55 EA-12c — the agent run's state, first. */}
                      <AgentPill
                        state={task.agent_state}
                        clientVia={task.agent_client_via}
                        memberEmail={task.agent_member_email}
                        note={task.agent_note}
                        waiting={task.agent_waiting}
                        viewerEmail={me}
                        labels={personLabels}
                      />
                      {/* FORGE-W8: the run ended and the viewer did not open the task since. */}
                      <AgentReady state={task.agent_state} ready={task.agent_ready} />
                      {/* FLEET-4: the run waits on a limit. No key draws nothing. */}
                      <PausedLimitChip limit={pausedLimitOf(task.paused_limit)} onTask resetsAt={task.paused_resets_at} />
                      <TaskMeta
                        chips={visibleChips(task, shownFields, undefined, tagHues, typeHues)}
                      />
                    </span>
                  </td>
                </tr>
              );
            })}
            {/* WS-27y — the group's own capture box: a task added here lands
                in THIS group, pre-filled by `quickAddPrefill`. Folded away
                with the rows, exactly as /tasks folds its sections. */}
            {isFolded || !canQuickAdd || group.key === HIDDEN_MILESTONE ? null : (
              <tr>
                <td colSpan={columnCount} className="px-3 py-1">
                  <QuickAdd
                    label={
                      groupBy === "none" ? "Add a task" : `Add to ${group.label}`
                    }
                    onAdd={(title) => quickAdd(title, group.key)}
                    className="max-w-md"
                  />
                </td>
              </tr>
            )}
          </tbody>
          );
        })}
      </table>
    </div>
  );
}
