"use client";

/**
 * Projects · the spreadsheet layout (WS-27x).
 *
 * The same task set as the board and the list, read from the same endpoint —
 * one row per task, columns = the view's shown fields (plus Title), which is
 * the same `shown_fields` set the chip gate reads, so the table and the cards
 * can never disagree about what a view surfaces.
 *
 * Every cell edit drives the EXISTING write paths: `PATCH /tasks/{id}` for
 * status, dates, priority and custom fields, `PUT …/assignees` for people —
 * the same validation, the same `field_change` activity and the same revert
 * as an edit typed into the panel. There is no table-only write path.
 *
 * Sorting is the server's (`lib/table.nextSort` maps a header click onto the
 * gateway's `TASK_SORTS` keys — status is the WS-27w semantic sort); the page
 * owns the fetch, so the sort state lives there and arrives as a prop.
 *
 * Subtasks follow the view's Subtasks setting (D-PM-38, `lib/subtaskView`).
 * Nested draws them under their parent through `@/lib/taskTree`, and the
 * collapse state is local. Separate draws them flat. Hidden leaves them out.
 * An orphan, and every Separate subtask, carries the "↳ Parent" crumb. The
 * list draws its rows through the same `subtaskSections`, so the two canvases
 * show the same row set for the same input. The keyboard walks a CELL
 * cursor (`lib/tableCursor`) — arrows move the ring, Enter edits (or opens
 * the panel where a cell has no editor), Esc cancels back to cursor mode.
 * Every group ends in the WS-27y quick-add, pre-filled with the group's value.
 */

import { ControlLink } from "@/components/ControlLink";
import Icon from "@/components/Icon";
import { StatusChip } from "@/components/StatusChip";
import {
  AvatarStack,
  NestedRowMark,
  ParentCrumb,
  PriorityChip,
} from "@/components/TaskMeta";
import { Input } from "@/components/ui/Input";
import SelectButton from "@/components/ui/SelectButton";
import { useToast } from "@/components/ui/Toast";
import { Checkbox } from "@/components/ui/Checkbox";
import {
  TASK_SOURCES,
  type TaskSource,
  durationLabel,
  priorityChip,
  pullRequestChip,
} from "@/lib/taskCard";
import { useMemo, useRef, useState } from "react";

import { typeWord } from "../lib/taskEpic";
import { accentForStatus } from "../lib/accent";
import type { FieldRow, StatusRow, TaskRow, TaskTypeRow } from "../lib/api";
import { projectsApi } from "../lib/api";
import { parseAssignees } from "../lib/assignees";
import { sortForView } from "../lib/board";
import { taskDeepLink, taskRef } from "../lib/card";
import { type FieldDef, displayValue, toInput, toWire } from "../lib/customFields";
import {
  EMPTY_FILTERS,
  type Filters,
  type GroupBy,
  type SubtaskMode,
  type TaskGroup,
  UNSET,
  isFiltered,
  labelWith,
  toQuery,
} from "../lib/grouping";
import { HIDDEN_MILESTONE, crumbRepeatsHeader } from "../lib/milestoneGroups";
import { dueDayOf, dueInstantForDay, quickAddPrefill } from "../lib/quickAdd";
import {
  MATRIX_FLAG_OPTIONS,
  type MatrixFlags,
  flagsOf,
  flagsPatch,
  taskCell,
} from "../lib/matrix";
import {
  type TableColumn,
  type TableSort,
  customKeyOf,
  nextSort,
  tableColumns,
} from "../lib/table";
import { type Fold, collapsedNow, subtaskSections, toggleFold } from "../lib/subtaskView";
import { NO_CELL, clampCell, stepCell } from "../lib/tableCursor";
import { ProjectPathChip } from "./ProjectPathChip";
import { MilestoneGroupTitle } from "./MilestoneHeading";
import { useMilestoneView } from "./milestoneView";
import { QuickAdd } from "./QuickAdd";
import { useFlash } from "./useFlash";
import { useTaskUndo } from "./useTaskUndo";
import { useSubtaskComplete } from "./useSubtaskComplete";

