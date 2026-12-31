/**
 * Projects · the palette's action registry (WS-27ab item 3, from Plane
 * research item P-16).
 *
 * **A declared registry, not a chain of `if` branches inside the palette.**
 * Every action the palette can run, every key sequence that runs one without
 * the palette, and every row the shortcuts sheet prints come from THIS list.
 * That is the whole point: a help sheet written by hand is a help sheet that
 * is wrong within two releases, and a shortcut implemented inside a keydown
 * handler is a shortcut nothing can enumerate.
 *
 * Three consumers, one source:
 *   • `SearchPalette` — lists the applicable commands beside the task hits.
 *   • `projects/page.tsx` — routes `g`/`v` key sequences through
 *     `stepSequence`, and supplies the `CommandActions` the `run`s call.
 *   • `ShortcutsSheet` — printed from `shortcutSections`, so `?` cannot drift
 *     from what the keyboard actually does.
 *
 * **The Go section is derived from `@/lib/nav`, not written out here.** A route
 * list copied into a second file is a route list that outlives the route: the
 * label a sequence advertises is the label the sidebar shows, because it is
 * literally the same `NavPane`. `GO_KEYS` assigns the letters and nothing
 * else; `commands.test.ts` fails if one of them names a pane that is gone.
 *
 * Everything here is pure — no React, no DOM — so the rules that are wrong-but-
 * plausible (a prefix that is also a whole sequence, a stale pending prefix
 * after a key that starts nothing, a command offered while the thing it acts
 * on is absent) are assertions rather than clicks.
 */

import { PANES } from "@/lib/nav";

import { GITHUB_REPO_LABEL } from "./githubRepo";
import { type PanelMode, narrowerPanel, widerPanel } from "./panelMode";
import type { Hit } from "./search";
import { SPACE_DEFAULT_STATUSES } from "./statusSetCopy";
import { tasksLink } from "./tasksRedirect";

/**
 * The five view modes. Declared HERE rather than in `page.tsx` so the mode
 * switch and the palette read one vocabulary — a second list is how the
 * toolbar and the palette come to offer different sets.
 *
 * Icon names are `icon-registry.ts` entries: an unmapped name falls back to
 * Lucide on every theme, which is the one glyph in a row of Material Symbols
 * that reads as a bug.
 */
export const VIEW_MODES = [
  // Overview leads: it is the project's summary, the same dashboard a
  // space shows, drawn from the one roll-up endpoint (owner ask
  // 2026-08-31, patterned on Plane's project analytics surfaces). The
  // DEFAULT canvas stays board/list — Overview is a place you go, not
  // where work lands.
  { id: "overview", icon: "LayoutDashboard", key: "o" },
  // WS-39 EM-4: the Plan tab, the milestones of the project, beside Overview.
  // Only where `PROJECTS_PLAN_VIEW_ORGS` holds the org
  // (`lib/viewTabs.ts::canvasesFor`).
  { id: "plan", icon: "Diamond", key: "p" },
  { id: "board", icon: "Kanban", key: "b" },
  { id: "list", icon: "List", key: "l" },
  { id: "table", icon: "Table", key: "t" },
  { id: "calendar", icon: "Calendar", key: "c" },
  { id: "timeline", icon: "Milestone", key: "m" },
  // WS-39 SP-3a — the Backlog canvas: the planned cycles over the backlog.
  // Only a Sprints node in an org that `PROJECTS_SPRINTS_ORGS` holds offers
  // it. `lib/viewTabs.ts::canvasesFor` decides, and every surface that lists
  // the canvases reads that answer.
  { id: "backlog", icon: "ListTodo", key: "k" },
  // SW-112: the agent map of the project's subtree. Last, and dark means
  // absent: it is on offer only while the map read answers (`isModeOffered`).
  { id: "agents", icon: "Network", key: "a" },
] as const;

export type ViewMode = (typeof VIEW_MODES)[number]["id"];

/** The canvases that draw only while a read answers. Dark means absent. */
export const DARK_GATED_MODES: readonly ViewMode[] = ["agents"];

/** The last answer of the map read that was not "loading". `null` until one settles. */
export type SettledRead = "ready" | "dark" | "error" | null;

/**
 * Is the Agents canvas on offer? A ready read and a failed read offer it: a
 * failure shows a message with a way to read again, and does not drop the tab.
 * A read that loads keeps the offer only if the last settled read was ready,
 * so a switch of project does not flash the tab. Dark (404, 401, 403) never offers it.
 */
