/**
 * STU-AF7e fence (task 4861): the sections editor of the Pages tab renders its controls, each with a
 * label, locks them, and says why columns, a preset and tabs are refused on a page of sections. The
 * runner has no DOM, so the tab renders to a string.
 *
 * Mutation 1: draw the broken note in place of `<SectionsEditor` in `CellsEditor`. "draws each section with labelled controls" turns red.
 * Mutation 2: drop `disabled={locked` from a section control. "locks every section control" turns red.
 * Mutation 3: drop the `removeWhy` disable on Remove section. "turns off a refused remove and says why" turns red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { SECTIONS_COLS_NOTE, SECTIONS_LAYOUT_WHY, SECTIONS_TABS_WHY } from "@/lib/studio/pagesTabModel";
import { LAST_SECTION_WHY, SECTION_LAST_CELL_WHY, SECTIONS_FULL } from "@/lib/studio/sectionEdit";

import PagesTab from "./PagesTab";

type M = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
const base = (sections: unknown[] = [
  { id: "open", title: "Open", cells: [{ view: "orders" }, { view: "form" }] },
  { id: "done", title: "Done", cells: [{ view: "form" }] },
]): M => ({
  studio: 1, id: "shop", name: "Shop", purpose: "p",
  objects: [{ name: "order", label: "Orders", fields: [] }],
  views: [{ id: "orders", block: "table", object: "order", title: "Order list" }, { id: "form", block: "form", object: "order" }],
  pages: [{ id: "home", sections }],
});
const draw = (m: unknown, locked = false) =>
  renderToStaticMarkup(createElement(PagesTab, { manifest: m, onChange: () => undefined, locked, focusPage: "home" }));
const tagOf = (html: string, label: string): string => {
  const hits = html.match(new RegExp(`<[^>]*aria-label="${label}"[^>]*>`, "g")) ?? [];
  expect(hits, label).toHaveLength(1);
  return hits[0] ?? "";
};
const off = (html: string, label: string) => /\sdisabled=""/.test(tagOf(html, label));
const LABELS = [
  "Title of the open section", "Move the Open section up", "Move the Open section down", "Remove the Open section",
  "Move cell 1 in Open to a section", "Remove cell 1 from Open", "View of the new cell in Open", "Add a cell to Open",
  "Title of the done section", "Remove the Done section", "Remove cell 1 from Done",
  "Title of the new section of the home page", "View of the new section of the home page", "Add a section to the home page",
];

describe("PagesTab sections editor", () => {
  it("draws each section with labelled controls", () => {
    const html = draw(base());
    for (const l of LABELS) tagOf(html, l);
    expect(tagOf(html, LABELS[0])).toContain('value="Open"');
    expect(tagOf(html, LABELS[0])).toContain('maxLength="60"');
    expect(html).toContain("Order list");
  });

  it("says why columns, a preset and tabs are refused, with one sentence each", () => {
    const html = draw(base());
    for (const say of [SECTIONS_COLS_NOTE, SECTIONS_LAYOUT_WHY, SECTIONS_TABS_WHY]) expect(html.split(say)).toHaveLength(2);
    expect(off(html, "Columns of the home page")).toBe(true);
    expect(html).not.toContain("Layout preset of the home page");
    expect(html).not.toContain("Use tabs");
  });

  it("turns off a refused remove and says why", () => {
    const html = draw(base());
    expect(off(html, "Remove the Open section")).toBe(false);
    expect(off(html, "Remove cell 1 from Open")).toBe(false);
    expect(off(html, "Remove cell 1 from Done")).toBe(true);
    expect(off(html, "Move the Open section up")).toBe(true);
    expect(html).toContain(SECTION_LAST_CELL_WHY);
    const one = draw(base([{ id: "open", title: "Open", cells: [{ view: "orders" }] }]));
    expect(off(one, "Remove the Open section")).toBe(true);
    expect(one).toContain(LAST_SECTION_WHY);
    expect(one).not.toContain("Move cell 1 in Open to a section");
    const six = draw(base(["a", "b", "c", "d", "e", "f"].map((id) => ({ id, title: id.toUpperCase(), cells: [{ view: "form" }] }))));
    expect(off(six, "Add a section to the home page")).toBe(true);
    expect(six).toContain(SECTIONS_FULL);
  });

  it("locks every section control", () => {
    const locked = draw(base(), true);
    for (const l of LABELS) expect(off(locked, l), l).toBe(true);
  });

  it("places a refused title under its field, and drops it when the member types again", () => {
    const src = readFileSync(fileURLToPath(new URL("./SectionsEditor.tsx", import.meta.url)), "utf8");
    expect(src.split("onEdit={clear}")).toHaveLength(3); // the title of a section and of the new section
    expect(src.indexOf("{refusal(s.id)}")).toBeGreaterThan(src.indexOf("Title of the ${s.id} section"));
    expect(src.indexOf("{refusal(s.id)}")).toBeLessThan(src.indexOf("s.cells.map"));
    expect(src.indexOf('{refusal("")}')).toBeGreaterThan(src.indexOf("Add section</Button>"));
  });
});
