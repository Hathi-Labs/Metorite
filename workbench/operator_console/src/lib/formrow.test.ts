// The price boxes name their unit, and no text of the AI pages names a window.

import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "..");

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
