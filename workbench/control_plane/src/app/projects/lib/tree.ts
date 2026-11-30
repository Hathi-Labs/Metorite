/**
 * Projects · the project tree, and the Center slice.
 *
 * Spec: `project-docs/specs/project_management_app.md` §5 · D-PM-2.
 *
 * Pure functions. The `?center=` filter in particular is asserted here rather
 * than in a component, because its correctness claim is a *security* one and
 * needs to be checkable without rendering anything.
 */

import { CATEGORICAL_SLOTS, hashSlot } from "@/lib/categorical";

export interface ProjectNode {
  id: string;
  name: string;
  parent_project_id?: string | null;
  /**
   * Task 3852. True when the node has a parent that the member cannot see.
   * The gateway sends it on every node. Slice 2 (task 3885) then sends a null
   * `parent_project_id` for such a node, so read a root through `isTrueRoot`.
   * Absent on an old gateway.
   */
  parent_hidden?: boolean | null;
  kind?: string | null;
  /** Migration 196: this node keeps its own status set. Absent on an old gateway. */
  owns_statuses?: boolean | null;
  /** Migration 194 — a themed icon NAME and a ramp SLOT (1..8), never a colour. */
  icon?: string | null;
  icon_slot?: number | null;
  status?: string | null;
  lead?: string | null;
  /**
   * WS-27bk §9.12.4 — the sibling order, as a float.
   *
   * The server has returned this since the tree existed (`ProjectModel`) and
   * orders by it (`ORDER BY position NULLS LAST, name`). The client simply
   * never declared it, so nothing could read the order it was already drawn
   * in. A fractional index: a drop between two siblings takes their midpoint
   * and writes ONE row.
   */
  position?: number | null;
  /**
   * Set when the node is filed. The server returns archived rows in the tree
   * on purpose (the rail splits them out); every picker leaves them out.
   */
  archived_at?: string | null;
  children?: ProjectNode[];
}

export type NodeKind = "project" | "folder";

/**
 * True for a TRUE root: a node with no parent at all (task 3852).
 *
 * A node whose parent the member cannot see draws at the top, but it is not a
 * root. Both facts decide. `parent_hidden` marks it when the gateway sends no
 * parent id (slice 2). The id marks it on an old gateway that sends no flag,
 * and on a team node under the member's own personal root (migration 297),
 * whose parent the member sees but whose parent the team tree does not draw.
 */
export function isTrueRoot(
  node: Pick<ProjectNode, "parent_project_id" | "parent_hidden">,
): boolean {
  return !node.parent_project_id && node.parent_hidden !== true;
}

/** A row's kind. Absent/null reads as 'project' (R6 — migration 193). */
export function nodeKind(node: Pick<ProjectNode, "kind">): NodeKind {
  return node.kind === "folder" ? "folder" : "project";
}

/**
 * The one name of the private space (D-OP-2, OP-12b). The server stores the
 * personal root as "My tasks" (`PERSONAL_PROJECT_NAME`), the old inbox word.
 * The app never prints the stored name of this node, and never renames it.
 */
export const PERSONAL_NODE_NAME = "Personal";

type NameFacts = {
  name: string;
  personal?: boolean | null;
  parent_project_id?: string | null;
};

/** True for the root of a personal tree: personal, and nothing above it. */
export function isPersonalRoot(
  node: Pick<NameFacts, "personal" | "parent_project_id">,
): boolean {
  return node.personal === true && !node.parent_project_id;
}

/**
 * The name to PRINT for a node, and the one function for it. The sidebar, the
 * page title, the breadcrumb, the project chip, the pickers and the search
 * results all call it. A personal root reads "Personal" whatever its stored
 * name is. Any other node keeps its stored name.
 */
export function displayNodeName(node: NameFacts): string {
  return isPersonalRoot(node) ? PERSONAL_NODE_NAME : node.name;
}

/**
 * The four LEVELS a node occupies. Derived from kind plus position, never
 * stored — a stored level and the tree could disagree, and the tree is the
 * fact. Mirrors `core.node_level` on the server.
 */
export type NodeLevel = "space" | "folder" | "project" | "subproject";

