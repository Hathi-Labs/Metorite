/**
 * AROH-8 stage 8c (task 4947): the warm-earth Projects board and list. A
 * source fence, because jsdom has no cascade and the page needs a full app.
 *
 * 1. Each refresh mark in the page, in TaskBoard and in TaskList sits in a
 *    `DESIGN_REFRESH ? { … } : {}` spread. With the flag off, no element
 *    carries one, so the markup stays as it was.
 * 2. Each Projects rule in globals.css starts with `html[data-refresh]` and
 *    the Projects page mark. The lane (`BoardColumn`), the chip (`StageChip`)
 *    and the card shell (`TaskCardShell`) are shared with the CRM, Tasks and
 *    Studio. Those apps keep their look, also with the flag on.
 * 3. The rules spell no colour and set no accent token. They read the
 *    `--rf-*` palette and the accent only.
 *
 * Mutation: drop a `DESIGN_REFRESH ?` gate, or the page mark from a selector -> red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { DESIGN_REFRESH } from "@/lib/designRefresh";

const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8");

/** The marks of the Projects slice, and the file that sets each one. */
const MARKS: Record<string, string[]> = {
  "./page.tsx": ["data-design-refresh"],
  "./components/TaskBoard.tsx": ["data-rf-lane", "data-rf-heads"],
  "./components/TaskList.tsx": ["data-rf-row"],
};

const HEAD = "/* ── DESIGN REFRESH, stage 8c: the Projects page";

/** The Projects block of globals.css: from its head to the next refresh head, or the end. */
function projectsBlock(): string {
  const css = read("../globals.css");
  const a = css.indexOf(HEAD);
  if (a === -1) throw new Error("no stage 8c Projects block in globals.css");
  const b = css.indexOf("/* ── DESIGN REFRESH", a + HEAD.length);
  return css.slice(a, b === -1 ? undefined : b);
}

/** Every selector of every rule in `css`, comments and at-rule heads taken out. */
function selectors(css: string): string[] {
  const out: string[] = [];
  const bare = css.replace(/\/\*[\s\S]*?\*\//g, "");
  for (const m of bare.matchAll(/([^{}]+)\{/g)) {
    const head = m[1].trim();
    if (!head || head.startsWith("@")) continue;
    for (const s of head.split(",")) out.push(s.trim());
  }
  return out;
}

describe("the Projects page refresh (AROH-8 stage 8c)", () => {
  it("is off in tests, so the classic markup is what renders", () => {
    expect(DESIGN_REFRESH).toBe(false);
  });

  it("sets each mark only through a DESIGN_REFRESH spread", () => {
    for (const [file, marks] of Object.entries(MARKS)) {
      const src = read(file);
      for (const mark of marks) {
        // A spread key (`"mark": `) and a JSX attribute (`mark=`) both count.
        const all = src.match(new RegExp(`(?<![\\w-])"?${mark}"?(?:=|: )`, "g"))?.length ?? 0;
        const gated = src.match(new RegExp(`DESIGN_REFRESH \\? \\{ "${mark}": `, "g"))?.length ?? 0;
        expect(all, `${file} ${mark}`).toBeGreaterThan(0);
        expect(gated, `${file} ${mark}`).toBe(all);
      }
    }
  });

  it("sets each mark at every site: 3 lanes, 1 head row, 2 rows, 2 roots", () => {
    // A dropped site (the phone lane, the swimlane cells, the phone row) goes red here.
    const count = (file: string, mark: string) =>
      read(file).match(new RegExp(`DESIGN_REFRESH \\? \\{ "${mark}": `, "g"))?.length ?? 0;
    expect(count("./components/TaskBoard.tsx", "data-rf-lane")).toBe(3);
    expect(count("./components/TaskBoard.tsx", "data-rf-heads")).toBe(1);
    expect(count("./components/TaskList.tsx", "data-rf-row")).toBe(2);
    expect(count("./page.tsx", "data-design-refresh")).toBe(2);
  });

  it("puts the page mark on both page roots, as the value projects", () => {
    const roots = read("./page.tsx").match(
      /<div className="flex h-full w-full flex-col overflow-hidden bg-background" \{\.\.\.\(DESIGN_REFRESH \? \{ "data-design-refresh": "projects" \} : \{\}\)\}>/g,
    );
    expect(roots?.length).toBe(2);
  });

  it("hangs every rule on the flag and on the Projects page mark", () => {
    const sel = selectors(projectsBlock());
    expect(sel.length).toBeGreaterThan(10);
    for (const s of sel) {
      expect(s, s).toMatch(/^html\[data-refresh\]/);
      expect(s, s).toMatch(/\[data-design-refresh="projects"\]/);
    }
  });

  it("spells no colour and sets no accent token", () => {
    const body = projectsBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    expect(body).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(body).not.toMatch(/\b(rgba?|hsla?|oklch|oklab)\(/i);
    for (const t of ["--primary", "--ring", "--primary-foreground", "--sidebar-primary"]) {
      expect(body).not.toMatch(new RegExp(`${t}\\s*:`));
    }
  });
});
