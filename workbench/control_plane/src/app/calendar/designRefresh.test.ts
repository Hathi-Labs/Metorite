/**
 * AROH-8 stage 8c (task 4947): the warm-earth Calendar page. A source fence,
 * because jsdom has no cascade and the page needs a full app.
 *
 * 1. Each refresh mark in the page, the view, the grid, the rail and the
 *    reminders panel sits in a `DESIGN_REFRESH ? { … } : {}` spread. With the
 *    flag off, no element carries one, so the markup stays as it was.
 * 2. Each Calendar rule in globals.css starts with `html[data-refresh]` and
 *    the Calendar page mark. The rail cards are the shared `TaskCardShell`,
 *    and the app bar is the shared `AppTopBar`. Projects, Tasks and the other
 *    apps keep their look, also with the flag on.
 * 3. The rules spell no colour and set no accent token. They read the
 *    `--rf-*` palette and the accent only.
 * 4. The block sits after the THEME-1f floor, and each size is 12 px or more
 *    at compact density (0.92). The date and the rail title sit on a
 *    `text-xs` element, so their rules double the mark to tie the floor.
 *    The later rule wins a tie.
 *
 * Mutation: drop a `DESIGN_REFRESH ?` gate, or the page mark from a selector -> red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { DESIGN_REFRESH } from "@/lib/designRefresh";

const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8");

/** The gated sites of each mark, per file. A dropped site goes red. */
const SITES: Record<string, Record<string, number>> = {
  "./page.tsx": { "data-design-refresh": 1 },
  "./CalendarView.tsx": { "data-rf-cal-date": 1, "data-rf-cal-modes": 1, "data-rf-cal-mode": 1, "data-rf-cal-warn": 2 },
  "./components/StartupRitual.tsx": { "data-rf-cal-warn": 1 },
  "./components/TimeGrid.tsx": {
    "data-rf-cal-day": 1,
    "data-rf-cal-hours": 1,
    "data-rf-cal-col": 1,
    "data-rf-cal-hour": 1,
    "data-rf-cal-event": 1,
  },
  "./components/UnscheduledRail.tsx": { "data-rf-cal-rail": 1, "data-rf-cal-title": 1 },
  "./components/RemindersPanel.tsx": { "data-rf-cal-rail": 1, "data-rf-cal-title": 1 },
};

const HEAD = "/* ── DESIGN REFRESH, stage 8c: the Calendar page";

