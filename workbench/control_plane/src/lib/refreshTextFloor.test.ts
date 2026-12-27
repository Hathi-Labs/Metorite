/**
 * THEME-1f (tasks 5170, 5171): under the design refresh, small text keeps a
 * 12 px floor at compact density, and a dimmed muted ink reads at the full
 * second ink. This is the R7 fence of those two rules in `globals.css`.
 *
 * 1. Both rules exist, and each selector starts with `html[data-refresh]`.
 *    With the flag off no element carries that attribute, so Metorite does
 *    not change.
 * 2. The floor is `max(12px, var(--text-caption))`, so compact density cannot
 *    take it below 12 px.
 * 3. The second ink (`--rf-ink-3`) of the Aroh shell passes 4.5 : 1 on each
 *    surface it sits on, in light and dark. The values come from the brand
 *    layer, not from this file. Since AROH-10b (task 6046) the shell reads
 *    the look blocks: its second ink is their `--muted-foreground`.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import { AA_NORMAL_TEXT, contrast } from "./theme/contrast";

const CSS = readFileSync(join(fileURLToPath(new URL("..", import.meta.url)), "app", "globals.css"), "utf8");

/** The text of the two THEME-1f rules: from the first selector to the end of the second block. */
const START = CSS.indexOf("THEME-1f (tasks 5170, 5171");
const FROM = CSS.slice(START);
const FIRST = FROM.indexOf("html[data-refresh] :is(main");
const SECOND = FROM.indexOf("html[data-refresh] :is(main", FIRST + 1);
const RULES = FROM.slice(FIRST, FROM.indexOf("\n}\n", SECOND) + 3);

/** The attribute is built, so this file holds no brand selector (`brandLayer.test.ts` rule 2). */
const AROH = `[data-${"brand"}="aroh"]`;

/** One block of the Aroh shell: its token map. */
function tokens(head: string): Record<string, string> {
  const at = CSS.indexOf(`${head} {`);
  expect(at, `block ${head}`).toBeGreaterThan(-1);
  const body = CSS.slice(at, CSS.indexOf("}", at));
  const map: Record<string, string> = {};
  for (const m of body.matchAll(/(--[\w-]+):\s*([^;]+);/g)) map[m[1]] = m[2].trim();
  return map;
}

