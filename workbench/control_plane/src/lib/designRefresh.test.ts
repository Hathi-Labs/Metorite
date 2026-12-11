/**
 * AROH-8 (task 4947): the design refresh flag. Off by default, and with it
 * off no route is forced to light mode, so every screen renders as before.
 */
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { DESIGN_REFRESH, refreshForcesLight } from "./designRefresh";

describe("the design refresh flag", () => {
  it("is off when NEXT_PUBLIC_DESIGN_REFRESH is unset", () => {
    expect(process.env.NEXT_PUBLIC_DESIGN_REFRESH).toBeUndefined();
    expect(DESIGN_REFRESH).toBe(false);
  });

  it("forces no route to light mode with the flag off", () => {
    for (const p of ["/signin", "/signin/code", "/signup", "/", null]) {
      expect(refreshForcesLight(p, false)).toBe(false);
    }
  });

  it("forces only the signed-out onboarding routes with the flag on", () => {
    expect(refreshForcesLight("/signin", true)).toBe(true);
    expect(refreshForcesLight("/signin/code", true)).toBe(true);
    expect(refreshForcesLight("/signup", true)).toBe(true);
    for (const p of ["/", "/signinx", "/settings", "/my-day"]) expect(refreshForcesLight(p, true)).toBe(false);
  });

  it("each onboarding screen keeps its classic markup behind the flag", () => {
    // The refresh branch returns early; the classic return stays below it.
    for (const f of ["../app/signin/SignInForm.tsx", "../app/signin/code/CodeForm.tsx", "../app/signup/SignUpForm.tsx", "../components/onboarding/NoMembership.tsx"]) {
      const src = readFileSync(new URL(f, import.meta.url), "utf8");
      const gate = src.indexOf("if (DESIGN_REFRESH)");
      expect(gate, f).toBeGreaterThan(-1);
      expect(src.indexOf("return (", gate + 1), f).toBeGreaterThan(gate);
    }
  });
});
