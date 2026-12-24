/**
 * Task 4365 item 4 fence: the header editor of the Pages tab. Each act writes only a header that A2
 * (`HeaderDef` and `HeaderCount` in `studio_manifest.py`) takes, and keeps every other key.
 *
 * Mutation 1: drop the blank test in `headerTextWhy`. "refuses a blank text" turns red.
 * Mutation 2: drop the code point cap in `headerTextWhy`. "holds the caps in code points" turns red.
 * Mutation 3: let `setHeaderCount` take an undeclared object. "counts only a declared object" turns red.
 * Mutation 4: make `countShows` always true. "says when the count needs a list action" turns red.
 */
import { describe, expect, it } from "vitest";

import { checkDraft } from "./draftProblems";
import { readPage } from "./pageModel";
import {
  COUNT_LABEL_LONG, HEADER_BLANK, HEADER_CONTROL, HEADER_LONG, countLabelWhy, countListNote, headerTextWhy, headerView,
  removeHeader, removeHeaderCount, setCountLabel, setHeaderCount, setHeaderText,
} from "./pagesTabModel";

type M = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
const base = (page: M = {}, actions: unknown[] = [{ id: "order_list", uses: "object:order.list" }]): M => ({
  studio: 1, id: "shop", name: "Shop", purpose: "p",
  objects: [{ name: "order", label: "Orders", fields: [] }, { name: "item", fields: [] }],
  actions,
  views: [{ id: "orders", block: "table", object: "order" }],
  pages: [{ id: "home", title: "Home", cols: 2, cells: [{ view: "orders" }], ...page }, { id: "other", cells: [{ view: "orders" }] }],
  nav: [{ title: "W", rows: [{ page: "home" }] }],
});
const pageOf = (m: unknown, id = "home"): M => (m as M).pages.find((p: M) => p.id === id);
/** The manifest with the header of `home` taken out, so the rest can be compared byte for byte. */
const rest = (m: unknown): string => {
  const { header: _h, ...home } = pageOf(m); void _h;
  return JSON.stringify({ ...(m as M), pages: (m as M).pages.map((p: M) => (p.id === "home" ? home : p)) });
};
/** The TS reads of A2: `readPage` keeps the header only when A2 takes it. */
const passes = (m: unknown) => readPage(pageOf(m))?.header;