export function agentsOffered(
  read: "ready" | "loading" | "dark" | "error",
  settled: SettledRead,
): boolean {
  if (read === "ready" || read === "error") return true;
  return read === "loading" && settled === "ready";
}

/** The tab and the palette command: a gated canvas is on offer only while its read allows it. */
export function isModeOffered(mode: ViewMode, agentsOn: boolean): boolean {
  return mode === "agents" ? agentsOn : true;
}

/**
 * The mode to draw. A chosen gated canvas stays while `agentsOffered` says so,
 * so the skeleton or the error draws and no other canvas flashes. It falls
 * back to `fallback` on a dark read. Never a blank pane.
 */
export function resolveMode(
  mode: ViewMode,
  agentsRead: "ready" | "loading" | "dark" | "error",
  fallback: ViewMode,
  settled: SettledRead = null,
): ViewMode {
  if (mode !== "agents") return mode;
  return agentsOffered(agentsRead, settled) ? mode : fallback;
}

/**
 * Which grouping axes a canvas actually HONOURS.
 *
 * The filter bar offers "Group by" and "Lanes" to every canvas, which was
 * wrong on four of the six: a control that cannot act where it is drawn is a
 * dead click, and worse than dead here — setting it still writes the view's
 * config, so somebody could change a saved view from a surface that shows
 * them no effect.
 *
 * Measured from the canvases themselves rather than asserted:
 *
 * | canvas   | groupBy                          | lanes            |
 * |----------|----------------------------------|------------------|
 * | board    | columns                          | swimlane rows    |
 * | list     | section headers + quick-add fill | —                |
 * | table    | section headers + quick-add fill | —                |
 * | timeline | banded row sections              | —                |
 * | calendar | —                                | —                |
 * | agents   | — (a map, not a task canvas)     | —                |
 * | overview | — (a roll-up, not a task canvas) | —                |
 * | plan     | — (milestones, in date order)    | —                |
 * | backlog  | — (cycles over a priority list)  | —                |
 *
 * ⚠️ These HIDE a control, they do not clear the value. Switching to
 * Calendar and back must not silently drop the grouping somebody chose, and
 * a saved view keeps carrying both axes whichever canvas saved it.
 *
 * ── Why the timeline groups but has no LANES (WS-27t S5) ──────────────────
 *
 * A grouped timeline is bands of rows, which is the same idea the list draws
 * as headed sections — so it reads the SAME `groupBy`, and a view grouped by
 * project on the board opens grouped by project here. One axis, four canvases.
 *
 * A second axis has nowhere to go. The board can afford lanes because its two
 * axes are both arbitrary: columns are one field, rows another. **The
 * timeline's x-axis is already spent** — it is time, which is the only reason
 * the canvas exists. Sub-dividing the bands would nest rows inside rows and
 * express nothing a second grouping level could not say more plainly. So
 * `honoursLanes` stays board-only, deliberately, and this is the note that
 * says it was considered rather than missed.
 */
const GROUPED_CANVASES = new Set<ViewMode>(["board", "list", "table", "timeline"]);

/** True when this canvas draws something with `groupBy`. */
export function honoursGroupBy(mode: ViewMode): boolean {
  return GROUPED_CANVASES.has(mode);
}

/** True when this canvas draws swimlanes. Only the board has a second axis. */
export function honoursLanes(mode: ViewMode): boolean {
  return mode === "board";
}

/** Where the app is, so a command can refuse to be offered when it would no-op. */
export interface CommandContext {
  mode: ViewMode;
  /** A project is selected — most of the Project section needs one. */
  hasProject: boolean;
  /** That project is a root (department): the lifecycle policy's own rule. */
  isRoot: boolean;
  /** Something is filtering, so "clear filters" would do something. */
  filtered: boolean;
  /** A task panel is open, so the panel-width commands mean something. */
  panelOpen: boolean;
  /**
   * WS-AP AP-9a. The person ask is on for the org, so `W` can open "Wait on
   * someone" on the open task. Absent means off.
   */
  canWaitOnSomeone?: boolean;
  panelMode: PanelMode;
  /** Desktop only — a phone reaches the tree through the drawer. */
  canToggleRail: boolean;
  /**
   * The canvases on offer. Absent = all. My tasks has no Timeline, so its
   * context names the five it has and "Timeline view" is not offered there.
   */
  modes?: readonly ViewMode[];
  /** SW-112: the agent map answers for this project, so "Agents view" is offered. Absent = dark. */
  agentsOn?: boolean;
  /** SF-7a: the selected project takes a repository and the feature is on. Absent = dark. */
  githubRepo?: boolean;
}

