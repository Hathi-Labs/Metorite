/**
 * Projects · grouping and the filter query (WS-27k).
 *
 * *"My open bugs in Ops, grouped by assignee"* — the grouping half. Filters are
 * SQL and live on the gateway (`routes/projects/filters.py`); grouping is
 * presentation and belongs here, over rows the list endpoint now returns with
 * their assignees attached.
 *
 * Everything is a pure function over plain data: what a board draws is easy to
 * get subtly wrong (a task with two assignees, a task with none, a lane with
 * nothing in it) and each of those is one assertion here.
 */

import { STATUS_CATEGORIES, categoryLabel, orderedLanes } from "@/lib/statusCategory";
import { statusLaneOf } from "./statusOrder";
import { personDisplayName } from "@/lib/personName";

import { AGENT_LANES, agentLaneKey } from "./agentRuns";
import type { StatusRow, TaskRow } from "./api";
import { type MilestoneHead, milestoneGroups } from "./milestoneGroups";
import { MATRIX_LEVELS, cellLabel, taskCell } from "./matrix";
import {
  DEFAULT_SHOWN,
  sameFieldSet,
  sanitizeShownFields,
} from "./shownFields";

export type GroupBy =
  | "status"
  | "category"
  | "assignee"
  | "project"
  | "importance"
  | "tag"
  // WS-55 EA-13e (EA3-43): the agent state of a row, in the lanes of
  // `agentRuns.AGENT_LANES`. A drop between two of them writes nothing.
  | "agent"
  // WS-39 EM-7: the milestone of a task, in `milestoneGroups`. It is offered
  // only while the plan view is on for the org (`drawnAxis`).
  | "milestone"
  | "none";

/** Mirrors the gateway's `filters.GROUP_BY`. */
export const GROUP_OPTIONS: GroupBy[] = [
  "status",
  "category",
  "assignee",
  "project",
  "importance",
  "tag",
  "agent",
  "milestone",
  "none",
];

// ⚠️ There is deliberately NO label map here. `FilterBar` owns the axis
// wording, and it folds the verb into each option ("Group by stage", "Lanes by
// stage") for a reason its own docstring gives. A bare noun map beside it would
// be a fourth copy of the same vocabulary with nobody reading it — I wrote one,
// found it had no caller, and deleted it.

/**
 * The board's grouping axis when nobody has chosen one.
 *
 * Named ONCE because two places default it — this module's `fromConfig`, for a
 * saved view whose config never stored an axis, and `page.tsx`'s initial state.
 * They were two string literals that had to agree. A default that disagrees
 * with itself re-groups a board on the second visit.
 */
export const DEFAULT_GROUP_BY: GroupBy = "status";

/**
 * The axis a canvas draws. With the plan view off, a stored `milestone` draws
 * as *fallback*, and the stored value stays as it is (WS-39 EM-7).
 */
export function drawnAxis(axis: GroupBy, planOn: boolean, fallback: GroupBy = DEFAULT_GROUP_BY): GroupBy {
  return axis === "milestone" && !planOn ? fallback : axis;
}

export interface TaskGroup {
  /** Stable identity — a status id, an address, a project id, or a sentinel. */
  key: string;
  label: string;
  tasks: TaskRow[];
  /** WS-39 EM-7: the header of a milestone group. */
  milestone?: MilestoneHead;
  /** Draw the group with no task in it, so that work can be added to it. */
  keepEmpty?: boolean;
}

/** The bucket for "this task has no value for the thing we grouped by". */
export const UNSET = "__unset__";

export interface Filters {
  q: string;
  statusCategory: string;
  assignee: string;
  unassigned: boolean;
  overdue: boolean;
  /**
   * WS-27bk §9.12.2 — only tasks the VIEWER watches.
   *
   * A boolean, never an address. The server resolves it to whoever is asking,
   * so one shared saved view shows each person their own subscriptions.
   */
  watching: boolean;
  /**
   * The archive, as a place you can go.
   *
   * ⚠️ **"Only archived", not "archived too".** The gateway has both —
   * `include_archived` mixes filed tasks in with live ones, and
   * `archived_only` shows just the filed ones. Mixed in, an archived task is
   * not findable, and finding one is the entire reason somebody opens this.
   * Restoring it is then a right-click away, on the card where they found it.
   */
  archived: boolean;
  /** WS-27m — ANY of these tags. `tags_all` on the wire is not exposed here yet. */
  tags: string[];
}

