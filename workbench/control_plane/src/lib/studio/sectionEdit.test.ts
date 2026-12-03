/**
 * STU-AF7e fence (task 4861): the sections editor model. Each act writes only `sections` that A2
 * (`SectionDef` and `_check_pages` in `studio_manifest.py`) takes, and keeps every other key.
 *
 * Mutation 1: drop the blank test in `sectionTitleWhy`. "refuses a blank, a control character and a long title" turns red.
 * Mutation 2: drop the page total in `addSectionCell`. "holds the caps of a section and of a page" turns red.
 * Mutation 3: let `removeSectionRaw` remove the last section. "keeps the last section" turns red.
 * Mutation 4: drop the sections guard in `setPageCols`. "refuses columns, a preset and tabs on a page of sections" turns red.
 * Mutation 5: drop the target cap in `moveSectionCell`. "moves a cell to another section" turns red.
 */
import { describe, expect, it } from "vitest";

import { checkDraft } from "./draftProblems";
import { setPageCols } from "./frameEdit";
import { setPageLayout } from "./layoutEdit";
import { PAGE_CAPS, readPage } from "./pageModel";
import { SECTIONS_COLS_NOTE, SECTIONS_LAYOUT_WHY, SECTIONS_TABS_WHY, sectionsPageWhy } from "./pagesTabModel";
import {
  LAST_SECTION_WHY, SECTION_CELLS_FULL, SECTION_LAST_CELL_WHY, SECTION_TITLE_BLANK, SECTION_TITLE_CONTROL,
  SECTION_TITLE_LONG, SECTIONS_FULL, addPageSection, addSectionCell, movePageSection, moveSectionCell, newSectionTitleWhy,
  removePageSection, removePageSectionWhy, removeSectionCell, removeSectionCellWhy, renamePageSection, sectionTitleWhy,
  sectionsView,
} from "./sectionEdit";
import { COUNT_WHY, addTab } from "./tabEdit";

type M = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
const VIEWS = [
  { id: "orders", block: "table", object: "order" },
  { id: "form", block: "form", object: "order" },
  { id: "board", block: "board", object: "order" },
];
const base = (sections: unknown[] = [
  { id: "open", title: "Open", cells: [{ view: "orders" }, { view: "form" }] },
  { id: "done", title: "Done", cells: [{ view: "form" }] },
], nav?: unknown[]): M => ({
  studio: 1, id: "shop", name: "Shop", purpose: "p",
  objects: [{ name: "order", label: "Orders", fields: [] }],
  actions: [{ id: "order_list", uses: "object:order.list" }],
  views: VIEWS,
  pages: [
    { id: "home", title: "Home", header: { text: "Hi." }, cols: 2, sections, side: { view: "form" } },
    { id: "plain", cells: [{ view: "orders" }] },
  ],
  ...(nav ? { nav } : {}),
});
const pageOf = (m: unknown, id = "home"): M => (m as M).pages.find((p: M) => p.id === id);
const ids = new Set(VIEWS.map((v) => v.id));
/** The manifest with the sections of `home` taken out, so the rest can be compared byte for byte. */
const rest = (m: unknown): string => {
  const { sections: _s, ...home } = pageOf(m); void _s;
  return JSON.stringify({ ...(m as M), pages: (m as M).pages.map((p: M) => (p.id === "home" ? home : p)) });
};
/** The result passes the TS reader of A2 whole, and the draft checks give no error on a page. */
function passes(m: unknown) {
  const page = readPage(pageOf(m), ids);
  expect(page?.sections.map((s) => s.id)).toEqual(pageOf(m).sections.map((s: M) => s.id));
  expect(page?.sections.flatMap((s) => s.cells).length).toBe(pageOf(m).sections.flatMap((s: M) => s.cells).length);
  expect(checkDraft(m).filter((p) => p.severity === "error" && p.path.startsWith("$.pages"))).toEqual([]);
}
const many = (n: number, view = "form") => Array.from({ length: n }, () => ({ view }));

