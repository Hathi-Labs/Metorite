"use client";

/**
 * Projects · the board.
 *
 * Columns are whatever `lib/grouping.groupTasks` produced — status lanes by
 * default, but also assignee, project or priority (WS-27k). The grouping
 * decision is the page's; this component only draws it.
 *
 * WS-27y adds the second axis: with a sub-grouping chosen, the board becomes
 * group columns × sub-group swimlanes, computed by `lib/swimlanes.ts`. Lanes
 * collapse (state travels with the saved view), empty lanes hide unless
 * asked, and a drop into a lane cell writes BOTH axes at once through
 * `buildCellDropPatch`.
 *
 * **Dragging is always offered; refusing is explained.** Where the old board
 * silently disabled dragging off the status axis, a drag over a target that
 * cannot take the drop now overlays the target with `dropRefusal`'s reason —
 * a card that snaps back wordlessly teaches people the board is broken, not
 * that assignees are many-valued.
 *
 * Ordering is per view (D-PM-5): a drop writes fractional positions through
 * `planDrop`, which is one row in the normal case and the whole group on the
 * first drag into an unordered column.
 *
 * WS-27bd adds the right-click menu. The MENU is `@/components/ContextMenu` —
 * the one /tasks has used for five call sites, promoted rather than rewritten —
 * and its ITEMS come from `lib/taskMenu.ts`, the declared task-action
 * registry. Nothing new arrives from `page.tsx`: Open is `onSelect`,
 * Select is `onToggle`, and Change status is `onDrop` carrying an axis patch
 * and no reordering, which is exactly what dragging the card there would send.
 *
 * D-PM-38 (S3): **the board draws a subtask by the view's Subtasks setting.**
 * Separate, the owner's default, draws each subtask as its own card, with its
 * "↳ Parent" line through `TaskCardShell`'s `parent`. Hidden draws top-level
 * cards only. A column counts the cards it draws, and its tooltip says how
 * many are subtasks. A drag moves only the card dragged: a parent's status
 * never follows its subtask (`board.optimisticDrop`, fenced).
 */
import { useStartFocus } from "@/app/tasks/lib/focusStart";
import { ContextMenu, type CtxItem } from "@/components/ContextMenu";
import { Board } from "@/components/board/Board";
import { BoardColumn, BoardHeaderCell } from "@/components/board/BoardColumn";
import { AvatarStack, TaskMeta } from "@/components/TaskMeta";
import { agentCardLook, splitPlanProgress } from "../lib/agentCardLook";
import { holderLine } from "../lib/agentHolder";
import { AgentPill } from "./AgentPill";
import { AgentReady } from "./AgentReady";
import { PausedLimitChip } from "./AgentSessionCard";
import { pausedLimitOf } from "../lib/agentRuns";
import { DropGap } from "@/components/DropGap";
import { EmptyState } from "@/components/EmptyState";
import Icon, { themedIcon } from "@/components/Icon";
import { StatusChip } from "@/components/StatusChip";
import { TaskCardShell, TaskCardTitle } from "@/components/TaskCardShell";
import Button from "@/components/ui/Button";
import { dropIndexFor, gapKey } from "@/lib/boardDrop";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { Fragment, useMemo, useRef, useState } from "react";

import { accentForGroup, accentForStatus } from "../lib/accent";
import type { StatusRow, TagRow,
  TaskTypeRow, TaskRow } from "../lib/api";
import { projectsApi } from "../lib/api";
import { AGENT_WORK_EMPTY, isHeldByAgent, WAITING_ON_ME_EMPTY } from "../lib/agentRuns";
import {
  buildCellDropPatch,
  buildColumnDropUpdate,
  dropRefusal,
  planDrop,
  sortForView,
} from "../lib/board";
import { tagColours, taskDeepLink, taskRef, typeFacts, visibleChips } from "../lib/card";
import { clampCursor, stepCursor } from "../lib/cursor";
import { emptyStateCopy } from "../lib/emptyState";
import {
  type BoardLanes,
  type Filters,
  type GroupBy,
  type SubtaskMode,
  type TaskGroup,
  isFiltered,
  labelWith,
  personLabel,
} from "../lib/grouping";
import { HIDDEN_MILESTONE, milestoneDropRefusal, milestoneKey } from "../lib/milestoneGroups";
import { mergePlans, quickAddPrefill } from "../lib/quickAdd";
import { columnCountTitle, visibleTasks } from "../lib/subtaskView";
import { columnMoreCount } from "../lib/paging";
import {
  type Swimlane,
  buildSwimlanes,
  hiddenLaneCount,
  visibleLanes,
} from "../lib/swimlanes";
import {
  type TaskMenuActions,
  type TaskMenuContext,
  taskMenuItems,
  taskMenuKind,
  taskQuickActions,
} from "../lib/taskMenu";
import { CardInput } from "./CardInput";
import { MilestoneCardChip, MilestoneColumnLine, MilestoneGroupTitle } from "./MilestoneHeading";
import { useMilestoneView } from "./milestoneView";
import ScrollStrip from "@/components/ScrollStrip";
import {
  LONG_PRESS_MS,
  type StatusTab,
  activeTabKey,
  pressMoved,
  stepTab,
  swipeDirection,
} from "../lib/compactChrome";
import { ProjectPathChip } from "./ProjectPathChip";
import { TaskCardActions } from "./TaskCardActions";
import { useFlash } from "./useFlash";
import { useTaskUndo } from "./useTaskUndo";
import { useToast } from "@/components/ui/Toast";
import { milestoneWord } from "@/lib/memberWords";
import { useMilestoneFlag } from "@/lib/useMilestoneFlag";
import { epicTypeOf, isEpicTask, makeEpicTarget, typeRefusal } from "../lib/taskEpic";
import { useAccess } from "@/components/AccessProvider";

const NOBODY: ReadonlySet<string> = new Set();