/**
 * WS-27y — the board's second axis, and the lane state that travels with a view.
 *
 * One object rather than three loose values because they only mean anything
 * together: a collapsed-lane list without its axis is a list of keys from a
 * board that no longer exists.
 */
export interface BoardLanes {
  /** Sub-grouping axis drawn as swimlane rows. `"none"` = a flat board. */
  subGroupBy: GroupBy;
  /** Lane keys the viewer folded shut. Persisted with the view, like filters. */
  collapsedLanes: string[];
  /** Draw lanes with nothing in them. Off by default — an empty lane is noise. */
  showEmptyLanes: boolean;
}

export const NO_LANES: BoardLanes = {
  subGroupBy: "none",
  collapsedLanes: [],
  showEmptyLanes: false,
};

/**
 * D-PM-38 — how a view draws a subtask: under its parent, as its own row with
 * a "↳ Parent" line, or not at all (the list's `top_level=true`).
 *
 * Mirrors the gateway's `filters.SUBTASK_MODES`. No default is stored in a
 * view: the list and table default to `nested`, the board and the calendar to
 * `separate`. `test_projects_filters.py` fails if the two lists differ.
 */
export const SUBTASK_MODES = ["nested", "separate", "hidden"] as const;
export type SubtaskMode = (typeof SUBTASK_MODES)[number];

/** A stored value → a mode, or `null` ("no opinion, use the canvas default"). */
export function asSubtaskMode(value: unknown): SubtaskMode | null {
  return (SUBTASK_MODES as readonly unknown[]).includes(value)
    ? (value as SubtaskMode)
    : null;
}

/**
 * Every top-level key `toConfig` can write. Mirrors the gateway's
 * `filters.VIEW_CONFIG_KEYS`, and `test_projects_filters.py` fails if the two
 * sets differ. S3 found `subtasks` missing here: `toConfig` dropped it, so a
 * stale tab wiped a member's choice on the next save.
 */
export const VIEW_CONFIG_KEYS = [
  "filters",
  "group_by",
  "sub_group_by",
  "collapsed_lanes",
  "show_empty_lanes",
  "shown_fields",
  "subtasks",
] as const;

/**
 * The keys ONE member's private overlay on a shared view may carry. Mirrors
 * the gateway's `filters.VIEW_USER_STATE_KEYS`, and the same Python test fails
 * if the two sets differ: a key on one side only is a preference the other
 * side silently drops.
 */
export const VIEW_USER_STATE_KEYS = [
  "group_by",
  "sub_group_by",
  "collapsed_lanes",
  "show_empty_lanes",
  "shown_fields",
  "subtasks",
] as const;

export const EMPTY_FILTERS: Filters = {
  q: "",
  statusCategory: "",
  assignee: "",
  unassigned: false,
  overdue: false,
  watching: false,
  archived: false,
  tags: [],
};

/**
 * Filters → query parameters for `GET /projects/tasks`.
 *
 * Only non-empty values are emitted. A `?overdue=false` would be indistinguishable
 * from "the client forgot to send it" on the server side, and sending every key
 * every time makes a saved view's stored config noisier than the choice it
 * records.
 */
export function toQuery(filters: Filters): Record<string, string> {
  const out: Record<string, string> = {};
  if (filters.q.trim()) out.q = filters.q.trim();
  if (filters.statusCategory) out.status_category = filters.statusCategory;
  if (filters.assignee.trim()) out.assignee = filters.assignee.trim();
  if (filters.unassigned) out.unassigned = "true";
  if (filters.overdue) out.overdue = "true";
  if (filters.watching) out.watching = "true";
  if (filters.archived) out.archived_only = "true";
  // CSV, matching `split_csv` on the gateway. A tag containing a comma would
  // break this — which is why the picker treats a comma as a separator, so
  // one can never be stored.
  if (filters.tags.length) out.tags = filters.tags.join(",");
  return out;
}

