// A row of form fields lines its inputs up, whatever hangs under them.
//
// 🔴 **Owner report, 2026-09-22:** *"the text input sections are horrible UI,
// nothing is properly aligned"*, about the credit-price editor.
//
// Seen in the browser, finally. `.formrow` carried `align-items: flex-end`,
// which aligns the BOTTOM EDGES of its children. "One dollar is ₹" has a
// `.field-hint` under its input and "One credit is ₹" does not, so the taller
// field floated its input UP by the height of that hint while the other kept
// its input at the bottom. Two halves of one control, on two different lines.
//
// ⚠️ This is a CSS fact, so the fence reads the stylesheet. The rendered
// result is proved by the visual rig, which is the only thing that can see it
// — but a rule this easy to "tidy" back needs a test that fails in CI.

import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "..");
const CSS = readFileSync(join(SRC, "app", "globals.css"), "utf8");

/** The body of the first rule whose selector matches.
 *
 * ⚠️ `selector` is a REGEX fragment, already escaped by its caller — the dot
 * in `.formrow` has to be `\.` or it matches `xformrow` too. Escaping again
 * here turns `\.` into `\\.`, which matches a literal backslash and finds
 * nothing. */
function rule(selector: string): string {
  const re = new RegExp(`(?:^|\\n)\\s*${selector}\\s*\\{([^}]*)\\}`);
  const m = re.exec(CSS);
  expect(m, `no rule for ${selector}`).not.toBe(null);
  return m![1];
}

describe(".formrow aligns its inputs", () => {
  it("🔴 never bottom-aligns, which is what split the two inputs", () => {
    const body = rule("\\.formrow");
    expect(
      body,
      "align-items: flex-end aligns the bottom EDGES, so a field carrying a " +
        ".field-hint floats its input up by the height of that hint",
    ).not.toContain("flex-end");
  });

  it("uses a grid with a row for the label, the input and the hint", () => {
    const body = rule("\\.formrow");
    expect(body).toContain("display: grid");
    // Three named rows are what every field shares, so each part lines up
    // with the same part of its neighbour.
    expect(body).toMatch(/grid-template-rows:\s*auto auto auto/);
  });

  it("⚠️ every field spans all three rows through subgrid", () => {
    // Without this each field is its own grid and the alignment is a
    // coincidence of equal label heights, which a two-line label breaks.
    const body = rule("\\.formrow \\.field");
    expect(body).toContain("subgrid");
    expect(body).toMatch(/grid-row:\s*span 3/);
  });

  it("⚠️ degrades to `start`, never back to `flex-end`", () => {
    // A browser without subgrid still has to be readable. `start` misaligns a
    // wrapped label and never misaligns a hint, so it is the right wrong
    // answer. Falling back to the original bug is not.
    expect(CSS).toContain("@supports not (grid-template-rows: subgrid)");
    const body = rule("\\.formrow");
    expect(body).toMatch(/align-items:\s*start/);
  });
});

describe("the price boxes say what unit to type", () => {
  const DRAWER = readFileSync(join(SRC, "app", "ai", "TierDrawer.tsx"), "utf8");

  it("🔴 names the unit: credits, for each million tokens", () => {
    // They once read "Input, per 1M". Per 1M of what, and in which unit?
    expect(DRAWER).toContain("`${LABEL[k]}, credits`");
    expect(DRAWER).toContain('"1M tokens"');
  });

  it("🔴 says what each token box is, and that a blank cached box is not zero", () => {
    // "I do not know what cached input is." A blank box once billed nothing
    // for most of a chat.
    expect(DRAWER).toContain("What the customer sends");
    expect(DRAWER).toContain("What the AI writes");
    expect(DRAWER).toContain("Most of a chat is this.");
    expect(DRAWER).toContain("Blank is not zero");
  });
});

describe("the AI pages name the rank, and no window", () => {
  it("🔴 no surface asks for an elevated admin session", () => {
    // D72 turned elevation off, and the button left the surface. The Console
    // checks the rank, `admin`. A text that asks for a window sends a person to
    // look for a control that is not there.
    const dir = join(SRC, "app", "ai");
    const files = (readdirSync(dir, { recursive: true }) as string[]).filter((f) => f.endsWith(".tsx"));
    expect(files.length).toBeGreaterThan(8);
    for (const f of files) expect(readFileSync(join(dir, f), "utf8"), f).not.toMatch(/elevat/i);
    for (const f of ["tierSave.ts", "tierTable.ts", "modelTable.ts", "modelForm.ts", "golive.ts"]) {
      expect(readFileSync(join(SRC, "lib", f), "utf8"), f).not.toMatch(/elevat/i);
    }
  });
});
