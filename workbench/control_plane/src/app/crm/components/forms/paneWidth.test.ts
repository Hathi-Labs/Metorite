import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

// The forms editor sits in a pane that the docked chat can shrink to about 500 px on a
// 1440 px window. A window breakpoint (sm: md: lg:) reads the window, so it lies there.
// The editor answers to its pane width with container queries (@md: @4xl:).
const DIR = __dirname;
const WINDOW_BREAKPOINT = /(?<![\w@-])(?:sm|md|lg|xl|2xl):/;

function sources(): [string, string][] {
  return readdirSync(DIR)
    .filter((f) => f.endsWith(".tsx") && !f.includes(".test."))
    .map((f) => [f, readFileSync(join(DIR, f), "utf-8")]);
}

describe("forms editor answers to its pane, not the window", () => {
  it("uses no window breakpoint in any forms component", () => {
    const bad = sources()
      .flatMap(([f, s]) => s.split("\n").map((l, i) => [f, i + 1, l] as const))
      .filter(([, , l]) => WINDOW_BREAKPOINT.test(l.replace(/\/\/.*$/, "")))
      .map(([f, n]) => `${f}:${n}`);
    expect(bad).toEqual([]);
  });

  it("lets the preview shrink to its pane: a one-column track and min-w-0 down the chain", () => {
    // A grid item and a frame of 720 px grow to their content unless each may shrink (task 5016).
    const editor = readFileSync(join(DIR, "FormEditor.tsx"), "utf-8");
    expect(editor).toContain("grid-cols-[minmax(0,1fr)]");
    expect(editor).toMatch(/min-w-0 \$\{mobilePreview \? "" : design \? "hidden @3xl:block" : "hidden @4xl:block"\}/);
    expect(editor).toContain("data-forms-pane");
    const preview = readFileSync(join(DIR, "FormPreview.tsx"), "utf-8");
    expect(preview).toMatch(/<section ref=\{section\} aria-label="Form preview" className="min-w-0 /);
    expect(preview).toMatch(/ref=\{box\} className=\{`w-full min-w-0 overflow-hidden/);
  });

  it("keeps the two-column rule on a container query with a 22rem settings column", () => {
    const s = readFileSync(join(DIR, "FormEditor.tsx"), "utf-8");
    expect(s).toContain("@4xl:grid-cols-[minmax(22rem,1fr)_minmax(0,28rem)]");
    expect(s).toContain("@4xl:hidden");
    // Click the page (WF-3b): the page stands beside its settings from 768 px of pane.
    expect(s).toContain("@3xl:grid-cols-[minmax(18rem,1fr)_minmax(0,24rem)]");
    expect(s).toMatch(/@container flex min-h-0 flex-1 flex-col/);
  });
});
