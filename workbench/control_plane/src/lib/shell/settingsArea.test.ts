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
 *   5. A brand check appeared beside `arohLook()` of `lib/brand.ts`.
 *
 * The runner is `environment: "node"`, so the components render to a string.
 */
import { readdirSync, readFileSync } from "node:fs";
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
  assistant: false,
  agents: false,
}));

vi.mock("@/lib/useAssistantProfileEnabled", () => ({ useAssistantProfileEnabled: () => view.assistant }));
vi.mock("@/lib/useAgentGuidanceEnabled", () => ({ useAgentGuidanceEnabled: () => view.agents }));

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

import { arohLook, brandFor } from "@/lib/brand";
import { LIVE_PANES, PANES, visibleSections } from "@/lib/nav";
import { accountLinks } from "@/lib/shell/shellNav";

import CardTile from "@/components/ui/CardTile";

import { roveKey, roveMoved, roveStep, roveStop } from "./rovingFocus";
import { settingsAreaLinks } from "./useSettingsArea";
import SettingsAreaFrame from "./SettingsAreaFrame";
import SettingsAreaHome from "./SettingsAreaHome";
import {
  SETTINGS_AREA_HREF,
  SETTINGS_AREA_ORDER,
  SETTINGS_AREA_TEAM,
  SETTINGS_PAGES_WITH_BACK,
  SETTINGS_SUB_PAGES,
  inSettingsArea,
  isSettingsAreaHome,
  settingsAreaBackRow,
  settingsAreaGroups,
  settingsAreaItems,
  settingsAreaMore,
  settingsAreaRowFor,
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
  view.assistant = false;
  view.agents = false;
}

