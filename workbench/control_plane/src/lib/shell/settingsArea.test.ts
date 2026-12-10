/**
 * The Settings area of the Aroh look (AROH-10g, task 6051, `aroh_look.md`
 * §8.4). These checks fail on the wrong builds that look right:
 *
 *   1. A Metorite build changed: the frame drew something, or `/settings`
 *      lost its redirect.
 *   2. The list showed an item to a member who does not hold it, or dropped
 *      one from a member who does. The list has no gate of its own: it reads
 *      `visibleSections()`.
 *   3. The order left §8.4, or the order named a pane that is not live.
 *   4. The area drew a gradient, a second `<h1>` or a hand-made rail row.
 *   5. A second brand check appeared beside `settingsAreaOn`.
 *
 * The runner is `environment: "node"`, so the components render to a string.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { NO_ACCESS, type Access } from "@/lib/access";

const view = vi.hoisted(() => ({
  pathname: "/settings" as string,
  isMobile: false,
  access: null as unknown,
  loading: false,
}));

vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({ access: view.access, loading: view.loading, stale: false, refresh: async () => {} }),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => view.pathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("@/components/ViewModeProvider", () => ({
  useViewMode: () => ({ isMobile: view.isMobile, isNarrow: view.isMobile, forceDesktop: false, toggleView: () => {} }),
}));

import { brandFor } from "@/lib/brand";
import { LIVE_PANES, PANES, visibleSections } from "@/lib/nav";

import SettingsAreaFrame from "./SettingsAreaFrame";
import SettingsAreaHome from "./SettingsAreaHome";
import {
  SETTINGS_AREA_HREF,
  SETTINGS_AREA_ORDER,
  SETTINGS_AREA_TEAM,
  SETTINGS_SUB_PAGES,
  inSettingsArea,
  isSettingsAreaHome,
  settingsAreaItemFor,
  settingsAreaItems,
  settingsAreaOn,
} from "./settingsArea";

const SRC = fileURLToPath(new URL("../..", import.meta.url));
const read = (rel: string) => readFileSync(join(SRC, rel), "utf8");
/** Source with comments removed, so prose about a rule does not break it. */
const code = (text: string) =>
  text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(?<![:"'/\\])\/\/[^\n]*/g, "");

const ALL = PANES.map((p) => p.feature).filter((f): f is string => !!f);
const hrefs = (features: string[] | null, admin: boolean, preview = false) =>
  settingsAreaItems(visibleSections(features, admin, preview)).map((p) => p.href);

const member = (features: string[], admin: boolean): Access => ({
  ...NO_ACCESS,
  authenticated: true,
  email: "asha@example.com",
  organization: { id: "org1", slug: "acme", display_name: "Acme" },
  features,
  is_admin: admin,
});

function as(access: Access, pathname: string, isMobile = false): void {
  view.access = access;
  view.pathname = pathname;
  view.isMobile = isMobile;
  view.loading = false;
}

const PAGE = createElement("p", { "data-page": "" }, "the page");
const frame = () => renderToStaticMarkup(createElement(SettingsAreaFrame, null, PAGE));

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("only an Aroh build has the Settings area", () => {
  it("is off for Metorite, for no value and for a typo, and on for aroh", () => {
    expect(settingsAreaOn(brandFor(undefined))).toBe(false);
    expect(settingsAreaOn(brandFor("metorite"))).toBe(false);
    expect(settingsAreaOn(brandFor("arohh"))).toBe(false);
    expect(settingsAreaOn(brandFor("aroh"))).toBe(true);
  });

  it("a Metorite build draws the page alone, with no element of the frame", () => {
    as(member(ALL, true), "/settings/organization");
    expect(frame()).toBe(renderToStaticMarkup(PAGE));
    vi.stubEnv("NEXT_PUBLIC_BRAND", "metorite");
    expect(frame()).toBe(renderToStaticMarkup(PAGE));
  });

  it("/settings keeps its redirect, behind the one switch", () => {
    const page = code(read("app/settings/page.tsx"));
    expect(page).toContain('redirect("/settings/appearance")');
    expect(page).toMatch(/if \(settingsAreaOn\(\)\) return <SettingsAreaHome \/>;/);
    expect(page.indexOf("settingsAreaOn()")).toBeLessThan(page.indexOf("redirect("));
  });

  it("no file of the area reads the brand beside settingsAreaOn", () => {
    for (const rel of [
      "lib/shell/SettingsAreaFrame.tsx",
      "lib/shell/SettingsAreaHome.tsx",
      "app/settings/page.tsx",
      "app/settings/layout.tsx",
      "app/integrations/layout.tsx",
      "app/approvals/layout.tsx",
    ]) {
      expect(code(read(rel)), rel).not.toMatch(/lib\/brand["']|NEXT_PUBLIC_BRAND|data-brand/);
    }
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
  const items = settingsAreaItems(visibleSections(ALL, true));

  it("marks the item whose route holds the path", () => {
    expect(settingsAreaItemFor("/settings/organization", items)?.href).toBe("/settings/organization");
    expect(settingsAreaItemFor("/integrations/anything", items)?.href).toBe("/integrations");
    expect(settingsAreaItemFor("/approvals", items)?.href).toBe("/approvals");
  });

  it("marks the owner of a sub-page", () => {
    expect(settingsAreaItemFor("/settings/groups", items)?.href).toBe("/settings/organization");
    expect(settingsAreaItemFor("/settings/members/asha@example.com", items)?.href).toBe("/settings/organization");
    expect(settingsAreaItemFor("/settings/assistant", items)?.href).toBe("/settings/appearance");
  });

  it("each sub-page names an item of the order, and is a real route", () => {
    for (const [sub, owner] of Object.entries(SETTINGS_SUB_PAGES)) {
      expect(SETTINGS_AREA_ORDER, sub).toContain(owner);
      expect(() => read(`app${sub}/page.tsx`), sub).not.toThrow();
    }
  });

  it("marks nothing on the area page, on another app, or for an item the member lacks", () => {
    expect(settingsAreaItemFor(SETTINGS_AREA_HREF, items)).toBeNull();
    expect(settingsAreaItemFor("/projects", items)).toBeNull();
    expect(settingsAreaItemFor(null, items)).toBeNull();
    const plain = settingsAreaItems(visibleSections([], false));
    expect(settingsAreaItemFor("/settings/agents", plain)).toBeNull();
    expect(settingsAreaItemFor("/settings/organization", plain)).toBeNull();
  });

  it("inSettingsArea holds the area page, each sub-page and each item, and no look-alike", () => {
    for (const path of ["/settings", "/settings/appearance", "/settings/groups", "/integrations", "/approvals", "/approvals/x"]) {
      expect(inSettingsArea(path), path).toBe(true);
    }
    for (const path of ["/", "/projects", "/settingsx", "/integrationsx", "/people/access", ""]) {
      expect(inSettingsArea(path), path).toBe(false);
    }
    expect(inSettingsArea(null)).toBe(false);
    expect(isSettingsAreaHome("/settings")).toBe(true);
    expect(isSettingsAreaHome("/settings/appearance")).toBe(false);
  });
});

describe("the frame of an Aroh build", () => {
  const aroh = () => vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
  const labels = (html: string) => [...html.matchAll(/data-rail-label[^>]*>(?:<[^>]+>)*([^<]+)/g)].map((m) => m[1]);

  it("draws one left list beside the page, in order, and marks the open item", () => {
    aroh();
    as(member(ALL, true), "/settings/roles");
    const html = frame();
    expect(html).toContain('data-settings-area="desktop"');
    expect(html.match(/<nav /g)).toHaveLength(1);
    expect(html).toContain('aria-label="Settings"');
    expect(labels(html)).toEqual(["Organisation", "Appearance", "Integrations", "Approvals"]);
    expect(html.match(/aria-current="page"/g)).toHaveLength(1);
    expect(html).toContain(renderToStaticMarkup(PAGE));
  });

  it("shows a member only the items they hold", () => {
    aroh();
    as(member([], false), "/settings/appearance");
    expect(labels(frame())).toEqual(["Appearance", "Integrations"]);
  });

  it("marks no item on the area page", () => {
    aroh();
    as(member(ALL, true), "/settings");
    expect(frame()).not.toContain('aria-current="page"');
  });

  it("draws no title of its own: the page keeps the one h1", () => {
    aroh();
    as(member(ALL, true), "/approvals");
    expect(frame()).not.toMatch(/<h[1-6][\s>]/);
  });

  it("on a phone it has no list, and one row back to the area page", () => {
    aroh();
    as(member(ALL, true), "/integrations", true);
    const html = frame();
    expect(html).toContain('data-settings-area="phone"');
    expect(html).not.toContain("<nav ");
    expect(html.match(/data-settings-back/g)).toHaveLength(1);
    expect(html).toMatch(/<a [^>]*href="\/settings"/);
    expect(html).toContain(renderToStaticMarkup(PAGE));
  });

  it("on a phone the area page gets no row back to itself", () => {
    aroh();
    as(member(ALL, true), "/settings", true);
    expect(frame()).not.toContain("data-settings-back");
  });
});

describe("the area page", () => {
  const tiles = (html: string) => [...html.matchAll(/<a [^>]*href="([^"]+)"[^>]*data-card-tile|<a [^>]*data-card-tile[^>]*href="([^"]+)"/g)].map(
    (m) => m[1] ?? m[2],
  );
  const home = () => renderToStaticMarkup(createElement(SettingsAreaHome));

  it("lists each held item as a place tile, in order, under one h1", () => {
    as(member(ALL, true), "/settings");
    const html = home();
    expect(tiles(html)).toEqual([...SETTINGS_AREA_ORDER]);
    expect(html.match(/<h1[\s>]/g)).toHaveLength(1);
    expect(html).toMatch(/<h1[^>]*>Settings<\/h1>/);
  });

  it("shows a member only the items they hold", () => {
    as(member([], false), "/settings");
    expect(tiles(home())).toEqual(["/settings/appearance", "/integrations"]);
  });
});

describe("the area is a utility, on the shared seams", () => {
  const FILES = ["lib/shell/SettingsAreaFrame.tsx", "lib/shell/SettingsAreaHome.tsx"];

  it("draws no gradient, no glow and no colour of its own", () => {
    for (const rel of FILES) {
      const src = code(read(rel));
      expect(src, rel).not.toMatch(/gradient|shadow-\[|blur|#[0-9a-fA-F]{3,8}\b|rgb\(|hsl\(/);
    }
  });

  it("the list is RailRows and the page is CardTiles, with no row or tile of its own", () => {
    const frameSrc = code(read(FILES[0]));
    expect(frameSrc).toMatch(/import RailRow from "@\/components\/ui\/RailRow"/);
    expect(frameSrc).toContain("<RailRow");
    expect(frameSrc).not.toMatch(/<button\b/);
    const homeSrc = code(read(FILES[1]));
    expect(homeSrc).toContain("<CardTile");
    expect(homeSrc).not.toMatch(/<Link\b|<a\b/);
  });

  it("both read the items from visibleSections, through settingsAreaItems", () => {
    for (const rel of FILES) {
      expect(code(read(rel)), rel).toMatch(/settingsAreaItems\(visibleSections\(loading \? null : access\.features, access\.is_admin\)\)/);
    }
  });

  it("each route of the area joins the one frame through its layout", () => {
    for (const rel of ["app/settings/layout.tsx", "app/integrations/layout.tsx", "app/approvals/layout.tsx"]) {
      const src = code(read(rel));
      expect(src, rel).toContain('import SettingsAreaFrame from "@/lib/shell/SettingsAreaFrame";');
      expect(src, rel).toContain("<SettingsAreaFrame>{children}</SettingsAreaFrame>");
      expect(src, rel).not.toContain('"use client"');
    }
  });
});