export function nodeLevel(kind: NodeKind, generation: number): NodeLevel {
  if (kind === "folder") return "folder";
  if (generation <= 1) return "space";
  return generation === 2 ? "project" : "subproject";
}

/**
 * The levels that own a run state (owner directive 2026-08-31). A space
 * summarises and a folder groups; neither DOES work, so neither starts,
 * pauses or stops. The server refuses the write — this hides the control.
 */
export function hasRunState(level: NodeLevel): boolean {
  return level === "project" || level === "subproject";
}

/**
 * The levels that may carry a STATUS SET of their own.
 *
 * ⚠️ **Statuses stopped being root-scoped on 2026-09-06 (migration 196), and
 * this predicate exists because one caller never heard.** Before that, one set
 * per space was the whole model, so "is this a space" and "may this own
 * statuses" were the same test and nothing needed a name. They are now
 * different questions: `owns_statuses` lets any project keep its own lanes,
 * and `StatusSetControl` is how it takes them.
 *
 * A space is always true — migration 196's CHECK makes a root own its set,
 * because a root has nothing above it to inherit from.
 *
 * A FOLDER is false. It groups and holds no tasks, so a lane set on one would
 * describe a board that cannot exist. This is the same line `hasRunState`
 * draws, for the same reason, which is why both live here.
 */
export function hasStatusSet(level: NodeLevel): boolean {
  return level !== "folder";
}

/**
 * The levels that show a DASHBOARD instead of the project views. A space is
 * not a project (owner directive 2026-08-31): it summarises everything
 * beneath it and has none of a project's views. A folder does the same.
 *
 * A project with subprojects still shows its views — it aggregates the
 * subtree into them rather than replacing them.
 */
export function showsDashboard(level: NodeLevel): boolean {
  return level === "space" || level === "folder";
}

/**
 * What Space Settings offers as an icon (migration 194).
 *
 * A curated list, not the whole registry: a picker showing every glyph is a
 * picker nobody reads to the end, and every name here is verified present
 * in the themed registry — a missing name renders as a hole, and the theme
 * system has no way to warn about one. Listed four to a source line and
 * grouped by domain; the picker draws eight to a row, two domains a line.
 * Widened from 26 on the owner's ask (2026-08-31) — every addition is
 * registry-checked by `tree.test.ts`.
 */
export const SPACE_ICON_CHOICES: readonly string[] = [
  "Boxes", "Layers", "LayoutGrid", "Package",
  "Rocket", "Target", "Flag", "Star",
  "Building2", "Briefcase", "Users", "Globe",
  "Cpu", "Code", "Wrench", "Zap",
  "Palette", "Camera", "Megaphone", "ShoppingCart",
  "BookOpen", "Lightbulb", "Shield", "Truck",
  "Headphones", "Coffee", "Gem", "Puzzle",
  "Factory", "FlaskConical", "Printer", "Hammer",
  "Cog", "Database", "Server", "Cloud",
  "Home", "Landmark", "Mountain", "Waves",
  "Wallet", "CreditCard", "TrendingUp", "Activity",
  "Mail", "Phone", "MessageSquare", "Video",
  "Radio", "Mic", "PenTool", "Newspaper",
  "Calendar", "Clock", "Timer", "Sun",
  "Moon", "Flame", "Car", "Stethoscope",
  "Bot", "Brain", "Sparkles", "Monitor",
];

/** The default glyph for a level, when a space has chosen no icon. */
export const LEVEL_ICONS: Record<NodeLevel, string> = {
  space: "Boxes",
  folder: "Folder",
  // A project and a subproject spend this slot on their run state
  // (`StateDot`), so these are only the fallbacks a non-tree surface uses.
  project: "Kanban",
  subproject: "GitBranch",
};