/** The columns whose cells open an editor on Enter (or a click). */
const EDITABLE = new Set(["status", "assignees", "due_at", "start_date", "importance"]);

function isEditable(column: TableColumn): boolean {
  if (EDITABLE.has(column.key)) return true;
  // Custom fields: everything but multi_select, whose chips need more room
  // than a cell — it stays read-only here, editable from the panel.
  return Boolean(column.def && column.def.field_type !== "multi_select");
}

interface Props {
  groups: TaskGroup[];
  groupBy: GroupBy;
  /**
   * D-PM-38 — how this table draws a subtask: the canvas's effective mode,
   * resolved by the page (`subtaskView.effectiveSubtaskMode`).
   */
  subtasks: SubtaskMode;
  /**
   * The view's filters, for one rule only: a NEW filter opens every
   * collapsed parent, so a matching subtask is not hidden under one.
   */
  filters?: Filters;
  statuses: StatusRow[];
  /** WS-27l — the root's custom field definitions, for custom columns. */
  fields: FieldRow[];
  /**
   * WS-27bh — the root's task types.
   *
   * ⚠️ Needed because `type` joined `DEFAULT_SHOWN`, so this table now draws
   * a Type column for a view that expressed no opinion. Without the registry
   * the cell falls through to the custom-field arm and renders "—" on every
   * row: a column of nothing, which reads as missing DATA rather than a
   * missing prop.
   */
  taskTypes?: readonly TaskTypeRow[];
  /** WS-27x — the view's shown fields; columns are derived from it. */
  shownFields: readonly string[];
  /** Header sort — held by the page, which owns the fetch it drives. */
  sort: TableSort | null;
  onSort: (next: TableSort | null) => void;
  /** Where a quick-added task is created (the selected node). */
  projectId: string;
  onCreated: (task: TaskRow) => void;
  /** A cell edit landed — merge the fresh row into the page's task list. */
  onSaved: (task: TaskRow) => void;
  /**
   * D-PM-38 (S5) — completing a parent with its subtasks changed OTHER rows
   * too, so the page reads its list again. Absent, only the row merges.
   */
  onReload?: () => void;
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
   * WS-64 OP-11 — the path of the project a row sits in, and the statuses a
   * row's status cell may pick from. My tasks passes both, because its rows
   * come from many projects and each project has its own statuses. Absent,
   * the table reads `statuses` for every row and draws no chip.
   */
  projectPath?: (task: TaskRow) => readonly string[] | null;
  /** OP-12b — true when the task sits in the private space. The chip then wears a lock. */
  projectPrivate?: (task: TaskRow) => boolean;
  statusesFor?: (task: TaskRow) => readonly StatusRow[];
  /**
   * WS-64 OP-11 fix round. False hides the quick adds: My tasks spans many
   * projects, so a group names no home for a new task. Default true.
   */
  canQuickAdd?: boolean;
}