const PAGE = createElement("p", { "data-page": "" }, "the page");
const frame = () => renderToStaticMarkup(createElement(SettingsAreaFrame, null, PAGE));

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("only an Aroh build has the Settings area", () => {
  it("is off for Metorite, for no value and for a typo, and on for aroh", () => {
    expect(arohLook(brandFor(undefined))).toBe(false);
    expect(arohLook(brandFor("metorite"))).toBe(false);
    expect(arohLook(brandFor("arohh"))).toBe(false);
    expect(arohLook(brandFor("aroh"))).toBe(true);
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
    expect(page).toMatch(/if \(arohLook\(\)\) return <SettingsAreaHome \/>;/);
    expect(page.indexOf("arohLook()")).toBeLessThan(page.indexOf("redirect("));
  });

  it("the switch is arohLook, the one helper for a layout of the look", () => {
    expect(code(read("lib/shell/SettingsAreaFrame.tsx"))).toContain("if (!arohLook()) return <>{children}</>;");
    // The model and the hook read no brand at all.
    for (const rel of ["lib/shell/settingsArea.ts", "lib/shell/useSettingsArea.ts", "lib/shell/SettingsAreaHome.tsx"]) {
      expect(code(read(rel)), rel).not.toMatch(/lib\/brand["']|arohLook|NEXT_PUBLIC_BRAND|data-brand/);
    }
  });

  it("no file of the area reads the brand beside arohLook", () => {
    for (const rel of [
      "lib/shell/settingsArea.ts",
      "lib/shell/useSettingsArea.ts",
      "lib/shell/SettingsAreaFrame.tsx",
      "lib/shell/SettingsAreaHome.tsx",
      "app/settings/page.tsx",
      "app/settings/layout.tsx",
      "app/integrations/layout.tsx",
      "app/approvals/layout.tsx",
    ]) {
      const source = code(read(rel));
      expect(source, rel).not.toMatch(/NEXT_PUBLIC_BRAND|data-brand|\.key\b|\bbrand\(|brandFor|brandKey/);
      for (const line of source.split("\n").filter((l) => /from "@\/lib\/brand"/.test(l))) {
        expect(line.trim(), rel).toBe('import { arohLook } from "@/lib/brand";');
      }
    }
  });

  it("the model imports nothing from shellNav, so the Aroh sidebar can read it with no cycle", () => {
    expect(code(read("lib/shell/settingsArea.ts"))).not.toMatch(/shellNav/);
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

describe("the second group holds the pages that left the member menu", () => {
  const sections = visibleSections(ALL, true);
  const more = (opts: { assistant?: boolean; agents?: boolean }) =>
    settingsAreaMore(sections, settingsAreaLinks(opts)).map((r) => r.href);

  it("holds Assistant settings and Agents, each under its own condition", () => {
    expect(more({})).toEqual([]);
    expect(more({ assistant: true })).toEqual(["/settings/assistant"]);
    expect(more({ agents: true })).toEqual(["/settings/agents"]);
    expect(more({ assistant: true, agents: true })).toEqual(["/settings/assistant", "/settings/agents"]);
  });

  it("each row is a link of the account menu, with the same name and glyph, and a line", () => {
    const menu = accountLinks(sections, { assistant: true, agents: true });
    for (const row of settingsAreaMore(sections, settingsAreaLinks({ assistant: true, agents: true }))) {
      const link = menu.find((l) => l.href === row.href);
      expect(link, row.href).toBeDefined();
      expect([row.label, row.icon]).toEqual([link?.label, link?.icon]);
      expect(row.line.length, row.href).toBeGreaterThan(0);
      expect(inSettingsArea(row.href), row.href).toBe(true);
    }
  });

  it("the conditions are those of the account menu: a change there fails here", () => {
    const two = new Set(settingsAreaLinks({ assistant: true, agents: true }).map((l) => l.href));
    expect(two.size).toBe(2);
    for (const assistant of [false, true]) {
      for (const agents of [false, true]) {
        const menu = accountLinks(sections, { assistant, agents }).filter((l) => two.has(l.href));
        expect(settingsAreaLinks({ assistant, agents }), `${assistant} ${agents}`).toEqual(menu);
      }
    }
  });

  it("an unresolved member gets no row, and a member with no grant gets the same rows", () => {
    const links = settingsAreaLinks({ assistant: true, agents: true });
    expect(settingsAreaMore(visibleSections(null, false), links)).toEqual([]);
    expect(settingsAreaMore(visibleSections([], false), settingsAreaLinks({ assistant: true })).map((r) => r.href)).toEqual([
      "/settings/assistant",
    ]);
  });

  it("the groups are the items and then More, and an empty group is dropped", () => {
    expect(settingsAreaGroups(sections).map((g) => g.id)).toEqual(["settings"]);
    const both = settingsAreaGroups(sections, settingsAreaLinks({ agents: true }));
    expect(both.map((g) => [g.id, g.label])).toEqual([
      ["settings", "Settings"],
      ["more", "More"],
    ]);
    expect(both[0].rows.map((r) => r.href)).toEqual([...SETTINGS_AREA_ORDER]);
    expect(settingsAreaGroups(visibleSections(null, false), settingsAreaLinks({ agents: true }))).toEqual([]);
  });

  it("a shown row marks itself, and not the owner of its sub-page", () => {
    const rows = settingsAreaGroups(sections, settingsAreaLinks({ assistant: true, agents: true })).flatMap((g) => g.rows);
    expect(settingsAreaRowFor("/settings/assistant", rows)?.href).toBe("/settings/assistant");
    expect(settingsAreaRowFor("/settings/agents", rows)?.href).toBe("/settings/agents");
    expect(settingsAreaRowFor("/settings/roles", rows)?.href).toBe("/settings/organization");
  });
});

describe("one way back on a phone", () => {
  /** Each page.tsx under `dir`, as [route, source]. A `[param]` folder keeps its name. */
  function pages(dir: string, route: string): [string, string][] {
    const out: [string, string][] = [];
    for (const entry of readdirSync(join(SRC, dir), { withFileTypes: true })) {
      if (entry.isDirectory()) out.push(...pages(`${dir}/${entry.name}`, `${route}/${entry.name}`));
      else if (entry.name === "page.tsx") out.push([route, read(`${dir}/page.tsx`)]);
    }
    return out;
  }
  const all = [...pages("app/settings", "/settings"), ...pages("app/integrations", "/integrations"), ...pages("app/approvals", "/approvals")];
  const listed = (route: string) => SETTINGS_PAGES_WITH_BACK.some((r) => route === r || route.startsWith(`${r}/`));

  it("finds the pages of the area", () => {
    expect(all.length).toBeGreaterThanOrEqual(10);
    expect(all.map(([route]) => route)).toEqual(expect.arrayContaining(["/settings", "/integrations", "/approvals"]));
  });

  it("a page that draws its own way back is in the list, and the frame draws none there", () => {
    for (const [route, source] of all) {
      if (!/<AppTopBar[^>]*\sback=/.test(code(source))) continue;
      expect(listed(route), `${route} passes back to AppTopBar: add it to SETTINGS_PAGES_WITH_BACK`).toBe(true);
      expect(settingsAreaBackRow(route), route).toBe(false);
    }
  });

  it("a page in the list draws its own way back, or it sends the member on", () => {
    for (const [route, source] of all) {
      if (!listed(route)) continue;
      expect(code(source), route).toMatch(/<AppTopBar[^>]*\sback=|redirect\(/);
    }
    for (const route of SETTINGS_PAGES_WITH_BACK) {
      expect(all.some(([r]) => r === route || r.startsWith(`${route}/`)), route).toBe(true);
    }
  });

  it("each other page of the area gets the row, and the area page gets none", () => {
    expect(settingsAreaBackRow("/settings")).toBe(false);
    expect(settingsAreaBackRow(null)).toBe(false);
    for (const path of ["/settings/organization", "/settings/appearance", "/settings/assistant", "/integrations", "/approvals"]) {
      expect(settingsAreaBackRow(path), path).toBe(true);
    }
    expect(settingsAreaBackRow("/settings/rolesx")).toBe(true);
  });
});

describe("where a path is in the area", () => {
  const items = settingsAreaItems(visibleSections(ALL, true));

  it("marks the item whose route holds the path", () => {
    expect(settingsAreaRowFor("/settings/organization", items)?.href).toBe("/settings/organization");
    expect(settingsAreaRowFor("/integrations/anything", items)?.href).toBe("/integrations");
    expect(settingsAreaRowFor("/approvals", items)?.href).toBe("/approvals");
  });

  it("marks the owner of a sub-page", () => {
    expect(settingsAreaRowFor("/settings/groups", items)?.href).toBe("/settings/organization");
    expect(settingsAreaRowFor("/settings/members/asha@example.com", items)?.href).toBe("/settings/organization");
    expect(settingsAreaRowFor("/settings/assistant", items)?.href).toBe("/settings/appearance");
  });

  it("each sub-page names an item of the order, and is a real route", () => {
    for (const [sub, owner] of Object.entries(SETTINGS_SUB_PAGES)) {
      expect(SETTINGS_AREA_ORDER, sub).toContain(owner);
      expect(() => read(`app${sub}/page.tsx`), sub).not.toThrow();
    }
  });

  it("marks nothing on the area page, on another app, or for an item the member lacks", () => {
    expect(settingsAreaRowFor(SETTINGS_AREA_HREF, items)).toBeNull();
    expect(settingsAreaRowFor("/projects", items)).toBeNull();
    expect(settingsAreaRowFor(null, items)).toBeNull();
    const plain = settingsAreaItems(visibleSections([], false));
    expect(settingsAreaRowFor("/settings/agents", plain)).toBeNull();
    expect(settingsAreaRowFor("/settings/organization", plain)).toBeNull();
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

  it("draws the second group under its caption, and marks its open row", () => {
    aroh();
    as(member(ALL, true), "/settings/agents");
    view.assistant = true;
    view.agents = true;
    const html = frame();
    expect(labels(html)).toEqual(["Organisation", "Appearance", "Integrations", "Approvals", "Assistant settings", "Agents"]);
    expect(html.match(/role="group"/g)).toHaveLength(2);
    expect(html).toContain('aria-label="More"');
    expect(html.match(/aria-current="page"/g)).toHaveLength(1);
    const open = html.split("<button").find((part) => part.includes('aria-current="page"')) ?? "";
    expect(labels(`<button${open}`)).toEqual(["Agents"]);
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

  it("on a phone a page with its own way back gets no second one", () => {
    aroh();
    for (const path of ["/settings/roles", "/settings/agents", "/settings/members/asha@example.com"]) {
      as(member(ALL, true), path, true);
      expect(frame(), path).not.toContain("data-settings-back");
    }
    for (const path of ["/settings/organization", "/settings/appearance", "/settings/assistant", "/approvals"]) {
      as(member(ALL, true), path, true);
      expect(frame().match(/data-settings-back/g), path).toHaveLength(1);
    }
  });

  it("on a phone the area page gets no row back to itself", () => {
    aroh();
    as(member(ALL, true), "/settings", true);
    expect(frame()).not.toContain("data-settings-back");
  });
});

describe("one roving-tabindex list (aroh_look.md §6a, decision 23)", () => {
  const aroh = () => vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
  /** The label button of each row: its tabindex, and whether it is the open row. */
  const stops = (html: string) =>
    html
      .split("<button")
      .slice(1)
      .map((part) => part.slice(0, part.indexOf(">")))
      .filter((tag) => tag.includes("data-rail-label"))
      .map((tag) => ({ tab: /tabindex="(-?\d+)"/.exec(tag)?.[1], open: tag.includes('aria-current="page"') }));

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

  it("with two groups the list is still one Tab stop, on the open row of the second group", () => {
    aroh();
    as(member(ALL, true), "/settings/agents");
    view.assistant = true;
    view.agents = true;
    const rows = stops(frame());
    expect(rows.map((r) => r.tab)).toEqual(["-1", "-1", "-1", "-1", "-1", "0"]);
    expect(rows[5].open).toBe(true);
  });

  it("the list is one Tab stop, and it is the open row", () => {
    aroh();
    as(member(ALL, true), "/settings/roles");
    const rows = stops(frame());
    expect(rows).toHaveLength(4);
    expect(rows.filter((r) => r.tab === "0")).toHaveLength(1);
    expect(rows.find((r) => r.tab === "0")?.open).toBe(true);
    expect(rows.filter((r) => r.tab === "-1")).toHaveLength(3);
  });

  it("with no open row, the one Tab stop is the first row", () => {
    aroh();
    as(member(ALL, true), "/settings");
    expect(stops(frame()).map((r) => r.tab)).toEqual(["0", "-1", "-1", "-1"]);
  });

  it("the frame uses the one helper, and writes no key rule of its own", () => {
    const src = code(read("lib/shell/SettingsAreaFrame.tsx"));
    expect(src).toMatch(/useRovingFocus\(/);
    expect(src).toMatch(/onKeyDown=\{rove\.onKeyDown\}/);
    expect(src).toMatch(/onFocus=\{rove\.onFocus\}/);
    expect(src).not.toMatch(/moveRailFocus|ArrowDown|ArrowUp|event\.key/);
    expect(code(read("lib/shell/rovingFocus.ts"))).not.toMatch(/lib\/brand["']|arohLook|NEXT_PUBLIC_BRAND|data-brand/);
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

  it("lists the second group under its own caption, after the items", () => {
    as(member([], false), "/settings");
    view.assistant = true;
    const html = home();
    expect(tiles(html)).toEqual(["/settings/appearance", "/integrations", "/settings/assistant"]);
    expect(html).toMatch(/<h2[^>]*>More<\/h2>/);
    expect(html.match(/<h1[\s>]/g)).toHaveLength(1);
    expect(html.indexOf("<h2")).toBeGreaterThan(html.indexOf('href="/integrations"'));
  });

  it("draws each item as a row: a glyph on the neutral tile, the name over its line, and a chevron", () => {
    as(member(ALL, true), "/settings");
    const html = home();
    expect(html.match(/data-card-tile="row"/g)).toHaveLength(4);
    expect(html.match(/aroh-icon-tile/g)).toHaveLength(4);
    expect(html).toContain("Members, roles, seats and your brand");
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

describe("the area is a utility, on the shared seams", () => {
  const FILES = ["lib/shell/SettingsAreaFrame.tsx", "lib/shell/SettingsAreaHome.tsx"];

  it("draws no gradient, no glow and no colour of its own", () => {
    // The shared tile is in the list too: its row shape draws the area page.
    for (const rel of [...FILES, "components/ui/CardTile.tsx"]) {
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

  it("both read the rows from the one hook, and the hook reads visibleSections", () => {
    for (const rel of FILES) {
      expect(code(read(rel)), rel).toContain("const groups = useSettingsAreaGroups();");
      expect(code(read(rel)), rel).not.toMatch(/\bPANES\b|NAV_SECTIONS|accountLinks|visibleSections|useAccess/);
    }
    const hook = code(read("lib/shell/useSettingsArea.ts"));
    expect(hook).toMatch(/visibleSections\(loading \? null : access\.features, access\.is_admin\)/);
    expect(hook).not.toMatch(/\bPANES\b|NAV_SECTIONS/);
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