/**
 * A space's marker: which glyph, and which slot on the categorical ramp.
 *
 * ⚠️ **A SLOT, never a colour** (DESIGN_SYSTEM rule 7). The caller turns the
 * slot into classes with `accentForSlot`, so the hue follows the theme in
 * both light and dark. Returning `#7c3aed` here would be the hardcoded
 * colour that rule exists to refuse.
 *
 * An unset space falls back to the default glyph and a slot HASHED from its
 * own name — stable forever, distinct from its neighbours, and never the
 * grey nothing that makes an unconfigured space look broken. `hashSlot` is
 * 0-based and the column is 1-based, which is the one place those two
 * conventions meet.
 */
export function spaceMarker(
  node: Pick<ProjectNode, "name" | "icon" | "icon_slot">
): { icon: string; slot: number } {
  const chosen = node.icon_slot;
  return {
    icon: node.icon || LEVEL_ICONS.space,
    slot:
      typeof chosen === "number" && chosen >= 1 && chosen <= CATEGORICAL_SLOTS
        ? chosen - 1
        : hashSlot(node.name),
  };
}

export interface ChildOption {
  kind: NodeKind;
  /** TPL-1b — opens the template picker instead of the inline name row. */
  template?: boolean;
  /** The LEVEL's own word — "New subproject", never "New project". */
  label: string;
  /**
   * The level the child will occupy. Carried rather than re-derived by the
   * caller: `kind` cannot express it (a project and a subproject are both
   * `kind: "project"`), and this function is the only place that already
   * knows the generation.
   */
  level: NodeLevel;
}

/**
 * What the + on a row may create (owner directive 2026-08-31):
 *
 *     space (root) → [folder] → project → [folder] → subproject
 *
 * `generation` counts PROJECT levels at the node, itself included — a space
 * is 1, a project 2, a subproject 3; a folder reports its parent's count
 * (folders are transparent to depth). The server enforces the same grammar
 * in `assert_node_grammar`; this table only decides which buttons exist,
 * and the words on them.
 */
export function childCreationOptions(
  kind: NodeKind,
  generation: number,
  /** TPL-1b — `PROJECTS_TEMPLATES_ORGS` holds the org, so offer the picker. */
  withTemplate = false
): ChildOption[] {
  const project: ChildOption =
    generation === 1
      ? { kind: "project", label: "New project", level: "project" }
      : { kind: "project", label: "New subproject", level: "subproject" };
  const folder: ChildOption = {
    kind: "folder",
    label: "New folder",
    level: "folder",
  };

  if (generation > 2) return [];
  // A folder offers only the one level it holds; it cannot hold a folder.
  // The template entry follows the project entry and never leads, so the
  // single-click `+` on a row keeps making a blank project.
  const fromTemplate: ChildOption[] = withTemplate
    ? [{ ...project, label: "New from template…", template: true }]
    : [];
  return kind === "folder"
    ? [project, ...fromTemplate]
    : [project, ...fromTemplate, folder];
}

export interface ProjectGrant {
  project_id: string;
  subject: string;
}

/** Every id in a subtree, the node itself included. */
export function subtreeIds(node: ProjectNode): string[] {
  const out = [node.id];
  for (const child of node.children ?? []) out.push(...subtreeIds(child));
  return out;
}

/**
 * Does this node's board span more than one project?
 *
 * The board loads its tasks with `include_subtree: true`, so a node's task
 * set is its whole subtree's. That makes "Project" a real grouping axis on a
 * node that HAS descendant projects, and a structurally dead one everywhere
 * else: a leaf's tasks all carry the same `project_id`, so grouping by it
 * yields exactly one group, today and after any amount of work lands.
 *
 * ⚠️ The distinction is **structural, not contingent**. Grouping by assignee
 * can also produce one group — but that changes as people are assigned.
 * Project on a leaf cannot ever produce two, which is why this one is worth
 * hiding and the others are not.
 *
 * Folders are transparent, as everywhere in this grammar: a project whose
 * only child is a folder holding a subproject still spans two projects.
 */
export function spansMultipleProjects(node: ProjectNode): boolean {
  return (node.children ?? []).some(
    (child) => nodeKind(child) === "project" || spansMultipleProjects(child)
  );
}

