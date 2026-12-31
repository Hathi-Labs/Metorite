/**
 * AROH-8 (task 4947): the design refresh flag. Off by default, and with it
 * off no route is forced to light mode, so every screen renders as before.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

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

describe("the My Day refresh flag (task 7137)", () => {
  async function flags(mine: string, whole: string) {
    vi.stubEnv("NEXT_PUBLIC_MY_DAY_REFRESH", mine);
    vi.stubEnv("NEXT_PUBLIC_DESIGN_REFRESH", whole);
    vi.resetModules();
    const m = await import("./designRefresh");
    return [m.MY_DAY_REFRESH, m.DESIGN_REFRESH];
  }

  it("is on with either flag, and never turns the whole design on", async () => {
    expect(await flags("", "")).toEqual([false, false]);
    expect(await flags("1", "")).toEqual([true, false]);
    expect(await flags("", "1")).toEqual([true, true]);
    expect(await flags("true", "")).toEqual([false, false]);
  });

  it("is read by My Day alone", () => {
    const src = fileURLToPath(new URL("..", import.meta.url));
    const readers = (readdirSync(src, { recursive: true }) as string[])
      .filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f))
      .filter((f) => /MY_DAY_REFRESH\b/.test(readFileSync(join(src, f), "utf8").replace(/\/\*[\s\S]*?\*\/|\/\/.*/g, "")))
      .map((f) => relative(src, join(src, f)).split(sep).join("/"))
      .sort();
    expect(readers).toEqual(["lib/designRefresh.ts", "lib/shell/MyDayPage.tsx"]);
  });

  it("gives the page its palette with no `data-refresh` on <html>, and only there", () => {
    const css = readFileSync(new URL("../app/globals.css", import.meta.url), "utf8").replace(/\r\n/g, "\n");
    const block = css.match(/html:not\(\[data-refresh\]\) div\[data-design-refresh\] \{([^}]*)\}/)?.[1] ?? "";
    const base = css.match(/\nhtml\[data-refresh\] \{([^}]*--rf-canvas[^}]*)\}/)?.[1] ?? "";
    const names = (b: string) => [...b.matchAll(/(--rf-[a-z0-9-]+):/g)].map((m) => m[1]);
    // The sidebar tone is not here: the rail keeps the Metorite look.
    expect(names(block)).toEqual(names(base).filter((n) => n !== "--rf-sidebar"));
    expect(block).not.toMatch(/#[0-9a-f]{3,8}\b|\brgb|\bhsl/i);
    // The six lines of task 7095 take the values of the shared block.
    for (const n of ["--rf-card-line", "--rf-divider", "--rf-band", "--rf-track", "--rf-mail-line", "--rf-field-line"]) {
      const value = (b: string) => b.match(new RegExp(`${n}: ([^;]+);`))?.[1];
      expect(value(block), n).toBe(value(base));
    }
    // The band and the tiles lift from the pane, as the cards below them do.
    expect(block).toContain("--rf-card: var(--popover);");
    // The one Metorite picture is a pale sky: dark mode draws the plain card.
    expect(css).toContain("html:not([data-refresh]):not(.light) div[data-design-refresh] .rf-hero-picture {\n  display: none;");
    // Light mode keeps the picture, so the one-column band is for dark mode only.
    expect(css).toContain("html:not([data-refresh]):not(.light) div[data-design-refresh] .rf-hero {\n  grid-template-columns: minmax(0, 1fr);");
    expect(css).not.toContain("html:not([data-refresh]) div[data-design-refresh] .rf-hero");
  });
});
