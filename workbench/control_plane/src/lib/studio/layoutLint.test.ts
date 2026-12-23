// @vitest-environment node
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { clippedControlText, iconCoversText, repeatedHeadings, sidebarStacked, twoSearchBoxes } from "./layoutLint";

describe("layout lint (a): the icon over the text of a field", () => {
  const base = { label: "Search", fieldLeft: 100, fieldWidth: 240, iconLeft: 110, iconRight: 126 };
  it("names the field when padding-left (10 px) is less than the icon reach (26 px)", () => {
    expect(iconCoversText({ ...base, paddingLeft: 10 })).toBe(
      'Layout: the icon covers the text of the field "Search". Give the field room for the icon (the kit Input with icon does this).',
    );
  });
  it("passes the kit field (pl-8 = 32 px)", () => {
    expect(iconCoversText({ ...base, paddingLeft: 32 })).toBeNull();
  });
  it("ignores an icon at the right of the field", () => {
    expect(iconCoversText({ ...base, iconLeft: 310, iconRight: 326, paddingLeft: 10 })).toBeNull();
  });
});

describe("layout lint (b): clipped control text", () => {
  const c = { name: "Save the whole survey", scrollWidth: 140, clientWidth: 90, hasTitle: false, truncates: false };
  it("names a cut button", () => expect(clippedControlText(c)).toContain('"Save the whole survey"'));
  it("passes a button with a title, with truncate, or with a fit", () => {
    expect(clippedControlText({ ...c, hasTitle: true })).toBeNull();
    expect(clippedControlText({ ...c, truncates: true })).toBeNull();
    expect(clippedControlText({ ...c, scrollWidth: 91 })).toBeNull();
  });
});

describe("layout lint (c): the sidebar stacked above the page", () => {
  it("names the shell that stacks at 900 px (breakpoint 640 px)", () => {
    expect(sidebarStacked({ shellWidth: 900, breakpointPx: 640, navBottom: 120, mainTop: 120 })).toBe(
      "Layout: the app sidebar is stacked above the page at 900 px. A screen class overrides the kit layout.",
    );
  });
  it("passes a stack below the breakpoint, and a side by side shell", () => {
    expect(sidebarStacked({ shellWidth: 500, breakpointPx: 640, navBottom: 120, mainTop: 120 })).toBeNull();
    expect(sidebarStacked({ shellWidth: 900, breakpointPx: 640, navBottom: 700, mainTop: 0 })).toBeNull();
  });
});

describe("layout lint (d): the same heading twice in one view (task 5761)", () => {
  it("names a kit title that shows 3 times, ignoring case and spaces", () => {
    const got = repeatedHeadings(["Priority queue", "priority  queue", "Board", " Priority queue "], ["Priority queue"]);
    expect(got).toHaveLength(1);
    expect(got[0]).toContain('"Priority queue" shows 3 times');
    expect(got[0]).toContain("AppShell title is the app name");
  });
  it("passes distinct headings and empty ones", () => {
    expect(repeatedHeadings(["Open roles", "Open roles overview", "", "  "], ["Open roles"])).toEqual([]);
  });
  it("passes headings that repeat and are no kit title: two records of one customer, two totals", () => {
    expect(repeatedHeadings(["Visits", "Tata Motors", "Tata Motors", "Total", "Total"], ["Visits"])).toEqual([]);
  });
});

describe("layout lint reads the marks that the kit draws (task 5761)", () => {
  const kit = (f: string) => readFileSync(path.join(__dirname, "kit", f), "utf8");
  const lint = readFileSync(path.join(__dirname, "layoutLint.ts"), "utf8");
  it("a kit title carries data-cc-title, and a kit search box data-cc-search", () => {
    expect(kit("app.tsx").match(/data-cc-title=""/g)).toHaveLength(2);
    // STU-KIT-ONE: PageHeader marks the heading itself. A mark on a child of it counts the title twice.
    expect(kit("app.tsx")).toContain('titleMarks={{ "data-cc-title": "" }} title={title}');
    expect(kit("record.tsx")).toContain('data-cc-search=""');
    expect(kit("dataTable.tsx")).toContain('data-cc-search=""');
    expect(lint).toContain("[data-cc-title]");
    expect(lint).toContain("[data-cc-search]");
  });
  it("the words of a plain field do not make it a search box", () => {
    expect(lint).not.toMatch(/getAttribute\("placeholder"\)[^\n]*search/i);
    expect(lint).not.toContain("SEARCH_WORDS");
  });
});

describe("layout lint (e): two search boxes in one view (task 5761)", () => {
  it("names the second box", () => {
    expect(twoSearchBoxes(["Search tickets", "Filter rows"])).toContain("2 search boxes");
  });
  it("passes none and one", () => {
    expect(twoSearchBoxes([])).toBeNull();
    expect(twoSearchBoxes(["Search tickets"])).toBeNull();
  });
});