/** A stored view's `config.filters` → the form state, defaults filled in. */
export function fromConfig(config: unknown): {
  filters: Filters;
  groupBy: GroupBy;
  lanes: BoardLanes;
  /** WS-27x — the fields this view shows. Defaulted when nothing was stored. */
  shownFields: string[];
  /**
   * D-PM-38 — the stored Subtasks mode, or `null` when the view has none.
   * `null` is kept as `null`: each canvas owns its default
   * (`subtaskView.effectiveSubtaskMode`), and filling one in here would freeze
   * it into the view on the next save.
   */
  subtasks: SubtaskMode | null;
} {
  const raw = (config ?? {}) as Record<string, unknown>;
  const stored = (raw.filters ?? {}) as Record<string, unknown>;
  const groupBy = GROUP_OPTIONS.includes(raw.group_by as GroupBy)
    ? (raw.group_by as GroupBy)
    : DEFAULT_GROUP_BY;
  // A sub-axis equal to the main axis is a board that lanes by its own
  // columns — nonsense a hand-edited config could still say. Normalised to
  // "none" HERE so every consumer sees one truth rather than each re-deciding.
  const storedSub = raw.sub_group_by;
  const subGroupBy =
    GROUP_OPTIONS.includes(storedSub as GroupBy) && storedSub !== groupBy
      ? (storedSub as GroupBy)
      : "none";
  return {
    filters: {
      ...EMPTY_FILTERS,
      q: typeof stored.q === "string" ? stored.q : "",
      statusCategory:
        typeof stored.status_category === "string" ? stored.status_category : "",
      assignee: typeof stored.assignee === "string" ? stored.assignee : "",
      unassigned: stored.unassigned === true,
      overdue: stored.overdue === true,
      watching: stored.watching === true,
      archived: stored.archived_only === true,
      tags:
        typeof stored.tags === "string" && stored.tags
          ? stored.tags.split(",").map((s) => s.trim()).filter(Boolean)
          : [],
    },
    groupBy,
    lanes: {
      subGroupBy,
      // An array in the config (JSON keeps a list a list; lane keys never
      // travel as a query string, so there is no CSV shape to mirror). A lane
      // key that is not a string is a hand-edit, and is dropped.
      collapsedLanes: Array.isArray(raw.collapsed_lanes)
        ? raw.collapsed_lanes.filter((k): k is string => typeof k === "string")
        : [],
      showEmptyLanes: raw.show_empty_lanes === true,
    },
    // WS-27x — a set of known field keys (`shownFields.sanitizeShownFields`
    // owns the discipline: unknown/non-string dropped, duplicates collapsed).
    // ABSENT means the default set; an explicitly stored `[]` means every
    // column hidden — collapsing the two would un-hide a deliberate choice.
    shownFields: sanitizeShownFields(raw.shown_fields) ?? [...DEFAULT_SHOWN],
    subtasks: asSubtaskMode(raw.subtasks),
  };
}

/**
 * The form state → what gets stored on a view. Mirrors `fromConfig`.
 *
 * Deliberately *not* `toQuery`: a query string has only text, so `toQuery`
 * writes `"true"`, whereas a config is JSON and keeps a boolean a boolean.
 * `fromConfig` refuses a string where a toggle belongs — a hand-edited
 * `"false"` must not read as on — so a view built from query shape would come
 * back with its toggles silently cleared.
 */