describe("the sections editor model", () => {
  it("renames a section, keeps its id and every other key in its order", () => {
    const m = base();
    const next = renamePageSection(m, "home", "open", "Open orders");
    expect(pageOf(next).sections[0]).toEqual({ id: "open", title: "Open orders", cells: m.pages[0].sections[0].cells });
    expect(rest(next)).toBe(rest(m));
    expect(Object.keys(pageOf(next))).toEqual(Object.keys(pageOf(m)));
    expect(m.pages[0].sections[0].title).toBe("Open");
    expect(renamePageSection(next, "home", "open", "Open orders")).toBe(next);
    passes(next);
  });

  it("refuses a blank, a control character and a long title, and says that the old title stays", () => {
    const m = base();
    for (const [t, say] of [["", SECTION_TITLE_BLANK], ["  ", SECTION_TITLE_BLANK], ["a\u0000b", SECTION_TITLE_CONTROL],
      ["a\u007fb", SECTION_TITLE_CONTROL], ["x".repeat(61), SECTION_TITLE_LONG]] as const) {
      expect(sectionTitleWhy(t), JSON.stringify(t)).toBe(say);
      expect(renamePageSection(m, "home", "open", t)).toBe(m);
    }
    for (const say of [SECTION_TITLE_BLANK, SECTION_TITLE_CONTROL, SECTION_TITLE_LONG]) expect(say).toContain("the old title stays");
    // The cap counts code points, as A2 does: 60 emoji are 120 UTF-16 units and pass.
    expect(sectionTitleWhy("😀".repeat(PAGE_CAPS.sectionTitle))).toBeNull();
    expect(sectionTitleWhy("😀".repeat(PAGE_CAPS.sectionTitle + 1))).toBe(SECTION_TITLE_LONG);
    expect(newSectionTitleWhy("")).toBeNull();
    expect(newSectionTitleWhy("a\u0001")).toBe(SECTION_TITLE_CONTROL);
    expect(addPageSection(m, "home", "a\u0001", "form")).toBe(m);
  });

  it("adds a section with a dashed id that is unique in the page, and one first cell", () => {
    const m = base();
    const a = addPageSection(m, "home", "Open", "board");
    expect(pageOf(a).sections[2]).toEqual({ id: "open-2", title: "Open", cells: [{ view: "board" }] });
    const b = addPageSection(a, "home", "", "form");
    expect(pageOf(b).sections[3]).toMatchObject({ id: "section-4", title: "Section 4" });
    const c = addPageSection(b, "home", "!!! 42", "form");
    expect(pageOf(c).sections[4].id).toMatch(/^[a-z][a-z0-9_-]{0,47}$/);
    expect(rest(c)).toBe(rest(m));
    passes(c);
    expect(addPageSection(m, "home", "X", "nope")).toBe(m);
    expect(addPageSection(m, "plain", "X", "form")).toBe(m);
  });

  it("holds the caps of a section and of a page", () => {
    const six = base([{ id: "a", title: "A", cells: many(5) }, { id: "b", title: "B", cells: many(1) }]);
    const full = addSectionCell(six, "home", "a", "board");
    expect(pageOf(full).sections[0].cells).toHaveLength(PAGE_CAPS.cellsPerSection);
    passes(full);
    expect(addSectionCell(full, "home", "a", "form")).toBe(full);
    expect(sectionsView(full, "home", [])?.sections[0].full).toBe(true);
    // Twelve cells in all sections: no cell and no section more, even where a section has room.
    const twelve = base([
      { id: "a", title: "A", cells: many(6) }, { id: "b", title: "B", cells: many(5) }, { id: "c", title: "C", cells: many(1) },
    ]);
    expect(addSectionCell(twelve, "home", "b", "form")).toBe(twelve);
    expect(addPageSection(twelve, "home", "D", "form")).toBe(twelve);
    expect(sectionsView(twelve, "home", [])).toMatchObject({ addWhy: SECTION_CELLS_FULL, cellsFullWhy: SECTION_CELLS_FULL });
    const sixSections = base(["a", "b", "c", "d", "e", "f"].map((id) => ({ id, title: id, cells: many(1) })));
    expect(addPageSection(sixSections, "home", "G", "form")).toBe(sixSections);
    expect(sectionsView(sixSections, "home", [])?.addWhy).toBe(SECTIONS_FULL);
  });

  it("orders the sections, and the ends clamp", () => {
    const m = base();
    const down = movePageSection(m, "home", "open", 1);
    expect(pageOf(down).sections.map((s: M) => s.id)).toEqual(["done", "open"]);
    expect(rest(down)).toBe(rest(m));
    expect(movePageSection(m, "home", "open", -1)).toBe(m);
    expect(movePageSection(m, "home", "done", 1)).toBe(m);
    expect(movePageSection(m, "home", "nope", 1)).toBe(m);
  });

  it("keeps the last section, and a counted rail row keeps its table", () => {
    const one = base([{ id: "a", title: "A", cells: many(1) }]);
    expect(removePageSection(one, "home", "a")).toBe(one);
    expect(removePageSectionWhy(one, "home", "a")).toBe(LAST_SECTION_WHY);
    const m = base();
    const next = removePageSection(m, "home", "done");
    expect(pageOf(next).sections.map((s: M) => s.id)).toEqual(["open"]);
    expect(removePageSectionWhy(m, "home", "done")).toBeNull();
    passes(next);
    const counted = base(undefined, [{ title: "W", rows: [{ page: "home", count: true }] }]);
    expect(removePageSection(counted, "home", "open")).toBe(counted);
    expect(removePageSectionWhy(counted, "home", "open")).toBe(COUNT_WHY);
    expect(removeSectionCell(counted, "home", "open", 0)).toBe(counted);
    expect(removeSectionCellWhy(counted, "home", "open", 0)).toBe(COUNT_WHY);
    expect(removeSectionCellWhy(counted, "home", "open", 1)).toBeNull();
  });

  it("removes a cell, and a section keeps one", () => {
    const m = base();
    const next = removeSectionCell(m, "home", "open", 1);
    expect(pageOf(next).sections[0].cells).toEqual([{ view: "orders" }]);
    passes(next);
    expect(removeSectionCell(m, "home", "done", 0)).toBe(m);
    expect(removeSectionCellWhy(m, "home", "done", 0)).toBe(SECTION_LAST_CELL_WHY);
    expect(removeSectionCell(m, "home", "open", 5)).toBe(m);
  });

  it("moves a cell to another section of the same page", () => {
    const m = base();
    const next = moveSectionCell(m, "home", "open", 0, "done");
    expect(pageOf(next).sections.map((s: M) => s.cells.map((c: M) => c.view))).toEqual([["form"], ["form", "orders"]]);
    expect(rest(next)).toBe(rest(m));
    passes(next);
    expect(moveSectionCell(m, "home", "done", 0, "open")).toBe(m); // the last cell of its section
    expect(moveSectionCell(m, "home", "open", 0, "open")).toBe(m);
    expect(moveSectionCell(m, "home", "open", 0, "nope")).toBe(m);
    const fullTarget = base([{ id: "a", title: "A", cells: many(2) }, { id: "b", title: "B", cells: many(6) }]);
    expect(moveSectionCell(fullTarget, "home", "a", 0, "b")).toBe(fullTarget);
    expect(sectionsView(fullTarget, "home", [])?.sections[0].targets).toEqual([{ id: "b", title: "B", full: true }]);
  });

  it("refuses columns, a preset and tabs on a page of sections, with one sentence each", () => {
    const m = base();
    expect(setPageCols(m, "home", 3)).toBe(m);
    expect(setPageLayout(m, "home", "board")).toBe(m);
    expect(addTab(m, "home", "Tab")).toBe(m);
    expect(sectionsPageWhy(m, "home", "cols")).toBe(SECTIONS_COLS_NOTE);
    expect(sectionsPageWhy(m, "home", "layout")).toBe(SECTIONS_LAYOUT_WHY);
    expect(sectionsPageWhy(m, "home", "tabs")).toBe(SECTIONS_TABS_WHY);
    for (const say of [SECTIONS_COLS_NOTE, SECTIONS_LAYOUT_WHY, SECTIONS_TABS_WHY]) expect(say.split(". ")).toHaveLength(1);
    expect(sectionsPageWhy(m, "plain", "cols")).toBeNull();
    expect(setPageCols(m, "plain", 3)).not.toBe(m);
  });

  it("edits no page that is not a page of sections alone", () => {
    const broken = base();
    broken.pages[0] = { ...broken.pages[0], cells: [{ view: "form" }] };
    for (const m of [broken, base()]) {
      const page = m === broken ? "home" : "plain";
      expect(renamePageSection(m, page, "open", "X")).toBe(m);
      expect(addSectionCell(m, page, "open", "form")).toBe(m);
      expect(moveSectionCell(m, page, "open", 0, "done")).toBe(m);
      expect(sectionsView(m, page, [])).toBeNull();
    }
    expect(renamePageSection(null, "home", "open", "X")).toBeNull();
  });
});