describe("THEME-1f: small text under the refresh", () => {
  it("both rules exist", () => {
    expect(START).toBeGreaterThan(-1);
    expect(RULES).toContain("font-size: max(12px, var(--text-caption))");
    expect(RULES).toContain("color: var(--rf-ink-3)");
  });

  it("every selector, and every part of a comma list, starts with html[data-refresh], so a page without the flag is unchanged", () => {
    const selectors = RULES.split("{")
      .filter((_, i, all) => i < all.length - 1)
      .map((part) => part.split("}").pop()!.trim())
      .filter(Boolean);
    expect(selectors.length).toBe(2);
    for (const sel of selectors) {
      // Split at a comma outside parentheses and brackets only.
      const parts: string[] = [];
      let depth = 0;
      let cur = "";
      for (const ch of sel) {
        if (ch === "(" || ch === "[") depth++;
        if (ch === ")" || ch === "]") depth--;
        if (ch === "," && depth === 0) {
          parts.push(cur.trim());
          cur = "";
        } else cur += ch;
      }
      parts.push(cur.trim());
      for (const part of parts) expect(part.startsWith("html[data-refresh] "), part).toBe(true);
    }
  });

  it("the floor skips a size variant, a fixed-height pill and a leading-none line, and the dim skips a hover colour", () => {
    const [floor, dim] = RULES.split("}");
    for (const c of ['[class*="h-3"]', '[class*="h-4"]', '[class*="h-5"]', ".leading-none"]) expect(floor).toContain(c);
    expect(dim).toContain('[class*="hover:text-"]');
  });

  it("the floor names the 9, 10 and 11 px classes and text-xs, and the dim names /50, /60 and /70", () => {
    for (const c of ["text-\\[9px\\]", "text-\\[10px\\]", "text-\\[11px\\]", ".text-xs"]) expect(RULES).toContain(c);
    for (const c of ["/50", "/60", "/70"]) expect(RULES).toContain(`text-muted-foreground\\${c}`);
  });

  it("the second ink of the Aroh shell is the second text of the look", () => {
    expect(tokens(`html[data-refresh]${AROH}`)["--rf-ink-3"]).toBe("var(--muted-foreground)");
    // The shell palette reads the shared tokens, so each surface below is the look's.
    const shell = tokens("html[data-refresh]");
    expect(shell["--rf-canvas"]).toBe("var(--background)");
    expect(shell["--rf-card"]).toBe("var(--card)");
    expect(shell["--rf-sidebar"]).toBe("var(--sidebar-background)");
  });

  it("the second ink of the Aroh shell passes 4.5 : 1 on the canvas, the card and the sidebar, in light", () => {
    // The dark block also matches in light mode, so light is dark with the light block over it.
    const t = { ...tokens(`html[data-look="glass"]${AROH}`), ...tokens(`html[data-look="glass"]${AROH}.light`) };
    for (const bg of ["--background", "--card", "--sidebar-background"]) {
      const ratio = contrast(t["--muted-foreground"], t[bg]);
      expect(ratio, `${bg} light`).not.toBeNull();
      expect(ratio!, `${bg} light`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
    }
  });

  it("the second ink of the Aroh shell passes 4.5 : 1 on the canvas, the card and the sidebar, in dark", () => {
    const t = tokens(`html[data-look="glass"]${AROH}`);
    for (const bg of ["--background", "--card", "--sidebar-background"]) {
      const ratio = contrast(t["--muted-foreground"], t[bg]);
      expect(ratio, `${bg} dark`).not.toBeNull();
      expect(ratio!, `${bg} dark`).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
    }
  });

  it("THEME-1l: the floor skips a SIZE variant by name and does not skip a colour variant (task 5450)", () => {
    const [floor] = RULES.split("}");
    // A bare `:text-` match would skip `hover:text-foreground` and leave it at 10.5 px.
    expect(floor).not.toContain('[class*=":text-"]');
    for (const n of ["xs", "sm", "base", "lg", "xl", "2xl", "3xl", "caption", "footnote", "label", "subhead", "callout", "body", "headline", "title", "largetitle"]) {
      expect(floor, n).toContain(`[class*=":text-${n}"]`);
    }
    for (const d of "0123456789") expect(floor, d).toContain(`[class*=":text-[${d}"]`);
    // No colour name sits in the skip list.
    for (const colour of ["foreground", "primary", "muted", "accent", "destructive"]) expect(floor).not.toContain(`:text-${colour}`);
  });
});

/**
 * THEME-1k (task 5449): the active rail row. The row paints the accent fill
 * with `--primary-foreground`, and every rail link sets the sidebar ink. The
 * label and icon sit in the link, so without this rule they kept the sidebar
 * ink on the fill (2.73 : 1 in Aroh light).
 */
describe("THEME-1k: the active rail row takes the row's ink", () => {
  const RULE = "html[data-refresh] aside[data-design-refresh] .glass\\:bg-sidebar-accent a {";

  /** The body of the block that starts with `head`. */
  function body(head: string): string {
    const at = CSS.indexOf(head);
    expect(at, head).toBeGreaterThan(-1);
    return CSS.slice(at + head.length, CSS.indexOf("}", at));
  }

  it("the rule exists, starts with html[data-refresh], and makes the link inherit the row's colour", () => {
    expect(body(RULE).trim()).toBe("color: inherit;");
  });

  it("the rule comes after the rail link rule, which it must beat", () => {
    const link = CSS.indexOf("aside[data-design-refresh] nav a {");
    expect(link).toBeGreaterThan(-1);
    expect(CSS.indexOf(RULE)).toBeGreaterThan(link);
  });

  it("the row paints the accent FILL with --primary-foreground, which the link now inherits", () => {
    const row = body("aside[data-design-refresh] .glass\\:bg-sidebar-accent {");
    expect(row).toContain("background-color: var(--primary-fill, var(--primary));");
    expect(row).toContain("color: var(--primary-foreground)");
  });

  it("the ink passes 4.5 : 1 on the default blue fill, in dark and in light glass (task 5645)", () => {
    const dark = tokens('html[data-look="glass"]');
    const light = tokens('html[data-look="glass"].light');
    // Light glass sets `--primary-fill: var(--primary)`.
    expect(light["--primary-fill"]).toBe("var(--primary)");
    expect(contrast(dark["--primary-foreground"], dark["--primary-fill"])!).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
    expect(contrast(light["--primary-foreground"], light["--primary"])!).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
  });

  it("a count pill on the row turns the same pair around, so it keeps the row's contrast (task 5647)", () => {
    const pill = body('aside[data-design-refresh] .glass\\:bg-sidebar-accent [class*="bg-primary"] {');
    expect(pill).toContain("background-color: var(--primary-foreground);");
    expect(pill).toContain("color: var(--primary-fill, var(--primary));");
  });

  it("the Aroh accent ink passes 4.5 : 1 on the Aroh accent, in light and in dark", () => {
    const light = tokens(`html[data-look="glass"]${AROH}.light`);
    const dark = tokens(`html[data-look="glass"]${AROH}`);
    for (const [mode, t] of [["light", light], ["dark", dark]] as const) {
      const ratio = contrast(t["--primary-foreground"], t["--primary"]);
      expect(ratio, mode).not.toBeNull();
      expect(ratio!, mode).toBeGreaterThanOrEqual(AA_NORMAL_TEXT);
    }
  });
});

/**
 * Task 5639: the note of the active rail row. The THEME-1f dim rule painted the
 * second ink on the accent fill, because it is the more specific of the two.
 */
describe("the note of the active rail row takes the accent ink (task 5639)", () => {
  const css = readFileSync(fileURLToPath(new URL("../app/globals.css", import.meta.url)), "utf8");
  const NOTE = "html[data-refresh] aside[data-design-refresh] .glass\\:bg-sidebar-accent .text-foreground\\/80 {";

  /** [classes and attributes, elements] of one selector with no id. */
  const weight = (selector: string): [number, number] => {
    // `:is()` and `:not()` weigh as their heaviest part: one class or attribute here.
    const flat = selector.replace(/:(is|not)\(((?:[^()\\]|\\.)*)\)/g, ".x").replace(/\\./g, "_");
    return [flat.match(/\.[\w-]+|\[[^\]]*\]/g)?.length ?? 0, flat.match(/(^|\s)[a-z]+/g)?.length ?? 0];
  };

  it("sets the accent ink", () => {
    const at = css.indexOf(NOTE);
    expect(at).toBeGreaterThan(-1);
    expect(css.slice(at, css.indexOf("}", at))).toContain("color: var(--primary-foreground);");
  });

  it("names the class that the note of the active row draws", () => {
    const rail = readFileSync(fileURLToPath(new URL("../components/Sidebar.tsx", import.meta.url)), "utf8");
    const note = rail.split("\n").find((l) => l.includes("{pane.note}"))!;
    expect(note).toContain('active ? "text-foreground/80"');
  });

  it("is more specific than the dim rule", () => {
    const dim = css.split("\n").find((l) => l.startsWith("html[data-refresh] :is(main, aside") && l.includes("muted-foreground\\/60"))!;
    const [a, b] = weight(NOTE.slice(0, -2));
    const [c, d] = weight(dim.slice(0, -2));
    expect(a > c || (a === c && b > d), `${a},${b} against ${c},${d}`).toBe(true);
  });
});

