// Each money word has one meaning on every page (D94).

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

describe("the customer money panels", () => {
  const src = ["page.tsx", "Overview.tsx"]
    .map((f) => readFileSync(join(__dirname, "..", "app", "customers", "[slug]", f), "utf-8"))
    .join("\n");

  it("no longer print the ambiguous labels", () => {
    expect(src).not.toMatch(/Our cost|Cost to us|marginLabel\(/);
  });

  it("use the words of D94", () => {
    for (const w of ["We charged", "AI cost", "Profit", "Margin", "Given away"]) expect(src, w).toContain(w);
    // The table leaves seats out, so it must NOT borrow "We charged", whose
    // meaning includes seats (review, S1+S2).
    expect(src).toContain('label: "Charged for AI"');
    expect(src).not.toContain('label: "We charged"');
  });
});