export function TableView({
  groups,
  taskTypes,
  groupBy,
  subtasks,
  filters = EMPTY_FILTERS,
  statuses,
  fields,
  shownFields,
  sort,
  onSort,
  projectId,
  onCreated,
  onSaved,
  onReload,
  onSelect,
  personLabels,
  projectPath,
  projectPrivate,
  statusesFor,
  canQuickAdd = true,
}: Props) {
  // WS-27ak(3) — a cell edit on a spreadsheet is the mutation furthest from
  // wherever the one inline error line is drawn; see `saveCell`.
  const toast = useToast();
  // D-PM-38 decision 2 (S5) — a status cell into Done asks about subtasks.
  const subtaskComplete = useSubtaskComplete();
  // UNDO-1 — a cell edit offers Undo through the shared stack.
  const taskUndo = useTaskUndo();
  // The collapse state, stamped with the filter it was made under
  // (`subtaskView.collapsedNow`).
  const [fold, setFold] = useState<Fold>({ key: "", ids: new Set() });
  const filterKey = JSON.stringify(toQuery(filters));
  const filtered = isFiltered(filters);
  const collapsed = collapsedNow(fold, filterKey, filtered);
  const [cell, setCell] = useState(NO_CELL);
  const [error, setError] = useState<string | null>(null);
  const gridRef = useRef<HTMLDivElement | null>(null);
  const { flash, attach, scrollTo } = useFlash();

  const statusById = useMemo(
    () => new Map(statuses.map((s) => [s.id, s])),
    [statuses]
  );

  // A Map, like `statusById` above. The first version ran `.find()` inside
  // `readOnlyCell`, i.e. once per row per render — O(rows × types). The cost
  // is small today; the inconsistency beside a Map four lines up is the part
  // worth fixing.
  const typeById = useMemo(
    () => new Map((taskTypes ?? []).map((t) => [t.id, t])),
    [taskTypes]
  );

  const columns = useMemo(
    () => tableColumns(shownFields, fields as FieldDef[]),
    [shownFields, fields]
  );
  // Title is always drawn — a table of chips with no names is not a table.
  const colCount = 1 + columns.length;

  // Sections in render order. With a header sort active the server already
  // ordered the page and that order is kept; otherwise each group falls back
  // to the view's own hand-arranged order, exactly as the list does.
  //
  // ⚠️ `subtaskSections` is the list's function too. One input, one row set,
  // on both canvases (D-PM-38). Its `count` is the group's size, not the rows
  // drawn, so a collapsed parent does not shrink the heading (B7).
  const sections = useMemo(
    () =>
      subtaskSections(groups, subtasks, collapsed, (tasks) =>
        sort ? tasks : sortForView(tasks)
      ),
    [groups, subtasks, sort, collapsed]
  );

  // The cursor's world: every rendered row, in render order.
  const flatRows = useMemo(
    () => sections.flatMap((section) => section.rows),
    [sections]
  );

  // Clamped at READ time rather than synced by an effect — the rows and
  // columns both shrink under the cursor (reloads, a field hidden mid-flight).
  const at = clampCell(flatRows.length, colCount, cell);

  const total = sections.reduce((sum, section) => sum + section.count, 0);
  // WS-39 EM-7: the headers of the milestone groups, and the way to open one.
  const milestoneView = useMilestoneView();
  const headOf = (key: string) =>
    groupBy === "milestone" ? milestoneView.heads.find((h) => h.id === key) : undefined;
  const headed = sections.some((section) => headOf(section.key));

  function toggleCollapse(taskId: string) {
    setFold((current) => toggleFold(current, filterKey, filtered, taskId));
  }

  function closeEditor() {
    setCell((current) => ({ ...current, editing: false }));
    gridRef.current?.focus();
  }

  /**
   * WS-27ak(3) — the second call site of the toast primitive.
   *
   * A table is where the gap was widest: the edit happens in a cell that may
   * be a thousand pixels from the single inline error line this component
   * draws, and on success the only signal was a row flash that is gone in
   * 600ms and absent entirely if the row scrolled.
   *
   * Keyed on the TASK, so editing three cells of one row in a row mutates one
   * toast rather than stacking three — and editing three different rows still
   * says three things, because they are three facts.
   *
   * ⚠️ `setError` stays; see `TaskPanel.changeStatus` for the argument.
   */
  async function saveCell(task: TaskRow, patch: Record<string, unknown>) {
    setError(null);
    try {
      const keys = Object.keys(patch);
      if (keys.length === 1 && typeof patch.status_id === "string") {
        // OP-11 fix round: the lanes of the ROW'S OWN project. My tasks holds
        // rows of many projects, and a Done lane that no loaded row uses is
        // not in the merged `statuses`, so the ask was skipped there.
        const asked = await subtaskComplete.changeStatus(
          task, patch.status_id, statusesFor?.(task) ?? statuses, () => onReload?.(),
        );
        if (asked) {
          onSaved(asked);
          flash(task.id);
          closeEditor();
          return;
        }
      }
      // UNDO-1 (fix round 1, finding 5) — ONE toast: the Undo toast takes
      // the key of the save toast, so it replaces it in place.
      const toastKey = `projects:task-edit:${task.id}`;
      const fresh = await toast.promise(projectsApi.patchTask(task.id, patch), {
        key: toastKey,
        loading: "Saving…",
        success: (row) => `Saved “${row.title}”`,
        error: "Couldn't save that edit",
        errorAction: { label: "Retry", onClick: () => void saveCell(task, patch) },
      });
      onSaved(fresh);
      taskUndo.edited(task, patch, fresh, {
        label: `edited ${task.title}`,
        receipt: `Saved “${fresh.title}”`,
        after: () => onReload?.(),
        toastKey,
      });
      flash(task.id);
    } catch (err) {
      setError(String((err as Error).message));
    }
    closeEditor();
  }

  async function saveAssignees(task: TaskRow, raw: string) {
    setError(null);
    try {
      const result = await projectsApi.setAssignees(task.id, parseAssignees(raw));
      onSaved({ ...task, assignees: result.assignees });
      taskUndo.assigneesEdited(task.id, task.assignees ?? [], result.assignees, {
        label: `changed assignees of ${task.title}`,
        after: () => onReload?.(),
        added: result.members_added,
      });
      flash(task.id);
    } catch (err) {
      setError(String((err as Error).message));
    }
    closeEditor();
  }

  async function quickAdd(title: string, groupKey: string) {
    const plan = quickAddPrefill(groupBy, groupKey, headOf(groupKey)?.project_id);
    const created = await projectsApi.createTask({
      project_id: projectId,
      title,
      ...plan.create,
    });
    if (plan.assignees?.length) {
      // Best-effort, as on the list: the task exists; a failed PUT leaves it
      // honestly unassigned rather than inviting a duplicate-creating retry.
      try {
        await taskUndo.assignNew(created, plan.assignees, () => onCreated(created));
      } catch {
        /* the table will show where it actually landed */
      }
    }
    flash(created.id);
    onCreated(created);
  }

  function onKeyDown(event: React.KeyboardEvent) {
    // Keystrokes inside an editor (or the quick-add) belong to it; the cell
    // editors surrender only Esc, via their own handlers.
    if (
      (event.target as HTMLElement).closest(
        "input, textarea, select, [contenteditable=true]"
      )
    )
      return;
    if (event.key === "Enter" && at.row >= 0 && !at.editing) {
      const column = at.col === 0 ? null : columns[at.col - 1];
      if (!column || !isEditable(column)) {
        // A cell with no editor: Enter opens the task, like the list's row
        // cursor would.
        event.preventDefault();
        onSelect(flatRows[at.row].task);
        return;
      }
    }
    const next = stepCell(flatRows.length, colCount, at, event.key);
    if (!next) return;
    event.preventDefault();
    setCell(next);
    if (next.row >= 0 && next.row !== at.row) scrollTo(flatRows[next.row].task.id);
  }

  function header(column: TableColumn) {
    if (!column.sortKey) {
      return <span>{column.label}</span>;
    }
    const active = sort?.key === column.sortKey;
    return (
      <button
        type="button"
        onClick={() => onSort(nextSort(sort, column.sortKey))}
        aria-label={`Sort by ${column.label}`}
        title={
          active
            ? sort?.dir === "asc"
              ? `Sorted by ${column.label}, ascending — click for descending`
              : `Sorted by ${column.label}, descending — click to clear`
            : `Sort by ${column.label}`
        }
        className="inline-flex items-center gap-1 hover:text-foreground"
      >
        {column.label}
        <Icon
          name={active ? (sort?.dir === "asc" ? "ArrowUp" : "ArrowDown") : "ChevronsUpDown"}
          size={12}
          className={active ? "text-foreground" : "opacity-50"}
          aria-hidden
        />
      </button>
    );
  }

  function readOnlyCell(task: TaskRow, column: TableColumn): React.ReactNode {
    switch (column.key) {
      case "status": {
        // WS-27ad — the shared pill, not a bare word. Same fact, same
        // appearance, whichever of the two apps you are reading it in.
        const status = statusById.get(task.status_id);
        return status ? (
          <StatusChip accent={accentForStatus(status)} label={status.name} />
        ) : (
          "—"
        );
      }
      case "type": {
        // Name, not uuid — and no name rather than the uuid when the type was
        // deleted after the task was written. `taskFacts` takes the same
        // decision for the card chip; both refuse to render an id.
        const type = task.type_id ? typeById.get(task.type_id) : undefined;
        return type ? typeWord(type) : "—";
      }
      case "source":
        // ⚠️ `source` joined FIELD_KEYS, so the Fields menu offers a Source
        // column. Without this arm the switch fell to the custom-field
        // default and drew "—" on every row, while the CSV export of the
        // SAME view printed the real word — the screen and the file
        // disagreeing about one column. The stored word, not a label, for
        // `importance`'s reason: the display vocabulary lives in the chip.
        // ⚠️ The chip's LABEL, not the stored word, and never "—".
        //
        // `readOnlyCell` renders the priority level's label four arms above, so
        // "screen shows the label, file shows the stored value" is already
        // this switch's rule and `export._render` already obeys it. The first
        // version printed the raw column, so the table read "import" beside a
        // chip reading "Imported" — and mapped `manual` to "—", which in
        // every other arm here means NO VALUE. `source` is NOT NULL DEFAULT
        // 'manual', so that made "manual" and "missing" indistinguishable.
        //
        // An unknown future value reads as "Manual" rather than leaking the
        // raw column, which matches the chip's silence for one.
        return TASK_SOURCES[task.source as TaskSource]?.label ?? "Manual";
      case "assignees":
        return task.assignees?.length ? (
          <AvatarStack people={task.assignees} label={labelWith(personLabels)} />
        ) : (
          "—"
        );
      case "due_at":
        return task.due_at ? new Date(task.due_at).toLocaleDateString() : "—";
      case "start_date":
        // A floating DATE — shown as stored, never routed through `new
        // Date()`, which would move it a day west of Greenwich (see api.ts).
        return task.start_date ? task.start_date.slice(0, 10) : "—";
      case "importance":
        // D78 — the matrix level. Computed, so it moves with the due date.
        // THE priority chip, as My Tasks' Priority column draws it.
        return <PriorityChip chip={priorityChip(taskCell(task))} />;
      case "subtasks": {
        const counts = task.subtasks;
        return counts && counts.total > 0 ? `${counts.done}/${counts.total}` : "—";
      }
      case "blocked":
        return task.blocked_by_count ? String(task.blocked_by_count) : "—";
      case "pr":
        // WS-55 EA-13d. The chip's own words, from the ONE descriptor, so the
        // column and the card cannot read the same pull request two ways.
        return pullRequestChip(task.pr)?.label ?? "—";
      case "tags":
        return task.tags?.length ? task.tags.join(", ") : "—";
      case "attachments":
        // Counted only on the single-task read (WS-27i); the list rows this
        // table draws honestly do not know.
        return "—";
      case "estimate":
        return durationLabel(task.estimate_mins) || "—";
      case "created_at":
        return task.created_at ? new Date(task.created_at).toLocaleDateString() : "—";
      default: {
        const key = customKeyOf(column.key);
        if (!key || !column.def) return "—";
        return displayValue(column.def, (task.custom_fields ?? {})[key]);
      }
    }
  }

  function editorCell(task: TaskRow, column: TableColumn): React.ReactNode {
    if (column.key === "status") {
      return (
        // ⚠️ `autoOpen`, and it is a fix rather than parity. The native
        // `<select>` this replaced took `autoFocus`, which focuses a select
        // and does NOT open it — so editing one cell was click the cell,
        // then click the control. `onClose` puts the cell back whether the
        // member picked, pressed Escape, or clicked away.
        <SelectButton
          autoOpen
          onClose={closeEditor}
          label={`Status of ${task.title}`}
          widthClass="w-full"
          value={task.status_id}
          onChange={(next) => void saveCell(task, { status_id: next })}
          options={(statusesFor?.(task) ?? statuses).map((s) => ({ value: s.id, label: s.name }))}
        />
      );
    }
    if (column.key === "importance") {
      return (
        <SelectButton
          autoOpen
          onClose={closeEditor}
          // D78 — the level is computed, so the editor sets its two stated
          // inputs. Urgent comes from the Due column.
          label={`Priority flags of ${task.title}`}
          widthClass="w-full"
          value={flagsOf(task)}
          onChange={(next) => {
            // Only what changed, so a stored 3 is not rewritten as 2.
            const patch = flagsPatch(next as MatrixFlags, task);
            if (Object.keys(patch).length) void saveCell(task, patch);
            else closeEditor();
          }}
          options={MATRIX_FLAG_OPTIONS.map((option) => ({
            value: option.value,
            label: option.label,
          }))}
        />
      );
    }
    if (column.key === "assignees") {
      return (
        <CellText
          label={`Assignees of ${task.title}`}
          defaultValue={(task.assignees ?? []).join(", ")}
          placeholder="email or agent:name, comma-separated"
          onCommit={(value) => void saveAssignees(task, value)}
          onCancel={closeEditor}
        />
      );
    }
    if (column.key === "due_at") {
      return (
        <CellText
          label={`Due date of ${task.title}`}
          type="date"
          defaultValue={task.due_at ? dueDayOf(task.due_at) : ""}
          onCommit={(value) =>
            // Noon local, the calendar quick-add's rule (`dueInstantForDay`),
            // so the chosen day survives every viewer's timezone.
            void saveCell(task, { due_at: value ? dueInstantForDay(value) : null })
          }
          onCancel={closeEditor}
        />
      );
    }
    if (column.key === "start_date") {
      return (
        <CellText
          label={`Start date of ${task.title}`}
          type="date"
          defaultValue={task.start_date ? task.start_date.slice(0, 10) : ""}
          // A floating DATE: sent as the bare `YYYY-MM-DD`, never an instant.
          onCommit={(value) => void saveCell(task, { start_date: value || null })}
          onCancel={closeEditor}
        />
      );
    }
    const key = customKeyOf(column.key);
    const def = column.def;
    if (!key || !def) return readOnlyCell(task, column);
    const stored = (task.custom_fields ?? {})[key];
    if (def.field_type === "boolean") {
      return (
        <Checkbox
          autoFocus
          aria-label={`${def.name} of ${task.title}`}
          defaultChecked={stored === true}
          onChange={(e) =>
            void saveCell(task, { custom_fields: { [key]: e.target.checked } })
          }
          onBlur={closeEditor}
          onKeyDown={(e) => {
            if (e.key === "Escape") closeEditor();
          }}
        />
      );
    }
    if (def.field_type === "select") {
      return (
        <SelectButton
          autoOpen
          onClose={closeEditor}
          label={`${def.name} of ${task.title}`}
          widthClass="w-full"
          value={String(toInput("select", stored))}
          onChange={(next) =>
            void saveCell(task, {
              custom_fields: { [key]: toWire("select", next) },
            })
          }
          options={[
            { value: "", label: "— not set —" },
            ...def.options.map((option) => ({ value: option, label: option })),
          ]}
        />
      );
    }
    return (
      <CellText
        label={`${def.name} of ${task.title}`}
        type={
          def.field_type === "number"
            ? "number"
            : def.field_type === "date"
              ? "date"
              : def.field_type === "url"
                ? "url"
                : "text"
        }
        defaultValue={String(toInput(def.field_type, stored))}
        onCommit={(value) =>
          void saveCell(task, {
            custom_fields: { [key]: toWire(def.field_type, value) },
          })
        }
        onCancel={closeEditor}
      />
    );
  }

  if (total === 0 && !headed) {
    return (
      <div className="p-6">
        <p className="mb-2 text-sm text-muted-foreground">No tasks here yet.</p>
        {/* No group to land in, so the UNSET sentinel: every axis maps it to
            the empty plan, and the server assigns the default status. */}
        {canQuickAdd ? (
          <QuickAdd
            label="Add a task"
            onAdd={(title) => quickAdd(title, UNSET)}
            className="max-w-md"
          />
        ) : null}
      </div>
    );
  }

  return (
    <div
      ref={gridRef}
      tabIndex={0}
      onKeyDown={onKeyDown}
      className="page-card page-card-gap glass:min-w-(--page-card-min) outline-none"
      aria-label="Task table — arrow keys move the cell cursor, Enter edits, Esc cancels"
    >
      {error ? (
        <p className="sticky left-0 border-b border-border bg-muted px-3 py-2 text-xs text-foreground">
          {error}
        </p>
      ) : null}
      <table className="w-full min-w-[640px] text-sm">
        <thead className="border-b border-border text-left text-xs text-muted-foreground">
          <tr>
            <th className="px-3 py-2 font-medium">
              {header({ key: "title", label: "Title", sortKey: "title" })}
            </th>
            {columns.map((column) => (
              <th key={column.key} className="px-3 py-2 font-medium">
                {header(column)}
              </th>
            ))}
          </tr>
        </thead>
        {sections.map((section, sectionIndex) => {
          // This section's first row's index in the cursor's flat world.
          const base = sections
            .slice(0, sectionIndex)
            .reduce((sum, s) => sum + s.rows.length, 0);
          return (
            <tbody key={section.key}>
              {groupBy === "none" ? null : (
                <tr className="bg-muted">
                  <th
                    colSpan={colCount}
                    className="px-3 py-1.5 text-left text-xs font-medium text-foreground"
                  >
                    {headOf(section.key) ? (
                      <MilestoneGroupTitle
                        head={headOf(section.key)!}
                        count={section.count}
                        onOpen={milestoneView.open}
                      />
                    ) : (
                    <>
                    {section.label}
                    {/* B7 — every task in the group, whatever is collapsed.
                        It used to be the rows drawn, so closing a parent
                        made the group look smaller than it is. */}
                    <span
                      className="ml-2 font-normal text-muted-foreground"
                      title={
                        groupBy === "milestone" && milestoneView.more && section.count > 0
                          ? `${section.count} loaded, more tasks can load`
                          : `${section.count} task${section.count === 1 ? "" : "s"} in ${section.label}`
                      }
                    >
                      {section.count}
                      {groupBy === "milestone" && milestoneView.more && section.count > 0 ? "+" : ""}
                    </span>
                    </>
                    )}
                  </th>
                </tr>
              )}
              {section.rows.map((row, rowIndex) => {
                const task = row.task;
                const flatIndex = base + rowIndex;
                const cursorHere = at.row === flatIndex;
                return (
                  <tr
                    key={task.id}
                    ref={attach(task.id)}
                    className={`border-b border-border last:border-0 hover:bg-muted ${
                      cursorHere ? "bg-muted/60" : ""
                    }`}
                  >
                    <td
                      onClick={() => {
                        setCell({ row: flatIndex, col: 0, editing: false });
                        onSelect(task);
                      }}
                      className={`cursor-pointer px-3 py-2 text-foreground ${
                        cursorHere && at.col === 0 ? "ring-2 ring-inset ring-ring" : ""
                      }`}
                    >
                      <span
                        className="flex min-w-0 flex-col"
                        style={{ paddingLeft: `${row.depth * 1.25}rem` }}
                      >
                      <span className="flex items-center gap-1">
                        {row.childCount > 0 ? (
                          <button
                            type="button"
                            aria-label={
                              collapsed.has(task.id)
                                ? `Expand ${row.childCount} sub-tasks of ${task.title}`
                                : `Collapse sub-tasks of ${task.title}`
                            }
                            aria-expanded={!collapsed.has(task.id)}
                            onClick={(e) => {
                              e.stopPropagation();
                              toggleCollapse(task.id);
                            }}
                            className="rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                          >
                            <Icon
                              name={
                                collapsed.has(task.id) ? "ChevronRight" : "ChevronDown"
                              }
                              size={12}
                              aria-hidden
                            />
                          </button>
                        ) : (
                          <NestedRowMark depth={row.depth} />
                        )}
                        <span className="text-muted-foreground">
                          {taskRef(task) ?? ""}
                        </span>
                        {/* WS-27al(1) — a real `<a href>` on the title, so
                            cmd/ctrl/shift/middle-click open the task in a new
                            tab. A plain click is intercepted and does exactly
                            what the cell's own handler does: park the cursor
                            here and open the panel. It cannot delegate to that
                            handler by bubbling, because a modified click must
                            NOT open the panel as well as the tab. */}
                        <ControlLink
                          href={taskDeepLink(task)}
                          onActivate={() => {
                            setCell({ row: flatIndex, col: 0, editing: false });
                            onSelect(task);
                          }}
                          className={task.completed_at ? "line-through opacity-60" : ""}
                        >
                          <span data-ux="member">{task.title}</span>
                        </ControlLink>
                      </span>
                      {/* D-PM-38 — an orphan, or a Separate subtask, names
                          its parent. A nested row does not: the indent and
                          the mark above already say where it sits. */}
                      {row.crumb && !crumbRepeatsHeader(groupBy, task) ? <ParentCrumb parent={task.parent} /> : null}
                      {/* WS-64 OP-11 — My tasks names the project of each row. */}
                      {projectPath ? <ProjectPathChip path={projectPath(task)} isPrivate={projectPrivate?.(task) ?? false} /> : null}
                      </span>
                    </td>
                    {columns.map((column, columnIndex) => {
                      const col = columnIndex + 1;
                      const here = cursorHere && at.col === col;
                      const editing = here && at.editing && isEditable(column);
                      return (
                        <td
                          key={column.key}
                          onClick={() => {
                            if (editing) return;
                            setCell({
                              row: flatIndex,
                              col,
                              editing: isEditable(column),
                            });
                          }}
                          className={`px-3 py-2 text-muted-foreground ${
                            isEditable(column) ? "cursor-pointer" : ""
                          } ${here ? "ring-2 ring-inset ring-ring" : ""}`}
                        >
                          {editing ? editorCell(task, column) : readOnlyCell(task, column)}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
              {/* WS-27y machinery, per the ticket: a task added here lands in
                  THIS group, pre-filled by `quickAddPrefill`. */}
              {canQuickAdd && section.key !== HIDDEN_MILESTONE ? (
                <tr>
                  <td colSpan={colCount} className="px-3 py-1">
                    <QuickAdd
                      label={groupBy === "none" ? "Add a task" : `Add to ${section.label}`}
                      onAdd={(title) => quickAdd(title, section.key)}
                      className="max-w-md"
                    />
                  </td>
                </tr>
              ) : null}
            </tbody>
          );
        })}
      </table>
      {subtaskComplete.dialog}
    </div>
  );
}

/**
 * A one-line text-ish cell editor: Enter commits, Esc cancels, blur commits
 * (leaving a half-typed edit behind silently is worse than saving it).
 * Uncontrolled — the draft dies with the editor, which is what Esc means.
 */
function CellText({
  label,
  defaultValue,
  type = "text",
  placeholder,
  onCommit,
  onCancel,
}: {
  label: string;
  defaultValue: string;
  type?: string;
  placeholder?: string;
  onCommit: (value: string) => void;
  onCancel: () => void;
}) {
  const cancelled = useRef(false);
  return (
    <Input
      autoFocus
      inputSize="sm"
      type={type}
      aria-label={label}
      defaultValue={defaultValue}
      placeholder={placeholder}
      onKeyDown={(e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          onCommit((e.target as HTMLInputElement).value);
        } else if (e.key === "Escape") {
          cancelled.current = true;
          onCancel();
        }
      }}
      onBlur={(e) => {
        if (cancelled.current) return;
        // Only a real change commits — tabbing through an untouched cell
        // must not write a PATCH and post a timeline entry for nothing.
        if (e.target.value !== defaultValue) onCommit(e.target.value);
        else onCancel();
      }}
    />
  );
}
