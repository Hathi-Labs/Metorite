"use client";

/**
 * Projects · the task's BODY — the field blocks every task panel draws.
 *
 * ## One composition, two hosts (WS-39 S6e, my_tasks_cutover.md §4.8 point 3)
 *
 * A member who opens a task in Projects and the same task in My Tasks must
 * meet the same fields in the same order: the ADD toolbar (subtask, link,
 * attach, watch), then lane, priority, assignees, due date, tags, start,
 * estimate, time spent and repeats as Details rows, then the description,
 * custom fields, subtasks, links, files, and the discussion (comments and
 * the activity timeline). Tags moved up on 2026-10-19. Until S6e those were two
 * compositions — `TaskPanel` here and a ClickUp-era `ItemDetail` there — and
 * "the same fields" was a claim nobody could keep by hand.
 *
 * So the blocks live HERE, once, with their state and their writes, and the
 * two panels are hosts: `TaskPanel` puts its header (the ref, the width
 * stops, the watch toggle) above this, and `ItemDetail` puts its overlay
 * strip (disposition, context, energy, estimate, defer — `pm_task_personal`,
 * the member's own facts) above it through `above`. Nothing below the strip
 * is written twice. The source fence in `tasks/lib/itemDetail.test.ts`
 * refuses a second field list.
 *
 * ⚠️ **The SURFACE decides the column count, never the viewport.** `twoColumn`
 * is the host's own width stop (`full` in Projects), so a 4K monitor does
 * not split a 384px (`max-w-sm`) docked column. The sections do not MOVE between the two
 * shapes: they pair inside the containers they already live in, so there is
 * no second copy to drift (the note in `TaskPanel.tsx`'s header records the
 * attempt that had one).
 *
 * ## One home per work fact (D77, WS-39 S6f, 2026-09-23)
 *
 * Everything a task IS lives in this body, so both apps read and write it
 * here: Priority, the estimate, the start and due dates, the description,
 * tags, and whether I watch it. S6f moved four of those in — the estimate
 * (Projects had no editor), the start date, the description editor (it was
 * read-only here, and My Tasks' Notes was the only writer) and the watch
 * toggle (it was Projects-header only). Time spent is the one read-only
 * cell: every member's timed blocks, summed, beside the estimate.
 * `itemDetail.test.ts` refuses the strip above drawing any of these again.
 *
 * The two-stream Discussion (comments apart from activity), the one reused
 * composer, the roll-up of old events, the Button-not-file-input picker and
 * the viewer mounted at the root all keep the reasons `TaskPanel.tsx` gave
 * them; those notes moved with the code.
 */

import Icon from "@/components/Icon";
import Tabs from "@/components/Tabs";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import SelectButton from "@/components/ui/SelectButton";
import { Input, Textarea } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import RecordTabBar from "@/components/RecordTabBar";
import { TaskLinks } from "./TaskLinks";
import { AgentRunPanel } from "./AgentRunPanel";
import { DecisionPanel } from "./DecisionPanel";
import { TaskCheckBlock } from "./TaskCheckBlock";
import { activityAttribution, agentKindLabel, viaLabel } from "../lib/agentRuns";
import { MarkdownBody } from "@/components/MarkdownMessage";
import { taskRefResolverFor, type TaskRefResolver } from "@/lib/taskRefs";
import { useCallback, useEffect, useRef, useState } from "react";
import type { MouseEvent as ReactMouseEvent } from "react";

import { accentForStatus } from "../lib/accent";
import {
  type ActivityRow,
  type AttachmentRow,
  type FieldRow,
  type StatusRow,
  type TagRow,
  type TaskRow,
  type TaskTypeRow,
  attachmentsApi,
  projectsApi,
  watchersApi,
} from "../lib/api";
import {
  type FoldableSection,
  readFolded,
  toggleFold,
  writeFolded,
} from "../lib/sectionFold";
import { previewKind, readableSize } from "../lib/preview";
import { BLOCK_COPY } from "../lib/agentBlockCopy";
import { forView, keepLineBreaks, withoutImages } from "../lib/inlineUploads";
import { type TextTarget, useInlineUploads } from "./useInlineUploads";
import { isAutomated } from "../lib/lifecycle";
import { labelWith } from "../lib/grouping";
import {
  PriorityBadge,
  WeightToggles,
} from "@/app/tasks/components/PriorityControls";
import { importanceFor } from "@/app/tasks/lib/priority";
import { matrixOf } from "../lib/matrix";
import { dueDayOf, dueInstantForDay } from "../lib/quickAdd";
import { AssigneePicker } from "./AssigneePicker";
import { AssigneeChips } from "./AssigneeChips";
import { CustomFieldValues } from "./CustomFieldValues";
import { TagPicker } from "./TagPicker";
import { RepeatEditor } from "./RepeatEditor";
import { RelationsBlock } from "./RelationsBlock";
import { AttachmentViewer } from "./AttachmentViewer";
import { FieldCell } from "./FieldCell";
import {
  MilestoneSections,
  MilestoneSummary,
  MilestonePlaceholder,
  ReadError,
  useMilestonePage,
} from "./MilestoneBody";
import { useShownTask } from "./useShownTask";
import {
  isMilestoneRollup,
  knownMilestoneType,
  rememberEpicTypes,
  rememberMilestoneType,
} from "../lib/milestonePage";
import { flagFromTypes } from "../lib/planView";
import { RemindMeModal } from "@/components/RemindMeModal";
import { useTaskUndo } from "./useTaskUndo";
import { useRereadOnPlan } from "./useRereadOnPlan";
import { useTaskTab } from "./useTaskTab";
import { TASK_TABS, TASK_TAB_LABEL, type TaskTab, tabCount } from "../lib/taskTabs";
import { useSubtaskComplete } from "./useSubtaskComplete";
import { durationLabel } from "@/lib/taskCard";
import {
  ROLLUP_AT,
  describeActivity,
  rollUp,
  threadComments,
} from "../lib/activityStream";
import { typeRefusal, typeSelectOptions } from "../lib/taskEpic";
import { useMilestoneFlag } from "@/lib/useMilestoneFlag";
import { failureWords } from "@/lib/failureWords";
import { type EpicRollup, rollupLine } from "../lib/epicRollup";
import { parseAssignees, withAssignee, withoutAssignee } from "../lib/assignees";
import { insertMention, notDeliveredNotice } from "../lib/notifications";

/** A milestone card never waits longer than this for its late parts. */
const DRAW_ANYWAY_MS = 15_000;

export interface TaskBodyProps {
  task: TaskRow;
  statuses: StatusRow[];
  onChanged: (task: TaskRow) => void;
  /** WS-39 EM-3. A new number asks the card to read the task and its related
   *  tasks again, after a plan write or its undo. */
  reread?: number;
  /** SW-121e3. Nobody can answer the open question of the run. Optional. */
  onRunGone?: (taskId: string, gone: boolean) => void;
  /** FORGE-10c. The agent of the run stopped before it finished, for the panel's pill. */
  onRunStopped?: (taskId: string, stopped: boolean) => void;
  /** FORGE-4c-2. Passed to the run panel as it is. */
  onRunSilent?: (taskId: string, silent: boolean) => void;
  onRunTaken?: (taskId: string, taken: boolean) => void;
  /**
   * Fired when this body adds a row the surrounding list does not know
   * about. `onChanged` merges one task; a new subtask is a task the board
   * has never seen, so it needs a real reload rather than a merge.
   */
  onTaskAdded?: () => void;
  /** WS-27l — the project's custom field definitions (the root's). */
  fields?: FieldRow[];
  /** WS-27m — the project's registered tags, for the picker's suggestions. */
  tags?: TagRow[];
  /** WS-27p — open another task by id, for a subtask or a linked task. */
  onOpenTask?: (taskId: string) => void;
  /** See TaskBoard's prop of the same name. */
  personLabels?: ReadonlyMap<string, string>;
  /** Addresses this body has seen that the board may not have. */
  onPeopleSeen?: (who: string[]) => void;
  /** Two columns — decided by the HOST's width stop, never the viewport. */
  twoColumn?: boolean;
  /**
   * What the host draws above the shared blocks, inside the one scroll
   * region. My Tasks' overlay strip. Projects passes nothing.
   */
  above?: React.ReactNode;
  /**
   * D78 — the Urgent window for the Priority level, in hours. My Tasks passes
   * the member's own setting, so the level in this body agrees with the list
   * beside it. Projects leaves it out and gets the 48-hour default, which is
   * also what the gateway's Priority sort uses.
   */
  urgentWindowHours?: number;
  /** WS-AP AP-9a — the task is in a personal space, so "Wait on someone" says to move it. */
  personalTask?: boolean;
  /** WS-AP AP-9a — open the move card for this task. */
  onMoveToProject?: () => void;
  /** WS-AP AP-9a — a counter. Each new value opens "Wait on someone". */
  waitRequest?: number;
  /** AP-9c: the decision block took request `n` (`DecisionPanel`). */
  onWaitTaken?: (n: number) => void;
}

