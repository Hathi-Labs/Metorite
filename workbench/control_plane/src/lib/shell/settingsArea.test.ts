/**
 * Settings after AROH-11c (task 6221). An Aroh build draws the Metorite
 * Settings pages: `/settings` redirects to Appearance, and
 * no frame, left list or area page wraps them (Ishaan, task 6217, comments
 * 102a275b and 640cbed9). These checks fail on the wrong builds that look
 * right:
 *
 *   1. `/settings` drew a page of its own in some build, or lost its redirect.
 *   2. A layout, a frame or an area page came back around the Settings,
 *      Integrations or Approvals pages.
 *   3. A file read the retired model (`settingsArea.ts`), the roving helper
 *      of its left list, or the row shape of the place tile.
 */
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { afterEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ redirectedTo: null as string | null }));

vi.mock("next/navigation", () => ({
  redirect: (to: string) => {
    nav.redirectedTo = to;
    throw new Error(`NEXT_REDIRECT ${to}`);
  },
}));

import SettingsRoot from "@/app/settings/page";

const SRC = fileURLToPath(new URL("../..", import.meta.url));
const read = (rel: string) => readFileSync(join(SRC, rel), "utf8");
/** Source with comments removed, so prose about a rule does not break it. */
const code = (text: string) =>
  text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(?<![:"'/\\])\/\/[^\n]*/g, "");

afterEach(() => {
  vi.unstubAllEnvs();
  nav.redirectedTo = null;
});

describe("an Aroh build draws the Metorite Settings pages (AROH-11c)", () => {
  it.each([undefined, "metorite", "aroh"])("/settings redirects to Appearance with NEXT_PUBLIC_BRAND=%s", (brand) => {
    if (brand !== undefined) vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
    expect(() => SettingsRoot()).toThrow("NEXT_REDIRECT /settings/appearance");
    expect(nav.redirectedTo).toBe("/settings/appearance");
  });

  it("/settings reads no brand", () => {
    expect(code(read("app/settings/page.tsx"))).not.toMatch(/lib\/brand["']|arohLook|NEXT_PUBLIC_BRAND|SettingsAreaHome/);
  });

  it("no frame, area page or area layout wraps the Settings, Integrations or Approvals pages", () => {
    for (const rel of [
      "lib/shell/SettingsAreaFrame.tsx",
      "lib/shell/SettingsAreaHome.tsx",
      "lib/shell/useSettingsArea.ts",
      "lib/shell/settingsArea.ts",
      "lib/shell/rovingFocus.ts",
      "app/settings/layout.tsx",
      "app/integrations/layout.tsx",
      "app/approvals/layout.tsx",
    ]) {
      expect(existsSync(join(SRC, rel)), rel).toBe(false);
    }
  });

  it("no production file reads the retired Settings area model", () => {
    for (const rel of ["components/Sidebar.tsx", "components/AppShell.tsx", "lib/shell/shellNav.ts", "components/ui/CardTile.tsx"]) {
      expect(code(read(rel)), rel).not.toMatch(/settingsArea|SETTINGS_AREA|rovingFocus|useRovingRows|useRovingFocus/);
    }
  });

  it("the place tile has one shape again: the area page was its only row caller", () => {
    const tile = code(read("components/ui/CardTile.tsx"));
    expect(tile).not.toMatch(/shape|aroh-icon-tile|ChevronRight/);
  });
});