interface Props {
  /**
   * WS-64 OP-1 — the compact chrome is on and the screen is a phone. A flat
   * board then shows ONE status at full width with a row of status tabs, and
   * a card shows only its tick and "more" (long press opens the menu). The
   * desktop keeps its columns and its hover actions.
   */
  phone?: boolean;
  groups: TaskGroup[];
  groupBy: GroupBy;
  /**
   * D-PM-38 — Separate or Hidden (the board offers no Nested). Resolved by
   * the page (`subtaskView.effectiveSubtaskMode`).
   */
  subtasks: SubtaskMode;
  /**
   * S4 — the view's filters, for the empty state alone.
   *
   * Required rather than optional: an unwired call site would silently blame
   * the project's statuses for a board somebody filtered to nothing, which is
   * the defect this props pair exists to end. `tsc` is the fence.
   */
  filters: Filters;
  onClearFilters: () => void;
  /**
   * WS-55 EA-12c — "Waiting on me" is on. An empty column then says that
   * nothing waits on the member, not "Drop here".
   */
  waitingOnMe?: boolean;
  /**
   * WS-55 EA-13e — "Agent work" is on. An empty column then says that no agent
   * worked here, not "Drop here".
   */
  agentWork?: boolean;
  /**
   * WS-55 EA-13d (EA3-50) — the person who looks at the board. An `awaiting`
   * pill reads "Needs you" to the run's member.
   */
  me?: string;
  /** WS-27y — the second axis and its lane state. */
  lanes: BoardLanes;
  onToggleLane: (key: string) => void;
  onShowEmptyLanes: (show: boolean) => void;
  /** Context the lane computation needs — same as the page's `groupTasks` call. */
  statuses: StatusRow[];
  /**
   * S6 — the project's tag registry, for the colour of a tag chip alone.
   *
   * The card names its tags now, and a tag has to be the SAME colour here, in
   * the picker inside the panel and in the filter bar — `pm_tags.color` is the
   * owner's choice and there is one of it. Optional so a surface that has no
   * registry (a cross-project list) draws named chips in the gray fallback
   * rather than the wrong colour.
   */
  tags?: readonly TagRow[];
  /** WS-27bh — the root's task types, so a card can name what it IS. */
  taskTypes?: readonly TaskTypeRow[];
  projectName?: (id: string) => string;
  /** Where a quick-added task is created (the selected node). */
  projectId: string;
  /** WS-27x — the view's shown fields; chips a hidden field earned are not drawn. */
  shownFields: readonly string[];
  onCreated: (task: TaskRow) => void;
  /**
   * A task on this board changed in place — renamed from the card.
   *
   * Separate from `onCreated` rather than folded into it: `onCreated` carries
   * the new row so a caller could insert it, and a rename has no new row. The
   * page answers both with a reload today, and that is the page's decision to
   * change later, not a reason to lie about which event happened.
   *
   * Absent means the card cannot be renamed in place — the same rule
   * `onToggle` and `onMoveTask` follow, and `canEditInline` reads it.
   */
  onRenamed?: () => void;
  /** WS-27n — ids currently multi-selected. Empty when nobody is bulk editing. */
  selected?: ReadonlySet<string>;
  onToggle?: (id: string, shift: boolean) => void;
  /** WS-27bl §9.13.4 — raise the move card for one task. */
  onMoveTask?: (taskId: string) => void;
  /** EM-3 — open the milestone picker for one task. Absent = not offered. */
  onPutInMilestone?: (taskId: string) => void;
  /** Open the merge card for one task. Absent = not offered. */
  onMergeTask?: (taskId: string) => void;
  /**
   * WS-55 EA-13e (EA3-43) — open "Ask an agent" for one task. Absent = not
   * offered, which is how the page withholds it while the agent routes are off.
   */
  onAskAgent?: (taskId: string) => void;
  /**
   * WS-AP AP-9a — open the task card at "Wait on someone". Absent = not
   * offered, which is how the page withholds it while the person ask is off.
   */
  onWaitOnSomeone?: (taskId: string) => void;
  /**
   * File a task, and bring one back. Owner request, 2026-09-20.
   *
   * One prop for both directions: a surface that can file and cannot restore
   * would be a one-way door, which is the exact shape the gateway added
   * `unarchive` to avoid. Absent means the card offers neither.
   */
  onArchive?: (taskId: string, archived: boolean) => void;
  /**
   * Delete for good. SEPARATE from `onArchive`, because they are different
   * powers — filing is reversible and deleting is not — and a surface may
   * reasonably offer the first without the second.
   */
  onDeleteTask?: (taskId: string) => void;
  /** WS-27y — Shift+Arrow grew the selection to exactly these ids. */
  onExtendSelection?: (ids: string[]) => void;
  onSelect: (task: TaskRow) => void;
  onDrop: (
    task: TaskRow,
    writes: ReturnType<typeof planDrop>,
    patch: Record<string, string | number | null> | null
  ) => void;
  /**
   * Assignee value → the name to draw, already disambiguated for the set.
   *
   * Absent while the directory lookup is in flight, and for ever if it
   * fails: `labelWith` then falls back to the address's local part, which is
   * what every surface showed before 2026-09-21.
   */
  personLabels?: ReadonlyMap<string, string>;
  /**
   * WS-64 OP-11 — the path of the project a card sits in. My tasks passes it,
   * because its cards come from many projects. Absent, no card draws a chip.
   */
  projectPath?: (task: TaskRow) => readonly string[] | null;
  /** OP-12b — true when the task sits in the private space. The chip then wears a lock. */
  projectPrivate?: (task: TaskRow) => boolean;
  /**
   * WS-64 OP-11 fix round. The statuses a card's menu and its Mark-done tick
   * pick from: the card's OWN project. My tasks passes it, because its cards
   * come from many projects. Absent, every card reads `statuses`.
   */
  statusesFor?: (task: TaskRow) => readonly StatusRow[];
  /**
   * Task 1792. Opens the Statuses dialog, where the order of the columns is
   * edited. Shown above a board grouped by status, so the control sits one
   * click from the columns it changes. Absent in My tasks, which spans many
   * projects and has no one status set to edit.
   */
  onManageStatuses?: () => void;
  /**
   * WS-64 OP-11 fix round. False hides the per-column quick add: My tasks
   * spans many projects, so a column names no home for a new task. Its one
   * add is the top Capture. Default true.
   */
  canQuickAdd?: boolean;
  /**
   * #918. The true size of each column across the whole filtered set, from
   * the server, or null. A column counts these and not only the rows it
   * holds. `paging.columnSizes` builds it.
   */
  columnTotals?: ReadonlyMap<string, number> | null;
  /** #918. Read the next rows of one column. `held` is the rows it holds. */
  onLoadColumn?: (columnKey: string, held: number) => void;
  /** #918. The column whose own read is in flight. */
  loadingColumn?: string | null;
}

