// @vitest-environment node
import { describe, expect, it } from "vitest";

import { clippedControlText, iconCoversText, repeatedHeadings, sidebarStacked, twoSearchBoxes } from "./layoutLint";
import { kitClassNames } from "./frameBuild";
import { screenCandidates, tailwindCandidates } from "./screenCompile";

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
  it("names a heading that shows 3 times, ignoring case and spaces", () => {
    const got = repeatedHeadings(["Priority queue", "priority  queue", "Board", " Priority queue "]);
    expect(got).toHaveLength(1);
    expect(got[0]).toContain('"Priority queue" shows 3 times');
    expect(got[0]).toContain("AppShell title is the app name");
  });
  it("passes distinct headings and empty ones", () => {
    expect(repeatedHeadings(["Open roles", "Open roles overview", "", "  "])).toEqual([]);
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

describe("the screen CSS never redefines a kit class", () => {
  const kitCss = String.raw`@layer utilities {
  .px-2\.5 { padding-inline: 10px; }
  .pl-8 { padding-left: 32px; }
  .flex-col { flex-direction: column; }
  .hover\:bg-muted:hover { background: x; }
  .\@\[40rem\]\:flex-row { @container (min-width: 40rem) { flex-direction: row; } }
}
@layer base { .not-a-utility { color: red; } }`;

  it("kitClassNames undoes the escapes and keeps the utilities layer only", () => {
    expect(kitClassNames(kitCss)).toEqual(["@[40rem]:flex-row", "flex-col", "hover:bg-muted", "pl-8", "px-2.5"]);
  });

  it("a screen with px-2.5 and flex-col keeps both out of its CSS, and keeps its own classes", () => {
    const kit = new Set(kitClassNames(kitCss));
    const files = { "index.tsx": 'export default () => <div className="px-2.5 flex-col hover:bg-muted mt-3 w-[13px]" />' };
    expect(tailwindCandidates(files)).toEqual(expect.arrayContaining(["px-2.5", "flex-col"]));
    const kept = screenCandidates(files, kit);
    expect(kept).not.toContain("px-2.5");
    expect(kept).not.toContain("flex-col");
    expect(kept).not.toContain("hover:bg-muted");
    expect(kept).toEqual(expect.arrayContaining(["mt-3", "w-[13px]"]));
  });

  it("with no list, the candidates stay as they were", () => {
    const files = { "index.tsx": 'const a = "px-2.5 flex-col";' };
    expect(screenCandidates(files)).toEqual(tailwindCandidates(files));
  });
});

describe("the real kit: AppShell and Input classes stay out of the screen CSS", () => {
  it("a screen that uses flex-col, px-2.5 and the AppShell row class draws none of them", async () => {
    const { buildFrameCss, kitClosure } = await import("./frameBuild");
    const kit = new Set(kitClassNames(await buildFrameCss(await kitClosure())));
    for (const c of ["flex-col", "px-2.5", "pl-8", "@[40rem]:flex-row", "@[40rem]:w-56", "min-h-screen"]) expect(kit.has(c), c).toBe(true);
    const files = { "index.tsx": 'export default () => <div className="flex min-h-screen flex-col px-2.5 @[40rem]:flex-row mt-[7px]" />' };
    const kept = screenCandidates(files, kit);
    expect(kept).toContain("mt-[7px]");
    for (const c of ["flex-col", "px-2.5", "@[40rem]:flex-row", "min-h-screen"]) expect(kept, c).not.toContain(c);
  }, 120_000);
});
