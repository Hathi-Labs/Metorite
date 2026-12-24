/**
 * AROH-8 stage 8c (task 5442): the warm-earth People directory. A source
 * fence, because jsdom has no cascade and the page needs a full app. It copies
 * the fence of the Projects stage (`projects/designRefresh.test.ts`).
 *
 * 1. Each refresh mark sits in a `DESIGN_REFRESH ? { … } : {}` spread. With the
 *    flag off, no element carries one, so the markup stays as it was.
 * 2. Each mark is set at its one site, and the page mark has the value people.
 * 3. Each People rule in globals.css starts with `html[data-refresh]` and the
 *    People page mark, so no other page changes.
 * 4. The rules spell no colour and set no accent token.
 *
 * Mutation: drop a `DESIGN_REFRESH ?` gate, or the page mark from a selector -> red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { DESIGN_REFRESH } from "@/lib/designRefresh";

const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8");

const MARKS = ["data-design-refresh", "data-rf-group", "data-rf-row"];
const HEAD = "/* ── DESIGN REFRESH, stage 8c: the People directory";

function peopleBlock(): string {
  const css = read("../globals.css");
  const a = css.indexOf(HEAD);
  if (a === -1) throw new Error("no stage 8c People block in globals.css");
  const b = css.indexOf("/* ── DESIGN REFRESH", a + HEAD.length);
  return css.slice(a, b === -1 ? undefined : b);
}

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

describe("the People directory refresh (AROH-8 stage 8c)", () => {
  it("is off in tests, so the classic markup is what renders", () => {
    expect(DESIGN_REFRESH).toBe(false);
  });

  it("sets each mark once, only through a DESIGN_REFRESH spread", () => {
    const src = read("./page.tsx");
    for (const mark of MARKS) {
      const all = src.match(new RegExp(`(?<![\\w-])"?${mark}"?(?:=|: )`, "g"))?.length ?? 0;
      const gated = src.match(new RegExp(`DESIGN_REFRESH \\? \\{ "${mark}": `, "g"))?.length ?? 0;
      expect(all, mark).toBe(1);
      expect(gated, mark).toBe(1);
    }
  });

  it("gives the page root the value people", () => {
    expect(read("./page.tsx")).toContain('DESIGN_REFRESH ? { "data-design-refresh": "people" } : {}');
  });

  it("hangs every rule on the flag and on the People page mark", () => {
    const sel = selectors(peopleBlock());
    expect(sel.length).toBeGreaterThan(8);
    for (const s of sel) {
      expect(s, s).toMatch(/^html\[data-refresh\]/);
      expect(s, s).toMatch(/\[data-design-refresh="people"\]/);
    }
  });

  it("keeps the 12 px floor: a size under 1rem is a max(12px, …)", () => {
    // Compact density scales the root, so a plain 0.75rem draws 10.5 px.
    const body = peopleBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    const sizes = [...body.matchAll(/font-size:\s*([^;]+);/g)].map((m) => m[1].trim());
    expect(sizes.length).toBeGreaterThan(3);
    for (const v of sizes) {
      const rem = Number(v.match(/^([\d.]+)rem$/)?.[1] ?? v.match(/^max\(12px, ([\d.]+)rem\)$/)?.[1]);
      if (v.startsWith("max(")) continue;
      expect(rem * 16 * 0.875, v).toBeGreaterThanOrEqual(12);
    }
  });

  it("sizes the department heading above the THEME-1f floor (task 5634)", () => {
    // The floor rule on `.text-xs` beats a bare `> h2`, so the selector names the class.
    expect(read("./page.tsx")).toMatch(/<h2 className="[^"]*\btext-xs\b/);
    const rule = peopleBlock().match(/\[data-rf-group\] > h2\.text-xs \{([^}]*)\}/)?.[1];
    expect(rule).toContain("font-size: max(12px, var(--text-subhead));");
  });

  it("spells no colour and sets no accent token", () => {
    const body = peopleBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    expect(body).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(body).not.toMatch(/\b(rgba?|hsla?|oklch|oklab)\(/i);
    for (const t of ["--primary", "--ring", "--primary-foreground", "--sidebar-primary"]) {
      expect(body).not.toMatch(new RegExp(`${t}\\s*:`));
    }
  });
});