export function toConfig(
  filters: Filters,
  groupBy: GroupBy,
  lanes: BoardLanes = NO_LANES,
  shownFields: readonly string[] = DEFAULT_SHOWN,
  subtasks: SubtaskMode | null = null
): Record<string, unknown> {
  const stored: Record<string, unknown> = {};
  if (filters.q.trim()) stored.q = filters.q.trim();
  if (filters.statusCategory) stored.status_category = filters.statusCategory;
  if (filters.assignee.trim()) stored.assignee = filters.assignee.trim();
  if (filters.unassigned) stored.unassigned = true;
  if (filters.overdue) stored.overdue = true;
  if (filters.watching) stored.watching = true;
  // ⚠️ A BOOLEAN here, a string in `toQuery`. `toConfig` writes JSON that
  // `fromConfig` reads back; `toQuery` writes a query string, where every
  // value is text. Storing "true" here would make `fromConfig`'s
  // `=== true` false and the saved view would silently lose the filter.
  if (filters.archived) stored.archived_only = true;
  // A CSV string here too, not an array: `build_task_filters` parses it with
  // `split_csv`, so a saved view and a typed query string must be the same
  // shape or the view would be the one that breaks.
  if (filters.tags.length) stored.tags = filters.tags.join(",");
  const config: Record<string, unknown> = { filters: stored, group_by: groupBy };
  // WS-27y — lane state, only when it says something. A flat board stores no
  // lane keys at all, so older views and lane-less views are byte-identical.
  if (lanes.subGroupBy !== "none" && lanes.subGroupBy !== groupBy) {
    config.sub_group_by = lanes.subGroupBy;
    if (lanes.collapsedLanes.length) config.collapsed_lanes = lanes.collapsedLanes;
    if (lanes.showEmptyLanes) config.show_empty_lanes = true;
  }
  // WS-27x — stored only when it differs from the default SET, so a view that
  // never touched its columns stays byte-identical to one saved before
  // shown-fields existed. Set comparison, not sequence: order is presentation
  // the vocabulary owns (`table.tableColumns`), and a toggle-off-toggle-on
  // must not dirty a config it did not change. An empty list IS stored —
  // "every column hidden" is a choice, not the default.
  if (!sameFieldSet(shownFields, DEFAULT_SHOWN)) {
    config.shown_fields = sanitizeShownFields([...shownFields]) ?? [];
  }
  // D-PM-38 — stored only when the view HAS a mode. Absent means "the canvas
  // default", so a view that never chose one stays byte-identical.
  if (subtasks) config.subtasks = subtasks;
  return config;
}

/** Whether anything is actually filtering, for the "clear" affordance. */
export function isFiltered(filters: Filters): boolean {
  return Object.keys(toQuery(filters)).length > 0;
}

/**
 * Is the filter row's search field OPEN, or is it the icon it collapses to?
 *
 * Owner direction, 2026-08-26 (H-94 direction 3): *"the search field collapses
 * to an icon at the left of the row. Remove the placeholder text. A click opens
 * the real field."* The row carries nine controls, and the search box was the
 * widest of them while holding nothing most of the time.
 *
 * ⚠️ **A search that is APPLIED can never be collapsed out of sight.** That is
 * the reason this is a function rather than one `open` boolean in the
 * component. An icon hiding a live `q=` is the defect `FilterBar` already names
 * twice elsewhere — a control that reads as "off" while its filter still
 * applies. So the TEXT wins over the toggle, and never the other way round.
 *
 * ⚠️ **`.trim()` here is not tidiness.** `toQuery` above drops a whitespace-only
 * `q`, so a field holding three spaces filters nothing. Any other test would
 * give this file two opinions about what counts as a search, and the two would
 * part company the first time one of them changed.
 *
 * Kept here and not in `search.ts`: that module is the SEARCH PALETTE
 * (WS-27r), a different feature that queries across projects. This is the board
 * filter, which is what `Filters` and `toQuery` above already describe.
 */
export function searchOpen(input: { opened: boolean; draft: string }): boolean {
  return input.opened || input.draft.trim().length > 0;
}

/**
 * ── The saved view's live state, and whether it still matches (WS-27ab item 2)
 *
 * Everything a view stores, held together. The four values only mean anything
 * as a set — `toConfig` already takes exactly these, and the divergence check
 * below is the same four read back.
 */
export interface ViewState {
  filters: Filters;
  groupBy: GroupBy;
  lanes: BoardLanes;
  shownFields: readonly string[];
}

/** The parts of a view a person can diverge from, and what to call them. */
export const DIVERGENCE_LABELS = {
  filters: "filters",
  grouping: "grouping",
  lanes: "lanes",
  fields: "shown fields",
} as const;

