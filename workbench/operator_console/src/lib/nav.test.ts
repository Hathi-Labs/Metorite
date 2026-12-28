// The menu (operator_console_redesign.md §4.2, OPC-1). A dead link, an old
// address that answers 404, or a fifth entry fails here.

import { existsSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { entryFor, GUIDE, NAV } from "./nav";
import redirects from "./redirects.json";
import { code, files, rel, SRC } from "./walk.testkit";

const page = (href: string) => join(SRC, "app", ...href.split("/").filter(Boolean), "page.tsx");
const HREFS = NAV.flatMap((e) => [e.href, ...e.tabs.map((t) => t.href)]);

describe("the menu", () => {
  it("holds the four entries, in this order", () => {
    expect(NAV.map((e) => e.label)).toEqual(["Customers", "Money", "AI", "Team"]);
    expect(NAV.flatMap((e) => e.tabs.map((t) => t.label))).toEqual([
      "Accounts", "Public forms", "Tiers", "Models", "Activity", "Staff",
    ]);
  });

  it("🔴 every entry, tab and guide step opens a page that exists", () => {
    for (const href of [...HREFS, ...GUIDE.map((g) => g.href)]) expect(existsSync(page(href)), href).toBe(true);
  });

  it("the first tab of an entry is the entry itself", () => {
    for (const e of NAV) if (e.tabs.length) expect(e.tabs[0].href).toBe(e.href);
  });

  it("lights the right entry", () => {
    const at = (p: string) => entryFor(p)?.key ?? null;
    expect(at("/")).toBe("customers");
    expect(at("/customers/acme")).toBe("customers");
    expect(at("/forms")).toBe("customers");
    expect(at("/ai/models")).toBe("ai");
    expect(at("/team/staff")).toBe("team");
    expect(at("/login")).toBeNull();
    expect(at("/airport")).toBeNull();
  });
});

describe("the old addresses", () => {
  it("🔴 each one arrives at a page, and none hides a page that exists", () => {
    for (const { from, to } of redirects) {
      expect(existsSync(page(to)), `${from} → ${to}`).toBe(true);
      expect(existsSync(page(from)), `${from} still has a page`).toBe(false);
    }
  });

  it("🔴 covers every address that the old menu had", () => {
    expect(redirects.map((r) => r.from).sort()).toEqual([
      "/activity", "/aroh", "/models", "/operators", "/pricing", "/providers", "/setup", "/tiers", "/usage",
    ]);
  });

  it("no screen still links to an old address", () => {
    for (const f of [...files("app", /\.tsx?$/), ...files("lib", /\.tsx?$/)]) {
      const src = code(f);
      for (const { from: old } of redirects) {
        const at = `["'\`]${old}["'\`?#]`;
        expect(src, `${rel(f)} links to ${old}`).not.toMatch(
          new RegExp(`(href\\s*[=:]\\s*\\{?|\\b(assign|push|replace|redirect|open)\\()\\s*${at}`),
        );
      }
    }
  });
});

describe("the pages", () => {
  it("🔴 every page but the sign-in is a `Page`, so none loses the menu or the data banner", () => {
    const pages = files("app", /page\.tsx$/).filter((f) => !rel(f).startsWith("app/login/"));
    expect(pages.length).toBeGreaterThanOrEqual(8);
    for (const f of pages) expect(code(f), rel(f)).toMatch(/<Page[\s>]/);
  });
});

describe("the old styles", () => {
  it("🔴 a screen with its own <main> says `legacy`, or it draws with no style at all", () => {
    // The passphrase form lost its look this way while OPC-1 was built.
    for (const f of files("app", /\.tsx$/)) {
      if (rel(f) === "app/ui/Page.tsx") continue;
      for (const m of code(f).matchAll(/<main[^>]*>/g)) expect(m[0], rel(f)).toMatch(/\blegacy\b|\{s\.\w+\}/);
    }
  });
});

describe("How it fits", () => {
  it("has six steps of at most eight words", () => {
    expect(GUIDE).toHaveLength(6);
    for (const g of GUIDE) expect(g.says.split(/\s+/).length, g.says).toBeLessThanOrEqual(8);
  });
});
