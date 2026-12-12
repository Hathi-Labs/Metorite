/**
 * The Settings model that stays after AROH-11c (task 6221). An Aroh build
 * draws the Metorite Settings pages: `/settings` redirects to Appearance, and
 * no frame, left list or area page wraps them (Ishaan, task 6217, comments
 * 102a275b and 640cbed9). These checks fail on the wrong builds that look
 * right:
 *
 *   1. `/settings` drew a page of its own in some build, or lost its redirect.
 *   2. A layout, a frame or an area page came back around the Settings,
 *      Integrations or Approvals pages.
 *   3. The items of `settingsArea.ts` showed a pane that the member does not
 *      hold, or the order named a pane that is not live.
 *
 * The runner is `environment: "node"`, so the components render to a string.
 */
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ redirectedTo: null as string | null }));

vi.mock("next/navigation", () => ({
  redirect: (to: string) => {
    nav.redirectedTo = to;
    throw new Error(`NEXT_REDIRECT ${to}`);
  },
}));

import SettingsRoot from "@/app/settings/page";
import { LIVE_PANES, PANES, visibleSections } from "@/lib/nav";

import CardTile from "@/components/ui/CardTile";

import { roveKey, roveMoved, roveStep, roveStop } from "./rovingFocus";
import { SETTINGS_AREA_ORDER, SETTINGS_AREA_TEAM, inSettingsArea, settingsAreaItems } from "./settingsArea";

const SRC = fileURLToPath(new URL("../..", import.meta.url));
const read = (rel: string) => readFileSync(join(SRC, rel), "utf8");
/** Source with comments removed, so prose about a rule does not break it. */
const code = (text: string) =>
  text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(?<![:"'/\\])\/\/[^\n]*/g, "");

const ALL = PANES.map((p) => p.feature).filter((f): f is string => !!f);
const hrefs = (features: string[] | null, admin: boolean, preview = false) =>
  settingsAreaItems(visibleSections(features, admin, preview)).map((p) => p.href);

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
      "app/settings/layout.tsx",
      "app/integrations/layout.tsx",
      "app/approvals/layout.tsx",
    ]) {
      expect(existsSync(join(SRC, rel)), rel).toBe(false);
    }
  });

  it("the model reads no brand and imports nothing from shellNav", () => {
    const model = code(read("lib/shell/settingsArea.ts"));
    expect(model).not.toMatch(/lib\/brand["']|arohLook|NEXT_PUBLIC_BRAND|data-brand/);
    expect(model).not.toMatch(/shellNav/);
  });
});

describe("the items are the held admin panes, in the order of §8.4", () => {
  it("the order names live panes of the admin team only", () => {
    const live = new Map(LIVE_PANES.map((p) => [p.href, p]));
    for (const href of SETTINGS_AREA_ORDER) {
      expect(live.get(href)?.team, href).toBe(SETTINGS_AREA_TEAM);
    }
  });

  it("the order holds every live admin pane, so none falls to the end by accident", () => {
    const liveAdmin = LIVE_PANES.filter((p) => p.team === SETTINGS_AREA_TEAM).map((p) => p.href);
    expect([...SETTINGS_AREA_ORDER].sort()).toEqual(liveAdmin.sort());
  });

  it("a fully granted admin gets Organisation, Appearance, Integrations, Approvals", () => {
    expect(hrefs(ALL, true)).toEqual(["/settings/organization", "/settings/appearance", "/integrations", "/approvals"]);
  });

  it("a member with no grant gets Appearance and Integrations, which no grant gates", () => {
    expect(hrefs([], false)).toEqual(["/settings/appearance", "/integrations"]);
  });

  it("an approver who is no admin gets Approvals and not Organisation", () => {
    expect(hrefs(["approvals"], false)).toEqual(["/settings/appearance", "/integrations", "/approvals"]);
  });

  it("an admin with no approvals grant gets Organisation and not Approvals", () => {
    expect(hrefs([], true)).toEqual(["/settings/organization", "/settings/appearance", "/integrations"]);
  });

  it("an unresolved member gets nothing", () => {
    expect(hrefs(null, true)).toEqual([]);
  });

  it("never holds a pane that visibleSections did not give, and drops no admin pane it gave", () => {
    for (const [features, admin, preview] of [
      [ALL, true, true],
      [ALL, false, true],
      [[], true, false],
      [["approvals", "agents"], false, true],
    ] as const) {
      const given = visibleSections([...features], admin, preview)
        .flatMap((s) => s.items)
        .filter((p) => p.team === SETTINGS_AREA_TEAM)
        .map((p) => p.href);
      expect(hrefs([...features], admin, preview).sort()).toEqual(given.sort());
    }
  });

  it("a preview pane follows the four, in nav order", () => {
    const got = hrefs(ALL, true, true);
    expect(got.slice(0, 4)).toEqual([...SETTINGS_AREA_ORDER]);
    expect(got.slice(4)).toEqual(["/agents", "/observability"]);
  });
});