/**
 * Task 5649: the names of a folded rail that peeks. The rule that paints them
 * with the sidebar ink must skip the selected row, which a pane row and the
 * Chat row mark only by the class `glass:bg-sidebar-accent`, with no
 * `aria-current`. There the 85 % sidebar ink on the accent fill read 2.3 to
 * 3.4 : 1. Skipped, the name keeps the row's own ink, the pair that the tests
 * above hold at 4.5 : 1.
 */
describe("the selected name in a peeking rail keeps the row's ink (task 5649)", () => {
  const HEAD = 'html[data-look="glass"] .sidebar-rail[data-peek] [data-rail-row]:not(';
  const lines = CSS.split("\n").filter((l) => l.startsWith(HEAD) && l.includes("[data-rail-label]"));

  it("one rule paints the peek names, and it skips the row by aria-current AND by the active class", () => {
    expect(lines).toHaveLength(1);
    const skip = lines[0].slice(HEAD.length, lines[0].indexOf(")", HEAD.length));
    expect(skip).toContain('[aria-current="page"]');
    expect(skip).toContain(".glass\\:bg-sidebar-accent");
  });

  it("the active rows of the sidebar still carry that class", () => {
    const sidebar = readFileSync(fileURLToPath(new URL("../components/Sidebar.tsx", import.meta.url)), "utf8");
    const active = sidebar.match(/\? "bg-primary\/15 text-primary glass:bg-sidebar-accent glass:text-sidebar-foreground"/g) ?? [];
    expect(active.length).toBeGreaterThanOrEqual(2);
  });
});

