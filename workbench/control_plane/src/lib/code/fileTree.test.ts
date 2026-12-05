/**
 * ONE-1a fence: the file tree that the Workshop draws, lifted out of its page.
 *
 * Mutation 1: push each file at the root. "groups by path segments" turns red.
 * Mutation 2: drop the sort in `treeLevel`. "orders folders then files" turns red.
 */
import { describe, expect, it } from "vitest";

import { buildFileTree, treeLevel } from "./fileTree";

describe("buildFileTree", () => {
  it("groups by path segments, to any depth", () => {
    const tree = buildFileTree([{ path: "index.html" }, { path: "src/App.tsx" }, { path: "src/ui/Card.tsx" }]);
    expect(tree.files.map((f) => f.path)).toEqual(["index.html"]);
    const src = tree.dirs.get("src");
    expect(src?.files.map((f) => f.path)).toEqual(["src/App.tsx"]);
    expect(src?.dirs.get("ui")?.files.map((f) => f.path)).toEqual(["src/ui/Card.tsx"]);
  });

  it("keeps the fields of each file", () => {
    const tree = buildFileTree([{ path: "a.ts", size: 3 }]);
    expect(tree.files[0]).toEqual({ path: "a.ts", size: 3 });
  });

  it("gives an empty tree for no files", () => {
    const tree = buildFileTree([]);
    expect(tree.files).toEqual([]);
    expect(tree.dirs.size).toBe(0);
  });
});

describe("treeLevel", () => {
  it("orders folders then files, each A to Z", () => {
    const tree = buildFileTree([{ path: "z.ts" }, { path: "b/x.ts" }, { path: "a.ts" }, { path: "a/y.ts" }]);
    const level = treeLevel(tree);
    expect(level.dirs).toEqual(["a", "b"]);
    expect(level.files.map((f) => f.path)).toEqual(["a.ts", "z.ts"]);
  });
});