/** What a command is allowed to do. The page supplies every one of these. */
export interface CommandActions {
  navigate(href: string): void;
  setMode(mode: ViewMode): void;
  setPanelMode(mode: PanelMode): void;
  clearFilters(): void;
  toggleRail(): void;
  manage(what: "fields" | "tags" | "statuses" | "lifecycle" | "github"): void;
  /**
   * WS-42 — open Projects settings, at the selected project's space. With a
   * section (PST-1), it opens at that section.
   */
  openSettings(section?: "statuses"): void;
  showShortcuts(): void;
  /** WS-AP AP-9a — open "Wait on someone" on the open task. */
  waitOnSomeone?(): void;
}

/** The sections, in the order the palette and the sheet print them. */
export const COMMAND_SECTIONS = ["Go", "View", "Panel", "Project", "Help"] as const;

export type CommandSection = (typeof COMMAND_SECTIONS)[number];

export interface Command {
  id: string;
  label: string;
  section: CommandSection;
  /** Extra words the palette matches on — what somebody would type instead. */
  keywords: readonly string[];
  /** Lucide icon name; the theme picks the pack. */
  icon: string;
  /** The key sequence that runs it without opening the palette, if any. */
  sequence?: readonly string[];
  /** Set only on commands that navigate; pinned to `nav.PANES` by the tests. */
  href?: string;
  /** Offered only when this holds. Absent = always. */
  when?(ctx: CommandContext): boolean;
  run(actions: CommandActions, ctx: CommandContext): void;
}

/**
 * `g <letter>` → a pane. The letters, and nothing else: the label, the icon
 * and the route itself come from the shared nav config.
 */
const GO_KEYS: ReadonlyArray<{ href: string; key: string }> = [
  { href: "/projects", key: "p" },
  { href: "/tasks", key: "t" },
  { href: "/notes", key: "n" },
  { href: "/email", key: "e" },
  { href: "/dashboard", key: "d" },
  { href: "/crm", key: "c" },
  { href: "/studio", key: "w" },
  { href: "/memory", key: "m" },
];

/** The Go section, built from the panes that actually exist. */
function goCommands(): Command[] {
  const out: Command[] = [];
  for (const { href, key } of GO_KEYS) {
    const pane = PANES.find((p) => p.href === href);
    // A pane that has been removed from the nav produces NO command rather
    // than a shortcut into a 404. `commands.test.ts` turns that into a
    // failure, so this branch is a safety net, not a shrug.
    if (!pane) continue;
    out.push({
      id: `go.${key}`,
      label: pane.label,
      section: "Go",
      keywords: ["go", "open", "navigate", pane.href, ...pane.note.toLowerCase().split(/\s+/)],
      icon: pane.icon,
      sequence: ["g", key],
      href: pane.href,
      // WS-64 OP-4 — `href` stays the pane (the tests pin it to the nav). The
      // jump goes where `/tasks` redirects to when My work is live.
      run: (actions) => actions.navigate(tasksLink(pane.href)),
    });
  }
  return out;
}

/** `v <letter>` → a canvas. */
function viewCommands(): Command[] {
  return VIEW_MODES.map((entry) => ({
    id: `view.${entry.id}`,
    label: `${entry.id[0].toUpperCase()}${entry.id.slice(1)} view`,
    section: "View" as const,
    keywords: ["view", "canvas", "layout", entry.id],
    icon: entry.icon,
    sequence: ["v", entry.key],
    // MOB-1 verify: My tasks names its tabs in `modes` and needs no project,
    // so its view commands show with no project selected.
    when: (ctx: CommandContext) =>
      (ctx.hasProject || Boolean(ctx.modes)) &&
      (!ctx.modes || ctx.modes.includes(entry.id)) &&
      isModeOffered(entry.id, ctx.agentsOn === true),
    run: (actions: CommandActions) => actions.setMode(entry.id),
  }));
}