/** Flatten a forest to `[node, depth]` pairs, for a sidebar that indents. */
export function flatten(
  nodes: readonly ProjectNode[],
  depth = 0
): Array<{ node: ProjectNode; depth: number }> {
  const out: Array<{ node: ProjectNode; depth: number }> = [];
  for (const node of nodes) {
    out.push({ node, depth });
    out.push(...flatten(node.children ?? [], depth + 1));
  }
  return out;
}

/**
 * `flatten`, leaving out every archived node and what hangs under it. The
 * server returns filed rows in the tree on purpose (the rail splits them out),
 * and every list a member PICKS from reads this instead (WS-64).
 */
export function flattenActive(
  nodes: readonly ProjectNode[],
  depth = 0
): Array<{ node: ProjectNode; depth: number }> {
  const out: Array<{ node: ProjectNode; depth: number }> = [];
  for (const node of nodes) {
    if (node.archived_at) continue;
    out.push({ node, depth });
    out.push(...flattenActive(node.children ?? [], depth + 1));
  }
  return out;
}

/**
 * The roots a Center's slice shows: those granted to `group:<slug>`.
 *
 * ⚠️ **Presentation only.** This narrows what the sidebar renders for a Center
 * link; it is NOT the access boundary. The server's grant model already
 * decided which projects came back at all, so a hand-edited `?center=` shows
 * nothing the caller could not already reach — it just shows a different
 * subset of it. Treating this as the boundary is the mistake `R9` exists to
 * name: hiding a control is a courtesy, the server check is the control.
 *
 * An unknown or absent slug returns the whole forest rather than an empty one:
 * a typo'd Center should look like "no filter", never like "you have nothing".
 */
export function filterByCenter(
  roots: readonly ProjectNode[],
  grants: readonly ProjectGrant[],
  centerSlug: string | null | undefined
): ProjectNode[] {
  const slug = (centerSlug ?? "").trim().toLowerCase();
  if (!slug) return [...roots];

  const subject = `group:${slug}`;
  const granted = new Set(
    grants
      .filter((g) => (g.subject ?? "").toLowerCase() === subject)
      .map((g) => g.project_id)
  );
  if (granted.size === 0) return [...roots];

  return roots.filter((root) => subtreeIds(root).some((id) => granted.has(id)));
}

/** A project and its ancestors, for a breadcrumb. */
/**
 * The SPACE a node belongs to — the first row on its path from the top.
 *
 * ⚠️ This is the scope of a project's tags and custom fields, and that is
 * why it exists. D-PM-16 makes a vocabulary org-wide or ROOT-local, never
 * per-node: a subproject has no tag set to manage, it reads its space's. So
 * the menu offers "Tags" on every row and the caller resolves which registry
 * that means, rather than hiding the entry where the answer is indirect.
 *
 * Statuses are deliberately NOT this: migration 196 gave every node the
 * option to own its own set, so `hasStatusSet` and `StatusSetControl` decide
 * those. Two vocabularies, two scoping rules, on purpose.
 *
 * Falls back to the node itself when the tree does not contain it — a stale
 * row should open its own screen rather than none.
 */
export function spaceOf<T extends ProjectNode>(
  roots: readonly T[],
  node: T
): T {
  const path = pathTo(roots as readonly ProjectNode[], node.id);
  return (path[0] as T | undefined) ?? node;
}

export function pathTo(
  roots: readonly ProjectNode[],
  projectId: string
): ProjectNode[] {
  for (const root of roots) {
    if (root.id === projectId) return [root];
    const below = pathTo(root.children ?? [], projectId);
    if (below.length) return [root, ...below];
  }
  return [];
}

/**
 * A task's place in the tree, for the task card's breadcrumb
 * (`TaskHeaderRow`'s `where`): one crumb per node, from the space down to the
 * task's own project. Empty when the tree does not hold the project — a
 * private project of mine, or a tree that has not loaded — and the card then
 * starts at the ref.
 */
export function taskWhere(
  roots: readonly ProjectNode[],
  projectId: string | null | undefined
): { id: string; name: string }[] {
  if (!projectId) return [];
  return pathTo(roots, projectId).map((node) => ({ id: node.id, name: displayNodeName(node) }));
}