/**
 * The estimate presets, in minutes (D77). The same steps My Tasks' Estimate
 * offered, plus a working day, so neither app loses a value it could set.
 * A stored value off the list is kept as its own option, never snapped.
 */
export const ESTIMATE_PRESETS: readonly number[] = [5, 15, 30, 60, 120, 240, 480];

/** The Estimate select's options for one stored value. */
export function estimateOptions(current: number | null | undefined) {
  const steps = [...ESTIMATE_PRESETS];
  if (current && !steps.includes(current)) steps.push(current);
  steps.sort((a, b) => a - b);
  return [
    { value: "", label: "No estimate" },
    ...steps.map((m) => ({ value: String(m), label: durationLabel(m) })),
  ];
}

/**
 * The status a task is on, and its accent — one lookup for the host's chip
 * and the body's Status cell. `statusAccent`'s positional fallback wants the
 * lane's index; a status_id with no matching row (the panel opened before
 * its project's statuses resolved) draws no chip rather than a wrong one.
 */
export function resolveStatus(task: TaskRow, statuses: StatusRow[]) {
  const index = statuses.findIndex((s) => s.id === task.status_id);
  const current = index >= 0 ? statuses[index] : undefined;
  const tone = accentForStatus(current, Math.max(index, 0), statuses.length);
  return { current, tone };
}

/**
 * The container for a group of sections. Sections ALWAYS stack.
 *
 * The owner asked for this on 2026-09-23, looking at the panel at its widest:
 * Details held four stacked fields in a narrow left column while Properties
 * sat in the right one with a third of the panel empty below it. Pairing
 * SECTIONS pairs their headings, and two sections are almost never the same
 * height, so one column is always short. That dead space IS the defect.
 *
 * What pairs now is the FIELDS, inside a section, through `PAIRED_FIELDS`.
 * That is `/tasks`' own grammar: `ItemDetail` puts Context beside Energy and
 * Estimate beside Defer-until, and gives Project, the focus matrix and Notes
 * the whole width. Two surfaces, one idea.
 */
const SECTION_COLUMN = "flex flex-col gap-4 px-3 py-3";

/**
 * The Details list: one property per row, two rows across when the host is
 * wide, one when it is not.
 *
 * `items-start` matters. Without it the grid stretches both rows to the
 * taller one, and an Assignees row holding three chips would pad the Due
 * row beside it to the same height.
 */
const PAIRED_FIELDS = (twoColumn: boolean): string =>
  twoColumn
    ? "grid grid-cols-2 items-start gap-x-6 gap-y-1"
    : "grid grid-cols-1 gap-y-1";

/** The first few words of a comment, for the "Replying to …" line. */
function excerpt(body: string, max = 60): string {
  const flat = withoutImages(body).replace(/\s+/g, " ").trim();
  return flat.length > max ? `${flat.slice(0, max - 1)}…` : flat;
}

/**
 * One line of either stream: who, when, and what it says.
 *
 * ⚠️ **Shared by both lists on purpose.** A comment and a status change are
 * the same row in the same table (§3.8), and drawing them through two
 * components is how the byline in one drifts from the byline in the other.
 *
 * WS-55 EA-13b (spec §12.2 item 5, EA3-44). The timeline is honest: a row
 * whose `meta.via` is an agent's stamp reads "Ravi through Claude Code", and
 * a row of the GitHub App reads "GitHub". `activityAttribution` in
 * `lib/agentRuns.ts` holds the rule. Exported for `TaskBody.test.ts`.
 */
export function Entry({
  activity,
  fields,
  personLabels,
  refResolver,
}: {
  activity: ActivityRow;
  fields: FieldRow[];
  personLabels?: ReadonlyMap<string, string>;
  /** The task's root store, for the `#123` pills (WS-57 TR-5). */
  refResolver?: TaskRefResolver;
}) {
  const who = activity.created_by ?? "";
  const agentKind = agentKindLabel(activity.meta?.agent_kind);
  const agentVia = typeof activity.meta?.via === "string" ? activity.meta.via : null;
  const agentClient = viaLabel(agentVia);
  const attribution = activityAttribution(activity);
  return (
    <div className="text-sm">
      <p className="flex items-center gap-1 text-xs text-muted-foreground">
        {isAutomated(activity) ? (
          <Badge size="xs" icon="Bot" title="Automated by a workflow">
            auto
          </Badge>
        ) : null}
        {/* WS-55 EA-12c — a row an agent run wrote. The run panel above
            draws the question card, so this row stays text with a mark. */}
        {agentKind ? (
          <Badge
            size="xs"
            icon="Bot"
            title={
              agentClient
                ? `Written in an agent run of ${agentClient}`
                : "Written in an agent run"
            }
          >
            {agentKind}
          </Badge>
        ) : null}
        <span className="min-w-0 truncate">
          {attribution.who ?? (who ? labelWith(personLabels)(who) : "system")}
          {attribution.through ? ` ${attribution.through}` : ""}
          {activity.created_at
            ? ` · ${new Date(activity.created_at).toLocaleString()}`
            : ""}
        </span>
      </p>
      {/* WS-57 TR-4 — a comment is Markdown, so an image pasted into it
          draws inline. An agent run's outcome is Markdown too (task 3031: a
          bare URL or a local file path in it). Every other entry is a sentence
          the app wrote, and stays plain text. The byline above is the same for both. */}
      {activity.type === "comment" || (activity.type === "agent_run" && !attribution.reason) ? (
        <div className="min-w-0 break-words text-foreground">
          <MarkdownBody
            content={keepLineBreaks(describeActivity(activity, fields))}
            plainEmails
            taskRefs
            taskRefResolver={refResolver}
            projectPills
          />
        </div>
      ) : (
        <p className="whitespace-pre-wrap text-foreground">
          {attribution.reason ?? describeActivity(activity, fields)}
        </p>
      )}
    </div>
  );
}

/**
 * True when a click on the rendered description should open the editor. A
 * link, a button (the "Load image" gate) and a text selection keep their
 * own meaning.
 */
function clickEdits(e: ReactMouseEvent<HTMLElement>): boolean {
  const target = e.target as HTMLElement | null;
  if (target?.closest("a, button")) return false;
  const picked = typeof window !== "undefined" ? window.getSelection()?.toString() : "";
  return !picked;
}

interface Stream {
  rows: ActivityRow[];
  total: number;
}

const EMPTY_STREAM: Stream = { rows: [], total: 0 };

