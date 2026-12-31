"use client";

/**
 * Projects · the filter bar and saved-view chips (WS-27k).
 *
 * Spec: `project-docs/specs/project_management_app.md` §11.2 item 3.
 *
 * *"My open bugs in Ops, grouped by assignee"* — this is where that sentence
 * gets typed. Filters go to the server (`routes/projects/filters.py` turns them
 * into WHERE clauses, so paging stays correct); grouping is applied in the
 * browser by `lib/grouping.groupTasks`.
 *
 * A saved view is nothing more than these controls' state written to
 * `pm_views.config`, which is why applying one and typing the same thing by
 * hand must produce an identical board — `toConfig`/`fromConfig` are each
 * other's inverse and their round trip is tested.
 *
 * ## The dirty-view row (WS-27ab item 2)
 *
 * Applying a view and then touching a control used to **drop the association**:
 * `activeViewId` was set to `null` on the first keystroke, so the chip went
 * dark and the only way back to what had been saved was to click the chip
 * again and lose the edit. There was no way to say *keep this*.
 *
 * Now the association survives the edit and the bar says so: the chip keeps a
 * dot, and a row appears offering **Update view · Save as new · Reset**.
 * Whether the state has diverged is `grouping.viewDivergence` — ONE pure
 * function reading the `toConfig`/`fromConfig` round trip, never a comparison
 * written here. A comparison in this file would be a second opinion about what
 * a view IS, and the two would disagree the first time the config grew a key.
 */

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import ExportMenu from "@/components/ExportMenu";
import Button from "@/components/ui/Button";
import type { ExportFormat } from "@/lib/export";
import { Input } from "@/components/ui/Input";
import SelectButton, { OFF_DEFAULT } from "@/components/ui/SelectButton";
import { Checkbox } from "@/components/ui/Checkbox";
import { useEffect, useRef, useState } from "react";

import { milestoneWord } from "@/lib/memberWords";
import { useMilestoneFlag } from "@/lib/useMilestoneFlag";
import { HOLD_FILTERS, type HoldFocus } from "../lib/agentRuns";
import type { FieldRow, TagRow, ViewRow } from "../lib/api";
import {
  type BoardLanes,
  DEFAULT_GROUP_BY,
  EMPTY_FILTERS,
  type Filters,
  GROUP_OPTIONS,
  drawnAxis,
  type GroupBy,
  type SubtaskMode,
  UNSET,
  describeDivergence,
  isFiltered,
  labelWith,
  searchOpen,
  viewDivergence,
} from "../lib/grouping";
import { type ViewMode, honoursGroupBy, honoursLanes } from "../lib/commands";
import { exportNote, ISSUES_FILTER_LABEL, ISSUES_FILTER_TITLE } from "../lib/githubRepo";
import {
  DEFAULT_SHOWN,
  FIELD_KEYS,
  FIELD_LABELS,
  customFieldKey,
  sameFieldSet,
  toggleField,
} from "../lib/shownFields";
import {
  SUBTASK_MODE_LABELS,
  defaultSubtaskMode,
  subtaskModesFor,
} from "../lib/subtaskView";
import { byUsage, chipClass } from "../lib/tags";
import { FINISHED_WORDS } from "@/app/tasks/lib/viewTitles";
import { CATEGORY_LABEL, EDITABLE_CATEGORIES, NOT_FINISHED } from "@/lib/statusCategory";

/**
 * The stage filter's options. The labels come from `lib/statusCategory.ts`,
 * the one place a category is named, which My Tasks' Next Actions groups
 * read too. This file held a third copy of them until 2026-09-24.
 *
 * "Stage", never "status": this filters by the CATEGORY, which is what the
 * "Group by stage" option below calls it. A status is a lane's own name.
 */
export const CATEGORIES: Array<[string, string]> = [
  ["", "Any stage"],
  // §9.8.5: "See them" of a finished project opens its board on this.
  [NOT_FINISHED, FINISHED_WORDS.notFinished],
  ...EDITABLE_CATEGORIES.map((c): [string, string] => [c, CATEGORY_LABEL[c]]),
];


/**
 * Each axis control says what it DOES, so it needs no label beside it.
 *
 * "Any status" and "Anyone" already read this way and the two axis controls did
 * not: a bare "Status" next to a bare "No lanes" is two controls whose meaning
 * lived in a `<label>` that the flex row then had to carry. Folding the verb
 * into the option text removes two elements from the busiest row in the app.
 */
