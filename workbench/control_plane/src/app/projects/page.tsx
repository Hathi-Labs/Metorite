"use client";

/**
 * Projects — departments, projects, subprojects, tasks and subtasks.
 *
 * Spec: `project-docs/specs/project_management_app.md` §5 · ticket WS-27d.
 *
 * ONE app, projected into every Center. `?center=<slug>` pre-filters the tree
 * to that Center's granted departments — **presentation only**: the server's
 * grant model already decided which projects came back at all, so a
 * hand-edited slug shows nothing the caller could not already reach (R9, and
 * `lib/tree.filterByCenter`'s own test says so).
 */

import { usePhoneBar } from "@/lib/shell/phoneBarEvent";
import { useBarTap } from "@/lib/phoneBarTap";
import Icon, { themedIcon } from "@/components/Icon";
import { ContextMenu } from "@/components/ContextMenu";
import RailRow from "@/components/ui/RailRow";
import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import AssistantToggle from "@/components/AssistantToggle";
import { AppSearchButton, AppTopBar } from "@/components/AppTopBar";
import { ShellJob } from "@/lib/shell/doJob";
import { visibleName } from "@/components/inviteAddresses";
import { CHAT_HREF, OPEN_CHAT_JOB } from "@/lib/runActivity";
import { askRailSession } from "@/lib/railSessions";
import { PROJECTS_AGENT } from "@/lib/projectsAgent";
import { type ModeOption, ModeSwitch } from "@/components/ModeSwitch";
import { useToast } from "@/components/ui/Toast";
import { PROJECT_STATES } from "@/lib/statusAccent";
import { domClickWalk, shouldDismiss } from "@/lib/outsideClick";
import { LayoutBoundary } from "@/components/LayoutBoundary";
import { useMobileDrawer } from "@/components/AppShell";
import { AppHomeCanvas, HOME_NAV_LABEL, HomeNavRow, dashboardName, useAppHome } from "@/components/appHome/appHomeView";
import { useViewMode } from "@/components/ViewModeProvider";
import { Fragment, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import {
  type GrantRow,
  type ProjectRow,
  type StatusRow,
  type TaskRow,
  type FieldRow,
  type TagRow,
  type TaskTypeRow,
  type NodeSummary,
  type StuckReport,
  type LoadReport,
  type OutlookReport,
  type ThroughputReport,
  type FinishedReport,
  type ViewRow,
  agentRunsApi,
  attentionApi,
  decisionsApi,
  projectsApi,
  projectsKey,
  projectWatchersApi,
  type ProjectWatchState,
  PROJECTS_CACHE,
  ProjectsApiError,
  templatesApi,
  mapDetail,
} from "./lib/api";
import { type WaitRequest, nextWaitRequest, takenWait } from "./lib/askPerson";
import { type MembersRead, canShare } from "./lib/projectMembers";
import {
  BROWSE_LABEL,
  NO_PROJECT_BODY,
  NO_PROJECT_RAIL,
  NO_PROJECT_TITLE,
  SCOPE_TABS,
  type ProjectScope,
  joinable,
  sidebarRoots,
  treeSubtitle,
} from "./lib/myProjects";
import { clearReady, markReadyOnOpen } from "./lib/agentReady";
import {
  appliedMessage,
  newApplyKey,
  refusalText,
  type TemplateRow,
} from "./lib/templates";
import { NewFromTemplateDialog } from "./components/NewFromTemplateDialog";
import { SaveAsTemplateDialog } from "./components/SaveAsTemplateDialog";
import { FieldManager } from "./components/FieldManager";
import { ConvertFolderDialog } from "./components/ConvertFolderDialog";
import BrowseProjects from "./components/BrowseProjects";
import { MembersDialog } from "./components/MembersDialog";
import { ShareButton } from "./components/ShareButton";
import { ProjectHistoryDialog } from "./components/ProjectHistory";
import { useProjectMembers } from "./components/useProjectMembers";
import { DeleteProjectDialog } from "./components/DeleteProjectDialog";
import { MoveDialog } from "./components/MoveDialog";
import { AgentWorkStrip } from "./components/AgentWorkStrip";
import { useAgentLensesOn } from "@/lib/shell/shellPrefs";
import { AgentsAtWorkView, useAgentMap, useAgentsAtWork } from "./components/AgentsAtWork";
import { AgentsCanvas } from "./components/AgentsCanvas";
import { LENS_LABEL as AGENTS_LENS_LABEL } from "./lib/agentsAtWork";
import { projectSummary } from "./lib/projectSummary";
import { arriveAt, backLabel, EMPTY_TRAIL, pushStep, stepBack, type Trail } from "./lib/taskTrail";
import { isEpicTask } from "./lib/taskEpic";
import { useMilestoneProbe } from "./lib/milestoneProbe";
import { useProjectLink } from "./components/useProjectLink";
import { intoRow, onlyOpen } from "./components/useRereadOnPlan";
import { useTaskWrites } from "./components/useTaskWrites";
import { CARD_PLACE, type ReturnTo, returnFocus, returnPlace } from "./lib/focusReturn";
import { taskRef } from "./lib/card";
import { NeedsAttentionList } from "./components/NeedsAttentionList";
import { type AttentionPage, LENS_LABEL, badgeText } from "./lib/needsAttention";
import { AskAgentDialog } from "./components/AskAgentDialog";
import { MergeTasksDialog } from "./components/MergeTasksDialog";
import { MoveTasksDialog } from "./components/MoveTasksDialog";
import { useSubtaskComplete } from "./components/useSubtaskComplete";
import { type DropNode, type TreeDropTarget, inFullTree, planTreeDrop } from "./lib/treeDrop";
import { LifecyclePolicy } from "./components/LifecyclePolicy";
import { StatusManager } from "./components/StatusManager";
import ImportDialog from "./components/ImportDialog";
import ProjectsSettings, { type SettingsSection } from "./components/ProjectsSettings";
import {
  type SettingsSeed,
  nextSettingsSeed,
  plainSettingsSeed,
  settingsSeedKey,
} from "./lib/settingsSeed";
import { canImport, importEnabled } from "./lib/importFlow";
import { useAccess } from "@/components/AccessProvider";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { TagManager } from "./components/TagManager";
import { BulkBar } from "./components/BulkBar";
import { FilterChrome } from "./components/CompactFilterBar";
import { PhoneProjectTitle, ProjectHeaderTitle } from "./components/ProjectHeaderTitle";
import { ViewTabs } from "./components/ViewTabs";
import { BacklogCanvas } from "./components/BacklogCanvas";
import { WorkStyleDialog } from "./components/WorkStyleDialog";
import { GitHubRepoDialog } from "./components/GitHubRepoDialog";
import { useProjectRepo } from "./components/useProjectRepo";
import {
  GITHUB_REPO_LABEL, firstRepoNode, hasRepoLink, takesIssuesFilter, takesRepo,
} from "./lib/githubRepo";
import { probeSprints } from "./lib/backlogCanvas";
import { rememberEpicTypes } from "./lib/milestonePage";
import { miraDraft } from "./lib/planView";
import { MilestoneDialog, type ExistingTask } from "./components/MilestoneDialog";
import { NewMenu } from "./components/NewMenu";
import { PlanCanvas } from "./components/PlanCanvas";
import {
  type MilestoneView,
  MilestoneReadError,
  MilestoneViewProvider,
  useMilestoneMove,
  useMilestoneRead,
} from "./components/milestoneView";
import { PutInMilestoneDialog, type PutTask } from "./components/PutInMilestoneDialog";
import { openAssistant } from "@/lib/shell/assistant";
import { WORK_STYLE_LABEL } from "./lib/projectMenu";
import { backlogOffered, canvasOnScreen, canvasesFor, stylePickerOffered } from "./lib/viewTabs";
import { savedStyleTitle, workStyleOf } from "./lib/workStyle";
import { chromeKind, compactChromeEnabled, loadedOfTotal } from "./lib/compactChrome";
import {
  isMyTasksApp,
  isMyWorkId,
  landingApp,
  linkKeepsApp,
  myWorkEnabled,
  myWorkNavCounts,
  projectsUndoScope,
} from "./lib/myWork";
import { MY_TASKS_MODES, asChip, myTasksHref, applyMyTasksUpdate, myTasksMode, myTasksModeFor, readPickedMode, writePickedMode, type MyTasksRaw, withoutMyTasks } from "./lib/myTasks";
import MyTasksSpace, {
  DEFAULT_MY_TASKS_VIEW,
  MyTasksActionRow,
  type MyTasksView,
  useMyAttention,
  useMySummary,
} from "./components/MyTasksSpace";
import {
  MIXED_MOVE_HINT,
  PERSONAL_ARCHIVED_FOLD_ID,
  PERSONAL_SECTION_HINT,
  PERSONAL_SECTION_LABEL,
  displayNodeName,
  isPersonalNode,
  isPersonalProject,
  isPersonalRoot,
  personalEmptyLine,
  personalHeading,
  personalPlaceCount,
  PERSONAL_SPACE_NOTE,
  lookupRoots,
  moveDestinationRoots,
  personalRoots,
  rememberPersonalRoot,
  splitPersonal,
} from "./lib/personalTree";
import { openCount } from "./lib/progressWheel";
import MyWorkHost from "./components/MyWorkHost";
import { useTaskStore } from "@/app/tasks/lib/taskStore";
import { FINISHED_WORDS } from "@/app/tasks/lib/viewTitles";
import {
  finishedOnPath,
  finishedReceipt,
  isFinished,
  notFinishedLine,
  onRunStateChange,
  runStateChanged,
} from "@/lib/finishedProject";
import { NOT_FINISHED, closesTask } from "@/lib/statusCategory";
import { NotificationBell } from "./components/NotificationBell";
import { shellDockOn } from "@/lib/shell/dockFlag";
import { shellChatOn } from "@/lib/shell/chatFlag";
import { useAssistantFacts } from "@/lib/shell/assistant";
import { TASK_CARD_FRAME } from "@/lib/layers";
import { projectsAssistantFacts } from "./lib/assistantFacts";
import { assistantLevel, describeFilters } from "./lib/assistantPersona";
import { type CreatingDraft, ProjectTree } from "./components/ProjectTree";
import type { ProjectMenuHandlers } from "./lib/projectMenu";
import { CalendarView } from "./components/CalendarView";
import { MoreTasksBar } from "./components/MoreTasksBar";
import { SearchPalette } from "./components/SearchPalette";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import DeleteTaskDialog from "./components/DeleteTaskDialog";
import { deleteTaskCopy, deleteTasksCopy } from "./lib/deleteCopy";
import { afterDeleteTitle } from "./lib/deleteSubtasks";
import { TimelineView } from "./components/TimelineView";
import { TableView } from "./components/TableView";
import { TaskBoard } from "./components/TaskBoard";
import { TaskList } from "./components/TaskList";
import {
  type AgentFocus,
  type AnyAgentFocus,
  type HoldFocus,
  isHoldFocus,
  type AgentSummary,
  isAgentWork,
  isWaitingOnMe,
  matchesAgentFocus,
} from "./lib/agentRuns";
import { epicOptions, filterByEpic } from "./lib/epicFilter";
import { TaskPanel } from "./components/TaskPanel";
import type { TaskWhere } from "@/components/TaskPanelHeader";
import { SequenceIntro, ShortcutsSheet } from "@/components/ShortcutsSheet";
import { TriageRail } from "./components/TriageRail";
import { AssistantRail } from "./components/AssistantRail";
import SidePanelEditor from "@/components/SidePanelEditor";
import SidePanelMotion from "@/components/ui/SidePanelMotion";
import {
  getState as getSidePanelState,
  subscribe as subscribeSidePanel,
} from "@/lib/sidePanelStore";
import {
  BOARD_MIN_REM,
  SidePanelFitContext,
  sidePanelFits,
} from "@/lib/sidePanelFit";
import { drawerStep } from "./lib/drawerOwner";
import { moveFollowUp } from "./lib/moveRefresh";
import { useLiveRefresh } from "@/lib/liveRefresh";
import { invalidate } from "@/lib/dataCache";
import { useFrontendTool } from "@/hooks/useFrontendTool";
import {
  SAVED_VIEW_POSITION,
  currentAxisKey,
  dropBoardView,
  optimisticDrop,
  openBoardId,
  orderBearingView,
  type planDrop,
} from "./lib/board";
import {
  appendTasks, boardReadParams, columnReadFilter, columnSizes, countsOf, heldInColumn, nextBoardPage,
  nextTaskPage, type StatusCounts,
} from "./lib/paging";
import { drawsAsRow } from "./lib/milestoneGroups";
import {
  type CalendarLayout,
  calendarGrid,
  calendarWindow,
  dayKey,
  shiftGrid,
} from "./lib/calendar";
import {
  type CommandActions,
  type CommandContext,
  SEQUENCE_TIMEOUT_MS,
  DARK_GATED_MODES,
  type SettledRead,
  agentsOffered,
  resolveMode,
  VIEW_MODES,
  type ViewMode,
  availableCommands,
  isSequenceKey,
  isInPopup,
  isTypingTarget,
  shortcutSections,
  stepSequence,
} from "./lib/commands";
import {
  DEFAULT_PANEL_MODE,
  type PanelMode,
  isOverlayMode,
  readPanelMode,
  writePanelMode,
} from "./lib/panelMode";
import { isOpenShortcut } from "./lib/search";
import type { Edge, TimelineWindow, TimelineZoom } from "./lib/timeline";
import { windowCentre, windowFor, windowIncluding } from "./lib/timeline";
import {
  type BoardLanes,
  EMPTY_FILTERS,
  type Filters,
  type GroupBy,
  NO_LANES,
  type SubtaskMode,
  assigneesIn,
  drawnAxis,
  fromConfig,
  groupTasks,
  isFiltered,
  labelPeople,
  mergeAssignees,
  toConfig,
  toQuery,
} from "./lib/grouping";
import {
  effectiveSubtaskMode,
  overlayWithSubtasks,
  sendsTopLevel,
  storedSubtasks,
  subtaskReadParams,
  visibleTasks,
} from "./lib/subtaskView";
import { filenameFromDisposition, saveCsv } from "@/lib/export";
import { type UndoEntry, inversePatch } from "@/lib/undo";
import { type MovedRow, moveUndoPlan, registerUndoStep } from "./lib/taskUndo";
import { useTaskUndo } from "./components/useTaskUndo";
import {
  CASCADE_DEFAULTS,
  archiveReceipt,
  bulkSubtaskSummary,
  bulkSummaryLine,
  moveReceipt,
  subtaskCount,
} from "@/lib/subtaskCascade";
import { IncludeSubtasksBox } from "@/components/SubtaskCascade";
import { peek, read } from "@/lib/dataCache";
import { useCachedResource } from "@/lib/useCachedResource";
import { SkeletonBoard, SkeletonTree } from "@/components/ui/Skeleton";
import { useUndoScope } from "@/components/UndoProvider";
import UndoControls from "@/components/UndoControls";
import { exportFilename, exportPath } from "./lib/export";
import type { ExportFormat } from "@/lib/export";
import { DEFAULT_SHOWN, sameFieldSet } from "./lib/shownFields";
import { toggleLane } from "./lib/swimlanes";
import type { TableSort } from "./lib/table";
import {
  buildRequest,
  clickSelect,
  describeOutcome,
  soleProject,
  prune,
  visibleIds,
} from "./lib/selection";
import { fetchAccess } from "@/lib/access";
import {
  type ChildOption,
  childCreationOptions,
  filterByCenter,
  flatten,
  isTrueRoot,
  levelOf,
  pathTo,
  spansMultipleProjects,
  type NodeKind,
  type NodeLevel,
  nodeKind,
  showsDashboard,
  spaceOf,
  taskWhere,
} from "./lib/tree";
import { forgetFold, markHidden, openFolds, resumeFold, toggleFold, useFoldOpen } from "./lib/treeFold";
import {
  ARCHIVED_FOLD_ID,
  type ArchivedEntry,
  groupByPath,
  splitArchived,
} from "./lib/archivedRoots";
import { archiveBar, restoreFailedTitle } from "./lib/archiveBar";
import { rootOf } from "./lib/useTaskById";
import { lanesAfter, planShowView } from "./lib/chatView";
import ReportsView from "./components/ReportsView";
import { QuestionsView } from "./components/QuestionsView";
import { useQuestionsBadge } from "./components/useQuestionsBadge";
import NodeDashboard from "./components/NodeDashboard";
import ProjectsHome from "./components/ProjectsHome";
import { defaultSelection, newSpaceHref, phoneSheetFor } from "./lib/homeSelection";
import SpaceSettings from "./components/SpaceSettings";
import {
  chatEnabled,
  projectAppSections,
  resolveAppChip,
  resolveAppLink,
  type ProjectAppId,
  SPACES_SECTION_LABEL,
} from "./lib/projectApps";
import {
  DOCK_QUERY,
  chatDockState,
  readChatDocked,
  assistantButton,
  writeChatDocked,
} from "./lib/chatDock";

/**
 * The sidebar's own destinations, with the flagged entries resolved
 * (WS-27bm — `NEXT_PUBLIC_PROJECTS_CHAT` flips "AI chat" to live). Read once:
 * `NEXT_PUBLIC_*` is inlined at build time, so this cannot change at runtime.
 */
/**
 * D99: with the chat bar on, the one assistant replaces this app's chat. The
 * "AI chat" destination leaves the sidebar, the dock and its toggle never
 * draw, and the page tells the assistant what it shows instead.
 */
const ONE_ASSISTANT = shellChatOn();
const PROJECT_APP_SECTIONS = ONE_ASSISTANT
  ? projectAppSections()
      .map((s) => ({ ...s, items: s.items.filter((i) => i.id !== "ai-chat") }))
      .filter((s) => s.items.length > 0)
  : projectAppSections();
/** The same flag, as the dock reads it (`lib/chatDock.ts`). */
const CHAT_LIVE = chatEnabled() && !ONE_ASSISTANT;
/**
 * WS-41 I-4 — the file import (`NEXT_PUBLIC_PROJECTS_IMPORT`, default off).
 * Read once, at module scope, for the same reason as the chat flag.
 */
const IMPORT_LIVE = importEnabled();
/** WS-64 OP-2 — the My work section (`NEXT_PUBLIC_PROJECTS_MY_WORK`, default off). */
const MY_WORK_LIVE = myWorkEnabled();

/**
 * Five modes, not Tasks' two, because the domain genuinely has five — the
 * chrome around them is what gets unified, never the count.
 *
 * `ViewMode` and `VIEW_MODES` moved to `lib/commands.ts` (WS-27ab): the
 * palette offers the same five, and a second list here is how the toolbar and
 * the palette come to disagree about what exists.
 */

/** An empty calendar window — the shape before anything has been fetched, and
 *  the shape after a failure, so the view never renders a stale month. */
const NO_MONTH = {
  rows: [] as TaskRow[],
  links: [] as Edge[],
  undated: 0,
  /** P-22 — the undated tasks themselves. The timeline gives each one a row. */
  unscheduled: [] as TaskRow[],
  truncated: false,
};

/** Which sheet the phone's bottom bar has pushed into the shell drawer. */
type Sheet = "tree" | "views" | null;

const LOADING_COPY = "Loading projects…";

/**
 * Stable empties.
 *
 * A fresh `[]` is a new identity every render, and both of these are effect
 * dependencies — a literal here re-runs the grants fan-out on every render,
 * which is one request per root project per keystroke.
 */
const NO_ROOTS: ProjectRow[] = [];
const NO_GRANTS: GrantRow[] = [];

/**
 * ── SEAM (WS-27ag) ─────────────────────────────────────────────────────────
 * The ONE place this page renders a non-canvas state. Loading, "nothing here
 * yet" and a failed fetch were three inline paragraphs in three places, two of
 * them carrying the same string and one of them dressed as calm: a failure on
 * `bg-muted`, which is the token for *quiet*, not for *this did not work*.
 *
 * The slice that follows replaces this body with the shared `EmptyState`
 * component and touches nothing else — the four call sites already funnel
 * through here. **Advisory:** this tree has no structural or layout test, so
 * nothing fails if a fifth state is written inline instead of added here.
 */
function renderState(
  kind: "loading" | "empty" | "error",
  message: string,
  /**
   * Which shape to draw while waiting. `text` stays the old paragraph, for the
   * small in-place waits ("Counting the work below…") where a skeleton would
   * be louder than the thing it stands in for.
   */
  shape: "page" | "board" | "tree" | "text" = "text"
) {
  if (kind === "error") {
    return (
      <p
        role="alert"
        className="border-b border-border bg-destructive/10 px-3 py-2 text-xs text-destructive"
      >
        {message}
      </p>
    );
  }
  /**
   * ⚠️ A skeleton is a PERFORMANCE feature, not decoration — it reads as
   * roughly twice as fast as this paragraph at identical latency, because the
   * eye gets structure to settle on and nothing jumps when the rows land.
   * `message` still travels, for the screen reader, on the primitive's
   * `role="status"`.
   */
  if (kind === "loading" && shape === "page") {
    /**
     * The COLD load, which replaces the whole page — so it has to carry the
     * rail as well as the canvas. A skeleton at the wrong geometry is worse
     * than none: it promises one layout and then hands over another, and the
     * jump is the thing that reads as slow.
     */
    return (
      <div className="flex h-full overflow-hidden">
        <div className="hidden w-64 shrink-0 border-r border-border md:block">
          <SkeletonTree />
        </div>
        <SkeletonBoard columns={4} className="flex-1" />
      </div>
    );
  }
  if (kind === "loading" && shape === "board") return <SkeletonBoard columns={4} />;
  if (kind === "loading" && shape === "tree") return <SkeletonTree />;
  return <p className="p-6 text-sm text-muted-foreground">{message}</p>;
}

/**
 * The rows of an Archived section, under the path each one came from
 * (ARC-BUG-1). A filed project leaves its parent, so without the path a
 * member cannot tell which "Phase 2" this is. Filed siblings share one label.
 * A filed space has no parent, so it has no label.
 */
function ArchivedTree({
  entries,
  selectedId,
  onSelect,
  actions,
  rootParentGen,
}: {
  entries: readonly ArchivedEntry[];
  selectedId: string | null;
  onSelect: (project: ProjectRow) => void;
  actions?: ProjectMenuHandlers;
  rootParentGen: (node: ProjectRow) => number;
}) {
  return (
    <>
      {groupByPath(entries).map((group) => {
        const where = group.path.join(" › ");
        return (
          <div key={group.entries[0].node.id}>
            {where ? (
              <p
                className="truncate px-2 pb-0.5 pt-1.5 text-xs text-muted-foreground"
                title={`From ${where}`}
                data-testid="archived-path"
              >
                {where}
              </p>
            ) : null}
            <ProjectTree
              roots={group.entries.map((entry) => entry.node)}
              selectedId={selectedId}
              onSelect={onSelect}
              actions={actions}
              rootParentGen={rootParentGen}
            />
          </div>
        );
      })}
    </>
  );
}

/**
 * The project nav — the collapsible rail on desktop, the drawer sheet on a
 * phone. ONE component, so tree-vs-drawer cannot drift into two navigations
 * with two active states; `onPicked` is only how the drawer closes itself.
 */
function ProjectNav({
  roots,
  selectedId,
  app,
  onApp,
  onSelect,
  onAddChild,
  onOpenSettings,
  onMove,
  onDropNode,
  onNewSpace,
  creating,
  onCommitCreate,
  onCancelCreate,
  onPicked,
  actions,
  onManageStatuses,
  onManageFields,
  onManageTags,
  onManageLifecycle,
  onWorkStyle,
  counts,
  questionsOn = false,
  personal = NO_ROOTS,
  home = null,
  scope = null,
  onScope,
  onBrowse,
}: {
  /**
   * AH-6 (§4.6.9b): the Dashboard entry, first in the nav, while the Home is
   * on for the org. `selected` is true on `/projects/home`. Null draws none.
   */
  home?: { selected: boolean; onOpen: () => void } | null;
  /** WS-64 PJM-3 — "My projects | All projects", or null for a person without the choice. */
  scope?: ProjectScope | null;
  onScope?: (scope: ProjectScope) => void;
  /** PJM-3 — opens Browse projects. Absent while projects have no members. */
  onBrowse?: () => void;
  /** The team rows to draw (`lib/myProjects.ts::sidebarRoots`). */
  roots: ProjectRow[];
  /** WS-64 OP-3 — the caller's own tree, drawn under "Personal". Empty with the flag off. */
  personal?: ProjectRow[];
  selectedId: string | null;
  /** The app-level destination, or null when a space/project is selected. */
  app: ProjectAppId | null;
  onApp: (id: ProjectAppId) => void;
  /** WS-64 OP-2 — the count beside each My work entry (`lib/myWork.ts`). */
  counts?: Partial<Record<ProjectAppId, number>>;
  /** WS-55 EA-18b — Questions shows only while its route answers (flag on). */
  questionsOn?: boolean;
  onSelect: (project: ProjectRow) => void;
  onAddChild: (parent: ProjectRow, option: ChildOption) => void;
  /** Open Space Settings for a space (migration 194). */
  onOpenSettings: (space: ProjectRow) => void;
  /** WS-27bk §9.12.4 — open the "Move to…" picker for a row. */
  onMove: (node: ProjectRow) => void;
  /** WS-27bk §9.12.4 slice 2 — a completed drag in the rail. */
  onDropNode: DropNode;
  /** The + on the Spaces heading. */
  onNewSpace: () => void;
  /** The row being named, drawn in place by the tree. */
  creating?: CreatingDraft | null;
  onCommitCreate: (name: string) => void;
  onCancelCreate: () => void;
  /** Called after any navigation, so the phone's drawer can close. */
  onPicked?: () => void;
  /** WS-27bg — the run-state / archive menu. */
  actions?: ProjectMenuHandlers;
  /**
   * The four ROOT-scoped screens, offered on a space row's menu. Each takes
   * the row the menu opened from, NOT the selected project — the whole point
   * of a row menu is that it acts on the row you pointed at.
   */
  onManageStatuses: (space: ProjectRow) => void;
  onManageFields: (space: ProjectRow) => void;
  onManageTags: (space: ProjectRow) => void;
  onManageLifecycle: (space: ProjectRow) => void;
  /**
   * WS-39 SP-3a — "How this team works", on any row. Absent while the org is
   * off `PROJECTS_SPRINTS_ORGS` (`stylePickerOffered`), so no row offers it.
   */
  onWorkStyle?: (node: ProjectRow) => void;
}) {
  // Filed work leaves the live tree and waits in one collapsed section at the
  // foot (owner, 2026-10-21; ClickUp, Linear and Notion all do this).
  const split = useMemo(() => splitArchived(roots), [roots]);
  const archivedOpen = useFoldOpen(ARCHIVED_FOLD_ID);
  // A personal Area that is archived leaves the live Personal tree and waits in
  // its own fold inside the Personal section (never in the team fold above).
  // OP-12b — the PERSONAL heading IS the first root, so it never draws as a row.
  const [personalAdd, setPersonalAdd] = useState<{ x: number; y: number } | null>(null);
  const personalHead = useMemo(() => personalHeading(personal), [personal]);
  const personalSplit = useMemo(() => splitPersonal(personalHead.rows), [personalHead]);
  const personalArchivedOpen = useFoldOpen(PERSONAL_ARCHIVED_FOLD_ID);
  const personalArchivedGen = useMemo(
    () => new Map(personalSplit.archived.map((entry) => [entry.node.id, entry.parentGen])),
    [personalSplit.archived],
  );
  const archivedGen = useMemo(
    () => new Map(split.archived.map((entry) => [entry.node.id, entry.parentGen])),
    [split.archived],
  );
  // `onDelete` is wrapped for the reason the comment below gives in full: it
  // RAISES A DIALOG, and on a phone this tree is the drawer sheet. Every other
  // entry writes and closes its own menu.
  const navActions = actions
    ? {
        ...actions,
        ...(actions.onDelete
          ? {
              onDelete: (project: ProjectRow, level: NodeLevel) => {
                actions.onDelete?.(project, level);
                onPicked?.();
              },
            }
          : {}),
        // WS-64 OP-10 — it raises a dialog too, so it closes the drawer.
        ...(actions.onConvert
          ? {
              onConvert: (project: ProjectRow) => {
                actions.onConvert?.(project);
                onPicked?.();
              },
            }
          : {}),
      }
    : undefined;
  return (
    <>
      {home ? (
        <HomeNavRow
          size="app"
          selected={home.selected}
          onSelect={() => {
            home.onOpen();
            onPicked?.();
          }}
        />
      ) : null}
      {/* The app's own destinations, in the main sidebar's grammar (owner
          directive 2026-08-31). "My work" is deliberately NOT here — /tasks
          is the personal lens over the one store (D52-D54), and a second
          door to it inside Projects was removed the same day. */}
      {PROJECT_APP_SECTIONS.map((section) => (
        <div key={section.id} className="mb-2">
          {section.label ? (
            <p className="px-2 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              {section.label}
            </p>
          ) : null}
          <div className="flex flex-col gap-0.5">
            {section.items
              .filter((item) => item.id !== "questions" || questionsOn)
              .map((item) => {
              const preview = item.launch === "preview";
              const active = !preview && app === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-pressed={active}
                  disabled={preview}
                  // The full label on hover, because the row truncates it (#132).
                  title={
                    preview
                      ? `${item.label} — not built yet`
                      : item.note
                        ? `${item.label} — ${item.note}`
                        : item.label
                  }
                  onClick={() => {
                    if (preview) return;
                    onApp(item.id);
                    onPicked?.();
                  }}
                  className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm tech-transition ${
                    active
                      ? "bg-primary/15 text-primary"
                      : preview
                        ? "cursor-not-allowed text-muted-foreground"
                        : "text-foreground hover:bg-muted"
                  }`}
                >
                  <Icon name={item.icon} className="h-4 w-4 shrink-0" />
                  <span className="min-w-0 flex-1 truncate">{item.label}</span>
                  {counts?.[item.id] ? (
                    <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                      {counts[item.id]}
                    </span>
                  ) : null}
                  {/* `preview` is "not built", never "hidden by permission"
                      — so it says so rather than disappearing. */}
                  {preview ? (
                    <span className="shrink-0 text-[10px] uppercase tracking-wider">
                      Soon
                    </span>
                  ) : null}
                </button>
              );
            })}
          </div>
        </div>
      ))}

      {/* WS-64 OP-3 — Personal 🔒, between My work and Spaces (D-OP-2). The same
          tree row and counts as Spaces. No "+" on the heading, because a
          personal root is not a space, and no drag, so a private node cannot
          be dropped into a team space. The row menu drops Share and Move-out
          (`projectMenu.ts`). */}
      {personal.length > 0 ? (
        <div className="mb-2" data-testid="personal-section">
          {personalHead.root ? (
            // OP-12b — the heading IS the private space: a press opens its
            // board, list and overview. The open count is the root's own.
            <div data-testid="personal-heading-row">
              <RailRow
                label={PERSONAL_SECTION_LABEL}
                tier="group"
                selected={!app && selectedId === personalHead.root.id}
                onSelect={() => {
                  onSelect(personalHead.root as ProjectRow);
                  onPicked?.();
                }}
                // No `title` on a rail row (AGENTS.md rule 12): the lock carries the hint for a screen reader.
                icon={<Icon name="Lock" className="h-4 w-4 shrink-0" role="img" aria-label={PERSONAL_SECTION_HINT} />}
                meta={
                  openCount(personalHead.root) ? (
                    <>
                      {openCount(personalHead.root)}
                      <span className="sr-only"> open tasks</span>
                    </>
                  ) : null
                }
                pinned={personalAdd != null}
                actions={<Button
                  variant="ghost"
                  size="icon-xs"
                  radius="keep"
                  className="rounded"
                  icon="Plus"
                  aria-label="New folder or project in Personal"
                  title="New project / New folder"
                  onClick={(e) => {
                    const rect = e.currentTarget.getBoundingClientRect();
                    setPersonalAdd({ x: rect.left, y: rect.bottom + 2 });
                  }}
                />}
                phoneActions={<Button
                  variant="ghost"
                  size="icon-xs"
                  radius="keep"
                  className="rounded"
                  icon="Plus"
                  aria-label="New folder or project in Personal"
                  title="New project / New folder"
                  onClick={(e) => {
                    const rect = e.currentTarget.getBoundingClientRect();
                    setPersonalAdd({ x: rect.left, y: rect.bottom + 2 });
                  }}
                />}
                buttonProps={{
                  "aria-current": !app && selectedId === personalHead.root.id ? "page" : undefined,
                }}
              />
              {personalAdd ? (
                <ContextMenu
                  x={personalAdd.x}
                  y={personalAdd.y}
                  items={childCreationOptions("project", 1).map((option) => ({
                    kind: "item" as const,
                    label: option.label,
                    icon: themedIcon(option.kind === "folder" ? "Folder" : "Plus"),
                    onSelect: () => onAddChild(personalHead.root as ProjectRow, option),
                  }))}
                  onClose={() => setPersonalAdd(null)}
                />
              ) : null}
            </div>
          ) : (
            <p
              className="flex items-center gap-1.5 px-2 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground"
              title={PERSONAL_SECTION_HINT}
            >
              <span className="min-w-0 truncate">{PERSONAL_SECTION_LABEL}</span>
              <Icon name="Lock" className="h-3 w-3 shrink-0" />
              <span className="sr-only"> — {PERSONAL_SECTION_HINT}</span>
            </p>
          )}
          {personalEmptyLine(personal) && !(creating && creating.parentId === personalHead.root?.id) ? (
            <p
              data-testid="personal-empty"
              className="flex flex-wrap items-center gap-x-1.5 px-3 py-1.5 text-xs text-muted-foreground"
            >
              <span>{personalEmptyLine(personal)}</span>
              <button
                type="button"
                className="text-primary hover:underline"
                onClick={(e) => {
                  const rect = e.currentTarget.getBoundingClientRect();
                  setPersonalAdd({ x: rect.left, y: rect.bottom + 2 });
                }}
              >
                Add one
              </button>
            </p>
          ) : null}
          {personalSplit.active.length > 0 || (creating && creating.parentId === personalHead.root?.id) ? (
          <ProjectTree
            roots={personalSplit.active}
            // The root is the heading, so its children start one generation down.
            rootParentGen={() => (personalHead.root ? 1 : 0)}
            selectedId={app ? null : selectedId}
            onSelect={(project) => {
              onSelect(project);
              onPicked?.();
            }}
            onAddChild={onAddChild}
            onOpenSettings={(space) => {
              onOpenSettings(space);
              onPicked?.();
            }}
            onMove={(node) => {
              onMove(node);
              onPicked?.();
            }}
            creating={
              creating && creating.parentId && creating.parentId === personalHead.root?.id
                ? // The root is the heading, so its draft draws at the top of the list.
                  { ...creating, parentId: null }
                : creating && creating.parentId && pathTo(personal, creating.parentId).length > 0
                  ? creating
                  : null
            }
            onCommitCreate={onCommitCreate}
            onCancelCreate={onCancelCreate}
            actions={navActions}
            onManageStatuses={(space) => {
              onManageStatuses(space);
              onPicked?.();
            }}
            onManageFields={(space) => {
              onManageFields(space);
              onPicked?.();
            }}
            onManageTags={(space) => {
              onManageTags(space);
              onPicked?.();
            }}
            onManageLifecycle={(space) => {
              onManageLifecycle(space);
              onPicked?.();
            }}
            onWorkStyle={
              onWorkStyle
                ? (node) => {
                    onWorkStyle(node);
                    onPicked?.();
                  }
                : undefined
            }
          />
          ) : null}
          {personalSplit.count > 0 ? (
            <div className="mt-1" data-testid="personal-archived-section">
              <button
                type="button"
                aria-expanded={personalArchivedOpen}
                aria-controls="projects-personal-archived-list"
                onClick={() => toggleFold(PERSONAL_ARCHIVED_FOLD_ID)}
                className="flex w-full items-center gap-1.5 rounded px-2 py-1.5 text-left text-muted-foreground tech-transition hover:bg-muted"
              >
                <Icon name={personalArchivedOpen ? "ChevronDown" : "ChevronRight"} className="h-3.5 w-3.5 shrink-0" />
                <Icon name="Archive" className="h-3.5 w-3.5 shrink-0" />
                <span className="min-w-0 flex-1 truncate text-[11px] font-semibold uppercase tracking-wider">
                  Archived
                </span>
                <span
                  className="shrink-0 text-xs tabular-nums"
                  title="Archived personal projects and areas"
                >
                  {personalSplit.count}
                  <span className="sr-only"> archived personal projects</span>
                </span>
              </button>
              {personalArchivedOpen ? (
                <div id="projects-personal-archived-list" className="opacity-75">
                  <ArchivedTree
                    entries={personalSplit.archived}
                    selectedId={app ? null : selectedId}
                    onSelect={(project) => {
                      onSelect(project);
                      onPicked?.();
                    }}
                    actions={navActions}
                    rootParentGen={(node) =>
                      (personalArchivedGen.get(node.id) ?? 0) + (personalHead.root ? 1 : 0)
                    }
                  />
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}

      {/* The Spaces section — its own heading, with the + that creates one. */}
      <div className="mb-1 flex items-center gap-1 px-2 py-1.5">
        <p className="min-w-0 flex-1 truncate text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
          {SPACES_SECTION_LABEL}
        </p>
        <button
          type="button"
          aria-label="New space"
          title="New space"
          // ⚠️ No `onPicked` here (2026-10-10). The draft row is drawn IN
          // this tree, so closing the phone drawer hid the field the tap
          // had just opened. The drawer stays open and shows the draft.
          onClick={() => onNewSpace()}
          className="shrink-0 rounded p-1 text-muted-foreground hover:bg-muted"
        >
          <Icon name="Plus" className="h-4 w-4" />
        </button>
      </div>
      {scope && onScope ? (
        <div className="px-2 pb-1.5" data-testid="project-scope">
          <Tabs
            tabs={SCOPE_TABS}
            activeTab={scope}
            onTabChange={(id) => onScope(id as ProjectScope)}
            variant="segmented"
            chrome="inline"
          />
        </div>
      ) : null}
      <ProjectTree
        roots={split.active}
        emptyText={onBrowse ? NO_PROJECT_RAIL : undefined}
        selectedId={app ? null : selectedId}
        onSelect={(project) => {
          onSelect(project);
          onPicked?.();
        }}
        // Kept open for the same reason as "New space" above: the child's
        // draft row is drawn in this tree.
        onAddChild={onAddChild}
        onOpenSettings={(space) => {
          onOpenSettings(space);
          onPicked?.();
        }}
        onMove={(node) => {
          onMove(node);
          onPicked?.();
        }}
        onDropNode={onDropNode}
        creating={creating}
        onCommitCreate={onCommitCreate}
        onCancelCreate={onCancelCreate}
        // ⚠️ `onDelete` is wrapped for the reason the block below states in
        // full: it RAISES A DIALOG, and on a phone this tree is the drawer
        // sheet, so the dialog would open behind it. Every other entry in
        // `actions` writes and closes its own menu — those are safe as they
        // are, and wrapping them would close the drawer for a state change
        // somebody wants to make twice in a row.
        actions={navActions}
        // Each closes the phone's drawer, like every other row action here —
        // a dialog opening behind an open drawer is a dialog nobody can see.
        onManageStatuses={(space) => {
          onManageStatuses(space);
          onPicked?.();
        }}
        onManageFields={(space) => {
          onManageFields(space);
          onPicked?.();
        }}
        onManageTags={(space) => {
          onManageTags(space);
          onPicked?.();
        }}
        onManageLifecycle={(space) => {
          onManageLifecycle(space);
          onPicked?.();
        }}
        onWorkStyle={
          onWorkStyle
            ? (node) => {
                onWorkStyle(node);
                onPicked?.();
              }
            : undefined
        }
      />

      {/* PJM-3 — the way to the open projects that I am not in. It raises a
          dialog, so it closes the phone's drawer. */}
      {onBrowse ? (
        <RailRow
          label={BROWSE_LABEL}
          selected={false}
          onSelect={() => {
            onPicked?.();
            onBrowse();
          }}
          icon={<Icon name="Compass" className="h-4 w-4 shrink-0" />}
        />
      ) : null}

      {/* Archived — its own section, closed until asked for. No section when
          nothing is filed. The rows are the same tree rows, so Unarchive and
          Delete are on the row's menu, and a filed project opens to read. */}
      {split.count > 0 ? (
        <div className="mt-2 border-t border-border pt-1" data-testid="archived-section">
          <button
            type="button"
            aria-expanded={archivedOpen}
            aria-controls="projects-archived-list"
            onClick={() => toggleFold(ARCHIVED_FOLD_ID)}
            className="flex w-full items-center gap-1.5 rounded px-2 py-1.5 text-left text-muted-foreground tech-transition hover:bg-muted"
          >
            <Icon name={archivedOpen ? "ChevronDown" : "ChevronRight"} className="h-3.5 w-3.5 shrink-0" />
            <Icon name="Archive" className="h-3.5 w-3.5 shrink-0" />
            <span className="min-w-0 flex-1 truncate text-[11px] font-semibold uppercase tracking-wider">
              Archived
            </span>
            <span
              className="shrink-0 text-xs tabular-nums"
              title="Archived projects, subprojects and spaces"
            >
              {split.count}
              <span className="sr-only"> archived projects</span>
            </span>
          </button>
          {archivedOpen ? (
            <div id="projects-archived-list" className="opacity-75">
              <ArchivedTree
                entries={split.archived}
                selectedId={app ? null : selectedId}
                onSelect={(project) => {
                  onSelect(project);
                  onPicked?.();
                }}
                actions={navActions}
                rootParentGen={(node) => archivedGen.get(node.id) ?? 0}
              />
            </div>
          ) : null}
        </div>
      ) : null}
    </>
  );
}

/**
 * The canvases, for the shared view switcher (`components/ModeSwitch.tsx`).
 * My Tasks draws its List / Board switch with the same control.
 */
const MODE_OPTIONS: readonly ModeOption<ViewMode>[] = VIEW_MODES.map((entry) => ({
  id: entry.id,
  icon: entry.icon,
}));

function ProjectsWorkspace() {
  const searchParams = useSearchParams();
  const router = useRouter();
  // AH-6 (`navigation_shell.md` §4.6.9b): `/projects/home` draws THIS page,
  // with the Projects dashboard in the canvas, so the dashboard keeps the app
  // bar, the side navigation and the phone drawer of every other Projects view.
  const homeView = useAppHome("/projects");
  const showHome = homeView.onHome;
  // The phone tab listener mounts once, so it reads the dashboard through a ref.
  const showHomeRef = useRef(showHome);
  useEffect(() => {
    showHomeRef.current = showHome;
  }, [showHome]);
  const center = searchParams.get("center");
  // WS-28e §6.4 — "Assign work" from the People Center lands here with the
  // assignee pre-filled. Held in STATE seeded from the param rather than read
  // live, so the ✕ can dismiss it without a navigation.
  const [prefillAssignee, setPrefillAssignee] = useState<string | null>(
    searchParams.get("assignee")
  );

  // WS-27ag — the shell. `/projects` had no mobile branch at all: a 240px nav
  // beside a five-mode canvas, plus a third column when a task opened, inside
  // the shell's `pb-nav` scroller. Every other app in the tree decides its
  // layout here.
  const { isMobile, mounted: viewMounted } = useViewMode();
  const { open: openDrawer, close: closeDrawer, isOpen: drawerOpen, shows: drawerShows } = useMobileDrawer();
  // NS-6: with the shell's one bell on, this app mounts no bell of its own.
  // Read once, as the shell reads its flags: the dev override is in
  // `localStorage`, which the server render cannot see.
  const [dockOn] = useState(() => shellDockOn());
  /** Desktop only: the left rail collapses, at Tasks' width. */
  const [railOpen, setRailOpen] = useState(true);
  /** Phone only: which sheet the bottom bar has pushed into the shell drawer. */
  const [sheet, setSheet] = useState<Sheet>(null);
  /** The page put a sheet in the shell drawer (WS-64 #8). Only then may it close it. */
  const ownsDrawer = useRef(false);

  /**
   * ── The tree, read through the shared cache ────────────────────────────
   *
   * `useCachedResource` paints the last known tree on the FIRST frame when we
   * have been here before, then revalidates underneath. Navigating away and
   * back used to re-run the whole waterfall from zero against a database a
   * ~124 ms round trip away, behind "Loading projects…" the entire time.
   *
   * `roots` is memoised off `tree.data` because the grants effect below takes
   * it as a dependency, and a fresh `[]` on every render would re-fetch every
   * root's grants on every render.
   */
  const tree = useCachedResource(projectsKey("tree"), () => projectsApi.tree());
  const roots = useMemo(() => tree.data?.rows ?? NO_ROOTS, [tree.data]);
  // WS-64 OP-3 — the caller's own tree, empty with the flag off. `roots` stays
  // the TEAM tree (Spaces, the grants fan-out, the drag). `allRoots` is where a
  // node is looked up, so a selected personal node resolves like any project.
  const personal = useMemo(() => {
    // The seam learns the stored name first, so server rows read "Personal" too.
    if (MY_WORK_LIVE) rememberPersonalRoot(tree.data?.personal);
    return personalRoots(tree.data, MY_WORK_LIVE);
  }, [tree.data]);
  const allRoots = useMemo(() => lookupRoots(roots, personal), [roots, personal]);
  // WS-64 PJM-2 (D-OP-18): the server says that projects have members here.
  const membersOn = Boolean(tree.data?.members_on);
  /** The project whose Members dialog is open. */
  const [sharing, setSharing] = useState<ProjectRow | null>(null);
  // WS-39 LOG-1: the server says that the history of a project is on here.
  const historyOn = tree.data?.history === true;
  /** The project whose History dialog is open. */
  const [historyOf, setHistoryOf] = useState<{ id: string; name: string } | null>(null);
  /** WS-64 PJM-3 — is Browse projects open? */
  const [browsing, setBrowsing] = useState(false);
  /** PJM-3 — a press on the switch, drawn before the server keeps it. */
  const [scopeNow, setScopeNow] = useState<ProjectScope | null>(null);
  const scope = tree.data?.scope ? (scopeNow ?? tree.data.scope) : null;
  const [grants, setGrants] = useState<GrantRow[]>([]);
  const [selected, setSelected] = useState<ProjectRow | null>(null);
  const [statuses, setStatuses] = useState<StatusRow[]>([]);
  const [tasks, setTasks] = useState<TaskRow[]>([]);
  /**
   * How many tasks exist under the current filters, or null before the read.
   *
   * 🔴 **The board holds a PAGE, and until 2026-09-22 it never said so.**
   * `GET /projects/tasks` caps a page at `MAX_PAGE_SIZE` and answers no
   * cursor, so a 150-task project drew 100 rows, headed the lane "To do 100",
   * and ended with the ordinary "+ Add". Fifty tasks were unreachable from the
   * board, the list and the table, while the sidebar, the overview and the
   * timeline all read the true 150 — the timeline because it loads from
   * `/calendar`, a different endpoint with a different cap. One store, three
   * lenses (D52/D53/D54), and the lenses disagreed about how much work exists.
   *
   * Keeping `total` beside the rows is what lets `MoreTasksBar` say "Showing
   * 100 of 150" and go and get the rest. See `lib/paging.ts`.
   */
  const [taskTotal, setTaskTotal] = useState<number | null>(null);
  /** A `Load more` read is in flight. Separate from the board's own loading. */
  const [loadingMore, setLoadingMore] = useState(false);
  /** #918. The true size of each status lane across the whole filtered set. */
  const [statusCounts, setStatusCounts] = useState<StatusCounts | null>(null);
  /** #918. Rows that only a column read brought. The board's own pages have
   *  not reached them, so the board's next page leaves them out
   *  (`paging.nextBoardPage`). */
  const [laneOnly, setLaneOnly] = useState<ReadonlySet<string>>(() => new Set());
  /** #918. The column whose own read is in flight, or null. */
  const [loadingColumn, setLoadingColumn] = useState<string | null>(null);
  /** #918. Moves on each `loadProject`, so a column read of the old
   *  question drops its rows. */
  const readGen = useRef(0);
  // The order board of each project that this page opened (`openBoardId`).
  const [knownBoards, setKnownBoards] = useState<Record<string, string | null>>({});
  /**
   * How many tasks are on the shelf for the board in view, or null.
   *
   * ⚠️ **Without this the archive is invisible until you go looking.** An
   * archived task leaves the board and the current-state reports, so a
   * member reading "6 open" has no way to know whether that is the whole
   * story or whether forty more are filed just out of sight. The chip
   * carries the number so the shelf announces itself.
   *
   * Counted with the SAME filters as the board, so it answers exactly "how
   * many would I see if I clicked this" — a count that ignored the tag
   * filter beside it would send people to an empty view.
   */
  const [archivedCount, setArchivedCount] = useState<number | null>(null);
  const [openTask, setOpenTask] = useState<TaskRow | null>(null);
  // The key `W` reads the open task through a ref: the key handler is bound once.
  const openTaskIdRef = useRef<string | null>(null);
  openTaskIdRef.current = openTask?.id ?? null;
  // Task 7022: the tasks left by a jump inside the panel (`lib/taskTrail.ts`).
  // A closed panel has no trail, whichever of the closes did it.
  const [trail, setTrail] = useState<Trail>(EMPTY_TRAIL);
  if (!openTask && trail.length) setTrail(EMPTY_TRAIL);
  // WS-27ab — peek · side · full, persisted per user (`lib/panelMode.ts`).
  // Read in an effect rather than a lazy initialiser: `localStorage` does not
  // exist while this renders on the server, and a first paint that disagreed
  // with the second is a hydration mismatch.
  const [panelMode, setPanelModeState] = useState<PanelMode>(DEFAULT_PANEL_MODE);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setPanelModeState(readPanelMode());
  }, []);
  const setPanelMode = useCallback((next: PanelMode) => {
    setPanelModeState(next);
    writePanelMode(next);
  }, []);
  // WS-27bm — the AI chat docked beside the board (`lib/chatDock.ts`). Read in
  // an effect for the reason `panelMode` is: no storage on the server.
  const [chatDocked, setChatDocked] = useState(false);
  // Wide enough to dock — the same media query the CSS `xl` is, subscribed,
  // so the column follows the window and a narrow one mounts no rail at all.
  const [dockWide, setDockWide] = useState(false);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setChatDocked(readChatDocked());
    const mql = window.matchMedia(DOCK_QUERY);
    const onChange = () => setDockWide(mql.matches);
    onChange();
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, []);
  // The panel's statuses are held apart from the selected project's, because a
  // task opened from a deep link can belong to a project that is not selected —
  // and a panel offering another project's statuses would offer transitions
  // that do not exist.
  const [panelStatuses, setPanelStatuses] = useState<StatusRow[]>([]);
  /**
   * The app-level destination, or null when a space/project is selected
   * (owner directive 2026-08-31 — the Projects app has its own sidebar
   * sections now).
   */
  const [app, setApp] = useState<ProjectAppId | null>(null);
  // WS-64 OP-11 — My tasks: its tab, its lens and its chip, and a counter the
  // task panel bumps so the roll-up reads its rows again.
  // PJP-13 — the tab is `null` until the member picks one. Then a desktop opens
  // the Board and a phone the List. Until the viewport is known it reads List,
  // so a phone never flashes a board. A pick, and the legacy `?app=my-today`
  // link, count as a choice: they differ from the tab on screen.
  const [myTasksRaw, setMyTasksRaw] = useState<MyTasksRaw>(() => ({
    attention: DEFAULT_MY_TASKS_VIEW.attention,
    chip: DEFAULT_MY_TASKS_VIEW.chip,
    // The page remounts when the viewport crosses the phone line, so a pick
    // lives in sessionStorage too. My tasks is not drawn at first paint.
    chosen: typeof window === "undefined" ? null : readPickedMode(window.sessionStorage),
  }));
  useEffect(() => {
    if (myTasksRaw.chosen) writePickedMode(window.sessionStorage, myTasksRaw.chosen);
  }, [myTasksRaw.chosen]);
  const myTasks = useMemo<MyTasksView>(
    () => ({
      mode: myTasksMode(myTasksRaw.chosen, isMobile || !viewMounted),
      attention: myTasksRaw.attention,
      chip: myTasksRaw.chip,
    }),
    [myTasksRaw, isMobile, viewMounted],
  );
  const setMyTasks = useCallback(
    (update: MyTasksView | ((v: MyTasksView) => MyTasksView), pick = false) => {
      setMyTasksRaw((raw) => applyMyTasksUpdate(raw, isMobile || !viewMounted, update, pick));
    },
    [isMobile, viewMounted],
  );
  const [myTasksVersion, setMyTasksVersion] = useState(0);
  const appRef = useRef(app);
  useEffect(() => {
    appRef.current = app;
  }, [app]);
  // `null` = nobody has chosen yet, which is a different state from "board":
  // the right default depends on the viewport, and a board of fixed-width
  // columns is the wrong first screen on a 390px one. An explicit pick wins on
  // both, and survives a resize.
  const [chosenMode, setChosenMode] = useState<ViewMode | null>(null);
  /**
   * WS-39 SP-3a — the canvases this node offers. The Backlog shows only on a
   * Sprints node, and only while `PROJECTS_SPRINTS_ORGS` holds the org: the
   * cycle list answers 404 while it does not (`lib/backlogCanvas.probeSprints`).
   * `canvasesFor` is the one answer, and the tab row, the toolbar, the phone
   * sheet and the palette all read `offeredModes`.
   *
   * The flag holds a whole org, so the first answer holds for each node. The
   * page asks with the selected node, of any style, until one read answers.
   * The picker "How this team works" reads the same answer
   * (`stylePickerOffered`), so an org off the flag sees no picker.
   */
  const [sprintsFlag, setSprintsFlag] = useState<boolean | null>(null);
  const probeNode = selected && sprintsFlag === null ? selected.id : null;
  const sprintsProbe = useCachedResource(
    probeNode ? projectsKey(`nodes/${probeNode}/cycles`) : null,
    () => probeSprints(() => projectsApi.cycles(probeNode as string)),
  );
  const probed = probeNode && sprintsProbe.data ? sprintsProbe.data.on : null;
  useEffect(() => {
    if (probed !== null) setSprintsFlag(probed);
  }, [probed]);
  const sprintsOn = sprintsFlag ?? probed;
  const pickerOn = stylePickerOffered(sprintsOn);
  /**
   * WS-39 EM-3 and EM-4 — `PROJECTS_PLAN_VIEW_ORGS`. No flag list reaches
   * the browser, so `milestoneProbe` asks one plan read once: a 404 is off.
   * It asks at once, so My tasks and the settings read the right word before
   * a member opens a project. While off, no Plan tab, New menu or new word.
   */
  const planOn = useMilestoneProbe(true);
  /** The task composer that the New menu's "Task" opens. */
  /** The task box of the New menu. It holds the view that opened it, so a
   *  change of project or canvas closes it. `"new"` takes the next view. */
  const [composeAt, setComposeAt] = useState<string | null>(null);
  const composerRef = useRef<HTMLInputElement | null>(null);
  /** WS-39 EM-3 — a new number makes the open card read again. */
  const [planNonce, setPlanNonce] = useState(0);
  // WS-39 SP-8b — a tick on the Plan tab or a move on the Board reaches the
  // open card. Off with the plan flag.
  useTaskWrites(planOn, () => setPlanNonce((n) => n + 1));
  /** WS-39 EM-3 — the New milestone dialog, and "Put in a milestone". */
  const [newMilestone, setNewMilestone] = useState<{
    projectId: string;
    initial: ExistingTask[];
    /** "New milestone from these" keeps the row that the focus goes back to. */
    from?: ReturnTo | null;
  } | null>(null);
  const [puttingTasks, setPuttingTasks] = useState<PutTask[] | null>(null);
  /** The row or card that the focus goes back to after that dialog. */
  const putFrom = useRef<ReturnTo | null>(null);
  const openPutting = useCallback((found: PutTask[], from?: ReturnTo) => {
    putFrom.current = from ?? (found.length === 1
      ? returnPlace(found[0].id, document as unknown as Parameters<typeof returnPlace>[1])
      : null);
    setPuttingTasks(found);
  }, []);
  const offeredModes: ViewMode[] = useMemo(
    () =>
      canvasesFor(VIEW_MODES, backlogOffered(workStyleOf(selected), sprintsOn), planOn).map(
        (entry) => entry.id as ViewMode,
      ),
    [selected, sprintsOn, planOn],
  );
  const offeredKey = offeredModes.join("|");
  // SW-112 — the Agents canvas. The map read of the selected project says if it
  // is on offer: a 404, 401 or 403 is dark, and dark means absent. It re-reads
  // each 30 s only while the canvas is on screen.
  const [mapQuiet, setMapQuiet] = useState(false);
  const [mapRetry, setMapRetry] = useState(0);
  // AMR-1: the lenses count idle sessions with their task, so they read the quiet runs.
  const agentLenses = useAgentLensesOn();
  const agentMapRead = useAgentMap(
    Boolean(selected) && !isMyTasksApp(app),
    chosenMode === "agents",
    agentLenses || mapQuiet,
    selected?.id,
    mapRetry,
    // AMR-23: with the lenses on, one read of the whole map for Active and All.
    mapDetail(agentLenses),
  );
  // The last read that settled, for this organization. A load after a ready
  // read keeps the tab and the canvas, so a switch of project does not flash them.
  const settledRead = useRef<SettledRead>(null);
  const agentsOn = agentsOffered(agentMapRead.kind, settledRead.current);
  if (agentMapRead.kind !== "loading") settledRead.current = agentMapRead.kind;
  // A pick that this node does not offer (the Backlog of a Sprints project,
  // then a Flow project) falls back to the default canvas. Then a chosen
  // `agents` that is dark (or still unread) resolves to the default canvas
  // too. It never draws a blank pane.
  const defaultMode: ViewMode = isMobile ? "list" : "board";
  const mode: ViewMode = resolveMode(
    canvasOnScreen(chosenMode, offeredModes, defaultMode),
    agentMapRead.kind,
    defaultMode,
    settledRead.current,
  );
  const hiddenModes: readonly ViewMode[] = useMemo(() => (agentsOn ? [] : DARK_GATED_MODES), [agentsOn]);
  const modeOptions = useMemo(
    () =>
      MODE_OPTIONS.filter(
        (option) => offeredKey.split("|").includes(option.id) && !hiddenModes.includes(option.id),
      ),
    [offeredKey, hiddenModes],
  );
  /** WS-39 SP-3a — the node whose "How this team works" dialog is open. */
  const [workStyleFor, setWorkStyleFor] = useState<ProjectRow | null>(null);
  /**
   * The Overview canvas (owner ask 2026-08-31): the SAME dashboard a space
   * shows, offered beside a project's task views. It reads `summary`, which
   * is already fetched for every selected node, so choosing it costs no
   * extra request. The filter bar, composer, bulk bar and triage rail all
   * hide — none of them acts on a roll-up.
   */
  const overview = mode === "overview";
  // The Agents canvas shows no task chrome, as the Overview shows none.
  const agentsCanvas = mode === "agents";
  /**
   * WS-39 SP-3a — the Backlog canvas reads its own query, so the filter bar,
   * the agent strip, the bulk bar and the triage rail hide, as on the
   * Overview: none of them acts on it.
   */
  const backlogCanvas = mode === "backlog";
  const planCanvas = mode === "plan";
  const ownChrome = overview || backlogCanvas || planCanvas;
  /**
   * ⚠️ `loading` means NOTHING TO SHOW — it is not "a request is running".
   *
   * That distinction is the whole fix. The old flag went true on every mount,
   * so a revisit blanked a page that already had its answer. `tree.refreshing`
   * is the other half: a read in flight OVER content, which must never blank
   * anything.
   */
  const loading = tree.loading;
  const [error, setError] = useState<string | null>(null);
  /**
   * The one error line, from either source.
   *
   * DERIVED, not copied into state by an effect — a copy is a second place the
   * truth lives, and it goes stale the moment one of the two clears. The
   * page's own failures still win: `error` is what the actions set, and it is
   * the more specific message when both are present.
   *
   * ⚠️ `tree.error` never replaces the rows. A failed revalidation over a good
   * tree leaves the tree on screen and puts the message beside it — see
   * `useCachedResource`'s `applyError`.
   */
  const shownError = error ?? tree.error;

  // Creating a node: `undefined` = not creating; otherwise the parent row
  // (`null` = a new space at the root) plus WHAT to create there — the
  // grammar's two questions, held together so they cannot disagree
  // (migration 193: folders exist, and a + may offer either kind).
  const [creating, setCreating] = useState<
    | {
        parent: ProjectRow | null;
        kind: NodeKind;
        label: string;
        /** The level the new node will occupy — it picks the row's glyph. */
        level: NodeLevel;
        /** A name that the chat filled in (OB-5). */
        name?: string;
        /** The chat or a filled link opened the row (OB-5). */
        suggested?: boolean;
        /** The name of the last create that was sent. The row starts with it again. */
        refused?: string;
        /** Which press opened the row. A new press of the member starts an empty row. */
        opened?: number;
      }
    | undefined
  >(undefined);
  const draftsOpened = useRef(0);
  /** True while the create of a node runs (`submitProject`). */
  const nodeSaving = useRef(false);
  const [nodeBusy, setNodeBusy] = useState(false);
  /** Open or close the draft row. While a create runs, its row stays, so no typed name is lost. */
  const changeDraft = (next: typeof creating) => {
    if (!nodeSaving.current) setCreating(next && { ...next, opened: ++draftsOpened.current });
  };
  const [newTask, setNewTask] = useState("");
  const [treeKey, setTreeKey] = useState(0);
  // The subtree roll-up for the current selection, and the space whose
  // settings dialog is open (migration 194). Both null when not applicable.
  const [summary, setSummary] = useState<NodeSummary | null>(null);
  const [settingsFor, setSettingsFor] = useState<ProjectRow | null>(null);
  /** WS-27bk §9.12.4 — the node whose "Move to…" picker is open. */
  const [movingNode, setMovingNode] = useState<ProjectRow | null>(null);
  // WS-41 I-4 — the file import. A courtesy gate: the gateway refuses anybody
  // without `admin:access:manage` whatever this shows.
  const [importing, setImporting] = useState(false);
  // An earlier run the settings pane asked the wizard to open (WS-42).
  const [importRunId, setImportRunId] = useState<string | null>(null);
  // WS-42 (D81) — where Projects settings opens. The sidebar row and a
  // `?app=settings` link clear it, so they start at the selected space.
  // Each open with a place bumps `run`, so the same place opens again
  // (`lib/settingsSeed.ts`, the PST-1 fix round).
  const [settingsSeed, setSettingsSeed] = useState<SettingsSeed<SettingsSection>>({});
  // Bumped when the wizard closes, so the pane's list of imports reads again.
  const [importsVersion, setImportsVersion] = useState(0);
  const openSettings = useCallback((section: SettingsSection | null, spaceId?: string | null) => {
    setSettingsSeed((prev) => nextSettingsSeed(prev, section, spaceId ?? null));
    setApp("settings");
  }, []);
  /** The sidebar's app rows: a plain open of Settings starts afresh. */
  const chooseApp = useCallback((id: ProjectAppId | null) => {
    if (id === "settings") setSettingsSeed(plainSettingsSeed);
    setApp(id);
  }, []);
  // AH-6: on the dashboard, a press in the nav opens its place on `/projects`
  // through the deep links that a chat card uses (`?app=`, `?project=`).
  const homeHref = homeView.href;
  const navApp = (id: ProjectAppId) => {
    if (showHome) router.push(`/projects?app=${encodeURIComponent(id)}`);
    else chooseApp(id);
  };
  const navSelect = (project: ProjectRow) => {
    if (showHome) {
      router.push(newSpaceHref(project.id));
      return;
    }
    setApp(null);
    setSelected(project);
  };
  const homeEntry =
    homeView.navEntry && homeHref
      ? {
          selected: showHome,
          onOpen: () => {
            if (!showHome) router.push(homeHref);
          },
        }
      : null;
  // WS-64 OP-11 — the My work counts come from the server summary of mine
  // (`myWorkNavCounts`), not from the task store, so they show at once and
  // need no whole-list hydrate. My tasks reads the same cache key.
  const mySummary = useMySummary(MY_WORK_LIVE);
  // OP-11 fix round, item 11: the count on the Needs attention lens of My
  // tasks. The space reads the same cache key for the lens itself.
  const myAttention = useMyAttention(MY_WORK_LIVE && isMyTasksApp(app));
  // WS-55 EA-18b — the Questions entry and its badge (the "mine" count).
  const questions = useQuestionsBadge();
  const navCounts = useMemo(
    () => ({
      ...(MY_WORK_LIVE ? myWorkNavCounts(mySummary.data) : {}),
      ...(questions.count ? { questions: questions.count } : {}),
    }),
    [mySummary.data, questions.count],
  );
  const { access, loading: accessLoading } = useAccess();
  const mayImport = IMPORT_LIVE && canImport(access, accessLoading);
  const [moving, setMoving] = useState(false);
  //: H-8 — the row whose delete confirmation is open, and whether the call is
  //: in flight. Shaped exactly like the move pair above, because the two are
  //: the same interaction: a row menu raises a dialog, the page owns the write.
  const [deletingNode, setDeletingNode] = useState<
    { project: ProjectRow; level: NodeLevel } | null
  >(null);
  const [deleting, setDeleting] = useState(false);
  //: The server's refusal, held HERE rather than in the page's `error` strip.
  //: That strip renders inside the work area, under this modal's backdrop, so
  //: a 403 re-armed the button and said nothing.
  const [deleteError, setDeleteError] = useState<string | null>(null);
  //: Bumped on every open. The `key` above needs it: closing and reopening the
  //: SAME row leaves the id unchanged, so the id alone would not remount and
  //: the stale-armed frame would survive exactly where it is easiest to hit.
  const [deleteOpenedAt, setDeleteOpenedAt] = useState(0);
  //: WS-64 OP-10 — the folder whose "Convert to project" dialog is open, the
  //: call in flight, and the server's refusal, shown in the dialog.
  const [convertingNode, setConvertingNode] = useState<ProjectRow | null>(null);
  const [converting, setConverting] = useState(false);
  const [convertError, setConvertError] = useState<string | null>(null);
  //: WS-39 TPL-1b — project templates. `templates` is null while the flag
  //: `PROJECTS_TEMPLATES_ORGS` does not hold the org (the list answers 404),
  //: and then the menu item and the picker do not exist. The two dialogs
  //: hold their own refusal, shown in place.
  const [templates, setTemplates] = useState<TemplateRow[] | null>(null);
  const [templatesOn, setTemplatesOn] = useState(false);
  const [templatesFailed, setTemplatesFailed] = useState(false);
  const [savingTemplateOf, setSavingTemplateOf] = useState<ProjectRow | null>(null);
  const [saveTemplateBusy, setSaveTemplateBusy] = useState(false);
  const [saveTemplateError, setSaveTemplateError] = useState<string | null>(null);
  const [pickingUnder, setPickingUnder] = useState<{ parent: ProjectRow; noun: string } | null>(null);
  const [pickBusy, setPickBusy] = useState(false);
  const [pickError, setPickError] = useState<string | null>(null);
  //: WS-27bl — the tasks whose move card is open. One state for both entry
  //: points: a single row from its menu, and the whole bulk selection.
  const [movingTasks, setMovingTasks] = useState<readonly string[] | null>(null);
  const [movingTasksBusy, setMovingTasksBusy] = useState(false);
  const [moveTasksError, setMoveTasksError] = useState<string | null>(null);
  //: The tasks whose MERGE card is open. One state for both entry points,
  //: exactly as `movingTasks` above: a single row from its right-click menu,
  //: and the whole bulk selection.
  const [mergingTasks, setMergingTasks] = useState<readonly string[] | null>(null);
  const [mergeBusy, setMergeBusy] = useState(false);
  const [mergeError, setMergeError] = useState<string | null>(null);
  // §9.12.7's three reads. Held SEPARATELY rather than in one object: each
  // one can fail or arrive on its own, and a single slot would make the whole
  // dashboard wait for the slowest of them.
  const [stuck, setStuck] = useState<StuckReport | null>(null);
  const [load, setLoad] = useState<LoadReport | null>(null);
  const [outlook, setOutlook] = useState<OutlookReport | null>(null);
  const [throughput, setThroughput] = useState<ThroughputReport | null>(null);
  const [finished, setFinished] = useState<FinishedReport | null>(null);
  const toast = useToast();

  // TPL-1b — one read tells whether the flag holds the org. A failure other
  // than 404 leaves the feature hidden: a menu item must not appear on a guess.
  const loadTemplates = useCallback(async () => {
    try {
      const rows = await templatesApi.list();
      setTemplatesFailed(false);
      setTemplatesOn(rows !== null);
      setTemplates(rows);
    } catch {
      setTemplatesFailed(true);
      setTemplatesOn(false);
      setTemplates(null);
    }
  }, []);
  useEffect(() => {
    void loadTemplates();
  }, [loadTemplates]);

  // WS-27k — filters go to the server, grouping is applied here. `activeView`
  // is only a highlight: applying a view copies its config into these two, so
  // editing a filter afterwards leaves the chip lit but the board honest, and
  // the chip clears the moment the state stops matching what was saved.
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [groupBy, setGroupBy] = useState<GroupBy>("status");
  // WS-27y — the board's second axis plus its lane state; saved with a view.
  const [lanes, setLanes] = useState<BoardLanes>(NO_LANES);
  // WS-27x — the view's shown fields (table columns AND the chip gate), saved
  // with a view; and the table's header sort, which travels to the server as
  // the existing `sort`/`direction` parameters (`TASK_SORTS` keys).
  const [shownFields, setShownFields] = useState<string[]>([...DEFAULT_SHOWN]);
  const [tableSort, setTableSort] = useState<TableSort | null>(null);
  const [views, setViews] = useState<ViewRow[]>([]);
  const [activeViewId, setActiveViewId] = useState<string | null>(null);
  // D-PM-38 — the Subtasks mode, ONLY for the moment no view is loaded to
  // hold it. Normally the mode is read from a view (`storedSubtasks`), so the
  // member's overlay is the one place it lives. See `subtasksView` below.
  const [localSubtasks, setLocalSubtasks] = useState<SubtaskMode | null>(null);
  const [me, setMe] = useState("");
  /**
   * WS-55 EA-12c — "Waiting on me". Page state, not a view key: it filters
   * the loaded rows in the browser. `agentRunsOn` is one probe of the
   * agent-run routes, which answer 404 while their flag is off. The bar
   * then offers no button.
   */
  const [waitingOnMe, setWaitingOnMe] = useState(false);
  // SP-2a — the Epic filter. Page state like "Waiting on me": it narrows the
  // loaded rows in the browser (`lib/epicFilter`).
  const [epicId, setEpicId] = useState("");
  const [agentRunsOn, setAgentRunsOn] = useState(false);
  /**
   * WS-AP AP-9a — "Wait on someone". `waitOn` is one probe of the task read:
   * its key `asks` is there only while `DECISIONS_ORGS` and `WAITING_ORGS`
   * both hold the org. `waitFor` asks the open task card to open the form.
   * The key `W` and the card menu raise it.
   */
  const [waitOn, setWaitOn] = useState(false);
  const [waitProbed, setWaitProbed] = useState(false);
  const [waitFor, setWaitFor] = useState<WaitRequest | null>(null);
  /** AP-9c (F4): the number of each request only grows. */
  const waitSeq = useRef(0);
  const takeWait = useCallback((n: number) => setWaitFor((cur) => takenWait(cur, n)), []);
  /**
   * WS-55 EA-13e (EA3-43, EA3-49) — "Agent work" and the count button of the
   * strip. Page state like "Waiting on me": both filter the loaded rows in
   * the browser. `agentSummary` is the strip's five counts, read from the
   * gateway for the project on screen. `askingTasks` holds the tasks of the
   * open "Ask an agent" dialog, or null while it is closed.
   */
  const [agentWork, setAgentWork] = useState(false);
  // SF-7a (task 4380): the Issues filter, held as the project it is on for.
  // Page state, never a saved view.
  const [issuesFor, setIssuesFor] = useState<string | null>(null);
  const [agentFocus, setAgentFocus] = useState<AnyAgentFocus | null>(null);
  const [agentSummary, setAgentSummary] = useState<{
    projectId: string;
    counts: AgentSummary;
  } | null>(null);
  const [askingTasks, setAskingTasks] = useState<string[] | null>(null);
  /**
   * WS-55 SW-11a — the "Needs attention" lens (`external_agent_access.md`
   * §12.7). Page state like "Waiting on me", never a view mode: while it is
   * on, the list takes the place of the canvas, and a pick in the view switch
   * turns it off. `attentionFor` is the project the lens is on for, so a new
   * project opens on its board with no effect to reset it. `attention` holds
   * the last answer, and the one toggle reads its total (HDR-1).
   */
  const [attentionFor, setAttentionFor] = useState<string | null>(null);
  /**
   * WS-AGA AGA-8 — the "Agents at work" lens. Page state like the lens above.
   * `agentsRead` is one read of the overview. A dark read (404) draws neither
   * the toggle nor the section.
   */
  const [agentsOpen, setAgentsOpen] = useState(false);
  const agentsRead = useAgentsAtWork();
  const [attention, setAttention] = useState<{
    projectId: string;
    page: AttentionPage;
  } | null>(null);
  const [attentionError, setAttentionError] = useState<{
    projectId: string;
    text: string;
  } | null>(null);
  const [attentionVersion, setAttentionVersion] = useState(0);
  useEffect(() => {
    let live = true;
    void agentRunsApi.enabled().then((on) => {
      if (live) setAgentRunsOn(on);
    });
    return () => {
      live = false;
    };
  }, []);

  // WS-AP AP-9a — one read of the first task tells whether the person ask is
  // on. The routes answer 404 while a flag is off, and then nothing draws.
  useEffect(() => {
    // A request belongs to the task it named. Another task, or none, drops it.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setWaitFor((cur) => (cur && cur.taskId !== (openTask?.id ?? null) ? null : cur));
  }, [openTask?.id]);

  // FORGE-W8 (task 6065). To open a task is to see the result of its ended
  // run, so the card stops saying Ready. ONE mark goes out for each end
  // (`markReadyOnOpen`). A row with no `agent_ready` key sends nothing, so
  // with the flag off no request goes out. A hover or a render sends nothing.
  // A task that a link opens comes from the single read, which has no key.
  // Then the loaded row of the same task gives it.
  const openReadyRow = !openTask
    ? null
    : openTask.agent_ready
      ? openTask
      : (tasks.find((t) => t.id === openTask.id) ?? null);
  const openReady = openReadyRow?.agent_ready ?? null;
  useEffect(() => {
    if (!openReadyRow || !openReady) return;
    void markReadyOnOpen(openReadyRow, agentRunsApi.markSeen, (taskId, facts) => {
      setTasks((current) => clearReady(current, taskId, facts));
    });
    // The end, not the object, decides a new mark.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openReadyRow?.id, openReady?.run_id, openReady?.ended_at]);
  const probeTaskId = tasks[0]?.id ?? null;
  useEffect(() => {
    if (waitProbed || !probeTaskId) return;
    let live = true;
    void decisionsApi
      .forTask(probeTaskId)
      .then((read) => {
        if (!live) return;
        setWaitOn(read?.asks != null);
        setWaitProbed(true);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [probeTaskId, waitProbed]);

  // WS-27l — the selected node's custom field definitions. Root-scoped, so the
  // whole subtree shares one set; held here rather than in the panel because
  // the panel opens and closes far more often than these change.
  const [fields, setFields] = useState<FieldRow[]>([]);
  // ⚠️ These four hold the NODE the dialog is for, not a boolean (owner
  // directive 2026-09-06). They used to be flags, and the dialog read
  // `selected` — which was right while the header's overflow menu was the only
  // door, because that menu IS the selected project's. A tree row's menu is
  // not: right-clicking a space you have not selected must manage THAT space,
  // and a flag plus `selected` would quietly have managed the other one.
  const [managingFields, setManagingFields] = useState<ProjectRow | null>(null);

  // WS-27m — the selected node's tag registry. Root-scoped like the fields, and
  // held here for the same reason: the filter bar, the panel's picker and the
  // manager all read it, and three fetches of one list would disagree.
  const [tags, setTags] = useState<TagRow[]>([]);
  //: WS-27bh — the selected root's EFFECTIVE task types, so a card can draw
  //: what a task IS rather than the uuid it carries.
  const [taskTypes, setTaskTypes] = useState<TaskTypeRow[]>([]);
  // WS-39 EM-7: the milestones of this project. `axis` is what a canvas draws:
  // with the flag off a stored `milestone` draws as the default.
  const milestoneRead = useMilestoneRead(planOn, selected?.id ?? null, taskTypes);
  const axis = drawnAxis(groupBy, planOn);
  const shownLanes: BoardLanes =
    planOn || lanes.subGroupBy !== "milestone" ? lanes : { ...lanes, subGroupBy: "none" };
  const [managingTags, setManagingTags] = useState<ProjectRow | null>(null);

  // The status editor (owner directive 2026-09-03). `statuses` above is already
  // held here for the board's lanes, so the dialog writes through the same
  // state and a rename relabels every lane without a refetch.
  //
  // Reachable from any node, unlike the lifecycle policy below: the gateway
  // resolves the root itself (`admin._root_for`), so a subproject opens its
  // space's set rather than being refused. That is the point — one set per
  // space is what keeps two spaces comparable through the category.
  const [managingStatuses, setManagingStatuses] = useState<ProjectRow | null>(null);

  // WS-27z — the lifecycle-policy dialog. Root projects only: the policy is a
  // root setting the whole subtree inherits, and the gateway 422s a child.
  const [managingLifecycle, setManagingLifecycle] = useState<ProjectRow | null>(
    null
  );
  // The header's one overflow menu (owner ask 2026-08-31, Plane's header
  // discipline): management dialogs open from HERE, not from a row of
  // always-visible buttons beside the view switcher.
  const [manageOpen, setManageOpen] = useState(false);
  /**
   * WS-27bk §9.12.2(b) — whether the caller watches the SELECTED project.
   *
   * `null` means "not asked yet", and the menu item renders a neutral label
   * for it rather than guessing "Watch". Guessing is how a toggle ends up
   * telling somebody they are not subscribed when they are.
   */
  const [projectWatch, setProjectWatch] = useState<ProjectWatchState | null>(
    null,
  );

  /**
   * Ask once per selected project, and drop the answer the moment the
   * selection changes.
   *
   * ⚠️ The `cancelled` flag is not ceremony. Clicking through a tree faster
   * than the network answers would otherwise let an earlier project's reply
   * land last and paint the wrong state onto the current one.
   */
  useEffect(() => {
    const id = selected?.id;
    if (!id) {
      setProjectWatch(null);
      return;
    }
    let cancelled = false;
    setProjectWatch(null);
    projectWatchersApi
      .get(id)
      .then((state) => {
        if (!cancelled) setProjectWatch(state);
      })
      .catch(() => {
        // A failed read leaves the item in its neutral "not asked" state. It
        // must not read as "not watching", which is a claim we cannot make.
        if (!cancelled) setProjectWatch(null);
      });
    return () => {
      cancelled = true;
    };
  }, [selected?.id]);

  /** Toggle the caller's subscription to the selected project. */
  const toggleProjectWatch = useCallback(async () => {
    const id = selected?.id;
    if (!id || !projectWatch) return;
    const next = !projectWatch.watching;
    // Optimistic: both writes are idempotent, so a lost race costs nothing.
    setProjectWatch({ ...projectWatch, watching: next });
    try {
      if (next) await projectWatchersApi.watch(id);
      else await projectWatchersApi.unwatch(id);
      setProjectWatch(await projectWatchersApi.get(id));
    } catch {
      setProjectWatch(await projectWatchersApi.get(id).catch(() => null));
    }
  }, [selected?.id, projectWatch]);
  const manageRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!manageOpen) return;
    // NotificationBell's exact dismissal wiring — the one popover walker.
    const away = (event: MouseEvent) => {
      const target = event.target;
      if (!(target instanceof Element)) return;
      if (shouldDismiss(target, domClickWalk(manageRef.current))) {
        setManageOpen(false);
      }
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [manageOpen]);

  // WS-27n — multi-select. `anchor` is the last card clicked without shift,
  // which is what a shift-click measures its range from.
  // WS-27q — the calendar is a WINDOW, not the paged task list, so it holds
  // its own rows. Sharing `tasks` would mean either paginating the calendar
  // (a month with silently missing days) or unpaginating the board.
  // WS-27r — the search palette. Held at the page rather than in a view,
  // because the whole point is that it works from wherever you already are.
  const [searching, setSearching] = useState(false);
  // The delete waiting for the shared ConfirmDialog: one task, or the bulk
  // bar's selection. Null while no dialog is up.
  const [confirmingDelete, setConfirmingDelete] = useState<
    { kind: "one"; taskId: string } | { kind: "bulk"; ids: string[] } | null
  >(null);
  // D-PM-38 decision 4 (S5) — an archive of tasks that have subtasks, waiting
  // for the dialog with the pre-ticked "Include N subtasks" box. One task
  // (the card menu) or the bulk bar's selection. Null while no dialog is up.
  const [archiving, setArchiving] = useState<{
    ids: string[];
    title?: string;
    subtasks: number;
    bulk: boolean;
  } | null>(null);
  const [archiveSubtasks, setArchiveSubtasks] = useState<boolean>(
    CASCADE_DEFAULTS.archive,
  );
  // WS-27ab — the `?` sheet, printed from the same command registry the
  // palette and the key sequences read.
  const [showingShortcuts, setShowingShortcuts] = useState(false);

  // WS-27ac — the calendar's own anchor and layout. The TIMELINE reads the same
  // window and is always the month's, so the layout only reaches the calendar.
  const [monthAnchor, setMonthAnchor] = useState<Date>(() => new Date());
  const [calLayout, setCalLayout] = useState<CalendarLayout>("month");
  /**
   * The timeline's zoom, and the span of dates it loads (WS-27t S3).
   *
   * Held here rather than inside the view because the zoom decides the FETCH,
   * not just the layout — same shape as `calLayout` above. The timeline used to
   * borrow the calendar's one-month window, so dragging a task past the end of
   * the month made it disappear on the reload that followed.
   */
  /**
   * WS-27af — who the assignee filter offers.
   *
   * **Accumulated, never recomputed from what is on screen.** The obvious
   * version reads the assignees off the loaded tasks — but those tasks are
   * already filtered, so choosing "Priya" reloads to Priya's tasks only, and
   * the dropdown collapses to Priya. The filter becomes one you cannot leave
   * except by clearing it, which is the kind of trap that reads as a bug in
   * the data.
   *
   * So the set only ever GROWS while you are in a project, and is emptied when
   * you leave it. The cost is that somebody whose last task closed stays in the
   * list until you switch projects, which is the harmless direction to be
   * wrong in.
   */
  const [people, setPeople] = useState<string[]>([]);
  /**
   * Addresses seen somewhere OTHER than an assignee list — today, the authors
   * of comments and timeline entries in the open task panel.
   *
   * ⚠️ **Deliberately NOT merged into `people`, and that is the whole reason
   * it is a second list.** `people` is the assignee filter's options. A
   * colleague who commented once and holds no task would become a filterable
   * assignee whose every result is empty — a filter that promises rows it
   * cannot produce. These people need a NAME, which is a different job from
   * being a filter option.
   */
  const [seenPeople, setSeenPeople] = useState<string[]>([]);
  /**
   * ⚠️ `useCallback` with no dependencies, and the panel's load effect is
   * why. That effect lists this in its dependency array, so an arrow rebuilt
   * on every render of this page would re-read the timeline on every render.
   * `setSeenPeople` is stable and `mergeAssignees` is a module function, so
   * an empty dependency list is correct rather than a silencing.
   */
  const notePeopleSeen = useCallback((who: string[]) => {
    setSeenPeople((current) => mergeAssignees(current, who));
  }, []);
  /**
   * Undo history, scoped to the open project.
   *
   * Switching project clears it, which is the point of the scope: an entry
   * holds the values needed to revert a row in a project you have navigated
   * away from, and pressing Ctrl+Z there must not reach back into it.
   */
  const undoApi = useUndoScope(projectsUndoScope(app, selected?.id));
  // UNDO-1 — one helper for every plain task edit on this page.
  const taskUndo = useTaskUndo();
  // D-PM-38 decision 2 (S5) — the one complete prompt for the board's doors.
  const subtaskComplete = useSubtaskComplete();
  const [zoom, setZoom] = useState<TimelineZoom>("month");
  const [timeWindow, setTimeWindow] = useState<TimelineWindow>(() =>
    windowFor("month", dayKey(new Date()))
  );
  const [month, setMonth] = useState(NO_MONTH);

  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const [anchor, setAnchor] = useState<string | null>(null);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkNotice, setBulkNotice] = useState<string | null>(null);

  // WS-27ag — the phone's bottom bar (the registry, `lib/shell/phoneBar.ts`)
  // talks to this page over the same `cc-mobile-nav` channel Tasks, Notes and
  // the App Workshop use. Tapping the tab that is already showing closes its
  // sheet. The Projects tab is a place: it shows selected while its sheet
  // is open (MOB-12).
  usePhoneBar({ active: sheet === "tree" ? "projects-tree" : null });
  // A second tap on Search closes it. The bar tap closes the overlay before
  // the tab's event arrives, so read whether Search was open AT the tap, from
  // the committed state, and let the event close and not reopen (MOB-9 fix).
  const searchingRef = useRef(false);
  useEffect(() => {
    searchingRef.current = searching;
  });
  const searchTapClosed = useRef(false);
  useBarTap((tab) => {
    searchTapClosed.current = tab === "projects-search" && searchingRef.current;
  });
  useEffect(() => {
    const handler = (event: Event) => {
      const tab = (event as CustomEvent<string>).detail;
      // MOB-10: each tab closes the page's other overlays first, so two never
      // stack. The shell has closed its own drawer and the assistant's sheet.
      if (tab === "projects-tree" || tab === "projects-views") {
        setSearching(false);
        useTaskStore.getState().closeQuickCapture();
        // AH-6: on the dashboard "Views" opens the Projects sheet.
        const which = phoneSheetFor(tab, showHomeRef.current);
        setSheet((s) => (s === which ? null : which));
      } else if (tab === "projects-capture") {
        // WS-64 OP-4 — Capture must work with no My work view open. The quick
        // capture lives in the task store and `MyWorkHost` mounts it, so open
        // My task inbox, then set the store's flag. The flag survives until
        // the host mounts. OP-11: My tasks mounts no capture host, so it
        // opens the inbox too. The smallest change: no second capture host.
        setSheet(null);
        setSearching(false);
        setApp("my-inbox");
        useTaskStore.getState().openQuickCapture("single");
      }
      else if (tab === "projects-search") {
        // ⌘K has no phone equivalent, so the palette needs a control. It is a
        // full-screen overlay of its own — the drawer would be a second one.
        if (searchTapClosed.current) {
          searchTapClosed.current = false;
          setSearching(false);
          return;
        }
        setSheet(null);
        useTaskStore.getState().closeQuickCapture();
        setSearching(true);
      }
    };
    window.addEventListener("cc-mobile-nav", handler);
    return () => window.removeEventListener("cc-mobile-nav", handler);
  }, []);

  useEffect(() => {
    // Only for the "Mine" toggle. `fetchAccess` never throws, and an empty
    // address disables the button rather than filtering on nobody.
    const controller = new AbortController();
    void fetchAccess(controller.signal).then((access) => setMe(access.email));
    return () => controller.abort();
  }, []);

  // The tree, plus every root's grants — the grants are what the Center filter
  // reads, and fetching them per root keeps `filterByCenter` a pure function
  // over data the page already holds.
  /**
   * ⚠️ GRANTS NO LONGER BLOCK THE FIRST PAINT.
   *
   * This used to be the tail of the tree read: `await` the tree, then `await`
   * one `grants` call PER ROOT, and only then drop the loading flag. Two
   * serial waves against a database ~124 ms away, with the whole page held
   * behind both — to decorate rows with permission chips.
   *
   * The tree is what the page IS. Grants are an annotation on it. So the tree
   * paints as soon as it lands and the chips fill in when they arrive, which
   * is roughly half the wait for the thing the reader actually came for.
   *
   * Each call still swallows its own failure: one unreadable root's grants
   * must not cost the other roots theirs.
   */
  /**
   * ⚠️ Keyed on the root IDS, not on `roots`.
   *
   * Every revalidation of the tree hands back a NEW object — same projects,
   * new identity — and an effect that depended on the array would re-fan-out
   * one request per root each time, including on every window focus. What
   * this fan-out actually depends on is WHICH roots exist, and that is a
   * string.
   */
  const rootIds = useMemo(() => roots.map((root) => root.id).join(","), [roots]);
  useEffect(() => {
    // No roots, nothing to ask for. The empty case is DERIVED below rather
    // than written into state here — an effect that only sets state is a
    // render the component could have done itself.
    if (rootIds === "") return;
    let live = true;
    (async () => {
      const all = await Promise.all(
        rootIds.split(",").map((id) =>
          projectsApi
            .grants(id)
            .then((res) => res.rows)
            .catch(() => [] as GrantRow[])
        )
      );
      if (live) setGrants(all.flat());
    })();
    return () => {
      live = false;
    };
  }, [rootIds]);

  /**
   * `treeKey` is the page's explicit "read it again" signal.
   *
   * Kept, although a write now invalidates the cache on its own (see
   * `projectsApi`'s `call`): the seven call sites all follow a mutation, and
   * an explicit refresh that costs one deduped read is cheaper than auditing
   * every one of them.
   *
   * `tree.refresh` is safe as a dependency although `tree` itself is a new
   * object every render — it is a `useCallback` over `[key, ttl]`, and this
   * page's key is a constant string.
   */
  const refreshTree = tree.refresh;
  useEffect(() => {
    // 0 is the initial render, which the hook has already read for.
    if (treeKey === 0) return;
    refreshTree();
  }, [treeKey, refreshTree]);

  /**
   * WS-27bg — the project run-state and archive actions.
   *
   * Every one of them re-reads the tree (`treeKey`) rather than patching
   * `roots` in place. Optimism would be wrong here for a reason specific to
   * this feature: archiving stamps a whole SUBTREE server-side, and a state
   * change alters what every DESCENDANT effectively is — so the set of rows a
   * write touches is not knowable from the row that was clicked.
   *
   * The archive toast reports `open_tasks`. That count is the warning D-PM-26
   * asks for and the reason the endpoint returns it: filing a project with
   * unfinished work in it is allowed, and the user should know they did it.
   */
  /**
   * Open one of the four space-scoped screens from a tree row.
   *
   * ⚠️ **It SELECTS the row as well as opening the dialog, and that is
   * deliberate.** Statuses, tags and custom fields are root-scoped, and the
   * page holds ONE copy of each for the node on screen — `setStatuses` feeds
   * the board's lanes, `setTags` the filter bar and the task panel, `setFields`
   * the panel's custom values. Editing space A's vocabulary while the page
   * shows space B would write A's list into B's state, and the lanes behind
   * the open dialog would then be someone else's.
   *
   * The dialog still receives the NODE rather than reading `selected`, because
   * `setSelected` lands on the next render and the dialog has to name the
   * right space on this one.
   */
  // ⚠️ The name says "space" and three of its four callers still mean one —
  // but `onManageStatuses` no longer does. Since migration 196 a subproject may
  // own its lanes, so `projectMenu` offers Statuses on every level but a
  // folder, and this helper receives whichever node was clicked. It already
  // did the right thing (it selects and opens the node it is handed); only the
  // parameter name assumed otherwise.
  const manageSpace =
    (open: (node: ProjectRow) => void) => (node: ProjectRow) => {
      setApp(null);
      setSelected(node);
      open(node);
    };

  /**
   * The same, for a ROOT-scoped screen opened from any row.
   *
   * Tags and custom fields belong to the space (D-PM-16), so right-clicking
   * a subproject and choosing "Tags" must open the SPACE's registry — the
   * one whose chips that board is already showing. Resolving it here rather
   * than in `ProjectTree` keeps the tree saying "manage this row's
   * vocabularies" and leaves which registry that means to the layer holding
   * the whole tree.
   *
   * ⚠️ `setSelected(node)` keeps the ROW the member clicked, not the space
   * it resolved to. Selecting the space instead would navigate the board out
   * from under them as a side effect of opening a dialog.
   */
  const manageRoot =
    (open: (node: ProjectRow) => void) => (node: ProjectRow) => {
      setApp(null);
      setSelected(node);
      open(spaceOf(allRoots, node));
    };

  const projectMenuActions: ProjectMenuHandlers = useMemo(
    () => ({
      onSetState: (project, state) => {
        // Re-selecting the state you are already in writes nothing and raises
        // no toast: the menu keeps the current state visible (so the list does
        // not jump between openings), which means clicking it is a normal
        // gesture rather than a mistake worth reporting.
        const shown = project.status ?? "active";
        if (shown === state) return;
        const key = `project-state:${project.id}`;
        // Every list reads again, because the open tasks of a finished
        // project leave them and come back with a reopen (§9.8.5).
        const write = async (to: string) => {
          const res = await projectsApi.patchProject(project.id, { status: to });
          await runStateChanged();
          return res;
        };
        const nowIs = (to: string) =>
          `${project.name} is now ${PROJECT_STATES[to]?.label ?? to}`;
        const error = "Couldn't change the project state";
        void toast
          .promise(write(state), {
            key,
            loading: `Updating ${project.name}…`,
            success: (res) =>
              isFinished(state)
                ? finishedReceipt(project.name, state, res.finished?.open_tasks ?? 0)
                : nowIs(state),
            error,
          })
          .then((res) => {
            if (!isFinished(state)) return;
            // No `finished` in the answer: the project had this state before the
            // act, and the row of the tree was old. Somebody else finished it,
            // so there is nothing of this member to undo.
            if (!res.finished) return;
            // The state on the server before the act, and not the row of the tree.
            const previous = res.finished.previous_status ?? "active";
            const entry = registerUndoStep(
              {
                record: undoApi.record,
                notify: (title) => void toast.show({ variant: "error", title }),
                // `write` reads the lists again.
                after: () => {},
              },
              {
                label: `set ${project.name} to ${PROJECT_STATES[state]?.label ?? state}`,
                revert: () => write(previous).then(() => true),
                reapply: () => write(state).then(() => true),
              }
            );
            const open = res.finished.open_tasks;
            const undo = {
              label: FINISHED_WORDS.undo,
              onClick: () =>
                void undoApi
                  .undoEntry(entry)
                  .then(() => void toast.show({ key, title: nowIs(previous) }))
                  .catch((err: Error) =>
                    toast.show({ key, variant: "error", title: error, description: err.message })
                  ),
            };
            const seeThem = {
              label: FINISHED_WORDS.seeThem,
              onClick: () => {
                setApp(null);
                setSelected(project);
                setSheet(null); // On a phone the tree sheet covers the tasks.
                // The board or the list. A calendar hides a task with no date.
                setChosenMode((now) => (now === "list" || now === "table" ? now : null));
                setFilters({ ...EMPTY_FILTERS, statusCategory: NOT_FINISHED });
              },
            };
            // One message, not a dialog. It takes the place of the one above.
            toast.show({
              key,
              title: finishedReceipt(project.name, state, open),
              timeout: 10_000,
              ...(open > 0 ? { action: seeThem, secondAction: undo } : { action: undo }),
            });
          }, () => {
            // The toast above already says the failure.
          });
      },
      onArchive: (project) => {
        void toast.promise(
          projectsApi.archiveProject(project.id).then((res) => {
            setTreeKey((k) => k + 1);
            return res;
          }),
          {
            key: `project-archive:${project.id}`,
            loading: `Archiving ${project.name}…`,
            // `open_tasks` is the warning D-PM-26 asks for and the reason the
            // endpoint reports it: filing a project with unfinished work in it
            // is ALLOWED, and the person who just did it should know.
            success: (res) =>
              res.open_tasks > 0
                ? `Archived ${project.name} — ${res.open_tasks} task(s) still open`
                : `Archived ${project.name}`,
            error: "Couldn't archive the project",
          }
        );
      },
      onUnarchive: (project) => {
        void toast.promise(
          projectsApi.unarchiveProject(project.id).then((res) => {
            setTreeKey((k) => k + 1);
            return res;
          }),
          {
            key: `project-archive:${project.id}`,
            loading: `Restoring ${project.name}…`,
            success: () => `Restored ${project.name}`,
            error: restoreFailedTitle,
          }
          // The toast shows the refusal, so this only ends the rejection.
        ).catch(() => {});
      },
      onRename: (project, name) => {
        void toast.promise(
          projectsApi.patchProject(project.id, { name }).then((res) => {
            setTreeKey((k) => k + 1);
            // `selected` is a SNAPSHOT, and the resync effect below only checks
            // that its id is still present — it never refreshes the object. The
            // tree redraws from `roots` and looks right, while `selected.name`
            // keeps the old value in the quick-add placeholder and the two
            // `projectName={selected.name}` panels until you click away and
            // back. Unreachable before this ticket, because a project's name
            // could not change; reachable now, so it is fixed here.
            //
            // MERGED, not replaced: the PATCH response is a bare project row
            // with no `children`, and `selected` is read for its subtree
            // elsewhere. Taking only the field that changed keeps the rest.
            setSelected((prev) =>
              prev && prev.id === project.id ? { ...prev, name: res.name } : prev
            );
            return res;
          }),
          {
            key: `project-rename:${project.id}`,
            loading: `Renaming ${project.name}…`,
            // The name is read back off the RESPONSE, not echoed from the
            // field: the server owns what it stored, and a toast that reports
            // the request rather than the result is how a silently-trimmed or
            // truncated value gets confirmed as something it is not.
            success: (res) => `Renamed to “${res.name}”`,
            error: "Couldn't rename the project",
          }
        );
      },
      // Raises the dialog and nothing else. `DeleteProjectDialog` reads the
      // counts and takes the name; `deleteNode` performs the write only once
      // it has both.
      onDelete: (project, level) => {
        setDeleteError(null);
        setDeleteOpenedAt((n) => n + 1);
        setDeletingNode({ project, level });
      },
      // WS-64 OP-10. Raises the dialog and nothing else. `convertNode` writes.
      onConvert: (project) => {
        setConvertError(null);
        setConvertingNode(project);
      },
      // WS-39 TPL-1b. Present only with the flag, so the entries are absent
      // otherwise. Each raises a dialog and writes nothing.
      ...(templatesOn
        ? {
            onSaveAsTemplate: (project: ProjectRow) => {
              setSaveTemplateError(null);
              // On a phone the tree sheet would sit over the dialog.
              setSheet(null);
              setSavingTemplateOf(project);
            },
            // Only a marker: the create option reaches `openTemplatePicker`
            // through `onAddChild`, with the level's own word.
            onNewFromTemplate: (parent: ProjectRow) => openTemplatePicker(parent, "project"),
          }
        : {}),
    }),
    [toast, templatesOn, undoApi]
  );

  /**
   * Commit Space Settings — name, icon and ramp slot in ONE patch
   * (migration 194).
   *
   * One request, not three: the three fields are what the dialog is, so a
   * partial apply would leave a space wearing half of what was chosen and
   * no way to tell which half. `selected` is merged rather than replaced,
   * for `onRename`'s reason above — the response is a bare row and the
   * snapshot is read elsewhere for its subtree.
   */
  async function saveSpaceSettings(
    space: ProjectRow,
    values: { name: string; icon: string; icon_slot: number }
  ) {
    setSettingsFor(null);
    await toast.promise(
      projectsApi.patchProject(space.id, values).then((res) => {
        setTreeKey((k) => k + 1);
        setSelected((prev) =>
          prev && prev.id === space.id ? { ...prev, ...res } : prev
        );
        return res;
      }),
      {
        key: `space-settings:${space.id}`,
        loading: `Saving ${space.name}…`,
        success: (res) => `Saved “${res.name}”`,
        error: "Couldn't save the space",
      }
    );
  }

  const spaceRoots = useMemo(
    // ⚠️ `rootIds` gates the grants, so an empty tree can never be filtered by
    // the PREVIOUS tree's grants while the fan-out below has not run yet.
    () => filterByCenter(roots, rootIds === "" ? NO_GRANTS : grants, center),
    [roots, rootIds, grants, center]
  );
  // The Spaces section draws `spaceRoots`; every lookup (selection, level,
  // breadcrumb, deep link) reads this, which adds the personal tree (OP-3).
  // The Move tasks card offers the side the selection sits on (the server
  // refuses team to personal). A mixed selection gets none and a sentence.
  const moveDestinations = useMemo(() => {
    const byId = new Map(tasks.map((t) => [t.id, t.project_id]));
    const projectIds = (movingTasks ?? []).map((id) => byId.get(id) ?? "");
    return moveDestinationRoots(projectIds, roots, personal);
  }, [movingTasks, tasks, roots, personal]);
  // WS-64 PJM-3: only the sidebar draws less. Each lookup below reads the full
  // tree, so a link to a project that I am not in still opens.
  const navRoots = useMemo(
    () => sidebarRoots(spaceRoots, { members_on: membersOn, scope: scope ?? undefined }),
    [spaceRoots, membersOn, scope]
  );
  const openToJoin = useMemo(() => (membersOn ? joinable(roots) : []), [membersOn, roots]);
  const scopeTurn = useRef(0);
  const scopeWrite = useRef<Promise<void>>(Promise.resolve());
  const pickScope = useCallback(
    (next: ProjectScope) => {
      setScopeNow(next);
      // One write after the other, so the last press is the one that stays.
      const turn = ++scopeTurn.current;
      const write = scopeWrite.current.then(() => projectsApi.setScope(next));
      scopeWrite.current = write.then(() => undefined, (e: unknown) => {
        if (turn !== scopeTurn.current) return;
        setScopeNow(null);
        toast.show({
          variant: "error",
          title: "Couldn't keep this choice",
          description: e instanceof Error ? e.message : undefined,
        });
      });
    },
    [toast]
  );
  const openBrowse = membersOn ? () => setBrowsing(true) : undefined;
  const visibleRoots = useMemo(() => lookupRoots(spaceRoots, personal), [spaceRoots, personal]);

  // Which LEVEL the selection occupies, derived from the tree rather than
  // stored (owner directive 2026-08-31). It decides the whole surface: a
  // space or a folder shows a dashboard and no views, a project shows its
  // views with the subtree folded in, a subproject shows only itself.
  const selectedLevel = useMemo(
    () => (selected ? levelOf(visibleRoots, selected.id) : "space"),
    [visibleRoots, selected]
  );
  /**
   * Does the selected node's board span more than one project?
   *
   * Read from the TREE rather than from `summary.projects`, though both
   * answer it: the tree is already in memory, so the "Project" axis is
   * offered or withheld on the first paint instead of appearing a moment
   * later when the roll-up lands.
   */
  const spansProjects = useMemo(() => {
    if (!selected) return false;
    const row = flatten(visibleRoots).find((e) => e.node.id === selected.id);
    return row ? spansMultipleProjects(row.node) : false;
  }, [visibleRoots, selected]);
  // SF-7a (task 4380). One read of the repository link drives the menu item,
  // the command, the dialog and the Issues filter. Dark means absent.
  const [repoNonce, setRepoNonce] = useState(0);
  const [repoDialogFor, setRepoDialogFor] = useState<ProjectRow | null>(null);
  const selectedTakesRepo =
    !app && selected != null && takesRepo(selectedLevel, selected);
  // With no such project selected, one read of the first one tells the row
  // menu whether the feature is on.
  const probeRepoId = useMemo(
    () => firstRepoNode(visibleRoots, (id) => levelOf(visibleRoots, id)),
    [visibleRoots]
  );
  const repo = useProjectRepo(
    selected && selectedTakesRepo ? selected.id : probeRepoId,
    repoNonce
  );
  // The filter belongs to one project, so another selection clears it.
  if (issuesFor && issuesFor !== selected?.id) setIssuesFor(null);
  const issuesOffered =
    selectedTakesRepo && hasRepoLink(repo.read, selected?.id) && takesIssuesFilter(mode);
  const fromIssues = issuesOffered && issuesFor === selected?.id;
  const treeMenuActions: ProjectMenuHandlers = useMemo(
    () => ({
      ...projectMenuActions,
      ...(repo.on
        ? {
            onGitHubRepo: (project: ProjectRow) => {
              setApp(null);
              setSelected(project);
              setRepoDialogFor(project);
            },
          }
        : {}),
      ...(membersOn
        ? {
            onShare: (project: ProjectRow) => {
              // On a phone the tree sheet would sit over the dialog.
              setSheet(null);
              setSharing(project);
            },
          }
        : {}),
      ...(historyOn
        ? {
            onHistory: (project: ProjectRow) => {
              setSheet(null);
              setHistoryOf(project);
            },
          }
        : {}),
    }),
    [repo.on, membersOn, historyOn, projectMenuActions]
  );
  /** The project of the Share button: a team project on screen, else none. */
  const shareTarget =
    membersOn && !app && selected && !selected.personal && !isPersonalRoot(selected)
      ? selected
      : null;
  const members = useProjectMembers(sharing?.id ?? shareTarget?.id ?? null, `${treeKey}:${Boolean(sharing)}`);
  const dashboardOnly =
    !app && Boolean(selected) && showsDashboard(selectedLevel);
  /** Any surface that is not a project's board — no views, no composer. */
  // An app pane (Reports, the AI chat, Settings) is not a view of the
  // selected project, so the board's view switcher and project actions go.
  // `ai-chat` was missing here, and the board's tabs sat above the chat.
  const archiveBarNow = useMemo(
    () =>
      archiveBar(
        selected
          ? ((flatten(allRoots).find((e) => e.node.id === selected.id)?.node as
              | ProjectRow
              | undefined) ?? selected)
          : null,
        allRoots as ProjectRow[]
      ),
    [selected, allRoots]
  );
  const noProjectChrome =
    dashboardOnly ||
    app === "reports" ||
    app === "ai-chat" ||
    app === "settings" ||
    app === "questions" ||
    isMyWorkId(app);
  // WS-55 SW-11a — the project the Needs attention lens reads, and whether the
  // lens is on for it. A new project opens on its board, never on the lens of
  // the last one. While the lens is on, the view switch selects no mode.
  const attentionProject = selected && !dashboardOnly ? selected.id : null;
  const agentsLens = agentsOpen && agentsRead.kind !== "dark" && Boolean(selected) && !dashboardOnly;
  const attentionLens =
    !agentsLens && attentionFor !== null && attentionFor === attentionProject;
  const shownMode: ViewMode | null = attentionLens || agentsLens ? null : mode;
  /** A pick of a view mode leaves the lens, from every door. */
  const pickMode = (next: ViewMode) => {
    setAttentionFor(null);
    setAgentsOpen(false);
    setChosenMode(next);
  };
  // OP-12: the saved views of the tab row. The project's order-bearing board
  // is withheld, as the filter chrome withholds it (it is not a saved filter).
  const tabViews = views.filter((v) => v.id !== orderBearingView(views)?.id);
  const viewsUntouched =
    !isFiltered(filters) &&
    groupBy === "status" &&
    lanes.subGroupBy === "none" &&
    sameFieldSet(shownFields, DEFAULT_SHOWN);

  // The roll-up behind the dashboard AND behind a parent project's
  // aggregate header. Fetched for every level: a project with subprojects
  // needs the same numbers, and one endpoint answering both is what keeps
  // the two from disagreeing.
  useEffect(() => {
    if (!selected) {
      setSummary(null);
      return;
    }
    let cancelled = false;
    setSummary(null);
    projectsApi
      .summary(selected.id)
      .then((next) => {
        if (!cancelled) setSummary(next);
      })
      .catch(() => {
        // A failed roll-up must not blank the board underneath it. The
        // dashboard shows its own empty state; an aggregate header simply
        // does not draw.
        if (!cancelled) setSummary(null);
      });
    return () => {
      cancelled = true;
    };
  }, [selected?.id, treeKey]); // eslint-disable-line react-hooks/exhaustive-deps

  /**
   * §9.12.7 (a) to (d), for whatever scope is on screen.
   *
   * ⚠️ **The SAME four reads feed every node dashboard.** WS-27bn R5f
   * moved the portfolio's panels into Reports' Overview, which renders
   * through the report preview, so this effect no longer runs for an app.
   * They fed the Analytics pane too until then (owner ask 2026-09-17: *"in the analytics, as well as the
   * overview of each project/subproject, I want to see the workload of the
   * individual people who are working on the project"*). The endpoints have
   * taken a node scope since the portfolio-scope slice; nothing was asking
   * them for one, so the answer existed and no surface showed it.
   *
   * A second fetch path per surface would be a second place for the scope
   * rule to be wrong, and the two would disagree in exactly the case nobody
   * checks — a node whose numbers differ from the portfolio's.
   *
   * Each read settles on its own, so one slow panel never blanks the others.
   */
  const analyticsNode = selected?.id;
  // AH-6: the dashboard reads no analytics of its own canvas.
  const wantsAnalytics = !showHome && (dashboardOnly || overview);
  useEffect(() => {
    if (!wantsAnalytics) return;
    let cancelled = false;
    setStuck(null);
    setLoad(null);
    setThroughput(null);
    setFinished(null);
    setOutlook(null);
    // ⚠️ A rejected panel stays null and renders NOTHING, rather than
    // rendering zeroes. Zeroes would read as "no stuck work", which is the
    // opposite of "we could not ask".
    projectsApi.stuck(analyticsNode).then(
      (r) => !cancelled && setStuck(r),
      () => !cancelled && setStuck(null)
    );
    projectsApi.load(analyticsNode).then(
      (r) => !cancelled && setLoad(r),
      () => !cancelled && setLoad(null)
    );
    projectsApi.throughput(analyticsNode).then(
      (r) => !cancelled && setThroughput(r),
      () => !cancelled && setThroughput(null)
    );
    projectsApi.finished(analyticsNode).then(
      (r) => !cancelled && setFinished(r),
      () => !cancelled && setFinished(null)
    );
    projectsApi.outlook(analyticsNode).then(
      (r) => !cancelled && setOutlook(r),
      () => !cancelled && setOutlook(null)
    );
    return () => {
      cancelled = true;
    };
  }, [wantsAnalytics, analyticsNode, treeKey]);

  // Selecting nothing is a real state (an empty portfolio), so the default is
  // applied only when the current selection has fallen out of the filtered set.
  // WS-64: the default is never a filed space. A member may still open one
  // from the rail's Archived section, and a selection still visible stands.
  // AH-6: the dashboard selects no space, so nothing reads or acts on a space
  // that is not on screen (`lib/homeSelection.ts`).
  useEffect(() => {
    const next = defaultSelection(visibleRoots, selected, showHome);
    if (next === undefined) return;
    // PJM-3: the page opens on a project of the sidebar, never on one that I
    // am not in. With none, it says so (`NO_PROJECT_TITLE`).
    const first = next && membersOn ? defaultSelection(navRoots, null, false) ?? null : next;
    if (first !== selected) setSelected(first);
  }, [visibleRoots, navRoots, membersOn, selected, showHome]);

  // The drawer holds a SNAPSHOT — AppShell keeps injected content in its own
  // state, so a sheet handed over once keeps rendering the props it was built
  // with. This re-injects whenever what it draws changes; everything it reads
  // is in the dependency list, and every callback inside it is a `useState`
  // setter, so this cannot become a render loop through the drawer's context.
  useEffect(() => {
    if (!isMobile) return;
    if (!sheet) {
      // WS-64 #8 — close the drawer only when THIS page opened it. The shell's
      // Menu tab opens the same drawer with `sheet` null, and a tree refetch
      // changes a dependency below: closing then shut the Menu by itself.
      if (drawerStep(false, ownsDrawer.current) === "close") {
        ownsDrawer.current = false;
        closeDrawer();
      }
      return;
    }
    ownsDrawer.current = true;
    openDrawer(
      <div className="p-2">
        {/* ⚠️ The tree sheet has NO header of its own (2026-10-10). It drew a
            "Spaces" heading and a "New space" +, and `ProjectNav` below
            draws the same heading and the same + under the app entries. The
            drawer read "SPACES" twice. `ProjectNav`'s + is the one door. */}
        {sheet === "tree" ? null : (
          <div className="mb-2 flex items-center gap-1 px-2">
            <p className="min-w-0 flex-1 truncate text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              View
            </p>
          </div>
        )}
        {sheet === "tree" ? (
          <ProjectNav
            roots={navRoots}
            scope={scope}
            onScope={pickScope}
            onBrowse={openBrowse}
            personal={personal}
            home={homeEntry}
            selectedId={showHome ? null : selected?.id ?? null}
            app={showHome ? null : app}
            counts={navCounts}
            questionsOn={questions.on === true}
            onApp={navApp}
            onSelect={navSelect}
            onAddChild={(parent, option) => {
              if (option.template) {
                openTemplatePicker(parent, option.level);
                return;
              }
              changeDraft({ parent, kind: option.kind, label: option.label, level: option.level });
            }}
            onOpenSettings={setSettingsFor}
            onMove={setMovingNode}
            onDropNode={dropNode}
            onNewSpace={() => {
              changeDraft({
                parent: null, kind: "project",
                label: "New space", level: "space",
              });
            }}
            creating={treeDraft}
            onCommitCreate={(name) => void submitProject(name)}
            onCancelCreate={() => changeDraft(undefined)}
            onPicked={() => setSheet(null)}
            actions={treeMenuActions}
            onManageStatuses={manageSpace(setManagingStatuses)}
            onManageFields={manageRoot(setManagingFields)}
            onManageTags={manageRoot(setManagingTags)}
            onManageLifecycle={manageSpace(setManagingLifecycle)}
            onWorkStyle={pickerOn ? setWorkStyleFor : undefined}
          />
        ) : (
          <ModeSwitch
            modes={modeOptions}
            mode={shownMode}
            layout="sheet"
            onPick={(next) => {
              // A pick leaves the Needs attention lens, as on a desktop.
              setAttentionFor(null);
              setChosenMode(next);
              setSheet(null);
            }}
          />
        )}
      </div>,
    );
    // `creating` is here so the drawer re-injects when a draft opens or
    // closes. Without it, the "+" in the drawer drew nothing: the snapshot
    // kept the tree as it was before the tap (2026-10-10). AH-6: `showHome`
    // and `homeView.navEntry` re-inject the Dashboard entry and its state.
    // `nodeBusy` re-injects when a create starts and ends, or the row in the
    // drawer never says "Saving…", and it stays locked after a refusal.
    // Task 6823: the values below `nodeBusy` stayed as they were when the
    // sheet opened. Each one is a plain value or a memo, so none loops.
  }, [isMobile, sheet, shownMode, selected, visibleRoots, navRoots, scope, creating, nodeBusy,
    navCounts, questions.on, app, personal, pickerOn, treeMenuActions,
    openDrawer, closeDrawer, modeOptions, showHome, homeView.navEntry]);

  // Dismissing the drawer from the outside (the backdrop, or the Menu tab
  // replacing the content) has to clear `sheet`, or the effect above reopens
  // what the user just closed the next time the tree or the mode changes.
  //
  // `set-state-in-effect` is suppressed rather than worked around: the drawer
  // IS an external system — it is AppShell's state, reached through context —
  // and this is the subscribe half. The alternatives all reintroduce the bug
  // (a re-tap after a backdrop dismissal sets the same value, so React bails
  // out and the drawer never reopens).
  //
  // MOB-9: the Menu tab can also take the drawer over while a sheet shows. The
  // sheet is gone then, and the drawer is not this page's to close.
  useEffect(() => {
    const gone = !drawerOpen || drawerShows === "menu";
    if (gone) ownsDrawer.current = false;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (gone) setSheet(null);
  }, [drawerOpen, drawerShows]);

  // True once the page's own mount effects have run. ⚠️ The command bar's
  // "New space" waits for it. A child's effect runs BEFORE its parent's, so
  // on a cached load the job set the tree sheet and the reset above closed it
  // again in the same commit: on a phone the draft opened out of sight
  // (verifier, 2026-10-09). This effect is declared after that reset.
  const [mountSettled, setMountSettled] = useState(false);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setMountSettled(true);
  }, []);

  /**
   * The saved view whose hand-arranged order the board reads and writes.
   *
   * ⚠️ Named ONCE and derived from `views`, because three places need the
   * same answer and they must not disagree: the task read asks for this
   * view's positions, the drag handler writes them, and the delete button
   * refuses to remove it. `orderBearingView` holds the rule.
   *
   * `null` until the views read lands. `loadProject` omits the parameter
   * then and re-reads when it arrives — one extra round trip on a cold
   * first paint, and the cache answers every switch after it.
   */
  const boardViewId = useMemo(
    () => openBoardId(views, selected?.id, knownBoards),
    [views, selected?.id, knownBoards]
  );

  /**
   * D-PM-38 — the view that holds this member's Subtasks mode.
   *
   * The applied saved view, or else the project's own board view. Every
   * node has one (`core.seed_order_board`, task 6725), so a member who never saves a view
   * still has the mode remembered per project, in their own overlay. `null`
   * only while the views read is in flight, and then `localSubtasks` holds it.
   */
  const subtasksView = useMemo(
    () =>
      views.find((view) => view.id === activeViewId) ?? orderBearingView(views),
    [views, activeViewId]
  );
  const storedMode = subtasksView ? storedSubtasks(subtasksView) : localSubtasks;
  /** The mode THIS canvas draws in (`subtaskView.effectiveSubtaskMode`). */
  const subtaskMode = effectiveSubtaskMode(storedMode, mode);

  /**
   * The question the board asks the server, as a parameter bag.
   *
   * ⚠️ **ONE definition, because two readers now ask it.** `loadProject` reads
   * page 1 and `loadMoreTasks` reads page N. If each built its own bag they
   * would drift the first time a filter was added to one, and a `Load more`
   * that quietly dropped the tag filter would append rows from outside the
   * board the member is looking at — the very "hide work that is genuinely
   * there" this code already warns about.
   */
  const taskParamsFor = useCallback(
    (project: ProjectRow) =>
      // `paging.boardReadParams` owns the bag and its fence.
      //
      // ⚠️ `view_id`: the drag handler has written this view's positions
      // since WS-27, and without it a drag inside a column is a silent no-op.
      //
      // ⚠️ `subtasks`: the STORED mode, not this canvas's. The board, the list
      // and the table share one read and all three offer Hidden, so a switch
      // between them re-reads nothing. A hidden subtask still counts in its
      // parent's chip: the gateway counts children in their own query.
      boardReadParams({
        projectId: project.id,
        filters,
        sort: tableSort,
        viewId: boardViewId,
        subtasks: storedMode,
        // Task #986: the three agent filters are WHERE clauses on the server.
        // They are part of the params, so they are part of every read key.
        waitingOnMe,
        agentFocus,
        agentWork,
        fromIssues: fromIssues && project.id === selected?.id,
      }),
    [filters, tableSort, boardViewId, storedMode, waitingOnMe, agentFocus, agentWork,
      fromIssues, selected?.id, planOn]
  );

  const loadProject = useCallback(
    async (project: ProjectRow) => {
      // #918: a column read that started before this one is stale now.
      readGen.current += 1;
      const gen = readGen.current;
      setError(null);
      // Filters travel to the server, never applied to the page after it
      // arrives: paging happens in SQL, so a filter applied here would return
      // short pages and hide work that is genuinely there.
      const taskParams = taskParamsFor(project);
      const statusesKey = projectsKey(`nodes/${project.id}/statuses`);
      const tasksKey = projectsKey("tasks", taskParams);

      /**
       * ── Paint what we already know, before asking ──────────────────────
       *
       * Switching project, view or filter and coming back is the same
       * question we asked a moment ago, and the answer is a ~124 ms round
       * trip away. `peek` is what makes that return instant: the rows go up
       * on this frame, and the read below replaces them when it lands.
       *
       * The key carries EVERY parameter (`cacheKey` sorts them), so a
       * different filter is a different question and can never be answered
       * with another filter's rows.
       */
      const heldStatuses = peek<{ rows: StatusRow[] }>(statusesKey);
      const heldTasks = peek<{
        rows: TaskRow[];
        status_counts?: Record<string, number> | null;
        status_categories?: Record<string, string | null> | null;
        milestone_status_counts?: Record<string, number> | null;
      }>(tasksKey);
      if (heldStatuses) setStatuses(heldStatuses.data.rows);
      if (heldTasks) {
        setTasks(heldTasks.data.rows);
        // The counts of the same answer, so a switch never shows the last
        // project's counts over this project's rows (#918).
        setStatusCounts(countsOf(heldTasks.data));
      }

      // The shelf's size, under the same filters. `page_size: 1` because only
      // `total` is wanted — the rows are the board's job, not this read's.
      // The shelf wants `total` only, so it asks for no lane counts (#918).
      const shelfParams = { ...taskParams, archived_only: true, page_size: 1, with_status_counts: false };
      const shelfKey = projectsKey("tasks", shelfParams);

      try {
        const [statusRes, taskRes, shelfRes] = await Promise.all([
          read(statusesKey, () => projectsApi.statuses(project.id)),
          read(tasksKey, () => projectsApi.tasks(taskParams)),
          // ⚠️ Never fails the board. A count is decoration next to the rows,
          // and a shelf read that 500s must not blank a working board.
          read(shelfKey, () => projectsApi.tasks(shelfParams)).catch(() => null),
        ]);
        // A newer read started, for another project, filter or board order. Its
        // answer owns the screen, also when this one lands last (task 6725).
        if (gen !== readGen.current) return;
        setStatuses(statusRes.rows);
        setTasks(taskRes.rows);
        setStatusCounts(countsOf(taskRes));
        setLaneOnly(new Set());
        // ⚠️ Reset, never merge. This runs on a fresh project, a changed
        // filter and a changed sort — each of which is a DIFFERENT question,
        // so pages read for the old one must not survive into the new answer.
        setTaskTotal(taskRes.total ?? taskRes.rows.length);
        setArchivedCount(
          filters.archived
            ? taskRes.total ?? taskRes.rows.length
            : shelfRes?.total ?? null,
        );
      } catch (err) {
        if (gen !== readGen.current) return;
        setError(String((err as Error).message));
        // ⚠️ Only blank what we had nothing for. Clearing rows we are already
        // showing turns a failed refresh into an empty board — the screen goes
        // blank at the moment the reader most needs to see something.
        if (!heldStatuses) setStatuses([]);
        if (!heldTasks) setTasks([]);
      }
    },
    [filters, tableSort, boardViewId, taskParamsFor]
  );

  // OP-11 fix round, item 5: My tasks draws no board of `selected`, so the
  // page does not read one behind it (three requests at first paint). The
  // read runs when the member leaves My tasks.
  const onMyTasks = isMyTasksApp(app);
  useEffect(() => {
    if (selected && !onMyTasks) void loadProject(selected);
  }, [selected, loadProject, onMyTasks]);

  /**
   * Read the open board again, after a write.
   *
   * A write ends some time after the member made it. By then the member can
   * have another project open, or another filter, sort or view. So the reload
   * asks what the page asks NOW, and never what it asked when the write
   * started. `loadProject` from the closure of the write asks the old
   * question, and its answer takes the screen (task 6725). Only the effect
   * above and `refreshSurface` call `loadProject`. Fence: `board.test.ts`.
   */
  const reloadRef = useRef<() => Promise<void>>(async () => {});
  reloadRef.current = async () => {
    if (selected) await loadProject(selected);
  };
  const reloadBoard = useCallback(() => reloadRef.current(), []);

  /**
   * Fetch the next page of tasks and add it to what is on screen.
   *
   * ⚠️ **Appends, never replaces.** `appendTasks` also drops a row the
   * shifting offset served twice and keeps the held copy when ids collide, so
   * an optimistic edit the member can see survives the merge. See
   * `lib/paging.ts` for why both matter.
   *
   * ⚠️ The page asked for is derived from how many rows are HELD, not from a
   * counter, so a read that fails half way is retried rather than stepped over.
   */
  const loadMoreTasks = useCallback(async () => {
    if (!selected || loadingMore) return;
    setLoadingMore(true);
    setError(null);
    try {
      const params = {
        ...taskParamsFor(selected),
        // #918: the rows a column read brought are not the board's pages.
        page: nextBoardPage(tasks.length, laneOnly.size),
      };
      const res = await read(projectsKey("tasks", params), () =>
        projectsApi.tasks(params)
      );
      setTasks((current) => appendTasks(current, res.rows));
      // The board's own page now holds these rows.
      setLaneOnly((current) => {
        if (!res.rows.some((r) => current.has(r.id))) return current;
        const next = new Set(current);
        for (const r of res.rows) next.delete(r.id);
        return next;
      });
      if (res.status_counts) setStatusCounts(countsOf(res));
      // The count can have moved while the member read page 1. Take the
      // server's newest answer rather than keeping the one from the first read.
      setTaskTotal(res.total ?? null);
    } catch (err) {
      setError(String((err as Error).message));
    } finally {
      setLoadingMore(false);
    }
  }, [selected, loadingMore, tasks.length, laneOnly, taskParamsFor]);

  /**
   * #918. Read the next rows of ONE column. The column's rows held now are
   * the first rows of that lane in the board's order, so the next page of
   * the lane's own read follows on with no gap (`paging.columnReadFilter`).
   * A column that one filter cannot name reads the board's next page.
   */
  const loadMoreInColumn = useCallback(async (columnKey: string) => {
    if (!selected || loadingColumn) return;
    const filter = columnReadFilter(axis, columnKey, statuses, statusCounts);
    if (!filter) { void loadMoreTasks(); return; }
    setLoadingColumn(columnKey);
    setError(null);
    try {
      // The raw rows of the lane, not the cards: see `heldInColumn`.
      const held = heldInColumn(tasks, columnKey, (t) => currentAxisKey(t, axis, statuses));
      const params = { ...taskParamsFor(selected), ...filter, page: nextTaskPage(held) };
      const gen = readGen.current;
      const res = await read(projectsKey("tasks", params), () => projectsApi.tasks(params));
      // A filter, sort or project change while this read ran: its rows
      // answer the old question, so they never land (#918).
      if (gen !== readGen.current) return;
      const known = new Set(tasks.map((t) => t.id));
      const added = res.rows.filter((r) => !known.has(r.id)).map((r) => r.id);
      setTasks((current) => appendTasks(current, res.rows));
      if (added.length) {
        setLaneOnly((lo) => {
          const next = new Set(lo);
          for (const id of added) next.add(id);
          return next;
        });
      }
    } catch (err) {
      setError(String((err as Error).message));
    } finally {
      setLoadingColumn(null);
    }
  }, [selected, loadingColumn, axis, statuses, statusCounts, tasks, taskParamsFor, loadMoreTasks]);

  /** #918. The true size of each column, or null for another grouping. */
  const columnTotals = useMemo(
    () => columnSizes(axis, statuses, statusCounts),
    [axis, statuses, statusCounts],
  );

  // WS-27ae — export the filter that is on screen, with the columns it shows.
  //
  // ⚠️ Fetched rather than navigated to. The endpoint REFUSES a filter wider
  // than its row cap (422 naming the matched count) rather than handing back a
  // partial file, and `window.location = …` would turn that refusal into a tab
  // full of JSON. Fetching is what lets the refusal arrive as a sentence on the
  // board — which is the whole reason the server refuses instead of truncating.
  const exportCsv = useCallback(async (format: ExportFormat = "csv") => {
    setError(null);
    try {
      const res = await fetch(
        exportPath({
          projectId: selected?.id ?? null,
          filters,
          shownFields,
          sort: tableSort,
          // D-PM-38 — a Hidden board exports its top-level rows only.
          subtasks: storedMode,
          // Task #986: the file holds the rows the board shows.
          waitingOnMe,
          agentFocus,
          agentWork,
        }, format)
      );
      if (!res.ok) {
        const body = await res.text();
        let detail = `Export failed (${res.status})`;
        try {
          detail = (JSON.parse(body) as { detail?: string }).detail ?? detail;
        } catch {
          // A non-JSON error body came from the proxy, not the gateway.
        }
        setError(detail);
        return;
      }
      // ⚠️ `blob()`, never `text()`: decoding to a string strips the UTF-8 BOM
      // the gateway emits so Excel reads non-ASCII titles correctly, and the
      // saved file would then differ from the bytes the endpoint produced.
      saveCsv(
        await res.blob(),
        filenameFromDisposition(
          res.headers.get("content-disposition"),
          exportFilename(format)
        )
      );
    } catch (err) {
      setError(String((err as Error).message));
    }
  }, [selected, filters, shownFields, tableSort, storedMode, waitingOnMe, agentFocus, agentWork]);

  // WS-27q — the calendar's own fetch, because it reads a WINDOW rather than a
  // page. `grid` is derived so the effect re-runs when the period steps, and
  // `calendarWindow` adds the day of slack the endpoint's UTC reading needs.
  //
  // WS-27ac — the grid, not the window, is what the week layout changes: the
  // SAME `calendarWindow` reads whatever days the grid drew, so a week asks the
  // same endpoint for ten days instead of forty-three. The timeline is always
  // the month's — a Gantt of seven days is a list — so the layout reaches the
  // grid only while the calendar is the view on screen.
  const grid = useMemo(
    () => calendarGrid(mode === "calendar" ? calLayout : "month", monthAnchor),
    [mode, calLayout, monthAnchor]
  );

  // D-PM-38 — `top_level` for the window read. The calendar may be Hidden;
  // the timeline never is (`effectiveSubtaskMode` resolves it to Nested).
  const monthTopLevel = sendsTopLevel(storedMode, mode);

  const loadMonth = useCallback(async () => {
    if (!selected) {
      setMonth(NO_MONTH);
      return;
    }
    // ⚠️ Two views, two windows. The calendar's resource is the month it is
    // drawing; the timeline's is the work, and a timeline fetched a month at a
    // time loses any task dragged past the month's edge.
    const { from, to } =
      mode === "timeline" ? timeWindow : calendarWindow(grid);
    try {
      const res = await projectsApi.calendar({
        project_id: selected.id,
        include_subtree: true,
        from,
        to,
        // WS-27t — only the timeline draws arrows, and the calendar would pay
        // for a query it never reads.
        include_links: mode === "timeline",
        // ⚠️ The TIMELINE only. A calendar cell is a day, so a task with no
        // day has nowhere to be drawn there — the count is all that surface
        // can honestly say. The timeline gives it a row and no bar, and that
        // row is what you drag across to schedule it.
        include_undated: mode === "timeline",
        ...toQuery(filters),
        // D-PM-38 — Hidden on the calendar. Never on the timeline, which is
        // Nested by D-PM-11 and so never resolves to Hidden.
        ...(monthTopLevel ? subtaskReadParams("hidden", planOn) : {}),
      });
      // ⚠️ Normalised HERE, at the boundary, so nothing downstream has to
      // guard. `monthGroups` spreads `month.unscheduled`, and a spread of
      // `undefined` throws during RENDER — which blanks the whole Projects
      // page rather than degrading.
      //
      // The gateway does always send these today (`calendar.py` returns
      // `unscheduled: []` when `include_undated` is false). The shape that
      // does not is an OLDER gateway, which is what the app talks to for the
      // minutes a deploy is rolling — and `unscheduled` only arrived on
      // 2026-09-16, so that window has already existed once.
      setMonth({
        rows: res.rows ?? [],
        links: res.links ?? [],
        undated: res.undated ?? 0,
        unscheduled: res.unscheduled ?? [],
        truncated: res.truncated ?? false,
      });
    } catch (err) {
      setError(String((err as Error).message));
      // Cleared rather than left as it was: a stale month drawn under a new
      // heading is a calendar confidently showing the wrong dates.
      setMonth(NO_MONTH);
    }
  }, [selected, grid, filters, mode, timeWindow, monthTopLevel, planOn]);

  useEffect(() => {
    // Both date views read the same window endpoint — the WINDOW is the
    // resource, and calendar and timeline are two renderings of it.
    if (mode === "calendar" || mode === "timeline") void loadMonth();
  }, [mode, loadMonth]);

  /**
   * Reload WHAT IS ON SCREEN, after a write.
   *
   * 🔴 **This used to be `loadMonth`, so a write on the board refreshed the
   * calendar.** `loadMonth` reads the calendar window and sets `month`. It
   * touches neither `tasks` nor `statuses`. So every caller below — every
   * undo step, every redo, every task patch routed through `rewriteTask`,
   * and both link writes — refreshed a surface the member was not looking
   * at, and the board they WERE looking at kept its old rows until they
   * reloaded the page. The owner reported it as "it doesn't immediately show
   * up in the UI", on 2026-09-20.
   *
   * The mode decides, because the modes read different endpoints. Loading
   * both would double every write's cost to refresh something nobody can
   * see.
   */
  const refreshSurface = useCallback(async () => {
    if (mode === "calendar" || mode === "timeline") {
      await loadMonth();
      return;
    }
    // WS-39 EM-4: the Plan tab reads through the cache, so drop it.
    if (mode === "plan") invalidate(PROJECTS_CACHE);
    if (selected) await loadProject(selected);
  }, [mode, loadMonth, selected, loadProject]);

  // Always the CURRENT reload, for undo steps that outlive the render that
  // recorded them. See `rewriteTask`.
  const refreshRef = useRef<() => Promise<void>>(async () => {});
  refreshRef.current = refreshSurface;

  // Task 7122: a project was finished, reopened or undone, here or from the
  // message of an add. The tree, the board and My tasks read again. The task
  // store reads again in `runStateChanged`.
  useEffect(
    () =>
      onRunStateChange(() => {
        setTreeKey((k) => k + 1);
        setMyTasksVersion((v) => v + 1);
        void refreshRef.current();
      }),
    []
  );

  /**
   * After the Undo or Redo of a drag. The member can be on the calendar or the
   * timeline by then, and going back to the board reads nothing. So the board
   * is always read, and the month too while it is on screen (task 6789).
   */
  const afterDropRef = useRef<() => Promise<void>>(async () => {});
  afterDropRef.current = async () => {
    const month = mode === "calendar" || mode === "timeline";
    await Promise.all([reloadBoard(), month ? loadMonth() : undefined]);
  };

  // WS-27af — the assignee filter's options, accumulated from whatever has
  // been loaded. `mergeAssignees` returns the same array when nothing is new,
  // so this settles after the first load instead of re-rendering the bar.
  useEffect(() => {
    const found = assigneesIn([...tasks, ...month.rows]);
    setPeople((current) => mergeAssignees(current, found));
  }, [tasks, month.rows]);

  /**
   * The directory's names for everybody holding work here.
   *
   * ⚠️ **Keyed off `people`, which is the UNION across loads**, not the
   * current page of tasks. A name that arrived once stays known, so
   * switching filters does not make labels flicker back to addresses.
   *
   * ⚠️ **Never blocks and never fails loudly.** A board must render before
   * this answers, and keep rendering if it never does — `personLabel` falls
   * back to the address's local part on its own.
   */
  const [personNames, setPersonNames] = useState<Map<string, string>>(
    () => new Map(),
  );

  /**
   * Everybody a label is owed for: the board's assignees, plus anybody the
   * open panel has shown.
   *
   * ⚠️ Disambiguation runs over the UNION, and it has to. Two colleagues
   * called Priya Sharma are told apart by what else is on screen; resolving
   * the two lists separately would render one of them plainly while the
   * other carried a qualifier, for the same name.
   */
  const namedPeople = useMemo(
    () => mergeAssignees(people, seenPeople),
    [people, seenPeople],
  );

  useEffect(() => {
    const unknown = namedPeople.filter(
      (who) => !who.startsWith("agent:") && !personNames.has(who.toLowerCase()),
    );
    if (unknown.length === 0) return;
    let live = true;
    void projectsApi
      .personNames(unknown)
      .then((res) => {
        if (!live) return;
        // ⚠️ Read the body HERE, not inside the updater below. React runs a
        // state updater during RENDER, so a throw in there escapes this
        // promise chain's `.catch` and blanks the whole Projects page. A 200
        // whose body carries no `names` is not hypothetical — it is what an
        // older gateway answers during the minutes a deploy is rolling.
        const found = Object.entries(res?.names ?? {});
        setPersonNames((current) => {
          const next = new Map(current);
          for (const [email, name] of found) {
            next.set(email.toLowerCase(), name);
          }
          // ⚠️ Remember the MISSES too, as an empty string. Without this the
          // effect asks again on every render for anybody the directory does
          // not know, which is a request loop keyed on absence.
          for (const who of unknown) {
            const key = who.toLowerCase();
            if (!next.has(key)) next.set(key, "");
          }
          return next;
        });
      })
      .catch(() => {
        // Labels are a nicety. A failed lookup leaves the local part.
      });
    return () => {
      live = false;
    };
  }, [namedPeople, personNames]);

  /** Every person on screen, labelled and disambiguated together. */
  const personLabels = useMemo(
    () => labelPeople(namedPeople, personNames),
    [namedPeople, personNames],
  );

  // A different project is a different set of people. Emptied rather than
  // carried, so one project's members never appear in another's filter.
  useEffect(() => {
    setPeople([]);
    // The panel's people go too. A name resolved for one project's commenter
    // is not wrong in another, but keeping the list would grow it for the
    // whole session and send a lookup for people nobody is looking at.
    setSeenPeople([]);
  }, [selected?.id]);

  useEffect(() => {
    if (!selected) {
      setFields([]);
      setTags([]);
      setTaskTypes([]);
      return;
    }
    let live = true;
    projectsApi
      .fields(selected.id)
      .then((res) => {
        if (live) setFields(res.rows);
      })
      // A board that works without its custom columns beats a board that
      // refuses to load because their definitions did not arrive.
      .catch(() => {
        if (live) setFields([]);
      });
    projectsApi
      .tags(selected.id)
      .then((res) => {
        if (live) setTags(res.rows);
      })
      .catch(() => {
        if (live) setTags([]);
      });
    // WS-27bh. Same rule as the two above: a board that draws no type chip
    // beats a board that refuses to load because the registry did not arrive.
    projectsApi
      .types(selected.id)
      .then((res) => {
        if (!live) return;
        rememberEpicTypes(res.rows);
        setTaskTypes(res.rows);
      })
      .catch(() => {
        if (live) setTaskTypes([]);
      });
    return () => {
      live = false;
    };
  }, [selected, treeKey]);

  // Saved views belong to the selected node, and are re-read whenever it
  // changes — a chip from the previous project would apply filters that make
  // sense but claim a name that does not.
  useEffect(() => {
    if (!selected) {
      setViews([]);
      return;
    }
    let live = true;
    projectsApi
      .views(selected.id)
      .then((res) => {
        if (!live) return;
        setViews(res.rows);
        const board = orderBearingView(res.rows)?.id ?? null;
        setKnownBoards((known) =>
          known[selected.id] === board ? known : { ...known, [selected.id]: board }
        );
      })
      .catch(() => {
        // A board that works without its chips beats a board that refuses to
        // load because its view list did.
        if (live) setViews([]);
      });
    return () => {
      live = false;
    };
  }, [selected]);

  // WS-55 EA-13e — the strip's five counts for the project on screen. One read
  // when the project changes and when an agent fact of a loaded row changes
  // (a run starts, a pull request merges), never one for each poll.
  const agentSig = useMemo(
    () =>
      tasks
        .map((t) => `${t.id}|${t.agent_state ?? ""}|${t.pr?.state ?? ""}|${t.pr?.checks_state ?? ""}`)
        .join(","),
    [tasks]
  );
  const summaryProject = selected?.id ?? null;
  useEffect(() => {
    if (!agentRunsOn || !summaryProject) return;
    let live = true;
    void agentRunsApi
      .summary(summaryProject)
      .then((counts) => {
        if (live) setAgentSummary({ projectId: summaryProject, counts });
      })
      .catch(() => {
        // The strip is decoration beside the board. A failed read hides it.
        if (live) setAgentSummary(null);
      });
    return () => {
      live = false;
    };
  }, [agentRunsOn, summaryProject, agentSig]);

  // WS-55 SW-11a — the Needs attention list of the project on screen. One
  // read when the project changes, when an agent fact of a loaded row changes,
  // and after an act of the list (`attentionVersion`). It only reads, and it
  // is live with no flag of its own. A space or a folder has no board, so it
  // reads nothing there.
  useEffect(() => {
    if (!attentionProject) return;
    let live = true;
    void attentionApi
      .list(attentionProject)
      .then((page) => {
        if (!live) return;
        setAttention({ projectId: attentionProject, page });
        setAttentionError(null);
      })
      .catch((err: unknown) => {
        if (!live) return;
        setAttentionError({
          projectId: attentionProject,
          text: `Could not read the list. ${String((err as Error).message)}`,
        });
      });
    return () => {
      live = false;
    };
  }, [attentionProject, agentSig, attentionVersion]);
  const attentionHere =
    attention && attention.projectId === attentionProject ? attention.page : null;
  const attentionErrorHere =
    attentionError && attentionError.projectId === attentionProject ? attentionError.text : null;
  const attentionBadge = badgeText(attentionHere?.total);

  const projectName = useCallback(
    (id: string) =>
      flatten(allRoots).find((entry) => entry.node.id === id)?.node.name ?? "Project",
    [allRoots]
  );

  // D-PM-38 — Hidden drops the subtasks here too, not only in SQL. Rows held
  // from the read before the switch are painted first, and the selection
  // (`onScreen`) must not keep a row nobody can see.
  const epics = useMemo(() => epicOptions(tasks, taskTypes), [tasks, taskTypes]);
  // An epic from another project is not in the list, and then no filter applies.
  const epicScoped = epics.some((o) => o.value === epicId) ? epicId : "";
  const groups = useMemo(
    () =>
      groupTasks(
        visibleTasks(
          // Task #986: the server filters by these now (`boardReadParams`), so
          // this is only a paint-time guard for rows held from before a switch.
          filterByEpic(tasks, epicScoped).filter(
            (t) =>
              (!waitingOnMe || isWaitingOnMe(t, me)) &&
              (!agentWork || isAgentWork(t)) &&
              (!agentFocus || matchesAgentFocus(t, agentFocus, me)) &&
              drawsAsRow(t, mode, milestoneRead.isMilestone)
          ),
          subtaskMode,
        ),
        axis,
        {
          statuses,
          projectName,
          milestones: milestoneRead.heads,
          isMilestone: milestoneRead.isMilestone,
        },
      ),
    [tasks, subtaskMode, axis, statuses, projectName, waitingOnMe, agentWork, agentFocus, me, epicScoped,
      mode, milestoneRead]
  );

  const onScreen = useMemo(() => visibleIds(groups), [groups]);

  // D-PM-38 (S5) — the parents in the selection and their open subtasks,
  // from the chips. The bulk bar names it, and a bulk complete asks with it.
  const selectionSubtasks = useMemo(
    () => bulkSubtaskSummary(tasks, picked),
    [tasks, picked],
  );

  /**
   * The same grouping, over the TIMELINE's rows (WS-27t S5).
   *
   * A separate memo rather than reusing `groups`, because the two canvases
   * load different windows — the board holds `tasks`, the timeline holds
   * `month.rows` over its own date span. Grouping the timeline by the board's
   * list would silently drop every task outside the board's window.
   */
  // ⚠️ The unscheduled tasks are grouped WITH the dated ones (P-22).
  //
  // The timeline draws a row per grouped task, so a task missing from `groups`
  // gets no row — and a row is exactly what an undated task needs, since the
  // empty row is the surface you drag across to schedule it. Grouping only
  // `month.rows` would have given the feature to flat timelines and withheld
  // it from grouped ones, which is the kind of split nobody discovers until
  // they group a board and their unscheduled work vanishes.
  const monthGroups = useMemo(
    () => groupTasks(
      [...month.rows, ...month.unscheduled], axis,
      {
        statuses,
        projectName,
        milestones: milestoneRead.heads,
        isMilestone: milestoneRead.isMilestone,
      },
    ),
    [month.rows, month.unscheduled, axis, statuses, projectName, milestoneRead]
  );

  // A selection that outlives its filter is how a bulk edit hits tasks nobody
  // can see any more: select forty, narrow to three, press Done believing you
  // are acting on the three in front of you.
  useEffect(() => {
    setPicked((current) => {
      const pruned = prune(current, onScreen);
      return pruned.size === current.size ? current : pruned;
    });
  }, [onScreen]);

  // WS-27ad — one transition, shared with /tasks (`@/lib/selection`): a plain
  // click toggles and becomes the anchor, a shift-click adds the range and
  // leaves the anchor put, and shift never removes. Inlining the three
  // branches here is what let the two apps drift apart in the first place.
  function toggleSelection(id: string, shift: boolean) {
    setBulkNotice(null);
    const next = clickSelect({ selected: picked, anchor }, onScreen, id, shift);
    setPicked(next.selected);
    setAnchor(next.anchor);
  }

  // WS-27y — the keyboard's Shift+Arrow grew the selection; `stepCursor` only
  // ever adds, so replacing with its superset is the union.
  function extendSelection(ids: string[]) {
    setBulkNotice(null);
    setPicked(new Set(ids));
  }

  async function applyBulk(request: ReturnType<typeof buildRequest>) {
    if (!request) return;
    // D-PM-38 decision 2 (S5) — a bulk move into a Done lane asks ONCE for
    // the whole batch, over the open subtasks of every selected parent. The
    // default answer is "Only this task", as on one task.
    const statusName = (request.patch as { status?: unknown } | undefined)?.status;
    const intoDone =
      typeof statusName === "string" &&
      statuses.some((s) => s.name === statusName && s.category === "done");
    const include = intoDone
      ? await subtaskComplete.ask(selectionSubtasks.open)
      : false;
    setBulkBusy(true);
    setBulkNotice(null);
    try {
      const before = tasks.filter((t) => picked.has(t.id));
      const outcome = await projectsApi.bulkEdit({
        ...request,
        task_ids: [...picked],
        ...(include ? { include_subtasks: true } : {}),
      });
      const closed = outcome.subtasks_completed ?? 0;
      setBulkNotice(
        describeOutcome(outcome) +
          (closed ? ` · and ${subtaskCount(closed)} completed with them` : ""),
      );
      // The selection is KEPT: a sweep is usually several passes over the same
      // set ("these fifty: status, then owner, then tag"), and clearing after
      // each would make the second pass a re-selection.
      await reloadBoard();
      taskUndo.bulkAssigned(request, before, outcome.results, () => refreshRef.current());
    } catch (err) {
      setBulkNotice(String((err as Error).message));
    } finally {
      setBulkBusy(false);
    }
  }

  /**
   * A lifecycle verb on the whole selection. Owner request, 2026-09-20.
   *
   * ⚠️ **Deliberately NOT routed through `applyBulk`.** That function builds
   * a patch, and the gateway refuses an action sent beside one. Two paths
   * because they are two request shapes, which is the same reason `onMove`
   * is not an edit either.
   *
   * ⚠️ **Delete is confirmed and the rest are not.** Archiving fifty tasks is
   * undone by restoring fifty tasks, and the Restore button is on the same
   * bar. Deleting fifty is undone by nothing.
   *
   * The confirmation is the shared `ConfirmDialog` (it was `window.confirm`
   * until 2026-09-24). A delete without `confirmedIds` only opens it, and
   * the dialog's confirm calls back here with the ids it showed.
   */
  async function applyBulkAction(
    action: "archive" | "unarchive" | "delete",
    confirmedIds?: string[],
    includeSubtasks = false,
  ) {
    const ids = confirmedIds ?? [...picked];
    if (ids.length === 0) return;
    if (action === "delete" && !confirmedIds) {
      setConfirmingDelete({ kind: "bulk", ids });
      return;
    }
    // D-PM-38 decision 4 (S5) — the batch's subtasks are asked about ONCE,
    // in the archive dialog, with the box ticked. No subtasks, no dialog.
    if (action === "archive" && !confirmedIds) {
      const held = ids.reduce(
        (sum, id) => sum + (tasks.find((t) => t.id === id)?.subtasks?.total ?? 0),
        0,
      );
      if (held > 0) {
        setArchiveSubtasks(CASCADE_DEFAULTS.archive);
        setArchiving({ ids, subtasks: held, bulk: true });
        return;
      }
    }
    setBulkBusy(true);
    setBulkNotice(null);
    try {
      const outcome = await projectsApi.bulkEdit({
        action,
        task_ids: ids,
        ...(includeSubtasks ? { include_subtasks: true } : {}),
      });
      const shelved = outcome.subtasks_archived ?? 0;
      setBulkNotice(
        describeOutcome(outcome) +
          (shelved ? ` · and ${subtaskCount(shelved)} archived with them` : ""),
      );
      // ⚠️ The selection is DROPPED after a delete and kept otherwise. Keeping
      // it would leave the bar counting rows that no longer exist, and the
      // next button pressed would report fifty "not found".
      if (action === "delete") setPicked(new Set());
      await refreshRef.current();
      setTreeKey((k) => k + 1);
    } catch (err) {
      setBulkNotice(String((err as Error).message));
    } finally {
      setBulkBusy(false);
    }
  }

  function applyView(view: ViewRow) {
    const {
      filters: next,
      groupBy: nextGroup,
      lanes: nextLanes,
      shownFields: nextShown,
    } = fromConfig(view.config);
    setFilters(next);
    setGroupBy(nextGroup);
    setLanes(nextLanes);
    setShownFields(nextShown);
    setActiveViewId(view.id);
  }

  async function saveView(name: string) {
    if (!selected) return;
    try {
      const created = await projectsApi.createView(selected.id, {
        name,
        // Clamped: the gateway (and migration 146's CHECK) accept only
        // 'list' and 'board', so saving from table/calendar/timeline sent a
        // view_type the server refused — a 422 on a working Save button. A
        // saved view stores FILTERS; the canvas it was saved from is not
        // part of what it restores, so 'list' is the honest fallback.
        view_type: mode === "board" ? "board" : "list",
        // D-PM-38 — the new view starts in the mode this member sees now.
        config: toConfig(filters, groupBy, lanes, shownFields, storedMode),
        // Above the seeded pair, so the drag handler keeps writing its order
        // into the project's original board rather than into a saved filter.
        position: SAVED_VIEW_POSITION + views.length,
      });
      setViews((current) => [...current, created]);
      setActiveViewId(created.id);
    } catch (err) {
      setError(String((err as Error).message));
    }
  }

  /**
   * WS-27ab — write what is on screen into the view that is applied.
   *
   * The same `toConfig` a create uses, so an updated view and a freshly saved
   * one are byte-identical for the same board. The returned row replaces the
   * stored one rather than being merged: the gateway's `normalise_view_config`
   * may have dropped a key it does not know, and keeping the local copy would
   * leave the bar comparing against a config the server never stored — which
   * is a dirty marker that never clears.
   */
  async function updateView(view: ViewRow) {
    try {
      const saved = await projectsApi.patchView(view.id, {
        // ⚠️ `storedMode` rides along. Before S3 `toConfig` had no slot for
        // it, so an update from a tab that held the view wiped its mode.
        config: toConfig(filters, groupBy, lanes, shownFields, storedMode),
      });
      // The PATCH reply carries no `user_state` (it is the shared row), so
      // the member's overlay is kept from the row it replaces.
      setViews((current) =>
        current.map((v) =>
          v.id === view.id ? { ...saved, user_state: v.user_state } : v
        )
      );
      setActiveViewId(saved.id);
    } catch (err) {
      setError(String((err as Error).message));
    }
  }

  async function deleteView(view: ViewRow) {
    try {
      await projectsApi.deleteView(view.id);
      setViews((current) => current.filter((v) => v.id !== view.id));
      setActiveViewId((current) => (current === view.id ? null : current));
    } catch (err) {
      setError(String((err as Error).message));
    }
  }

  /**
   * WS-27ab — editing a filter no longer DROPS the view.
   *
   * `setActiveViewId(null)` used to run here (and in the group, lane and
   * shown-field handlers), so the association died on the first keystroke and
   * there was no way to say *keep this*. The chip now stays lit, `FilterBar`
   * marks it edited from `viewDivergence`, and the row it grows offers the
   * three real answers: update, save as new, reset.
   */
  function changeFilters(next: Filters) {
    setFilters(next);
  }

  // WS-27x — same rule for the shown-fields set: it is part of a view.
  function changeShownFields(next: string[]) {
    setShownFields(next);
  }

  /**
   * D-PM-38 — the member picks a Subtasks mode.
   *
   * It goes to the MEMBER's overlay on `subtasksView`, never to the shared
   * view config: §12.9 says the member's overlay remembers it for that
   * member. So a colleague on the same view keeps their own mode, and the
   * saved view's chip does not turn "edited".
   *
   * Optimistic, then confirmed with what the server stored. A failed write
   * says why and leaves the screen in the mode the member picked, which the
   * next load corrects.
   */
  async function changeSubtasks(next: SubtaskMode) {
    const view = subtasksView;
    if (!view) {
      setLocalSubtasks(next);
      return;
    }
    const overlay = overlayWithSubtasks(view.user_state, next);
    const withOverlay = (state: Record<string, unknown>) =>
      setViews((current) =>
        current.map((v) => (v.id === view.id ? { ...v, user_state: state } : v))
      );
    withOverlay(overlay);
    try {
      const saved = await projectsApi.setViewState(view.id, overlay);
      withOverlay(saved.config);
    } catch (err) {
      setError(String((err as Error).message));
    }
  }

  // Opening a task always resolves ITS project's statuses. From the board that
  // is the set already loaded; from a deep link it may be any project the
  // member can reach, so it is fetched.
  // OP-2b — `stay` is an argument, so a failed open cannot leave it armed.
  // A My work row passes it and the panel opens OVER the My work view. A link
  // or a bell still leaves the destination for the task's board.
  const openWithStatuses = useCallback(
    // `from` is the trail behind this task. Every door but the panel's own
    // jumps leaves it out, so it starts a new trail.
    async (task: TaskRow, stay = false, from: Trail = EMPTY_TRAIL) => {
      const staying = stay && isMyWorkId(app);
      // Opened from one of the app's own destinations — the AI chat slot, most
      // often, where a card's "Open task" landed the panel beside a full-width
      // chat and never showed the project (owner report, 2026-09-23). Leave
      // the destination, select the task's project so its board shows, and
      // carry the conversation into the dock, where it comes back beside the
      // board when the task closes.
      if (app !== null && !staying) {
        const home = flatten(visibleRoots).find((e) => e.node.id === task.project_id);
        if (home) setSelected(home.node as ProjectRow);
        // Only where a dock can draw. Below 80rem, or on a phone, the dock is
        // `absent`, so docking would hide the chat and store a choice the
        // member never made (review of PR #431). There the conversation stays
        // one tap away under "AI chat".
        if (app === "ai-chat" && CHAT_LIVE && dockWide && !isMobile) {
          setChatDocked(true);
          writeChatDocked(true);
        }
        setApp(null);
      }
      setOpenTask(task);
      setTrail(arriveAt(from, task.id));
      if (selected && rootOf(task) === selected.id) {
        setPanelStatuses(statuses);
        return;
      }
      try {
        const res = await projectsApi.statuses(rootOf(task));
        setPanelStatuses(res.rows);
      } catch {
        // A panel with no status options is degraded but usable; failing to
        // open the task at all because its lanes could not be listed is not.
        setPanelStatuses([]);
      }
    },
    [selected, statuses, app, visibleRoots, dockWide, isMobile]
  );

  /**
   * Open one task by id — what a notification, and the People Center's "Open
   * work" list, both link to.
   *
   * Those links have been generating `/projects?task=<id>` since WS-28b and
   * landing on an unchanged board, because nothing here read the parameter.
   */
  /**
   * Fold the open card's tasks into `targetId`.
   *
   * ⚠️ Reloads the BOARD and not just the target. A merge changes rows the
   * page is holding in three ways at once — the sources leave the board, the
   * target's fields move, and a source's subtasks re-parent under it — and
   * patching that by hand is three chances to show something the server does
   * not agree with. The write path this file already trusts is a refetch.
   */
  async function mergeInto(targetId: string) {
    const sources = mergingTasks ?? [];
    if (!sources.length) return;
    setMergeBusy(true);
    setMergeError(null);
    try {
      await projectsApi.mergeTasks(targetId, sources);
      setMergingTasks(null);
      // The merged tasks are gone from every live surface, so a selection
      // still holding them would arm a bulk action against archived stubs.
      setPicked(new Set());
      await refreshRef.current();
      toast.show({
        variant: "success",
        title:
          sources.length === 1
            ? "Merged into the task you kept"
            : `Merged ${sources.length} tasks into the one you kept`,
      });
    } catch (err) {
      // Stays ON the card. The gateway's refusals are all things the member
      // can act on — a different project, an already-merged task — and a
      // toast over a closed card gives them nothing to act on.
      setMergeError(String((err as Error).message));
    } finally {
      setMergeBusy(false);
    }
  }

  /** Read one task by id, through a merge. The open and the Back arrow share it. */
  const fetchTask = useCallback(async (taskId: string) => {
    let task = await projectsApi.task(taskId);
    // ⚠️ Follow the merge, ONCE. A task folded into another has none of
    // its content any more, so opening the stub shows an empty panel and
    // leaves the reader to work out where everything went. The promise
    // made when merging was that the old number and any pasted link keep
    // working — this is where that promise is kept.
    //
    // One hop and not a loop: the gateway refuses a merge INTO a stub, so
    // a chain cannot be created through the product. A single hop means a
    // chain that somehow exists degrades to showing the next task rather
    // than to spinning.
    if (task.merged_into_task_id) {
      task = await projectsApi.task(task.merged_into_task_id);
    }
    return task;
  }, []);

  const openTaskById = useCallback(
    async (taskId: string, stay = false, from?: Trail) => {
      try {
        const task = await fetchTask(taskId);
        await openWithStatuses(task, stay, from);
      } catch (err) {
        setError(String((err as Error).message));
      }
    },
    [fetchTask, openWithStatuses]
  );

  // `?app=reports` opens one of the app's own destinations — the door a
  // chat card uses (WS-27bm, `ProjectToolCards`). Only a LIVE entry opens;
  // a preview slug is ignored, because the sidebar would refuse it. Since
  // WS-27bn R5f, `resolveAppLink` also sends an old `?app=analytics` to
  // Reports. Consumed after the open, like `?task=`, so the same link works
  // twice.
  const appLink = searchParams.get("app");
  // WS-64 OP-2 (§8 answer 2) — with the flag on, `/projects` with no
  // `?project=`, `?task=` or `?app=` opens Today. Decided once, at the first
  // render of the page, from the URL the member arrived on. It sets `app`, which
  // the main pane obeys over the `selected = visibleRoots[0]` default, so the
  // two cannot fight. A later click on a project clears `app` as it always did.
  const landed = useRef(false);
  useEffect(() => {
    if (landed.current) return;
    landed.current = true;
    // AH-6: the dashboard is the landing of `/projects/home`.
    if (showHome) return;
    const to = landingApp(MY_WORK_LIVE, {
      project: searchParams.get("project"),
      task: searchParams.get("task"),
      app: searchParams.get("app"),
      assignee: searchParams.get("assignee"),
      center: searchParams.get("center"),
    });
    if (to) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setApp(to);
      // OP-11: the landing opened Today, so My tasks lands on the Today chip.
      setMyTasks((v) => ({ ...v, chip: "today" }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    if (!appLink) return;
    const live = resolveAppLink(appLink, PROJECT_APP_SECTIONS);
    if (live) {
      if (live === "settings") setSettingsSeed(plainSettingsSeed);
      setApp(live);
    }
    // WS-64 OP-11 — My tasks keeps `?app=my-tasks&chip=…` in the address, so
    // a reload and a shared link open the same chip. An old list id
    // (`?app=my-today`) opens My tasks on its List with its chip.
    if (live === "my-tasks") {
      const chip = resolveAppChip(appLink, searchParams.get("chip")) ?? "all";
      const legacy = appLink.trim().toLowerCase() !== "my-tasks";
      setMyTasks((v) =>
        legacy ? { ...v, chip, mode: "list", attention: false } : v.chip === chip ? v : { ...v, chip },
        legacy,
      );
      const target = myTasksHref(searchParams.toString(), chip);
      if (legacy) router.replace(target);
      return;
    }
    // WS-64 OP-4 — `/tasks?do=capture&fill.*` arrives as `?app=my-inbox&do=capture&fill.*`.
    // `do` and `fill.*` stay in the address: the `capture` ShellJob below
    // reads them, opens the box, and takes them out (the one door). While a
    // job waits, a My work `app` stays too, so the address ends on the view
    // the box opened in: `?app=my-inbox` (OP-11 fix round, item 4).
    if (linkKeepsApp(live, searchParams)) return;
    const rest = new URLSearchParams(searchParams.toString());
    rest.delete("app");
    const qs = rest.toString();
    router.replace(qs ? `/projects?${qs}` : "/projects");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [appLink]);

  // WS-64 OP-11 — the address follows My tasks: `?app=my-tasks&chip=next`
  // while it shows, and neither key once the member leaves it. Only a move
  // AWAY from My tasks takes the keys out: on the first render `app` is not
  // yet read from the address, and the link effect above still owns it.
  //
  // OP-11 fix round, item 13: a member's chip click PUSHES, so Back and
  // Forward walk the chips. Entering or leaving My tasks replaces, as an
  // alias does, so Back never lands on a half-read address.
  const appBefore = useRef(app);
  useEffect(() => {
    const was = appBefore.current;
    appBefore.current = app;
    if (!MY_WORK_LIVE) return;
    const search = window.location.search;
    const here = `/projects${search}`;
    const target = isMyTasksApp(app)
      ? myTasksHref(search, myTasks.chip)
      : isMyTasksApp(was)
        ? withoutMyTasks(search)
        : here;
    if (target === here) return;
    const chipMove = isMyTasksApp(app) && isMyTasksApp(was) && searchParams.get("app") === "my-tasks";
    if (chipMove) router.push(target);
    else router.replace(target);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [app, myTasks.chip]);

  // The other half of item 13: Back or Forward changes `?chip=` under a
  // mounted page, and the chip follows the address. A link to a legacy id
  // is the link effect's above, so this reads only `app=my-tasks`.
  const linkChip = appLink === "my-tasks" ? asChip(searchParams.get("chip")) : null;
  useEffect(() => {
    if (!MY_WORK_LIVE || linkChip === null || !isMyTasksApp(appRef.current)) return;
    setMyTasks((v) => (v.chip === linkChip ? v : { ...v, chip: linkChip }));
  }, [linkChip]);

  // The chat's navigation (WS-27bm S6, H-164). `open_in_app` reads the row,
  // then dispatches one of these through a CUSTOM `frontend_tool` event.
  // `dispatched`: the model reaches them through that skill tool, so they
  // stay out of the prompt addendum.
  useFrontendTool({
    name: "projects.open_task",
    description: "Open a task in the Projects page.",
    dispatched: true,
    handler: async (args) => {
      const id = String(args.task_id ?? "");
      if (!/^[0-9a-f-]{36}$/i.test(id)) return "not a task id";
      await openTaskById(id);
      return "opened";
    },
  });
  useFrontendTool({
    name: "projects.open_project",
    description: "Select a space, folder or project in the Projects page.",
    dispatched: true,
    handler: (args) => {
      const id = String(args.project_id ?? "");
      const row = flatten(visibleRoots).find((e) => e.node.id === id);
      if (!row) return "not visible";
      setApp(null);
      setSelected(row.node as ProjectRow);
      return "opened";
    },
  });
  // WS-46 P11 (G22) — `show_view` changes what this page draws: the canvas,
  // a saved view, the filters and the grouping. It writes nothing, as the
  // filter bar writes nothing. `lib/chatView.ts` holds the rules.
  useFrontendTool({
    name: "projects.show_view",
    description: "Change the canvas, filters, grouping or saved view of the Projects page.",
    dispatched: true,
    handler: (args) => {
      const plan = planShowView(args);
      if (typeof plan === "string") return plan;
      const row = flatten(visibleRoots).find((e) => e.node.id === plan.projectId);
      if (!row) return "not visible";
      // A dark map has no Agents canvas to show. Refuse, as for any view that is not there.
      if (plan.mode === "agents" && !agentsOn) return "not available";
      setApp(null);
      setSelected(row.node as ProjectRow);
      if (plan.mode) {
        setAttentionFor(null);
        setChosenMode(plan.mode);
      }
      let nextGroup = groupBy;
      let nextLanes = lanes;
      if (plan.view) {
        setFilters(plan.view.filters);
        setShownFields(plan.view.shownFields);
        setActiveViewId(plan.view.id);
        nextGroup = plan.view.groupBy;
        nextLanes = plan.view.lanes;
      }
      if (plan.filters) setFilters(plan.filters);
      if (plan.groupBy) nextGroup = plan.groupBy;
      setGroupBy(nextGroup);
      setLanes(lanesAfter(nextLanes, nextGroup, plan.subGroupBy));
      return "shown";
    },
  });
  useFrontendTool({
    name: "projects.open_app",
    description: "Open a live Projects app (reports).",
    dispatched: true,
    handler: (args) => {
      // WS-27bn R5f. The one map of an app id, which sends `analytics` to
      // Reports. The `?app=` link above calls it too.
      const live = resolveAppLink(String(args.app ?? ""), PROJECT_APP_SECTIONS);
      if (!live) return "not a live app";
      setApp(live);
      return "opened";
    },
  });

  // A chat write (WS-27bm S4) announces itself once per receipt card, and
  // the board reloads the selected project so the member sees the change
  // without a click. The chat never reaches the page's state; this event
  // is the one seam.
  // WS-64 #128 — the same reload runs when the tab returns to sight or the
  // window gets focus (throttled), so a write by an MCP client or an agent
  // run in another process shows up too. `useLiveRefresh` owns the rule.
  const myWorkOpen = isMyWorkId(app);
  useLiveRefresh(() => {
    // The app's own writes invalidate the family in `api.ts`; a chat write
    // ran server-side, so this is where the same drop happens. It notifies
    // the tree and the summaries too, not only the selected board.
    invalidate(PROJECTS_CACHE);
    // My work reloads itself (`MyWorkHost`). The board reloads here, in the
    // mode the member is looking at.
    if (!myWorkOpen) void refreshRef.current();
  }, "projects");

  // `?project=<id>` selects a node (WS-27bm S6): the link `open_in_app`
  // returns for a member who is not on this page. `&view=plan` opens its Plan
  // view. Consumed after the select, like `?app=` and `?task=`, so the same
  // link works twice (`useProjectLink`).
  useProjectLink(
    searchParams.get("project"),
    searchParams.get("view"),
    visibleRoots,
    (node, canvas) => {
      setApp(null);
      setSelected(node as ProjectRow);
      if (!canvas) return;
      setAttentionFor(null);
      setAgentsOpen(false);
      setChosenMode(canvas);
    },
    () => {
      const rest = new URLSearchParams(searchParams.toString());
      rest.delete("project");
      rest.delete("view");
      const qs = rest.toString();
      router.replace(qs ? `/projects?${qs}` : "/projects");
    },
  );

  const deepLink = searchParams.get("task");
  useEffect(() => {
    // Keyed on the id alone, deliberately: `openTaskById` closes over the
    // selected project, so depending on it would reopen the task every time
    // the board reloaded — including right after somebody closed the panel.
    if (!deepLink) return;
    let live = true;
    (async () => {
      try {
        const task = await projectsApi.task(deepLink);
        if (live) {
          await openWithStatuses(task);
          // Consume the link. The effect is keyed on the id, so a second
          // click on the same chat card row (WS-27bm) would push an
          // unchanged URL and open nothing. Clearing `task` — and only
          // `task` — after the open makes the next push a change again.
          const rest = new URLSearchParams(searchParams.toString());
          rest.delete("task");
          const qs = rest.toString();
          router.replace(qs ? `/projects?${qs}` : "/projects");
        }
      } catch (err) {
        if (live) setError(String((err as Error).message));
      }
    })();
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deepLink]);

  /**
   * ── The keyboard, and what it can reach (WS-27ab item 3) ────────────────
   *
   * Everything a key sequence or the palette can do is declared in
   * `lib/commands.ts`; this is the half that only the page can supply — the
   * state each `run` moves. Keeping the two apart is what lets the shortcuts
   * sheet be *generated* rather than written: the registry knows every action
   * and its keys, and knows nothing about React.
   */
  const actions: CommandActions = useMemo(
    () => ({
      navigate: (href) => router.push(href),
      setMode: (next) => {
        // MOB-1: with My tasks open the mode command switches ITS tab. It
        // wrote the hidden project's mode before, so "List view" did nothing.
        if (isMyTasksApp(app)) {
          const tab = myTasksModeFor(next);
          if (tab) setMyTasks((v) => ({ ...v, mode: tab, attention: false }), true);
          return;
        }
        setAttentionFor(null);
        setChosenMode(next);
      },
      setPanelMode,
      clearFilters: () => setFilters(EMPTY_FILTERS),
      toggleRail: () => setRailOpen((open) => !open),
      manage: (what) => {
        // The palette acts on the SELECTED project, which is what the palette
        // has always meant. `commandCtx.hasProject` already gates every one of
        // these, so a null here is a command that was not offered.
        if (!selected) return;
        if (what === "fields") setManagingFields(selected);
        else if (what === "tags") setManagingTags(selected);
        else if (what === "statuses") setManagingStatuses(selected);
        else if (what === "lifecycle") setManagingLifecycle(selected);
        else if (what === "github") setRepoDialogFor(selected);
      },
      // Not while it is open: a re-seed remounts the pane and drops an edit.
      // A named section (PST-1, "Space default statuses") is a request to go
      // there, so it re-seeds even when the pane is open.
      openSettings: (section) => {
        if (app === "settings" && !section) return;
        openSettings(section ?? null, selected ? spaceOf(allRoots, selected).id : null);
      },
      showShortcuts: () => setShowingShortcuts(true),
      waitOnSomeone: () => {
        const id = openTaskIdRef.current;
        if (id) setWaitFor(nextWaitRequest(waitSeq, id));
      },
    }),
    [router, setPanelMode, selected, openSettings, allRoots, app],
  );

  const commandCtx: CommandContext = {
    mode: isMyTasksApp(app) ? myTasks.mode : mode,
    // SP-3a: a project offers its own canvases, so "Backlog view" shows on a
    // Sprints node only.
    modes: isMyTasksApp(app)
      ? MY_TASKS_MODES.map((entry) => entry.id)
      : selected
        ? offeredModes
        : undefined,
    agentsOn,
    githubRepo: repo.on && selectedTakesRepo,
    hasProject: Boolean(selected),
    isRoot: Boolean(selected && isTrueRoot(selected)),
    filtered: isFiltered(filters),
    panelOpen: Boolean(openTask),
    canWaitOnSomeone: waitOn,
    panelMode,
    // A phone reaches the tree through the shell drawer; there is no rail to
    // toggle, so the command is not offered rather than being a dead entry.
    canToggleRail: !isMobile,
  };

  // Anything modal is up. Sequences are suppressed under it: `g` while a
  // dialog is open must not navigate the page out from under a half-filled
  // form.
  const doomedTask =
    confirmingDelete?.kind === "one"
      ? tasks.find((t) => t.id === confirmingDelete.taskId)
      : undefined;
  const deleteCopy =
    confirmingDelete?.kind === "bulk"
      ? deleteTasksCopy(confirmingDelete.ids.length)
      : deleteTaskCopy(
          doomedTask
            ? { title: doomedTask.title, subtasks: doomedTask.subtasks?.total ?? 0 }
            : null,
        );

  const overlayOpen =
    searching ||
    Boolean(confirmingDelete) ||
    Boolean(archiving) ||
    showingShortcuts ||
    Boolean(managingFields) ||
    Boolean(managingTags) ||
    Boolean(managingStatuses) ||
    Boolean(managingLifecycle) ||
    Boolean(savingTemplateOf) ||
    Boolean(pickingUnder) ||
    Boolean(workStyleFor) ||
    Boolean(sharing) ||
    Boolean(historyOf) ||
    browsing ||
    Boolean(repoDialogFor);

  // The listener is attached ONCE and reads through this, rather than being
  // re-subscribed on every filter keystroke. Written from an effect rather
  // than during render — a ref is not a render input, and a keydown cannot
  // arrive before the commit that would have updated it.
  const live = useRef({ actions, ctx: commandCtx, overlayOpen });
  useEffect(() => {
    live.current = { actions, ctx: commandCtx, overlayOpen };
  });

  useEffect(() => {
    let pending: string[] = [];
    let timer: ReturnType<typeof setTimeout> | null = null;
    const forget = () => {
      pending = [];
      if (timer) clearTimeout(timer);
      timer = null;
    };
    function onKey(event: KeyboardEvent) {
      // ⌘K from anywhere in Projects. `preventDefault` because the browser's
      // own ⌘K is the address bar's search on some, and losing the app to it
      // is a shortcut that works once.
      if (isOpenShortcut(event)) {
        event.preventDefault();
        forget();
        setSearching(true);
        return;
      }
      if (live.current.overlayOpen) return;
      // The task card opens menus and a dialog of its own. Their keys are theirs.
      if (isInPopup(event.target as HTMLElement | null)) return;
      // Escape closes the task panel from the BOARD as well as from inside it.
      // Opening a task leaves focus on the row that was clicked (deliberately —
      // WS-27y's cursor has to keep working), so the panel's own handler never
      // sees the key. Measured in the browser: without this, Esc did nothing
      // unless you had first clicked into the panel. The panel's handler calls
      // `stopPropagation`, so when focus IS inside it this never runs and the
      // first-Escape-leaves-the-field rule survives.
      if (event.key === "Escape") {
        if (isTypingTarget(event.target as HTMLElement | null)) return;
        if (!live.current.ctx.panelOpen) return;
        event.preventDefault();
        setOpenTask(null);
        return;
      }
      if (!isSequenceKey(event)) return;
      // A bare letter and a text field are the classic collision: without
      // this, typing "go" into the quick-add box navigates away mid-word.
      if (isTypingTarget(event.target as HTMLElement | null)) return;
      const step = stepSequence(
        pending,
        event.key,
        availableCommands(live.current.ctx),
      );
      if (timer) clearTimeout(timer);
      timer = null;
      pending = step.pending;
      // A half-typed prefix is forgotten rather than waiting forever: `g`
      // pressed by accident must not turn the next `p` into a navigation
      // minutes later.
      if (pending.length > 0)
        timer = setTimeout(forget, SEQUENCE_TIMEOUT_MS);
      if (!step.claimed) return;
      event.preventDefault();
      step.command?.run(live.current.actions, live.current.ctx);
    }
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      if (timer) clearTimeout(timer);
    };
  }, []);

  /**
   * Commit the row being named IN the tree (owner directive 2026-08-31).
   *
   * The name arrives from the draft row rather than from page state: the
   * field lives on the row now, so the page has no business holding its
   * keystrokes — and a shared `newName` was what let the old detached form
   * keep a half-typed value after a cancel.
   */
  async function submitProject(name: string) {
    // One create at a time: a second press before the answer made a second node.
    if (!creating || nodeSaving.current) return;
    nodeSaving.current = true;
    setNodeBusy(true);
    setError(null);
    // Kept from the start of the create: the row can close and open again before a refusal.
    setCreating((draft) => draft && { ...draft, refused: name });
    try {
      const created = await projectsApi.createProject({
        name,
        parent_project_id: creating.parent ? creating.parent.id : null,
        // Sent only when it says something: omitted = 'project', and an old
        // gateway mid-deploy (R6) never sees a field it does not know.
        ...(creating.kind === "folder" ? { kind: "folder" } : {}),
      });
      setCreating(undefined);
      setTreeKey((k) => k + 1);
      // AH-6: the dashboard reads the summary, so it reads it again. A new
      // space opens on `/projects`, as a press on a space of the nav does.
      if (showHome) {
        invalidate(projectsKey("summary"));
        if (!creating.parent) {
          // The next mount reads the tree that carries the new space.
          invalidate(projectsKey("tree"));
          router.push(newSpaceHref(created.id));
          return;
        }
      }
      // The draft held its parent open. The new child must stay in view
      // when the draft goes, or a closed rail reads as a failed create.
      if (creating.parent) openFolds([creating.parent.id]);
      // A child is not selectable until the refreshed tree carries it, so
      // only a new root is selected here — selecting a stale row would show
      // an empty board and read as a failed create.
      if (!creating.parent) {
        setApp(null);
        setSelected(created);
      }
    } catch (err) {
      // The draft row is KEPT on failure, so the typing is not lost and the
      // refusal is visible beside the thing it refused.
      setError(String((err as Error).message));
    } finally {
      nodeSaving.current = false;
      setNodeBusy(false);
    }
  }

  async function submitTask(event: React.FormEvent) {
    event.preventDefault();
    const title = newTask.trim();
    if (!title || !selected) return;
    setNewTask("");
    setError(null);
    try {
      // Status is deliberately not sent: the API picks the project's default,
      // so the browser never has to know which lane a new task starts in.
      const created = await projectsApi.createTask({
        project_id: selected.id,
        title,
      });
      // WS-28e §6.4 — the pre-filled assignee, applied through the SAME
      // assignees PUT the panel uses. Not a create-payload field: one write
      // path for assignment, and the ordinary flow is the point.
      if (prefillAssignee) {
        await taskUndo.assignNew(created, [prefillAssignee], () => refreshRef.current());
      }
      await reloadBoard();
    } catch (err) {
      setError(String((err as Error).message));
    }
  }

  /**
   * WS-27q — a task dragged to another day.
   *
   * A plain `PATCH`, deliberately: the same validation, the same
   * `field_change` activity and the same revert as an edit typed into the
   * panel. A dedicated "move" endpoint would be a second write path, which is
   * how two paths start disagreeing about what is allowed.
   *
   * Optimistic like the board's drop, and for the same reason — a drag that
   * waits for a round trip feels broken even when it is correct. `rescheduleTo`
   * has already refused a no-op, so this never posts an activity saying a task
   * moved to where it already was.
   */
  /**
   * WS-27t — a dependency drawn on the timeline.
   *
   * The SAME endpoint the task panel's dropdown posts to, so the cycle guard,
   * the activity row and the permission check are one implementation. The
   * refusal shown is the gateway's own message — `assert_no_block_cycle`
   * explains a loop better than anything this component could invent, and a
   * second wording would be a second rule to keep in step.
   *
   * **Nothing is rescheduled (D-PM-12).** Creating the link may make the arrow
   * red; that is the whole intended effect.
   */
  /**
   * WS-27bk §9.12.4 — re-parent a node.
   *
   * ⚠️ **A move re-stamps `root_project_id` across the whole subtree**, which
   * is what scopes every task's statuses, types and counter. So this refetches
   * the tree rather than patching it in place — an optimistic edit here would
   * leave the board drawing lanes from the OLD root's status set.
   *
   * Undoable. The inverse is the parent it came from, read before the write.
   */
  async function moveNodeTo(node: ProjectRow, parentId: string | null) {
    const path = pathTo(allRoots, node.id);
    const from = path.length > 1 ? path[path.length - 2].id : null;
    setMoving(true);
    setError(null);
    try {
      await projectsApi.moveNode(node.id, parentId);
      setMovingNode(null);
      setTreeKey((k) => k + 1);
      // The node lands in view: its new parent and that parent's path open.
      if (parentId) openFolds(pathTo(allRoots, parentId).map((n) => n.id));
      undoApi.record({
        label: `moved ${node.name}`,
        undo: async () => {
          await projectsApi.moveNode(node.id, from);
          setTreeKey((k) => k + 1);
        },
        redo: async () => {
          await projectsApi.moveNode(node.id, parentId);
          setTreeKey((k) => k + 1);
        },
      });
    } catch (err) {
      // The server owns the grammar, and its refusal is the one worth
      // showing. The dialog's greying is a courtesy in front of it, never a
      // replacement. So the dialog stays OPEN on a refusal, with the reason
      // beside the board and the choice still made.
      setError(String((err as Error).message));
    } finally {
      setMoving(false);
    }
  }

  /**
   * H-8 — delete a project and everything under it. Confirmed already.
   *
   * ⚠️ **Not undoable, and deliberately not offered as such.** Every other
   * destructive act in this page records an `undoApi` entry; this one cannot,
   * because the inverse of a cascade is a restore and there is no endpoint that
   * performs one. Recording an undo that would fail is worse than recording
   * none — it tells somebody the act was reversible after it was not.
   *
   * ⚠️ **The selection may be INSIDE what was just deleted.** Clearing only
   * when the deleted row IS the selected one leaves the page holding a
   * subproject whose whole branch is gone, and every panel keyed on it then
   * reads an id the server no longer knows. So the test is ancestry, taken
   * from the tree BEFORE the refetch, while the path still exists.
   *
   * ⚠️ The open TASK panel is a second holder of a dead id and needs no test:
   * the cascade took every task under the node, so an open panel is closed
   * unconditionally.
   */
  /**
   * WS-64 OP-10 (D-OP-16) — a folder becomes a project. The tree refetches,
   * because the level of every project inside it changed. A refusal stays in
   * the dialog: the 422 names the projects that are too deep.
   */
  function openTemplatePicker(parent: ProjectRow, noun: string) {
    setPickError(null);
    setSheet(null);
    setPickingUnder({ parent, noun });
    void loadTemplates();
  }

  /** TPL-1b — save a project as a template. A refusal shows in the dialog. */
  async function saveTemplate(project: ProjectRow, name: string, description: string) {
    setSaveTemplateBusy(true);
    setSaveTemplateError(null);
    try {
      const saved = await templatesApi.save({
        project_id: project.id,
        name,
        description: description || null,
      });
      setSavingTemplateOf(null);
      void loadTemplates();
      toast.show({ variant: "success", title: `Saved the template “${saved.name}”` });
    } catch (err) {
      setSaveTemplateError(
        err instanceof ProjectsApiError
          ? refusalText(err.status, err.message)
          : refusalText(0, null),
      );
    } finally {
      setSaveTemplateBusy(false);
    }
  }

  /** TPL-1b — make a project from a template, or a blank one, under `parent`. */
  async function makeFromPicker(
    parent: ProjectRow,
    template: TemplateRow | null,
    name: string,
    startDate: string,
  ) {
    setPickBusy(true);
    setPickError(null);
    try {
      let createdName = name;
      if (template) {
        const res = await templatesApi.apply(template.id, {
          idempotency_key: newApplyKey(),
          parent_project_id: parent.id,
          name: name || null,
          start_date: startDate,
        });
        createdName = res.project.name;
        toast.show({ variant: "success", title: appliedMessage(res, parent.name) });
      } else {
        await projectsApi.createProject({ name, parent_project_id: parent.id });
        toast.show({ variant: "success", title: `Made “${createdName}”` });
      }
      setPickingUnder(null);
      setTreeKey((k) => k + 1);
      openFolds([parent.id]);
    } catch (err) {
      setPickError(
        err instanceof ProjectsApiError
          ? refusalText(err.status, err.message)
          : refusalText(0, null),
      );
    } finally {
      setPickBusy(false);
    }
  }

  async function convertNode(node: ProjectRow) {
    setConverting(true);
    setConvertError(null);
    try {
      const res = await projectsApi.convertFolder(node.id);
      setConvertingNode(null);
      setSelected((prev) => (prev && prev.id === node.id ? { ...prev, ...res } : prev));
      setTreeKey((k) => k + 1);
      toast.show({ variant: "success", title: `${node.name} is a project now` });
    } catch (err) {
      setConvertError(String((err as Error).message));
    } finally {
      setConverting(false);
    }
  }

  async function deleteNode(node: ProjectRow) {
    const selectionIsInside =
      !!selected &&
      (selected.id === node.id ||
        pathTo(allRoots, selected.id).some((row) => row.id === node.id));

    setDeleting(true);
    setDeleteError(null);
    try {
      const res = await projectsApi.deleteProject(node.id);
      setDeletingNode(null);
      if (selectionIsInside) setSelected(null);
      // The panel holds a TASK, and the cascade took every task in the
      // subtree. Clearing the selection does not close it, so the panel kept
      // a dead id and every read it made 404'd. The task-delete path already
      // does this; the project-delete path has to as well.
      setOpenTask(null);
      setTreeKey((k) => k + 1);
      // The counts come off the RESPONSE, which the server read before the
      // write. The dialog's numbers were a different read at a different
      // moment, and reporting those would be reporting the question rather
      // than the answer. `cascaded.projects` counts this project too.
      toast.show({
        variant: "success",
        title:
          res.cascaded.tasks > 0
            ? `Deleted ${node.name} — ${res.cascaded.projects} project(s) and ${res.cascaded.tasks} task(s) removed`
            : `Deleted ${node.name}`,
      });
    } catch (err) {
      // The dialog stays OPEN on a refusal, for `moveNodeTo`'s reason: the
      // choice was made and the server's answer is the one worth showing.
      // ⚠️ Into `deleteError`, NOT the page's `error` — see that state's note.
      setDeleteError(String((err as Error).message));
    } finally {
      setDeleting(false);
    }
  }

  /**
   * WS-27bl §9.13 — move the selection, with the mapping the member agreed.
   *
   * ⚠️ The server is asked a SECOND time here, and that is deliberate. The
   * card previewed a plan; this posts the destination and the overrides and
   * lets `move.py` re-resolve. A plan held in the browser can be stale by the
   * time somebody clicks — a field deleted, a status renamed — and applying a
   * remembered answer is how a value lands under a key nothing defines.
   */
  /**
   * File one task, or bring one back. Owner request, 2026-09-20.
   *
   * **Any status files.** Archive is a shelf, not an outcome — the category
   * guard went on 2026-09-21. An error can still arrive (the task moved, the
   * grant changed), so the strip still shows one.
   */
  async function setTaskArchived(
    taskId: string,
    archived: boolean,
    answer?: { includeSubtasks: boolean },
  ) {
    // D-PM-38 decision 4 (S5) — a task with subtasks asks first, in a dialog
    // whose "Include N subtasks" box is TICKED. A task without any archives
    // on the click, as before.
    const row = tasks.find((t) => t.id === taskId);
    const held = row?.subtasks?.total ?? 0;
    if (archived && !answer && held > 0) {
      setArchiveSubtasks(CASCADE_DEFAULTS.archive);
      setArchiving({ ids: [taskId], title: row?.title, subtasks: held, bulk: false });
      return;
    }
    try {
      if (!archived) {
        await projectsApi.unarchiveTask(taskId);
        await refreshRef.current();
        setTreeKey((k) => k + 1);
        // UNDO-1 — unarchive files the task again. One flag serves the toast
        // and Ctrl+Z, as in the archive path below. The toast's Undo runs
        // through the provider's gate (fix round 1, finding 6).
        let back = true;
        const refiled: UndoEntry = {
          label: `restored ${row?.title ?? "a task"} from the archive`,
          undo: async () => {
            if (!back) return;
            back = false;
            await projectsApi.archiveTask(taskId);
            await refreshRef.current();
            setTreeKey((k) => k + 1);
          },
          redo: async () => {
            if (back) return;
            back = true;
            await projectsApi.unarchiveTask(taskId);
            await refreshRef.current();
            setTreeKey((k) => k + 1);
          },
        };
        undoApi.record(refiled);
        toast.show({
          key: `projects:archive:${taskId}`,
          variant: "success",
          title: "Task restored from the archive",
          action: {
            label: "Undo",
            onClick: () =>
              void undoApi
                .undoEntry(refiled)
                .catch((err: Error) => setError(String(err.message))),
          },
        });
        return;
      }
      const include = Boolean(answer?.includeSubtasks);
      const res = await projectsApi.archiveTask(taskId, { includeSubtasks: include });
      await refreshRef.current();
      setTreeKey((k) => k + 1);
      // Undo restores EXACTLY what this archive shelved: the task and the
      // ids the gateway reported. Unarchive itself does not cascade.
      let shelved = [taskId, ...(res.subtask_ids ?? [])];
      let applied = true;
      const restore = async () => {
        if (!applied) return;
        applied = false;
        for (const id of shelved) await projectsApi.unarchiveTask(id);
        await refreshRef.current();
        setTreeKey((k) => k + 1);
      };
      const archivedEntry: UndoEntry = {
        label: `archived ${row?.title ?? "a task"}`,
        undo: restore,
        redo: async () => {
          if (applied) return;
          applied = true;
          // The redo may shelve other subtasks than the first archive did, so
          // the next Undo restores what THIS archive reported.
          const again = await projectsApi.archiveTask(taskId, { includeSubtasks: include });
          shelved = [taskId, ...(again.subtask_ids ?? [])];
          await refreshRef.current();
          setTreeKey((k) => k + 1);
        },
      };
      undoApi.record(archivedEntry);
      toast.show({
        key: `projects:archive:${taskId}`,
        variant: "success",
        title: archiveReceipt(res.subtasks_archived ?? 0),
        action: {
          label: "Undo",
          onClick: () =>
            void undoApi
              .undoEntry(archivedEntry)
              .catch((err: Error) => setError(String(err.message))),
        },
      });
    } catch (err) {
      setError(String((err as Error).message));
    }
  }

  /**
   * Delete one task for good.
   *
   * ⚠️ **The subtask sentence is not decoration.** Deleting a parent PROMOTES
   * its children ONE level, to the deleted task's own parent (D-PM-38,
   * `core.lift_subtasks_to_grandparent`). Before 2026-09-26 the FK's SET NULL
   * made them top-level, so "moved up a level" was false for a subtask of a
   * subtask. Somebody who expects a cascade would otherwise delete a parent to
   * be rid of a subtree and find the subtree still there, or, worse, hesitate
   * to delete anything because they cannot tell which it does. The words
   * are `deleteTaskCopy`'s, drawn by the shared `ConfirmDialog`.
   *
   * Without `confirmed` this only opens the dialog. Its confirm calls back.
   */
  async function deleteTaskById(
    taskId: string,
    confirmed = false,
    deleteSubtaskIds: string[] = [],
    deleteAllSubtasks = false,
  ) {
    if (!confirmed) {
      setConfirmingDelete({ kind: "one", taskId });
      return;
    }
    try {
      const done = await projectsApi.deleteTask(taskId, { deleteSubtaskIds, deleteAllSubtasks });
      await refreshRef.current();
      setTreeKey((k) => k + 1);
      // The words come from the route's own counts (D-OP-10), so what the
      // member was told in the dialog and what happened are one number.
      toast.show({ variant: "success", title: afterDeleteTitle(done.cascaded) });
    } catch (err) {
      setError(String((err as Error).message));
    }
  }

  async function moveTasksTo(
    destinationId: string,
    statusMap: Record<string, string>,
    acceptedDrops: string[] | null,
    includeSubtasks = false,
  ) {
    const ids = movingTasks ?? [];
    // UNDO-1 — each task as it was before, for the way home and its checks.
    const homes = tasks.filter((t) => ids.includes(t.id));
    setMovingTasksBusy(true);
    setMoveTasksError(null);
    try {
      const res = await projectsApi.moveTasks({
        task_ids: [...ids],
        destination_project_id: destinationId,
        status_map: statusMap,
        accept_drops: acceptedDrops !== null,
        // What the card actually SHOWED as dropping. The server answers 409
        // if the destination changed and the real loss is now larger.
        ...(acceptedDrops ? { accepted_drops: acceptedDrops } : {}),
        // D-PM-38 decision 4 — the dialog's box, ticked by default.
        ...(includeSubtasks ? { include_subtasks: true } : {}),
      });
      setMovingTasks(null);
      setPicked(new Set());
      setAnchor(null);
      // The tasks are in another project now, so this board's list is wrong
      // and so is the tree's count. Refetch rather than patch in place.
      //
      // ⚠️ BOTH. `setTreeKey` re-reads the TREE, and nothing else. The board's
      // rows come from `loadProject`, so bumping the key alone left the moved
      // cards sitting on the board they had just left.
      setTreeKey((k) => k + 1);
      await refreshRef.current();
      // WS-64 #11 — in My work nothing is selected, so the line above read no
      // list. Read the task store again, and point an open panel at the moved
      // task in its new project (its statuses are the new project's).
      const follow = moveFollowUp({
        myWork: isMyWorkId(app),
        openTaskId: openTask?.id ?? null,
        movedIds: ids,
      });
      if (follow.reloadMyWork && isMyTasksApp(app)) {
        // OP-11 — My tasks reads the board endpoints, never the store.
        setMyTasksVersion((v) => v + 1);
      } else if (follow.reloadMyWork) {
        const store = useTaskStore.getState();
        void store.reloadItems().then(() => {
          if (useTaskStore.getState().selectedView === "done") void store.loadDone();
        });
      }
      // The same task again, so the panel keeps its Back trail (task 7022).
      if (follow.reopenTaskId) void openTaskById(follow.reopenTaskId, isMyWorkId(app), trail);
      // "Moved 4 tasks to Website relaunch" — the subtasks the move took
      // along are counted, from the server's answer.
      const moved = moveReceipt(
        res.moved,
        res.subtasks_moved ?? 0,
        projectName(res.destination_project_id ?? destinationId),
      );
      // UNDO-1 (fix round 1, finding 3) — offered only when the way home
      // restores each task exactly: no subtask went along, no value dropped,
      // and each task kept its space, number, type and done date. Otherwise
      // the toast says why, and what to do instead.
      const after: Record<string, MovedRow | null> = {};
      if (res.dropped_fields.length === 0 && !(res.subtask_ids?.length ?? res.subtasks_moved)) {
        const movedIds = res.task_ids ?? ids;
        const rows = await Promise.all(
          movedIds.map((id) => projectsApi.task(id).catch(() => null)),
        );
        movedIds.forEach((id, i) => (after[id] = rows[i]));
      }
      const way = moveUndoPlan(ids, homes, after, res);
      let movedBack: UndoEntry | undefined;
      if (way.ok && way.calls.length > 0) {
        const sendHome = async () => {
          for (const call of way.calls) {
            await projectsApi.moveTasks({
              task_ids: call.taskIds,
              destination_project_id: call.projectId,
              status_map: call.statusMap,
              accept_drops: true,
            });
          }
          setTreeKey((k) => k + 1);
          await refreshRef.current();
        };
        let moved_ = true;
        movedBack = {
          label: `moved ${homes.length === 1 ? homes[0].title : `${homes.length} tasks`}`,
          undo: async () => {
            if (!moved_) return;
            moved_ = false;
            await sendHome();
          },
          redo: async () => {
            if (moved_) return;
            moved_ = true;
            // No subtask went along the first time (the plan's rule), so the
            // replay takes none either.
            await projectsApi.moveTasks({
              task_ids: [...(res.task_ids ?? ids)],
              destination_project_id: destinationId,
              status_map: statusMap,
              accept_drops: true,
            });
            setTreeKey((k) => k + 1);
            await refreshRef.current();
          },
        };
        undoApi.record(movedBack);
      }
      // The toast's Undo runs through the provider's gate, as Ctrl+Z does
      // (fix round 1, finding 6).
      const entry = movedBack;
      toast.show({
        variant: "success",
        title:
          res.dropped_fields.length > 0
            ? `${moved} — dropped ${res.dropped_fields.join(", ")}`
            : moved,
        ...(way.ok ? {} : { description: way.reason }),
        ...(entry
          ? {
              action: {
                label: "Undo",
                onClick: () =>
                  void undoApi
                    .undoEntry(entry)
                    .catch((err: Error) => setError(String(err.message))),
              },
            }
          : {}),
      });
    } catch (err) {
      // Stays OPEN on a refusal, and the message renders IN the card: the
      // page's error strip sits under the modal backdrop.
      setMoveTasksError(String((err as Error).message));
    } finally {
      setMovingTasksBusy(false);
    }
  }

  /**
   * WS-27bk §9.12.4 slice 2 — a completed drag in the rail.
   *
   * ⚠️ **The planner decides, and it already refused the illegal ones.** A
   * target the grammar rejects never became a drop target, so a refusal here
   * is a race — the tree changed under the drag — and it is shown rather than
   * swallowed.
   *
   * `null` means the drop changed nothing. Writing it would cost an activity
   * row and a refetch to put a node back where it already was.
   */
  async function dropNode(
    movingId: string,
    target: TreeDropTarget,
    drawn: readonly ProjectRow[],
  ) {
    const planned = planTreeDrop(
      roots, movingId, inFullTree(roots, drawn, movingId, target),
    );
    if (planned === null) return;
    if ("refusal" in planned) {
      setError(planned.refusal);
      return;
    }
    const path = pathTo(roots, movingId);
    const node = path[path.length - 1];
    const from = path.length > 1 ? path[path.length - 2].id : null;
    const previous =
      typeof node?.position === "number" ? node.position : undefined;

    setError(null);
    try {
      /**
       * ⚠️ THE SPREAD FIRST, and every row of it.
       *
       * A sibling set that has never been ordered carries `null` on every
       * row, and a midpoint needs numbers. `planTreeDrop` hands back the
       * whole re-spread when that happens — once per set, never again — and
       * every row of it must land before the move, or the order the user
       * just chose is measured against positions that do not exist yet.
       */
      if (planned.spread) {
        for (const row of planned.spread) {
          if (row.id === movingId) continue;
          await projectsApi.moveNode(row.id, planned.plan.parentId, row.position);
        }
      }
      await projectsApi.moveNode(
        movingId,
        planned.plan.parentId,
        planned.plan.position,
      );
      // The dropped node lands in view, as a "Move to…" does.
      const into = planned.plan.parentId;
      if (into) openFolds(pathTo(roots, into).map((n) => n.id));
      setTreeKey((k) => k + 1);
      undoApi.record({
        label: `moved ${node?.name ?? "a project"}`,
        undo: async () => {
          await projectsApi.moveNode(movingId, from, previous);
          setTreeKey((k) => k + 1);
        },
        redo: async () => {
          await projectsApi.moveNode(
            movingId,
            planned.plan.parentId,
            planned.plan.position,
          );
          setTreeKey((k) => k + 1);
        },
      });
    } catch (err) {
      setError(String((err as Error).message));
      // The tree on screen still shows the drag's optimistic nothing — this
      // page never moves a row locally — so a refetch is what puts it back in
      // step with a write that did not land.
      setTreeKey((k) => k + 1);
    }
  }

  /**
   * ── The two halves of a dependency, WITHOUT the undo bookkeeping ────────
   *
   * Bare on purpose. An undo step that called the recording version would push
   * a NEW entry onto the stack while running off it, so one Ctrl+Z would leave
   * the stack longer than it started. Both throw, because `undoApi` needs the
   * rejection to put a failed step back rather than skip silently past it.
   */
  async function createBlockLink(blockerId: string, blockedId: string) {
    const created = await projectsApi.createLink(blockerId, blockedId, "blocks");
    await refreshRef.current();
    return created.id;
  }

  /**
   * `DELETE /tasks/{taskId}/links/{linkId}` takes EITHER end — the handler
   * matches `source_task_id = :tid OR target_task_id = :tid`, and says in its
   * own comment that the caller may be either. So the id here is a visibility
   * check rather than a direction: the caller must be able to reach the task
   * they name, and the link must touch it.
   *
   * The blocker's id travels because the timeline has it in hand. Nothing
   * breaks if a future caller passes the blocked end.
   */
  async function dropLink(blockerId: string, linkId: string) {
    await projectsApi.deleteLink(blockerId, linkId);
    await refreshRef.current();
  }

  async function linkTasks(blockerId: string, blockedId: string) {
    try {
      const id = await createBlockLink(blockerId, blockedId);
      recordLinkHistory("linked two tasks", blockerId, blockedId, id, "created");
    } catch (err) {
      setError(String((err as Error).message));
    }
  }

  /** Remove a dependency — WS-27bk §9.12.5. */
  async function unlinkTasks(blockerId: string, linkId: string) {
    const edge = month.links.find((link) => link.id === linkId);
    if (!edge) return;
    try {
      await dropLink(blockerId, linkId);
      recordLinkHistory(
        "removed a dependency",
        edge.blocker_id,
        edge.blocked_id,
        linkId,
        "deleted",
      );
    } catch (err) {
      setError(String((err as Error).message));
    }
  }

  /**
   * One undo entry for both directions, because they share the trap.
   *
   * ⚠️ **THE LINK'S ID MOVES.** Re-creating a dependency writes a NEW row with
   * a new id, so an entry that captured the original id points at nothing the
   * second time round — undo, redo, undo, and the third step 404s. The live id
   * is therefore held in a mutable cell that each re-create rewrites.
   *
   * A pair of task ids would not do instead. The route needs the LINK id, and
   * two tasks can legitimately carry more than one link between them.
   */
  function recordLinkHistory(
    label: string,
    blockerId: string,
    blockedId: string,
    id: string,
    did: "created" | "deleted",
  ) {
    let live = id;
    const remake = async () => {
      live = await createBlockLink(blockerId, blockedId);
    };
    const remove = () => dropLink(blockerId, live);
    undoApi.record({
      label,
      undo: did === "created" ? remove : remake,
      redo: did === "created" ? remake : remove,
    });
  }

  /**
   * Re-apply a patch and refresh — the body of every undo and redo step.
   *
   * Errors are THROWN rather than swallowed into `setError`, because the undo
   * provider needs the rejection: it puts the step back on the stack so the
   * next Ctrl+Z retries instead of skipping silently past a revert that never
   * landed.
   *
   * The refresh goes through a ref rather than the captured `loadMonth`. These
   * closures can outlive several renders, and a captured one would refetch with
   * whatever window and filters were live when the drag happened.
   */
  async function rewriteTask(
    taskId: string,
    patch: Record<string, unknown>
  ): Promise<void> {
    await projectsApi.patchTask(taskId, patch);
    await refreshRef.current();
  }

  /** The window a date patch needs, or the one we already have. */
  function grownWindow(
    current: TimelineWindow,
    patch: Record<string, string | null>
  ): TimelineWindow {
    let next = current;
    if (patch.start_date) next = windowIncluding(next, patch.start_date);
    if (patch.due_at) next = windowIncluding(next, dayKey(new Date(patch.due_at)));
    return next;
  }

  async function moveTask(task: TaskRow, patch: Record<string, string | null>) {
    setMonth((current) => ({
      ...current,
      rows: current.rows.map((t) => (t.id === task.id ? { ...t, ...patch } : t)),
    }));
    try {
      await projectsApi.patchTask(task.id, patch);
      // Undoable from here on. Recorded only on SUCCESS — a stack entry for a
      // write the server refused would offer to revert a change that never
      // happened. The inverse is captured from the row as it was BEFORE the
      // optimistic edit above, which is why `task` is read and not `month`.
      undoApi.record({
        label: `rescheduled ${task.title}`,
        undo: () => rewriteTask(task.id, inversePatch(task, patch)),
        redo: () => rewriteTask(task.id, patch),
      });
    } catch (err) {
      setError(String((err as Error).message));
    }
    // The timeline's window follows what you schedule. Drag a bar past the
    // window's edge and the next fetch would not return it, so the row
    // disappears for having been moved somewhere the last fetch did not cover.
    // Widening first means the reload includes it.
    if (mode === "timeline") {
      const widened = grownWindow(timeWindow, patch);
      if (widened !== timeWindow) {
        // `loadMonth` is keyed on the window, so setting it IS the reload.
        // Calling both would fire two fetches and let the stale one win.
        setTimeWindow(widened);
        return;
      }
    }
    // Reloaded either way: on success to pick up anything the server derived,
    // on failure to replace the optimistic move with the truth.
    await loadMonth();
  }

  async function handleDrop(
    task: TaskRow,
    writes: ReturnType<typeof planDrop>,
    patch: Record<string, string | number | null> | null
  ) {
    // Optimistic: the card moves now and the truth arrives on reload. A drag
    // that waits for a round trip feels broken even when it is correct. The
    // WHOLE patch applies — a lane-cell drop moves two axes at once (WS-27y).
    // D-PM-38 decision 2 (S5) — a move INTO a Done lane of a parent with open
    // subtasks asks first: the tick, the status menu and a drag all arrive
    // here. The hook writes the status itself, with the member's answer, and
    // the drop's order write still follows.
    const status = patch && typeof patch.status_id === "string" ? patch.status_id : null;
    if (status && Object.keys(patch ?? {}).length === 1) {
      try {
        // The drop's slot is written ONCE, before the first reload, so the
        // board redraws the card where it was dropped (review of #493).
        let placed = writes.length === 0;
        const asked = await subtaskComplete.changeStatus(task, status, statuses, async () => {
          if (!placed) {
            placed = true;
            const board = await dropBoardView(task, selected?.id ?? null, projectsApi.views);
            if (board) await projectsApi.setPositions(board.id, writes);
          }
          // The Undo of the hook runs this reload too.
          await afterDropRef.current();
        });
        if (asked) return;
      } catch (err) {
        // The reload clears the error line first, so the reason comes after it.
        await reloadBoard();
        setError(String((err as Error).message));
        return;
      }
    }
    // D-PM-38 — `optimisticDrop` moves the DRAGGED task only. A subtask
    // dropped in a lane does not take its parent or its siblings with it.
    if (patch) {
      setTasks((current) => optimisticDrop(current, task.id, patch));
    }
    try {
      if (patch) {
        const fresh = await projectsApi.patchTask(task.id, patch);
        // UNDO-1 — a plain status change (reopen included) or any other drop
        // field can be taken back. The slot write below is not undone.
        taskUndo.edited(task, patch, fresh, {
          label: `moved ${task.title}`,
          receipt: status
            ? `Moved to ${statuses.find((s) => s.id === status)?.name ?? "a new lane"}`
            : "Task moved",
          after: () => afterDropRef.current(),
        });
      }
      const board = await dropBoardView(task, selected?.id ?? null, projectsApi.views);
      if (board) await projectsApi.setPositions(board.id, writes);
      await reloadBoard();
    } catch (err) {
      await reloadBoard();
      setError(String((err as Error).message));
    }
  }

  /** Every visible node, for the chat's focus picker (`lib/chatScope.ts`). */
  const chatScopes = useMemo(
    () =>
      flatten(visibleRoots)
        // WS-64: a filed node is not offered as a scope. The one the member
        // has open stays, so its own chat still finds its focus.
        .filter((e) => !(e.node as ProjectRow).archived_at || e.node.id === selected?.id)
        .map((e) => ({
        id: e.node.id,
        name: e.node.name,
        level: levelOf(visibleRoots, e.node.id),
        depth: e.depth,
        archived: Boolean((e.node as ProjectRow).archived_at),
      })),
    [visibleRoots, selected?.id],
  );

  // WS-27bm S8 visual review — may a document open in the side panel beside
  // the board? The row holds the tree, the panel, the board and the dock, and
  // the board keeps BOARD_MIN_REM (`lib/sidePanelFit.ts`). Measured, not
  // assumed: the tree, the dock and the root font size all move with the
  // member's density. Hooks run before the loading return below.
  const rowRef = useRef<HTMLDivElement>(null);
  const navRef = useRef<HTMLElement>(null);
  const dockRef = useRef<HTMLElement>(null);
  const [panelFits, setPanelFits] = useState(true);
  useEffect(() => {
    const row = rowRef.current;
    if (!row || typeof ResizeObserver === "undefined") return;
    const measure = () => {
      const dock = dockRef.current;
      const remPx =
        parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
      setPanelFits(
        sidePanelFits({
          rowWidth: row.clientWidth,
          navWidth: navRef.current?.offsetWidth ?? 0,
          dockWidth: dock && !dock.hidden ? dock.offsetWidth : 0,
          panelWidth: getSidePanelState().width,
          boardMinPx: BOARD_MIN_REM * remPx,
        }),
      );
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(row);
    if (navRef.current) observer.observe(navRef.current);
    if (dockRef.current) observer.observe(dockRef.current);
    const unsubscribe = subscribeSidePanel(measure);
    return () => {
      observer.disconnect();
      unsubscribe();
    };
  }, [loading, railOpen, chatDocked, app]);

  // D99: the page tells the one assistant where the member is. It runs
  // before the early return below, so the hook order never changes.
  const assistantFacts = useMemo(
    () =>
      ONE_ASSISTANT
        ? projectsAssistantFacts({
            node: selected
              ? {
                  id: selected.id,
                  name: displayNodeName(selected),
                  level: assistantLevel(selectedLevel, selected),
                  archived: Boolean(selected.archived_at),
                  personal: isPersonalNode(selected),
                }
              : null,
            // OP-11 — on My tasks the facts name its own tab and chip.
            view: isMyTasksApp(app) ? (myTasks.attention ? "Needs attention" : myTasks.mode) : mode,
            app,
            chip: isMyTasksApp(app) ? myTasks.chip : null,
            filterSummary: isMyTasksApp(app) ? undefined : describeFilters(filters),
            openTask: openTask ? { id: openTask.id, title: openTask.title, number: openTask.task_number ?? null } : null,
            selectedTaskIds: Array.from(picked),
          })
        : null,
    [selected, selectedLevel, mode, app, filters, openTask, picked, myTasks],
  );
  useAssistantFacts(assistantFacts);
  // The box of New > Task closes when the view under it changes, and it never
  // shows on an archived project.
  const composeView = `${selected?.id}|${app}|${mode}|${agentsOpen}`;
  const composeNow = archiveBarNow || composeAt === null ? null
    : composeAt === "new" ? composeView
    : composeAt === composeView ? composeAt : null;
  if (composeNow !== composeAt) {
    setComposeAt(composeNow);
    if (composeNow === null) setNewTask("");
  }
  const composing = composeNow !== null;
  const closeComposer = () => {
    setComposeAt(null);
    setNewTask("");
    // Focus returns to the button that opened the box.
    document.querySelector<HTMLElement>("[data-new-menu]")?.focus();
  };
  /** An archived project takes no write. */
  const planActs = planOn && !archiveBarNow;
  /** Read each screen again after a plan write or its undo. The undo can land
   *  on another view, so the ref holds what is on screen now. */
  const planChangedRef = useRef<() => void>(() => {});
  planChangedRef.current = () => {
    if (isMyTasksApp(app)) setMyTasksVersion((v) => v + 1);
    else if (isMyWorkId(app)) void useTaskStore.getState().reloadItems();
    else void refreshRef.current();
    setTreeKey((k) => k + 1);
    setPlanNonce((n) => n + 1);
  };
  const planChanged = useCallback(() => planChangedRef.current(), []);
  /** WS-39 EM-7: the drag of a card between milestone groups. */
  const moveToMilestone = useMilestoneMove(milestoneRead, setTasks, reloadBoard, planChanged, {
    statuses,
    ask: subtaskComplete.ask,
  });

  if (loading) return renderState("loading", LOADING_COPY, "page");

  // ── The parts both layouts render ────────────────────────────────────────
  // Built once here rather than twice in the two branches below: a phone and a
  // desktop showing two different apps is how "responsive" turns into two
  // codebases. What genuinely differs is chrome — a rail versus a drawer, a
  // docked panel versus a full-screen one — and only that is written twice.

  /**
   * The draft handed to the tree, which draws it AS A ROW at the position
   * the new node will occupy (owner directive 2026-08-31).
   *
   * ⚠️ There used to be a `projectForm` here — a detached input pinned
   * above the tree, saying "New folder in Firmware" because it sat four
   * rows away from Firmware and had to name the parent in words. The row
   * knows its own parent by being indented under it, so the sentence is
   * unnecessary, and the field belongs where the thing will be.
   */
  const treeDraft = creating
    ? {
        parentId: creating.parent?.id ?? null,
        kind: creating.kind,
        label: creating.label,
        level: creating.level,
        name: creating.name,
        suggested: creating.suggested,
        refused: creating.refused,
        opened: creating.opened,
        busy: nodeBusy,
      }
    : null;

  /** What the *selected project* offers — the action half of the old header.
   *  `compact` drops the labels for the phone's title row; the set is the same
   *  on both, so nothing is quietly unreachable on a phone. */
  /**
   * The header's action cluster — ONE overflow menu (owner ask 2026-08-31).
   *
   * Plane's header keeps management out of the view chrome entirely: its
   * topbar is breadcrumb, layout switcher, filters, display, one primary
   * action — Fields/Tags/Lifecycle-style dialogs live behind menus and
   * settings (`apps/web/core/components/issues/header.tsx` at effd0c5 is
   * the pattern). Three always-visible ghost buttons beside the view
   * switcher were the junk drawer that rule exists to prevent. All three
   * remain one palette command away (`project.fields` / `project.tags` /
   * `project.lifecycle`).
   *
   * ⚠️ The "Import from ClickUp" action was REMOVED 2026-08-24 (D52, board
   * WS-39 S1). Metorite is the system of record — nothing to import from.
   */
  const projectActions = (compact: boolean) =>
    // OP-11 fix round, item 12: My tasks is not the selected project. It
    // offers its own undo scope, and only while a step can be undone.
    isMyTasksApp(app) ? (
      <UndoControls hideWhenIdle />
    ) : selected ? (
      <>
      {planOn && !archiveBarNow && nodeKind(selected) !== "folder" && !dashboardOnly && !noProjectChrome ? (
        <NewMenu
          compact={compact}
          onTask={() => {
            setAttentionFor(null);
            setAgentsOpen(false);
            setComposeAt("new");
            // A second "Task" finds the box open, so the caret goes to it.
            requestAnimationFrame(() => composerRef.current?.focus());
          }}
          onMilestone={() => setNewMilestone({ projectId: selected.id, initial: [] })}
          onMira={ONE_ASSISTANT ? () => askMira(selected) : undefined}
        />
      ) : null}
      {/* Undo/redo sits with the VIEW ACTIONS, not in the filter bar: it acts
          on the project, not on what is on screen, and the filter bar is
          where you narrow rather than where you change things. Beside the
          overflow menu it is the first thing to hand after a drag. */}
      <UndoControls />
      <div ref={manageRef} className="relative">
        <Button
          variant="ghost"
          size={compact ? "icon-sm" : "sm"}
          icon="MoreHorizontal"
          aria-label="Manage this project"
          aria-expanded={manageOpen}
          title="Custom fields, tags and lifecycle"
          onClick={() => setManageOpen((open) => !open)}
        />
        {manageOpen ? (
          <div
            className="absolute right-0 z-20 mt-1 w-48 rounded-lg border border-border bg-popover p-1 shadow-md"
            role="menu"
            onKeyDown={(e) => {
              if (e.key === "Escape") setManageOpen(false);
            }}
          >
            {/* PJM-2: the narrow header has no room for the Share button. */}
            {compact && shareTarget ? (
              <button
                type="button"
                role="menuitem"
                className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs text-foreground hover:bg-muted"
                onClick={() => {
                  setManageOpen(false);
                  setSharing(shareTarget);
                }}
              >
                <Icon name="Users" className="h-3.5 w-3.5 text-muted-foreground" />
                Share
              </button>
            ) : null}
            {/* WS-27bk §9.12.2(b). First, because it is the one item about
                YOU rather than about the project's configuration — and the
                only one a member reaches repeatedly.

                ⚠️ Watching a project is NOT watching its tasks. The server
                resolves the ancestor chain per notification, so a task added
                tomorrow is covered by a subscription taken today. */}
            <button
              type="button"
              role="menuitem"
              disabled={projectWatch === null}
              className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs text-foreground hover:bg-muted disabled:opacity-50"
              onClick={() => {
                setManageOpen(false);
                void toggleProjectWatch();
              }}
            >
              <Icon
                name={projectWatch?.watching ? "BellOff" : "Bell"}
                className="h-3.5 w-3.5 text-muted-foreground"
              />
              {projectWatch === null
                ? "Watch project"
                : projectWatch.watching
                  ? "Stop watching"
                  : projectWatch.inherited
                    ? "Watch directly"
                    : "Watch project"}
            </button>
            {/* An inherited subscription is stated, never implied by a
                disabled control: the member is already hearing about this
                project, and only a parent explains why. */}
            {projectWatch?.inherited && !projectWatch.watching ? (
              <p className="px-2 pb-1 text-[11px] leading-snug text-muted-foreground">
                You already follow this through a parent project.
              </p>
            ) : null}
            <div className="my-1 h-px bg-border" role="separator" />
            <button
              type="button"
              role="menuitem"
              className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs text-foreground hover:bg-muted"
              onClick={() => {
                setManageOpen(false);
                setManagingFields(selected);
              }}
            >
              <Icon name="SlidersHorizontal" className="h-3.5 w-3.5 text-muted-foreground" />
              Custom fields
            </button>
            {/* Statuses leads the vocabularies: it is the one whose category
                half drives the roll-up, completion, and what /tasks shows. */}
            <button
              type="button"
              role="menuitem"
              className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs text-foreground hover:bg-muted"
              onClick={() => {
                setManageOpen(false);
                setManagingStatuses(selected);
              }}
            >
              <Icon name="Columns3" className="h-3.5 w-3.5 text-muted-foreground" />
              Statuses
            </button>
            <button
              type="button"
              role="menuitem"
              className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs text-foreground hover:bg-muted"
              onClick={() => {
                setManageOpen(false);
                setManagingTags(selected);
              }}
            >
              <Icon name="Tag" className="h-3.5 w-3.5 text-muted-foreground" />
              Tags
            </button>
            {isTrueRoot(selected) ? (
              <button
                type="button"
                role="menuitem"
                className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs text-foreground hover:bg-muted"
                onClick={() => {
                  setManageOpen(false);
                  setManagingLifecycle(selected);
                }}
              >
                <Icon name="Archive" className="h-3.5 w-3.5 text-muted-foreground" />
                Lifecycle policy
              </button>
            ) : null}
            {/* WS-39 SP-3a — the work style of this node: any level. Only
                while the org holds PROJECTS_SPRINTS_ORGS (`stylePickerOffered`). */}
            {pickerOn ? (
              <button
                type="button"
                role="menuitem"
                className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs text-foreground hover:bg-muted"
                onClick={() => {
                  setManageOpen(false);
                  setWorkStyleFor(selected);
                }}
              >
                <Icon name="Workflow" className="h-3.5 w-3.5 text-muted-foreground" />
                {WORK_STYLE_LABEL}
              </button>
            ) : null}
            {/* SF-7a: dark means absent. A company project or sub-project only. */}
            {repo.on && selected && takesRepo(selectedLevel, selected) ? (
              <button
                type="button"
                role="menuitem"
                className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs text-foreground hover:bg-muted"
                onClick={() => {
                  setManageOpen(false);
                  setRepoDialogFor(selected);
                }}
              >
                <Icon name="GitBranch" className="h-3.5 w-3.5 text-muted-foreground" />
                {GITHUB_REPO_LABEL}
              </button>
            ) : null}
            <div className="my-1 h-px bg-border" role="separator" />
            <button
              type="button"
              role="menuitem"
              className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs text-foreground hover:bg-muted"
              onClick={() => {
                setManageOpen(false);
                openSettings("general", spaceOf(allRoots, selected).id);
              }}
            >
              <Icon name="Settings" className="h-3.5 w-3.5 text-muted-foreground" />
              All settings for this space
            </button>
          </div>
        ) : null}
      </div>
      </>
    ) : null;

  const title = app
    ? PROJECT_APP_SECTIONS.flatMap((s) => s.items).find((i) => i.id === app)
        ?.label ?? "Projects"
    : selected
      ? displayNodeName(selected)
      : "No project selected";
  // OP-12b — the private space says what it is under its title.
  const selectedIsPersonalRoot = !app && selected != null && isPersonalRoot(selected);
  // A parent project says what it is AGGREGATING (owner directive
  // 2026-08-31: *"when a project contains sub-projects, selecting the
  // project will aggregate the sub-project data into the project view"*).
  // The views already include the subtree — this is the line that tells the
  // reader those numbers are not this project's alone, which is otherwise
  // an invisible difference between two identical-looking boards.
  // HDR-1: the fact that ends the summary line. It reads "3 sub-projects".
  const aggregateNote =
    selectedLevel === "project" && (summary?.children?.length ?? 0) > 0
      ? `${summary!.projects} sub-project${summary!.projects === 1 ? "" : "s"}`
      : null;

  // HDR-1: an app and the private space give a fixed note. A project gives
  // its description, which the header cuts to one plain line and offers in full.
  const fixedNote = app
    ? PROJECT_APP_SECTIONS.flatMap((s) => s.items).find((i) => i.id === app)
        ?.note ?? null
    : selectedIsPersonalRoot
      ? PERSONAL_SPACE_NOTE
      : null;
  const headerDescription = app || selectedIsPersonalRoot ? null : selected?.description ?? null;
  const headerSummary = projectSummary(headerDescription);
  // The place before the title: the space of a project, the project of a sub-project.
  const headerPath = app || !selected ? [] : pathTo(visibleRoots, selected.id);
  const headerParent =
    headerPath.length > 1 ? (headerPath[headerPath.length - 2] as ProjectRow) : null;

  /**
   * WS-27am — which canvas is on screen, in the user's words. It labels the
   * error boundary's fallback, so a failure says *which* view stopped rendering
   * rather than "Projects broke".
   */
  const canvasLabel = !selected ? "Projects" : mode;

  /**
   * …and its identity, which is what actually makes the boundary recoverable.
   *
   * A boundary keyed on nothing stays broken until somebody presses Retry —
   * including after the user has already navigated to data that is fine. Keying
   * it by layout AND project means the two escapes the fallback's own copy
   * offers ("switch view or pick another project") really do clear it, because
   * either one mounts a boundary React has never seen.
   */
  const canvasKey = `${selected?.id ?? "none"}:${canvasLabel}`;

  // WS-64 OP-1 — the compact chrome. Off by default: the page then draws the old
  // filter row, the old strip and the old banner, exactly as before.
  const compactChrome = compactChromeEnabled();
  // WS-64 OP-12: the lens and the project actions. With the compact chrome they
  // sit at the right of the title line, and the tab row owns the line below.
  /** WS-64 PJM-2 — Share, on a space too, which has no other header tool. */
  const shareTool =
    // The dialog of another row reads that row, so these faces are not its.
    shareTarget && (!sharing || sharing.id === shareTarget.id) && canShare(members.read) ? (
      <ShareButton
        read={members.read as MembersRead}
        // The title line of a space is no size container, and it has room.
        compact={compactChrome && !dashboardOnly}
        onOpen={() => setSharing(shareTarget)}
      />
    ) : null;
  /** WS-39 EM-3: the New menu's "Set it up with Mira". The draft waits in the
   *  box. Nothing sends until the member does. */
  const askMira = (node: ProjectRow) =>
    openAssistant({ draft: miraDraft(displayNodeName(node)), fresh: true });
  /** WS-39 EM-7: what the canvases read about milestones. */
  const milestoneView: MilestoneView = {
    ...milestoneRead,
    more: taskTotal !== null && tasks.length < taskTotal,
    open: (id) => void openTaskById(id),
    move: moveToMilestone,
  };
  /** My tasks has no milestone headers, only the chip of a card. */
  const myTasksMilestones: MilestoneView = {
    ...milestoneRead,
    on: planOn,
    heads: [],
    ids: new Set(),
    isMilestone: () => false,
    error: null,
    open: (id) => void openTaskById(id, true),
    move: moveToMilestone,
  };
  /** The picked tasks, from the rows on screen, for "Put in a milestone". */
  const putInMilestone = (ids: readonly string[], from?: ReturnTo) => {
    const wanted = new Set(ids);
    const rows = [...tasks, ...(openTask ? [openTask] : [])];
    const found = rows.filter((t, i) => wanted.has(t.id) && rows.findIndex((r) => r.id === t.id) === i);
    if (found.length) openPutting(found, from);
  };
  const headerTools = () => (
    <>
        {shareTool}
        {/* HDR-1 (§9e.3 rule 7) — ONE attention control, which reads
            "36 need attention". It is pressed while the lens is open. It
            hides when the count is 0, and stays while the lens is open, so
            the way back never goes. */}
        {selected && !noProjectChrome && (attentionBadge || attentionLens) ? (
          <Button
            className="shrink-0"
            variant="ghost"
            size="sm"
            icon="TriangleAlert"
            selected={attentionLens}
            // The full phrase is the name of the button, as the words say it.
            aria-label={attentionBadge ?? LENS_LABEL}
            data-attention-toggle=""
            title={
              attentionLens
                ? "Back to the board"
                : "Show the work that stopped and waits for a person"
            }
            onClick={() => {
              setAgentsOpen(false);
              setAttentionFor(attentionLens ? null : selected.id);
            }}
          >
            {attentionHere && attentionHere.total > 0 ? (
              <>
                <span>
                  <span className="tabular-nums">{attentionHere.total}</span>
                  {attentionHere.total === 1 ? " needs attention" : " need attention"}
                </span>
              </>
            ) : (
              LENS_LABEL
            )}
          </Button>
        ) : null}
        {/* HDR-1 (HDR-Q1, owner 2026-11-28) — one name opens one place. While
            the Agents tab shows (`agentsOn`), this lens button leaves the
            header. Where the tab is not offered, the button stays. */}
        {selected && !agentsOn && (agentsRead.kind === "ready" || agentsRead.kind === "error") ? (
          <Button
            className="shrink-0"
            variant="ghost"
            size="sm"
            icon="Bot"
            selected={agentsLens}
            data-agents-toggle=""
            title={agentsLens ? "Back to the board" : "Show the agents and what they did last"}
            onClick={() => setAgentsOpen(!agentsLens)}
          >
            {compactChrome ? (
              <span className="hidden @[56rem]:inline">{AGENTS_LENS_LABEL}</span>
            ) : (
              AGENTS_LENS_LABEL
            )}
          </Button>
        ) : null}
        <div
          className={`flex shrink-0 items-center gap-1${
            compactChrome ? "" : " ml-auto"
          }`}
        >
          {projectActions(false)}
        </div>
    </>
  );
  // The server takes ONE focus (`agent_focus`), so the toggle and the strip
  // clear each other, as `onAgentFocus` already does.
  const onWaitingOnMe = (next: boolean) => {
    setWaitingOnMe(next);
    if (next) setAgentFocus(null);
  };
  // SW-5: "Held by an agent" and "Free" ride the same one focus.
  const holdFocus = isHoldFocus(agentFocus) ? agentFocus : null;
  const onHoldFocus = (next: HoldFocus | null) => {
    if (next) setWaitingOnMe(false);
    // Clearing the hold filter never clears a strip focus.
    setAgentFocus((current) => (next === null && !isHoldFocus(current) ? current : next));
  };
  const onAgentFocus = (next: AgentFocus | null) => {
    setWaitingOnMe(next === "waiting");
    setAgentFocus(next === "waiting" ? null : next);
  };

  /** Everything between the chrome and the canvas, plus the canvas. */
  /**
   * The member's PLACE, which both chat mounts hand the rail — the node they
   * last selected, the filters, the open task and the selection — so "this
   * project" resolves without an id. One object, so the slot and the dock
   * cannot describe one place two ways.
   */
  const railPlace = {
    node: selected
      ? {
          id: selected.id,
          name: displayNodeName(selected),
          level: assistantLevel(selectedLevel, selected),
          archived: Boolean(selected.archived_at),
          personal: isPersonalNode(selected),
        }
      : null,
    filters,
    openTask: openTask
      ? { id: openTask.id, title: openTask.title, number: openTask.task_number ?? null }
      : null,
    selectedTaskIds: Array.from(picked),
    scopes: chatScopes,
    scopeRoots: visibleRoots,
  };

  // WS-64 OP-11 — the three doors of My tasks into the rest of the page.
  // Capture opens My task inbox, where the capture host lives. A row's chip
  // names its project's path. An Overview row opens that node, filtered to me.
  const openInboxCapture = () => {
    setApp("my-inbox");
    useTaskStore.getState().openQuickCapture("single");
  };
  // OP-12b — a task is private when its project is the personal root or one of
  // its folders. The tree already says so: every node of `personal` is private.
  const personalPlacesOf = (node: ProjectRow | null | undefined) =>
    node && isPersonalRoot(node)
      ? // The tree the page holds, not the selected row: that row may be a stale copy.
        personalPlaceCount(personal.find((r) => r.id === node.id) ?? node)
      : undefined;
  const personalHeadRootId = personalHeading(personal).root?.id ?? null;
  const personalIds = new Set(flatten(personal).map((e) => e.node.id));
  const myTasksPath = (projectId: string) => taskWhere(allRoots, projectId).map((n) => n.name);
  // ARC-1 — a task of an archived project cannot be restored alone.
  const myTasksProjectArchived = (projectId: string) =>
    pathTo(allRoots, projectId).some((node) => Boolean((node as ProjectRow).archived_at));
  const openMineIn = (id: string) => {
    const row = flatten(visibleRoots).find((e) => e.node.id === id);
    if (!row) return;
    setApp(null);
    setSelected(row.node as ProjectRow);
    if (me) changeFilters({ ...EMPTY_FILTERS, assignee: me });
  };

  const workArea = isMyTasksApp(app) ? (
    // WS-64 OP-11 — My tasks, the roll-up space: a project's canvases over mine.
    // WS-39 EM-7: the chip of a card opens its milestone here too.
    <MilestoneViewProvider value={myTasksMilestones}>
    <MyTasksSpace
      view={myTasks}
      onView={setMyTasks}
      onOpenProjects={() => {
        // PJP-12a — the project tree, the way the sidebar opens it.
        if (isMobile) setSheet("tree");
        else setRailOpen(true);
      }}
      phone={isMobile}
      compactChrome={compactChrome}
      me={me}
      people={people}
      personLabels={personLabels}
      projectPath={myTasksPath}
      projectArchived={myTasksProjectArchived}
      isPrivateProject={(id) => personalIds.has(id)}
      personalRootId={personal[0]?.id ?? null}
      onOpenTask={(task) => void openWithStatuses(task, true)}
      onOpenTaskId={(id) => void openTaskById(id, true)}
      onOpenProject={openMineIn}
      onReport={(href) => router.push(href)}
      version={myTasksVersion}
    />
    </MilestoneViewProvider>
  ) : isMyWorkId(app) ? (
    // WS-64 OP-2 — a My work view: the task store's views, mounted once.
    <MyWorkHost
      app={app}
      onOpenTask={(id) => void openTaskById(id, true)}
    />
  ) : app === "settings" ? (
    // WS-42 (D81) — every setting of the Projects app in one pane.
    <div className="min-w-0 flex-1 overflow-hidden">
      <ProjectsSettings
        key={settingsSeedKey(settingsSeed)}
        spaces={allRoots}
        initialSpaceId={settingsSeed.spaceId ?? (selected ? spaceOf(allRoots, selected).id : null)}
        initialSection={settingsSeed.section ?? null}
        mayImport={mayImport}
        deletedOn={tree.data?.deleted_lookup === true}
        onStartImport={() => {
          setImportRunId(null);
          setImporting(true);
        }}
        onOpenImportRun={(id) => {
          setImportRunId(id);
          setImporting(true);
        }}
        onTreeChanged={() => void refreshTree()}
        onSaveSpace={(space, values) => void saveSpaceSettings(space, values)}
        onLifecycleSaved={(fresh) => {
          setSelected((current) =>
            current && current.id === fresh.id ? { ...current, ...fresh } : current
          );
          setTreeKey((k) => k + 1);
        }}
        importsVersion={importsVersion}
        // PST-1: a row of "projects that keep their own statuses" opens that
        // project's Statuses editor. `manageSpace` leaves the pane, selects
        // the project and opens the dialog, as the row menu does.
        onOpenStatuses={(project) => {
          const row = flatten(visibleRoots).find((e) => e.node.id === project.id);
          if (row) manageSpace(setManagingStatuses)(row.node as ProjectRow);
          else router.push(`/projects?project=${encodeURIComponent(project.id)}`);
        }}
        // The pane edits ANY space, so it never writes the board's own lanes,
        // fields or tags. It re-reads them from the server instead: the tree
        // key drives fields and tags, and `loadProject` the lanes and tasks.
        onBoardStale={() => {
          setTreeKey((k) => k + 1);
          void reloadBoard();
        }}
      />
    </div>
  ) : app === "ai-chat" ? (
    // WS-27bm — the AI chat, full width in its own slot. Reachable only when
    // `NEXT_PUBLIC_PROJECTS_CHAT` flips the entry to live; off, the sidebar
    // disables it and says so. The rail header names the node, because the
    // tree does not highlight it while an app is open. No `view`: the member
    // is looking at the chat, not at a canvas.
    <div className="min-w-0 flex-1 overflow-hidden">
      <AssistantRail {...railPlace} view={null} />
    </div>
  ) : app === "questions" ? (
    // WS-55 EA-18b (`external_agent_access.md` §12.8) — the agent questions
    // that wait on the reader. The pane reads its own list. A project name
    // opens that project, and "Open task" opens the task, as a deep link does.
    <QuestionsView
      projects={flatten(visibleRoots).map((e) => ({
        id: e.node.id,
        label: displayNodeName(e.node),
        depth: e.depth,
      }))}
      personLabels={personLabels}
      onOpenTask={(taskId) => router.push(`/projects?task=${encodeURIComponent(taskId)}`)}
      onOpenProject={(id) => router.push(`/projects?project=${encodeURIComponent(id)}`)}
      onChanged={questions.refresh}
    />
  ) : app === "reports" ? (
    // §9.12.8 — a saved question, rendered on screen before anything sends.
    // WS-27bn R5f: Reports is also where the Analytics app went. It opens on
    // Overview, which renders through the report preview, so it has its own
    // reads and takes nothing from the page. A row of Overview's space table
    // opens that node here, as the Analytics table did.
    <ReportsView
      onOpenNode={(id) => {
        const row = flatten(visibleRoots).find((e) => e.node.id === id);
        if (row) {
          setApp(null);
          setSelected(row.node as ProjectRow);
        }
      }}
      // WS-27bn RA-3. A row of "Waiting on people" opens its task as a deep
      // link does: the `?task=` effect below leaves Reports for the task's
      // board and opens the panel there.
      onOpenTask={(taskId) => router.push(`/projects?task=${encodeURIComponent(taskId)}`)}
    />
  ) : dashboardOnly ? (
    // A SPACE IS NOT A PROJECT (owner directive 2026-08-31). It shows a
    // roll-up of everything beneath it and none of a project's machinery —
    // no filter bar, no view tabs, no task composer, no triage rail, no
    // bulk bar. A folder is the same. Returning early rather than hiding
    // each piece: six `&&`s would leave the next control somebody adds
    // showing up here by default, and the default must be "not on a space".
    <>
      {shownError ? renderState("error", shownError) : null}
      {summary ? (
        <NodeDashboard
          summary={summary}
          onOpen={(id) => {
            const row = flatten(visibleRoots).find((e) => e.node.id === id);
            if (row) setSelected(row.node as ProjectRow);
          }}
          stuck={stuck}
          load={load}
          throughput={throughput}
          finished={finished}
          outlook={outlook}
          onReport={(href) => router.push(href)}
          personal={selected ? isPersonalRoot(selected) : false}
          personalPlaces={personalPlacesOf(selected)}
        />
      ) : (
        renderState("loading", "Counting the work below…")
      )}
    </>
  ) : agentsLens && selected ? (
    // WS-AGA AGA-8 — the Agents at work lens. It takes the place of the
    // canvas, as the Needs attention lens does, and it only reads.
    <>
      {shownError ? renderState("error", shownError) : null}
      <AgentsAtWorkView
        read={agentsRead}
        onBack={() => setAgentsOpen(false)}
        onOpenTask={(id) => void openTaskById(id)}
      />
    </>
  ) : attentionLens && selected ? (
    // WS-55 SW-11a — the Needs attention lens. It takes the place of the
    // canvas, and the filter bar, the strip, the bulk bar, the composer and the
    // triage rail hide, as on the Overview: none of them acts on this list.
    <>
      {shownError ? renderState("error", shownError) : null}
      {/* No second `LayoutBoundary` here: `layoutBoundary.test.ts` holds the
          one boundary of the page around the canvases. `attentionPage` drops
          a row it cannot read before the list draws it. */}
      <NeedsAttentionList
        page={attentionHere}
        error={attentionErrorHere}
        personLabels={personLabels}
        onOpenTask={(id) => void openTaskById(id)}
        // SW-44: a `no_lead` row opens its project. A project the tree does
        // not hold yet goes through the `?project=` deep link.
        onOpenProject={(id) => {
          const row = flatten(visibleRoots).find((e) => e.node.id === id);
          // Leave the lens first. A row of the open project would otherwise
          // keep the lens on the screen, and the click would do nothing.
          setAttentionFor(null);
          if (row) setSelected(row.node as ProjectRow);
          else router.push(`/projects?project=${encodeURIComponent(id)}`);
        }}
        onBack={() => setAttentionFor(null)}
        onChanged={() => setAttentionVersion((v) => v + 1)}
      />
    </>
  ) : (
    <>
      {shownError ? renderState("error", shownError) : null}

      {/* WS-55 SW-11a — a phone has no project header, so the count of the
          Needs attention lens sits above the board and opens it. */}
      {selected && isMobile && attentionBadge ? (
        <div className="border-b border-border px-3 py-1.5">
          <Button
            variant="ghost"
            size="sm"
            icon="TriangleAlert"
            data-attention-open=""
            onClick={() => setAttentionFor(selected.id)}
          >
            {attentionBadge}
          </Button>
        </div>
      ) : null}

      {selected && chromeKind({ overview: ownChrome || agentsCanvas, phone: isMobile, compact: compactChrome }) !== "none" ? (
        <FilterChrome
          compact={compactChrome}
          // MOB-1: a phone's Overview keeps the View button, the way back.
          // SP-3a: so does the Backlog canvas.
          viewOnly={ownChrome || agentsCanvas}
          phone={isMobile}
          modes={modeOptions}
          onMode={(next) => setChosenMode(next)}
          resultCount={taskTotal}
          loadedLabel={loadedOfTotal(tasks.length, taskTotal)}
          agentSummary={agentSummary?.projectId === selected.id ? agentSummary.counts : null}
          agentFocus={waitingOnMe ? "waiting" : isHoldFocus(agentFocus) ? null : agentFocus}
          onAgentFocus={onAgentFocus}
          filters={filters}
          onFilters={changeFilters}
          archivedCount={archivedCount}
          personLabels={personLabels}
          mode={mode}
          spansProjects={spansProjects}
          groupBy={groupBy}
          milestonesOn={planOn}
          onGroupBy={(next) => {
            setGroupBy(next);
            // The new main axis may be the current sub-axis; lanes of the
            // board's own columns mean nothing, so they reset.
            setLanes((current) =>
              current.subGroupBy === next
                ? { ...current, subGroupBy: "none", collapsedLanes: [] }
                : current
            );
          }}
          lanes={lanes}
          onSubGroupBy={(next) => {
            // Collapsed-lane keys belong to the axis that made them.
            setLanes((current) => ({
              ...current,
              subGroupBy: next,
              collapsedLanes: [],
            }));
          }}
          subtasks={subtaskMode}
          onSubtasks={(next) => void changeSubtasks(next)}
          me={me}
          waitingOnMe={waitingOnMe}
          onWaitingOnMe={agentRunsOn ? onWaitingOnMe : undefined}
          epic={epicScoped}
          epics={epics}
          onEpic={setEpicId}
          agentWork={agentWork}
          onAgentWork={agentRunsOn ? setAgentWork : undefined}
          fromIssues={fromIssues}
          onFromIssues={
            issuesOffered
              ? (next) => setIssuesFor(next && selected ? selected.id : null)
              : undefined
          }
          holdFocus={agentRunsOn ? holdFocus : null}
          onHoldFocus={agentRunsOn ? onHoldFocus : undefined}
          people={people}
          tags={tags}
          shownFields={shownFields}
          onShownFields={changeShownFields}
          fields={fields}
          // The project's order-bearing board is withheld from the chips
          // entirely: it is not a saved filter, and offering its ✕ would
          // offer to delete every hand-arranged position on the project.
          views={views.filter((v) => v.id !== orderBearingView(views)?.id)}
          activeViewId={activeViewId}
          onApplyView={applyView}
          onSaveView={(name) => void saveView(name)}
          onDeleteView={(view) => void deleteView(view)}
          onUpdateView={(view) => void updateView(view)}
          canSave={Boolean(selected)}
          onExport={exportCsv}
        />
      ) : null}

      {/* OP-1: on a phone with the compact chrome, the strip folds to one chip
          in the active-filter row of the tool bar above. */}
      {selected && !ownChrome && !agentsCanvas && agentRunsOn && !(compactChrome && isMobile) ? (
        <AgentWorkStrip
          summary={agentSummary?.projectId === selected.id ? agentSummary.counts : null}
          // The "waiting" button IS the "Waiting on me" filter, so the two
          // never disagree about what is on.
          focus={waitingOnMe ? "waiting" : isHoldFocus(agentFocus) ? null : agentFocus}
          onFocus={onAgentFocus}
          hideZero={compactChrome}
        />
      ) : null}

      {selected && !ownChrome && !agentsCanvas && picked.size > 0 ? (
        <BulkBar
          personLabels={personLabels}
          count={picked.size}
          projectId={soleProject(tasks.filter((t) => picked.has(t.id)))}
          statuses={statuses}
          // The registry the two tag pickers suggest from — the same one the
          // task panel and the filter row read, so one tag is one colour and
          // one spelling everywhere.
          tags={tags}
          busy={bulkBusy}
          notice={bulkNotice}
          onClear={() => {
            setPicked(new Set());
            setAnchor(null);
            setBulkNotice(null);
          }}
          onApply={(request) => void applyBulk(request)}
          onAction={(action) => void applyBulkAction(action)}
          // D-PM-38 (S5) — "includes 2 parents with 5 open subtasks".
          subtaskSummary={bulkSummaryLine(selectionSubtasks)}
          onMove={() => {
            setMoveTasksError(null);
            setMovingTasks([...picked]);
          }}
          onMerge={() => {
            setMergeError(null);
            setMergingTasks([...picked]);
          }}
          onAskAgent={agentRunsOn ? () => setAskingTasks([...picked]) : undefined}
          onPutInMilestone={planActs ? () => putInMilestone([...picked]) : undefined}
        />
      ) : null}

      {selected &&
      nodeKind(selected) !== "folder" &&
      (composing || (!overview && !planCanvas && !agentsCanvas && (mode === "timeline" || prefillAssignee))) ? (
        // Capture-first, but WHERE work lands (owner ask 2026-08-31,
        // Plane's discipline — no global composer above a board that
        // captures per column). Board, list, table and calendar each carry
        // their own QuickAdd, which also inherits the group it sits in, so
        // this bar was a second, worse door on those canvases. It stays on
        // TIMELINE (the one canvas with no in-place capture) and whenever
        // the People Center's "Assign work" pre-fill needs somewhere
        // visible to land. Everything else about a task — status,
        // assignee, subtasks — is set from the panel once it exists. A
        // FOLDER offers no composer at all: it holds projects, not tasks
        // (migration 193), and the server refuses the write.
        <form onSubmit={submitTask} className="border-b border-border px-3 py-2">
          {prefillAssignee ? (
            // §6.4: the pre-fill is VISIBLE and dismissible — silently
            // assigning every new task to somebody is how work lands on the
            // wrong desk with nobody able to say why.
            <p className="mb-1.5 flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <Icon name="UserPlus" className="size-3 shrink-0" />
              New tasks will be assigned to{" "}
              <span className="text-foreground">{prefillAssignee}</span>
              <button
                type="button"
                aria-label="Stop pre-assigning"
                onClick={() => setPrefillAssignee(null)}
                className="opacity-70 hover:opacity-100"
              >
                <Icon name="X" className="size-3" />
              </button>
            </p>
          ) : null}
          <div className="flex items-center gap-1">
          <input
            ref={composerRef}
            // The New menu's "Task" opens the box with the caret in it.
            key={composing ? "composing" : "always"}
            autoFocus={composing}
            onKeyDown={(e) => {
              if (e.key !== "Escape" || !composing) return;
              e.stopPropagation();
              closeComposer();
            }}
            value={newTask}
            onChange={(e) => setNewTask(e.target.value)}
            placeholder={
              prefillAssignee
                ? `New task for ${prefillAssignee} in ${displayNodeName(selected)}…`
                : `New task in ${displayNodeName(selected)}…`
            }
            aria-label="New task title"
            className="w-full rounded-md border border-border bg-background px-2 py-1.5 text-sm text-foreground"
          />
          {composing ? (
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              icon="X"
              aria-label="Close the new task box"
              onClick={closeComposer}
              data-close-composer=""
            />
          ) : null}
          </div>
        </form>
      ) : null}

      {/* WS-27u — the front door. Renders nothing when the queue is empty;
          a ruling reloads the board because an accept just added a card. */}
      {selected && !ownChrome && !agentsCanvas ? (
        <TriageRail
          projectId={selected.id}
          statuses={statuses}
          onOpenTask={(id) => void openTaskById(id)}
          onResolved={() => {
            void reloadBoard();
          }}
        />
      ) : null}

      {/* 🔴 The board holds a PAGE. Say so, above the scroll area rather than
          inside it, so the admission cannot be scrolled away from.

          ⚠️ Only the three views fed by `GET /projects/tasks`. The timeline
          and the calendar load from `/calendar`, which reports its own
          `truncated` flag and already prints its own sentence — a second bar
          over them would be a second way to say one thing (§5), and it would
          disagree, because the two endpoints cap differently. The overview
          counts in SQL and is never short. */}
      {selected &&
      !compactChrome &&
      (mode === "board" || mode === "list" || mode === "table") ? (
        <MoreTasksBar
          loaded={tasks.length}
          total={taskTotal}
          busy={loadingMore}
          onLoadMore={() => void loadMoreTasks()}
        />
      ) : null}

      {/* The Agents canvas fills the pane, so its host is a flex column with a definite height. Other canvases stay block. */}
      <div className="min-h-0 flex-1 overflow-auto">
        <LayoutBoundary key={canvasKey} layout={canvasLabel}>
          <MilestoneViewProvider value={milestoneView}>
          {milestoneRead.error && !overview && !planCanvas && !agentsCanvas
            && (mode === "timeline" || axis === "milestone" || shownLanes.subGroupBy === "milestone") ? (
            <MilestoneReadError error={milestoneRead.error} onRetry={milestoneRead.retry} />
          ) : null}
          {!selected && membersOn && tree.data ? (
            <div className="mx-auto flex max-w-sm flex-col items-center gap-3 p-10 text-center">
              <h2 className="text-base font-semibold text-foreground">{NO_PROJECT_TITLE}</h2>
              <p className="text-sm text-muted-foreground">{NO_PROJECT_BODY}</p>
              <Button size="sm" icon="Compass" onClick={() => setBrowsing(true)}>
                {BROWSE_LABEL}
              </Button>
            </div>
          ) : !selected ? (
            renderState(
              "empty",
              "Nothing here yet. Projects appear once a space is granted to you."
            )
          ) : mode === "plan" ? (
            <PlanCanvas
              key={selected.id}
              projectId={selected.id}
              projectName={projectName}
              archived={Boolean(archiveBarNow)}
              onOpenTask={(id) => void openTaskById(id)}
              onNewMilestone={() => setNewMilestone({ projectId: selected.id, initial: [] })}
              onMira={ONE_ASSISTANT ? () => askMira(selected) : undefined}
              onPut={openPutting}
            />
          ) : mode === "backlog" ? (
            <BacklogCanvas
              node={selected}
              planOn={planOn}
              phone={isMobile}
              statuses={statuses}
              onOpenTask={(id) => void openTaskById(id)}
            />
          ) : mode === "agents" ? (
            <AgentsCanvas
              read={agentMapRead}
              showQuiet={mapQuiet}
              onShowQuiet={setMapQuiet}
              onOpenTask={(id) => void openTaskById(id)}
              onRetry={() => setMapRetry((n) => n + 1)}
              projectId={selected.id}
              personLabels={personLabels}
              onPeopleSeen={notePeopleSeen}
              onOpenProject={(id) => {
                const row = flatten(visibleRoots).find((e) => e.node.id === id);
                if (row) setSelected(row.node as ProjectRow);
              }}
            />
          ) : mode === "overview" ? (
            summary ? (
              <NodeDashboard
                summary={summary}
                onOpen={(id) => {
                  const row = flatten(visibleRoots).find((e) => e.node.id === id);
                  if (row) setSelected(row.node as ProjectRow);
                }}
                stuck={stuck}
                load={load}
                throughput={throughput}
                finished={finished}
                outlook={outlook}
                onReport={(href) => router.push(href)}
                onHistory={historyOn ? setHistoryOf : undefined}
                personal={isPersonalRoot(selected)}
                personalPlaces={personalPlacesOf(selected)}
              />
            ) : (
              renderState("loading", "Counting the work below…")
            )
          ) : mode === "timeline" ? (
            <TimelineView
              tasks={month.rows}
              links={month.links}
              unscheduled={month.unscheduled}
              undated={month.undated}
              truncated={month.truncated}
              today={dayKey(new Date())}
              shownFields={shownFields}
              tags={tags}
              taskTypes={taskTypes}
              zoom={zoom}
              window={timeWindow}
              // S5 — the same grouping the board and list read. `groups` is
              // built from the BOARD's task list, so the timeline is grouped
              // from `month.rows` instead: the two canvases load different
              // windows, and grouping one by the other's rows would silently
              // drop everything outside it.
              groupBy={axis}
              groups={monthGroups}
              statuses={statuses}
              onZoom={(next) => {
                // The window is re-scoped around what you are LOOKING at, not
                // around today: changing zoom to see more context should not
                // also teleport you out of the quarter you were reading.
                setZoom(next);
                setTimeWindow((current) => windowFor(next, windowCentre(current)));
              }}
              onSelect={(task) => void openWithStatuses(task)}
              onMove={(task, patch) => void moveTask(task, patch)}
              onLink={(blockerId, blockedId) => void linkTasks(blockerId, blockedId)}
              onUnlink={(blockerId, linkId) => void unlinkTasks(blockerId, linkId)}
              onRefuse={(reason) => setError(reason)}
            />
          ) : mode === "calendar" ? (
            <CalendarView
              grid={grid}
              tasks={month.rows}
              subtasks={subtaskMode}
              undated={month.undated}
              truncated={month.truncated}
              today={dayKey(new Date())}
              projectId={selected.id}
              shownFields={shownFields}
              tags={tags}
              taskTypes={taskTypes}
              onCreated={() => void loadMonth()}
              onSelect={(task) => void openWithStatuses(task)}
              onMove={(task, patch) => void moveTask(task, patch)}
              onStep={(steps) => setMonthAnchor(shiftGrid(grid, steps))}
              onToday={() => setMonthAnchor(new Date())}
              onLayout={setCalLayout}
              onRefuse={(reason) => setError(reason)}
            />
          ) : mode === "table" ? (
            <TableView
          personLabels={personLabels}
              groups={groups}
              groupBy={axis}
              subtasks={subtaskMode}
              filters={filters}
              statuses={statuses}
              fields={fields}
              taskTypes={taskTypes}
              shownFields={shownFields}
              sort={tableSort}
              onSort={setTableSort}
              projectId={selected.id}
              onCreated={() => void reloadBoard()}
              onSaved={(fresh) =>
                setTasks((current) =>
                  current.map((t) => (t.id === fresh.id ? { ...t, ...fresh } : t))
                )
              }
              onReload={() => void reloadBoard()}
              onSelect={(task) => void openWithStatuses(task)}
            />
          ) : mode === "board" ? (
            <TaskBoard
              onManageStatuses={() => setManagingStatuses(selected)}
          personLabels={personLabels}
              columnTotals={columnTotals}
              loadingColumn={loadingColumn}
              onLoadColumn={(key) => void loadMoreInColumn(key)}
              phone={compactChrome && isMobile}
              groups={groups}
              groupBy={axis}
              subtasks={subtaskMode}
              // S4 — the empty state has to know whether the filters emptied it.
              filters={filters}
              onClearFilters={() => changeFilters(EMPTY_FILTERS)}
              waitingOnMe={waitingOnMe}
              agentWork={agentWork}
              me={me}
              lanes={shownLanes}
              onToggleLane={(key) =>
                setLanes((current) => ({
                  ...current,
                  collapsedLanes: toggleLane(current.collapsedLanes, key),
                }))
              }
              onShowEmptyLanes={(show) =>
                setLanes((current) => ({ ...current, showEmptyLanes: show }))
              }
              statuses={statuses}
              tags={tags}
              taskTypes={taskTypes}
              projectName={projectName}
              projectId={selected.id}
              shownFields={shownFields}
              onCreated={() => void reloadBoard()}
              // A rename writes one title and the board must redraw it. Same
              // answer as `onCreated` today; a separate prop because they are
              // separate events (see TaskBoard's Props).
              onRenamed={() => void reloadBoard()}
              onArchive={(taskId, archived) =>
                void setTaskArchived(taskId, archived)
              }
              onDeleteTask={(taskId) => void deleteTaskById(taskId)}
              selected={picked}
              onToggle={toggleSelection}
              onMoveTask={(taskId) => {
                setMoveTasksError(null);
                setMovingTasks([taskId]);
              }}
              onMergeTask={(taskId) => {
                setMergeError(null);
                setMergingTasks([taskId]);
              }}
              onAskAgent={agentRunsOn ? (taskId) => setAskingTasks([taskId]) : undefined}
              onPutInMilestone={planActs ? (taskId) => putInMilestone([taskId]) : undefined}
              onWaitOnSomeone={
                waitOn
                  ? (taskId) => {
                      const task = tasks.find((t) => t.id === taskId);
                      if (!task) return;
                      void openWithStatuses(task).then(() =>
                        setWaitFor(nextWaitRequest(waitSeq, taskId)),
                      );
                    }
                  : undefined
              }
              onExtendSelection={extendSelection}
              onSelect={(task) => void openWithStatuses(task)}
              onDrop={handleDrop}
            />
          ) : (
            <TaskList
          personLabels={personLabels}
              groups={groups}
              groupBy={axis}
              subtasks={subtaskMode}
              filters={filters}
              onClearFilters={() => changeFilters(EMPTY_FILTERS)}
              waitingOnMe={waitingOnMe}
              agentWork={agentWork}
              fromIssues={fromIssues}
              me={me}
              statuses={statuses}
              tags={tags}
              taskTypes={taskTypes}
              projectId={selected.id}
              shownFields={shownFields}
              onCreated={() => void reloadBoard()}
              selected={picked}
              onToggle={toggleSelection}
              // The list builds the next selection from the rows it DRAWS
              // (`subtaskView.selectAllDrawn`), so a collapsed parent's
              // subtasks are never selected unseen. Review of PR #491.
              onToggleAll={setPicked}
              onExtendSelection={extendSelection}
              onSelect={(task) => void openWithStatuses(task)}
              // MOB-2: the phone row. Same flag as the board above.
              phone={compactChrome && isMobile}
              onDrop={handleDrop}
              // The project shows only when it is not the one that is open,
              // so the rows of one project do not repeat its name. A row of
              // a child project still names its project.
              projectPath={
                compactChrome && isMobile
                  ? (t) => (t.project_id === selected?.id ? null : [projectName(t.project_id)])
                  : undefined
              }
            />
          )}
          {/* OP-1: with the compact chrome the load-more row sits at the END of
            the list, and the count "100 of 219" sits in the tool row. */}
          {selected &&
          compactChrome &&
          (mode === "board" || mode === "list" || mode === "table") ? (
            <MoreTasksBar
              atEnd
              loaded={tasks.length}
              total={taskTotal}
              busy={loadingMore}
              onLoadMore={() => void loadMoreTasks()}
            />
          ) : null}
          </MilestoneViewProvider>
        </LayoutBoundary>
      </div>
    </>
  );

  /**
   * WS-27ab — the panel, at whichever of the three stops is chosen.
   *
   * `mode`/`onMode` are passed only on desktop: a phone's panel already IS the
   * screen, and three width buttons there would be a control that changes
   * nothing. The escalation is one prop pair, not a second component — see
   * `lib/panelMode.ts`.
   */
  //
  // ⚠️ WRAPPED, because the boundary above covers the CANVASES ONLY.
  //
  // `LayoutBoundary`'s own header explains the choice: scope it to the code
  // that walks server-shaped data, so a broken canvas leaves the tree and the
  // toolbar alive. The task panel walks server-shaped data too — relations,
  // subtasks, custom fields, attachments — and it sat outside every boundary.
  // Measured 2026-09-03: a relations body one field short threw out of
  // `RelationsBlock`, reached the React root, and blanked the whole document.
  //
  // `completeRelations` fixes that one body. This makes the NEXT one a named
  // fallback beside a working board, instead of a white page.
  //
  // `where` is the card's breadcrumb (owner, 2026-10-12): a card opened from
  // the chat said nothing about which project holds the task. A crumb opens
  // its node and closes the card, as `projects.open_project` selects one. A
  // node the Center filter hides cannot be selected, so that path is text.
  const openWhere = (task: TaskRow): TaskWhere => {
    // WS-64 MW-2 — the personal root holds a task with no project (D53.3).
    if (task.project_id === personalHeadRootId) {
      return {
        path: [],
        none: {
          label: "No project",
          moveLabel: "Move to a project",
          onMove: () => {
            setMoveTasksError(null);
            setMovingTasks([task.id]);
          },
        },
      };
    }
    const shown = taskWhere(visibleRoots, task.project_id);
    if (!shown.length) return { path: taskWhere(allRoots, task.project_id) };
    return {
      path: shown,
      onOpen: (id) => {
        const row = flatten(visibleRoots).find((e) => e.node.id === id);
        if (!row) return;
        setApp(null);
        setSelected(row.node as ProjectRow);
        setOpenTask(null);
      },
    };
  };
  // Task 7022: the panel's Back arrow. A task that is gone is skipped, and any
  // other failure keeps the trail, so the arrow can be tried again.
  const goBack = async (fromId: string) => {
    try {
      const back = await stepBack(trail, fromId, (id) =>
        fetchTask(id).catch((err: unknown) => {
          if (err instanceof ProjectsApiError && (err.status === 404 || err.status === 403)) return null;
          throw err;
        }),
      );
      // The reader closed the panel or opened another task while this read ran.
      if (openTaskIdRef.current !== fromId) return;
      if (back.task) await openWithStatuses(back.task, isMyWorkId(app), back.rest);
      else setTrail(back.rest);
    } catch (err) {
      setError(String((err as Error).message));
    }
  };
  const lastStep = trail[trail.length - 1];
  /** A jump from inside the panel: the task the reader leaves is one step back. */
  const jump = (id: string) => {
    if (!openTask) return;
    const from = { id: openTask.id, ref: taskRef(openTask), title: openTask.title };
    void openTaskById(id, isMyWorkId(app), pushStep(trail, from));
  };
  const taskPanel = openTask ? (
    <LayoutBoundary key={`panel-${openTask.id}`} layout="task panel">
    <TaskPanel
      where={openWhere(openTask)}
      myWork={isMyWorkId(app)}
      serverOverlay={isMyTasksApp(app)}
      personLabels={personLabels}
      me={me}
      /**
       * ⚠️ People the BOARD never saw.
       *
       * `people` is built from assignees, so a colleague who commented on a
       * task but holds none of them has no directory name and renders as the
       * local part of their address — which is the defect the name lookup was
       * added to end, surviving in the one place people are named most.
       *
       * Reported upward rather than looked up in the panel: the existing
       * effect already resolves names and hands the labels back down, and
       * a second lookup inside the panel would be a second way to do one
       * thing (§5) with its own cache to go stale. It lands in
       * `seenPeople`, NOT in `people` — see that state's own note.
       */
      onPeopleSeen={notePeopleSeen}
      task={openTask}
      personalTask={isPersonalProject(openTask.project_id, personal, roots)}
      onMoveToProject={() => {
        setMoveTasksError(null);
        setMovingTasks([openTask.id]);
      }}
      onPutInMilestone={
        planActs && !isEpicTask(openTask, taskTypes)
          ? () => putInMilestone([openTask.id], CARD_PLACE)
          : undefined
      }
      reread={planNonce}
      waitRequest={waitFor && waitFor.taskId === openTask.id ? waitFor.n : 0}
      onWaitTaken={takeWait}
      statuses={panelStatuses}
      fields={fields}
      tags={tags}
      mode={isMobile ? undefined : panelMode}
      onMode={isMobile ? undefined : setPanelMode}
      // WS-27p — opening a subtask or a linked task resolves ITS project's
      // statuses, which the panel has no tree to do.
      onOpenTask={jump}
      // Task 7023: a `#123` pill is the same jump, so Back returns here.
      onTaskLink={jump}
      back={lastStep ? { label: backLabel(lastStep), onBack: () => void goBack(openTask.id) } : undefined}
      onClose={() => setOpenTask(null)}
      onTaskAdded={() => {
        // `refreshRef`, not the board alone: the calendar, the timeline and the
        // My work lists hold a subtask that was deleted from its row (task 7308).
        if (isMyTasksApp(app)) setMyTasksVersion((v) => v + 1);
        else if (isMyWorkId(app)) void useTaskStore.getState().reloadItems();
        else void refreshRef.current();
      }}
      // Task 7308: deleted from the card's own menu. A subtask that was
      // opened from its parent goes back to the parent. Else the card closes.
      // The list and the tree's counts still hold the task, so both reload.
      onTaskDeleted={(id) => {
        // A click on a tab of the card can keep `?task=` in the address. A
        // reload would then ask for a task that is gone. `replaceState`, as
        // `useTaskTab` does: its cleanup reads the address one tick later,
        // and a `router.replace` has not landed by then.
        const at = new URLSearchParams(window.location.search);
        if (at.get("task") === id) {
          at.delete("task");
          const qs = at.toString();
          window.history.replaceState(null, "", qs ? `/projects?${qs}` : "/projects");
        }
        if (lastStep) void goBack(id);
        else setOpenTask(null);
        if (isMyTasksApp(app)) setMyTasksVersion((v) => v + 1);
        else if (isMyWorkId(app)) void useTaskStore.getState().reloadItems();
        else void refreshRef.current();
        setTreeKey((k) => k + 1);
      }}
      onChanged={(fresh) => {
        // OP-11 — My tasks reads the board endpoints, so it reads them again.
        if (isMyTasksApp(app)) setMyTasksVersion((v) => v + 1);
        // OP-2b — the My work list reads the task store, so a change in the
        // panel (status, fields) is read back into it. One source, no loop.
        else if (isMyWorkId(app)) void useTaskStore.getState().refreshItem(fresh.id);
        setOpenTask(onlyOpen(fresh));
        setTasks((current) => current.map(intoRow(fresh)));
      }}
    />
    </LayoutBoundary>
  ) : null;

  /** Everything that floats above the layout, in ONE place — so the two
   *  branches cannot end up offering different dialogs. Both returns draw it
   *  under the key `overlays`, so a dialog keeps its words when the window
   *  crosses the phone width (task 7417). */
  const overlays = (
    <>
      {newMilestone ? (
        <MilestoneDialog
          projectId={newMilestone.projectId}
          initial={newMilestone.initial}
          phone={isMobile}
          onClose={() => {
            setNewMilestone(null);
            if (newMilestone.from) returnFocus(newMilestone.from);
          }}
          onCreated={() => {
            setPicked(new Set());
            planChanged();
          }}
          onUndone={planChanged}
        />
      ) : null}
      {puttingTasks ? (
        <PutInMilestoneDialog
          tasks={puttingTasks}
          phone={isMobile}
          onClose={() => {
            setPuttingTasks(null);
            if (putFrom.current) returnFocus(putFrom.current);
          }}
          onDone={() => {
            setPicked(new Set());
            planChanged();
          }}
          onUndone={planChanged}
          onNew={(projectId, initial) => {
            setPuttingTasks(null);
            setNewMilestone({ projectId, initial, from: putFrom.current });
          }}
        />
      ) : null}

      {/* NS-2: the command bar's "New space" opens the draft row at the root
          of the tree, as the + on the Spaces heading does. `POST
          /projects/nodes` asks only `feature:projects` for a root, and the
          bar offers the job only to a member who holds Projects. The tree
          must be on screen to show the row: the rail on a desktop, the tree
          sheet on a phone. In `overlays`, so both layouts mount it. */}
      {/* WS-51 S3: a row of the activity panel opens its chat in the AI
          chat slot, which opens the asked chat once it has restored. With
          the chat slot off, the chat opens in Chat. */}
      <ShellJob
        id={OPEN_CHAT_JOB}
        ungated
        ready={!loading && mountSettled}
        onOpen={(f) => {
          if (!f.session) return;
          if (!CHAT_LIVE) {
            router.push(
              `${CHAT_HREF}?do=${OPEN_CHAT_JOB}&fill.session=${encodeURIComponent(f.session)}`,
            );
            return;
          }
          askRailSession(PROJECTS_AGENT, f.session);
          chooseApp("ai-chat");
        }}
      />
      {/* WS-64 OP-4 — `/tasks?do=capture` lands here (also with NS-4b `fill.*`),
          the same door `/tasks` uses. With My work live the box sits on the Inbox. */}
      <ShellJob
        id="capture"
        ready={!loading && mountSettled}
        onOpen={(f) => {
          // OP-11: the capture host is My task inbox's, so the box opens there.
          if (MY_WORK_LIVE) setApp("my-inbox");
          useTaskStore.getState().openQuickCapture("single", f.title ?? "", true);
        }}
      />
      <ShellJob
        id="new-project"
        ready={!loading && mountSettled && !nodeBusy}
        onOpen={(f) => {
          // OB-5: the chat may fill the name. The member saves the row.
          // The chat's link says `fill.by=chat`, so a link with no name counts too.
          const name = visibleName(f.name) || undefined;
          const suggested = f.by !== undefined || f.name !== undefined;
          // The link always opens a new row, also in place of a refused one: a row that
          // is out of sight must never make "New project" do nothing.
          changeDraft({ parent: null, kind: "project", label: "New space", level: "space", name, suggested });
          if (isMobile) setSheet("tree");
          else setRailOpen(true);
        }}
      />
      {/* WS-41 I-4 — "Import from ClickUp". In `overlays`, which BOTH returns
          render: mounted beside MoveDialog it would open nothing on a phone
          (H-120 is that defect for "Move to…"). The rig found this one. */}
      {mayImport ? (
        <ImportDialog
          open={importing}
          openRunId={importRunId}
          roots={roots}
          onClose={() => {
            setImporting(false);
            setImportsVersion((v) => v + 1);
          }}
          onDone={() => {
            void refreshTree();
            setImportsVersion((v) => v + 1);
          }}
          onOpenSpace={(id) => {
            const space = roots.find((r) => r.id === id);
            if (space) {
              setApp(null);
              setSelected(space);
            }
            setImporting(false);
          }}
        />
      ) : null}
      {/* WS-27bk §9.12.4 — "Move to…". In `overlays`, which BOTH page returns
          render, so "Move to…" opens the dialog on a phone too (H-120). */}
      {movingNode ? (
        <MoveDialog
          open
          moving={movingNode}
          // OP-3: a personal node picks among the personal tree alone, with
          // no "Top level" row, so it cannot leave for a team space.
          roots={movingNode.personal ? personal : roots}
          topLevel={!movingNode.personal}
          busy={moving}
          onClose={() => setMovingNode(null)}
          onMove={(parentId) => void moveNodeTo(movingNode, parentId)}
        />
      ) : null}

      {/* H-8 — the delete confirmation.
          In `overlays`, which BOTH page returns render: the phone branch and
          the desktop one. */}
      {/* ⚠️ `key` IS THE SAFETY MECHANISM, not a list-rendering habit.
          This dialog is mounted unconditionally and returns null when closed,
          so it never unmounts and its state survives a close. Its reset lives
          in a passive effect, which React runs AFTER the commit paints — so
          reopening on the same row rendered one frame with the previous
          `typed` and `summary` still set, and the destructive button ARMED.
          One paint, on the one act in this app that cannot be undone.
          Keying on the id makes the reset structural: a different row, or the
          same row opened again, is a new instance with fresh state. */}
      {/* WS-27bl §9.13.4. In `overlays`, which BOTH page returns render.
          Keyed on the selection so reopening never shows the
          previous set's plan. */}
      {/* ⚠️ `tasks`, not the whole project. The card offers what the board
          has loaded, which is what the member can see and therefore what
          they can mean. Fetching every task in the project to populate a
          picker would be a second, unfiltered read of a list the page
          already holds. */}
      {/* WS-55 EA-13e — "Ask an agent" for one task (the card menu) or for the
          selection (the bulk bar). Keyed by its tasks, so a new ask starts clean. */}
      <AskAgentDialog
        key={`ask:${askingTasks?.join(",") ?? "none"}`}
        open={askingTasks !== null}
        tasks={(askingTasks ?? []).map((id) => {
          const row = tasks.find((t) => t.id === id);
          return { id, title: row?.title, number: row?.task_number, projectId: row?.project_id };
        })}
        email={me}
        onClose={() => setAskingTasks(null)}
        onFinished={() => {
          // Each started run is a pill on its card: read the project again.
          void reloadBoard();
        }}
      />

      <MergeTasksDialog
        key={`merge:${mergingTasks?.join(",") ?? "none"}`}
        sources={mergingTasks}
        tasks={tasks}
        busy={mergeBusy}
        error={mergeError}
        onClose={() => {
          setMergingTasks(null);
          setMergeError(null);
        }}
        onMerge={(targetId) => void mergeInto(targetId)}
      />

      {/* D-PM-38 decision 2 — "N subtasks are still open. Complete them
          too?" In `overlays`, so the phone branch has it too. */}
      {subtaskComplete.dialog}

      <MoveTasksDialog
        key={`move:${movingTasks?.join(",") ?? "none"}`}
        taskIds={movingTasks}
        roots={moveDestinations.roots}
        unavailable={moveDestinations.mixed ? MIXED_MOVE_HINT : null}
        busy={movingTasksBusy}
        error={moveTasksError}
        onClose={() => {
          setMovingTasks(null);
          setMoveTasksError(null);
        }}
        onConfirm={(destinationId, statusMap, acceptedDrops, _promote, includeSubtasks) =>
          void moveTasksTo(destinationId, statusMap, acceptedDrops, Boolean(includeSubtasks))
        }
      />

      <SaveAsTemplateDialog
        project={savingTemplateOf}
        error={saveTemplateError}
        busy={saveTemplateBusy}
        onClose={() => {
          setSavingTemplateOf(null);
          setSaveTemplateError(null);
        }}
        onSave={(project, name, description) => void saveTemplate(project, name, description)}
      />

      <NewFromTemplateDialog
        parent={pickingUnder?.parent ?? null}
        noun={pickingUnder?.noun ?? "project"}
        templates={templates}
        loadFailed={templatesFailed}
        error={pickError}
        busy={pickBusy}
        onClose={() => {
          setPickingUnder(null);
          setPickError(null);
        }}
        onBlank={(name) => pickingUnder && void makeFromPicker(pickingUnder.parent, null, name, "")}
        onTemplate={(template, name, startDate) =>
          pickingUnder && void makeFromPicker(pickingUnder.parent, template, name, startDate)
        }
      />

      {sharing ? (
        <MembersDialog
          key={`members:${sharing.id}`}
          project={sharing}
          me={me}
          read={members.read}
          readError={members.error}
          onRetry={members.reload}
          onClose={() => setSharing(null)}
          onRead={members.put}
          onChanged={() => setTreeKey((k) => k + 1)}
        />
      ) : null}

      {historyOf ? (
        <ProjectHistoryDialog
          key={`history:${historyOf.id}`}
          project={historyOf}
          onClose={() => setHistoryOf(null)}
        />
      ) : null}

      {browsing ? (
        <BrowseProjects
          rows={openToJoin}
          onClose={() => setBrowsing(false)}
          onOpen={(node) => {
            setBrowsing(false);
            // It also leaves the dashboard, which holds no selection.
            navSelect(node);
          }}
          onJoin={async (node) => {
            await projectsApi.grantAccess(node.id, me);
            // The tree and the members of the project on screen both read again.
            setTreeKey((k) => k + 1);
            toast.show({ variant: "success", title: `You joined “${node.name}”` });
          }}
        />
      ) : null}

      <ConvertFolderDialog
        project={convertingNode}
        childNames={
          convertingNode
            ? (pathTo(roots, convertingNode.id).at(-1)?.children ?? []).map(
                (child) => child.name,
              )
            : []
        }
        error={convertError}
        busy={converting}
        onClose={() => {
          setConvertingNode(null);
          setConvertError(null);
        }}
        onConfirm={(project) => void convertNode(project)}
      />

      <DeleteProjectDialog
        key={`delete:${deletingNode?.project.id ?? "none"}:${deleteOpenedAt}`}
        project={deletingNode?.project ?? null}
        level={deletingNode?.level}
        error={deleteError}
        busy={deleting}
        onClose={() => {
          setDeletingNode(null);
          setDeleteError(null);
        }}
        onConfirm={(project) => void deleteNode(project)}
      />

      {/* One delete confirmation, shared with My Tasks. The words are this
          app's own and true for it: a Projects delete is permanent. */}
      {confirmingDelete?.kind === "one" ? (
        <DeleteTaskDialog
          key={confirmingDelete.taskId}
          taskId={confirmingDelete.taskId}
          title={doomedTask?.title ?? null}
          isMobile={isMobile}
          onCancel={() => setConfirmingDelete(null)}
          onConfirm={(ids, all) => {
            const pending = confirmingDelete;
            setConfirmingDelete(null);
            void deleteTaskById(pending.taskId, true, ids, all);
          }}
        />
      ) : null}
      <ConfirmDialog
        open={Boolean(confirmingDelete) && confirmingDelete?.kind !== "one"}
        {...deleteCopy}
        onCancel={() => setConfirmingDelete(null)}
        onConfirm={() => {
          const pending = confirmingDelete;
          setConfirmingDelete(null);
          if (pending?.kind === "one") void deleteTaskById(pending.taskId, true);
          if (pending?.kind === "bulk") void applyBulkAction("delete", pending.ids);
        }}
      />

      {/* D-PM-38 decision 4 (S5) — archive a task that has subtasks, or a
          selection that holds some. The box is TICKED: the subtasks go on the
          shelf with it unless the member unticks it. */}
      <ConfirmDialog
        open={Boolean(archiving)}
        title={
          archiving && archiving.ids.length > 1
            ? `Archive ${archiving.ids.length} tasks?`
            : "Archive this task?"
        }
        subject={archiving?.title}
        body="It leaves every board, list and search. You can restore it from the archive."
        confirmLabel="Archive"
        confirmVariant="primary"
        icon="Archive"
        onCancel={() => setArchiving(null)}
        onConfirm={() => {
          const pending = archiving;
          setArchiving(null);
          if (!pending) return;
          if (pending.bulk) {
            void applyBulkAction("archive", pending.ids, archiveSubtasks);
          } else {
            void setTaskArchived(pending.ids[0], true, { includeSubtasks: archiveSubtasks });
          }
        }}
      >
        <IncludeSubtasksBox
          count={archiving?.subtasks ?? 0}
          checked={archiveSubtasks}
          onChange={setArchiveSubtasks}
        />
      </ConfirmDialog>

      <SearchPalette
        open={searching}
        onClose={() => setSearching(false)}
        onOpenTask={(id) => void openTaskById(id)}
        actions={actions}
        context={commandCtx}
        personalRootId={personalHeadRootId}
      />

      {/* WS-27ab — `?`, and the palette's own Keyboard-shortcuts command. The
          sheet is PRINTED from the registry, so it cannot advertise a key the
          keyboard does not honour. The sheet is the shared one (CRM-X9). */}
      {showingShortcuts ? (
        <ShortcutsSheet
          sections={shortcutSections()}
          intro={<SequenceIntro example="g p" />}
          onClose={() => setShowingShortcuts(false)}
        />
      ) : null}

      {managingTags ? (
        <TagManager
          projectId={managingTags.id}
          projectName={managingTags.name}
          onClose={() => setManagingTags(null)}
          onChanged={setTags}
          // A rename or merge rewrites task rows, so the board is stale until
          // it reloads — the chips would otherwise show a name no card carries.
          onTasksTouched={() => {
            void reloadBoard();
          }}
        />
      ) : null}

      {managingStatuses ? (
        <StatusManager
          projectId={managingStatuses.id}
          projectName={managingStatuses.name}
          onClose={() => setManagingStatuses(null)}
          // `setStatuses` is the board's own lane source, so a rename or a
          // recolour repaints the lanes behind the open dialog.
          onChanged={setStatuses}
          // A re-categorise can stamp or clear `completed_at` across a whole
          // lane, and a rename changes what every card reads. Either way the
          // task rows on screen are stale until they reload.
          onTasksTouched={() => {
            void reloadBoard();
          }}
        />
      ) : null}

      {/* SF-7a (task 4380) — the GitHub repository of one project. */}
      {repoDialogFor ? (
        <GitHubRepoDialog
          project={repoDialogFor}
          onClose={() => setRepoDialogFor(null)}
          // A link changed, so the menu and the filter read it again.
          onChanged={() => {
            setIssuesFor(null);
            setRepoNonce((n) => n + 1);
          }}
        />
      ) : null}

      {/* WS-39 SP-3a — "How this team works". A save changes which canvases
          the node offers, so the selected row takes the fresh style at once
          and the tree reads again. */}
      {workStyleFor ? (
        <WorkStyleDialog
          node={workStyleFor}
          level={levelOf(visibleRoots, workStyleFor.id)}
          onClose={() => setWorkStyleFor(null)}
          onSaved={(fresh) => {
            setSelected((current) =>
              current && current.id === fresh.id ? { ...current, work_style: fresh.work_style } : current
            );
            setTreeKey((k) => k + 1);
            toast.show({
              key: `project-style:${fresh.id}`,
              variant: "success",
              title: savedStyleTitle(
                fresh.name,
                workStyleOf(fresh),
                levelOf(visibleRoots, workStyleFor.id),
              ),
            });
          }}
        />
      ) : null}

      {managingLifecycle ? (
        <LifecyclePolicy
          project={managingLifecycle}
          onClose={() => setManagingLifecycle(null)}
          onSaved={(fresh) => {
            // The header's selected row keeps the fresh values; the tree
            // re-reads so its copy does not disagree on the next select.
            setSelected((current) =>
              current && current.id === fresh.id ? { ...current, ...fresh } : current
            );
            setTreeKey((k) => k + 1);
          }}
        />
      ) : null}

      {managingFields ? (
        <FieldManager
          projectId={managingFields.id}
          projectName={managingFields.name}
          onClose={() => setManagingFields(null)}
          // Kept in sync while the dialog is open, so a field added here shows
          // on the next task opened without closing anything first.
          onChanged={setFields}
        />
      ) : null}

      {/* ── SEAM (WS-27ag) ────────────────────────────────────────────────
          The shared <Toast> mounts HERE, above both layouts and below every
          dialog — one mount point, so a notice raised from the phone and one
          raised from the desktop land in the same place. Nothing renders it
          yet: `bulkNotice` still goes to <BulkBar> and `error` to the strip in
          `workArea`, and the slice that owns Toast moves them. **Advisory:**
          no test fences this position — the tree has no layout test at all. */}
    </>
  );

  // ── Phone ────────────────────────────────────────────────────────────────
  // One pane. The tree and the mode picker are sheets in the shell drawer
  // (AppShell's `isProjectsPage` tabs), and an opened task is a full-screen
  // surface rather than the third column it is on desktop.
  // WS-27bm — the docked chat's one state for this render (`lib/chatDock.ts`).
  // The toggle and the column both read it, so the button is pressed exactly
  // when the column is on screen.
  const dockState = chatDockState({
    live: CHAT_LIVE,
    docked: chatDocked,
    wide: dockWide && !isMobile,
    slotOpen: app === "ai-chat",
    taskDocked: Boolean(taskPanel) && !isOverlayMode(panelMode),
  });
  // The top-bar button, whole — pressed, tooltip, and what a press changes.
  const assistant = assistantButton({
    state: dockState,
    wide: dockWide,
    slotOpen: app === "ai-chat",
  });

  // ⚠️ Not `noProjectChrome`: that also hides the header actions on a space
  // or folder dashboard, and a filed SPACE must still say it is filed (rule 1
  // names spaces). Only the app's own pages, which show no node, drop it.
  const onAppPage =
    showHome ||
    app === "reports" ||
    app === "ai-chat" ||
    app === "settings" ||
    app === "questions" ||
    isMyWorkId(app);
  const archiveBarEl =
    !onAppPage && selected && archiveBarNow ? (
      <div
        role="status"
        data-archive-bar=""
        className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-border bg-muted px-3 py-1.5 text-xs text-muted-foreground glass:px-4"
      >
        <span className="min-w-0 flex-1">{archiveBarNow.text}</span>
        {archiveBarNow.canRestore ? (
          <Button
            variant="secondary"
            size="sm"
            icon="ArchiveRestore"
            className="shrink-0"
            onClick={() =>
              projectMenuActions.onUnarchive(
                archiveBarNow.root ?? (selected as ProjectRow)
              )
            }
          >
            Restore
          </Button>
        ) : null}
      </div>
    ) : null;


  // §9.8.5: the open work of a finished project is on nobody's list, so the
  // project says why it still shows here. Off when the archive bar speaks.
  const openLanes = new Set(statuses.filter((s) => !closesTask(s.category)).map((s) => s.id));
  const openHere = tasks.some((t) => openLanes.has(t.status_id));
  const notFinishedText =
    onAppPage || dashboardOnly || archiveBarNow || !selected
      ? null
      : notFinishedLine(
          finishedOnPath(pathTo(allRoots, selected.id) as ProjectRow[]),
          selected,
          openHere,
        );
  const finishedBarEl = notFinishedText ? (
    <div
      role="status"
      data-finished-bar=""
      className="border-t border-border bg-muted px-3 py-1.5 text-xs text-muted-foreground glass:px-4"
    >
      {notFinishedText}
    </div>
  ) : null;

  // AH-6 (§4.6.9b): on `/projects/home` the canvas holds the dashboard, and
  // the bar, the nav and the drawer stay as on every other Projects view.
  const canvas = showHome ? (
    <AppHomeCanvas>
      <ProjectsHome />
    </AppHomeCanvas>
  ) : (
    workArea
  );

  if (isMobile) {
    return (
      <div className="flex h-full w-full flex-col overflow-hidden bg-background" {...(DESIGN_REFRESH ? { "data-design-refresh": "projects" } : {})}>
        <AppTopBar
          compact
          title={
            // HDR-1: a tap on the title opens About, as a sheet.
            showHome
              ? dashboardName("Projects")
              : app || !selected
                ? title
                : <PhoneProjectTitle title={title} description={headerDescription} />
          }
          actions={showHome ? undefined : projectActions(true)}
          tools={dockOn ? undefined : <NotificationBell onOpenTask={(id) => void openTaskById(id)} />}
        />

        {archiveBarEl}
        {finishedBarEl}

        {canvas}

        {taskPanel ? (
          // The panel's own `max-w-sm` (384px) is a docked-column width; on a phone the
          // surface IS the screen, so the cap is lifted here rather than in the
          // panel, which knows nothing about the shell. TC-1 (2026-11-03): the card
          // ends ABOVE the bottom nav, so the Ask tab stays in reach, and it sits
          // below the nav and the assistant sheet (`lib/layers.ts`). The panel
          // closes from its own ✕.
          <div className={`${TASK_CARD_FRAME.phone} flex bg-background pt-safe [&>aside]:max-w-none`}>
            {taskPanel}
          </div>
        ) : null}

        <Fragment key="overlays">{overlays}</Fragment>
      </div>
    );
  }

  // ── Desktop ──────────────────────────────────────────────────────────────
  return (
    <div className="flex h-full w-full flex-col overflow-hidden bg-background" {...(DESIGN_REFRESH ? { "data-design-refresh": "projects" } : {})}>
      {/* The house shell: the shared app bar (`components/AppTopBar.tsx`),
          the same component My Tasks renders. It carries the rail toggle,
          the app's name and the app-LEVEL tools. What used to live here —
          six unrelated controls in one row — is split between this bar (app
          scope) and the header below (project scope). The page's h1 is
          the bar's. The project name below is an <h2>, as it was. */}
      <AppTopBar
        rail={{
          open: railOpen,
          onToggle: () => setRailOpen((v) => !v),
          noun: "the project tree",
        }}
        title="Projects"
        subtitle={showHome ? HOME_NAV_LABEL : center ? `${center} Center's slice` : treeSubtitle({ members_on: membersOn, scope: scope ?? undefined })}
        tools={
          <>
            <AppSearchButton onOpen={() => setSearching(true)} />
            {/* NS-6: with the shell's one bell on, this app mounts no bell
                of its own. Off, nothing changes. NS-9 deletes it. */}
            {dockOn ? null : <NotificationBell onOpenTask={(id) => void openTaskById(id)} />}
            {/* The assistant sits at the right end of the top bar, where My
                Tasks puts it (owner ask, 2026-09-24). One component for both
                apps. It lived in the project header's action row until then,
                so a space, a folder, Analytics, Reports and the chat slot had
                no button at all. Fence: `components/AssistantToggle.test.ts`. */}
            {CHAT_LIVE ? (
              <AssistantToggle
                open={assistant.pressed}
                title={assistant.title}
                onToggle={() => {
                  const { press } = assistant;
                  if (press.app !== undefined) setApp(press.app);
                  if (press.closeTask) setOpenTask(null);
                  if (press.docked !== undefined) {
                    setChatDocked(press.docked);
                    writeChatDocked(press.docked);
                  }
                }}
              />
            ) : null}
          </>
        }
      />

      <SidePanelFitContext.Provider value={panelFits}>
      <div ref={rowRef} className="flex min-h-0 flex-1 overflow-hidden">
        {railOpen ? (
          <nav ref={navRef} className="w-60 shrink-0 overflow-y-auto border-r border-border bg-card p-2">
            <ProjectNav
              roots={navRoots}
              scope={scope}
              onScope={pickScope}
              onBrowse={openBrowse}
              personal={personal}
              home={homeEntry}
              selectedId={showHome ? null : selected?.id ?? null}
              app={showHome ? null : app}
              counts={navCounts}
              questionsOn={questions.on === true}
              onApp={navApp}
              onSelect={navSelect}
              onAddChild={(parent, option) => {
                if (option.template) {
                openTemplatePicker(parent, option.level);
                return;
              }
              changeDraft({ parent, kind: option.kind, label: option.label, level: option.level });
              }}
              onOpenSettings={setSettingsFor}
              onMove={setMovingNode}
              onDropNode={dropNode}
              onNewSpace={() => {
                changeDraft({
                  parent: null, kind: "project",
                  label: "New space", level: "space",
                });
              }}
                creating={treeDraft}
              onCommitCreate={(name) => void submitProject(name)}
              onCancelCreate={() => changeDraft(undefined)}
              actions={treeMenuActions}
              onManageStatuses={manageSpace(setManagingStatuses)}
              onManageFields={manageSpace(setManagingFields)}
              onManageTags={manageSpace(setManagingTags)}
              onManageLifecycle={manageSpace(setManagingLifecycle)}
              onWorkStyle={pickerOn ? setWorkStyleFor : undefined}
            />
          </nav>
        ) : null}

        {/* The shared side panel — where a chat's "Open in side panel" on a
            Markdown or HTML file, and a panel-surface generated view, draw.
            The main chat page mounts it; this page did not, so those clicks
            wrote to a store nothing rendered (owner report, 2026-09-23). It
            draws nothing until something is opened, and it is a LEFT column,
            as on the chat page: its resize handle and border assume that. */}
        {CHAT_LIVE ? <SidePanelEditor hideWhenEmpty /> : null}

        {/* `overflow-hidden`: the board never draws over its neighbours. A
            narrow board clips; it does not spill its tabs over the chat
            (WS-27bm S8 visual review). */}
        <main className="flex min-w-0 flex-1 flex-col overflow-hidden">
          {/* AH-6: the dashboard draws its own header (`PageHeader`). */}
          {showHome ? null : (
          <header className="shrink-0 border-b border-border glass:border-(color:--frame-line)">
            {/* Title row — what you are looking at, and nothing else. */}
            <div
              className={`flex min-w-0 gap-2 px-3 pt-2 glass:px-4 glass:pt-3.5 glass:pb-1${
                compactChrome && !isMyTasksApp(app) && !noProjectChrome
                  ? " @container items-center"
                  : " items-baseline"
              }`}
            >
              {/* HDR-1 — the title has its own line, and the plain summary line
                  sits under it. The title never shares its width with the
                  description. */}
              <ProjectHeaderTitle
                title={title}
                parent={
                  headerParent
                    ? {
                        name: displayNodeName(headerParent),
                        onOpen: () => {
                          setApp(null);
                          setSelected(headerParent);
                        },
                      }
                    : null
                }
                lockHint={selectedIsPersonalRoot ? PERSONAL_SECTION_HINT : null}
                line={fixedNote ?? headerSummary?.line ?? null}
                facts={fixedNote ? null : aggregateNote}
                description={headerDescription}
                more={Boolean(headerSummary?.more)}
              />
              {compactChrome && !isMyTasksApp(app) && !noProjectChrome ? (
                <div className="ml-auto flex shrink-0 items-center gap-1">{headerTools()}</div>
              ) : dashboardOnly && shareTool ? (
                <div className="ml-auto shrink-0">{shareTool}</div>
              ) : null}
            </div>
            {/* ARC-2a (§9b.6 rule 1) — one bar for an archived space, project
                or subproject. `selected` is a snapshot, so the bar reads the
                row again from the tree: Restore then clears it with no
                reload. Restore is the rail menu's Unarchive, run on the row
                whose archive filed this one. */}
            {archiveBarEl}
            {finishedBarEl}
            {/* Action row — how you look at it (left) and what you can do to
                it (right). */}
            {/* A space and a folder have no views to switch between and no
                project actions to offer, so the whole action row goes —
                leaving an empty strip would look like a surface that failed
                to load. */}
            {isMyTasksApp(app) ? (
              // WS-64 OP-11 — My tasks has a project's tabs in the same row.
              <MyTasksActionRow
                view={myTasks}
                onView={setMyTasks}
                attentionCount={myAttention.data?.total ?? null}
                onReport={(href) => router.push(href)}
                onCapture={openInboxCapture}
              />
            ) : noProjectChrome ? null : (
              // `flex-wrap`: with the chat docked the canvas loses 26rem, and
              // an action row that cannot wrap paints its right half over the
              // chat column (measured at 1440, 2026-09-23).
              <div
                className={`flex items-center gap-1 px-3 pb-2 pt-1.5 glass:px-4 glass:pb-2.5${
                  compactChrome ? "" : " flex-wrap"
                }`}
              >
                {compactChrome ? (
                  // WS-64 OP-12 (D-OP-17) — the canvases and the saved views
                  // are one tab row. The View popover no longer holds them.
                  <ViewTabs
                    canvas={shownMode}
                    canvases={offeredModes}
                    onCanvas={pickMode}
                    views={tabViews}
                    activeViewId={activeViewId}
                    onView={(view) => {
                      // A saved view filters a list. From the Overview or the
                      // lens, it opens on the canvas it was saved from.
                      setAttentionFor(null);
                      setAgentsOpen(false);
                      if (ownChrome || agentsCanvas || attentionLens || agentsLens) {
                        setChosenMode(view.view_type === "board" ? "board" : "list");
                      }
                      applyView(view);
                    }}
                    onAddView={(name) => void saveView(name)}
                    onDeleteView={(view) => void deleteView(view)}
                    hiddenModes={hiddenModes}
                    canAddView={Boolean(selected) && !viewsUntouched}
                    addViewHint="Filter, regroup or change the fields first. An untouched view is the board."
                  />
                ) : (
                  <ModeSwitch
                    modes={modeOptions}
                    mode={shownMode}
                    layout="toolbar"
                    onPick={pickMode}
                  />
                )}
                {/* WS-55 SW-11a — the lens beside the board's other lenses.
                    Pressed while the list is on screen. */}
                {compactChrome ? null : headerTools()}
              </div>
            )}
          </header>
          )}

          {canvas}
        </main>

        {/* Peek and side DOCK — a third column beside the canvas, narrow or
            wide. Full does not: it is mounted over the board below, because a
            docked column cannot be wider than the space left over. The docked
            panel opens and closes with the one side-panel motion (task 7).
            A switch to full drops the frame at once, so no second panel stays
            on screen while it closes. */}
        {isOverlayMode(panelMode) ? null : <SidePanelMotion docked>{taskPanel}</SidePanelMotion>}

        {/* WS-27bm — the AI chat DOCKED beside the canvas (`lib/chatDock.ts`).
            It shares the right-hand column with the docked task panel: while
            a task holds the column the chat hides but stays mounted, so a
            streaming reply keeps streaming. */}
        {dockState === "absent" ? null : (
          <aside
            ref={dockRef}
            aria-label="Assistant"
            hidden={dockState === "hidden"}
            className="flex w-[26rem] shrink-0 flex-col overflow-hidden border-l border-border"
          >
            <AssistantRail
              {...railPlace}
              visible={dockState !== "hidden"}
              view={noProjectChrome ? null : mode}
              onClose={() => {
                setChatDocked(false);
                writeChatDocked(false);
              }}
            />
          </aside>
        )}

      </div>
      </SidePanelFitContext.Provider>

      {/* TC-1 (2026-11-03): the card fills the page column, not the window, so the
          shell bar, the Ask bar and the docked assistant stay in view (D172.4).
          WS-27ab — the `full` stop. A scrim plus the same panel, at the same
          `max-w-3xl` reading width `/tasks`' maximise-out-of-the-pane uses.
          Clicking the scrim closes it; the panel keeps its own ✕ and Escape. */}
      {taskPanel && isOverlayMode(panelMode) ? (
        <div
          className={`${TASK_CARD_FRAME.desktop} flex items-stretch justify-center bg-background/70 p-4 sm:p-8`}
          role="presentation"
          onClick={() => setOpenTask(null)}
        >
          <div
            className="flex min-h-0 w-full max-w-3xl overflow-hidden rounded-lg border border-border shadow-lg"
            onClick={(event) => event.stopPropagation()}
            role="presentation"
          >
            {taskPanel}
          </div>
        </div>
      ) : null}

      {/* Space Settings — name, icon, icon colour (migration 194). Mounted
          at the page root rather than inside the tree: the tree is drawn
          twice (rail and drawer), and a dialog inside it would be too. */}
      <SpaceSettings
        space={settingsFor}
        onClose={() => setSettingsFor(null)}
        onSave={(space, values) => void saveSpaceSettings(space, values)}
      />

      <Fragment key="overlays">{overlays}</Fragment>
    </div>
  );
}

export default function ProjectsPage() {
  // The rail's row folds (`app/projects/lib/treeFold.ts`, owner 2026-10-10):
  // kept while the member works here, dropped after the tab was away for 30
  // minutes, and dropped on leaving for another app.
  useEffect(() => {
    resumeFold();
    const onVisible = () => {
      if (document.visibilityState === "hidden") markHidden();
      else resumeFold();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      forgetFold();
    };
  }, []);

  // `useSearchParams` needs a Suspense boundary in the App Router.
  return (
    <Suspense fallback={renderState("loading", LOADING_COPY, "page")}>
      <ProjectsWorkspace />
    </Suspense>
  );
}
