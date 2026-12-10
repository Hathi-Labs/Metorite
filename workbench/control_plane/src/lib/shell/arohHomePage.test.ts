/**
 * `/` in an Aroh build is the Aroh Home (AROH-10e, task 6049, `aroh_look.md`
 * §8.2). In a Metorite build it is what it was.
 *
 * The runner is `environment: "node"`, so the page renders to a string, as
 * `myDayPage.test.ts` does. The reads have not answered, so each card shows
 * its skeleton, and the tests assert the frame and the order.
 *
 * Mutation: make `Home` return `<ArohHome />` always, and "a Metorite build"
 * fails. Take the brand branch out of `app/page.tsx`, and the Aroh tests
 * fail. Draw the Admin section, and "holds no Admin section" fails.
 */
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { NO_ACCESS } from "@/lib/access";
import { NAV_SECTIONS } from "@/lib/nav";

const EVERY_FEATURE = [...new Set(NAV_SECTIONS.flatMap((s) => s.items.map((p) => p.feature ?? "")).filter(Boolean))];

const access = { features: EVERY_FEATURE as string[], is_admin: true };
const session = { name: "Asha Rao" as string | null };

vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({
    access: { ...NO_ACCESS, authenticated: true, features: access.features, is_admin: access.is_admin },
    loading: false,
    stale: false,
    refresh: async () => {},
  }),
}));

vi.mock("next-auth/react", () => ({
  useSession: () => ({ data: { user: { name: session.name, email: "asha@example.com" } } }),
}));

async function renderHome(brand: string | undefined): Promise<string> {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_BRAND", brand ?? "");
  const { default: Home } = await import("@/app/page");
  return renderToStaticMarkup(createElement(Home));
}

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf8");

// The page's import graph is large (`myDayPage.test.ts` has the numbers).
vi.setConfig({ testTimeout: 30_000 });

beforeAll(async () => {
  await import("@/app/page");
}, 60_000);

afterEach(() => {
  vi.unstubAllEnvs();
  access.features = EVERY_FEATURE;
  access.is_admin = true;
  session.name = "Asha Rao";
});

describe("/ in an Aroh build", () => {
  it("draws the banner: Welcome back, the first name, the line and one h1", async () => {
    const html = await renderHome("aroh");
    expect(html).toContain('data-testid="aroh-home"');
    expect(html).toMatch(/<h1 class="ah-banner-title"><span class="ah-banner-hello">Welcome back,<\/span><span class="ah-banner-name">Asha<\/span><\/h1>/);
    expect(html).toContain("Your personal apps, your team&#x27;s work, and the agents doing it.");
    expect(html).toContain('class="ah-banner-rule"');
    expect(html.match(/<h1[\s>]/g)?.length).toBe(1);
    // The waves are decoration: hidden from a screen reader.
    expect(html).toMatch(/<div class="ah-banner-waves" aria-hidden="true">/);
  });

  it("says Welcome back with no comma when the session has no name", async () => {
    session.name = null;
    const html = await renderHome("aroh");
    expect(html).toContain('<span class="ah-banner-hello">Welcome back</span></h1>');
  });

  it("puts Needs you first, then Personal Center, Apps and AI Studio", async () => {
    const html = await renderHome("aroh");
    const at = (mark: string) => {
      const i = html.indexOf(mark);
      expect(i, mark).toBeGreaterThan(-1);
      return i;
    };
    const order = [
      at('data-testid="aroh-banner"'),
      at('data-testid="aroh-needs"'),
      at('data-launcher="personal"'),
      at('data-launcher="apps"'),
      at('data-launcher="ai-studio"'),
    ];
    expect(order).toEqual([...order].sort((a, b) => a - b));
    // The work cards: what waits, today, and the agents.
    expect(html).toContain('data-testid="needs-you"');
    expect(html).toContain('data-testid="today"');
    expect(html).toContain('data-testid="aroh-agents"');
  });

  it("holds no Admin section, for an org admin too (decision 4)", async () => {
    const html = await renderHome("aroh");
    expect(html).not.toContain('data-launcher="admin"');
    for (const pane of NAV_SECTIONS.find((s) => s.id === "admin")!.items) {
      expect(html, pane.label).not.toContain(`data-app-card="${pane.href}"`);
    }
  });

  it("draws one card for each app the member holds, and none for the rest", async () => {
    access.features = ["email"];
    access.is_admin = false;
    const html = await renderHome("aroh");
    expect(html).toContain('data-app-card="/email"');
    expect(html).not.toContain('data-app-card="/projects"');
    // No lens, so no Today card. The mail source keeps the needs card.
    expect(html).not.toContain('data-testid="today"');
    expect(html).toContain('data-testid="needs-you"');
  });

  it("never says the word of the reference pictures", async () => {
    const html = await renderHome("aroh");
    expect(html).not.toMatch(/devin/i);
    for (const rel of ["./ArohHome.tsx", "./arohHome.ts"]) expect(read(rel)).not.toMatch(/devin/i);
  });
});

describe("/ in a Metorite build", () => {
  it.each([undefined, "", "metorite", "dewin"])("is not the Aroh Home with BRAND=%j", async (raw) => {
    const html = await renderHome(raw);
    expect(html).not.toContain("ah-home");
    expect(html).not.toContain("ah-banner");
    expect(html).toContain("Welcome back");
    // The grid of the Metorite page still lists Admin for an org admin.
    expect(html).toContain("Organisation");
  });
});

describe("the seams of the Aroh Home", () => {
  const page = read("../../app/page.tsx");
  const home = read("./ArohHome.tsx");
  const css = read("../../app/globals.css");
  const start = css.indexOf("THE AROH HOME (AROH-10e");
  const end = css.indexOf("/* The capture box keeps its field and buttons.");
  const section = css.slice(start, end);

  it("reads the brand once, from the one helper", () => {
    expect(page).toContain('import { brand } from "@/lib/brand";');
    expect(page).toContain('brand().key === "aroh"');
    // The Home itself makes no second brand check: it imports no brand helper.
    expect(home).not.toMatch(/NEXT_PUBLIC_BRAND|from "@\/lib\/brand/);
  });

  it("adds no fetch and no store: every read is a shared hook", () => {
    expect(home).not.toMatch(/\bfetch\(|localStorage|sessionStorage/);
    for (const hook of ["useNeedsYou", "useTodayItems", "useActivityRows", "visibleSections"]) {
      expect(home, hook).toContain(hook);
    }
  });

  it("writes no colour in its CSS section: tokens and mixes only", () => {
    expect(start).toBeGreaterThan(-1);
    expect(end).toBeGreaterThan(start);
    // `#000` is the opaque stop of a mask, not a paint.
    const literals = section.replace(/#000\b/g, "").match(/#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab)\(/gi);
    expect(literals).toBeNull();
    expect(section).not.toMatch(/data-brand/);
  });

  it("runs every animation and every lift only for a member with no motion preference", () => {
    const calm = section.slice(section.indexOf("@media (prefers-reduced-motion: no-preference)"));
    const before = section.slice(0, section.indexOf("@media (prefers-reduced-motion: no-preference)"));
    expect(before.replace(/@keyframes[\s\S]*$/, "")).not.toMatch(/(?<![\w-])(?:animation|transition)\s*:/);
    for (const name of ["ah-drift-a", "ah-drift-b", "ah-drift-c", "ah-fade-in"]) expect(calm).toContain(name);
    // Calm: each wave loop is 20 s or more.
    for (const m of calm.matchAll(/ah-drift-[abc] (\d+)s/g)) expect(Number(m[1])).toBeGreaterThanOrEqual(20);
  });
});