const PANEL_COMMANDS: Command[] = [
  // Two commands became one when the owner cut the axis to two stops
  // (2026-09-23). "Widen" and "Narrow" described an escalation with a middle;
  // with `side` and `full` the only move is the toggle the header draws, and
  // two palette rows for one binary state is a menu that asks the reader to
  // work out which one is available.
  {
    id: "panel.toggleWidth",
    label: "Open the task as a full card",
    section: "Panel",
    keywords: ["full", "card", "expand", "bigger", "side", "panel", "shrink"],
    icon: "Maximize2",
    when: (ctx) => ctx.panelOpen && ctx.panelMode !== "full",
    run: (actions, ctx) => actions.setPanelMode(widerPanel(ctx.panelMode)),
  },
  {
    // WS-AP AP-9a: the key `W`. It acts on the open task, so it is offered
    // only while a task card is open and the person ask is on for the org.
    id: "panel.waitOnSomeone",
    label: "Wait on someone",
    section: "Panel",
    keywords: ["ask", "person", "need", "reply", "waiting", "question"],
    icon: "Hourglass",
    sequence: ["w"],
    when: (ctx) => ctx.panelOpen && Boolean(ctx.canWaitOnSomeone),
    run: (actions) => actions.waitOnSomeone?.(),
  },
  {
    id: "panel.backToSide",
    label: "Back to the side panel",
    section: "Panel",
    keywords: ["side", "panel", "dock", "smaller", "shrink"],
    icon: "Minimize2",
    when: (ctx) => ctx.panelOpen && ctx.panelMode === "full",
    run: (actions, ctx) => actions.setPanelMode(narrowerPanel(ctx.panelMode)),
  },
];

// "My work" and its return command were REMOVED (owner directive
// 2026-08-31): /tasks is the personal lens (D52-D54), reachable as `g t`.
const PROJECT_COMMANDS: Command[] = [
  {
    id: "project.clearFilters",
    label: "Clear the filters",
    section: "Project",
    keywords: ["reset", "unfilter", "everything"],
    icon: "X",
    when: (ctx) => ctx.filtered,
    run: (actions) => actions.clearFilters(),
  },
  {
    id: "project.rail",
    label: "Show or hide the project tree",
    section: "Project",
    keywords: ["sidebar", "rail", "spaces", "departments", "collapse"],
    icon: "PanelLeftClose",
    when: (ctx) => ctx.canToggleRail,
    run: (actions) => actions.toggleRail(),
  },
  {
    // WS-42 (D81) — every setting of the Projects app in one pane.
    id: "projects.settings",
    label: "Projects settings",
    section: "Project",
    keywords: ["settings", "preferences", "configure", "import", "export", "clickup"],
    icon: "Settings",
    when: () => true,
    run: (actions) => actions.openSettings(),
  },
  {
    id: "project.fields",
    label: "Custom fields",
    section: "Project",
    keywords: ["columns", "properties", "custom"],
    icon: "SlidersHorizontal",
    when: (ctx) => ctx.hasProject,
    run: (actions) => actions.manage("fields"),
  },
  {
    id: "project.statuses",
    // PST-1 (D185, projects_settings.md §9.5): the entry carries the name of
    // the settings section it opens, so the palette and the pane say the
    // same thing. It opens the SPACE's set of the selected project. That
    // section lists each project that keeps its own set, with a link to it,
    // and the row menu still opens the Statuses of any one node.
    label: SPACE_DEFAULT_STATUSES,
    section: "Project",
    // "Workflow" and "stage" are what people call this when they go looking
    // for it, and "category" is what the data calls the half that rolls up.
    keywords: ["statuses", "default", "workflow", "stages", "lanes", "columns", "category"],
    icon: "Columns3",
    // It needs a selected project to know which space to open.
    when: (ctx) => ctx.hasProject,
    run: (actions) => actions.openSettings("statuses"),
  },
  {
    id: "project.tags",
    label: "Tags",
    section: "Project",
    keywords: ["labels", "registry"],
    icon: "Tag",
    when: (ctx) => ctx.hasProject,
    run: (actions) => actions.manage("tags"),
  },
  {
    id: "project.lifecycle",
    label: "Lifecycle policy",
    section: "Project",
    keywords: ["archive", "auto", "close", "sweep"],
    icon: "Archive",
    // The gateway 422s a child project: the policy is a root setting the whole
    // subtree inherits, so offering it on a subproject would offer a refusal.
    when: (ctx) => ctx.hasProject && ctx.isRoot,
    run: (actions) => actions.manage("lifecycle"),
  },
  {
    id: "project.github",
    label: GITHUB_REPO_LABEL,
    section: "Project",
    keywords: ["github", "repo", "repository", "issues", "link"],
    icon: "GitBranch",
    // Dark means absent: the page sets this only while the link read answers.
    when: (ctx) => ctx.hasProject && ctx.githubRepo === true,
    run: (actions) => actions.manage("github"),
  },
];

