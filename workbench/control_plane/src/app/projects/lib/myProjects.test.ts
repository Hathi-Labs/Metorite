/**
 * WS-64 PJM-3 (D-OP-18) — what the sidebar draws, and what Browse lists.
 * Spec: project-docs/specs/one_projects_app.md §9g.3 rule 9.
 */
import { describe, expect, it } from "vitest";

import type { ProjectRow } from "./api";
import { joinHint, joinable, matching, mineOnly, sidebarRoots, treeSubtitle } from "./myProjects";

const node = (id: string, over: Partial<ProjectRow> = {}): ProjectRow =>
  ({ id, name: id, my_role: null, open_to_all: false, children: [], ...over }) as ProjectRow;

/** A space that I only see, with one project of mine, one open and one filed. */
const TREE = [
  node("Clients", {
    open_to_all: true,
    children: [
      node("Villa", { my_role: "member", open_to_all: true, children: [node("Phase 2", { my_role: "member", open_to_all: true })] }),
      node("Cafe", { open_to_all: true, tasks: 5, done: 2, cancelled: 1 }),
      node("Old", { open_to_all: true, archived_at: "2026-01-01" }),
    ],
  }),
  node("Closed"),
  node("Home", { my_role: "admin" }),
];
const names = (rows: readonly ProjectRow[]): string[] =>
  rows.flatMap((r) => [r.name, ...names(r.children ?? [])]);

describe("the sidebar", () => {
  it("draws the projects with a role, and the ones above them", () => {
    expect(names(mineOnly(TREE))).toEqual(["Clients", "Villa", "Phase 2", "Home"]);
  });
  it("is the same array with members off, and with All projects", () => {
    expect(sidebarRoots(TREE, {})).toBe(TREE);
    expect(sidebarRoots(TREE, null)).toBe(TREE);
    expect(sidebarRoots(TREE, { members_on: true, scope: "all" })).toBe(TREE);
    expect(names(sidebarRoots(TREE, { members_on: true, scope: "mine" }))).not.toContain("Closed");
  });
  it("has a top bar line that matches what the tree holds", () => {
    expect(treeSubtitle({})).toBe("Every space you can see");
    expect(treeSubtitle({ members_on: true })).toBe("The projects you are in");
    expect(treeSubtitle({ members_on: true, scope: "mine" })).toBe("The projects you are in");
    expect(treeSubtitle({ members_on: true, scope: "all" })).toBe("Every space you can see");
  });
  it("changes no node of the full tree, which each link reads", () => {
    const before = JSON.stringify(TREE);
    mineOnly(TREE);
    expect(JSON.stringify(TREE)).toBe(before);
  });
});

describe("Browse projects", () => {
  it("lists the open projects that I am not in, and no filed or closed one", () => {
    expect(joinable(TREE).map((r) => [...r.path, r.node.name])).toEqual([["Clients"], ["Clients", "Cafe"]]);
  });
  it("finds by each word of the name or the path", () => {
    expect(matching(joinable(TREE), "clients caf").map((r) => r.node.name)).toEqual(["Cafe"]);
    expect(matching(joinable(TREE), "nothing")).toEqual([]);
  });
  it("says where a project sits and how much is open", () => {
    expect(joinHint(joinable(TREE)[1])).toBe("Clients · 2 open tasks");
    expect(joinHint({ node: node("X", { tasks: 1 }), path: [] })).toBe("1 open task");
  });
});
