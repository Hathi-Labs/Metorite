/**
 * STU-G3a fence (Explorer): `buildOutline` makes the tree of the Studio IDE from the DRAFT manifest.
 *
 * Mutation 1: drop a branch from `buildOutline` (for example "Rules"). "always has the seven branches" turns red.
 * Mutation 2: return no "None yet" child for an empty branch. "shows None yet" turns red.
 * Mutation 3: let `buildOutline` throw on a non-object. "never throws" turns red.
 * Mutation 4: drop the fields of an object from its children. "an object holds its fields" turns red.
 * Mutation 5 (STU-CF-R2): keep an empty branch in `settingsNode`. "never shows None yet" turns red.
 * Mutation 6 (STU-CF-R2): list the paths flat in `fileOutline`. "is a real folder tree" turns red.
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { BRANCHES, EMPTY_HINT, NONE_YET, branchIds, buildOutline, fileOutline, settingsNode, type OutlineNode, rowOnlyOpens } from "./buildOutline";

const manifest = {
  studio: 1, id: "train", name: "Metorite Train", purpose: "Track milestones",
  objects: [
    { name: "milestone", label: "Milestones", fields: [
      { key: "title", type: "text", required: true }, { key: "status", type: "select", label: "Status", options: ["A"] },
    ], rules: [{ name: "close_needs_done", kind: "constraint" }] },
    { name: "station", fields: [] },
  ],
  views: [{ id: "track", block: "board", title: "Train track", object: "milestone" }],
  actions: [{ id: "list_m", uses: "object:milestone.list" }],
  workflows: [{ id: "weekly" }],
  skill: { description: "Answers about milestones" },
  contributes: { jobs: [{ verb: "x" }], empty: [] },
};

const labels = (o: ReturnType<typeof buildOutline>) => o.root?.children?.map((c) => c.label);

describe("buildOutline", () => {
  it("always has the seven branches, in order", () => {
    expect(labels(buildOutline(manifest))).toEqual(["Data", "Views", "Actions", "Rules", "Workflows", "Skill", "Code blocks"]);
    expect(labels(buildOutline({ studio: 1, id: "a", name: "A", purpose: "p" }))).toHaveLength(BRANCHES.length);
  });

  it("names the app at the root", () => {
    expect(buildOutline(manifest).root).toMatchObject({ kind: "app", label: "Metorite Train" });
    expect(buildOutline({ id: "only-id" }).root?.label).toBe("only-id");
    expect(buildOutline({}).root?.label).toBe("Untitled app");
  });

  it("an object holds its fields, and a click on it selects the object in the tabs", () => {
    const data = buildOutline(manifest).root!.children![0];
    const [m, s] = data.children!;
    expect(m).toMatchObject({ kind: "object", label: "Milestones", object: "milestone", tab: "preview", hint: "2 fields" });
    expect(m.children!.map((c) => c.label)).toEqual(["title", "Status"]);
    expect(m.children![0].hint).toBe("text · required");
    expect(s.children).toBeUndefined();
  });

  it("shows None yet in a branch with nothing in it", () => {
    const empty = buildOutline({ studio: 1, id: "a", name: "A", purpose: "p" });
    for (const b of empty.root!.children!) {
      expect(b.children).toHaveLength(1);
      expect(b.children![0]).toMatchObject({ kind: "none", label: NONE_YET });
    }
    // A branch with parts has no None-yet child.
    const full = buildOutline(manifest).root!.children!;
    expect(full[0].children!.some((c) => c.kind === "none")).toBe(false);
  });

  it("reads rules, workflows, the skill and the code blocks", () => {
    const [, views, actions, rules, workflows, skill, code] = buildOutline(manifest).root!.children!;
    expect(views.children![0]).toMatchObject({ label: "Train track", hint: "board", tab: "views" });
    expect(actions.children![0].hint).toBe("object:milestone.list");
    expect(rules.children![0].label).toBe("milestone · close_needs_done");
    expect(workflows.children![0].label).toBe("weekly");
    expect(skill.children![0].label).toBe("Answers about milestones");
    expect(code.children!.map((c) => c.label)).toEqual(["jobs"]);
  });

  it("never throws, and gives an empty tree with a hint for a bad manifest", () => {
    for (const bad of [null, undefined, 4, "x", [], [1]]) {
      expect(() => buildOutline(bad)).not.toThrow();
      expect(buildOutline(bad)).toEqual({ root: null, hint: EMPTY_HINT });
    }
    const odd = { name: 5, objects: [null, 3, { fields: "no" }, { name: "o", fields: [null, { key: 1 }] }], views: "x", skill: 3 };
    expect(() => buildOutline(odd)).not.toThrow();
  });

  it("gives every node a unique id, and lists the nodes that open", () => {
    const o = buildOutline(manifest);
    const ids: string[] = [];
    const walk = (n: NonNullable<typeof o.root>) => { ids.push(n.id); n.children?.forEach(walk); };
    walk(o.root!);
    expect(new Set(ids).size).toBe(ids.length);
    expect(branchIds(o)).toContain("branch:data");
    expect(branchIds(buildOutline(null))).toEqual([]);
  });
  it("adds the Pages and Rail branches only with the frame option", () => {
    expect(labels(buildOutline(manifest, { frame: false }))).toEqual(labels(buildOutline(manifest)));
    const framed = { ...manifest, views: [{ id: "track", block: "board", object: "milestone" }],
      pages: [{ id: "home", title: "Home", cells: [{ view: "track" }] }],
      nav: [{ title: "Work", rows: [{ page: "home", label: "Start" }] }] };
    const o = buildOutline(framed, { frame: true });
    expect(labels(o)).toEqual(["Data", "Views", "Pages", "Rail", "Actions", "Rules", "Workflows", "Skill", "Code blocks"]);
    const [pages, rail] = o.root!.children!.slice(2, 4);
    expect(pages.children![0]).toMatchObject({ id: "page:home", label: "Home", tab: "pages", page: "home" });
    expect(pages.children![0].children![0]).toMatchObject({ label: "track", tab: "pages" });
    expect(rail.children![0]).toMatchObject({ label: "Work", tab: "pages" });
    expect(rail.children![0].children![0]).toMatchObject({ label: "Start", page: "home" });
  });

  it("shows the built-in pages and the default rail with the frame option and no pages", () => {
    const o = buildOutline(manifest, { frame: true });
    const pages = o.root!.children!.find((c) => c.id === "branch:pages")!;
    expect(pages.children!.length).toBeGreaterThan(0);
    const ids: string[] = [];
    const walk = (n: NonNullable<typeof o.root>) => { ids.push(n.id); n.children?.forEach(walk); };
    walk(o.root!);
    expect(new Set(ids).size).toBe(ids.length);
  });

  // ── G8c: the Files branch ──
  it("has no Files branch unless the page passes the files (G8c)", () => {
    expect(labels(buildOutline(manifest))).not.toContain("Files");
    expect(labels(buildOutline(manifest, { files: null }))).not.toContain("Files");
  });
  it("adds a Files branch after Rules, with one node for each path, and None yet for none (G8c)", () => {
    const o = buildOutline(manifest, { files: { paths: ["lib/util.ts", "screens/App.tsx"] } });
    expect(labels(o)).toEqual(["Data", "Views", "Actions", "Rules", "Files", "Workflows", "Skill", "Code blocks"]);
    const files = o.root!.children!.find((c) => c.id === "branch:files")!;
    expect(files).toMatchObject({ kind: "branch", tab: "files", hint: "2" });
    expect(files.children![1]).toMatchObject({ id: "file:screens/App.tsx", kind: "file", label: "screens/App.tsx", tab: "files", file: "screens/App.tsx" });
    const empty = buildOutline(manifest, { files: { paths: [] } }).root!.children!.find((c) => c.id === "branch:files")!;
    expect(empty.children).toEqual([{ id: "files:none", kind: "none", label: NONE_YET }]);
  });
  it("keeps every id unique with the Files branch (G8c)", () => {
    const ids: string[] = [];
    const walk = (n: NonNullable<ReturnType<typeof buildOutline>["root"]>) => { ids.push(n.id); n.children?.forEach(walk); };
    walk(buildOutline(manifest, { frame: true, files: { paths: ["a.ts", "b.ts"] } }).root!);
    expect(new Set(ids).size).toBe(ids.length);
  });
});

const walk = (n: OutlineNode, out: OutlineNode[] = []): OutlineNode[] => {
  out.push(n);
  n.children?.forEach((c) => walk(c, out));
  return out;
};

describe("settingsNode (STU-CF-R2)", () => {
  it("is ONE node that holds the manifest model", () => {
    const s = settingsNode(manifest)!;
    expect(s).toMatchObject({ id: "settings", kind: "settings", label: "Settings" });
    expect(s.children!.map((c) => c.label)).toEqual(["Data", "Views", "Actions", "Rules", "Workflows", "Skill", "Code blocks"]);
  });

  it("never shows None yet, and drops each empty branch", () => {
    const s = settingsNode({ id: "a", objects: [{ name: "job", fields: [] }] }, { frame: true })!;
    expect(s.children!.map((c) => c.label)).toEqual(["Data"]);
    expect(walk(settingsNode(manifest, { frame: true })!).some((n) => n.kind === "none" || n.label === NONE_YET)).toBe(false);
  });

  it("shows Pages and Rail only when the draft declares them", () => {
    expect(walk(settingsNode(manifest, { frame: true })!).map((n) => n.label)).not.toContain("Pages");
    const s = settingsNode({ ...manifest, pages: [{ id: "today", title: "Today", views: ["track"] }], nav: [{ page: "today" }] }, { frame: true })!;
    expect(s.children!.map((c) => c.label)).toEqual(["Data", "Views", "Pages", "Rail", "Actions", "Rules", "Workflows", "Skill", "Code blocks"]);
  });

  it("gives a field only its required mark, so the name of the field fits the pane", () => {
    const fields = walk(settingsNode(manifest)!).filter((n) => n.kind === "field");
    expect(fields.map((n) => n.hint)).toEqual(["*", undefined]);
  });

  it("is absent for a new app and for a manifest that is not an object", () => {
    expect(settingsNode({ studio: 1, id: "a", name: "A", purpose: "p", objects: [], views: [], actions: [], workflows: [] }, { frame: true })).toBeNull();
    expect(settingsNode(null)).toBeNull();
  });
});

describe("fileOutline (STU-CF-R2)", () => {
  const paths = ["tests/volume.test.ts", "README.md", "lib/volume.ts", "screens/Calculator.tsx", "components/Row.tsx", "data/rates.json", "extra/z.ts", "screens/rates/index.tsx"];

  it("is a real folder tree, in the order of an app, with the root files last", () => {
    const tree = fileOutline(paths);
    expect(tree.map((n) => n.label)).toEqual(["screens", "components", "lib", "data", "tests", "extra", "README.md"]);
    expect(tree[0]).toMatchObject({ kind: "folder", id: "dir:screens" });
    expect(tree[0].children!.map((n) => n.label)).toEqual(["rates", "Calculator.tsx"]);
    expect(tree[0].children![0].children![0]).toMatchObject({ kind: "file", label: "index.tsx", file: "screens/rates/index.tsx", tab: "files" });
  });

  it("names each path once, with unique ids", () => {
    const all = fileOutline(paths).flatMap((n) => walk(n));
    expect(all.filter((n) => n.file).map((n) => n.file).sort()).toEqual([...paths].sort());
    expect(new Set(all.map((n) => n.id)).size).toBe(all.length);
    expect(fileOutline([])).toEqual([]);
  });
});

// Verifier finding F7. Mutation: let a branch of the one IDE pick. "a Settings group only opens" turns red.
describe("a row that only opens (STU-CF-R2)", () => {
  it("a Settings group only opens in the one IDE, and a part still picks", () => {
    for (const kind of ["folder", "settings", "branch"] as const) expect(rowOnlyOpens(kind, true)).toBe(true);
    for (const kind of ["file", "object", "field", "action", "code", "view"] as const) expect(rowOnlyOpens(kind, true)).toBe(false);
    // The tree as before: a branch opens its tab.
    expect(rowOnlyOpens("branch", false)).toBe(false);
  });

  it("the Explorer asks this rule, and picks nothing for such a row", () => {
    const explorer = readFileSync(new URL("../../app/studio/build/components/Explorer.tsx", import.meta.url), "utf8");
    expect(explorer).toContain("const only = rowOnlyOpens(n.kind, nodes !== undefined);");
    expect(explorer).toMatch(/if \(only\) return;\s+onPick\(/);
  });
});