/**
 * The `g <letter>` jumps between apps. Exported because My Tasks binds the
 * SAME objects (continuity P3): a second list of letters is how `g t` comes
 * to mean one thing here and another there.
 */
export const GO_COMMANDS: readonly Command[] = goCommands();

/** `?`. Exported for the same reason as `GO_COMMANDS`. */
export const HELP_COMMANDS: readonly Command[] = [
  {
    id: "help.shortcuts",
    label: "Keyboard shortcuts",
    section: "Help",
    keywords: ["keys", "help", "cheatsheet", "bindings"],
    icon: "Keyboard",
    sequence: ["?"],
    run: (actions) => actions.showShortcuts(),
  },
];

/** THE registry. Everything the palette, the keyboard and the sheet know. */
export const COMMANDS: readonly Command[] = [
  ...GO_COMMANDS,
  ...viewCommands(),
  ...PANEL_COMMANDS,
  ...PROJECT_COMMANDS,
  ...HELP_COMMANDS,
];

/** The commands that mean something where the app currently is. */
export function availableCommands(
  ctx: CommandContext,
  registry: readonly Command[] = COMMANDS,
): Command[] {
  return registry.filter((command) => !command.when || command.when(ctx));
}

/**
 * Which commands a typed query names.
 *
 * An empty query returns everything applicable — a palette that shows nothing
 * until you type is a palette that teaches nobody what it can do. Matching is
 * over the label, the section and the keywords; a label match sorts above a
 * keyword match so typing "tags" puts *Tags* first and not the project whose
 * note happens to mention them.
 */
export function matchCommands(
  commands: readonly Command[],
  query: string,
): Command[] {
  const q = query.trim().toLowerCase();
  if (!q) return [...commands];
  const scored: Array<{ command: Command; score: number; at: number }> = [];
  commands.forEach((command, at) => {
    const label = command.label.toLowerCase();
    if (label.startsWith(q)) scored.push({ command, score: 0, at });
    else if (label.includes(q)) scored.push({ command, score: 1, at });
    else if (
      command.section.toLowerCase().includes(q) ||
      command.keywords.some((word) => word.includes(q)) ||
      (command.sequence ?? []).join(" ").includes(q)
    )
      scored.push({ command, score: 2, at });
  });
  return scored
    .sort((a, b) => a.score - b.score || a.at - b.at)
    .map((entry) => entry.command);
}

/**
 * The commands the palette lists for a query, or none.
 *
 * My Tasks mounts the SAME palette for its ⌘K and supplies no context,
 * because every command in this registry acts on the Projects page (a view
 * mode, a panel width, a project manager). With no context the palette is
 * task search and nothing else. It never offers a command it cannot run.
 */
export function paletteCommands(
  context: CommandContext | undefined,
  query: string,
  registry: readonly Command[] = COMMANDS,
): Command[] {
  if (!context) return [];
  return matchCommands(availableCommands(context, registry), query);
}

/** "g p" — how a sequence is printed, everywhere it is printed. */
export function sequenceLabel(command: Command): string {
  return (command.sequence ?? []).join(" ");
}

export interface SequenceStep {
  /** The prefix still pending. Empty when the sequence finished or died. */
  pending: string[];
  /** The command this keystroke completed, if any. */
  command: Command | null;
  /** True when the keystroke belonged to a sequence and must be swallowed. */
  claimed: boolean;
}

/**
 * One keystroke against the pending prefix.
 *
 * **A key that starts nothing after a dead prefix still gets to start its
 * own.** Pressing `g` then `z` then `g` then `p` must reach Projects: without
 * the restart, the third `g` would be swallowed clearing the prefix and the
 * `p` would land on nothing — a shortcut that silently fails once per typo is
 * a shortcut people stop trusting.
 */