/** The Calendar block of globals.css: from its head to the next refresh head, or the end. */
function calendarBlock(): string {
  const css = read("../globals.css");
  const a = css.indexOf(HEAD);
  if (a === -1) throw new Error("no stage 8c Calendar block in globals.css");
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

const gatedCount = (src: string, mark: string) =>
  src.match(new RegExp(`DESIGN_REFRESH \\? \\{ "${mark}": `, "g"))?.length ?? 0;

describe("the Calendar page refresh (AROH-8 stage 8c)", () => {
  it("is off in tests, so the classic markup is what renders", () => {
    expect(DESIGN_REFRESH).toBe(false);
  });

  it("sets each mark only through a DESIGN_REFRESH spread", () => {
    for (const [file, marks] of Object.entries(SITES)) {
      const src = read(file);
      for (const mark of Object.keys(marks)) {
        // A spread key (`"mark": `) and a JSX attribute (`mark=`) both count.
        const all = src.match(new RegExp(`(?<![\\w-])"?${mark}"?(?:=|: )`, "g"))?.length ?? 0;
        expect(all, `${file} ${mark}`).toBeGreaterThan(0);
        expect(gatedCount(src, mark), `${file} ${mark}`).toBe(all);
      }
    }
  });

  it("sets each mark at every site", () => {
    for (const [file, marks] of Object.entries(SITES)) {
      const src = read(file);
      for (const [mark, n] of Object.entries(marks)) {
        expect(gatedCount(src, mark), `${file} ${mark}`).toBe(n);
      }
    }
  });

  it("puts the page mark on the page root, as the value calendar", () => {
    const roots = read("./page.tsx").match(
      /<div className="flex h-full w-full flex-col overflow-hidden bg-background" \{\.\.\.\(DESIGN_REFRESH \? \{ "data-design-refresh": "calendar" \} : \{\}\)\}>/g,
    );
    expect(roots?.length).toBe(1);
  });

  it("hangs every rule on the flag and on the Calendar page mark", () => {
    const sel = selectors(calendarBlock());
    expect(sel.length).toBeGreaterThan(15);
    for (const s of sel) {
      expect(s, s).toMatch(/^html\[data-refresh\]/);
      expect(s, s).toMatch(/\[data-design-refresh="calendar"\]/);
    }
  });

  it("spells no colour and sets no accent token", () => {
    const body = calendarBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    expect(body).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(body).not.toMatch(/\b(rgba?|hsla?|oklch|oklab)\(/i);
    for (const t of ["--primary", "--ring", "--primary-foreground", "--sidebar-primary"]) {
      expect(body).not.toMatch(new RegExp(`${t}\\s*:`));
    }
  });

  it("sets no size, padding or margin on the grid body, which JS measures", () => {
    // The hour rows, the day columns and the task blocks: only colours and
    // shadows. A size here would drift the blocks off their hours.
    const bare = calendarBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    for (const m of bare.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      if (!/\[data-rf-cal-(col|hour|event)\]|\[data-rf-cal-event=/.test(m[1])) continue;
      expect(m[2], m[1]).not.toMatch(/\b(height|font-size|line-height|padding[\w-]*|margin[\w-]*|border-width|top)\s*:/);
    }
  });

  it("sits after the THEME-1f floor", () => {
    const css = read("../globals.css");
    const floor = css.indexOf("font-size: max(12px, var(--text-caption))");
    expect(floor).toBeGreaterThan(-1);
    expect(css.indexOf(HEAD)).toBeGreaterThan(floor);
  });

  it("keeps each size at 12 px or more at compact density", () => {
    const body = calendarBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    const sizes = [...body.matchAll(/font-size:\s*([^;]+);/g)].map((m) => m[1].trim());
    expect(sizes.length).toBeGreaterThan(5);
    for (const v of sizes) {
      if (v.startsWith("max(12px,")) continue;
      const rem = v.match(/^([\d.]+)rem$/);
      expect(rem, v).not.toBeNull();
      expect(Number(rem![1]) * 16 * 0.92, v).toBeGreaterThanOrEqual(12);
    }
  });

  it("gives the date and the rail title a rule as specific as the floor", () => {
    // The floor is (0,4,1). A doubled mark makes these (0,4,1) too, and the
    // block comes after the floor, so these sizes win.
    const sel = selectors(calendarBlock());
    for (const mark of ["data-rf-cal-date", "data-rf-cal-title"]) {
      expect(sel, mark).toContain(`html[data-refresh] [data-design-refresh="calendar"] [${mark}][${mark}]`);
    }
  });

  it("floors the small texts that task 5618 measured", () => {
    // A dropped rule goes red. Each one drew under 12 px at compact density.
    const css = calendarBlock();
    expect(css).toContain(`[role="button"] .text-\\[10px\\] {\n  font-size: max(12px, 0.75rem);`);
  });

  it("puts the warning buttons in the heading ink and floors the ritual one (task 5452)", () => {
    // `text-warning` on `bg-warning/20` read 3.91 to 4.18 : 1 in light.
    const css = calendarBlock();
    expect(css).toContain(`[data-design-refresh="calendar"] [data-rf-cal-warn] {\n  color: var(--rf-ink);`);
    expect(css).toContain(`[data-rf-cal-warn="sheet"] {\n  font-size: max(12px, 0.75rem);`);
  });
});
