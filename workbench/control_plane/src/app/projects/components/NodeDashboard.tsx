"use client";

/**
 * The roll-up a SPACE or a FOLDER shows instead of a board — and, since the
 * Overview canvas (owner ask 2026-08-31), the same dashboard a PROJECT can
 * choose beside its task views.
 *
 * Owner directive 2026-08-31: *"top-level spaces should not appear as
 * projects. Instead, they will display a dashboard summarizing all projects
 * contained within the spaces, without the additional views available to
 * regular projects."* A folder does the same for the projects beneath it.
 *
 * The layout is patterned on Plane (github.com/makeplane/plane @ effd0c5):
 * a KPI strip on top (`analytics/insight-card.tsx` — label over number),
 * then children beside a Progress card
 * (`cycles/active-cycle/progress.tsx` — "N/M closed", a single bar, and a
 * per-lane legend with a cancelled footnote), with each child carrying a
 * completion figure (`analytics/overview/active-project-item.tsx`). Colours
 * and controls stay OURS: every hue reaches the screen through
 * `statusAccent`, never a hex value.
 *
 * ⚠️ **It reads ONE endpoint** (`GET /nodes/{id}/summary`), which counts the
 * whole subtree in two grouped queries. Fetching each descendant's tasks
 * here would be N+1 across a real workspace, and the numbers would drift
 * while the component walked — a dashboard that disagrees with itself is
 * worse than no dashboard.
 *
 * ⚠️ **Every count is the CALLER'S.** The server filters through the same
 * task-visibility clause the list uses, so a member who can reach one
 * project inside a space sees totals matching what they could reach by
 * clicking. A roll-up that summed rows the reader cannot open would be a
 * disclosure channel wearing a summary's clothes.
 */
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { statusAccent } from "@/lib/statusAccent";

import type {
  FinishedReport,
  LoadReport,
  NodeSummary,
  OutlookReport,
  StuckReport,
  SummaryChild,
  ThroughputReport,
} from "../lib/api";
import {
  FinishedPanel,
  LoadPanel,
  OutlookPanel,
  Stat,
  StuckPanel,
  ThroughputPanel,
} from "./AnalyticsPanels";
import {
  type DashboardRow,
  dashboardRows,
  emptyCopy,
  rowsReconcile,
} from "../lib/dashboardRows";
import { REPORT_ON_THIS, myDayLink, nodeReportLink } from "../lib/reportEntry";
import { doneThisWeek, openCount } from "../lib/myTasks";
import {
  closableCount,
  completion,
  completionPercent,
} from "../lib/progressWheel";
import { nodeKind } from "../lib/tree";
import { ProjectHistoryLine } from "./ProjectHistory";
import { ProjectUpdateLine } from "./ProjectUpdateLine";
import { CATEGORY_LABEL, STATUS_CATEGORIES } from "@/lib/statusCategory";

/** The order lanes read in: the one lifecycle order of `lib/statusCategory.ts`. */
const CATEGORY_ORDER = STATUS_CATEGORIES;

/** The labels are `lib/statusCategory.ts`'s. One place names a category. */
const CATEGORY_LABELS: Record<string, string> = CATEGORY_LABEL;

function orderedCategories(counts: Record<string, number>) {
  const known = CATEGORY_ORDER.filter((c) => (counts[c] ?? 0) > 0);
  // A category the client has not learned still shows, after the known
  // ones. Dropping it would make the bars disagree with the total.
  const extra = Object.keys(counts)
    .filter((c) => !CATEGORY_ORDER.includes(c as never) && counts[c] > 0)
    .sort();
  return [...known, ...extra];
}

/**
 * One row's task mix as a single proportional bar.
 *
 * A bar rather than a number per lane: the question a roll-up answers is
 * "where is this concentrated", and six numbers make a reader do the
 * division themselves. Each segment carries its lane's SEMANTIC hue through
 * `statusAccent` — the same vocabulary the board draws — so a lane is the
 * same colour in both places (AGENTS.md rule 5).
 */