export function stepSequence(
  pending: readonly string[],
  key: string,
  commands: readonly Command[],
): SequenceStep {
  const next = [...pending, key];
  const sequences = commands.filter((c) => c.sequence && c.sequence.length > 0);
  const exact = sequences.find(
    (c) =>
      c.sequence!.length === next.length &&
      c.sequence!.every((step, i) => step === next[i]),
  );
  if (exact) return { pending: [], command: exact, claimed: true };
  const prefix = sequences.some(
    (c) =>
      c.sequence!.length > next.length &&
      next.every((step, i) => c.sequence![i] === step),
  );
  if (prefix) return { pending: next, command: null, claimed: true };
  // Dead end. Try the key on its own before giving up.
  if (pending.length > 0) return stepSequence([], key, commands);
  return { pending: [], command: null, claimed: false };
}

/**
 * Should this keystroke be ignored because somebody is typing into something?
 *
 * A bare letter shortcut and a text field are the classic collision: without
 * this, typing "go" into the quick-add box navigates away mid-word.
 */
/**
 * Re-exported, not reimplemented. The predicate moved to `@/lib/keyboard` when
 * undo became global: Ctrl+Z inside a text field must reach the browser, and
 * "which elements count as typing" cannot be one answer here and another in the
 * undo provider. Callers here are unchanged.
 */
export { isInPopup, isTypingTarget } from "@/lib/keyboard";

/** How long a half-typed prefix survives before it is forgotten. */
export const SEQUENCE_TIMEOUT_MS = 1500;

/**
 * Does this keystroke get offered to the sequence matcher at all?
 *
 * Meta/Ctrl/Alt chords belong to the browser and the OS; Shift does NOT,
 * because `?` is Shift-slash on every layout that has one and excluding it
 * would make the help key unreachable.
 */
export function isSequenceKey(event: {
  key: string;
  metaKey?: boolean;
  ctrlKey?: boolean;
  altKey?: boolean;
}): boolean {
  if (event.metaKey || event.ctrlKey || event.altKey) return false;
  return event.key.length === 1;
}

/** ── What the palette draws ─────────────────────────────────────────────── */

export type PaletteRow =
  | { kind: "section"; key: string; label: string }
  | { kind: "command"; key: string; command: Command }
  | { kind: "task"; key: string; hit: Hit };

export interface PaletteList {
  rows: PaletteRow[];
  /** Indices into `rows` that the cursor may land on — never a heading. */
  pickable: number[];
}

/**
 * Commands and task hits, in one list with headings.
 *
 * Commands lead because they are local and instantaneous; the task hits arrive
 * from the server after a debounce, and a list that reorders itself under the
 * cursor when the response lands is a list that opens the wrong thing. Adding
 * rows *below* the cursor cannot move what is already under it.
 */
export function paletteList(
  commands: readonly Command[],
  hits: readonly Hit[],
): PaletteList {
  const rows: PaletteRow[] = [];
  const pickable: number[] = [];
  for (const section of COMMAND_SECTIONS) {
    const inSection = commands.filter((c) => c.section === section);
    if (inSection.length === 0) continue;
    rows.push({ kind: "section", key: `section:${section}`, label: section });
    for (const command of inSection) {
      pickable.push(rows.length);
      rows.push({ kind: "command", key: `command:${command.id}`, command });
    }
  }
  if (hits.length > 0) {
    rows.push({ kind: "section", key: "section:tasks", label: "Tasks" });
    for (const hit of hits) {
      pickable.push(rows.length);
      rows.push({ kind: "task", key: `task:${hit.id}`, hit });
    }
  }
  return { rows, pickable };
}

/** ── What the shortcuts sheet prints ────────────────────────────────────── */

export interface ShortcutRow {
  label: string;
  /** The sequence, or `""` for a command that is palette-only. */
  keys: string;
  icon: string;
}

export interface ShortcutSection {
  section: CommandSection;
  rows: ShortcutRow[];
}

/**
 * The sheet, generated from the registry.
 *
 * Every command appears — the ones with a sequence showing their keys, the
 * rest showing none, because "reachable from ⌘K" is itself the answer to *how
 * do I do this*. `when` is deliberately NOT applied: the sheet is a reference
 * for the app, not a report on this instant, and a shortcut vanishing from the
 * help because no task happens to be open is worse than one listed while it is
 * momentarily inapplicable.
 */
export function shortcutSections(
  registry: readonly Command[] = COMMANDS,
): ShortcutSection[] {
  return COMMAND_SECTIONS.map((section) => ({
    section,
    rows: registry
      .filter((command) => command.section === section)
      .map((command) => ({
        label: command.label,
        keys: sequenceLabel(command),
        icon: command.icon,
      })),
  })).filter((entry) => entry.rows.length > 0);
}