export function TaskBody({
  task,
  statuses,
  onChanged,
  reread = 0,
  onRunGone,
  onRunStopped,
  onRunSilent,
  onRunTaken,
  onTaskAdded,
  fields = [],
  tags = [],
  onOpenTask,
  personLabels,
  onPeopleSeen,
  twoColumn = false,
  above,
  urgentWindowHours,
  personalTask,
  onMoveToProject,
  waitRequest,
  onWaitTaken,
}: TaskBodyProps) {
  const toast = useToast();
  // RX-6 — "Remind me": a reminder at a time, linked to this task. The due
  // date stays a day. The form is mounted only while it is open.
  const [remindOpen, setRemindOpen] = useState(false);
  // WS-57 TR-5 — the `#123` pills in the description and the comments read
  // this task's root only, as the gateway's links from text do.
  const refResolver = taskRefResolverFor(task.root_project_id, task.id);
  // D-PM-38 decision 2 (S5) — completing a parent with open subtasks asks.
  const subtaskComplete = useSubtaskComplete();
  // UNDO-1 — every edit below offers Undo through the shared stack.
  const taskUndo = useTaskUndo();

  //: The attachment whose viewer is open. One at a time.
  const [viewing, setViewing] = useState<AttachmentRow | null>(null);

  /**
   * Which sections this member has folded away. Read in an EFFECT, not in a
   * lazy initialiser: `localStorage` does not exist while this renders on the
   * server, and a first paint that disagreed with the second is a hydration
   * mismatch.
   */
  const [folded, setFolded] = useState<ReadonlySet<string>>(new Set());

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setFolded(readFolded());
  }, []);

  function setSectionOpen(section: FoldableSection, open: boolean) {
    setFolded((current) => {
      const next = toggleFold(current, section, open);
      writeFolded(next);
      return next;
    });
  }

  const fold = (section: FoldableSection) => ({
    open: !folded.has(section),
    onOpenChange: (open: boolean) => setSectionOpen(section, open),
  });

  // The fields the ADD toolbar puts the cursor in.
  const subtaskBox = useRef<HTMLInputElement | null>(null);
  const linkBox = useRef<HTMLInputElement | null>(null);

  // ORC-3 — the open tab, mirrored in `?ttab=`.
  const [tab, setTab] = useTaskTab();
  const scrollRegion = useRef<HTMLDivElement | null>(null);
  const tabsTop = useRef<HTMLDivElement | null>(null);

  /**
   * Open a tab at its top. The bar sticks while the card scrolls, so with the
   * card scrolled past the blocks above the bar, a new tab would open part way
   * down its own content. Scroll back to where the bar sits.
   */
  function showTab(next: TaskTab) {
    setTab(next);
    const region = scrollRegion.current;
    const top = tabsTop.current;
    if (!region || !top) return;
    const at = region.scrollTop + top.getBoundingClientRect().top - region.getBoundingClientRect().top;
    if (region.scrollTop > at) region.scrollTop = at;
  }

  /**
   * Open the tab and the section of a field, and put the cursor in it. A
   * folded section mounts its content after React commits the open, so the
   * focus waits two frames: one for the commit, one for the panel to lay out.
   */
  function reach(
    next: TaskTab,
    section: FoldableSection | null,
    field: { current: HTMLInputElement | null },
  ) {
    showTab(next);
    if (section) setSectionOpen(section, true);
    window.requestAnimationFrame(() =>
      window.requestAnimationFrame(() => {
        const box = field.current;
        if (!box) return;
        box.scrollIntoView({ block: "center" });
        box.focus({ preventScroll: true });
      }),
    );
  }

  /**
   * ⚠️ **TWO streams, read separately, and that is the whole point.** Owner
   * request, 2026-09-21: the comments were "getting muddled up with the
   * activity". One table still (§3.8) — the SPLIT is a `kind` filter on the
   * one endpoint. Read separately because each list paginates on its own.
   */
  const [events, setEvents] = useState<Stream>(EMPTY_STREAM);
  const [comments, setComments] = useState<Stream>(EMPTY_STREAM);
  const [stream, setStream] = useState<"comments" | "activity">("comments");
  const [allEvents, setAllEvents] = useState(false);
  /** The comment the composer is answering, or `null` for a new thread. ONE
   *  composer, reused — a second editor under each comment would be a second
   *  place for the mention picker and the keyboard handling to drift (§5). */
  const [replyTo, setReplyTo] = useState<ActivityRow | null>(null);
  const [comment, setComment] = useState("");
  // TR-4 — the composer's text, for an upload that ends after a render.
  const commentText = useRef("");
  const [notDelivered, setNotDelivered] = useState<string | null>(null);
  const commentBox = useRef<HTMLTextAreaElement | null>(null);
  // The composer is one line until the member writes: focus, a draft or a
  // reply opens it.
  const [composing, setComposing] = useState(false);
  const composerOpen = composing || comment.trim() !== "" || replyTo !== null;
  const [assignee, setAssignee] = useState("");
  const [subtask, setSubtask] = useState("");
  // Bumped when this body adds a subtask, so the relations block re-reads.
  const [relationsKey, setRelationsKey] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [files, setFiles] = useState<AttachmentRow[]>([]);
  // FORGE-W5 — the way to open "Wait on someone", or null while the form is off.
  const [openWait, setOpenWaitState] = useState<{ open: (from: Element | null) => void } | null>(null);
  const setOpenWait = useCallback(
    (open: ((from: Element | null) => void) | null) => setOpenWaitState(open ? { open } : null),
    [],
  );
  // The Links section's row count, for its header (WS-57 TR-2).
  const [linkCount, setLinkCount] = useState(0);
  // ORC-3 — the subtasks and linked tasks, for the Related tab.
  const [relationCount, setRelationCount] = useState(0);
  // The names of the files currently going up (S5) — what is IN FLIGHT.
  const [uploading, setUploading] = useState<string[]>([]);
  const filePicker = useRef<HTMLInputElement | null>(null);
  // D77 — the description is edited HERE, in both apps. A draft, so typing
  // does not PATCH per keystroke; saved on blur when it changed.
  const [description, setDescription] = useState(task.description ?? "");
  // TR-4 — the draft as of now, for an upload that ends after a render.
  const descriptionText = useRef(task.description ?? "");
  // TR-4 — the saved description draws as Markdown. A click or the edit
  // button opens the field. An empty description always shows the field.
  const [editingDescription, setEditingDescription] = useState(false);
  const editingDescriptionNow = useRef(false);
  const descriptionBox = useRef<HTMLTextAreaElement | null>(null);
  // D77 — whether I watch this task. Null until the read lands, so the
  // control never renders a state it is only guessing at.
  const [watching, setWatching] = useState<boolean | null>(null);
  // D77 — every member's timed work on the task, summed by the gateway
  // (`GET /projects/tasks/{id}` → `time_spent_mins`). Null until read.
  const [spent, setSpent] = useState<number | null>(null);
  // SP-9 — the roll-up of an epic, from the same single read. Absent for a
  // task that is not an epic.
  // It is tagged with its task, so the roll-up of one task never draws on the
  // next one. No tag yet means that the read still runs.
  const [rollupOf, setRollupOf] = useState<{ id: string; value: EpicRollup | null }>({
    id: "",
    value: null,
  });
  const rollup = rollupOf.id === task.id ? rollupOf.value : null;
  const rollupPending = rollupOf.id !== task.id;
  const shownTask = useShownTask(task.id);
  const setRollup = useCallback(
    (value: EpicRollup | null) => setRollupOf({ id: task.id, value }),
    [task.id],
  );
  const milestones = useMilestoneFlag();
  // The task whose first read failed, with the reason.
  const [unread, setUnread] = useState<{ id: string; message: string } | null>(null);
  /** The task whose agent block has answered. */
  const [agentFor, setAgentFor] = useState<string | null>(null);
  /** Whether the card of a task waits. It is decided at its first paint. */
  const [gate, setGate] = useState({ id: "", on: false });
  /** The task whose card was drawn because its reads took too long. */
  const [slow, setSlow] = useState<string | null>(null);
  const takeRead = useCallback((id: string, row: TaskRow) => {
    setSpent(row.time_spent_mins ?? 0);
    // A task inside a milestone says nothing about its type.
    if (!row.parent_task_id) rememberMilestoneType(row.type_id, isMilestoneRollup(row.rollup));
    setRollupOf({ id, value: row.rollup ?? null });
    setUnread(null);
  }, []);
  const failRead = useCallback((id: string, err: unknown) => {
    setRollupOf({ id, value: null });
    setUnread({ id, message: failureWords(err, "The gateway did not answer.") });
  }, []);
  async function readAgain() {
    const id = task.id;
    try {
      const row = await projectsApi.task(id);
      if (shownTask(id)) takeRead(id, row);
    } catch (err) {
      if (shownTask(id)) failRead(id, err);
    }
  }
  // SP-6 — the types of THIS task's project, read here so the host (the
  // Projects panel or My Tasks' detail) need not pass them. A failed read
  // leaves the list empty: the control then offers "No type" only.
  // `typesFor` names the project the list belongs to, so the control stays
  // disabled until the types of THIS task's project have loaded.
  const [taskTypes, setTaskTypes] = useState<TaskTypeRow[]>([]);
  const [typesFor, setTypesFor] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setTaskTypes([]);
    setTypesFor(null);
    projectsApi
      .types(task.project_id)
      .then((res) => {
        if (!live) return;
        rememberEpicTypes(res.rows);
        setTaskTypes(res.rows);
        setTypesFor(task.project_id);
      })
      .catch(() => {
        if (live) setError("Couldn't load the task types. Close this task and open it again.");
      });
    return () => {
      live = false;
    };
  }, [task.project_id]);
  const assignees = task.assignees ?? [];
  // Agents are excluded: an agent cannot receive a notification (migration
  // 152's CHECK), so offering to mention one would promise nothing.
  const mentionable = assignees.filter((who) => !who.startsWith("agent:"));

  useEffect(() => {
    let live = true;
    // ⚠️ Reset FIRST. Without this the next task's body paints the previous
    // task's comments for as long as the two reads take, and a reply posted
    // in that window would attach to a comment on another task.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setEvents(EMPTY_STREAM);
    setComments(EMPTY_STREAM);
    setReplyTo(null);
    setAllEvents(false);
    void loadStreams(task.id, false).then((got) => {
      if (!got || !live) return;
      setComments(got.comments);
      setEvents(got.events);
      const seen = [...got.comments.rows, ...got.events.rows]
        .map((entry) => entry.created_by ?? "")
        .filter((who) => who && !who.startsWith("agent:") && !who.startsWith("system:"));
      if (seen.length) onPeopleSeen?.(seen);
    });
    attachmentsApi
      .list(task.id)
      .then((res) => {
        if (live) setFiles(res.rows);
      })
      // Attachments failing must not blank the body: the status control and
      // the assignees are the reason somebody opened it.
      .catch(() => undefined);
    setWatching(null);
    setSpent(null);
    setRollupOf({ id: "", value: null });
    watchersApi
      .get(task.id)
      .then((res) => {
        if (live) setWatching(res.watching);
      })
      // No toggle beats a blank body.
      .catch(() => undefined);
    projectsApi
      .task(task.id)
      .then((row) => {
        if (live) takeRead(task.id, row);
      })
      .catch((err: unknown) => {
        if (live) failRead(task.id, err);
      });
    return () => {
      live = false;
    };
    // `onPeopleSeen` is `useCallback`'d with no dependencies on the page, so
    // listing it here costs nothing.
  }, [task.id, onPeopleSeen, takeRead, failRead]);

  // A different task, or a save that came back: the draft follows the row.
  useEffect(() => {
    writeDescription(task.description ?? "");
  }, [task.id, task.description]);

  // A different task opens on its rendered description, never mid-edit.
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setEditingDescription(false);
    editingDescriptionNow.current = false;
  }, [task.id]);

  // The edit button and a click on the text open the field with the caret
  // at the end, where a member who wants to add something starts.
  useEffect(() => {
    if (!editingDescription) return;
    const box = descriptionBox.current;
    if (!box) return;
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
  }, [editingDescription]);

  /** The description's draft: state for the render, a ref for an upload. */
  function writeDescription(next: string) {
    descriptionText.current = next;
    setDescription(next);
  }

  /** The composer's text: state for the render, a ref for an upload. */
  function writeComment(next: string) {
    commentText.current = next;
    setComment(next);
  }

  function editDescription(open: boolean) {
    editingDescriptionNow.current = open;
    setEditingDescription(open);
  }

  async function toggleWatch() {
    if (watching === null) return;
    // Optimistic — both writes are idempotent, so a failure just reverts.
    const next = !watching;
    setWatching(next);
    try {
      await (next ? watchersApi.watch(task.id) : watchersApi.unwatch(task.id));
    } catch {
      setWatching(!next);
    }
  }

  /**
   * Save the draft when it changed. TR-4: never while a placeholder of an
   * upload THIS body waits on is in it, or the stored text would hold
   * `![Uploading …]()`. The upload saves the text when it ends
   * (`descriptionTarget.settled`). Text that only looks like a placeholder
   * saves as usual.
   */
  function saveDescription(text: string = descriptionText.current) {
    if (inline.waitingNow(text)) return;
    const next = text.trim();
    if (next === (task.description ?? "").trim()) return;
    void patch({ description: next || null });
  }

  // TR-4 — a pasted or dropped file. The Files list and the timeline are
  // read again after each batch, the way the Attach button does.
  const inline = useInlineUploads({
    taskId: task.id,
    onUploaded: () => {
      void Promise.all([
        attachmentsApi.list(task.id),
        loadStreams(task.id, allEvents),
      ]).then(([fresh, got]) => {
        setFiles(fresh.rows);
        if (got) {
          setComments(got.comments);
          setEvents(got.events);
        }
      }, () => undefined);
    },
  });

  const descriptionTarget: TextTarget = {
    read: () => descriptionText.current,
    write: writeDescription,
    box: () => descriptionBox.current,
    // The member left the field while the image went up: save now.
    settled: (next) => {
      if (!editingDescriptionNow.current) saveDescription(next);
    },
  };

  const commentTarget: TextTarget = {
    read: () => commentText.current,
    write: writeComment,
    box: () => commentBox.current,
  };

  const descriptionEmpty = description.trim() === "";
  const showDescriptionField = editingDescription || descriptionEmpty;

  async function uploadFiles(picked: FileList | null) {
    if (!picked || picked.length === 0) return;
    setBusy(true);
    setError(null);
    setUploading(Array.from(picked).map((f) => f.name));
    try {
      // Sequential, not Promise.all: each upload writes a timeline row, and a
      // burst of parallel writes would interleave them.
      for (const file of Array.from(picked)) {
        await attachmentsApi.upload(task.id, file);
      }
      const [fresh, got] = await Promise.all([
        attachmentsApi.list(task.id),
        loadStreams(task.id, allEvents),
      ]);
      setFiles(fresh.rows);
      if (got) {
        setComments(got.comments);
        setEvents(got.events);
      }
    } catch (err) {
      setError(String((err as Error).message));
    } finally {
      setUploading([]);
      setBusy(false);
    }
  }

  async function detach(attachmentId: string) {
    setBusy(true);
    setError(null);
    try {
      await attachmentsApi.detach(task.id, attachmentId);
      const fresh = await attachmentsApi.list(task.id);
      setFiles(fresh.rows);
    } catch (err) {
      setError(String((err as Error).message));
    } finally {
      setBusy(false);
    }
  }

  /**
   * Both streams for one task. `deep` asks for the whole activity history
   * rather than the first page. Resolves `null` on failure, having already
   * reported it — a body that blanked because the timeline 500'd would take
   * the status control with it.
   */
  async function loadStreams(taskId: string, deep: boolean) {
    try {
      const [conv, evt] = await Promise.all([
        projectsApi.timeline(taskId, {
          kind: "comments",
          pageSize: projectsApi.MAX_TIMELINE_PAGE,
        }),
        projectsApi.timeline(taskId, {
          kind: "events",
          pageSize: deep ? projectsApi.MAX_TIMELINE_PAGE : 50,
        }),
      ]);
      return { comments: conv, events: evt };
    } catch (err) {
      setError(String((err as Error).message ?? err));
      return null;
    }
  }

  async function reload() {
    const id = task.id;
    const [fresh, got] = await Promise.all([
      projectsApi.task(id),
      loadStreams(id, allEvents),
    ]);
    // The row of the board takes each answer. The page keeps a late one out of
    // the open card (`onlyOpen`), and this card keeps it out of its own state.
    onChanged(fresh);
    if (!shownTask(id)) return;
    // Only a milestone needs a fresh roll-up here. Each other card keeps its
    // own, so nothing changes while the flag is off.
    const next = fresh.rollup ?? null;
    setRollupOf((held) =>
      isMilestoneRollup(next) || isMilestoneRollup(held.value) ? { id, value: next } : held,
    );
    if (got) {
      setComments(got.comments);
      setEvents(got.events);
    }
  }

  /** The two streams again, and not the task: an agent write (EA-12c). */
  async function reloadStreams() {
    const got = await loadStreams(task.id, allEvents);
    if (got) {
      setComments(got.comments);
      setEvents(got.events);
    }
  }

  const shownEvents = rollUp(events.rows, {
    expanded: allEvents,
    total: events.total,
  });

  function startReply(root: ActivityRow) {
    setReplyTo(root);
    setStream("comments");
    commentBox.current?.focus();
  }

  async function showAllEvents() {
    setAllEvents(true);
    if (events.rows.length >= events.total) return;
    const got = await loadStreams(task.id, true);
    if (got) setEvents(got.events);
  }

  /**
   * WS-27ak(3) — the status change confirms through the toast. `setError`
   * stays: `useToast()` degrades to a no-op with no provider above it, and a
   * call site with no second channel would then fail silently.
   */
  async function changeStatus(statusId: string) {
    setBusy(true);
    setError(null);
    try {
      // D-PM-38 decision 2 — a single task read carries no subtask chip, so
      // the open count comes from the relations progress, the SAME count
      // (S1 live check b). Read only for a move that could ask.
      const target = statuses.find((s) => s.id === statusId);
      const open =
        target?.category === "done" && !task.subtasks
          ? await projectsApi
              .relations(task.id)
              .then((r) => Math.max(0, (r.progress?.total ?? 0) - (r.progress?.done ?? 0)))
              .catch(() => 0)
          : undefined;
      const asked = await subtaskComplete.changeStatus(task, statusId, statuses, reload, open);
      if (asked) return;
      const prior = task;
      // UNDO-1 (fix round 1, finding 5) — ONE toast: the Undo toast takes
      // the key of the status toast, so it replaces it in place.
      const toastKey = `projects:task-status:${task.id}`;
      const movedTo = (row: TaskRow) =>
        `Moved to ${statuses.find((s) => s.id === row.status_id)?.name ?? "a new lane"}`;
      const fresh = await toast.promise(projectsApi.patchTask(task.id, { status_id: statusId }), {
        key: toastKey,
        loading: "Changing status…",
        success: movedTo,
        error: "Couldn't change the status",
        errorAction: {
          label: "Retry",
          onClick: () => void changeStatus(statusId),
        },
      });
      // UNDO-1 — reopening (or any move) can be taken back.
      taskUndo.edited(prior, { status_id: statusId }, fresh, {
        label: `moved ${prior.title}`,
        receipt: movedTo(fresh),
        after: reload,
        toastKey,
      });
      await reload();
    } catch (err) {
      setError(String((err as Error).message));
    } finally {
      setBusy(false);
    }
  }

  /** SP-6 — set the type through the same save path as the other fields. */
  async function changeType(next: string) {
    const type = taskTypes.find((t) => t.id === next);
    const refusal = typeRefusal(task, type, milestones);
    if (refusal) {
      setError(refusal);
      return;
    }
    await patch(
      { type_id: next === "" ? null : next },
      "Couldn't change the type.",
      "Check the task and try again.",
    );
  }

  /** One shared fact of the task — due date, priority, tags — patched and
   *  merged back. The board's cell editors write the same payloads. */
  async function patch(
    payload: Record<string, unknown>,
    failure?: string,
    nextStep?: string,
  ) {
    setBusy(true);
    setError(null);
    try {
      const prior = task;
      const fresh = await projectsApi.patchTask(task.id, payload);
      onChanged(fresh);
      taskUndo.edited(prior, payload, fresh, {
        label: `edited ${prior.title}`,
        receipt: "Saved",
        after: reload,
      });
    } catch (err) {
      const detail = String((err as Error).message);
      setError(failure ? `${failure} ${detail} ${nextStep ?? ""}`.trim() : detail);
    } finally {
      setBusy(false);
    }
  }

  async function saveAssignees(next: string[]) {
    setBusy(true);
    setError(null);
    try {
      const prior = assignees;
      // UNDO-1 (fix round 1, finding 7) — the set the SERVER kept, in its
      // lower case, so the undo's read guard compares like with like.
      const saved = await projectsApi.setAssignees(task.id, next);
      taskUndo.assigneesEdited(task.id, prior, saved.assignees ?? next, {
        label: `changed assignees of ${task.title}`,
        after: reload,
        added: saved.members_added,
      });
      await reload();
    } catch (err) {
      setError(String((err as Error).message));
    } finally {
      setBusy(false);
    }
  }

  async function addAssignees() {
    let next = assignees;
    for (const who of parseAssignees(assignee)) next = withAssignee(next, who);
    // Identity means nothing changed — skipping the PUT is what stops a
    // re-assert emitting pm.task.assigned and re-dispatching an agent run.
    if (next === assignees) {
      setAssignee("");
      return;
    }
    setAssignee("");
    await saveAssignees(next);
  }

  async function addSubtask() {
    const title = subtask.trim();
    if (!title) return;
    setBusy(true);
    setError(null);
    try {
      // A subtask is a task with a parent (§3.5) — no second endpoint and no
      // second table, so it inherits statuses, timeline and assignment whole.
      await projectsApi.createTask({
        project_id: task.project_id,
        parent_task_id: task.id,
        title,
      });
      setSubtask("");
      await reload();
      onTaskAdded?.();
      setRelationsKey((k) => k + 1);
    } catch (err) {
      setError(String((err as Error).message));
    } finally {
      setBusy(false);
    }
  }

  async function addComment() {
    const body = comment.trim();
    if (!body) return;
    setBusy(true);
    setError(null);
    setNotDelivered(null);
    try {
      const posted = await projectsApi.comment(task.id, body, replyTo?.id);
      writeComment("");
      setReplyTo(null);
      setStream("comments");
      // WS-27j: a mention that reached nobody is said out loud.
      setNotDelivered(notDeliveredNotice(posted.not_notified ?? []));
      await reload();
    } catch (err) {
      setError(String((err as Error).message));
    } finally {
      setBusy(false);
    }
  }

  /** Insert `@address` at the caret, so nobody has to type the token by hand. */
  function mention(who: string) {
    const box = commentBox.current;
    const at = box ? box.selectionStart : comment.length;
    const next = insertMention(comment, at, who);
    writeComment(next.body);
    requestAnimationFrame(() => {
      box?.focus();
      box?.setSelectionRange(next.caret, next.caret);
    });
  }

  // FORGE-W5 — the status that "Looks good, close the task" moves to.
  const currentStatus = statuses.find((x) => x.id === task.status_id);
  const doneStatus = statuses.find((x) => x.category === "done");

  // SP-8b — the page of a milestone, in this card. Null for each other task,
  // and for each task while PROJECTS_PLAN_VIEW_ORGS is off.
  const newType = taskTypes.find((type) => type.id === task.type_id);
  // The server labels its top-level type "Milestone" only while the flag holds
  // the org, so a card outside /projects needs no probe.
  const epicOnPlan =
    Boolean(newType?.is_epic) && (milestones || flagFromTypes(taskTypes) === true);
  const milestonePage = useMilestonePage({
    task,
    rollup,
    setRollup,
    shown: shownTask,
    typeIsEpic: epicOnPlan,
    reread,
    category: currentStatus?.category,
    reload,
    onChanged,
    onTaskAdded,
    onMarkDone: doneStatus ? () => changeStatus(doneStatus.id) : null,
  });

  // WS-39 EM-3 — a plan write or its undo changed tasks around this one. Read
  // the task, its roll-up and its related tasks again. The body stays mounted,
  // so a half-typed comment stays. A failed read keeps the card as it is. A
  // milestone then says that its summary is old, and offers "Try again".
  useRereadOnPlan(
    reread,
    task.id,
    (id) => {
      setRelationsKey((k) => k + 1);
      return projectsApi.task(id);
    },
    (fresh) => {
      setRollup(fresh.rollup ?? null);
      milestonePage?.markStale(null);
      onChanged(fresh);
    },
    (message) =>
      milestonePage?.markStale(failureWords(message, "The gateway did not answer.")),
  );

  // The read of a task of a milestone type still runs: keep its place.
  const reserved = !milestonePage && rollupPending && knownMilestoneType(task.type_id);
  const asMilestone = milestonePage !== null || reserved;

  // A card of a known milestone type draws its late parts together, so nothing
  // moves after it is drawn. It waits for the task, the project, the contract
  // and the agent block. A drawn card never hides again while it stays mounted,
  // so an unknown type draws at once. A new mount, such as the change to the
  // full page, decides again. A failed or a hung read never keeps it hidden.
  const late =
    rollupPending ||
    agentFor !== task.id ||
    Boolean(milestonePage?.checking) ||
    milestonePage?.contract.status === "loading";
  if (gate.id !== task.id) {
    setGate({ id: task.id, on: !task.parent_task_id && knownMilestoneType(task.type_id) });
    // The answer of an earlier visit to this task is no answer now.
    setAgentFor(null);
  } else if (gate.on && (!late || unread?.id === task.id)) {
    setGate({ id: task.id, on: false });
  }
  const waits = gate.id === task.id && gate.on && late && unread?.id !== task.id;
  useEffect(() => {
    if (!waits) return;
    const id = task.id;
    const timer = setTimeout(() => {
      setGate({ id, on: false });
      setSlow(id);
    }, DRAW_ANYWAY_MS);
    return () => clearTimeout(timer);
  }, [waits, task.id]);

  // ORC-3 — what each tab holds. `tabCount` draws nothing for none.
  const tabCounts: Record<TaskTab, number> = {
    overview: 0,
    related: relationCount + linkCount,
    files: files.length,
    discussion: comments.total,
  };

  return (
    <>
      {error ? (
        <p className="shrink-0 border-b border-border bg-muted px-3 py-2 text-xs text-foreground">
          {error}
        </p>
      ) : null}

      {/* ONE scroll region: only the host's header and the composer are
          pinned, and the tab bar sticks to its top (ORC-3). The host's
          strip (`above`) scrolls with the blocks. */}
      {/* TR-4 — a file dropped anywhere on the card attaches and inserts
          nothing. Without the handlers the browser opens the file in the
          tab and the task is gone. ORC-3 — it lands in Files on any tab,
          and Files opens, so the member sees it go up. A drop on a field
          stops at the field, so this never sees it. A pasted file does the
          same, unless the description or the composer took it inline. */}
      {/* M4 — `scroll-pt-12` keeps a focused field clear of the sticky tab
          bar (about 2.5rem tall), when Tab or Shift+Tab moves through it.
          `scroll-pb-2` leaves room under a focused field at the bottom edge,
          so its whole focus ring shows (2px outline after a 2px offset).
          Fence: e2e/projects-focus-ring.spec.ts. */}
      <div
        ref={scrollRegion}
        className="min-h-0 flex-1 scroll-pt-12 scroll-pb-2 overflow-y-auto"
        onDragOver={inline.allowDrop}
        onDrop={(e) => {
          const dropped = (e.dataTransfer?.files?.length ?? 0) > 0;
          inline.dropInto(e);
          if (dropped) showTab("files");
        }}
        onPaste={(e) => {
          if (inline.pasteOnCard(e)) showTab("files");
        }}
      >
        {above}

        {waits ? <MilestonePlaceholder rows={8} /> : null}
        {/* Each block stays MOUNTED while it waits, so each one reads. */}
        <div hidden={waits} data-card-body="">

        {/* ORC-3 — above the tabs, on each tab: what waits on the member,
            then the Add row. Nothing that waits on the member hides behind
            a tab (D181, `specs/one_record_card.md` §3.3). */}
        {milestonePage ? <MilestoneSummary key={task.id} page={milestonePage} /> : null}
        {epicOnPlan && !milestonePage && unread?.id === task.id ? (
          <div className="px-3 pt-3">
            <ReadError
              message={`Could not read this milestone. ${unread.message}`}
              onRetry={() => void readAgain()}
            />
          </div>
        ) : null}
        <div className="px-3 py-3">
          {/* WS-MCP SW-23 — the Check of the task, read only. It draws
              nothing while the Check flag is off or the task has none. */}
          <TaskCheckBlock check={task.check} />
          {/* WS-55 EA-12c — the open agent run. ORC-3 moved it from the
              discussion. It draws nothing while the routes are off. */}
          <AgentRunPanel
            task={task}
            personLabels={personLabels}
            onTaskChanged={onChanged}
            onSettled={setAgentFor}
            onRunGone={onRunGone}
            onRunStopped={onRunStopped}
            onRunSilent={onRunSilent}
            onRunTaken={onRunTaken}
            onActivity={() => void reloadStreams()}
            taskDone={currentStatus?.category === "done"}
            onCloseTask={
              doneStatus && currentStatus?.category !== "done"
                ? () => void changeStatus(doneStatus.id)
                : null
            }
          />
          {/* WS-ALN ALN-2b — the decisions of the task. It draws nothing
              while DECISIONS_ORGS does not hold the org. */}
          <DecisionPanel
            task={task}
            personLabels={personLabels}
            onActivity={() => void reloadStreams()}
            personalTask={personalTask}
            onMoveToProject={onMoveToProject}
            waitRequest={waitRequest}
            onWaitTaken={onWaitTaken}
            onAskReady={setOpenWait}
          />
          {/* The ADD row (owner, 2026-10-19: "all the main, commonly used
              features easily accessible"). Each button opens the tab of what
              it adds (ORC-3), opens its section when it is folded, and puts
              the cursor in its field. Watch sits here too, because it is an
              act on the task and not a fact about it. */}
          <div
            role="group"
            aria-label="Add to this task"
            className="flex flex-wrap items-center gap-1"
          >
            {/* SP-8b — an archived milestone has no field to add into. */}
            {milestonePage?.readOnly && !milestonePage.checking ? null : (
              <Button
                variant="secondary"
                size="sm"
                icon="ListPlus"
                disabled={busy || reserved || Boolean(milestonePage?.checking)}
                onClick={() =>
                  milestonePage
                    ? reach("overview", null, subtaskBox)
                    : reach("related", "links", subtaskBox)
                }
              >
                {asMilestone ? "Task" : "Subtask"}
              </Button>
            )}
            <Button
              variant="secondary"
              size="sm"
              icon="Link"
              onClick={() => reach("related", "refs", linkBox)}
            >
              Link
            </Button>
            <Button
              variant="secondary"
              size="sm"
              icon="Paperclip"
              loading={uploading.length > 0}
              disabled={busy}
              onClick={() => {
                showTab("files");
                filePicker.current?.click();
              }}
            >
              Attach
            </Button>
            {/* FORGE-W5 — "Wait on someone" is a button of this row. The panel
                of decisions gives the way to open its form while the person
                ask is on for the org, and a host with no wiring gives none. */}
            {openWait ? (
              <Button
                variant="secondary"
                size="sm"
                icon="Hourglass"
                data-wait-open=""
                onClick={(e) => openWait.open(e.currentTarget)}
              >
                {BLOCK_COPY.waitOnSomeone}
              </Button>
            ) : null}
            {/* RX-6 — a reminder is a moment, a due date is a day. This sets a
                reminder at a time, linked to the task, on the Calendar. */}
            <Button
              variant="secondary"
              size="sm"
              icon="BellPlus"
              onClick={() => setRemindOpen(true)}
              title="Remind me about this task at a time. The due date stays as it is."
            >
              Remind me
            </Button>
            {/* D77 — watching is the member's own notification choice on
                the SHARED task, so it lives in the body both apps host.
                Hidden until the state is known. */}
            {watching !== null ? (
              <Button
                className="ml-auto"
                variant={watching ? "secondary" : "ghost"}
                size="sm"
                icon={watching ? "BellRing" : "Bell"}
                aria-pressed={watching}
                title={
                  watching
                    ? "Watching — click to stop being notified about this task"
                    : "Watch — get notified about this task"
                }
                onClick={() => void toggleWatch()}
              >
                {watching ? "Watching" : "Watch"}
              </Button>
            ) : null}
          </div>
          {/* The Task button is off until the read answers: say why. */}
          {reserved && slow === task.id ? (
            <p className="mt-1 text-xs text-muted-foreground">
              You can add a task when this milestone has loaded.
            </p>
          ) : null}
        </div>

        {/* Where the bar sits before it sticks, so a new tab opens at its
            top (`showTab`). */}
        <div ref={tabsTop} aria-hidden />
        <RecordTabBar
          pinned
          tabs={TASK_TABS.map((id) => ({
            id,
            label: TASK_TAB_LABEL[id],
            count: tabCount(tabCounts[id]),
          }))}
          active={tab}
          onTab={showTab}
        />

        {/* ⚠️ Each tab stays MOUNTED, and only `hidden` changes. The Related
            and Files counts come from their lists, a half-typed subtask or
            link survives a look at another tab, and the Add row's fields
            exist to take the cursor. No display class on the panel: `hidden`
            must win. */}
        <div role="tabpanel" aria-label={TASK_TAB_LABEL.overview} hidden={tab !== "overview"}>
          <div className={SECTION_COLUMN}>
            {milestonePage ? (
              <MilestoneSections
                key={task.id}
                page={milestonePage}
                statuses={statuses}
                onOpenTask={onOpenTask}
                addBox={subtaskBox}
              />
            ) : null}
            <CollapsibleSection
              label="Details"
              icon="SlidersHorizontal"
              {...fold("details")}
            >
              {/* The most used facts first: Status, Priority, Assignees, Due
                  and Tags. No responsive variant on purpose: the HOST's width
                  stop decides, never the viewport - see the width note in
                  this file's header. */}
              <div className={PAIRED_FIELDS(twoColumn)}>
                {/* No accent dot: the header's status chip carries the colour
                    a hand's width above this row. */}
                <FieldCell label="Status" icon="CircleDot">
                  <SelectButton
                    label="Status"
                    // Above My Tasks' TaskFocusModal (`z-[15]`), which draws
                    // this body. At the default layer the list opened under it.
                    layer="top"
                    widthClass="w-full"
                    value={task.status_id}
                    disabled={busy}
                    onChange={(next) => void changeStatus(next)}
                    options={statuses.map((s) => ({ value: s.id, label: s.name }))}
                  />
                </FieldCell>

                {/* D78 (owner decision 2026-09-24): ONE priority system in
                    both apps, the matrix. Important and Leveraged are one
                    shared answer on the task, and Urgent derives from the due
                    date. This body is drawn by Projects AND My Tasks, so the
                    control is in the same place in both. The level is computed
                    and never stored. */}
                {/* The level badge rides at the end of the toggles' own row.
                    As a trailing slot it took a third of the row's width, and
                    each toggle wrapped onto its own line. */}
                <FieldCell label="Priority" icon="Flag">
                  <WeightToggles
                    item={matrixOf(task)}
                    urgentWindowHours={urgentWindowHours}
                    size="sm"
                    showDeepWork={false}
                    after={
                      <PriorityBadge
                        item={matrixOf(task)}
                        urgentWindowHours={urgentWindowHours}
                      />
                    }
                    onChange={(flags) => {
                      const payload: Record<string, unknown> = {};
                      if (flags.important !== undefined) {
                        payload.importance = importanceFor(flags.important);
                      }
                      if (flags.leveraged !== undefined) {
                        payload.leveraged = flags.leveraged;
                      }
                      if (Object.keys(payload).length) void patch(payload);
                    }}
                  />
                </FieldCell>

                <FieldCell label="Assignees" icon="Users">
                  <AssigneeChips
                    assignees={assignees}
                    disabled={busy}
                    personLabels={personLabels}
                    onRemove={(who) => void saveAssignees(withoutAssignee(assignees, who))}
                  />
                  {/* WS-28e: directory-backed suggestions. Free text still
                      commits: the server accepts any non-empty string, and the
                      picker must not invent a rule the API does not enforce. */}
                  {/* WS-27bm S7b: `taskId` turns on "Suggested", ranked for
                      THIS task. Only this panel passes it. */}
                  <AssigneePicker
                    value={assignee}
                    // Reads like the Tags row below it: an "Add …" field.
                    placeholder="Add a person or agent…"
                    disabled={busy}
                    due={task.due_at ?? null}
                    projectId={task.project_id}
                    taskId={task.id}
                    assigned={assignees}
                    onChange={setAssignee}
                    onCommitText={() => void addAssignees()}
                    onPick={(who) => {
                      setAssignee("");
                      const next = withAssignee(assignees, who);
                      if (next !== assignees) void saveAssignees(next);
                    }}
                  />
                </FieldCell>

                {/* One deadline, shared by everyone — on the task, never on
                    the overlay (`PersonalIn`'s docstring). Noon local, the
                    calendar quick-add's rule, so the day survives every
                    viewer's timezone. */}
                {/* SP-8b — a milestone shows its date at the top of the
                    card, so one control edits it. */}
                {asMilestone ? null : (
                  <FieldCell label="Due" icon="CalendarClock">
                    <Input
                      type="date"
                      inputSize="sm"
                      aria-label="Due date"
                      value={task.due_at ? dueDayOf(task.due_at) : ""}
                      disabled={busy}
                      onChange={(e) =>
                        void patch({
                          due_at: e.target.value ? dueInstantForDay(e.target.value) : null,
                        })
                      }
                    />
                  </FieldCell>
                )}

                {/* Owner, 2026-10-19: Tags sat in a "Properties" section below
                    the description, folded by many, and the owner could not
                    find it. It is a Details row now, beside the other facts
                    a member sets most. */}
                <FieldCell label="Tags" icon="Tag">
                  <TagPicker
                    compact
                    value={task.tags ?? []}
                    registry={tags}
                    disabled={busy}
                    onCreate={(name, color) =>
                      projectsApi.createTag(task.project_id, { name, color })
                    }
                    onChange={(next) => void patch({ tags: next })}
                  />
                </FieldCell>

                {/* SP-6 — the type. Epic is a type that only a top-level task
                    may wear, so the epic option is disabled on a subtask. */}
                <FieldCell label="Type" icon="Layers">
                  <SelectButton
                    label="Type"
                    layer="top"
                    align="end"
                    widthClass="w-full"
                    value={task.type_id ?? ""}
                    disabled={busy || typesFor !== task.project_id}
                    onChange={(next) => void changeType(next)}
                    options={typeSelectOptions(taskTypes, task, milestones)}
                  />
                </FieldCell>

                {/* D77 — when the work starts, shared. A DATE, so the value is
                    the day itself, never routed through `new Date()` (the
                    `start_date` note on `TaskRow`). My Tasks hides the task
                    until this day. */}
                <FieldCell label="Start" icon="CalendarDays">
                  <Input
                    type="date"
                    inputSize="sm"
                    aria-label="Start date"
                    value={task.start_date ? task.start_date.slice(0, 10) : ""}
                    disabled={busy}
                    onChange={(e) => void patch({ start_date: e.target.value || null })}
                  />
                </FieldCell>

                {/* D77 — the ONE estimate: the number People capacity and the
                    analytics read, and the one My Tasks plans a day with. */}
                <FieldCell label="Estimate" icon="Timer">
                  <SelectButton
                    label="Estimate"
                    widthClass="w-full"
                    value={task.estimate_mins == null ? "" : String(task.estimate_mins)}
                    disabled={busy}
                    onChange={(next) =>
                      void patch({ estimate_mins: next === "" ? null : Number(next) })
                    }
                    options={estimateOptions(task.estimate_mins)}
                  />
                </FieldCell>

                {/* D77 — read-only: every member's timed blocks, summed. One
                    member's actuals are theirs; the total is the work's. */}
                <FieldCell label="Time spent" icon="Hourglass">
                  <span
                    className={
                      spent ? "text-sm text-foreground" : "text-sm text-muted-foreground"
                    }
                  >
                    {spent === null ? "…" : spent > 0 ? durationLabel(spent) : "None yet"}
                  </span>
                </FieldCell>

                {/* SP-9 — an epic rolls up EVERY slice below it that the reader
                    can see. The board card keeps its direct-child count. */}
                {rollup && !asMilestone ? (
                  <FieldCell label="Progress" icon="GitBranch">
                    <span className="text-sm text-foreground" data-testid="epic-rollup">
                      {rollupLine(rollup)}
                    </span>
                  </FieldCell>
                ) : null}

                <FieldCell label="Repeats" icon="Repeat">
                  <RepeatEditor taskId={task.id} bare />
                </FieldCell>
              </div>
            </CollapsibleSection>

            {/* D77 — the description is EDITED here, in both apps. It was
                read-only in Projects, and My Tasks' Notes was the only writer.
                Prose gets the whole width at every stop (#408 stacked the
                sections, so there is no grid to escape). */}
            <CollapsibleSection
              label="Description"
              icon="AlignLeft"
              {...fold("description")}
            >
              {/* WS-57 TR-4 — the saved text draws as Markdown, with images.
                  The plain field stays the editor (a rich editor is
                  WS-27ao's). An empty description shows the field, as it
                  always did. A pasted or dropped image uploads and lands at
                  the caret as `![name](url)`. */}
              {showDescriptionField ? (
                <Textarea
                  ref={descriptionBox}
                  value={description}
                  disabled={busy}
                  rows={4}
                  placeholder="What this task is about — notes, links, context…"
                  aria-label="Description"
                  onChange={(e) => writeDescription(e.target.value)}
                  onFocus={() => editDescription(true)}
                  onBlur={() => {
                    editDescription(false);
                    saveDescription();
                  }}
                  onPaste={(e) => inline.pasteInto(e, descriptionTarget)}
                  onDragOver={inline.allowDrop}
                  onDrop={(e) => inline.dropInto(e, descriptionTarget)}
                />
              ) : (
                // A row, not an absolute button: `.cc-control` sets
                // `position: relative`, which beats a utility class.
                <div className="flex items-start gap-1">
                  <div
                    data-testid="description-view"
                    className="min-w-0 flex-1 cursor-text break-words rounded-lg px-1 py-1 text-sm text-foreground hover:bg-muted/40"
                    onClick={(e) => {
                      if (clickEdits(e)) editDescription(true);
                    }}
                  >
                    <MarkdownBody content={keepLineBreaks(forView(description))} plainEmails taskRefs
                      taskRefResolver={refResolver} projectPills />
                  </div>
                  <Button
                    className="shrink-0"
                    variant="ghost"
                    size="icon-xs"
                    icon="Pencil"
                    aria-label="Edit description"
                    title="Edit description"
                    disabled={busy}
                    onClick={() => editDescription(true)}
                  />
                </div>
              )}
            </CollapsibleSection>

            {/* Tags and Repeats were a "Properties" section here until
                2026-10-19. They are Details rows now, and the fold id is gone
                from `sectionFold.ts`, so a member who folded it loses nothing. */}
          </div>

          {/* Custom fields bring their own section chrome, so they sit OUTSIDE
              the padded column. Renders nothing when the project defined no
              fields. */}
          <CustomFieldValues task={task} fields={fields} onChanged={onChanged} />
        </div>

        <div role="tabpanel" aria-label={TASK_TAB_LABEL.related} hidden={tab !== "related"}>
          <div className={SECTION_COLUMN}>
            {/* Other tasks: subtasks, and the blocks / relates / duplicates
                links of WS-27p. Named "Links & subtasks" until 2026-10-13,
                when the Links section below took that word for URLs. The fold
                id stays "links" so a member's folded state survives. */}
            <CollapsibleSection
              label={asMilestone ? "Related" : "Subtasks & related"}
              icon="GitBranch"
              count={relationCount}
              className={twoColumn ? "min-w-0" : undefined}
              // Mounted while folded, as Links is: the block reports the
              // Related tab's count (ORC-3).
              keepMounted
              {...fold("links")}
            >
              <div className="space-y-2">
                {onOpenTask ? (
                  <RelationsBlock
                    taskId={task.id}
                    task={task}
                    refreshKey={relationsKey}
                    onOpenTask={onOpenTask}
                    statuses={statuses}
                    onSubtaskChanged={() => {
                      void reload();
                      onTaskAdded?.();
                    }}
                    onCount={setRelationCount}
                    hideSubtasks={asMilestone}
                  />
                ) : null}
                {asMilestone ? null : (
                  <Input
                    ref={subtaskBox}
                    icon="Plus"
                    value={subtask}
                    disabled={busy}
                    onChange={(e) => setSubtask(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        void addSubtask();
                      }
                    }}
                    placeholder="Break this down…"
                    aria-label="Add a subtask"
                  />
                )}
              </div>
            </CollapsibleSection>

            {/* WS-57 TR-2: pull requests, issues, commits, docs and URLs. */}
            <CollapsibleSection
              label="Links"
              icon="Link"
              count={linkCount}
              className={twoColumn ? "min-w-0" : undefined}
              // Mounted while folded: the list reports the header's count, and
              // a folded, unmounted list left the last task's count behind
              // (review of WS-57 TR-2).
              keepMounted
              {...fold("refs")}
            >
              <TaskLinks
                key={task.id}
                taskId={task.id}
                onCount={setLinkCount}
                inputRef={linkBox}
              />
            </CollapsibleSection>
          </div>
        </div>

        {/* The tab is the heading, so Files draws no section of its own. */}
        <div role="tabpanel" aria-label={TASK_TAB_LABEL.files} hidden={tab !== "files"}>
          <div className="px-3 py-3">
            <div className="space-y-1">
              {files.map((f) => {
                const kind = previewKind(f.mime);
                const size = readableSize(f.size);
                return (
                  <div
                    key={f.attachment_id}
                    className="flex items-center gap-2 rounded-md border border-border bg-card p-1.5 text-xs"
                  >
                    {/* ⚠️ The thumbnail is a BUTTON, not a link: a link
                        opened a tab and lost the task. */}
                    <button
                      type="button"
                      onClick={() => setViewing(f)}
                      aria-label={`Open ${f.name}`}
                      className="flex min-w-0 flex-1 items-center gap-2 text-left"
                    >
                      {kind === "image" ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img
                          src={f.url}
                          alt=""
                          loading="lazy"
                          className="h-9 w-9 shrink-0 rounded border border-border object-cover"
                        />
                      ) : (
                        <span
                          className="flex h-9 w-9 shrink-0 items-center justify-center rounded border border-border bg-muted"
                          aria-hidden
                        >
                          <Icon
                            name={kind === "document" ? "FileText" : "Paperclip"}
                            className="h-4 w-4 text-muted-foreground"
                          />
                        </span>
                      )}
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-foreground">
                          {f.name}
                        </span>
                        <span className="block truncate text-[10px] text-muted-foreground">
                          {[kind === "none" ? "Downloads" : "Preview", size]
                            .filter(Boolean)
                            .join(" · ")}
                        </span>
                      </span>
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      aria-label={`Remove ${f.name}`}
                      title="Removes it from this task; the file itself is kept"
                      onClick={() => void detach(f.attachment_id)}
                      className="shrink-0 text-muted-foreground hover:text-foreground"
                    >
                      <Icon name="X" className="h-3 w-3" />
                    </button>
                  </div>
                );
              })}
              {[...uploading, ...inline.pending].map((name, i) => (
                <div
                  key={`uploading:${i}:${name}`}
                  className="flex items-center gap-2 rounded-md border border-dashed border-border px-2 py-1.5 text-xs text-muted-foreground"
                >
                  <Icon name="Loader2" className="h-3.5 w-3.5 shrink-0 animate-spin" />
                  <span className="min-w-0 flex-1 truncate">{name}</span>
                </div>
              ))}
              {files.length === 0 &&
              uploading.length === 0 &&
              inline.pending.length === 0 ? (
                <p className="text-xs text-muted-foreground">Nothing attached.</p>
              ) : null}
            </div>
            <Button
              className="mt-2"
              variant="secondary"
              size="sm"
              icon="Upload"
              loading={uploading.length > 0}
              disabled={busy}
              onClick={() => filePicker.current?.click()}
            >
              {uploading.length > 0 ? "Uploading…" : "Attach files"}
            </Button>
          </div>
        </div>

        {/* ⚠️ TWO lists, not one stream with a filter drawn over it. `Tabs`
            is the shared bar (§5). Comments come first (D172.7). The tab is
            the heading. `min-w-0` stops a long unbroken comment forcing the
            panel wider. */}
        <div role="tabpanel" aria-label={TASK_TAB_LABEL.discussion} hidden={tab !== "discussion"}>
          <div className="min-w-0 px-3 py-3">
            <Tabs
              chrome="inline"
              className="mb-3"
              activeTab={stream}
              onTabChange={(id) => setStream(id as "comments" | "activity")}
              tabs={[
                {
                  id: "comments",
                  label: "Comments",
                  icon: "MessageSquare",
                  count: comments.total,
                  note: "What people wrote",
                },
                {
                  id: "activity",
                  label: "Activity",
                  icon: "History",
                  count: events.total,
                  note: "What happened to this task",
                },
              ]}
            />

            {stream === "comments" ? (
              <ol className="space-y-4">
                {threadComments(comments.rows).map(({ root, replies }) => (
                  <li key={root.id}>
                    <Entry
                      activity={root}
                      fields={fields}
                      personLabels={personLabels}
                      refResolver={refResolver}
                    />
                    {/* ONE level: the gateway refuses a reply to a reply. */}
                    <div className="mt-1 flex items-center gap-1">
                      <Button
                        variant="ghost"
                        size="sm"
                        icon="CornerDownRight"
                        onClick={() => startReply(root)}
                      >
                        Reply
                      </Button>
                      {replies.length ? (
                        <span className="text-[11px] text-muted-foreground">
                          {replies.length}{" "}
                          {replies.length === 1 ? "reply" : "replies"}
                        </span>
                      ) : null}
                    </div>
                    {replies.length ? (
                      <ol className="mt-2 space-y-3 border-l border-border pl-3">
                        {replies.map((reply) => (
                          <li key={reply.id}>
                            <Entry
                              activity={reply}
                              fields={fields}
                              personLabels={personLabels}
                              refResolver={refResolver}
                            />
                          </li>
                        ))}
                      </ol>
                    ) : null}
                  </li>
                ))}
                {comments.rows.length === 0 ? (
                  <li className="text-sm text-muted-foreground">
                    No comments yet. Say something below.
                  </li>
                ) : null}
              </ol>
            ) : (
              <>
                <ol className="space-y-3">
                  {shownEvents.shown.map((activity) => (
                    <li key={activity.id}>
                      <Entry
                        activity={activity}
                        fields={fields}
                        personLabels={personLabels}
                        refResolver={refResolver}
                      />
                    </li>
                  ))}
                  {events.rows.length === 0 ? (
                    <li className="text-sm text-muted-foreground">
                      Nothing has happened to this task yet.
                    </li>
                  ) : null}
                </ol>
                {shownEvents.hidden > 0 ? (
                  <Button
                    className="mt-2"
                    variant="secondary"
                    size="sm"
                    icon="ChevronDown"
                    onClick={() => void showAllEvents()}
                  >
                    Show {shownEvents.hidden} older
                  </Button>
                ) : null}
                {allEvents && events.rows.length > ROLLUP_AT ? (
                  <Button
                    className="mt-2"
                    variant="ghost"
                    size="sm"
                    icon="ChevronUp"
                    onClick={() => setAllEvents(false)}
                  >
                    Show less
                  </Button>
                ) : null}
              </>
            )}
          </div>
        </div>
        </div>
      </div>

      {/* ⚠️ The composer belongs to the COMMENTS list, and is hidden with it:
          on another tab, and on Activity (ORC-3). */}
      <div
        className="shrink-0 border-t border-border bg-card p-3"
        // ⚠️ On the CONTAINER, not the field. Tab from the field to a
        // mention button blurs the field, and a field-level blur unmounted
        // the row that held the next focus, so focus fell to <body>.
        onFocus={() => setComposing(true)}
        onBlur={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setComposing(false);
        }}
        hidden={tab !== "discussion" || stream !== "comments"}
        onDragOver={inline.allowDrop}
        onDrop={(e) => inline.dropInto(e)}
      >
        {replyTo ? (
          <div className="mb-2 flex items-center gap-2 rounded-md border border-border bg-background px-2 py-1.5">
            <Icon name="CornerDownRight" className="h-3 w-3 shrink-0 text-muted-foreground" />
            <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">
              Replying to{" "}
              <span className="text-foreground">
                {labelWith(personLabels)(replyTo.created_by ?? "system")}
              </span>
              {replyTo.body ? ` — “${excerpt(replyTo.body)}”` : ""}
            </span>
            <Button
              variant="ghost"
              size="icon-xs"
              icon="X"
              aria-label="Cancel reply"
              title="Write a new comment instead"
              onClick={() => setReplyTo(null)}
            />
          </div>
        ) : null}
        {/* ⚠️ ONE line until the member writes (owner, 2026-10-19). Three
            rows, a mention row and a full-width button were pinned under
            every task, a fifth of the panel's height before anybody had
            anything to say. Focus, a draft or a reply opens it. */}
        <Textarea
          ref={commentBox}
          value={comment}
          onChange={(e) => writeComment(e.target.value)}
          onPaste={(e) => inline.pasteInto(e, commentTarget)}
          onDragOver={inline.allowDrop}
          onDrop={(e) => inline.dropInto(e, commentTarget)}
          placeholder={replyTo ? "Write a reply…" : "Add a comment…"}
          aria-label={replyTo ? "Write a reply" : "Add a comment"}
          rows={composerOpen ? 3 : 1}
        />
        {composerOpen ? (
          <div className="mt-2 flex flex-wrap items-center gap-1">
            {mentionable.length ? (
              <span className="text-[11px] text-muted-foreground">Mention</span>
            ) : null}
            {mentionable.map((who) => (
              <Button
                key={who}
                variant="ghost"
                size="sm"
                // The click must land before the field's blur closes this row.
                onMouseDown={(e: React.MouseEvent) => e.preventDefault()}
                onClick={() => mention(who)}
              >
                @{who.split("@")[0]}
              </Button>
            ))}
            <Button
              className="ml-auto"
              size="sm"
              icon={replyTo ? "CornerDownRight" : "MessageSquare"}
              onClick={addComment}
              // TR-4: not while an image in the text is still going up.
              disabled={busy || !comment.trim() || inline.waiting(comment)}
            >
              {replyTo ? "Reply" : "Comment"}
            </Button>
          </div>
        ) : null}
        {notDelivered ? (
          <p className="mt-1 text-[11px] text-muted-foreground">{notDelivered}</p>
        ) : null}
      </div>
      {/* The picker is a Button, not a bare file input (S5). The input
          stays in the tree, hidden, because it is the only way to raise the
          OS file dialog. Fenced by conformance rule 7.
          ⚠️ At the ROOT, never inside the Files section. A folded section
          unmounts its content, so the toolbar's Attach found no input and
          raised no dialog (verifier, 2026-10-19). */}
      <input
        ref={filePicker}
        type="file"
        multiple
        className="hidden"
        tabIndex={-1}
        aria-hidden
        onChange={(e) => {
          void uploadFiles(e.target.files);
          e.target.value = "";
        }}
      />
      {/* The viewer is mounted at the root rather than inside the Files
          section, so it is not clipped by the scroll container. */}
      <AttachmentViewer
        file={viewing}
        busy={busy}
        onClose={() => setViewing(null)}
        onRemove={(id) => {
          setViewing(null);
          void detach(id);
        }}
      />
      {subtaskComplete.dialog}
      {remindOpen && <RemindMeModal taskId={task.id} taskTitle={task.title} onClose={() => setRemindOpen(false)} />}
    </>
  );
}