export function MixBar({ counts, total }: { counts: Record<string, number>; total: number }) {
  if (total === 0) {
    return (
      <div className="h-1.5 w-full rounded-full bg-muted" aria-hidden="true" />
    );
  }
  const categories = orderedCategories(counts);
  // Named once, then given to BOTH the assistive-technology label and the
  // hover text, so the two cannot describe the same bar differently.
  const breakdown = categories
    .map((c) => `${CATEGORY_LABELS[c] ?? c}: ${counts[c]}`)
    .join(", ");
  return (
    <div
      className="flex h-1.5 w-full overflow-hidden rounded-full bg-muted"
      role="img"
      aria-label={breakdown}
      // ⚠️ The same sentence a screen reader already got. This bar is 6px of
      // unlabelled colour to everybody else — the one reader who could NOT
      // find out what it meant was the one using a mouse.
      title={breakdown}
    >
      {categories.map((category) => (
        <span
          key={category}
          className={statusAccent({ category }).dot}
          style={{ width: `${(counts[category] / total) * 100}%` }}
        />
      ))}
    </div>
  );
}

/**
 * A child's completion, as Plane's active-projects list prints it — one
 * percentage, not another bar. NOT Plane's red-under-51%: a fresh project
 * at 0% is not failing, and painting it the cancelled hue would say it is.
 * Done wears the done tone only when everything closable is closed.
 */
function CompletionFigure({
  tasks,
  by_category,
}: {
  tasks: number;
  by_category: Record<string, number>;
}) {
  // ⚠️ The arithmetic lives in `progressWheel.ts` now, because the tree's
  // completion ring draws on the SAME screen from the SAME rule. It was
  // written out here and again in `ProgressCard`, and the ring then arrived
  // with a third copy that disagreed with both. One rule, three readers.
  const progress = {
    tasks,
    done: by_category.done ?? 0,
    cancelled: by_category.cancelled ?? 0,
  };
  const closable = closableCount(progress);
  if (closable <= 0) return null;
  const doneCount = progress.done;
  const pct = completionPercent(progress);
  return (
    <span
      className={`shrink-0 text-xs ${
        pct >= 100
          ? statusAccent({ category: "done" }).text
          : "text-muted-foreground"
      }`}
      // ⚠️ The DENOMINATOR is the surprising half, so the tooltip spells it
      // out. Cancelled tasks are excluded, which means cancelling the last
      // open task jumps this to 100% — correct, and baffling from a figure
      // that only ever said "62%".
      title={`${doneCount} of ${closable} done — cancelled tasks are not counted`}
    >
      {pct}%
    </span>
  );
}

/**
 * The node's OWN work — the tasks that sit in no subproject.
 *
 * ⚠️ **Why this row exists at all:** the strip above counts the whole
 * subtree, and until 2026-09-17 no row on the page carried the node's own
 * share of it. A project with twelve of its own tasks and thirteen below it
 * showed 25 over rows adding to 13 (owner report). `dashboardRows` holds the
 * rule for when it draws, and why.
 *
 * ⚠️ **Not a button, and the difference is deliberate.** Every other row
 * navigates somewhere. This one is already where you are, so a click would
 * either do nothing or quietly re-scope the board — and a control that looks
 * identical to its neighbours while behaving differently is worse than a
 * control that plainly is not one. Scoping the board to direct work is a
 * real affordance and it belongs on the board, not disguised as a row here.
 */
