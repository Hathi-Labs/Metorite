/**
 * AROH-8 stage 8c (task 4947): the warm-earth CRM page. A source fence,
 * because jsdom has no cascade and the page needs a full app.
 *
 * 1. Each refresh mark in the page, the filter bar, the board, the list and
 *    the head of the record card sits in a `DESIGN_REFRESH ? { … } : {}`
 *    spread. With the flag off, no element carries one, so the markup stays
 *    as it was.
 * 2. Each CRM rule in globals.css starts with `html[data-refresh]` and the
 *    CRM page mark. The board marks its own calls of the shared `Board` and
 *    `BoardColumn`, and never the shared files. So Projects, Tasks and Studio
 *    keep the look of the shared lane, chip and card shell, also with the
 *    flag on.
 * 3. The rules spell no colour and set no accent token. They read the
 *    `--rf-*` palette and the accent only.
 * 4. No rule reaches a dialog or a settings part. Those keep their look.
 * 5. No text goes below 12 px at compact density (0.92). Each font-size is
 *    a `max(12px, …)`, or a rem size of 0.8152rem or more. The list footer
 *    sets no size, because its `text-[10px]` takes the THEME-1f floor. The
 *    block sits before the floor. No CRM rule ties with it on an element
 *    that the floor matches, so the order changes no size.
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
  "./page.tsx": { "data-design-refresh": 1, "data-rf-crm-body": 1, "data-rf-crm-rail": 1 },
  "./components/FilterBar.tsx": { "data-rf-crm-filters": 1 },
  "./components/KanbanBoard.tsx": { "data-rf-crm-board": 2, "data-rf-crm-lane": 2 },
  "./components/RecordList.tsx": { "data-rf-crm-list": 1, "data-rf-crm-row": 2 },
  "./components/RecordShell.tsx": { "data-rf-crm-record-head": 1 },
  "./components/FirstOpen.tsx": { "data-rf-crm-setup": 1 },
};

/** The shared parts that the CRM board and list draw. No CRM mark goes in them. */
const SHARED = [
  "../../components/board/Board.tsx",
  "../../components/board/BoardColumn.tsx",
  "../../components/board/StageChip.tsx",
  "../../components/TaskCardShell.tsx",
  "../../components/ViewChips.tsx",
  "../../components/CardPanel.tsx",
];

const HEAD = "/* ── DESIGN REFRESH, stage 8c: the CRM page";

/** The CRM block of globals.css: from its head to the next section head. */
function crmBlock(): string {
  const css = read("../globals.css");
  const a = css.indexOf(HEAD);
  if (a === -1) throw new Error("no stage 8c CRM block in globals.css");
  const b = css.indexOf("/* ── ", a + HEAD.length);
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

describe("the CRM page refresh (AROH-8 stage 8c)", () => {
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

  it("puts the page mark on the one page root, as the value crm", () => {
    const roots = read("./page.tsx").match(
      /className="flex h-full w-full flex-col overflow-hidden bg-background"\n\s+\{\.\.\.\(DESIGN_REFRESH \? \{ "data-design-refresh": "crm" \} : \{\}\)\}/g,
    );
    expect(roots?.length).toBe(1);
  });

  it("puts no CRM mark in a shared part", () => {
    for (const file of SHARED) {
      expect(read(file), file).not.toMatch(/data-rf-crm|data-design-refresh/);
    }
  });

  it("hangs every rule on the flag and on the CRM page mark", () => {
    const sel = selectors(crmBlock());
    expect(sel.length).toBeGreaterThan(20);
    for (const s of sel) {
      expect(s, s).toMatch(/^html\[data-refresh\]/);
      // The setup screen has no page root: its own CRM-only mark scopes it (task 5618).
      expect(s, s).toMatch(/\[data-design-refresh="crm"\]|\[data-rf-crm-setup\]/);
    }
  });

  it("spells no colour and sets no accent token", () => {
    const body = crmBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    expect(body).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(body).not.toMatch(/\b(rgba?|hsla?|oklch|oklab)\(/i);
    for (const t of ["--primary", "--ring", "--primary-foreground", "--sidebar-primary"]) {
      expect(body).not.toMatch(new RegExp(`${t}\\s*:`));
    }
  });

  it("reaches no dialog and no settings part", () => {
    // The dialogs, the settings, the Field Studio and the open questions keep their look.
    for (const s of selectors(crmBlock())) {
      expect(s, s).not.toMatch(/dialog|modal|popover|menu|settings|studio|question|field-?panel|\bform\b/i);
    }
  });

  it("keeps the lane stats at 12 px or more, and leaves the list footer to the floor", () => {
    const bare = crmBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    const rule = (sel: string) => {
      for (const m of bare.matchAll(/([^{}]+)\{([^{}]*)\}/g)) if (m[1].includes(sel)) return m[2];
      throw new Error(`no rule for ${sel}`);
    };
    expect(rule('[data-testid="lane-stat-block"]')).toContain("font-size: max(12px, 0.75rem)");
    expect(rule("[data-rf-crm-list] > footer")).not.toMatch(/font-size/);
  });

  it("keeps the 12 px floor: no font-size draws under 12 px at compact density", () => {
    // Compact density scales the root by 0.92, so a plain 0.8125rem draws 11.96 px.
    const COMPACT = 0.92;
    const body = crmBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    const sizes = [...body.matchAll(/font-size:\s*([^;]+);/g)].map((m) => m[1].trim());
    expect(sizes.length).toBeGreaterThan(3);
    for (const v of sizes) {
      if (/^max\(12px, .+\)$/.test(v)) continue;
      const rem = /^([\d.]+)rem$/.exec(v);
      expect(rem, `${v} is neither max(12px, …) nor a rem size`).not.toBeNull();
      expect(Number(rem![1]) * 16 * COMPACT, v).toBeGreaterThanOrEqual(12);
    }
  });

  it("floors the small texts that task 5618 measured", () => {
    // A dropped rule goes red. Each one drew under 12 px at compact density.
    const css = crmBlock();
    expect(css).toContain(`[data-rf-crm-setup] button {\n  font-size: max(12px, 0.8125rem);`);
  });
});