export const GROUP_OPTION_LABELS: Record<GroupBy, string> = {
  status: "Group by status",
  // "Stage", never "category". The database column is `category`; the word a
  // member uses for Backlog / To do / In progress / Done is a stage, which is
  // what `statusCategory.ts` calls it throughout its own prose.
  category: "Group by stage",
  assignee: "Group by assignee",
  project: "Group by project",
  importance: "Group by priority",
  tag: "Group by tag",
  agent: "Group by agent state",
  milestone: "Group by milestone",
  none: "No grouping",
};

export const LANE_OPTION_LABELS: Record<GroupBy, string> = {
  status: "Lanes by status",
  category: "Lanes by stage",
  assignee: "Lanes by assignee",
  project: "Lanes by project",
  importance: "Lanes by priority",
  tag: "Lanes by tag",
  agent: "Lanes by agent state",
  milestone: "Lanes by milestone",
  none: "No lanes",
};

/**
 * A control that is NOT at its default wears the house active pair
 * (`OFF_DEFAULT`, from `SelectButton.tsx`, so My Tasks' row wears the same).
 *
 * `bg-primary/10 text-primary` is the measured norm for active/selected across
 * this tree (`AGENTS.md` rule 6), and it is the same primary the pressed
 * buttons in this row use — tinted rather than filled, because a select still
 * has to read as a field you can open.
 *
 * The row then answers "what have I changed?" at a glance. Before this, a board
 * grouped by assignee looked exactly like a board grouped by status until you
 * read the control.
 *
 * ⚠️ Colour only, and never a cue that changes the control's BOX. Every item
 * in this row is a fixed width, so a cue that changed one control's geometry
 * would re-wrap the row each time a filter changed.
 *
 * ⚠️ This note used to read *"the search field is `flex-1` and absorbs
 * whatever its siblings give up"*, which was true and was also the defect.
 * The box paid for every sibling that appeared: measured 2026-09-18 on `main`,
 * the Clear button took **74px** off it at 1920px, and its width ran
 * 262 / 238 / 214px at 1280 / 1440 / 1600 — NARROWER as the window grew. It is
 * 256px at all four now, and Clear costs it 0px. Do not give anything in this
 * row `flex-1` again.
 *
 * A weight cue is unavailable for a different reason: `.cc-control` sets
 * `font-weight` from `--label-weight` in unlayered CSS, which beats a utility
 * class.
 */
export const AT_DEFAULT = "";


