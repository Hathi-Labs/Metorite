/**
 * REL-R4c-3. The search of a Studio relation to a bare `task`, `person` or `project`, apart from React.
 *
 * A bare core name that the app declares as no object (`coreKindOf`) links a record of another app.
 * The form then picks that record by name, through the client of the owning app, as the signed-in
 * member. This module adds no `fetch` and no server route:
 *
 * - A task searches `GET /projects/search` through `projectsApi.search`. The route applies the
 *   visibility, triage and archived rules of Projects. It refuses a short text query with a 422, so
 *   the search asks only a query that `isSearchableQuery` passes (3 characters, or a task number).
 * - A person searches `GET /people/?status=active` through `peopleApi.directory`. The hit is the
 *   `people.id` of the row, never an email and never an `app_user` id.
 * - A project reads `GET /projects/tree` through `projectsApi.tree`, once for the life of the
 *   picker, and filters the names here. The route has no `q`. A folder is no pick.
 *
 * A pick holds the id of the record. The form saves it as `{ id }`, the value that the door names.
 *
 * Fence: `relatedPick.test.ts`.
 */
import { PeopleApiError, peopleApi } from "@/app/people/lib/api";
import { ProjectsApiError, type ProjectRow, projectsApi } from "@/app/projects/lib/api";
import { MIN_QUERY, cleanQuery, isSearchableQuery } from "@/app/projects/lib/search";

import { hitNameOf } from "./corePick";
import type { CoreBareTarget } from "./coreTargets";

/** The hits of one search. */
export const RELATED_PICK_PAGE = 10;

/** The words of each other failed search. They equal `PICK_FAILED` of `relationPick.ts`. */
export const RELATED_PICK_FAILED = "The search failed. Try again.";

/** The hint of a task query that is too short to send. */
export const TASK_QUERY_SHORT = `Type ${MIN_QUERY} or more characters to search tasks.`;

/** The words of a refused search, for a 403 and a 404 alike. The message of the server never shows. */
export const RELATED_SEARCH_REFUSED: Readonly<Record<CoreBareTarget, string>> = {
  task: "You cannot search tasks.",
  person: "You cannot search people.",
  project: "You cannot search projects.",
};

/** The pick target of a relation to a bare core name: the core name and the label of a pick. */
export interface RelatedPickTarget {
  related: CoreBareTarget;
  label: string;
}

// One object for each kind, so a memo of the picker keeps its project cache across renders.
const RELATED_TARGETS: Readonly<Record<CoreBareTarget, RelatedPickTarget>> = {
  task: Object.freeze({ related: "task", label: "Task" }),
  person: Object.freeze({ related: "person", label: "Person" }),
  project: Object.freeze({ related: "project", label: "Project" }),
};

/** The pick target of a core kind, or null when the kind is no bare core name. */
export function relatedPickTarget(kind: string | null): RelatedPickTarget | null {
  return kind !== null && Object.hasOwn(RELATED_TARGETS, kind) ? RELATED_TARGETS[kind as CoreBareTarget] : null;
}

/** A task query that is too short to send. The picker shows `TASK_QUERY_SHORT` for it. */
export class ShortTaskQuery extends Error {
  constructor() {
    super(TASK_QUERY_SHORT);
    this.name = "ShortTaskQuery";
  }
}

type Hit = { id: string; name: string };

/** The hits of some rows: no row without an id, no id of `exclude`, a name and never an id, 10 at most. */
function keep(rows: Iterable<{ id: unknown; name: unknown }>, exclude: readonly string[]): Hit[] {
  const skip = new Set(exclude);
  const out: Hit[] = [];
  for (const row of rows) {
    if (typeof row.id !== "string" || !row.id || skip.has(row.id)) continue;
    out.push({ id: row.id, name: hitNameOf(row.name, row.id) });
    if (out.length >= RELATED_PICK_PAGE) break;
  }
  return out;
}

/**
 * The tasks that match a query. A query that `isSearchableQuery` refuses sends nothing: it throws
 * `ShortTaskQuery`, and `relatedPickFailed` gives the hint. So an empty box shows the hint too.
 */
export async function searchTasks(query: string, exclude: readonly string[] = []): Promise<Hit[]> {
  const term = cleanQuery(query);
  if (!isSearchableQuery(term)) throw new ShortTaskQuery();
  const page = await projectsApi.search(term);
  return keep((page.rows ?? []).map((r) => ({ id: r.id, name: r.title })), exclude);
}

/**
 * The active people that match a query. The name is the preferred name, else the name. The route
 * matches `q` against the name and not the preferred name, a known gap.
 */
export async function searchPeople(query: string, exclude: readonly string[] = []): Promise<Hit[]> {
  const page = await peopleApi.directory({ q: query.trim(), status: "active" });
  return keep(
    (page.rows ?? []).map((r) => ({ id: r.id, name: r.preferred_name?.trim() || r.name })), exclude);
}

/** The project tree of a member, as the tree route gives it. */
export interface ProjectTree {
  rows?: readonly ProjectRow[];
  personal?: readonly ProjectRow[];
}

/** Each project of a tree, the shared rows and then the personal rows. A folder is no project, but its children are read. */
export function treeProjects(tree: ProjectTree): ProjectRow[] {
  const out: ProjectRow[] = [];
  const walk = (nodes: readonly ProjectRow[] | undefined) => {
    for (const n of nodes ?? []) {
      if (n.kind !== "folder") out.push(n);
      walk(n.children);
    }
  };
  walk(tree.rows);
  walk(tree.personal);
  return out;
}

/**
 * The search of the projects of one picker. It reads the tree once and keeps it, so a key press
 * reads nothing. A failed read is not kept, so the next key press reads again.
 */
export function projectSearch(load: () => Promise<ProjectTree> = () => projectsApi.tree()) {
  let tree: Promise<ProjectRow[]> | null = null;
  return async (query: string, exclude: readonly string[] = []): Promise<Hit[]> => {
    if (!tree) {
      const mine = load().then(treeProjects);
      tree = mine;
      mine.catch(() => { if (tree === mine) tree = null; });
    }
    const all = await tree;
    const q = query.trim().toLowerCase();
    return keep(all.filter((p) => !q || (p.name ?? "").toLowerCase().includes(q)), exclude);
  };
}

/**
 * The words of a failed search. A short task query gives the hint. A 403 and a 404 give the same
 * fixed words, so the member learns nothing about the rule. Each other failure gives the fixed
 * try-again words. The message of the error never shows.
 */
export function relatedPickFailed(target: RelatedPickTarget, error: unknown): string {
  if (error instanceof ShortTaskQuery) return TASK_QUERY_SHORT;
  if ((error instanceof ProjectsApiError || error instanceof PeopleApiError) && (error.status === 403 || error.status === 404)) {
    return RELATED_SEARCH_REFUSED[target.related];
  }
  return RELATED_PICK_FAILED;
}

/** The picker of a related target: its label, its search and the words of a failure. */
export function relatedPicker(target: RelatedPickTarget): {
  label: string;
  search: (query: string, exclude: readonly string[]) => Promise<Hit[]>;
  failed: (error: unknown) => string;
} {
  const search = target.related === "task" ? searchTasks
    : target.related === "person" ? searchPeople
      : projectSearch();
  return { label: target.label, search, failed: (error) => relatedPickFailed(target, error) };
}
