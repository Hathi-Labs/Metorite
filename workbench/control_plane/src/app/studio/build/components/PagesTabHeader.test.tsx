/**
 * Task 4365 item 4 fence: the header editor of the Pages tab renders its controls, each with a label,
 * and locks them. The runner has no DOM, so the tab renders to a string.
 *
 * Mutation 1: drop `<HeaderEditor` from the page card. "draws the header controls with labels" turns red.
 * Mutation 2: drop `disabled={locked` from a header control. "locks every header control" turns red.
 * Mutation 3: drop the `countShows` note. "says when the count needs a list action" turns red.
 *
 * STU-AF7f (task 4865):
 * Mutation 4: give the header text `maxLength={PAGE_CAPS.headerText}`. "takes a full header of emoji in the field" turns red.
 * Mutation 5: drop `invalid=` from a header field. "marks a refused header field invalid" turns red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { PAGE_CAPS } from "@/lib/studio/pageModel";
import { COUNT_LABEL_LONG, HEADER_BLANK, HEADER_LONG, countLabelWhy, headerTextWhy } from "@/lib/studio/pagesTabModel";

import PagesTab from "./PagesTab";

type M = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
const base = (header?: unknown, actions: unknown[] = [{ id: "order_list", uses: "object:order.list" }]): M => ({
  studio: 1, id: "shop", name: "Shop", purpose: "p",
  objects: [{ name: "order", label: "Orders", fields: [] }],
  actions,
  views: [{ id: "orders", block: "table", object: "order" }],
  pages: [{ id: "home", cells: [{ view: "orders" }], ...(header ? { header } : {}) }],
});
const draw = (m: unknown, locked = false) =>
  renderToStaticMarkup(createElement(PagesTab, { manifest: m, onChange: () => undefined, locked }));
const tagOf = (html: string, label: string): string => {
  const hits = html.match(new RegExp(`<[^>]*aria-label="${label}"[^>]*>`, "g")) ?? [];
  expect(hits, label).toHaveLength(1);
  return hits[0] ?? "";
};
const LABELS = [
  "Header of the home page", "Remove header of the home page", "Count of the home page",
  "Label of the count of the home page", "Remove the count of the home page",
];

describe("PagesTab header editor", () => {
  it("draws only the text control on a page with no header", () => {
    const html = draw(base());
    expect(tagOf(html, LABELS[0])).toContain('placeholder="Add a header, such as Open orders this week"');
    for (const l of LABELS.slice(1)) expect(html).not.toContain(`aria-label="${l}"`);
  });

  it("draws the header controls with labels", () => {
    const html = draw(base({ text: "Open orders.", count: { object: "order", label: "open" } }));
    for (const l of LABELS) tagOf(html, l);
    expect(tagOf(html, LABELS[0])).toContain('value="Open orders."');
    expect(tagOf(html, LABELS[0])).toContain('maxLength="320"');
    expect(tagOf(html, LABELS[3])).toContain('maxLength="80"');
  });

  it("shows the words that its message names on the remove button", () => {
    const html = draw(base({ text: "Open orders." }));
    expect(html).toMatch(/aria-label="Remove header of the home page"[^>]*>(?:<svg.*?<\/svg>)?Remove header<\/button>/);
    expect(HEADER_BLANK).toContain("press Remove header");
    expect(HEADER_BLANK).toContain("the old text stays");
  });

  it("drops a refusal when the member types again, and places it by its field", () => {
    const src = readFileSync(fileURLToPath(new URL("./PagesTab.tsx", import.meta.url)), "utf8");
    expect(src.split("onEdit={clear}")).toHaveLength(3); // the header text and the count label
    expect(src.indexOf('{refusal("text")}')).toBeLessThan(src.indexOf("Count of the ${pageId} page"));
    const input = readFileSync(fileURLToPath(new URL("./CommitInput.tsx", import.meta.url)), "utf8");
    expect(input).toContain("typedText(prev, el.value, maxChars, composing)");
    expect(input).toContain("onCompositionEnd=");
    expect(input).toContain("onEdit?.();");
  });

  it("takes a full header of emoji in the field, and the model refuses one more", () => {
    const html = draw(base({ text: "Open orders.", count: { object: "order", label: "open" } }));
    const maxOf = (l: string) => Number(/maxLength="(\d+)"/.exec(tagOf(html, l))?.[1]);
    for (const [l, cap, why, say] of [
      [LABELS[0], PAGE_CAPS.headerText, headerTextWhy, HEADER_LONG],
      [LABELS[3], PAGE_CAPS.countLabel, countLabelWhy, COUNT_LABEL_LONG],
    ] as const) {
      expect("😀".repeat(cap).length, l).toBeLessThanOrEqual(maxOf(l));
      expect(why("😀".repeat(cap)), l).toBeNull();
      expect(why("😀".repeat(cap + 1)), l).toBe(say);
    }
  });

  it("marks a refused header field invalid, as the sections editor does", () => {
    const src = readFileSync(fileURLToPath(new URL("./PagesTab.tsx", import.meta.url)), "utf8");
    expect(src).toContain('invalid={invalidOf("text")}');
    expect(src).toContain('invalid={invalidOf("label")}');
    expect(src).toContain("<p id={whyId} role=\"alert\"");
    expect(draw(base({ text: "Open orders.", count: { object: "order", label: "open" } }))).not.toContain("aria-invalid");
  });

  it("locks every header control", () => {
    const html = draw(base({ text: "Open orders.", count: { object: "order" } }), true);
    for (const l of LABELS) expect(tagOf(html, l), l).toMatch(/\sdisabled=""/);
    const open = draw(base({ text: "Open orders.", count: { object: "order" } }));
    for (const l of LABELS) expect(tagOf(open, l), l).not.toMatch(/\sdisabled=""/);
  });

  it("says when the count needs a list action", () => {
    const note = "The count shows only when the app has an object:order.list action.";
    expect(draw(base({ text: "Hi.", count: { object: "order" } }, []))).toContain(note);
    expect(draw(base({ text: "Hi.", count: { object: "order" } }))).not.toContain(note);
  });
});
