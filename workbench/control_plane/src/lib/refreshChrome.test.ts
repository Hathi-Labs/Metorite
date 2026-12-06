/**
 * THEME-1o (task 5453): the shell chrome keeps the 12 px floor and a readable
 * avatar initial under the refresh. R7 fence of the rules in `globals.css`.
 *
 * 1. The three THEME-1o rules start with `html[data-refresh]`, so a page with the flag off is unchanged.
 * 2. The rail heading rule (stage 8b) floors its size with `max(12px, ...)`.
 * 3. The avatar mark is set only through a `DESIGN_REFRESH ? {…} : {}` spread.
 * 4. The rules spell no colour and set no accent token.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const CSS = readFileSync(join(ROOT, "app", "globals.css"), "utf8");
const SWITCHER = readFileSync(join(ROOT, "components", "AccountSwitcher.tsx"), "utf8");

const AT = CSS.indexOf("THEME-1o (task 5453)");
const AFTER = CSS.slice(CSS.indexOf("*/", AT) + 2);
const BLOCK = AFTER.slice(0, AFTER.indexOf("/* The Ask bar is plain under the refresh"));
const bare = BLOCK.replace(/\/\*[\s\S]*?\*\//g, "");
const selectors = [...bare.matchAll(/([^{}]+)\{/g)].map((m) => m[1].trim()).filter(Boolean);

describe("THEME-1o: the shell chrome under the refresh", () => {
  it("has three rules, each starting with html[data-refresh]", () => {
    expect(AT).toBeGreaterThan(-1);
    expect(selectors.length).toBe(3);
    for (const s of selectors) expect(s, s).toMatch(/^html\[data-refresh\]/);
  });

  it("names the pill, the Ask-bar chip and the avatar", () => {
    const text = selectors.join("\n");
    expect(text).toContain(".tabular-nums.rounded-full.bg-primary\\/15");
    expect(text).toContain("html[data-refresh] [data-ask-field-context]");
    expect(text).toContain("[data-account-avatar]");
  });

  it("floors the rail heading with max(12px, ...)", () => {
    const rule = CSS.slice(CSS.indexOf("aside[data-design-refresh] [data-nav-heading] {"));
    expect(rule.slice(0, rule.indexOf("}"))).toContain("font-size: max(12px, 0.75rem);");
  });

  it("floors the pill and the chip, and sets the avatar letter to the heading ink", () => {
    expect(bare.match(/font-size: max\(12px, var\(--text-caption\)\);/g)?.length).toBe(2);
    expect(bare).toContain("color: var(--rf-ink);");
  });

  it("sets the avatar mark only through a DESIGN_REFRESH spread", () => {
    const all = SWITCHER.match(/"?data-account-avatar"?(?:=|: )/g)?.length ?? 0;
    const gated = SWITCHER.match(/DESIGN_REFRESH \? \{ "data-account-avatar": "" \} : \{\}/g)?.length ?? 0;
    expect(all).toBe(1);
    expect(gated).toBe(1);
  });

  it("spells no colour and sets no accent token", () => {
    expect(bare).not.toMatch(/#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch)\(/i);
    for (const t of ["--primary", "--ring", "--primary-foreground"]) expect(bare).not.toMatch(new RegExp(`${t}\\s*:`));
  });
});
