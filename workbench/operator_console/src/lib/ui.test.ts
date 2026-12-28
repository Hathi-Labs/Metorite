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
    for (const m of css.matchAll(/font-size:\s*([^;}]+)/g)) expect(["13px", "14px", "16px", "20px", "24px"]).toContain(m[1].trim());
    // A colour is a token, so both brands and both themes draw from one file.
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch)\(/i);
    expect(css).not.toMatch(/gradient\(/);
    expect(css).not.toMatch(/text-transform:\s*uppercase/);
    expect(css).not.toMatch(/border-radius:\s*(999|9999|50)px/);
    expect(css).not.toMatch(/transition:\s*all/);
  });
});

describe("the parts", () => {
  it.each(PARTS.map((f) => [rel(f), f] as const))("%s writes no colour and no inline style of its own", (_n, f) => {
    expect(code(f)).not.toMatch(/#[0-9a-f]{6}\b|rgba?\(/i);
  });

  it("🔴 the browser's own confirm() and alert() stay out of the shared parts", () => {
    for (const f of PARTS) expect(code(f), rel(f)).not.toMatch(/(^|[^.\w])(confirm|alert)\(/);
  });

  it("each icon belongs to one act", () => {
    const drawn = Object.values(ICONS);
    expect(new Set(drawn).size).toBe(drawn.length);
  });
});
