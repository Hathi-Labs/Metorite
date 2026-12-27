/**
 * Projects · my projects, and the projects to join (WS-64 PJM-3, D-OP-18).
 *
 * Spec: `project-docs/specs/one_projects_app.md` §9g.3 rule 9. The server says
 * on each node of the tree whether the reader is in it (`my_role`) and whether
 * everyone can open it (`open_to_all`). This file chooses what the sidebar
 * draws from that. It is a view filter: it gives no right and hides no link.
 * The page looks a node up in the FULL tree, so a link to a project that the
 * sidebar does not draw still opens.
 *
 * Fence: `myProjects.test.ts`.
 */

import type { ProjectRow } from "./api";

/** "My projects" or "All projects". Only a person who sees every project has it. */
export type ProjectScope = "mine" | "all";

export const SCOPE_TABS: { id: ProjectScope; label: string }[] = [
  { id: "mine", label: "My projects" },
  { id: "all", label: "All projects" },
];

export const BROWSE_LABEL = "Browse projects";
export const NO_PROJECT_TITLE = "You are not in a project yet";
/** The empty sidebar with members on. The dark product keeps its own line. */
export const NO_PROJECT_RAIL =
  "You are not in a project yet. Join one below, or ask a project admin to add you.";
export const NO_PROJECT_BODY =
  "Join a project that is open to everyone, or ask a project admin to add you.";
export const NOTHING_TO_JOIN =
  "There is no other open project to join. Ask a project admin to add you.";

/** What `GET /projects/tree` says about members. Every key is absent with the flag off. */
export interface MembersFacts {
  members_on?: boolean;
  scope?: ProjectScope;
}

/** What the top bar says that the tree holds. With members off, as before. */
export function treeSubtitle(facts: MembersFacts): string {
  return facts.members_on && facts.scope !== "all"
    ? "The projects you are in"
    : "Every space you can see";
}

/** The nodes with a role, and the nodes above them. The rest does not draw. */
export function mineOnly(roots: readonly ProjectRow[]): ProjectRow[] {
  const out: ProjectRow[] = [];
  for (const node of roots) {
    const children = mineOnly(node.children ?? []);
    if (node.my_role || children.length > 0) out.push({ ...node, children });
  }
  return out;
}

/**
 * The team tree of the sidebar. With members off it is the tree as it came,
 * the same array, so nothing changes for that company.
 */
export function sidebarRoots(
  roots: ProjectRow[],
  facts: MembersFacts | null | undefined,
): ProjectRow[] {
  if (!facts?.members_on || facts.scope === "all") return roots;
  return mineOnly(roots);
}

export interface JoinableProject {
  node: ProjectRow;
  /** The names of the projects above it, from the top. Empty for a space. */
  path: string[];
}

/** The open projects that the reader is not in, in tree order. No filed one. */
export function joinable(roots: readonly ProjectRow[], path: string[] = []): JoinableProject[] {
  const out: JoinableProject[] = [];
  for (const node of roots) {
    if (node.archived_at) continue;
    if (node.open_to_all && !node.my_role) out.push({ node, path });
    out.push(...joinable(node.children ?? [], [...path, node.name]));
  }
  return out;
}

/** The rows whose name or path holds each word of the query. */
export function matching(rows: readonly JoinableProject[], query: string): JoinableProject[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return rows.filter((row) => {
    const text = [...row.path, row.node.name].join(" ").toLowerCase();
    return words.every((word) => text.includes(word));
  });
}

/** The muted line of a row: where the project sits, and its size. */
export function joinHint({ node, path }: JoinableProject): string {
  const open = Math.max(0, (node.tasks ?? 0) - (node.done ?? 0) - (node.cancelled ?? 0));
  const size = `${open} open ${open === 1 ? "task" : "tasks"}`;
  return path.length ? `${path.join(" › ")} · ${size}` : size;
}
