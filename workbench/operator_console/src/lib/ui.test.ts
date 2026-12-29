// The look of the shared parts (operator_console_redesign.md §4.4). These are
// the rules that a stylesheet can prove. The rest needs a person who looks.

import { describe, expect, it } from "vitest";

import { ICONS } from "./icons";
import { code, files, rel } from "./walk.testkit";

const MODULES = files("app", /\.module\.css$/);
const PARTS = files("app/ui", /\.tsx$/);

describe("the styles", () => {
  it("finds them at all", () => expect(MODULES.map(rel)).toContain("app/ui/ui.module.css"));

  it.each(MODULES.map((f) => [rel(f), f] as const))("%s keeps the rules", (_n, f) => {
    const css = code(f);
    for (const m of css.matchAll(/font-size:\s*([^;}]+)/g)) expect(["13px", "14px", "16px", "20px", "24px", "32px", "40px"]).toContain(m[1].trim());
    // A colour is a token, so both brands and both themes draw from one file.
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch)\(/i);
    expect(css).not.toMatch(/:\s*[^;{}]*\b(red|green|blue|white|black|gr[ae]y|orange|yellow|purple|pink|teal|navy|silver)\b/i);
    // The shorthand hides a size.
    for (const m of css.matchAll(/[\s;{]font:\s*([^;}]+)/g)) expect(m[1].trim()).toMatch(/^(inherit$|((400|500|600) )?(13|14|16|20|24)px\b)/);
    expect(css).not.toMatch(/--r-pill|--shadow|--brand-grad|--lift|--accent-2/);
    expect(css).not.toMatch(/gradient\(/);
    expect(css).not.toMatch(/text-transform:\s*uppercase/);
    expect(css).not.toMatch(/border-radius:\s*(999|9999|50)px/);
    expect(css).not.toMatch(/transition:\s*all/);
    // Depth and glass are tokens, so a brand and a theme can change them.
    for (const m of css.matchAll(/box-shadow:\s*([^;}]+)/g)) expect(m[1].trim()).toMatch(/^(none|var\(--(depth|thumb-depth|glass-depth)\))$/);
  });

  it("🔴 the glass is on the chrome only, and never on a card with content", () => {
    const glass = MODULES.flatMap((f) =>
      [...code(f).matchAll(/([^{}]+)\{([^{}]*)\}/g)]
        .filter((m) => /(^|\s)(-webkit-)?backdrop-filter:(?!\s*none)/.test(m[2]) && !/^\s*(from|to)\s*$/.test(m[1]))
        .map((m) => m[1].trim()),
    );
    expect(glass.sort()).toEqual([".dialog", ".drawer", ".menu", ".palette", ".side", ".top"]);
  });

  it("🔴 forced colours mark the chosen period, tab and page, and draw the edge of a filter", () => {
    const css = code(files("app", /ui\.module\.css$/)[0]);
    const rules = [...css.slice(css.indexOf("forced-colors")).matchAll(/([^{}]+)\{([^{}]*)\}/g)];
    const styleOf = (selector: string) =>
      rules.filter((m) => m[1].split(/,\s*(?![^(]*\))/).some((x) => x.trim() === selector)).map((m) => m[2]).join();
    // The links of the period sit in a <nav>, so a child selector finds none.
    for (const chosen of [".seg a[aria-current]", ".tabs nav a[aria-current]", ".side nav a[aria-current]"]) {
      expect(styleOf(chosen), chosen).toContain("background: Highlight");
    }
    // A filter has no edge of its own, so this is the only one it gets.
    expect(styleOf('.bar > :is(select, input[type="date"])')).toContain("border: 1px solid");
    // 🔴 A descendant rule also takes the edge of the date fields of <Period>.
    expect(css).not.toMatch(/\.bar (:is\(|select|input)/);
  });

  it("🔴 a broken model step has no fill, so its red word stays readable in dark", () => {
    expect(code(files("app", /ai\.module\.css$/)[0])).toMatch(/\.stepBad \{[^}]*background: none/);
  });

  it("🔴 a person who asks for no transparency gets a solid ground in each theme", () => {
    const css = code(files("app", /globals\.css$/)[0]);
    expect(css).toContain("(prefers-reduced-transparency: reduce), (forced-colors: active)");
    const reduce = css.slice(css.indexOf("prefers-reduced-transparency"));
    for (const token of ["--glass:", "--glass-thick:", "--glass-bar:", "--glass-blur: 0px", "--wash: transparent"]) {
      expect(reduce.slice(0, reduce.indexOf("@supports"))).toContain(token);
    }
  });
});

describe("the parts", () => {
  it.each(PARTS.map((f) => [rel(f), f] as const))("%s writes no colour and no type size of its own", (_n, f) => {
    expect(code(f)).not.toMatch(/#[0-9a-f]{3,8}\b|rgba?\(/i);
    for (const m of code(f).matchAll(/style=\{\{([\s\S]*?)\}\}/g)) {
      expect(m[1]).not.toMatch(/color|background|font|border|shadow/i);
    }
  });

  it("🔴 the browser's own confirm() and alert() stay out of every screen", () => {
    for (const f of files("app", /(?<!\.test)\.tsx?$/)) expect(code(f), rel(f)).not.toMatch(/(?<![\w.])((window|globalThis)\.)?(confirm|alert)\(/);
  });

  it("each icon belongs to one act", () => {
    const drawn = Object.values(ICONS);
    expect(new Set(drawn).size).toBe(drawn.length);
  });
});
