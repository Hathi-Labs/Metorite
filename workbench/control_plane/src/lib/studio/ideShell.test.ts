/**
 * STU-CF-R2 fence: the rules of the one Studio IDE.
 *
 * Mutation 1: give the bar the raw name. "never shows the first words of the ask" turns red.
 * Mutation 2: drop the folder shape in `ideScreens`. "reads both shapes of a screen" turns red.
 * Mutation 3: need an object in `stagePages`. "an app with screens and no object is never empty" turns red.
 * Mutation 4: mark an unchanged file in `turnMarks`. "marks only what a turn added or changed" turns red.
 * Mutation 5: let `partOf` walk past `stop`. "stops at the stage" turns red.
 */
import { describe, expect, it } from "vitest";

import {
  APP_PAGE, DRAFT_STATE, cleanAppName, compileWords, consoleWords, ideScreens, isEmptyHint, partOf, problemsWords, selectDraft,
  stagePage, stagePages, stateLabel, turnMarks, type PartNode,
} from "./ideShell";

describe("the bar", () => {
  it("says who can open the draft, and names the live version", () => {
    expect(stateLabel(null)).toBe(DRAFT_STATE);
    expect(DRAFT_STATE).toBe("Draft · only you");
    expect(stateLabel(3)).toBe("Live v3");
  });

  it("never shows the first words of the ask as the name", () => {
    const manifest = { purpose: "Build me an app: A simple calculator that takes an STL file and gives the print cost" };
    expect(cleanAppName("A simple calculator that takes", manifest)).toBe("Calculator");
    // A name that someone gave stays, also when it is short and starts the ask.
    expect(cleanAppName("STL cost calculator", manifest)).toBe("STL cost calculator");
    expect(cleanAppName("Loans", { purpose: "Loans that we track" })).toBe("Loans");
    expect(cleanAppName("  ", null)).toBe("New app");
  });
});

describe("the running app", () => {
  const files = {
    "screens/Calculator.tsx": "export default () => null",
    "screens/rates/index.tsx": "export default () => null",
    "screens/rates/Row.tsx": "export default () => null",
    "lib/volume.ts": "export const v = 1",
    "modules/m/index.ts": "export const m = 1",
    "AGENTS.md": "# notes",
  };

  it("reads both shapes of a screen, each with the map that compiles it", () => {
    const screens = ideScreens(files);
    expect(screens.map((s) => s.name)).toEqual(["Calculator", "rates"]);
    expect(screens[0].entry).toBe("screens/Calculator.tsx");
    expect(Object.keys(screens[0].files)).toContain("lib/volume.ts");
    expect(Object.keys(screens[0].files)).not.toContain("modules/m/index.ts");
    expect(Object.keys(screens[0].files)).not.toContain("AGENTS.md");
    expect(screens[1].entry).toBe("index.tsx");
    expect(Object.keys(screens[1].files).sort()).toEqual(["Row.tsx", "index.tsx"]);
    expect(screens[1].path).toBe("screens/rates/index.tsx");
  });

  it("an app with screens and no object is never empty", () => {
    expect(stagePages({ objects: [] }, ideScreens(files)).map((p) => p.id)).toEqual(["Calculator", "rates"]);
  });

  it("puts the declared app first, and gives nothing for a new app", () => {
    const manifest = { objects: [{ name: "job" }], views: [{ id: "all" }] };
    expect(stagePages(manifest, ideScreens(files))[0]).toEqual({ id: APP_PAGE, label: "App" });
    expect(stagePages({ objects: [{ name: "job" }] }, []).map((p) => p.id)).toEqual([APP_PAGE]);
    expect(stagePages({ objects: [], views: [] }, [])).toEqual([]);
    expect(stagePages(null, [])).toEqual([]);
  });

  it("keeps the pick of the member while it exists", () => {
    const pages = [{ id: "A" }, { id: "B" }];
    expect(stagePage(pages, "B")).toBe("B");
    expect(stagePage(pages, "gone")).toBe("A");
    expect(stagePage([], "B")).toBeNull();
  });
});

describe("the strip", () => {
  it("says the compile, the console and the problems", () => {
    expect(compileWords({ phase: "ok", ms: 179.6, errors: [] })).toBe("Compiled 180 ms");
    expect(compileWords({ phase: "ok", ms: 0.2, errors: [] })).toBe("Compiled 1 ms");
    expect(compileWords({ phase: "compiling", ms: null, errors: [] })).toBe("Compiling…");
    expect(compileWords({ phase: "failed", ms: 3, errors: ["x"] })).toBe("Compile failed");
    expect(compileWords({ phase: "none", ms: null, errors: [] })).toBeNull();
    expect(consoleWords(0)).toBe("Console clean");
    expect(consoleWords(1)).toBe("Console: 1 error");
    expect(consoleWords(4)).toBe("Console: 4 errors");
    expect(problemsWords(0)).toBe("Problems 0");
    // An app with no object is no problem here, and each other warning stays one.
    expect(isEmptyHint({ severity: "warning", path: "$.objects" })).toBe(true);
    expect(isEmptyHint({ severity: "error", path: "$.objects" })).toBe(false);
    expect(isEmptyHint({ severity: "warning", path: "$.views[0]" })).toBe(false);
  });
});

describe("the marks of a turn", () => {
  it("marks only what a turn added or changed", () => {
    expect(turnMarks({ "a.ts": "1", "b.ts": "2", "c.ts": "3" }, { "a.ts": "1", "b.ts": "22", "d.ts": "4" })).toEqual({
      "b.ts": "changed", "d.ts": "new",
    });
    expect(turnMarks({}, {})).toEqual({});
  });
});

/** A fake element: the four things that `partOf` reads. */
function el(tagName: string, text = "", attrs: Record<string, string> = {}, parent: PartNode | null = null, heading: string | null = null): PartNode {
  return {
    tagName, textContent: text, parentElement: parent,
    getAttribute: (name) => attrs[name] ?? null,
    querySelector: () => (heading === null ? null : { textContent: heading }),
  };
}

describe("Select", () => {
  const stage = el("DIV", "everything", { "aria-label": "never" });

  it("names a control, a labelled part, or the card that holds the click", () => {
    expect(partOf(el("BUTTON", "  Get   quote "), stage, "x").label).toBe("Get quote");
    expect(partOf(el("DIV", "", { "aria-label": "Total cost" }), stage, "x").label).toBe("Total cost");
    const card = el("DIV", "Weight 12 g", {}, stage, "Material");
    expect(partOf(el("DIV", "", {}, card), stage, "x")).toEqual({ label: "Material", node: card });
    expect(partOf(el("SPAN", "12 g", {}, stage), stage, "x").label).toBe("12 g");
  });

  it("stops at the stage, and falls back to the screen", () => {
    expect(partOf(el("DIV", "", {}, stage), stage, "Calculator")).toEqual({ label: "Calculator", node: stage });
    expect(partOf(null, stage, "").label).toBe("the app");
  });

  it("cuts a long name, and a name cannot close the quote", () => {
    expect(partOf(el("BUTTON", "a".repeat(200)), stage, "x").label).toHaveLength(60);
    expect(selectDraft("Total” now")).toBe("About “Total now” in the app: ");
  });
});