export interface Props {
  filters: Filters;
  onFilters: (next: Filters) => void;
  /**
   * The canvas on screen — it decides which grouping axes this bar OFFERS.
   * `honoursGroupBy` / `honoursLanes` own that table; the bar does not carry
   * its own opinion about what a canvas can draw.
   */
  mode: ViewMode;
  /**
   * The selected node's board spans more than one project — i.e. it has
   * descendant projects (`tree.spansMultipleProjects`). False on a leaf, and
   * on a project with no subprojects, where grouping by project would always
   * yield exactly one group.
   */
  spansProjects: boolean;
  groupBy: GroupBy;
  onGroupBy: (next: GroupBy) => void;
  /** WS-39 EM-7: offer the milestone axis (`PROJECTS_PLAN_VIEW_ORGS`). */
  milestonesOn?: boolean;
  /**
   * WS-27y — the board's second axis and the lane state that travels with a
   * view. The whole object, not just the axis: WS-27ab's divergence check
   * needs the collapsed lanes too, and two props that must agree is one prop
   * too many (`grouping.BoardLanes`'s own note).
   */
  lanes: BoardLanes;
  onSubGroupBy: (next: GroupBy) => void;
  /**
   * D-PM-38 — the canvas's EFFECTIVE Subtasks mode, and the member's change.
   * The page resolves the mode (`subtaskView.effectiveSubtaskMode`) and saves
   * a change to the member's overlay on the view. The bar only draws it.
   */
  subtasks: SubtaskMode;
  onSubtasks: (next: SubtaskMode) => void;
  /** The signed-in member's address, for the "Me" option. Empty while loading. */
  me: string;
  /**
   * WS-27af — who the assignee filter offers, from the tasks in this project.
   *
   * ⚠️ Must be built from an UNFILTERED task set (`grouping.assigneesIn` says
   * why): derived from the rows currently on screen it collapses to whoever is
   * already selected, and the filter becomes one you cannot leave.
   */
  people: readonly string[];
  /** WS-27m — the project's registered tags, for the tag row. */
  tags: TagRow[];
  /**
   * How many tasks are on the shelf, under the filters now in force.
   *
   * `null` while it is unknown — the chip then shows no number rather than
   * a confident zero, because "0" and "not counted yet" are different
   * claims and only one of them means the archive is empty.
   */
  archivedCount?: number | null;
  /** See TaskBoard's prop of the same name. */
  personLabels?: ReadonlyMap<string, string>;
  /** WS-27x — the view's shown fields: the table's columns AND the chip gate. */
  shownFields: readonly string[];
  onShownFields: (next: string[]) => void;
  /** WS-27l — the project's custom field definitions, offered in the picker. */
  fields: FieldRow[];
  views: ViewRow[];
  activeViewId: string | null;
  onApplyView: (view: ViewRow) => void;
  onSaveView: (name: string) => void;
  onDeleteView: (view: ViewRow) => void;
  /** WS-27ab — write what is on screen into the view that is applied. */
  onUpdateView: (view: ViewRow) => void;
  /** Saving needs a project to hang the view off. */
  canSave: boolean;
  /**
   * WS-27ae — export the filter that is on screen, with the columns it shows.
   * Lives in this bar because that is where the filter and the field set are
   * chosen: an Export button anywhere else would look like it exported the
   * project rather than the view.
   */
  onExport: (format: ExportFormat) => Promise<void>;
  /**
   * WS-55 EA-12c — the "Waiting on me" filter: tasks whose agent waits for
   * the viewer. Absent while the agent-run routes are off, and then the bar
   * draws no button. It is page state, not a saved-view key: this slice
   * filters the loaded rows in the browser (`agentRuns.isWaitingOnMe`).
   */
  waitingOnMe?: boolean;
  onWaitingOnMe?: (next: boolean) => void;
  /**
   * SP-2a — the Epic filter: the epic whose tasks the board shows, or "".
   * Page state, not a saved-view key. Absent when the project holds no epic,
   * and then the bar draws no control.
   */
  epic?: string;
  epics?: readonly { value: string; label: string }[];
  onEpic?: (next: string) => void;
  /**
   * WS-55 EA-13e (EA3-43, EA3-49) — the "Agent work" filter: tasks that an
   * agent worked on, by the rule of `agent_worked.py`. Page state like
   * "Waiting on me", and it shows with it.
   */
  agentWork?: boolean;
  onAgentWork?: (next: boolean) => void;
  /**
   * SW-5 — "Held by an agent" and "Free": who holds the task. The server
   * filters by the lease (`agent_focus=held|free`). Page state, never a
   * saved-view key, and it shows with "Waiting on me".
   */
  holdFocus?: HoldFocus | null;
  onHoldFocus?: (next: HoldFocus | null) => void;
  /**
   * SF-7a (task 4380) — the Issues filter: the tasks that came from the GitHub
   * repository that links to this project. Page state, never a saved-view key.
   * Absent without a link, and off the list and the board.
   */
  fromIssues?: boolean;
  onFromIssues?: (next: boolean) => void;
}

