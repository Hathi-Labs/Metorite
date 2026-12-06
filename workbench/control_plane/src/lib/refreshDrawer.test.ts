/**
 * THEME-1p (task 5454): the active row of the phone nav drawer reads at AA
 * under the refresh. R7 fence of the rule in `globals.css` and its mark.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const CSS = readFileSync(join(ROOT, "app", "globals.css"), "utf8");
const SHELL = readFileSync(join(ROOT, "components", "AppShell.tsx"), "utf8");

const AT = CSS.indexOf("THEME-1p (task 5454)");
const AFTER = CSS.slice(CSS.indexOf("*/", AT) + 2);
const BLOCK = AFTER.slice(0, AFTER.indexOf("/* ── DESIGN REFRESH")).replace(/\/\*[\s\S]*?\*\//g, "");

describe("THEME-1p: the active row of the phone drawer", () => {
  it("has one rule, starting with html[data-refresh], that sets the heading ink", () => {
    expect(AT).toBeGreaterThan(-1);
    const sel = [...BLOCK.matchAll(/([^{}]+)\{/g)].map((m) => m[1].trim()).filter(Boolean);
    expect(sel).toEqual(['html[data-refresh] [data-drawer-row="active"]']);
    expect(BLOCK).toContain("color: var(--rf-ink);");
  });

  it("spells no colour and sets no accent token", () => {
    expect(BLOCK).not.toMatch(/#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch)\(/i);
    for (const t of ["--primary", "--ring"]) expect(BLOCK).not.toMatch(new RegExp(`${t}\\s*:`));
  });

  it("sets the mark on both active rows, only through a DESIGN_REFRESH spread", () => {
    const all = SHELL.match(/data-drawer-row/g)?.length ?? 0;
    const gated = SHELL.match(/DESIGN_REFRESH && \w[^{}]*\? \{ "data-drawer-row": "active" \} : \{\}/g)?.length ?? 0;
    expect(all).toBe(2);
    expect(gated).toBe(2);
  });
});