function OwnRow({ row, level }: { row: Extract<DashboardRow, { kind: "own" }>; level: NodeSummary["level"] }) {
  // WS-64 OP-11 — on My tasks, "own" is the work in no project the member may open.
  const mine = level === "mine";
  const noun = level === "space" || level === "folder" ? "here" : "this project";
  return (
    <div
      // A dashed rule rather than the solid one its neighbours carry: the
      // shape says "same list, different kind of thing" without a second
      // colour or a badge (AGENTS.md rule 5).
      className="flex w-full flex-col gap-1.5 rounded-lg border border-dashed border-border bg-card px-3 py-2.5 text-left"
      title={
        mine
          ? `${row.tasks} of your tasks sit in no project you can open. The figures above count these as well.`
          : `${row.tasks} tasks sit directly on ${noun}, in no subproject. The figures above count these as well.`
      }
    >
      <div className="flex min-w-0 items-center gap-2">
        <Icon
          name="CornerDownRight"
          className="h-3.5 w-3.5 shrink-0 text-muted-foreground"
        />
        <span className="min-w-0 flex-1 truncate text-sm font-medium text-muted-foreground">
          {mine ? "In no project you can open" : "Direct work"}
        </span>
        {row.overdue > 0 ? (
          <span className={`shrink-0 text-xs ${statusAccent({ category: "cancelled" }).text}`}>
            {row.overdue} late
          </span>
        ) : null}
        {/* ⚠️ Photographed 2026-09-17: this row was the only one on the page
            with no percentage, and a figure missing from one row of a list
            reads as a figure that FAILED, not as one that does not apply. */}
        <CompletionFigure tasks={row.tasks} by_category={row.by_category} />
        <span className="shrink-0 text-xs text-muted-foreground">
          {row.tasks} {row.tasks === 1 ? "task" : "tasks"}
        </span>
      </div>
      <MixBar counts={row.by_category} total={row.tasks} />
    </div>
  );
}


function ChildRow({
  child,
  level,
  onOpen,
}: {
  child: SummaryChild;
  /** The PARENT's level — it decides what a child row is called. */
  level: NodeSummary["level"];
  onOpen: (id: string) => void;
}) {
  const isFolder = nodeKind(child) === "folder";
  const glyph = isFolder
    ? "Folder"
    : level === "portfolio"
      ? "Boxes"
      : level === "project" || level === "subproject"
        ? "GitBranch"
        : "Kanban";
  return (
    <button
      type="button"
      onClick={() => onOpen(child.id)}
      className="flex w-full flex-col gap-1.5 rounded-lg border border-border bg-card px-3 py-2.5 text-left tech-transition hover:bg-muted"
    >
      <div className="flex min-w-0 items-center gap-2">
        <Icon
          name={glyph}
          className="h-3.5 w-3.5 shrink-0 text-muted-foreground"
        />
        <span className="min-w-0 flex-1 truncate text-sm font-medium">
          {child.name}
        </span>
        {child.overdue > 0 ? (
          <span className={`shrink-0 text-xs ${statusAccent({ category: "cancelled" }).text}`}>
            {child.overdue} late
          </span>
        ) : null}
        <CompletionFigure tasks={child.tasks} by_category={child.by_category} />
        <span className="shrink-0 text-xs text-muted-foreground">
          {child.tasks} {child.tasks === 1 ? "task" : "tasks"}
        </span>
        {/* The row opens that child: the chevron says so (task 5923). */}
        <Icon
          name="ChevronRight"
          className="h-3.5 w-3.5 shrink-0 text-muted-foreground"
        />
      </div>
      <MixBar counts={child.by_category} total={child.tasks} />
    </button>
  );
}

/**
 * WS-64 OP-11 — the KPI strip of My tasks. The same six-tile grid and the same
 * `Stat` as a node, with the figures a member asks of their own work: how
 * much is open, what is due soon, what is late, and what got done this week.
 * "Done this week" is the current week of Throughput with `subject=me`. With
 * no Throughput it is a dash, never a zero.
 */
function MineStrip({
  summary,
  throughput,
}: {
  summary: NodeSummary;
  throughput?: ThroughputReport | null;
}) {
  const days = summary.due_soon_days ?? 7;
  const late = summary.overdue ?? 0;
  return (
    <div className="mb-5 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6" data-mine-kpis="">
      <Stat label="Projects" value={summary.projects} title="Projects that hold a task of yours." />
      <Stat label="Open" value={openCount(summary)} title="Your tasks that are not done or cancelled." />
      <Stat
        label="Due soon"
        value={summary.due_soon}
        title={`Open tasks of yours due in the next ${days} days.`}
      />
      <Stat
        label="Overdue"
        value={late}
        tone={late > 0 ? statusAccent({ category: "cancelled" }).text : undefined}
      />
      <Stat
        label="Done this week"
        value={doneThisWeek(throughput) ?? undefined}
        title="Tasks you hold that closed this week, from Throughput."
      />
      <Stat label="Done" value={summary.by_category?.done ?? 0} />
    </div>
  );
}