/**
 * The level a node occupies within a forest — the answer a surface needs
 * when it holds a row but not its depth.
 *
 * Counts PROJECT ancestors along `pathTo`, so folders are transparent
 * exactly as they are on the server (`core._project_generation`). A node
 * the forest does not contain reports 'space', which is what an
 * unresolvable row looked like before this existed: it is the safest wrong
 * answer, because a space offers no run state and no destructive control.
 */
export function levelOf(
  roots: readonly ProjectNode[],
  projectId: string
): NodeLevel {
  const path = pathTo(roots, projectId);
  if (path.length === 0) return "space";
  const node = path[path.length - 1];
  const generations = path.filter((n) => nodeKind(n) === "project").length;
  return nodeLevel(nodeKind(node), generations);
}

/**
 * Refuse a move that would put a project inside its own subtree.
 *
 * The server refuses this too (a depth-bounded ancestor walk). Checking here as
 * well is not redundancy for its own sake: it stops the UI from optimistically
 * rendering a tree that cannot exist, then snapping back on the 422.
 */
export function canMoveUnder(
  roots: readonly ProjectNode[],
  projectId: string,
  newParentId: string | null
): boolean {
  if (newParentId === null) return true;
  if (newParentId === projectId) return false;
  const path = pathTo(roots, projectId);
  const node = path[path.length - 1];
  if (!node) return true;
  return !subtreeIds(node).includes(newParentId);
}

/* ── Moving a node (WS-27bk §9.12.4) ───────────────────────────────────────
 *
 * The server owns the grammar. `assert_node_grammar` is called by create AND
 * by move, and it is the only thing that decides. What follows is a MIRROR,
 * and it exists for one reason: a picker that offers an illegal target teaches
 * the rule by error message.
 *
 * ⚠️ **A mirror goes stale, so this one is fenced against the original.**
 * `tree.test.ts` reads `core.py` and asserts the cap and the two refusals are
 * still the ones spelled here. A silent divergence would show a legal target
 * as grey, which is worse than the error it replaces — the user cannot even
 * try.
 */

/** `core.MAX_PROJECT_GENERATIONS`. Space 1, project 2, subproject 3, stop. */
export const MAX_PROJECT_GENERATIONS = 3;

/**
 * The longest chain of PROJECT levels inside a node, itself included.
 *
 * A folder counts 0 and passes its children's depth through, because folders
 * are transparent to depth everywhere in this grammar. So a folder holding one
 * project reports 1, exactly as the project alone would.
 */
export function subtreeProjectDepth(node: ProjectNode): number {
  const own = nodeKind(node) === "project" ? 1 : 0;
  const children = (node.children ?? []).map(subtreeProjectDepth);
  return own + (children.length ? Math.max(...children) : 0);
}

/**
 * A node's generation — its PROJECT ancestors, itself included.
 *
 * A folder reports its nearest project ancestor's count, which is what makes
 * it transparent. 0 for a node that is not in the tree, which is also the
 * right answer for "the root", where a move to `null` lands.
 */
export function generationOf(
  roots: readonly ProjectNode[],
  projectId: string,
): number {
  const path = pathTo(roots, projectId);
  return path.filter((node) => nodeKind(node) === "project").length;
}

/**
 * Why this move is refused, or `null` when it is legal.
 *
 * ⚠️ **Returns the REASON, not a boolean.** A greyed row with no explanation
 * is a rule the user has to guess at, and the guesses are wrong in both
 * directions — people conclude the tree is broken, or that they lack a
 * permission. The picker shows this string on the disabled row.
 *
 * The wording follows the server's own refusals, because the two must not
 * describe the same rule differently.
 */