export type DivergenceKey = keyof typeof DIVERGENCE_LABELS;

export interface ViewDivergence {
  /** True when applying the saved view again would change the board. */
  dirty: boolean;
  /** Which parts differ, in `DIVERGENCE_LABELS` order. Empty when clean. */
  changed: DivergenceKey[];
}

/** A CSV filter value is a SET on the wire (`split_csv`), so order is noise. */
const sortedCsv = (value: unknown): string =>
  typeof value === "string"
    ? value.split(",").map((s) => s.trim()).filter(Boolean).sort().join(",")
    : "";

/**
 * A view state → four comparable strings, one per part.
 *
 * **The config round trip is the single fact.** Both sides are pushed through
 * `toConfig`, and the saved side through `fromConfig` first — so a view stored
 * by an older client, or hand-edited into a shape `fromConfig` normalises
 * (a sub-axis equal to the main axis, an unknown field key, `"false"` where a
 * boolean belongs), compares by what it MEANS rather than by its bytes. A
 * byte comparison would light the dirty affordance on a board nobody had
 * touched, which is the failure that makes such an affordance ignored.
 */
function comparable(state: ViewState): Record<DivergenceKey, string> {
  const config = toConfig(
    state.filters,
    state.groupBy,
    state.lanes,
    state.shownFields,
  );
  const stored = (config.filters ?? {}) as Record<string, unknown>;
  return {
    filters: JSON.stringify([
      typeof stored.q === "string" ? stored.q : "",
      typeof stored.status_category === "string" ? stored.status_category : "",
      typeof stored.assignee === "string" ? stored.assignee.toLowerCase() : "",
      stored.unassigned === true,
      stored.overdue === true,
      sortedCsv(stored.tags),
    ]),
    grouping: JSON.stringify([config.group_by, config.sub_group_by ?? "none"]),
    lanes: JSON.stringify([
      [...((config.collapsed_lanes as string[] | undefined) ?? [])].sort(),
      config.show_empty_lanes === true,
    ]),
    // Absent means the default SET (`fromConfig` says why), and the set is
    // compared sorted because `shown_fields` is a set, not a sequence.
    fields: JSON.stringify(
      [...((config.shown_fields as string[] | undefined) ?? DEFAULT_SHOWN)].sort(),
    ),
  };
}

/**
 * How the board differs from the view it was applied from.
 *
 * ONE function, so no surface re-derives "is this dirty" from a comparison of
 * its own — three near-identical comparisons in three components is how the
 * Update button comes to disagree with the badge beside it.
 *
 * `saved` is a raw `pm_views.config` (or `null`/anything else, which reads as
 * an empty config, i.e. the default board).
 *
 * Fence: `grouping.test.ts` — "divergence".
 */
export function viewDivergence(live: ViewState, saved: unknown): ViewDivergence {
  const restored = fromConfig(saved);
  const before = comparable({
    filters: restored.filters,
    groupBy: restored.groupBy,
    lanes: restored.lanes,
    shownFields: restored.shownFields,
  });
  const after = comparable(live);
  const changed = (Object.keys(DIVERGENCE_LABELS) as DivergenceKey[]).filter(
    (key) => before[key] !== after[key],
  );
  return { dirty: changed.length > 0, changed };
}