export function TaskBoard({
  phone = false,
  groups,
  groupBy,
  subtasks,
  filters,
  onClearFilters,
  waitingOnMe = false,
  agentWork = false,
  me,
  lanes,
  onToggleLane,
  onShowEmptyLanes,
  statuses,
  tags,
  taskTypes,
  projectName,
  projectId,
  shownFields,
  onCreated,
  onRenamed,
  onArchive,
  onDeleteTask,
  selected,
  onToggle,
  onMoveTask,
  onPutInMilestone,
  onMergeTask,
  onAskAgent,
  onWaitOnSomeone,
  onExtendSelection,
  onSelect,
  onDrop,
  personLabels,
  projectPath,
  projectPrivate,
  statusesFor,
  onManageStatuses,
  canQuickAdd = true,
  columnTotals = null,
  onLoadColumn,
  loadingColumn = null,
}: Props) {
  // A copied link names this organization, so it opens in the right account.
  const orgId = useAccess().access.organization?.id ?? null;
  const [dragging, setDragging] = useState<TaskRow | null>(null);
  const [over, setOver] = useState<{ col: string; lane: string | null } | null>(
    null
  );
  /** The exact gap the card would land in, as `@/lib/boardDrop.gapKey`. */
  const [dropAt, setDropAt] = useState<string | null>(null);
  const [cursor, setCursor] = useState(-1);
  const [anchor, setAnchor] = useState<number | null>(null);
  /** WS-27bd — where the right-click landed, and on which card. */
  const [menu, setMenu] = useState<{ x: number; y: number; task: TaskRow } | null>(
    null
  );
  /**
   * The card being renamed, and the draft title.
   *
   * The DRAFT lives here rather than in the field, because the field unmounts
   * every time the board reloads under it — which a poll or somebody else's
   * drop does on its own schedule. Held in the parent, a reload redraws the
   * card with the half-typed title still in it.
   */
  // UNDO-1 — an inline rename offers Undo.
  const taskUndo = useTaskUndo();
  const toast = useToast();
  const milestones = useMilestoneFlag();
  const word = milestoneWord(milestones);
  // WS-39 EM-7: the milestone headers, the chip and the drag between groups.
  const milestoneView = useMilestoneView();
  const [renaming, setRenaming] = useState<{ id: string; title: string } | null>(
    null
  );
  /**
   * The task whose rename is in flight, or null.
   *
   * ⚠️ A task ID, never a boolean. A board-wide `busy` flag disabled the
   * field on a DIFFERENT card: rename A, then click Rename on B before A's
   * PATCH returns, and B opened greyed out and unfocused. The write belongs
   * to one row, so the flag names that row.
   */
  const [renameBusyId, setRenameBusyId] = useState<string | null>(null);
  const [renameError, setRenameError] = useState<string | null>(null);
  /** The card with a subtask composer open under it, and its draft. */
  const [subtaskFor, setSubtaskFor] = useState<string | null>(null);
  const [subtaskTitle, setSubtaskTitle] = useState("");
  const [subtaskBusyId, setSubtaskBusyId] = useState<string | null>(null);
  const [subtaskError, setSubtaskError] = useState<string | null>(null);
  const { flash, attach, scrollTo } = useFlash();

  // `fromConfig` normalises an equal sub-axis away, but the axis pickers can
  // briefly say "status × status" between two keystrokes — treat it as flat.
  const subBy = lanes.subGroupBy === groupBy ? "none" : lanes.subGroupBy;
  const laned = subBy !== "none";

  // D-PM-38 — Hidden drops the subtask cards here as well as in SQL, so a
  // held page painted before the new read lands cannot flash them back.
  const columns = useMemo(
    () =>
      groups.map((group) => ({
        ...group,
        tasks: sortForView(visibleTasks(group.tasks, subtasks)),
      })),
    [groups, subtasks]
  );

  const statusById = useMemo(
    () => new Map(statuses.map((row) => [row.id, row])),
    [statuses]
  );

  // Once per registry, not once per card: a board draws hundreds of rows.
  const tagHues = useMemo(() => tagColours(tags ?? []), [tags]);
  const typeHues = useMemo(() => typeFacts(taskTypes ?? []), [taskTypes]);

  /**
   * WS-27ad — the column's colour.
   *
   * `pm_task_statuses.color` has been stored since migration 146 and drawn
   * nowhere: every column header was the same `bg-muted`, so a Done lane and a
   * Backlog lane were indistinguishable while the /tasks board next door was
   * colour-coded per stage. The owner's stored colour answers first, then the
   * status category (`accentForGroup`), then position.
   */
  const columnAccents = useMemo(
    () =>
      columns.map((column, index) =>
        accentForGroup(groupBy, column.key, index, columns.length, statuses)
      ),
    [columns, groupBy, statuses]
  );

  /**
   * #918. The foot of a column that holds fewer rows than the server counts:
   * one control that reads the next rows of that column alone.
   */
  const columnMore = (columnKey: string, held: number) => {
    const total = columnTotals?.get(columnKey);
    const next = columnMoreCount(held, total);
    if (!onLoadColumn || next === 0) return null;
    return (
      <li className="list-none" data-column-more={columnKey}>
        <Button
          variant="ghost"
          size="sm"
          className="w-full"
          loading={loadingColumn === columnKey}
          disabled={loadingColumn !== null}
          onClick={() => onLoadColumn(columnKey, held)}
        >
          {`Load ${next} more`}
        </Button>
      </li>
    );
  };

  /** The head of a milestone group, for its header and its quick add. */
  const headOf = (key: string) => milestoneView.heads.find((h) => h.id === key);
  /** True while a count of a milestone group is of the loaded rows only. */
  const short = groupBy === "milestone" && Boolean(milestoneView.more);
  /** "80+" in place of the count, where the server gives none and more can load. */
  const shortCount = (column: { key: string; tasks: readonly unknown[] }) =>
    short && column.tasks.length > 0 && columnTotals?.get(column.key) === undefined
      ? { count: `${column.tasks.length}+` }
      : {};

  /**
   * The words of a short count. With no card loaded, only the state from the
   * server may say that there are none. The hidden group has no state.
   */
  const shortTitle = (column: { key: string; label: string; tasks: readonly unknown[] }) =>
    short
    && columnTotals?.get(column.key) === undefined
    && (column.tasks.length > 0 || headOf(column.key)?.state?.code !== "no_tasks")
      ? { countTitle: `${column.tasks.length} loaded in ${column.label}. More tasks can load.` }
      : {};

  /** The words of an empty column: "none" only when that is sure. */
  const nothingHere = (column: { key: string }) =>
    short && headOf(column.key)?.state?.code !== "no_tasks"
      ? "More tasks can load"
      : "Nothing here";

  /** A lane counts its loaded cards, so it says "+" on either milestone axis. */
  const laneMore = (total: number) =>
    total > 0 && (groupBy === "milestone" || subBy === "milestone") && milestoneView.more
      ? "+"
      : "";

  // WS-64 OP-1 — the status tabs of the phone board, and the one status it shows.
  const [chosenTab, setChosenTab] = useState<string | null>(null);
  const tabs = useMemo<StatusTab[]>(
    () =>
      columns.map((column) => ({
        key: column.key,
        label: column.label,
        count: columnTotals?.get(column.key) ?? column.tasks.length,
        ...shortCount(column),
      })),
    // `shortCount` reads `short` and `columnTotals` only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [columns, columnTotals, short]
  );
  const shownTab = activeTabKey(tabs, chosenTab);
  const swipe = useRef<{ x: number; y: number } | null>(null);
  const press = useRef<{ x: number; y: number; timer: number } | null>(null);
  const cancelPress = () => {
    if (press.current) window.clearTimeout(press.current.timer);
    press.current = null;
  };

  const swimlanes = useMemo<Swimlane[] | null>(
    () =>
      laned ? buildSwimlanes(columns, subBy, {
        statuses,
        projectName,
        milestones: milestoneView.heads,
        isMilestone: milestoneView.isMilestone,
      }) : null,
    [laned, columns, subBy, statuses, projectName, milestoneView]
  );
  const shownLanes = useMemo(
    () => (swimlanes ? visibleLanes(swimlanes, lanes.showEmptyLanes) : null),
    [swimlanes, lanes.showEmptyLanes]
  );
  const collapsed = useMemo(
    () => new Set(lanes.collapsedLanes),
    [lanes.collapsedLanes]
  );

  // The keyboard cursor's world: every card in render order, each id once.
  const rows = useMemo(() => {
    const seen = new Set<string>();
    const out: string[] = [];
    const push = (task: TaskRow) => {
      if (!seen.has(task.id)) {
        seen.add(task.id);
        out.push(task.id);
      }
    };
    if (shownLanes) {
      for (const lane of shownLanes) {
        if (collapsed.has(lane.key)) continue;
        for (const cell of lane.cells) for (const task of cell) push(task);
      }
    } else {
      for (const column of columns) for (const task of column.tasks) push(task);
    }
    return out;
  }, [shownLanes, collapsed, columns]);

  const taskById = useMemo(() => {
    const map = new Map<string, TaskRow>();
    for (const column of columns)
      for (const task of column.tasks) map.set(task.id, task);
    return map;
  }, [columns]);

  // Clamped at READ time rather than synced by an effect: the rows shrink
  // under the cursor on every reload, and a state write per reload is exactly
  // the cascading-render pattern the lint forbids.
  const cursorAt = clampCursor(rows.length, cursor);

  function onKeyDown(event: React.KeyboardEvent) {
    // Keystrokes inside a quick-add (or any control) are that control's.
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

  /** The refusal for the target under the drag, or null. One rule for column
   *  and cell targets: a cell involves the lane axis, a plain column does not. */
  const refusalFor = (laneKey: string | null, colKey: string): string | null => {
    const refused = dropRefusal(groupBy, laneKey === null ? null : subBy, dragging ?? undefined);
    const target = milestoneTarget(colKey, laneKey);
    if (refused || target === null || !dragging) return refused;
    return milestoneDropRefusal(dragging, target, milestoneView.ids, milestoneView.heads);
  };

  /** The milestone group a target stands for, or null on another axis. */
  const milestoneTarget = (colKey: string, laneKey: string | null): string | null => {
    if (groupBy === "milestone") return colKey;
    return subBy === "milestone" && laneKey !== null ? laneKey : null;
  };

  /**
   * WS-27ad — a drop lands where it was aimed.
   *
   * `gapIndex` omitted means the card was dropped on the column body rather
   * than on a gap, which still appends: that is the honest reading of "somewhere
   * in this column". What changed is that there are now gaps to aim at at all —
   * this board used to append unconditionally, so dragging a card two rows up
   * dropped it at the bottom and the gesture visibly failed.
   */
  function applyDrop(
    colKey: string,
    cellTasks: TaskRow[],
    laneKey: string | null,
    gapIndex?: number
  ) {
    setOver(null);
    setDropAt(null);
    const task = dragging;
    setDragging(null);
    if (!task || refusalFor(laneKey, colKey)) return;
    const index =
      gapIndex === undefined
        ? cellTasks.length
        : dropIndexFor(cellTasks, task.id, gapIndex);
    const writes = planDrop(cellTasks, task.id, index, colKey);
    const patch = buildCellDropPatch(
      task,
      groupBy,
      colKey,
      laneKey === null ? null : subBy,
      laneKey,
      // The STAGE axis names a stage, and `pm_tasks.status_id` is NOT NULL —
      // the lanes are what turn one into the other (`landingLane`).
      statuses
    );
    flash(task.id);
    const target = milestoneTarget(colKey, laneKey);
    if (target !== null && milestoneKey(task, milestoneView.ids) !== target) {
      // One gesture: the move writes the milestone and then the other field,
      // with one message and one Undo. The order of the cards is written only
      // after the server took the milestone.
      void milestoneView.move(task, target, patch).then((moved) => {
        if (moved) onDrop(task, writes, null);
      });
      return;
    }
    onDrop(task, writes, patch);
  }

  const targetProps = (
    colKey: string,
    cellTasks: TaskRow[],
    laneKey: string | null
  ) => ({
    onDragOver: (event: React.DragEvent) => {
      if (!dragging) return;
      // preventDefault even when refusing — the browser must keep sending
      // events or the overlay could never show; the refusal is enforced in
      // `applyDrop`, and the cursor says "no" via dropEffect.
      event.preventDefault();
      event.dataTransfer.dropEffect = refusalFor(laneKey, colKey) ? "none" : "move";
      setOver((current) =>
        current?.col === colKey && current?.lane === laneKey
          ? current
          : { col: colKey, lane: laneKey }
      );
    },
    onDragLeave: (event: React.DragEvent) => {
      if (event.currentTarget.contains(event.relatedTarget as Node)) return;
      setOver((current) =>
        current?.col === colKey && current?.lane === laneKey ? null : current
      );
    },
    onDrop: (event: React.DragEvent) => {
      // The column body — no gap was hit, so this appends (see `applyDrop`).
      event.preventDefault();
      applyDrop(colKey, cellTasks, laneKey);
    },
  });

  /**
   * A cell's cards with a drop gap above each and one at the end.
   *
   * The gap keys are namespaced by lane as well as column: with a sub-grouping
   * on, two cells in the same column are the same `colKey`, and a bare
   * `col:index` would light the highlight up in both at once.
   */
  const cellCards = (
    colKey: string,
    cellTasks: TaskRow[],
    laneKey: string | null
  ) => {
    const scope = laneKey === null ? colKey : `${colKey}\0${laneKey}`;
    const gap = (index: number) => (
      <li key={`gap-${index}`}>
        <DropGap
          active={dropAt === gapKey(scope, index)}
          onOver={() => dragging && setDropAt(gapKey(scope, index))}
          onDrop={() => applyDrop(colKey, cellTasks, laneKey, index)}
        />
      </li>
    );
    return (
      <>
        {cellTasks.map((task, index) => (
          <Fragment key={task.id}>
            {gap(index)}
            {card(task)}
          </Fragment>
        ))}
        {cellTasks.length > 0 ? gap(cellTasks.length) : null}
      </>
    );
  };

  async function quickAdd(title: string, colKey: string, laneKey: string | null) {
    const plan =
      laneKey === null
        ? quickAddPrefill(groupBy, colKey, headOf(colKey)?.project_id)
        : mergePlans(
            quickAddPrefill(groupBy, colKey, headOf(colKey)?.project_id),
            quickAddPrefill(subBy, laneKey, headOf(laneKey)?.project_id),
          );
    const created = await projectsApi.createTask({
      project_id: projectId,
      title,
      ...plan.create,
    });
    if (plan.assignees?.length) {
      // Best-effort: the task already exists. A failed PUT leaves it visible
      // in Unassigned, which is honest; throwing here would invite a retry
      // that creates it twice.
      try {
        await taskUndo.assignNew(created, plan.assignees, () => onCreated(created));
      } catch {
        /* the board will show where it actually landed */
      }
    }
    flash(created.id);
    onCreated(created);
  }

  /** A card hovers over this target, and the target accepts it (CRM-C2 ring). */
  const isDropTarget = (laneKey: string | null, colKey: string) =>
    Boolean(
      dragging && over?.col === colKey && over?.lane === laneKey && !refusalFor(laneKey, colKey),
    );

  const refusalOverlay = (laneKey: string | null, colKey: string) =>
    over?.col === colKey && over?.lane === laneKey && dragging ? (
      (() => {
        const reason = refusalFor(laneKey, colKey);
        return reason ? (
          <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center rounded-lg bg-background/85 p-3 text-center text-xs font-medium text-destructive">
            {reason}
          </div>
        ) : null;
      })()
    ) : null;

  /**
   * WS-27bd — what a right-click can do, over the props the board ALREADY has.
   *
   * Nothing new arrives from `page.tsx`. `onSelect` opens, `onToggle` selects,
   * and a status change is `onDrop` carrying the axis patch with an EMPTY
   * position plan: the card keeps whatever manual order it had, which is the
   * honest reading of "change this task's status" as opposed to "drag it to the
   * end of that column". `buildColumnDropUpdate` builds the patch rather than an
   * inline `{ status_id }`, so the menu and the drag write the same shape.
   */
  // CC-4: the board card menu starts focus through the one start door.
  const startFocus = useStartFocus();
  const menuActions: TaskMenuActions = {
    open: (task) => onSelect(task),
    copyLink: (task) => {
      void (async () => {
        try {
          await navigator.clipboard.writeText(
            taskDeepLink(task, window.location.origin, orgId)
          );
        } catch {
          // Clipboard can be unavailable (permissions, insecure context). The
          // menu closes on select and there is no "Copied" state to flip, so a
          // refusal claims nothing — the `catch` is here so a denied write is
          // not an unhandled rejection. Same reasoning `TaskPanel`'s copy site
          // writes out; this is not a second clipboard policy.
        }
      })();
    },
    // The strip's tick box passes the shift key; the right-click menu does
    // not, because a right-click has no anchor to extend a range from.
    toggleSelect: (task, shift) => onToggle?.(task.id, shift ?? false),
    moveToProject: (task) => onMoveTask?.(task.id),
    putInMilestone: (task) => onPutInMilestone?.(task.id),
    mergeInto: (task) => onMergeTask?.(task.id),
    askAgent: (task) => onAskAgent?.(task.id),
    waitOnSomeone: (task) => onWaitOnSomeone?.(task.id),
    makeEpic: (task) => void makeEpic(task),
    focus: (task) => void startFocus(task.id),
    setStatus: (task, statusId) => {
      if (task.status_id === statusId) return;
      onDrop(task, [], buildColumnDropUpdate("status", statusId));
    },
    // Both of these OPEN a field and write nothing. See `taskMenu.ts`.
    // Opening one closes the other: two fields on one card is two carets and
    // one keyboard, and whichever the member typed into would be a guess.
    addSubtask: (task) => {
      setRenaming(null);
      setSubtaskTitle("");
      setSubtaskError(null);
      setSubtaskFor(task.id);
    },
    rename: (task) => {
      setSubtaskFor(null);
      setRenameError(null);
      setRenaming({ id: task.id, title: task.title });
    },
    // The page owns the write, the refusal and the confirmation. This only
    // says which task and which direction — the same division `moveToProject`
    // and `rename` already follow.
    archive: (task) => onArchive?.(task.id, true),
    unarchive: (task) => onArchive?.(task.id, false),
    deleteTask: (task) => onDeleteTask?.(task.id),
  };

  const menuFor = (task: TaskRow): TaskMenuContext => ({
    task,
    // OP-11 fix round: the card's OWN project's lanes, where the page knows
    // them, so the tick and the Status block name statuses this task can take.
    statuses: statusesFor?.(task) ?? statuses,
    // The checkbox and the menu row agree by construction: both are the
    // presence of `onToggle`, so a surface that cannot select cannot offer it.
    canSelect: Boolean(onToggle),
    canMoveToProject: Boolean(onMoveTask),
    canPutInMilestone: Boolean(onPutInMilestone) && !task.archived_at,
    milestones,
    // ⚠️ Not offered on a task that has already been merged away:
    // the gateway refuses it, so the entry would only ever produce an
    // error. On the Archived shelf the useful verbs are Restore and
    // Delete, and both are already there.
    canMerge: Boolean(onMergeTask) && !task.merged_into_task_id,
    // An archived task takes no new run, and the gateway refuses it, so the
    // entry drops rather than offering a click that ends in an error.
    canAskAgent: Boolean(onAskAgent) && !task.archived_at,
    canWaitOnSomeone: Boolean(onWaitOnSomeone) && !task.archived_at,
    // An open task takes a session. An archived or finished one does not.
    canFocus: !task.archived_at && !task.completed_at,
    // Renaming needs somewhere to send the result. A board whose page does not
    // reload after a write would show the old title until the next poll, which
    // reads as the rename having failed.
    // SP-6 — the epic command needs the project's types and a place to send
    // the result, so a board without either does not offer it.
    epicTypeId: onRenamed ? epicTypeOf(taskTypes)?.id ?? null : null,
    isEpic: isEpicTask(task, taskTypes),
    canEditInline: Boolean(onRenamed),
    canArchive: Boolean(onArchive),
    // WS-64 OP-8 — the server's `can_delete`. Only an explicit `false` hides
    // the entry, because a row read before the flag existed must still work.
    canDelete: Boolean(onDeleteTask) && task.can_delete !== false,
    selected: selected?.has(task.id) ?? false,
  });

  /**
   * SP-6 — "Make it an epic". A subtask is refused here, before the request,
   * with the reason. A refusal from the server (a 422) is shown with the
   * next step. A success offers Undo, as the other inline edits do.
   */
  async function makeEpic(task: TaskRow) {
    const epic = makeEpicTarget(task, taskTypes);
    if (!epic) return;
    const refusal = typeRefusal(task, epic, milestones);
    if (refusal) {
      toast.show({ variant: "error", title: refusal });
      return;
    }
    try {
      const fresh = await projectsApi.patchTask(task.id, { type_id: epic.id });
      taskUndo.edited(task, { type_id: epic.id }, fresh, {
        label: `made ${task.title} ${word.a}`,
        receipt: `Now ${word.a}`,
        after: () => onRenamed?.(),
      });
      onRenamed?.();
    } catch (err) {
      toast.show({
        variant: "error",
        title: `Couldn't make this ${word.a}`,
        description: `${String((err as Error).message)} Check the task and try again.`,
      });
    }
  }

  /**
   * Close a field ONLY if it is still the one this write belongs to.
   *
   * ⚠️ Every `setRenaming(null)` after an `await` was unconditional, and
   * that closed whatever field was open by then. Rename A, click Rename on B,
   * and A's response shut B's field while the member was typing in it.
   */
  const closeRenameOf = (taskId: string) =>
    setRenaming((current) => (current?.id === taskId ? null : current));

  /** Rename. A no-op on an empty or unchanged title, which is what makes the
   *  blur-commits rule in `CardInput` safe. */
  async function commitRename(task: TaskRow) {
    const draft = renaming;
    if (!draft || draft.id !== task.id) return;
    const title = draft.title.trim();
    if (!title || title === task.title) {
      closeRenameOf(task.id);
      return;
    }
    setRenameBusyId(task.id);
    setRenameError(null);
    try {
      const fresh = await projectsApi.patchTask(task.id, { title });
      closeRenameOf(task.id);
      // UNDO-1 — an inline rename can be taken back.
      taskUndo.edited(task, { title }, fresh, {
        label: `renamed ${task.title}`,
        receipt: "Task renamed",
        after: () => onRenamed?.(),
      });
      onRenamed?.();
    } catch (err) {
      // The field stays open with what was typed still in it, AND the reason
      // is drawn under it. Closing silently would throw the member's words
      // away and redraw the OLD title, which reads as the rename having
      // worked and then been undone.
      setRenameError(String((err as Error).message));
    } finally {
      setRenameBusyId((current) => (current === task.id ? null : current));
    }
  }

  /** A subtask is a task with a parent (§3.5) — no second endpoint, and the
   *  same call `TaskPanel.addSubtask` makes. */
  /** The composer's half of `closeRenameOf`, for the same reason. */
  const closeComposerOf = (taskId: string) =>
    setSubtaskFor((current) => {
      if (current !== taskId) return current;
      setSubtaskTitle("");
      return null;
    });

  async function commitSubtask(task: TaskRow) {
    if (subtaskFor !== task.id) return;
    const title = subtaskTitle.trim();
    if (!title) {
      closeComposerOf(task.id);
      return;
    }
    setSubtaskBusyId(task.id);
    setSubtaskError(null);
    try {
      const created = await projectsApi.createTask({
        // The PARENT's project, not the board's selected node: a subtask
        // belongs where its parent lives, and an aggregate board draws rows
        // from the whole subtree.
        project_id: task.project_id,
        parent_task_id: task.id,
        title,
      });
      closeComposerOf(task.id);
      flash(created.id);
      onCreated(created);
    } catch (err) {
      // Same reasoning as the rename: the composer keeps the title and says
      // why, rather than losing both to a failed POST.
      setSubtaskError(String((err as Error).message));
    } finally {
      setSubtaskBusyId((current) => (current === task.id ? null : current));
    }
  }

  /** The registry's entries as the shared menu's items. Icons resolve here —
   *  `taskMenu.ts` stays pure and names glyphs, it never imports a component. */
  const menuItems = (task: TaskRow): CtxItem[] => {
    const ctx = menuFor(task);
    return taskMenuItems(ctx).map((entry): CtxItem =>
      entry.kind === "item"
        ? {
            kind: "item",
            label: entry.label,
            icon: entry.icon ? themedIcon(entry.icon) : undefined,
            checked: entry.checked,
            danger: taskMenuKind(entry.id) === "task.delete",
            onSelect: () => entry.run(menuActions, ctx),
          }
        : entry
    );
  };

  const card = (task: TaskRow) => {
    const ctx = menuFor(task);
    const renamingThis = renaming?.id === task.id;
    const composingHere = subtaskFor === task.id;
    // An input inside the card suspends the card's own gestures. Otherwise
    // selecting the text you are editing drags the card into another lane,
    // and the click that put the caret back also opens the task panel.
    const editing = renamingThis || composingHere;

    // EA-13g: one look for each run state. `globals.css` draws the edge.
    const agentLook = agentCardLook(task.agent_state, {
      clientVia: task.agent_client_via,
      // SW-7b: the label of the agent session, beside the client name.
      agentLabel: task.agent_label,
      memberEmail: task.agent_member_email,
      note: task.agent_note,
      waiting: task.agent_waiting,
      stranded: task.agent_stranded,
      plan: task.agent_plan,
      viewerEmail: me,
      labels: personLabels,
    });

    return (
    // ⚠️ `data-card`, not a Tailwind group. The strip's reveal cannot use
    // `group-hover:` at all — Tailwind v4 wraps that in
    // `@media (hover: hover)`, which is FALSE on any touch-capable display
    // and left the strip invisible there. `TaskCardActions` trap 3 carries
    // the measurement. A plain data attribute has no `/` to escape inside the
    // arbitrary variant that replaces it.
    //
    // ⚠️ **NO GUTTER, ever** (owner, 2026-09-20). The row used to hold a
    // checkbox beside the card, which meant the card's width depended on
    // whether anything was selected. Selection now shows in two places that
    // cost no layout: the shell's primary border and ring, and the tick box
    // in the card's own action pill, which stays lit once the card is in the
    // selection. The card is full width at all times.
    <li
      data-task-row={task.id}
      key={task.id}
      data-card
      data-agent-edge={agentLook.edge ?? undefined}
      className="rounded-md"
      // WS-64 OP-1: a finger that rests on a touch card opens its menu.
      onTouchStart={
        phone
          ? (event) => {
              const touch = event.touches[0];
              cancelPress();
              const at = { x: touch.clientX, y: touch.clientY };
              press.current = {
                ...at,
                timer: window.setTimeout(() => {
                  press.current = null;
                  setMenu({ ...at, task });
                }, LONG_PRESS_MS),
              };
            }
          : undefined
      }
      onTouchMove={
        phone
          ? (event) => {
              const touch = event.touches[0];
              if (
                press.current &&
                pressMoved(touch.clientX - press.current.x, touch.clientY - press.current.y)
              ) {
                cancelPress();
              }
            }
          : undefined
      }
      onTouchEnd={phone ? cancelPress : undefined}
      onTouchCancel={phone ? cancelPress : undefined}
    >
      {/* WS-27ad: the same box /tasks draws (`@/components/TaskCardShell`) —
          `bg-card` on the column's `bg-card` well, the shadow lift that says
          "draggable", one radius, one padding, one title treatment. This card
          used to be `bg-background`, i.e. the page colour, which read as a
          hole in the column rather than a card on it. */}
      <TaskCardShell
        innerRef={attach(task.id)}
        className="w-full min-w-0"
        // ⚠️ NAMED explicitly, and the strip is why. With no label the
        // shell's accessible name is computed from its CONTENTS, so the four
        // buttons inside it now prefix every card: a screen reader announced
        // "Mark done Add subtask Rename More actions Notification engine for
        // projects, button". Found by the visual rig, which could no longer
        // tell the card apart from its own Rename button.
        // Selection is drawn with a border, a ring and a lit tick box. None
        // of those reach a screen reader, and the card is the thing being
        // announced — so it says so.
        ariaLabel={selected?.has(task.id) ? `${task.title}, selected` : task.title}
        // D-PM-38 — the "↳ Parent" line. Every subtask card carries it, so a
        // subtask never reads as a top-level task. A top-level card has
        // `parent: null` and the shell draws nothing.
        // WS-39 EM-7: a milestone parent has its chip or its column, so the
        // card never names it twice.
        parent={task.milestone?.direct && task.milestone.id ? null : task.parent}
        draggable={!editing}
        completed={Boolean(task.completed_at)}
        selected={selected?.has(task.id) ?? false}
        atCursor={cursorAt >= 0 && rows[cursorAt] === task.id}
        onActivate={() => {
          if (!editing) onSelect(task);
        }}
        // WS-27bd — the shell has accepted this prop since S1 and /projects
        // never passed it, which is why the app had zero `onContextMenu`.
        onContextMenu={(event) => {
          event.preventDefault();
          event.stopPropagation();
          setMenu({ x: event.clientX, y: event.clientY, task });
        }}
        onDragStart={(e) => {
          e.dataTransfer.effectAllowed = "move";
          e.dataTransfer.setData("text/plain", task.id);
          setDragging(task);
        }}
        onDragEnd={() => {
          setDragging(null);
          setOver(null);
          setDropAt(null);
        }}
      >
        <div className="flex min-w-0 flex-col gap-2">
          {/* Off the status axis the column no longer says what the status is,
              so the card carries it — the same rule /tasks applies with
              `showStage` on a lens-grouped list, and the same pill. */}
          {groupBy === "status" ? null : (
            <StatusChip
              accent={accentForStatus(statusById.get(task.status_id))}
              label={statusById.get(task.status_id)?.name ?? "No status"}
              className="w-fit"
            />
          )}
          {/* ⚠️ **The card has to say it, not just the filter chip.**
              An archived card is drawn exactly like a live one, so a member
              who arrives by deep link, by search, or by a saved view that
              pins the archive has nothing telling them why the task is
              missing from their board. The lit chip in the filter row is a
              statement about the QUERY; this is a statement about the CARD.

              Deliberately a plain muted badge and not a status accent: the
              shelf is not a lane, and painting it like one would put a
              seventh colour into a vocabulary that has six. */}
          {/* ⚠️ A MERGED task is an archived task, so it would otherwise show
              the plain Archived badge and say nothing about where its content
              went. It is the same badge with a truer word — not a second
              one, because there is no second state. */}
          {task.archived_at ? (
            <span
              className="flex w-fit items-center gap-1 rounded-md bg-muted px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground"
              title={
                task.merged_into_task_id
                  ? `Merged ${new Date(task.merged_at ?? task.archived_at).toLocaleDateString()} — its comments, history and attachments are on the task it went to`
                  : `Archived ${new Date(task.archived_at).toLocaleDateString()} — hidden from the boards and the current-state reports`
              }
            >
              <Icon
                name={task.merged_into_task_id ? "Merge" : "Archive"}
                className="h-3 w-3"
              />
              {task.merged_into_task_id ? "Merged" : "Archived"}
            </span>
          ) : null}
          {renamingThis ? (
            <CardInput
              value={renaming.title}
              busy={renameBusyId === task.id}
              error={renameError}
              aria-label={`Rename ${task.title}`}
              onChange={(title) => setRenaming({ id: task.id, title })}
              onCancel={() => {
                setRenameError(null);
                closeRenameOf(task.id);
              }}
              onCommit={() => void commitRename(task)}
            />
          ) : (
            <TaskCardTitle completed={Boolean(task.completed_at)} className="truncate">
              {task.title}
            </TaskCardTitle>
          )}
        </div>
        {/* The chip row and the owner strip are the shared card vocabulary
            (WS-27s) — the same components /tasks draws, so a task looks like
            the same kind of thing in both. S6 added the two facts the row
            already carried and the card threw away: the priority the view's
            `shown_fields` has always asked for, and the tags by NAME in the
            colour their registry gives them, instead of a bare count. */}
        {/* WS-55 EA-12c — the agent run's state. Nothing without a run. */}
        {/* FORGE-W8: Ready shows in the same row. `empty:hidden` drops the row
            when this tab already marked that end seen. */}
        {task.agent_state || task.agent_ready ? (
          <div className="mt-1 flex flex-wrap items-center gap-1 empty:hidden">
            <AgentPill
              state={task.agent_state}
              clientVia={task.agent_client_via}
              memberEmail={task.agent_member_email}
              note={task.agent_note}
              waiting={task.agent_waiting}
              viewerEmail={me}
              labels={personLabels}
            />
            <AgentReady state={task.agent_state} ready={task.agent_ready} />
            {/* FLEET-4: the run waits on a limit. No key draws nothing. */}
            <PausedLimitChip limit={pausedLimitOf(task.paused_limit)} onTask resetsAt={task.paused_resets_at} />
          </div>
        ) : null}
        {agentLook.line ? (
          <p
            data-agent-line
            className="mt-1 flex min-w-0 items-center gap-1 text-[10px] text-muted-foreground"
            title={agentLook.line}
          >
            {agentLook.edge === "live" ? (
              <span aria-hidden className="agent-live-dot h-1.5 w-1.5 shrink-0 rounded-full bg-primary" />
            ) : null}
            {/* SW-32: the count "3 of 7" never truncates, the step does. */}
            {(() => {
              const split = splitPlanProgress(agentLook.line, task.agent_plan);
              return split ? (
                <>
                  <span className="truncate">{split.head}</span>
                  <span className="shrink-0 whitespace-nowrap">{split.tail}</span>
                </>
              ) : (
                <span className="truncate">{agentLook.line}</span>
              );
            })()}
          </p>
        ) : null}
        {/* SW-5: who holds the task, and since when. */}
        {task.held_by && isHeldByAgent(task) ? (
          <p
            data-agent-holder
            className="mt-1 min-w-0 truncate text-[10px] text-muted-foreground"
            // The live line above already names the session. The tooltip keeps
            // the session label too, and the visible text keeps the part that
            // truncation must not cut: who holds the task, and since when.
            title={holderLine(task.held_by, personLabels, undefined, undefined, task.agent_label)}
          >
            {holderLine(task.held_by, personLabels)}
          </p>
        ) : null}
        <TaskMeta chips={visibleChips(task, shownFields, undefined, tagHues, typeHues)} />
        {/* With no provider there is nothing to open, so there is no chip. */}
        {milestoneView.on && groupBy !== "milestone" && subBy !== "milestone" && task.milestone?.id ? (
          <MilestoneCardChip
            id={task.milestone.id}
            title={task.milestone.title ?? "Milestone"}
            onOpen={milestoneView.open}
          />
        ) : null}
        {/* WS-64 OP-11 — My tasks names the project of each card. */}
        {projectPath ? (
          <div className="mt-1 flex min-w-0">
            <ProjectPathChip path={projectPath(task)} isPrivate={projectPrivate?.(task) ?? false} />
          </div>
        ) : null}
        {composingHere ? (
          <CardInput
            value={subtaskTitle}
            busy={subtaskBusyId === task.id}
            error={subtaskError}
            placeholder="Subtask title"
            aria-label={`Add a subtask to ${task.title}`}
            onChange={setSubtaskTitle}
            onCancel={() => {
              setSubtaskError(null);
              closeComposerOf(task.id);
            }}
            onCommit={() => void commitSubtask(task)}
          />
        ) : null}
        <span className="flex items-center justify-between gap-2 text-[10px] text-muted-foreground">
          <span>{taskRef(task)}</span>
          <AvatarStack people={task.assignees} label={labelWith(personLabels)} />
        </span>
        {/* The hover strip, absolutely positioned over the footer above.
            ⚠️ LAST in the DOM on purpose. It is four extra tab stops per
            card, and drawn first they came BEFORE the card's own title — so
            tabbing a fifty-card board read out the actions before it read out
            what they would act on. Position is `absolute`, so moving it here
            changes the tab order and nothing else.
            Hidden while an input is open on this card: four buttons floating
            over a field you are typing in offer nothing, and one of them
            would discard what you typed. */}
        {editing ? null : (
          <TaskCardActions
            items={taskQuickActions(ctx)}
            actions={menuActions}
            ctx={ctx}
            onMore={(at) => setMenu({ ...at, task })}
            touch={phone}
          />
        )}
      </TaskCardShell>
    </li>
    );
  };

  if (columns.length === 0) {
    // S4 — the old copy named both causes in one sentence ("Clear a filter, or
    // this project has no statuses yet") and left the reader to work out which
    // one was theirs. `isFiltered` already knows, and off the status axis the
    // statuses are not what is missing at all.
    const copy = emptyStateCopy({
      canvas: "board",
      filtered: isFiltered(filters),
      onStatusAxis: groupBy === "status",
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

  /**
   * The ARCHIVE is a record, not a workspace.
   *
   * 🔴 **Creating a task here was a black hole.** `QuickAdd` writes a live
   * task; this view shows only archived ones. So a member typed a title,
   * pressed Enter, the row was created — and nothing appeared. No error, no
   * card, no hint that it had gone anywhere. Found by using the feature on
   * 2026-09-21, not by a test.
   *
   * Dragging has the same shape one step further on: `dropRefusal` already
   * refuses an archived TASK, but the empty-lane placeholder asks it without
   * one and so cheerfully said "Drop here" over a shelf.
   */
  const shelf = filters.archived;
  const droppable =
    !shelf && dropRefusal(groupBy, laned ? subBy : null) === null;
  const hidden = swimlanes ? hiddenLaneCount(swimlanes) : 0;

  return (
    <div
      tabIndex={0}
      onKeyDown={onKeyDown}
      className="outline-none"
      aria-label="Task board — arrow keys move, Shift extends the selection, Enter opens"
    >
      {/* MOB-11 (task 2004): a phone draws no Statuses row. The status tabs are
          its first row, and "Manage this project" in the title row holds the
          Statuses item. Desktop keeps the button. */}
      {onManageStatuses && groupBy === "status" && !phone ? (
        <div className="sticky left-0 flex w-fit items-center gap-2 px-3 pt-2">
          <Button
            variant="ghost"
            size="sm"
            icon="Columns3"
            onClick={onManageStatuses}
          >
            Statuses
          </Button>
        </div>
      ) : null}

      {laned ? (
        <div className="sticky left-0 flex w-fit items-center gap-2 px-3 pt-2">
          <Button
            variant={lanes.showEmptyLanes ? "secondary" : "ghost"}
            size="sm"
            aria-pressed={lanes.showEmptyLanes}
            onClick={() => onShowEmptyLanes(!lanes.showEmptyLanes)}
          >
            Show empty lanes
          </Button>
          {!lanes.showEmptyLanes && hidden > 0 ? (
            <span className="text-xs text-muted-foreground">
              {hidden} empty {hidden === 1 ? "lane" : "lanes"} hidden
            </span>
          ) : null}
        </div>
      ) : null}

      {!laned && phone ? (
        <div
          data-status-tabs-board=""
          onTouchStart={(event) => {
            const touch = event.touches[0];
            swipe.current = { x: touch.clientX, y: touch.clientY };
          }}
          onTouchEnd={(event) => {
            const from = swipe.current;
            swipe.current = null;
            if (!from) return;
            const touch = event.changedTouches[0];
            const dir = swipeDirection(touch.clientX - from.x, touch.clientY - from.y);
            if (dir) setChosenTab(stepTab(tabs, shownTab, dir));
          }}
        >
          {/* z-[5], not z-10: the header row (AppTopBar, relative z-10 in the glass
              look) holds the "Manage this project" menu. An equal layer, later in
              the tree, painted this strip over the menu's Custom fields and
              Statuses rows on a phone (MOB-11, task 2004). */}
          <div className="sticky top-0 z-[5] border-b border-border bg-background px-3 py-1.5">
            <ScrollStrip label="Statuses" className="gap-1.5" revealKey={shownTab ?? ""}>
              {tabs.map((tab) => (
                <Button
                  key={tab.key}
                  variant="ghost"
                  size="sm"
                  selected={tab.key === shownTab}
                  onClick={() => setChosenTab(tab.key)}
                >
                  {tab.label}
                  <span className="ml-1 tabular-nums opacity-70">{tab.count}</span>
                </Button>
              ))}
            </ScrollStrip>
          </div>
          <div className="p-3 [&>[role=group]]:w-full">
            {columns
              .filter((column) => column.key === shownTab)
              .map((column) => (
                <BoardColumn
                  key={column.key}
                  {...targetProps(column.key, column.tasks, null)}
                  as="ul"
                  {...(DESIGN_REFRESH ? { "data-rf-lane": "" } : {})}
                  header={null}
                  totals={
                    column.milestone ? (
                      <MilestoneColumnLine head={column.milestone} onOpen={milestoneView.open} />
                    ) : undefined
                  }
                  aria-label={column.label}
                  dropTarget={false}
                  empty={
                    column.tasks.length > 0
                      ? undefined
                      : shelf
                        ? "Nothing archived in this lane"
                        : waitingOnMe
                          ? WAITING_ON_ME_EMPTY
                          : agentWork
                            ? AGENT_WORK_EMPTY
                            : nothingHere(column)
                  }
                  addLabel={`Add to ${column.label}`}
                  onAdd={
                shelf || !canQuickAdd || column.key === HIDDEN_MILESTONE
                  ? undefined
                  : (title) => quickAdd(title, column.key, null)
              }
                >
                  {cellCards(column.key, column.tasks, null)}
                  {columnMore(column.key, column.tasks.length)}
                </BoardColumn>
              ))}
          </div>
        </div>
      ) : !laned ? (
        <Board scroll="parent">
          {columns.map((column, columnIndex) => (
            <BoardColumn
              key={column.key}
              {...targetProps(column.key, column.tasks, null)}
              as="ul"
              {...(DESIGN_REFRESH ? { "data-rf-lane": "" } : {})}
              // CRM-C2: the shared lane. The colour is the inset chip, so no
              // stripe meets the round corner. The count says how many of
              // the cards drawn are subtasks.
              header={{
                accent: columnAccents[columnIndex],
                title: column.label,
                // #918: the server's count of the lane, not the rows held.
                count: columnTotals?.get(column.key) ?? column.tasks.length,
                ...shortCount(column),
                countTitle: columnCountTitle(column.tasks, column.label),
                ...shortTitle(column),
                icon: column.milestone ? "Diamond" : undefined,
              }}
              totals={
                column.milestone ? (
                  <MilestoneColumnLine head={column.milestone} onOpen={milestoneView.open} />
                ) : undefined
              }
              dropTarget={isDropTarget(null, column.key)}
              overlay={refusalOverlay(null, column.key)}
              empty={
                column.tasks.length > 0
                  ? undefined
                  : shelf
                    ? "Nothing archived in this lane"
                    : waitingOnMe
                      ? WAITING_ON_ME_EMPTY
                      : agentWork
                        ? AGENT_WORK_EMPTY
                        : droppable
                        ? "Drop here"
                        : nothingHere(column)
              }
              // No composer on the shelf — see `shelf` above.
              addLabel={`Add to ${column.label}`}
              onAdd={
                shelf || !canQuickAdd || column.key === HIDDEN_MILESTONE
                  ? undefined
                  : (title) => quickAdd(title, column.key, null)
              }
            >
              {cellCards(column.key, column.tasks, null)}
              {columnMore(column.key, column.tasks.length)}
            </BoardColumn>
          ))}
        </Board>
      ) : (
        <div className="w-max min-w-full p-3">
          <div className="min-w-max">
            {/* Column heads once, up top — every lane below shares them. Each
                head is the same chip a flat column draws (CRM-C2), with no
                left bar. */}
            <div className="mb-2 flex gap-3" {...(DESIGN_REFRESH ? { "data-rf-heads": "" } : {})}>
              {columns.map((column, columnIndex) => (
                <BoardHeaderCell
                  key={column.key}
                  header={{
                    accent: columnAccents[columnIndex],
                    title: column.label,
                    count: columnTotals?.get(column.key) ?? column.tasks.length,
                    ...shortCount(column),
                    countTitle: columnCountTitle(column.tasks, column.label),
                    ...shortTitle(column),
                    icon: column.milestone ? "Diamond" : undefined,
                  }}
                  totals={
                    column.milestone ? (
                      <MilestoneColumnLine head={column.milestone} onOpen={milestoneView.open} />
                    ) : undefined
                  }
                />
              ))}
            </div>

            {(shownLanes ?? []).map((lane) => {
              const folded = collapsed.has(lane.key);
              return (
                <section key={lane.key} className="mb-2">
                  {lane.milestone ? (
                    <div className="px-1.5 py-1 text-sm">
                      <MilestoneGroupTitle
                        head={lane.milestone}
                        count={lane.total}
                        folded={folded}
                        onToggle={() => onToggleLane(lane.key)}
                        onOpen={milestoneView.open}
                      />
                    </div>
                  ) : (
                  <button
                    type="button"
                    onClick={() => onToggleLane(lane.key)}
                    aria-expanded={!folded}
                    className="flex w-full items-center gap-1.5 rounded-md px-1.5 py-1 text-left text-sm font-medium text-foreground hover:bg-muted"
                  >
                    <Icon name={folded ? "ChevronRight" : "ChevronDown"} size={14} />
                    <span className="truncate">{lane.label}</span>
                    <span className="text-xs font-normal text-muted-foreground">
                      {lane.total}
                      {laneMore(lane.total)}
                    </span>
                  </button>
                  )}
                  {folded ? null : (
                    <div className="mt-1 flex gap-3">
                      {lane.cells.map((cell, columnIndex) => {
                        const column = columns[columnIndex];
                        return (
                          // A swimlane cell is a lane with no header: the
                          // head row above names its column (CRM-C2).
                          <BoardColumn
                            key={column.key}
                            {...targetProps(column.key, cell, lane.key)}
                            as="ul"
                            {...(DESIGN_REFRESH ? { "data-rf-lane": "" } : {})}
                            header={null}
                            aria-label={`${column.label} · ${lane.label}`}
                            dropTarget={isDropTarget(lane.key, column.key)}
                            overlay={refusalOverlay(lane.key, column.key)}
                            empty={
                              cell.length > 0
                                ? undefined
                                : shelf || waitingOnMe || agentWork
                                  ? "—"
                                  : droppable
                                    ? "Drop here"
                                    : "—"
                            }
                            addLabel={`Add to ${column.label} · ${lane.label}`}
                            onAdd={
                              shelf || !canQuickAdd || column.key === HIDDEN_MILESTONE || lane.key === HIDDEN_MILESTONE
                                ? undefined
                                : (title) => quickAdd(title, column.key, lane.key)
                            }
                          >
                            {cellCards(column.key, cell, lane.key)}
                          </BoardColumn>
                        );
                      })}
                    </div>
                  )}
                </section>
              );
            })}
            {shownLanes && shownLanes.length === 0 ? (
              <p className="p-3 text-sm text-muted-foreground">
                Every lane is empty. Turn on “Show empty lanes” to see them.
              </p>
            ) : null}
          </div>
        </div>
      )}

      {/* One menu for the whole board, positioned at the pointer — not one per
          card. The flat/laned branches both raise it, so it lives out here. */}
      {menu ? (
        <ContextMenu
          x={menu.x}
          y={menu.y}
          items={menuItems(menu.task)}
          onClose={() => setMenu(null)}
        />
      ) : null}
    </div>
  );
}