export function moveRefusal(
  roots: readonly ProjectNode[],
  projectId: string,
  parentId: string | null,
): string | null {
  const path = pathTo(roots, projectId);
  const node = path[path.length - 1];
  if (!node) return null;

  // The cycle rule first: it is the one that would corrupt the tree rather
  // than merely break the grammar.
  if (!canMoveUnder(roots, projectId, parentId)) {
    return "A node cannot move inside itself.";
  }

  const parentPath = parentId ? pathTo(roots, parentId) : [];
  const parent = parentPath[parentPath.length - 1] ?? null;
  if (parentId && !parent) return null;

  const parentKind = parent ? nodeKind(parent) : null;
  const parentGeneration = parentId ? generationOf(roots, parentId) : 0;
  const depth = subtreeProjectDepth(node);

  if (nodeKind(node) === "folder") {
    if (parentKind === null) {
      return "A folder cannot be a space. Put it inside a space or a project.";
    }
    if (parentKind === "folder") {
      return "A folder cannot hold another folder.";
    }
    // max(depth, 1): an EMPTY folder still reserves one generation for the
    // children it exists to hold. A folder under a subproject could legally
    // hold nothing, and that is a refusal rather than a placement.
    if (parentGeneration + Math.max(depth, 1) > MAX_PROJECT_GENERATIONS) {
      return "Too deep: a folder here could only hold nodes below the subproject level.";
    }
    return null;
  }

  if (parentGeneration + depth > MAX_PROJECT_GENERATIONS) {
    return depth > 1
      ? "Too deep: this node carries subprojects, and they would land below the floor."
      : "A subproject is the lowest level — it cannot contain projects.";
  }
  return null;
}

/* ── Effective run state (WS-27bg / D-PM-26) ───────────────────────────────
 *
 * A project's run state governs its whole subtree, the same way a
 * `pm_project_grants` row on a root covers everything below it. So a
 * subproject of a paused department is *effectively paused* even though its own
 * column still says `active` — and nothing is written to it to make that true,
 * which is D-PM-26's whole point.
 *
 * ⚠️ Status is writable at ANY depth here, unlike the lifecycle policy, which
 * is root-only and 422s on a child (migration 166). The distinction is real: a
 * policy is *configuration* and one per root is the right shape, while a run
 * state is a fact about a unit of work, and a subproject is a unit of work. A
 * firmware sub-project can legitimately pause while its siblings ship.
 */

/**
 * How restrictive each run state is. The effective state of a node is the MOST
 * restrictive value on its ancestor chain, itself included.
 *
 * The ordering is a judgement and is written down rather than left implicit:
 * `stopped` outranks `on_hold` because abandonment outranks a pause; both
 * outrank `queued`, which outranks `done`, which outranks `active`. The two
 * ends are the ones that matter and neither is arguable — `active` is the only
 * state in which work flows, and `stopped` is the only one from which it does
 * not return. The middle order only decides which *word* a nested node shows,
 * never whether it runs.
 */
const RESTRICTION: Record<string, number> = {
  active: 0,
  done: 1,
  queued: 2,
  on_hold: 3,
  stopped: 4,
};

function rank(state?: string | null): number {
  const key = state?.trim().toLowerCase() ?? "";
  // An unknown value ranks as `active` (0) rather than as maximally
  // restrictive: a client that has not learned a newer state must not silently
  // grey out a whole subtree it does not understand.
  return RESTRICTION[key] ?? 0;
}

/** The more restrictive of two run states — `a` when they tie. */
export function moreRestrictive(
  a?: string | null,
  b?: string | null
): string {
  const left = (a ?? "active").trim().toLowerCase() || "active";
  const right = (b ?? "active").trim().toLowerCase() || "active";
  return rank(right) > rank(left) ? right : left;
}

/** What a node's own state would be, defaulted. */
export function ownState(node: Pick<ProjectNode, "status">): string {
  const value = node.status?.trim().toLowerCase();
  return value || "active";
}

/**
 * The state a node actually behaves as, given the chain above it.
 *
 * `inherited` is the effective state of the PARENT (pass `null` at a root).
 * Returning the pair rather than one value is what lets the tree draw an
 * inherited state differently from a chosen one: a node showing "Paused"
 * because somebody paused *it* and a node showing "Paused" because its
 * department is paused are different facts, and a reader who cannot tell them
 * apart will go looking for the pause on the wrong row.
 */
export function effectiveState(
  node: Pick<ProjectNode, "status">,
  inherited?: string | null
): { state: string; inherited: boolean } {
  const own = ownState(node);
  const state = moreRestrictive(own, inherited);
  return { state, inherited: state !== own };
}