const LEVEL_TITLES: Record<NodeSummary["level"], string> = {
  portfolio: "Every space",
  space: "Space overview",
  folder: "Folder overview",
  project: "Project overview",
  subproject: "Subproject overview",
  mine: "My tasks overview",
};

/**
 * Progress, the way Plane's active-cycle card states it: what fraction of
 * the CLOSABLE work is closed, then a per-lane tally. Cancelled work is
 * excluded from the denominator and the exclusion is written out — a
 * footnote beats a number that quietly disagrees with the lane sums.
 */
function ProgressCard({ summary }: { summary: NodeSummary }) {
  const counts = summary.by_category ?? {};
  const done = counts.done ?? 0;
  const cancelled = counts.cancelled ?? 0;
  // One rule, shared with the tree's completion ring — see `completion`.
  // ⚠️ NOT rounded here: this drives a bar WIDTH, and rounding a width to a
  // whole percent is a visible step on a long bar.
  const progress = { tasks: summary.tasks ?? 0, done, cancelled };
  const closable = closableCount(progress);
  const pct = completion(progress) * 100;

  return (
    <div className="rounded-lg border border-border bg-card p-3">
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <p className="text-[11px] font-medium text-muted-foreground">Progress</p>
        <p className="text-xs text-muted-foreground">
          <span className="font-medium text-foreground">{done}</span>
          {`/${closable} closed`}
        </p>
      </div>
      <div
        className="mb-3 h-1.5 w-full overflow-hidden rounded-full bg-muted"
        role="img"
        aria-label={`${Math.round(pct)}% of closable tasks are done`}
      >
        <span
          className={`block h-full ${statusAccent({ category: "done" }).dot}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="space-y-1.5">
        {orderedCategories(counts).map((category) => (
          <div
            key={category}
            className="flex items-center justify-between text-xs"
          >
            <span className="flex items-center gap-1.5 text-muted-foreground">
              <span
                className={`h-2 w-2 rounded-full ${statusAccent({ category }).dot}`}
              />
              {CATEGORY_LABELS[category] ?? category}
            </span>
            <span className="text-foreground">
              {counts[category] ?? 0}
            </span>
          </div>
        ))}
      </div>
      {cancelled > 0 ? (
        <p className="mt-2 text-[11px] text-muted-foreground">
          {cancelled} cancelled — excluded from the count above.
        </p>
      ) : null}
    </div>
  );
}

export default function NodeDashboard({
  summary,
  onOpen,
  stuck,
  load,
  throughput,
  finished,
  outlook,
  onReport,
  onHistory,
  personal = false,
  personalPlaces,
}: {
  summary: NodeSummary;
  /** OP-12b — the summary is the private space. Its empty state names a folder. */
  personal?: boolean;
  /** The live folders and projects under the personal root, from the tree the page holds. */
  personalPlaces?: number;
  /** Drill into a child. The tree selection and this view stay in step. */
  onOpen: (id: string) => void;
  /**
   * §9.12.7's four questions, scoped to THIS node.
   *
   * ⚠️ Each is independently nullable, and null draws nothing. A rejected
   * read must never render as zeroes — "no stuck work" and "we could not
   * ask" are opposite findings that look identical as a 0.
   */
  stuck?: StuckReport | null;
  load?: LoadReport | null;
  throughput?: ThroughputReport | null;
  finished?: FinishedReport | null;
  /** Wave 7 — will this land, and when. Its own refusals are findings. */
  outlook?: OutlookReport | null;
  /**
   * WS-27bn R5b-2. "Report on this" opens the report builder with this node
   * as the scope. The page navigates to the address, which `reportLink`
   * builds. No prop, no control.
   */
  onReport?: (href: string) => void;
  /**
   * WS-39 LOG-1. Opens the history of this project. The page passes it only
   * while the feature is on for the company. No prop, no line.
   */
  onHistory?: (project: { id: string; name: string }) => void;
}) {
  const level = summary.level;
  // ⚠️ `by_category` is typed as present and is not guaranteed to be. A summary
  // without it threw here and took the pane with it (measured 2026-09-03).
  // Every read below already handles a missing COUNT, so an empty object is the
  // shape the rest of this function was written for.
  const by = summary.by_category ?? {};
  /**
   * ⚠️ Every field below is TYPED as present and none is guaranteed to be.
   * `api.call` casts the roll-up rather than validating it, so one absent key
   * threw and took the whole pane with it. `hasChildren` keeps the difference
   * the empty state needs: absent means the server did not say, `[]` means it
   * said none.
   */
  const hasChildren = Array.isArray(summary.children);
  const children = hasChildren ? summary.children : [];
  /**
   * The lines the children column draws — the node's OWN work first, then
   * its children. `dashboardRows` holds the rule and the reasoning, and
   * `dashboardRows.test.ts` pins it. The column is empty exactly when a
   * leaf project has no subprojects, which is what `EMPTY_COPY` describes.
   */
  const rows = dashboardRows(summary);
  const reconciles = rowsReconcile(summary);
  const unaccounted =
    (summary.tasks ?? 0) -
    rows.reduce((sum, r) => sum + (r.kind === "own" ? r.tasks : r.child.tasks), 0);
  const done = by.done ?? 0;
  const inProgress = by.in_progress ?? 0;
  // "To do" in the wide sense a reader means it: everything not yet started.
  const todo = (by.todo ?? 0) + (by.backlog ?? 0) + (by.triage ?? 0);

  return (
    <div className="flex-1 overflow-y-auto p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <p className="text-[11px] font-medium text-muted-foreground">
          {LEVEL_TITLES[level]}
        </p>
        {onReport ? (
          <Button
            variant="secondary"
            size="sm"
            icon="FileText"
            className="shrink-0"
            aria-label={`${REPORT_ON_THIS}: ${summary.name}`}
            // WS-64 OP-11 — My tasks is no node, so its report is "My day",
            // the report about its reader (`myDayLink`).
            onClick={() => onReport(level === "mine" ? myDayLink() : nodeReportLink(summary.id))}
          >
            {REPORT_ON_THIS}
          </Button>
        ) : null}
      </div>

      {onHistory && (level === "project" || level === "subproject") ? (
        <ProjectHistoryLine
          projectId={summary.id}
          onOpen={() => onHistory({ id: summary.id, name: summary.name })}
        />
      ) : null}

      {/* WS-39 LP-1a: the newest update of a project, from the same read as
          the roll-up (`summary.latest_update`), so nothing moves when it
          arrives. No key (the flag is off) and null (no update) draw nothing
          and keep no space. */}
      {(level === "project" || level === "subproject") && summary.latest_update ? (
        <ProjectUpdateLine update={summary.latest_update} />
      ) : null}

      {/* ⚠️ SIX tiles, and six is why the orphan is gone. Five divided by
          neither 2 nor 3, so the last tile used to sit alone on its own row
          at phone and tablet width — an orphan, which reads as a tile that
          failed to load. Six divides by both, and the `col-span` patch that
          papered over it is deleted rather than kept beside the real fix. */}
      {level === "mine" ? (
        <MineStrip summary={summary} throughput={throughput} />
      ) : (
      <div className="mb-5 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        <Stat
          label={
            level === "portfolio"
              ? "Spaces"
              : level === "project" || level === "subproject"
                ? "Subprojects"
                : // OP-12b — the private space holds folders AND projects.
                  personal
                  ? "Folders and projects"
                  : "Projects"
          }
          value={
            level === "portfolio"
              ? // `children` is typed as present and is not guaranteed to be.
                // Absent means the server did not say, which is a dash, not 0.
                (hasChildren ? children.length : undefined)
              : personal
                ? // OP-12b: every live folder and project under the root, at any depth.
                  personalPlaces
              : summary.projects
          }
        />
        {/* ⚠️ OPEN work, and it matches the sidebar. The row beside a node there
            counts open tasks (not done, not cancelled), and this tile used to
            count EVERY task, so one node showed two numbers (owner,
            2026-10-30). The rows below still add up to the total of the node:
            Open, Done and cancelled together. The title says so. */}
        <Stat
          label="Open"
          value={summary.tasks == null ? undefined : openCount(summary)}
          title={
            hasChildren && children.length > 0
              ? "Tasks not done or cancelled, the node's own included. Open, Done and cancelled add up to the rows below."
              : "Tasks not done or cancelled in this scope."
          }
        />
        <Stat label="To do" value={todo} />
        <Stat label="In progress" value={inProgress} />
        <Stat label="Done" value={done} title="Tasks that are delivered." />
        <Stat
          label="Overdue"
          value={summary.overdue}
          tone={
            summary.overdue > 0
              ? statusAccent({ category: "cancelled" }).text
              : undefined
          }
        />
      </div>
      )}

      <div className="grid grid-cols-1 items-start gap-4 md:grid-cols-5">
        <div className="md:col-span-3">
          {rows.length > 0 ? (
            <div className="space-y-1.5">
              {/* The next step, named: what this node holds, and how many. */}
              {children.length > 0 && level !== "mine" ? (
                <h3
                  data-testid="node-children-heading"
                  className="px-1 pb-0.5 text-xs font-medium text-muted-foreground"
                >
                  {level === "portfolio"
                    ? "Spaces"
                    : level === "project" || level === "subproject"
                      ? "Subprojects"
                      : personal
                        ? "Folders and projects"
                        : "Projects"}{" "}
                  ({children.length})
                </h3>
              ) : null}
              {rows.map((row) =>
                row.kind === "own" ? (
                  <OwnRow key="__own" row={row} level={level} />
                ) : (
                  <ChildRow
                    key={row.child.id}
                    child={row.child}
                    level={level}
                    onOpen={onOpen}
                  />
                )
              )}
              {/* ⚠️ The guard the original defect had no way to trip. Twelve
                  tasks went missing from this column in silence, and every
                  number on the page stayed individually correct. A surface
                  that can lose a figure should be able to SAY it lost one,
                  rather than leave the reader to do arithmetic that fails. */}
              {!reconciles ? (
                <p className="px-1 pt-1 text-[11px] text-muted-foreground">
                  These rows do not account for {unaccounted}{" "}
                  {unaccounted === 1 ? "task" : "tasks"} the figures above
                  count.
                </p>
              ) : null}
            </div>
          ) : (
            <p className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-sm text-muted-foreground">
              {emptyCopy(summary, { personal })}
            </p>
          )}
        </div>
        <div className="md:col-span-2">
          {(summary.tasks ?? 0) > 0 ? <ProgressCard summary={summary} /> : null}
        </div>
      </div>

      {/* ⚠️ The four §9.12.7 questions, for THIS node — owner ask
          2026-09-17. They have accepted a node scope since the portfolio
          slice; until now only the Analytics pane asked, so every project
          and subproject dashboard stopped at a roll-up and a progress bar.

          Rendered only when there is work to describe. Four panels of
          nothing on an empty project is a page that looks broken rather
          than a project that has not started. */}
      {/* ⚠️ A LAYOUT THAT STOPS. Photographed 2026-09-17 with every analytics
          read rejected: the roll-up drew, and then the page simply ended in
          a screen of empty space. Each panel correctly renders nothing rather
          than zeroes — but ALL of them rendering nothing is indistinguishable
          from a project with nothing to say, and the reader cannot tell which
          they are looking at. Rule 8 of the visual-review catalogue. */}
      {(summary.tasks ?? 0) > 0 &&
      !stuck && !load && !throughput && !finished && !outlook ? (
        <p className="mt-5 rounded-lg border border-dashed border-border px-3 py-4 text-center text-[11px] text-muted-foreground">
          Analytics could not be loaded just now. The figures above are
          unaffected — they come from a different read.
        </p>
      ) : null}

      {(summary.tasks ?? 0) > 0 && (
        <div className="mt-5 grid grid-cols-1 gap-3 lg:grid-cols-2">
          {/* ⚠️ The forecast leads. It is the one panel that answers the
              question an executive opened this page to ask, and the other
              four are how it got there. */}
          {outlook ? (
            <div className="lg:col-span-2">
              <OutlookPanel data={outlook} />
            </div>
          ) : null}
          {load ? <LoadPanel data={load} /> : null}
          {stuck ? <StuckPanel data={stuck} /> : null}
          {throughput ? <ThroughputPanel data={throughput} /> : null}
          {finished ? <FinishedPanel data={finished} /> : null}
        </div>
      )}
    </div>
  );
}
