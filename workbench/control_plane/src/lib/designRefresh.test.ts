/**
 * AROH-8 (task 4947): the design refresh flag. Off by default, and with it
 * off no route is forced to light mode, so every screen renders as before.
 */
import { readFileSync } from "node:fs";

import { afterEach, describe, expect, it, vi } from "vitest";

import { arohLook } from "./brand";
import { DESIGN_REFRESH, onboardingFrameOn, refreshForcesLight } from "./designRefresh";

// A failed test must not leave its brand stub for the next test.
afterEach(() => {
  vi.unstubAllEnvs();
});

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

  it("with the default brand and the flag off, onboarding keeps the classic card", () => {
    expect(arohLook()).toBe(false);
    expect(onboardingFrameOn()).toBe(false);
  });

  it("an Aroh build forces no route to light: its onboarding has a dark form", () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    // AROH-11d (task 6222): the flag alone draws the frame, for both brands.
    // An Aroh build with the flag off keeps the classic card, as Metorite does.
    expect(arohLook()).toBe(true);
    expect(onboardingFrameOn()).toBe(false);
    for (const p of ["/signin", "/signin/code", "/signup"]) expect(refreshForcesLight(p)).toBe(false);
    vi.unstubAllEnvs();
  });

  it("each onboarding screen keeps its classic markup behind the flag", () => {
    // The refresh branch returns early; the classic return stays below it.
    for (const f of ["../app/signin/SignInForm.tsx", "../app/signin/code/CodeForm.tsx", "../app/signup/SignUpForm.tsx", "../components/onboarding/NoMembership.tsx"]) {
      const src = readFileSync(new URL(f, import.meta.url), "utf8");
      // The gate is `onboardingFrameOn()`, the flag alone (AROH-11d, task
      // 6222). The sign-up form reads it once, as `frame`.
      const gate = Math.max(src.indexOf("if (onboardingFrameOn())"), src.indexOf("if (frame) {\n    return ("));
      expect(gate, f).toBeGreaterThan(-1);
      expect(src.indexOf("return (", gate + 1), f).toBeGreaterThan(gate);
    }
  });

  it("reads the flag alone, and never the brand (AROH-11d, task 6222)", () => {
    const src = readFileSync(new URL("./designRefresh.ts", import.meta.url), "utf8");
    expect(src).toMatch(/export function onboardingFrameOn\(\): boolean \{\s+return DESIGN_REFRESH;\s+\}/);
  });
});