export function FilterBar({
  filters,
  onFilters,
  mode,
  spansProjects,
  groupBy,
  onGroupBy,
  milestonesOn = false,
  lanes,
  onSubGroupBy,
  subtasks,
  onSubtasks,
  me,
  people,
  tags,
  archivedCount,
  personLabels,
  shownFields,
  onShownFields,
  fields,
  views,
  activeViewId,
  onApplyView,
  onSaveView,
  onDeleteView,
  onUpdateView,
  canSave,
  onExport,
  waitingOnMe = false,
  onWaitingOnMe,
  epic = "",
  epics = [],
  onEpic,
  agentWork = false,
  onAgentWork,
  holdFocus = null,
  onHoldFocus,
  fromIssues = false,
  onFromIssues,
}: Props) {
  const word = milestoneWord(useMilestoneFlag());
  const subGroupBy = lanes.subGroupBy;
  // WS-39 EM-7: with the flag off a stored milestone axis draws as the default.
  // The stored value stays, so a saved view does not read as changed.
  const shownAxis = drawnAxis(groupBy, milestonesOn);
  const shownSub = drawnAxis(subGroupBy, milestonesOn, "none");

  /**
   * The axes worth offering here.
   *
   * "Project" drops out on a node with no descendant projects, where it can
   * only ever produce one group. ⚠️ It stays if it is the CURRENT value —
   * removing the selected option from a `<select>` renders it blank, and a
   * saved view that grouped by project is honoured rather than silently
   * rewritten when you open it on a leaf. So you can switch away from it and
   * not back, which is exactly the availability the tree describes.
   */
  const axisOffered = (option: GroupBy, current: GroupBy): boolean =>
    (option !== "project" || spansProjects || current === "project") &&
    // WS-55 EA-13e: the agent axis is offered while the agent routes are on,
    // or when it is already the current value (a saved view is honoured).
    (option !== "agent" || Boolean(onWaitingOnMe) || current === "agent") &&
    // WS-39 EM-7: only where the plan view is on. My tasks passes nothing.
    (option !== "milestone" || milestonesOn);
  // The search box is held locally and pushed up on a delay. Refetching on
  // every keystroke turns a five-letter word into five round trips, and the
  // board flickering through four wrong answers reads as a broken filter.
  const [draft, setDraft] = useState(filters.q);
  // H-94 direction 3 — the search field is an icon until it is asked for.
  // ⚠️ `opened` is the TOGGLE, never the answer: `searchOpen` refuses to close
  // over text, so a live `q` keeps the field on screen whatever this holds.
  // See `grouping.searchOpen` for why that rule lives there and not here.
  const [opened, setOpened] = useState(false);
  const searchField = useRef<HTMLInputElement | null>(null);
  const [naming, setNaming] = useState(false);
  const [viewName, setViewName] = useState("");
  // WS-27x — the shown-fields picker's popover.
  const [pickingFields, setPickingFields] = useState(false);
  // WS-27ae — the export is a round trip that can REFUSE (a filter wider than
  // the server's row cap answers 422 rather than handing back a partial file),
  // so `ExportMenu` says "working" while it runs, and it is never a link.

  useEffect(() => setDraft(filters.q), [filters.q]);

  // A field you have to click into twice is a field you stop using. Focus on
  // the OPEN edge only — keyed to `opened`, not to `open`, so re-rendering
  // while somebody types in a field that a live `q` is holding open does not
  // keep stealing the caret back to the start.
  useEffect(() => {
    if (opened) searchField.current?.focus();
  }, [opened]);

  useEffect(() => {
    if (draft === filters.q) return;
    const timer = setTimeout(() => onFilters({ ...filters, q: draft }), 300);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft]);

  const set = (patch: Partial<Filters>) => onFilters({ ...filters, ...patch });

  /**
   * A filtered-to address that is neither "me" nor anyone with work here.
   *
   * A saved view can name somebody whose tasks have all closed, or who has
   * left. The `<select>` would then have no matching option, render BLANK, and
   * read as "Anyone" while the filter is still applied — the worst outcome, a
   * control lying about the state it is in. Given its own option instead.
   */
  const chosen = filters.assignee.trim();
  const orphanAssignee =
    chosen &&
    chosen.toLowerCase() !== me.toLowerCase() &&
    !people.some((who) => who.toLowerCase() === chosen.toLowerCase())
      ? chosen
      : null;

  // Resolved from the list rather than trusted: `activeViewId` outlives a
  // project switch and a delete, and a chip lit for a view that is no longer
  // in `views` would offer to update something that is not there.
  // ⚠️ `opened || there is text` — and the text wins. `searchOpen` carries why.
  const open = searchOpen({ opened, draft });

  const activeView = views.find((view) => view.id === activeViewId) ?? null;
  const drift = activeView
    ? viewDivergence({ filters, groupBy, lanes, shownFields }, activeView.config)
    : { dirty: false, changed: [] as never[] };

  return (
    <div className="border-b border-border px-3 py-2">
      <div className="flex flex-wrap items-center gap-2">
        {/* ── Search, collapsed to its icon (H-94 direction 3) ─────────────
            Owner, 2026-08-26: the field collapses to an icon at the left of
            the row, carries no placeholder, and a click opens the real field.

            ⚠️ **NO MOTION.** Owner directive the same day, restated in H-94:
            a `MOTION.md` landed in this tree and the owner removed it. This is
            a state change, and it has no duration and no easing curve. Do not
            add one, and do not re-open the question without asking.

            ⚠️ **The width is FIXED, and that is the second defect on this row
            being closed.** The box used to be `min-w-[10rem] flex-1` — the one
            growing item in a `flex flex-wrap` container, so it paid for every
            sibling that appeared. Measured before this change: the Clear
            button took **76px** from it at 1920px, and 0px at 1280, 1440 and
            1600, where the row wraps and the two land on different lines. A
            search box that changes width when you filter is a search box that
            moves under the cursor. No item in this row grows now, so no
            sibling can charge another for appearing. */}
        {open ? (
          <div className="w-64">
            <Input
              ref={searchField}
              icon="Search"
              inputSize="sm"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              // ⚠️ No placeholder (owner). `aria-label` is what names this
              // field now, so it is not decoration — remove it and the control
              // is unreachable by name.
              aria-label="Search tasks"
              onKeyDown={(e) => {
                if (e.key === "Escape") setOpened(false);
              }}
              // Closing on blur is safe ONLY because `searchOpen` refuses to
              // close over text. A field holding a live `q` stays open here.
              onBlur={() => setOpened(false)}
            />
          </div>
        ) : (
          // `secondary`, matching Overdue and Watching beside it — a bordered
          // box reads as a control you can press. A ghost icon in a row of
          // bordered ones reads as decoration, and this one is the only way
          // back to the field.
          <Button
            variant="secondary"
            size="icon-sm"
            icon="Search"
            aria-label="Search tasks"
            aria-expanded={false}
            title="Search titles and descriptions"
            onClick={() => setOpened(true)}
          />
        )}

        {/* ⚠️ A BUTTON, not a select (H-94, owner 2026-08-26). These are not
            fields waiting for input — they are a current state you can
            change. `SelectButton` draws a two-headed arrow at the default and
            a single one off it, so the row answers "what have I changed?"
            from the glyphs before the colour is read. */}
        <SelectButton
          label="Stage"
          widthClass="w-[9rem]"
          className={filters.statusCategory ? OFF_DEFAULT : AT_DEFAULT}
          value={filters.statusCategory}
          onChange={(next) => set({ statusCategory: next })}
          options={CATEGORIES.map(([value, label]) => ({ value, label }))}
        />

        {/* ── Assignee (WS-27af) ───────────────────────────────────────────
            One axis, one control. This was two toggle buttons — "Mine" and
            "Unassigned" — which offered the viewer exactly two of the people
            who might hold work, and could not express "Priya's". The server
            has always accepted any address here; only the UI was narrow.

            A `Select`, matching the Status control beside it, because that is
            what this is: pick one value on one axis. It is deliberately NOT
            the directory-backed `AssigneePicker` — that control exists to
            ASSIGN, and its warnings ("away until the 20th", "more committed
            than contracted") are advice about giving someone work, which means
            nothing when you are reading it.

            "Mine" survives as an OPTION rather than a button. It still writes
            the viewer's own address rather than a server-side flag, so a saved
            view carries whose work it meant instead of resolving to whoever
            opens it later. */}
        <SelectButton
          label="Assignee"
          widthClass="w-40"
          className={
            filters.unassigned || filters.assignee ? OFF_DEFAULT : AT_DEFAULT
          }
          value={filters.unassigned ? UNSET : filters.assignee}
          onChange={(picked) => {
            // `unassigned` is its own server flag, so the two are set as a
            // pair — every path here writes both and they cannot drift into
            // "nobody's tasks, assigned to Priya".
            set(
              picked === UNSET
                ? { assignee: "", unassigned: true }
                : { assignee: picked, unassigned: false }
            );
          }}
          options={[
            { value: "", label: "Anyone" },
            ...(me ? [{ value: me, label: "Me" }] : []),
            { value: UNSET, label: "Unassigned" },
            ...people.map((who) => ({ value: who, label: labelWith(personLabels)(who) })),
            // ⚠️ A saved view can name somebody who holds nothing right now.
            // Without this row the control would show its own label and read
            // as "Anyone" while the filter is still applied — a control lying
            // about the state it is in.
            ...(orphanAssignee
              ? [{ value: orphanAssignee, label: labelWith(personLabels)(orphanAssignee) }]
              : []),
          ]}
        />
        {onEpic && epics.length ? (
          <SelectButton
            label={word.Noun}
            widthClass="w-40"
            className={epic ? OFF_DEFAULT : AT_DEFAULT}
            value={epic}
            onChange={onEpic}
            options={[{ value: "", label: `Any ${word.noun}` }, ...epics]}
          />
        ) : null}
        <Button
          variant={filters.overdue ? "primary" : "secondary"}
          size="sm"
          aria-pressed={filters.overdue}
          onClick={() => set({ overdue: !filters.overdue })}
        >
          Overdue
        </Button>
        {/*
          WS-27bk §9.12.2 — "what am I watching", beside the other toggles.

          ⚠️ A FILTER, not a fourth lens. One task store, three lenses
          (D52/D53/D54): a watched-tasks view would fork that and would compose
          with nothing. Here it stacks — "things I watch, in Ops, that are
          overdue" is one query and one chip each.

          The eye is the convention every tool that has this uses, and the
          label says "Watching" rather than "Watched" because it describes a
          standing subscription and not a past act.
        */}
        <Button
          variant={filters.watching ? "primary" : "secondary"}
          size="sm"
          icon="Eye"
          aria-pressed={filters.watching}
          onClick={() => set({ watching: !filters.watching })}
        >
          Watching
        </Button>
        {onWaitingOnMe ? (
          <Button
            variant={waitingOnMe ? "primary" : "secondary"}
            size="sm"
            icon="MessageCircleQuestion"
            aria-pressed={waitingOnMe}
            title="Tasks where an agent waits for your answer"
            onClick={() => onWaitingOnMe(!waitingOnMe)}
          >
            Waiting on me
          </Button>
        ) : null}
        {onFromIssues ? (
          <Button
            variant={fromIssues ? "primary" : "secondary"}
            size="sm"
            icon="CircleDot"
            aria-pressed={fromIssues}
            title={ISSUES_FILTER_TITLE}
            data-issues-filter=""
            onClick={() => onFromIssues(!fromIssues)}
          >
            {ISSUES_FILTER_LABEL}
          </Button>
        ) : null}
        {onAgentWork ? (
          <Button
            variant={agentWork ? "primary" : "secondary"}
            size="sm"
            icon="Bot"
            aria-pressed={agentWork}
            title="Tasks that an agent worked on: a run, or an act through an agent"
            onClick={() => onAgentWork(!agentWork)}
          >
            Agent work
          </Button>
        ) : null}
        {onHoldFocus
          ? HOLD_FILTERS.map((item) => (
              <Button
                key={item.focus}
                variant={holdFocus === item.focus ? "primary" : "secondary"}
                size="sm"
                icon={item.icon}
                aria-pressed={holdFocus === item.focus}
                title={item.title}
                data-hold-filter={item.focus}
                onClick={() => onHoldFocus(holdFocus === item.focus ? null : item.focus)}
              >
                {item.label}
              </Button>
            ))
          : null}
        {/*
          The archive, as a place you can go. Owner request, 2026-09-20.

          ⚠️ **"Only archived", not "archived too".** The gateway has both
          spellings — `include_archived` mixes filed tasks in among the live
          ones, `archived_only` shows just the filed ones. Mixed in, an
          archived task is not findable, and finding one is the entire reason
          somebody opens this. So the chip is exclusive, and the count beside
          the lanes then reads as "how much is in the archive".

          ⚠️ A FILTER, not a fourth lens — the same argument Watching makes
          above. "Archived, in Ops, tagged bug" is one query and one chip
          each, and Restore is a right-click away on the card where it was
          found.
        */}
        <Button
          variant={filters.archived ? "primary" : "secondary"}
          size="sm"
          icon="Archive"
          aria-pressed={filters.archived}
          aria-label={
            typeof archivedCount === "number"
              ? `Archived, ${archivedCount} task${archivedCount === 1 ? "" : "s"}`
              : "Archived"
          }
          title={
            filters.archived
              ? "Showing only archived tasks"
              : "Show the archive — filed tasks, which every other view hides"
          }
          onClick={() => set({ archived: !filters.archived })}
        >
          Archived
          {/* The same shape the tag chips beside it use: the label, then how
              many. It is what turns the chip from a control into a fact. */}
          {typeof archivedCount === "number" && archivedCount > 0 ? (
            <span className={filters.archived ? "ml-1" : "ml-1 opacity-70"}>{archivedCount}</span>
          ) : null}
        </Button>

        {/* Both axes are offered only where the canvas draws them. Calendar
            and Timeline honour neither, and only the board has a second
            axis — see `honoursGroupBy` / `honoursLanes`. Hiding the control
            never clears the value: switching away and back keeps the
            grouping, and a saved view carries both axes whichever canvas
            saved it. */}
        {honoursGroupBy(mode) ? (
          <SelectButton
            label="Group by"
            widthClass="w-[11rem]"
            className={shownAxis === DEFAULT_GROUP_BY ? AT_DEFAULT : OFF_DEFAULT}
            value={shownAxis}
            defaultValue={DEFAULT_GROUP_BY}
            onChange={(next) => onGroupBy(next as GroupBy)}
            options={GROUP_OPTIONS.filter((option) =>
              axisOffered(option, shownAxis)
            ).map((option) => ({
              value: option,
              label: GROUP_OPTION_LABELS[option],
            }))}
          />
        ) : null}

        {/* WS-27y — the board's second axis. The main axis is withheld from
            the options: a board laned by its own columns means nothing, and
            `fromConfig` would normalise it away anyway. */}
        {honoursLanes(mode) ? (
          <SelectButton
            label="Sub-group by (swimlanes)"
            widthClass="w-[11rem]"
            className={
              (shownSub === shownAxis ? "none" : shownSub) === "none"
                ? AT_DEFAULT
                : OFF_DEFAULT
            }
            value={shownSub === shownAxis ? "none" : shownSub}
            defaultValue="none"
            onChange={(next) => onSubGroupBy(next as GroupBy)}
            options={GROUP_OPTIONS.filter(
              (option) =>
                (option === "none" || option !== shownAxis) &&
                axisOffered(option, shownSub)
            ).map((option) => ({
              value: option,
              label: LANE_OPTION_LABELS[option],
            }))}
          />
        ) : null}

        {/* D-PM-38 — how this canvas draws a subtask. A display setting like
            the two axes, so it is the same `SelectButton`. Each canvas offers
            only the modes it can draw (`subtaskModesFor`): the board and the
            calendar have no Nested, and the timeline (Nested by D-PM-11)
            shows no control at all. Off its canvas's default, the control
            wears the same tint as the other changed controls. */}
        {subtaskModesFor(mode).length > 0 ? (
          <SelectButton
            label="Subtasks"
            widthClass="w-[11rem]"
            className={subtasks === defaultSubtaskMode(mode) ? AT_DEFAULT : OFF_DEFAULT}
            value={subtasks}
            defaultValue={defaultSubtaskMode(mode)}
            onChange={(next) => onSubtasks(next as SubtaskMode)}
            options={subtaskModesFor(mode).map((option) => ({
              value: option,
              label: SUBTASK_MODE_LABELS[option],
            }))}
          />
        ) : null}

        {/* WS-27x — which fields this view shows. ONE set feeding two
            consumers: the table's columns and every card's chip row, so
            hiding a field here silences it everywhere at once. */}
        <div className="relative">
          <Button
            variant={sameFieldSet(shownFields, DEFAULT_SHOWN) ? "secondary" : "primary"}
            size="sm"
            icon="Columns3"
            aria-expanded={pickingFields}
            onClick={() => setPickingFields((open) => !open)}
          >
            Fields
          </Button>
          {pickingFields ? (
            <div
              className="absolute right-0 z-20 mt-1 w-52 rounded-lg border border-border bg-popover p-2 shadow-md"
              onKeyDown={(e) => {
                if (e.key === "Escape") setPickingFields(false);
              }}
            >
              <div className="mb-1 flex items-center justify-between">
                <span className="text-[11px] font-medium text-foreground">
                  Shown fields
                </span>
                <Button
                  variant="text"
                  size="sm"
                  disabled={sameFieldSet(shownFields, DEFAULT_SHOWN)}
                  onClick={() => onShownFields([...DEFAULT_SHOWN])}
                >
                  Reset
                </Button>
              </div>
              <div className="max-h-64 space-y-0.5 overflow-y-auto">
                {[
                  ...FIELD_KEYS.map((key) => ({ key, label: FIELD_LABELS[key] })),
                  ...fields.map((def) => ({
                    key: customFieldKey(def),
                    label: def.name,
                  })),
                ].map(({ key, label }) => (
                  <label
                    key={key}
                    className="flex items-center gap-2 rounded px-1 py-0.5 text-xs text-foreground hover:bg-muted"
                  >
                    <Checkbox
                      checked={shownFields.includes(key)}
                      onChange={() => onShownFields(toggleField(shownFields, key))}
                      aria-label={`Show ${label}`}
                    />
                    {label}
                  </label>
                ))}
              </div>
            </div>
          ) : null}
        </div>

        {/* WS-27ae — what you export is what you are looking at: these
            filters, those columns. The house `Button`, never an `<a download>`
            dressed as one: this is a fetch whose refusal has to be shown. */}
        {/* Task 4139: the same export as Excel or CSV, from one menu. */}
        <ExportMenu
          variant="secondary"
          size="sm"
          onExport={onExport}
          what="these filters and columns"
          note={exportNote(Boolean(onFromIssues) && fromIssues)}
        />

        {isFiltered(filters) ? (
          <Button
            variant="ghost"
            size="sm"
            icon="X"
            onClick={() => onFilters(EMPTY_FILTERS)}
          >
            Clear
          </Button>
        ) : null}
      </div>

      {/* WS-27m — tag chips, only when the project has any. A row of controls
          for a feature nobody uses is a row of noise, and a project that never
          tags anything should not look like it forgot to. */}
      {tags.length ? (
        <div className="mt-2 flex flex-wrap items-center gap-1">
          {byUsage(tags)
            .slice(0, 12)
            .map((tag) => {
              const on = filters.tags.includes(tag.name);
              return (
                <button
                  key={tag.id}
                  type="button"
                  aria-pressed={on}
                  onClick={() =>
                    onFilters({
                      ...filters,
                      tags: on
                        ? filters.tags.filter((name) => name !== tag.name)
                        : [...filters.tags, tag.name],
                    })
                  }
                  className={`rounded-md px-1.5 py-0.5 text-[11px] ${
                    on
                      ? "bg-accent text-accent-foreground"
                      : chipClass(tag.color)
                  }`}
                >
                  {tag.name}
                  <span className={on ? "ml-1" : "ml-1 opacity-70"}>{tag.task_count ?? 0}</span>
                </button>
              );
            })}
        </div>
      ) : null}

      {/* Saved views. Chips rather than a dropdown: the point of saving one is
          that it is one click away, and a menu puts it two. */}
      <div className="mt-2 flex flex-wrap items-center gap-1">
        {views.map((view) => (
          <span key={view.id} className="inline-flex items-center">
            {/* The house's active token, now from the primitive (H-149).
                It was `bg-accent text-accent-foreground`, which resolves to
                a different colour per theme than every other selected thing
                in the app — so the applied view read as "selected" in one
                theme and as "highlighted" in the next. That correction is
                what `SELECTED.ghost` now carries for everybody. */}
            <Button
              variant="ghost"
              size="none"
              radius="keep"
              selected={view.id === activeViewId}
              onClick={() => onApplyView(view)}
              className="rounded-l-md px-2 py-1 text-xs"
            >
              {view.name}
              {/* WS-27ab — the edited marker. A dot rather than a word: the
                  row below says what changed, and this only has to answer
                  "is this chip still telling the truth". */}
              {view.id === activeViewId && drift.dirty ? (
                <span
                  className="ml-1 align-middle text-[10px]"
                  aria-label="edited since it was saved"
                  title="Edited since it was saved"
                >
                  ●
                </span>
              ) : null}
            </Button>
            <button
              type="button"
              aria-label={`Delete view ${view.name}`}
              title={`Delete view ${view.name}`}
              onClick={() => onDeleteView(view)}
              className="rounded-r-md px-1 py-1 text-muted-foreground hover:bg-muted"
            >
              <Icon name="X" size={11} />
            </button>
          </span>
        ))}

        {naming ? (
          <form
            className="flex items-center gap-1"
            onSubmit={(event) => {
              event.preventDefault();
              const name = viewName.trim();
              if (!name) return;
              onSaveView(name);
              setViewName("");
              setNaming(false);
            }}
          >
            <Input
              autoFocus
              inputSize="sm"
              value={viewName}
              onChange={(e) => setViewName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Escape") setNaming(false);
              }}
              placeholder="View name"
              aria-label="View name"
            />
            <Button type="submit" size="sm">
              Save
            </Button>
          </form>
        ) : canSave ? (
          <Button
            variant="text"
            size="sm"
            icon="Bookmark"
            disabled={
              !isFiltered(filters) &&
              groupBy === "status" &&
              subGroupBy === "none" &&
              sameFieldSet(shownFields, DEFAULT_SHOWN)
            }
            title={
              !isFiltered(filters) &&
              groupBy === "status" &&
              subGroupBy === "none" &&
              sameFieldSet(shownFields, DEFAULT_SHOWN)
                ? "Filter, regroup or change the fields first — an untouched view is the board"
                : "Save these filters as a view"
            }
            onClick={() => setNaming(true)}
          >
            Save view
          </Button>
        ) : null}

        {isFiltered(filters) ? (
          <Badge tone="primary" icon="Filter">
            filtered
          </Badge>
        ) : null}
      </div>

      {/* WS-27ab — the dirty-view row. Three ways out and no fourth:
          keep the change on this view, keep it as a new one, or throw it away.
          Reset re-applies the SAVED config through the same `onApplyView` the
          chip uses — one path back, so "reset" and "click the chip again"
          cannot come to mean different things. */}
      {activeView && drift.dirty ? (
        <div className="mt-2 flex flex-wrap items-center gap-2 rounded-md border border-border bg-muted px-2 py-1.5">
          <Icon name="PencilLine" className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
          <p className="min-w-0 flex-1 text-[11px] text-foreground">
            <span className="font-medium">{activeView.name}</span> has unsaved
            changes to its {describeDivergence(drift.changed)}.
          </p>
          <Button size="sm" icon="Save" onClick={() => onUpdateView(activeView)}>
            Update view
          </Button>
          <Button
            variant="secondary"
            size="sm"
            // `Plus`, not the `Bookmark` on the Save-view button beside it:
            // Bookmark has no entry in `icon-data/registry.json`, so it draws
            // the Lucide glyph under Fluent and Material. Fixing the existing
            // one is a registry ticket; adding a second is a choice.
            icon="Plus"
            disabled={!canSave}
            title={
              canSave
                ? "Save these settings as a second view"
                : "Saving needs a project selected"
            }
            onClick={() => {
              setViewName(`${activeView.name} copy`);
              setNaming(true);
            }}
          >
            Save as new
          </Button>
          <Button
            variant="ghost"
            size="sm"
            icon="RotateCcw"
            title={`Go back to ${activeView.name} as it was saved`}
            onClick={() => onApplyView(activeView)}
          >
            Reset
          </Button>
        </div>
      ) : null}
    </div>
  );
}
