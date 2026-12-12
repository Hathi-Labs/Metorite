/**
 * `/` is one page for every brand (AROH-11a, task 6219).
 *
 * Aroh is Metorite with a skin. An Aroh build draws the page that a Metorite
 * build draws, picked by the same flag (`NEXT_PUBLIC_MY_DAY`). The Aroh look
 * comes from the tokens of the brand layer, not from a second page.
 *
 * The runner is `environment: "node"`, so the page renders to a string, as
 * `myDayPage.test.ts` does. These tests render the page with each brand and
 * each flag value, and compare the strings.
 *
 * Mutation: add an `arohLook()` branch to `app/page.tsx` that returns another
 * page, and "an Aroh build draws the same markup" fails. Import a brand
 * helper there, and the source test fails.
 */
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { NO_ACCESS } from "@/lib/access";

const access = { features: ["tasks", "projects", "email", "approvals"] as string[], is_admin: true };

vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({
    access: { ...NO_ACCESS, authenticated: true, features: access.features, is_admin: access.is_admin },
    loading: false,
    stale: false,
    refresh: async () => {},
  }),
}));

vi.mock("next-auth/react", () => ({
  useSession: () => ({ data: { user: { name: "Asha Rao", email: "asha@example.com" } }, status: "authenticated" }),
}));

async function renderHome(brand: string | undefined, myDay: "" | "1"): Promise<string> {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_BRAND", brand ?? "");
  vi.stubEnv("NEXT_PUBLIC_MY_DAY", myDay);
  const { default: Home } = await import("@/app/page");
  return renderToStaticMarkup(createElement(Home));
}

// The page's import graph is large (`myDayPage.test.ts` has the numbers).
vi.setConfig({ testTimeout: 30_000 });

beforeAll(async () => {
  await import("@/app/page");
}, 60_000);

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("/ in an Aroh build", () => {
  it("is My Day with the flag on, and holds no Aroh Home", async () => {
    const html = await renderHome("aroh", "1");
    expect(html).toContain('data-testid="my-day"');
    expect(html).toContain('data-testid="needs-you"');
    expect(html).toContain('data-testid="today"');
    expect(html).not.toContain("aroh-home");
    expect(html).not.toContain("ah-banner");
  });

  it("is Welcome back with the flag off, and holds no Aroh Home", async () => {
    const html = await renderHome("aroh", "");
    expect(html).toContain("Welcome back");
    expect(html).toContain("Organisation");
    expect(html).not.toContain('data-testid="my-day"');
    expect(html).not.toContain("aroh-home");
    expect(html).not.toContain("ah-banner");
  });

  // The icon pack is skin: an Aroh build draws Phosphor glyphs, and a Metorite
  // build draws Lucide ones (`icons.tsx`). Every other byte is the same.
  const noGlyphs = (html: string) => html.replace(/<svg[\s\S]*?<\/svg>/g, "<svg/>");

  it.each(["", "1"] as const)("draws the same markup as a Metorite build, glyphs aside, with My Day %j", async (flag) => {
    const metorite = await renderHome(undefined, flag);
    const aroh = await renderHome("aroh", flag);
    expect(metorite.length).toBeGreaterThan(500);
    expect(noGlyphs(aroh)).toBe(noGlyphs(metorite));
  });
});

describe("/ in a Metorite build", () => {
  it.each([undefined, "", "metorite", "dewin"])("is the page it was, with BRAND=%j", async (raw) => {
    expect(await renderHome(raw, "")).toContain("Welcome back");
    expect(await renderHome(raw, "1")).toContain('data-testid="my-day"');
  });
});

describe("the seam of the page", () => {
  const page = readFileSync(new URL("../../app/page.tsx", import.meta.url), "utf8");
  const code = page.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

  it("reads no brand: the flag is the only switch", () => {
    expect(code).not.toMatch(/arohLook|NEXT_PUBLIC_BRAND|lib\/brand|\.key\s*===/);
    expect(code).toContain("myDayOn");
  });

  it("no longer holds an Aroh Home", () => {
    for (const rel of ["./ArohHome.tsx", "./arohHome.ts"]) {
      expect(() => readFileSync(new URL(rel, import.meta.url), "utf8"), rel).toThrow();
    }
    expect(code).not.toMatch(/ArohHome/);
  });
});