describe("header editor model", () => {
  it("adds a header, and keeps every other key byte for byte", () => {
    const m = base();
    const next = setHeaderText(m, "home", "Open orders this week.");
    expect(pageOf(next).header).toEqual({ text: "Open orders this week." });
    expect(rest(next)).toBe(rest(m));
    expect(m.pages[0].header).toBeUndefined();
    expect(passes(next)).toEqual({ text: "Open orders this week.", count: null });
  });

  it("edits the text in place and keeps the count", () => {
    const m = base({ header: { text: "Old.", count: { object: "order", label: "orders" } }, side: null });
    const next = setHeaderText(m, "home", "New.");
    expect(pageOf(next).header).toEqual({ text: "New.", count: { object: "order", label: "orders" } });
    expect(Object.keys(pageOf(next))).toEqual(Object.keys(pageOf(m)));
    expect(rest(next)).toBe(rest(m));
    expect(setHeaderText(next, "home", "New.")).toBe(next);
  });

  it("refuses a blank text with one sentence, and sends nothing", () => {
    const m = base({ header: { text: "Old." } });
    expect(headerTextWhy("")).toBe(HEADER_BLANK);
    expect(headerTextWhy("   ")).toBe(HEADER_BLANK);
    expect(setHeaderText(m, "home", "")).toBe(m);
    expect(setHeaderText(base(), "home", "  ")).toEqual(base());
  });

  it("refuses a control character, as A2 does", () => {
    for (const bad of ["a\u0000b", "a\tb", "a\u001bb", "a\u007fb", "a\u009fb"]) {
      expect(headerTextWhy(bad)).toBe(HEADER_CONTROL);
      expect(countLabelWhy(bad)).toBe(HEADER_CONTROL);
    }
    expect(headerTextWhy("a b")).toBeNull();
    const m = base();
    expect(setHeaderText(m, "home", "a\u0001b")).toBe(m);
  });

  it("holds the caps in code points", () => {
    expect(headerTextWhy("x".repeat(160))).toBeNull();
    expect(headerTextWhy("x".repeat(161))).toBe(HEADER_LONG);
    // 160 emoji are 320 UTF-16 units and 160 code points: A2 takes them.
    expect(headerTextWhy("\u{1F600}".repeat(160))).toBeNull();
    expect(countLabelWhy("y".repeat(40))).toBeNull();
    expect(countLabelWhy("y".repeat(41))).toBe(COUNT_LABEL_LONG);
    const m = base();
    expect(setHeaderText(m, "home", "x".repeat(161))).toBe(m);
    expect(passes(setHeaderText(m, "home", "\u{1F600}".repeat(160)))).not.toBeNull();
  });

  it("counts only a declared object, and only on a page with a header", () => {
    const m = base({ header: { text: "Hi." } });
    expect(setHeaderCount(m, "home", "nope")).toBe(m);
    expect(setHeaderCount(base(), "home", "order")).toEqual(base());
    const next = setHeaderCount(m, "home", "order");
    expect(pageOf(next).header).toEqual({ text: "Hi.", count: { object: "order" } });
    expect(passes(next)).toEqual({ text: "Hi.", count: { object: "order", label: null } });
    expect(rest(next)).toBe(rest(m));
  });

  it("sets and clears the count label, and keeps it on a change of object", () => {
    const m = setHeaderCount(base({ header: { text: "Hi." } }), "home", "order");
    const labelled = setCountLabel(m, "home", "open orders");
    expect(pageOf(labelled).header.count).toEqual({ object: "order", label: "open orders" });
    expect(pageOf(setHeaderCount(labelled, "home", "item")).header.count).toEqual({ object: "item", label: "open orders" });
    expect(setCountLabel(labelled, "home", "z".repeat(41))).toBe(labelled);
    expect(pageOf(setCountLabel(labelled, "home", "")).header.count).toEqual({ object: "order" });
    expect(setCountLabel(m, "home", "")).toBe(m);
  });

  it("removes only the count, then the header, and keeps the rest", () => {
    const m = base({ header: { text: "Hi.", count: { object: "order" } } });
    const noCount = removeHeaderCount(m, "home");
    expect(pageOf(noCount).header).toEqual({ text: "Hi." });
    expect(removeHeaderCount(noCount, "home")).toBe(noCount);
    const none = removeHeader(m, "home");
    expect("header" in pageOf(none)).toBe(false);
    expect(rest(none)).toBe(rest(m));
    expect(removeHeader(none, "home")).toBe(none);
  });

  it("takes a header on a page with a preset or with sections", () => {
    const preset = base({ cells: undefined, layout: "table_workspace", regions: { main: ["orders"] } });
    expect(pageOf(setHeaderText(preset, "home", "Hi.")).header).toEqual({ text: "Hi." });
    const folded = base({ cells: undefined, sections: [{ id: "a", title: "A", cells: [{ view: "orders" }] }] });
    const next = setHeaderText(folded, "home", "Hi.");
    expect(pageOf(next).sections).toBe(folded.pages[0].sections);
    expect(passes(next)).toEqual({ text: "Hi.", count: null });
  });

  it("says when the count needs a list action, by the rule of the Problems warning", () => {
    const header = { header: { text: "Hi.", count: { object: "order" } } };
    expect(headerView(base(header), "home").countShows).toBe(true);
    const noList = base(header, [{ id: "g", uses: "object:order.get" }]);
    expect(headerView(noList, "home").countShows).toBe(false);
    const setOnly = base(header, [{ id: "l", uses: "object:order.list", set: {} }]);
    expect(headerView(setOnly, "home").countShows).toBe(false);
    // The editor and the Problems panel agree.
    expect(checkDraft(noList).some((p) => p.path === "$.pages[0].header.count.object")).toBe(true);
    expect(checkDraft(base(header)).some((p) => p.path === "$.pages[0].header.count.object")).toBe(false);
    expect(countListNote("order")).toContain("object:order.list");
  });

  it("reads a page with no header, and junk, with no throw", () => {
    expect(headerView(base(), "home")).toMatchObject({ has: false, text: "", count: null, countShows: true });
    expect(headerView(base(), "home").objects).toEqual([{ value: "order", label: "Orders" }, { value: "item", label: "item" }]);
    expect(() => headerView(null, "home")).not.toThrow();
    expect(setHeaderText(null, "home", "Hi.")).toBeNull();
    expect(setHeaderText(base(), "missing", "Hi.")).toEqual(base());
  });
});
