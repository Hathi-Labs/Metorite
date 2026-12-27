/**
 * AROH-8 stage 8c (task 4947): the warm-earth Artifacts page. A source fence,
 * because jsdom has no cascade and the page needs a full app.
 *
 * 1. Each refresh mark in the page and in the tree of files sits in a
 *    `DESIGN_REFRESH ? { … } : {}` spread. With the flag off, no element
 *    carries one, so the markup stays as it was.
 * 2. Each Artifacts rule in globals.css starts with `html[data-refresh]` and
 *    the Artifacts page mark. `ArtifactSidebar` and `SessionPicker` also draw
 *    in the chat page and in the Ask rail, and they keep their look there,
 *    also with the flag on.
 * 3. The rules spell no colour and set no accent token. They read the
 *    `--rf-*` palette and the accent only.
 * 4. No rule reaches the viewer, a thumbnail or a rendered file.
 * 5. The block sits after the THEME-1f floor, so a size rule of equal
 *    specificity wins. Each size is 12 px or more at compact density (0.92).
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
  "./page.tsx": {
    "data-design-refresh": 1,
    "data-rf-art-panes": 1,
    "data-rf-art-pane": 2,
    "data-rf-art-head": 2,
    "data-rf-art-title": 2,
    "data-rf-art-empty": 2,
    "data-rf-art-tools": 1,
    "data-rf-art-agent": 1,
    "data-rf-art-agent-bar": 1,
    "data-rf-art-card": 2,
    "data-rf-art-list": 1,
    "data-rf-art-row": 1,
    "data-rf-art-name": 4,
    "data-rf-art-meta": 7,
  },
  "../../components/ArtifactSidebar.tsx": {
    "data-rf-art-files": 1,
    "data-rf-art-folder": 1,
    "data-rf-art-file": 1,
    "data-rf-art-name": 2,
    "data-rf-art-meta": 1,
  },
};

const HEAD = "/* ── DESIGN REFRESH, stage 8c: the Artifacts page";

/** The Artifacts block of globals.css: from its head to the next refresh head, or the end. */
function artifactsBlock(): string {
  const css = read("../globals.css");
  const a = css.indexOf(HEAD);
  if (a === -1) throw new Error("no stage 8c Artifacts block in globals.css");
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

describe("the Artifacts page refresh (AROH-8 stage 8c)", () => {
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

  it("puts the page mark on the one page root, as the value artifacts", () => {
    const roots = read("./page.tsx").match(
      /<div className="flex h-full flex-col" \{\.\.\.\(DESIGN_REFRESH \? \{ "data-design-refresh": "artifacts" \} : \{\}\)\}>/g,
    );
    expect(roots?.length).toBe(1);
  });

  it("hangs every rule on the flag and on the Artifacts page mark", () => {
    const sel = selectors(artifactsBlock());
    expect(sel.length).toBeGreaterThan(20);
    for (const s of sel) {
      expect(s, s).toMatch(/^html\[data-refresh\]/);
      expect(s, s).toMatch(/\[data-design-refresh="artifacts"\]/);
    }
  });

  it("spells no colour and sets no accent token", () => {
    const body = artifactsBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    expect(body).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(body).not.toMatch(/\b(rgba?|hsla?|oklch|oklab)\(/i);
    for (const t of ["--primary", "--ring", "--primary-foreground", "--sidebar-primary"]) {
      expect(body).not.toMatch(new RegExp(`${t}\\s*:`));
    }
  });

  it("reaches neither the viewer nor a thumbnail nor a rendered file", () => {
    for (const s of selectors(artifactsBlock())) {
      expect(s, s).not.toMatch(/iframe|img|video|canvas|pre\b|code\b|h-28|dialog|data-artifact-viewer/);
    }
  });

  it("sits after the THEME-1f floor, so its sizes win over the floor", () => {
    const css = read("../globals.css");
    const floor = css.indexOf("font-size: max(12px, var(--text-caption))");
    expect(floor).toBeGreaterThan(-1);
    expect(css.indexOf(HEAD)).toBeGreaterThan(floor);
  });

  it("keeps each size at 12 px or more at compact density", () => {
    const body = artifactsBlock().replace(/\/\*[\s\S]*?\*\//g, "");
    const sizes = [...body.matchAll(/font-size:\s*([^;]+);/g)].map((m) => m[1].trim());
    expect(sizes.length).toBeGreaterThan(5);
    for (const v of sizes) {
      if (v.startsWith("max(12px,")) continue;
      const rem = v.match(/^([\d.]+)rem$/);
      expect(rem, v).not.toBeNull();
      expect(Number(rem![1]) * 16 * 0.92, v).toBeGreaterThanOrEqual(12);
    }
  });

  it("doubles the file and folder row marks, so the 14 px row ties the floor and wins by order", () => {
    // The folder button carries text-xs, so the THEME-1f floor (0,4,1) matches it.
    // A single mark is (0,3,1) and loses; the doubled mark is (0,4,1) and comes later.
    const body = artifactsBlock();
    expect(body).toContain("[data-rf-art-file][data-rf-art-file],");
    expect(body).toContain("[data-rf-art-folder][data-rf-art-folder] {");
  });

  it("floors the small texts that task 5618 measured", () => {
    // A dropped rule goes red. Each one drew under 12 px at compact density.
    const css = artifactsBlock();
    expect(css).toContain(`h2.text-\\[11px\\] {\n  font-size: max(12px, 0.75rem);`);
    // The tag of the date heads, so the rule still finds them (QA-1).
    expect(read("../../lib/shell/SessionPicker.tsx")).toMatch(/<h2 className="[^"]*text-\[11px\][^"]*">\{g\.label\}<\/h2>/);
    expect(css).toContain(`aside .text-xs.font-semibold {\n  font-size: max(12px, 0.8125rem);`);
  });
});
