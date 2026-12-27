/**
 * AH-6 fix round (task 5367, `navigation_shell.md` §4.6.9b): the Projects
 * dashboard selects no space, and a space made there opens on `/projects`.
 *
 * Mutations, each turns a case red:
 *   - return the first root on the dashboard -> "selects no space on the dashboard".
 *   - drop `!showHome &&` from `wantsAnalytics` -> "the page reads no analytics".
 *   - drop the push of a new space -> "a new space opens on /projects".
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { defaultSelection, newSpaceHref, phoneSheetFor } from "./homeSelection";

const PAGE = readFileSync(path.join(__dirname, "..", "page.tsx"), "utf8");

const A = { id: "a", archived_at: "2026-11-01" };
const B = { id: "b", archived_at: null };
const C = { id: "c" };

describe("the default selection", () => {
  it("selects no space on the dashboard, and drops one that a write left", () => {
    expect(defaultSelection([A, B, C], null, true)).toBeUndefined();
    expect(defaultSelection([A, B, C], { id: "b" }, true)).toBeNull();
  });

  it("keeps bare /projects on its first live space", () => {
    expect(defaultSelection([A, B, C], null, false)).toBe(B);
    expect(defaultSelection([A, B, C], { id: "gone" }, false)).toBe(B);
    expect(defaultSelection([A, B, C], { id: "c" }, false)).toBeUndefined();
    expect(defaultSelection([], { id: "c" }, false)).toBeNull();
    expect(defaultSelection([], null, false)).toBeUndefined();
  });

  it("the page runs the effect through the helper, with the dashboard state", () => {
    expect(PAGE).toContain("const next = defaultSelection(visibleRoots, selected, showHome);");
    expect(PAGE).toMatch(/\}, \[visibleRoots, navRoots, membersOn, selected, showHome\]\);/);
  });

  it("the page reads no analytics on the dashboard", () => {
    expect(PAGE).toContain("const wantsAnalytics = !showHome && (dashboardOnly || overview);");
  });
});

describe("the phone and a new space", () => {
  it("Views opens the Projects sheet on the dashboard", () => {
    expect(phoneSheetFor("projects-views", true)).toBe("tree");
    expect(phoneSheetFor("projects-views", false)).toBe("views");
    expect(phoneSheetFor("projects-tree", false)).toBe("tree");
    expect(PAGE).toContain("const which = phoneSheetFor(tab, showHomeRef.current);");
  });

  it("a new space opens on /projects, and the dashboard reads its summary again", () => {
    expect(newSpaceHref("s 1")).toBe("/projects?project=s%201");
    const body = PAGE.slice(PAGE.indexOf("async function submitProject("), PAGE.indexOf("async function submitTask("));
    expect(body).toMatch(/if \(showHome\) \{\s*invalidate\(projectsKey\("summary"\)\);/);
    expect(body).toContain('invalidate(projectsKey("tree"));');
    expect(body).toContain("router.push(newSpaceHref(created.id));");
  });
});
