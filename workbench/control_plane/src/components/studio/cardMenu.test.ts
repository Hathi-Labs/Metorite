// Task 5280: the "…" control of a library card is always visible, and no card hides a delete behind hover.
// Mutation: put `hidden group-hover:flex` back on the workflow card, and the second test fails.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import CardMenu from "./CardMenu";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

describe("the card menu", () => {
  it("draws one named control that says it opens a menu", () => {
    const html = renderToStaticMarkup(createElement(CardMenu, { name: "Lead intake", items: [] }));
    expect(html).toContain('aria-label="More for Lead intake"');
    expect(html).toContain('aria-haspopup="menu"');
    expect(html).toContain('aria-expanded="false"');
    expect(html).not.toMatch(/class="[^"]*\b(hidden|opacity-0|reveal-on-hover)\b/);
  });
  it("is on each library kind, and no hover rule hides the delete", () => {
    for (const file of ["AppsGallery", "WorkflowsGallery", "SkillsGallery"]) {
      expect(read(`../../app/studio/components/${file}.tsx`), file).toContain("<CardMenu");
    }
    expect(read("../../app/studio/components/WorkflowsGallery.tsx")).not.toContain("group-hover:flex");
  });
  it("is on the header of the IDE and of the workflow editor", () => {
    expect(read("../../app/studio/build/page.tsx")).toContain('label: "Delete app"');
    expect(read("../../app/studio/workflows/[id]/page.tsx")).toContain('label: "Delete workflow"');
  });
  it("closes on Escape without letting the Escape reach a dialog behind it, and has a words button", () => {
    const src = read("./CardMenu.tsx");
    expect(src).toMatch(/e\.key === "Escape"\) \{ e\.stopPropagation\(\); close\(\)/);
    const html = renderToStaticMarkup(createElement(CardMenu, { name: "Add a calendar", label: "Add a calendar", items: [] }));
    expect(html).toContain("Add a calendar");
    expect(html).toContain('data-variant="secondary"');
  });
});