describe("where a path is in the area", () => {
  it("inSettingsArea holds /settings, each Settings page and each item, and no look-alike", () => {
    for (const path of ["/settings", "/settings/appearance", "/settings/groups", "/integrations", "/approvals", "/approvals/x"]) {
      expect(inSettingsArea(path), path).toBe(true);
    }
    for (const path of ["/", "/projects", "/settingsx", "/integrationsx", "/people/access", ""]) {
      expect(inSettingsArea(path), path).toBe(false);
    }
    expect(inSettingsArea(null)).toBe(false);
  });
});

describe("one roving-tabindex list (aroh_look.md §6a, decision 23)", () => {
  it("the arrows move, Home and End jump, the ends hold, and Tab leaves", () => {
    expect(roveStep("ArrowDown", 0, 4)).toBe(1);
    expect(roveStep("ArrowDown", 3, 4)).toBe(3);
    expect(roveStep("ArrowUp", 2, 4)).toBe(1);
    expect(roveStep("ArrowUp", 0, 4)).toBe(0);
    expect(roveStep("Home", 2, 4)).toBe(0);
    expect(roveStep("End", 1, 4)).toBe(3);
    for (const key of ["Tab", "Enter", " ", "ArrowLeft", "ArrowRight", "a"]) expect(roveStep(key, 1, 4), key).toBeNull();
    expect(roveStep("ArrowDown", -1, 4)).toBeNull();
    expect(roveStep("ArrowDown", 4, 4)).toBeNull();
    expect(roveStep("Home", 0, 0)).toBeNull();
  });

  it("the stop is the row with the focus last, then the open row, then the first row", () => {
    expect(roveStop(4, 2, null)).toBe(2);
    expect(roveStop(4, 2, 3)).toBe(3);
    expect(roveStop(4, null, null)).toBe(0);
    expect(roveStop(4, 9, null)).toBe(0);
    expect(roveStop(2, 1, 5)).toBe(1);
    expect(roveStop(0, null, null)).toBe(-1);
  });

  it("a key with a modifier, and a key from an element that is not a row, do nothing", () => {
    expect(roveKey({ key: "ArrowDown" }, 0, 4)).toBe(1);
    for (const mod of ["altKey", "ctrlKey", "metaKey", "shiftKey"] as const) {
      expect(roveKey({ key: "ArrowDown", [mod]: true }, 0, 4), mod).toBeNull();
      expect(roveKey({ key: "Home", [mod]: true }, 2, 4), mod).toBeNull();
    }
    expect(roveKey({ key: "ArrowDown" }, -1, 4)).toBeNull();
    expect(roveKey({ key: "End" }, -1, 4)).toBeNull();
  });

  it("the row with the focus last counts only while the open row is the same", () => {
    expect(roveMoved(null, 1)).toBeNull();
    expect(roveMoved({ at: 3, preferred: 1 }, 1)).toBe(3);
    expect(roveMoved({ at: 3, preferred: 1 }, 2)).toBeNull();
    expect(roveMoved({ at: 3, preferred: null }, null)).toBe(3);
    expect(roveMoved({ at: 3, preferred: null }, 0)).toBeNull();
  });
});

describe("the row shape leaves the one place tile as it was", () => {
  const tile = (props: Record<string, unknown>) =>
    renderToStaticMarkup(createElement(CardTile, { href: "/x", title: "Name", line: "One line", icon: "Plug", ...props }));

  it("a tile with no shape keeps its markup, class for class", () => {
    const html = tile({});
    expect(html).toContain('data-card-tile=""');
    expect(html).toContain(
      'class="cc-link flex min-w-0 flex-col gap-1.5 rounded-xl border border-border bg-card p-3 hover:border-primary/40 hover:bg-muted/40 tech-transition glass:rounded-[10px] glass:border-transparent glass:bg-secondary"',
    );
    expect(html).not.toContain("bg-primary/10");
    expect(tile({ shape: "stack" })).toBe(html);
  });

  it("the glyph of a row sits on the neutral tile of the look, with no tint of the accent (decision 20)", () => {
    const html = tile({ shape: "row" });
    expect(html).toContain('class="aroh-icon-tile h-9 w-9 shrink-0"');
    expect(html).not.toMatch(/bg-primary|text-primary/);
    expect(tile({})).not.toContain("aroh-icon-tile");
  });

  it("the row is still one link, on the same surface", () => {
    const html = tile({ shape: "row" });
    expect(html.match(/<a /g)).toHaveLength(1);
    expect(html).toContain("glass:rounded-[10px] glass:border-transparent glass:bg-secondary");
    expect(read("components/ui/CardTile.tsx").match(/glass:rounded-\[10px\]/g)).toHaveLength(1);
  });
});
