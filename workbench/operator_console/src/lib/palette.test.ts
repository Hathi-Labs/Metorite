// The jump palette — and the rule that keeps it honest: pages are DERIVED
// from the sidebar's NAV, so the palette cannot offer a page that no longer
// exists, and cannot miss one that does.

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { NAV } from "./nav";
import { filterJump, orgItems, pageItems, type JumpItem } from "./palette";

const PAGES = pageItems(NAV);

describe("the page list", () => {
  it("🔴 covers every sidebar destination, tabs included", () => {
    const hrefs = new Set(PAGES.map((p) => p.href));
    for (const item of NAV) {
      expect(hrefs.has(item.href)).toBe(true);
      for (const tab of item.tabs) expect(hrefs.has(tab.href)).toBe(true);
    }
    // A tab that has no sidebar entry of its own still jumps, by name.
    expect(PAGES.find((p) => p.href === "/ai/models")?.label).toBe("Models");
  });

  it("keeps the sidebar's own labels", () => {
    expect(PAGES.find((p) => p.href === "/money")?.label).toBe("Money");
    expect(PAGES.find((p) => p.href === "/")?.label).toBe("Customers");
  });

  it("finds a page by its OLD name, so nobody has to learn the new menu first", () => {
    const go = (q: string) => filterJump(PAGES, q)[0]?.href;
    expect(go("pricing")).toBe("/ai");
    expect(go("setup")).toBe("/ai");
    expect(go("providers")).toBe("/ai/models");
    expect(go("operators")).toBe("/team/staff");
    expect(go("usage")).toBe("/money");
  });
});

describe("the customer rows", () => {
  it("maps name and slug to the customer page", () => {
    expect(orgItems([{ name: "Fracktal Works", slug: "fracktal" }])).toEqual([
      {
        label: "Fracktal Works",
        hint: "fracktal",
        href: "/customers/fracktal",
        keywords: "fracktal works fracktal customer organization",
      },
    ]);
  });

  it("drops garbage rows rather than rendering them", () => {
    expect(orgItems([{ name: 7, slug: "x" }, { name: "ok", slug: "" }])).toEqual([]);
  });

  it("URL-encodes the slug", () => {
    expect(orgItems([{ name: "X", slug: "a b" }])[0].href).toBe(
      "/customers/a%20b",
    );
  });
});

describe("filtering", () => {
  const items: JumpItem[] = [
    ...PAGES,
    ...orgItems([
      { name: "Fracktal Works", slug: "fracktal" },
      { name: "Prime Robotics", slug: "prime" },
    ]),
  ];

  it("an empty query shows the list as given, capped", () => {
    expect(filterJump(items, "", 5)).toEqual(items.slice(0, 5));
  });

  it("🔴 a label prefix outranks a keyword-only hit, whatever the order", () => {
    // Zeta is listed FIRST and matches only through its keywords; Alpha's
    // own name starts with the query. The name the operator typed wins.
    const pair: JumpItem[] = [
      { label: "Zeta", hint: "page", href: "/z", keywords: "alpha" },
      { label: "Alpha", hint: "page", href: "/a", keywords: "alpha" },
    ];
    expect(filterJump(pair, "alp")[0].label).toBe("Alpha");
  });

  it("equal ranks keep the given order — pages before customers", () => {
    // "mo" is a label prefix of Money AND of Mona Foods; the page list is
    // concatenated first, so the page wins the tie.
    const hit = filterJump([...items, ...orgItems([{ name: "Mona Foods", slug: "mona" }])], "mo");
    expect(hit[0].label).toBe("Money");
    expect(hit.map((h) => h.label)).toContain("Mona Foods");
  });

  it("finds a customer by slug through keywords", () => {
    expect(filterJump(items, "fracktal")[0].href).toBe("/customers/fracktal");
  });

  it("answers empty for no match, never a guess", () => {
    expect(filterJump(items, "zzzzz")).toEqual([]);
  });

  it("respects the cap", () => {
    expect(filterJump(items, "", 3)).toHaveLength(3);
  });
});

describe("the wiring", () => {
  const read = (p: string) => readFileSync(join(__dirname, p), "utf8");

  it("🔴 every page mounts it and the shortcut is both Ctrl and Cmd", () => {
    expect(read("../app/ui/Page.tsx")).toContain("<Find />");
    const src = read("../app/ui/Find.tsx");
    expect(src).toContain("ctrlKey");
    expect(src).toContain("metaKey");
    expect(src).toContain('"k"');
  });

  it("fetches customers ONCE, from the roster's own route", () => {
    const src = read("../app/ui/Find.tsx");
    expect(src).toContain('fetch("/api/operator/orgs")');
    // One fetch call in the file — not one per keystroke.
    expect(src.match(/fetch\(/g)).toHaveLength(1);
  });
});
