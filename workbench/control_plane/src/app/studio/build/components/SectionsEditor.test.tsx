/**
 * STU-AF7e fence (task 4861): the sections editor of the Pages tab renders its controls, each with a
 * label, locks them, and says why columns, a preset and tabs are refused on a page of sections. The
 * runner has no DOM, so the tab renders to a string.
 *
 * Mutation 1: draw the broken note in place of `<SectionsEditor` in `CellsEditor`. "draws each section with labelled controls" turns red.
 * Mutation 2: drop `disabled={locked` from a section control. "locks every section control" turns red.
 * Mutation 3: drop the `removeWhy` disable on Remove section. "turns off a refused remove and says why" turns red.
 *
 * STU-AF7f (task 4865):
 * Mutation 4: draw the per-cell note for every `c.removeWhy`. "says that a section needs one cell only on its disabled Remove" turns red.
 * Mutation 5: draw the two layout notes as two paragraphs. "says why a preset and tabs are refused in one line" turns red.
 * Mutation 6: drop `invalid=` from CommitInput's `Input`, or from a title field. "marks a refused title invalid" turns red.
 * Mutation 7: give the title `maxLength={PAGE_CAPS.sectionTitle}`. "takes 60 emoji in the field" turns red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { SECTIONS_COLS_NOTE, SECTIONS_LAYOUT_WHY, SECTIONS_TABS_WHY } from "@/lib/studio/pagesTabModel";
import { PAGE_CAPS } from "@/lib/studio/pageModel";
import {
  LAST_SECTION_WHY, SECTION_LAST_CELL_WHY, SECTION_TITLE_LONG, SECTIONS_FULL, renamePageSection, sectionTitleWhy,
} from "@/lib/studio/sectionEdit";

import CommitInput from "./CommitInput";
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
    expect(tagOf(html, LABELS[0])).toContain('maxLength="120"');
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
    expect(tagOf(html, "Remove cell 1 from Done")).toContain(`title="${SECTION_LAST_CELL_WHY}"`);
    const one = draw(base([{ id: "open", title: "Open", cells: [{ view: "orders" }] }]));
    expect(off(one, "Remove the Open section")).toBe(true);
    expect(one).toContain(LAST_SECTION_WHY);
    expect(one).not.toContain("Move cell 1 in Open to a section");
    const six = draw(base(["a", "b", "c", "d", "e", "f"].map((id) => ({ id, title: id.toUpperCase(), cells: [{ view: "form" }] }))));
    expect(off(six, "Add a section to the home page")).toBe(true);
    expect(six).toContain(SECTIONS_FULL);
  });

  it("says that a section needs one cell once for the page, and on each disabled Remove as a tip", () => {
    const names = ["a", "b", "c", "d", "e", "f"];
    const six = draw(base(names.map((id) => ({ id, title: id.toUpperCase(), cells: [{ view: "form" }] }))));
    for (const id of names) {
      const tag = tagOf(six, `Remove cell 1 from ${id.toUpperCase()}`);
      expect(tag).toMatch(/\sdisabled=""/);
      expect(tag).toContain(`title="${SECTION_LAST_CELL_WHY}"`);
    }
    // The sentence is the tip of the six disabled buttons, and one line under the list reaches the
    // member who has no hover and no focus on a disabled button.
    expect(six.split(SECTION_LAST_CELL_WHY)).toHaveLength(names.length + 2);
    expect(six.split(`title="${SECTION_LAST_CELL_WHY}"`).join("").split(SECTION_LAST_CELL_WHY)).toHaveLength(2);
    const two = draw(base([{ id: "a", title: "A", cells: [{ view: "form" }, { view: "form" }] }]));
    expect(two).not.toContain(SECTION_LAST_CELL_WHY); // no one-cell section, no line
  });

  it("says why a preset and tabs are refused in one line", () => {
    const html = draw(base());
    const lines = [...html.matchAll(/<p[^>]*>([^<]*)<\/p>/g)].map((x) => x[1]);
    expect(lines).toContain(`${SECTIONS_LAYOUT_WHY} ${SECTIONS_TABS_WHY}`);
    expect(lines).not.toContain(SECTIONS_LAYOUT_WHY);
    expect(lines).not.toContain(SECTIONS_TABS_WHY);
  });

  it("marks a refused title invalid and points it at the sentence", () => {
    const field = (invalid?: string) => renderToStaticMarkup(createElement(CommitInput, { label: "T", value: "", invalid, onCommit: () => undefined }));
    expect(field("why-1")).toMatch(/aria-invalid="true"/);
    expect(field("why-1")).toContain('aria-describedby="why-1"');
    expect(field("why-1")).toContain('data-refused="true"'); // the danger border keys on this, not on aria-invalid
    expect(field()).not.toContain("data-refused");
    expect(field()).not.toContain("aria-invalid");
    expect(field()).not.toContain("aria-describedby");
    const src = readFileSync(fileURLToPath(new URL("./SectionsEditor.tsx", import.meta.url)), "utf8");
    expect(src).toContain("invalid={invalidOf(s.id)}");
    expect(src).toContain('invalid={invalidOf("")}');
    expect(src).toContain("<p id={whyId} role=\"alert\"");
    // A section title is still never empty: the refusal is the sentence that the field points at.
    expect(draw(base())).not.toContain("aria-invalid");
  });

  it("takes 60 emoji in the field and in the model, and refuses 61 with the sentence", () => {
    const max = Number(/maxLength="(\d+)"/.exec(tagOf(draw(base()), LABELS[0]))?.[1]);
    const sixty = "😀".repeat(PAGE_CAPS.sectionTitle);
    const sixtyOne = "😀".repeat(PAGE_CAPS.sectionTitle + 1);
    expect(sixty.length).toBeLessThanOrEqual(max);
    expect(sectionTitleWhy(sixty)).toBeNull();
    expect((renamePageSection(base(), "home", "open", sixty) as M).pages[0].sections[0].title).toBe(sixty);
    expect(sectionTitleWhy(sixtyOne)).toBe(SECTION_TITLE_LONG);
    const m = base();
    expect(renamePageSection(m, "home", "open", sixtyOne)).toBe(m);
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