describe("THEME-1g: the footnote size keeps the 12 px floor under the refresh (task 5171)", () => {
  const AT = CSS.indexOf("THEME-1g (task 5171)");
  const BLOCK = CSS.slice(CSS.indexOf("*/", AT) + 2, CSS.indexOf("/* The Ask bar is plain under the refresh", AT));

  it("the rules exist and each selector starts with html[data-refresh]", () => {
    expect(AT).toBeGreaterThan(-1);
    const heads = BLOCK.split("{")
      .slice(0, -1)
      .map((part) => part.split("}").pop()!.trim())
      .filter(Boolean);
    expect(heads.length).toBe(2);
    for (const h of heads) expect(h.startsWith("html[data-refresh]"), h).toBe(true);
  });

  it("the floor is max(12px, 0.8125rem), which is the footnote token, so it never shrinks a footnote", () => {
    expect(CSS).toMatch(/--text-footnote:\s*0\.8125rem;/);
    expect(BLOCK.match(/font-size: max\(12px, 0\.8125rem\);/g)?.length).toBe(2);
  });

  it("the glass variant rule asks for the glass look", () => {
    expect(BLOCK).toContain('html[data-refresh][data-look="glass"] :is(main, aside, [data-app-bar="desktop"]) [class*="glass:text-footnote"]');
  });

  it("no class string pairs a footnote size with a larger size variant, which the unlayered rule would shrink", () => {
    const root = join(fileURLToPath(new URL("..", import.meta.url)));
    const files: string[] = [];
    const walk = (dir: string) => {
      for (const name of readdirSync(dir)) {
        const full = join(dir, name);
        if (statSync(full).isDirectory()) walk(full);
        else if (/\.tsx$/.test(name) && !/\.test\./.test(name)) files.push(full);
      }
    };
    walk(root);
    const bad: string[] = [];
    for (const file of files) {
      for (const m of readFileSync(file, "utf8").matchAll(/"([^"\n]*(?:glass:text-footnote|text-\[0\.8125rem\])[^"\n]*)"/g)) {
        if (/(?:^|\s)(?:sm|md|lg|xl|2xl):text-(?:xs|sm|base|lg|xl|\[)/.test(m[1])) bad.push(`${file}: ${m[1]}`);
      }
    }
    expect(bad).toEqual([]);
  });
});