/** "filters and shown fields" — what the affordance says has moved. */
export function describeDivergence(changed: readonly DivergenceKey[]): string {
  const words = changed.map((key) => DIVERGENCE_LABELS[key]);
  if (words.length === 0) return "";
  if (words.length === 1) return words[0];
  return `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

const localPart = (address: string): string => address.split("@")[0] || address;

/**
 * A directory: assignee value → the person's name. Absent means unknown.
 *
 * Only ever a HINT. Every label below works without it, because a board must
 * render before a name lookup has answered and must keep rendering if the
 * lookup fails.
 */
export type PersonNames = ReadonlyMap<string, string>;

/**
 * How an assignee reads on a card.
 *
 * `Priya Sharma` when the directory knows her, `priya` when it does not, and
 * `builder` for an agent. Owner request, 2026-09-21: "the name would be a
 * better way to assign people, unless the name is not common, and then we can
 * fall back to email ID."
 *
 * ⚠️ **The local part is the FALLBACK, not the format.** It reads as a
 * name often enough to be mistaken for one (`priya`), which is exactly why it
 * survived this long unnoticed: it looks deliberate. It is not — it is the
 * left half of an email address, and for `p.sharma@` or `ps2@` it is not a
 * name at all.
 */
export function personLabel(who: string, names?: PersonNames): string {
  if (who.startsWith("agent:")) return who.slice("agent:".length) || who;
  // `personDisplayName`, the one rule: a directory "name" that is an address
  // reads as no name, so it falls back too (owner, 2026-10-10).
  return personDisplayName(names?.get(who.toLowerCase()), who);
}

/**
 * The label function an avatar stack or a picker takes, given a resolved set.
 *
 * Exists so the four surfaces that draw people cannot drift: pass the map,
 * get the same answer everywhere, and fall back identically when the map has
 * not arrived. A component doing `labels.get(who) ?? personLabel(who)` by
 * hand is one component away from doing it differently.
 */
export const labelWith =
  (labels?: ReadonlyMap<string, string>) =>
  (who: string): string =>
    labels?.get(who) ?? personLabel(who);

/**
 * Label a whole SET of people at once, disambiguating repeats.
 *
 * 🔴 **Two people can share a name, and a board that shows both as "Priya
 * Sharma" is worse than one that showed neither.** Reassigning work to the
 * wrong Priya is a silent, plausible mistake — the card looks right
 * afterwards. That is the "unless the name is not common" half of the owner's
 * ruling (2026-09-21), and it is why labelling is a function of the SET:
 * whether a name is ambiguous is not a property you can see from inside it.
 *
 * Three rungs, and it stops at the first that separates everybody:
 *
 * 1. **the name** — `Priya Sharma`
 * 2. **the name, plus the address's local part** — `Priya Sharma (p.sharma)`.
 *    Still reads as a person, and tells two of them apart.
 * 3. **the whole address** — `sam@a.com`. The only thing guaranteed unique.
 *
 * ⚠️ **Rung 2 is skipped when it would add nothing.** For somebody the
 * directory does not know, the label already IS the local part, so
 * `sam (sam)` is noise that distinguishes nothing — a test caught exactly
 * that, with `sam@a.com` and `sam@b.com`. Those go straight to rung 3.
 *
 * Case-insensitive on the address, because the server compares that way.
 */
export function labelPeople(
  people: readonly string[],
  names?: PersonNames,
): Map<string, string> {
  const unique = [...new Set(people)];
  const preferred = new Map(unique.map((who) => [who, personLabel(who, names)]));

  const tally = (labels: Map<string, string>): Map<string, number> => {
    const counts = new Map<string, number>();
    for (const label of labels.values()) {
      counts.set(label, (counts.get(label) ?? 0) + 1);
    }
    return counts;
  };

  const counts = tally(preferred);
  const out = new Map<string, string>();

  for (const who of unique) {
    const label = preferred.get(who) as string;
    // An agent's name IS its identity: two agents cannot share one, so there
    // is never anything to disambiguate it with.
    if ((counts.get(label) ?? 0) <= 1 || who.startsWith("agent:")) {
      out.set(who, label);
      continue;
    }
    const local = localPart(who);
    // Rung 2 only when the name is adding something the local part is not.
    out.set(who, label === local ? who : `${label} (${local})`);
  }

  // Rung 3. Anything still colliding after rung 2 gets the whole address —
  // two people really can be "Priya Sharma (priya)" if their addresses
  // differ only by domain.
  const after = tally(out);
  for (const [who, label] of out) {
    if ((after.get(label) ?? 0) > 1 && !who.startsWith("agent:")) {
      out.set(who, who);
    }
  }
  return out;
}

/**
 * Every distinct assignee across a task set, ordered for a picker (WS-27af).
 *
 * The assignee filter's options. Read from the TASKS rather than from the
 * directory, and that is the decision worth recording: `GET /projects/assignees`
 * is a *suggestion* endpoint capped at eight people and six agents — "a picker
 * is a short list, not a directory browse", in its own words — so it can leave
 * out somebody who holds work here, which is the one thing a filter must never
 * do. Who has tasks in this project is exactly the set worth filtering by.
 *
 * ⚠️ **Feed this an UNFILTERED task set.** Derived from the filtered rows it
 * collapses to whoever is already selected, and the filter becomes a trap you
 * cannot leave. The page unions it across loads for that reason.
 *
 * Case-insensitively unique — `Priya@x.com` and `priya@x.com` are one person to
 * the server's own comparison — and sorted by the label people actually read
 * rather than by raw address, so `agent:builder` files under B.
 */
export function assigneesIn(tasks: readonly TaskRow[]): string[] {
  return orderPeople(
    tasks.flatMap((task) => task.assignees ?? [])
  );
}

/**
 * Fold newly seen assignees into the set already known.
 *
 * **Returns `known` itself when nothing is new** — identity, not a copy. The
 * page holds this in state and merges on every load, so a fresh array each time
 * would re-render the filter bar on every poll for no change at all.
 */
export function mergeAssignees(
  known: readonly string[],
  found: readonly string[]
): string[] {
  const seen = new Set(known.map((who) => who.trim().toLowerCase()));
  const fresh = found.filter((who) => !seen.has(who.trim().toLowerCase()));
  if (fresh.length === 0) return known as string[];
  return orderPeople([...known, ...fresh]);
}

/** Unique (case-insensitively) and sorted by the label people actually read. */
function orderPeople(people: readonly string[]): string[] {
  const seen = new Map<string, string>();
  for (const who of people) {
    const trimmed = who.trim();
    if (trimmed && !seen.has(trimmed.toLowerCase())) {
      seen.set(trimmed.toLowerCase(), trimmed);
    }
  }
  return [...seen.values()].sort((a, b) =>
    personLabel(a).localeCompare(personLabel(b), undefined, { sensitivity: "base" })
  );
}

/** What `groupTasks` needs beside the tasks. */
export interface GroupContext {
  statuses: StatusRow[];
  projectName?: (id: string) => string;
  /** WS-39 EM-7: the heads of the Plan read, in its order. */
  milestones?: readonly MilestoneHead[];
  /** True for a task that is a milestone itself. */
  isMilestone?: (task: TaskRow) => boolean;
}

/**
 * Split tasks into groups.
 *
 * **A task with two assignees appears in both their columns.** That is the
 * honest rendering: it IS both people's work, and picking one arbitrarily would
 * hide it from the other. The total across groups can therefore exceed the task
 * count, which is why the header counts tasks and not group sizes.
 *
 * **Empty status lanes are kept**, because a board with a missing "In progress"
 * column reads as "this project has no in-progress state" rather than "nothing
 * is in progress". Every other grouping drops empties — there is no meaningful
 * "assignees with nothing assigned" column.
 */
export function groupTasks(
  tasks: TaskRow[],
  by: GroupBy,
  ctx: GroupContext,
): TaskGroup[] {
  if (by === "milestone") {
    return milestoneGroups(tasks, ctx.milestones ?? [], ctx.isMilestone);
  }

  if (by === "none") {
    return [{ key: "all", label: `${tasks.length} tasks`, tasks }];
  }

  if (by === "status") {
    const ordered = orderedLanes(ctx.statuses);
    const lane = statusLaneOf(ordered);
    return ordered.map((status) => ({
      key: status.id,
      label: status.name,
      tasks: tasks.filter((t) => lane(t) === status.id),
    }));
  }

  // ── Stage (§9.12.3) ──────────────────────────────────────────────────────
  //
  // Seven lanes over four stages become four columns. The value is not the
  // shorter board: it is that two projects with DIFFERENT lane names share
  // exactly one vocabulary, and this is it. Since migration 196 a subproject
  // may keep its own lanes, so a subtree board can hold "Doing" and
  // "In progress" meaning the same thing — and no name-keyed axis can say so.
  //
  // ⚠️ Order is the CATEGORY VOCABULARY's, never `position`. A stage is a
  // stage, and stages have one true order; `position` orders lanes INSIDE a
  // stage and says nothing across them. `STATUS_CATEGORIES` is that order.
  //
  // ⚠️ Empty stages are kept, for the same reason `status` keeps empty lanes:
  // a board with no "In progress" column reads as "this project has no
  // in-progress state", not as "nothing is in progress". But only for stages
  // the project actually HAS a lane in — a column nothing could ever land in
  // is not information, and `landingLane` would have nothing to give a drop.
  if (by === "category") {
    const byId = new Map(ctx.statuses.map((s) => [s.id, s]));
    const present = new Set(ctx.statuses.map((s) => s.category));
    const known = STATUS_CATEGORIES.filter((c) => present.has(c));
    // A category the server knows and this client does not still draws, after
    // the known ones, under its raw name — the same tail `groupByCategory`
    // keeps, and for the same reason: lanes must never silently vanish.
    const strays = [...present].filter(
      (c) => !(STATUS_CATEGORIES as readonly string[]).includes(c)
    ).sort();
    return [...known, ...strays].map((category) => ({
      key: category,
      label: categoryLabel(category),
      // A subproject's own lane is not in `byId`: its row carries the stage
      // (#834), so it lands in its stage and never vanishes.
      tasks: tasks.filter(
        (t) => (byId.get(t.status_id)?.category ?? t.status_category) === category
      ),
    }));
  }

  // ── Agent state (WS-55 EA-13e, EA3-43) ──────────────────────────────────
  //
  // The lanes are the pill's states, in the order of a person's attention:
  // what needs me, what I answered, what works, what waits, what is idle, what
  // stops, what failed, and the tasks with no agent. Only the lanes that hold
  // a task are drawn, as every axis but `status` does. ONE lane for each
  // task: a task has one pill. Not a field a person writes, so the board
  // refuses a drop onto it (`board.dropRefusal`).
  if (by === "agent") {
    return AGENT_LANES.map((lane) => ({
      key: lane.key,
      label: lane.label,
      tasks: tasks.filter((t) => agentLaneKey(t.agent_state) === lane.key),
    })).filter((group) => group.tasks.length > 0);
  }

  const buckets = new Map<string, TaskGroup>();
  const put = (key: string, label: string, task: TaskRow) => {
    const existing = buckets.get(key);
    if (existing) existing.tasks.push(task);
    else buckets.set(key, { key, label, tasks: [task] });
  };

  for (const task of tasks) {
    if (by === "assignee") {
      const people = task.assignees ?? [];
      if (people.length === 0) put(UNSET, "Unassigned", task);
      else for (const who of people) put(who, personLabel(who), task);
    } else if (by === "tag") {
      // A task with three tags appears in three columns, for the same reason a
      // task with two assignees appears in both theirs: it genuinely belongs to
      // each, and picking one hides it from the others.
      const names = task.tags ?? [];
      if (names.length === 0) put(UNSET, "Untagged", task);
      else for (const name of names) put(name, name, task);
    } else if (by === "project") {
      const id = task.project_id;
      put(id, ctx.projectName?.(id) ?? "Project", task);
    } else {
      // D78 — the matrix level. Every task has one, so there is no UNSET
      // bucket on this axis: an unflagged task is Low Priority.
      const cell = taskCell(task);
      put(cell, cellLabel(cell), task);
    }
  }

  // Priority groups keep the matrix's rank order, Critical first. An
  // alphabetical sort would put "Critical" after "Important".
  if (by === "importance") {
    const rank = (key: string) => MATRIX_LEVELS.indexOf(key as never);
    return [...buckets.values()].sort((a, b) => rank(a.key) - rank(b.key));
  }

  // Unassigned / no-priority last: it is a residue, not a peer of the named
  // buckets, and putting it first pushes the real work down the page.
  return [...buckets.values()].sort((a, b) => {
    if (a.key === UNSET) return 1;
    if (b.key === UNSET) return -1;
    return a.label.localeCompare(b.label);
  });
}
