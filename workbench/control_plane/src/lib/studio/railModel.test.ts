/** STU-AF2b fence: the pure model of the app rail. */
import { describe, expect, it } from "vitest";

import { MAX_NAV_COUNTS, MAX_NAV_ROWS, MAX_NAV_SECTIONS } from "@/lib/studio/manifest";
import { DEFAULT_RAIL_ICON, hasRail, landingPage, objectReadable, railFor, visibleRail } from "@/lib/studio/railModel";

const PAGES = [
  { id: "home", title: "Home" },
  { id: "jobs", title: "  " },
  { id: "people", title: "People" },
];

describe("railFor", () => {
  it("with no nav gives one untitled section, a row for each page", () => {
    for (const nav of [undefined, null, []]) {
      const out = railFor(PAGES, nav);
      expect(out).toHaveLength(1);
      expect(out[0].title).toBe("");
      expect(out[0].rows).toEqual([
        { page: "home", label: "Home", icon: DEFAULT_RAIL_ICON },
        { page: "jobs", label: "jobs", icon: DEFAULT_RAIL_ICON },
        { page: "people", label: "People", icon: DEFAULT_RAIL_ICON },
      ]);
    }
  });

  it("with a declared nav keeps the order, the label and the icon", () => {
    const out = railFor(PAGES, [
      { title: "Work", rows: [{ page: "people", label: "Team", icon: "Users" }, { page: "home" }] },
      { title: "More", rows: [{ page: "jobs" }] },
    ]);
    expect(out.map((s) => s.title)).toEqual(["Work", "More"]);
    expect(out[0].rows).toEqual([
      { page: "people", label: "Team", icon: "Users" },
      { page: "home", label: "Home", icon: DEFAULT_RAIL_ICON },
    ]);
  });

  it("drops a row for a page that was not built", () => {
    const out = railFor(PAGES, [{ title: "Work", rows: [{ page: "ghost" }, { page: "home" }] }]);
    expect(out[0].rows.map((r) => r.page)).toEqual(["home"]);
  });

  it("drops a section left empty", () => {
    const out = railFor(PAGES, [
      { title: "Gone", rows: [{ page: "ghost" }] },
      { title: "Kept", rows: [{ page: "home" }] },
    ]);
    expect(out.map((s) => s.title)).toEqual(["Kept"]);
  });

  it("cuts to the caps of the manifest", () => {
    const many = Array.from({ length: 20 }, (_, i) => ({ id: `p${i}`, title: `P${i}` }));
    const sections = Array.from({ length: 7 }, (_, s) => ({
      title: `S${s}`, rows: many.map((p) => ({ page: p.id })),
    }));
    const out = railFor(many, sections);
    expect(out).toHaveLength(MAX_NAV_SECTIONS);
    for (const s of out) expect(s.rows).toHaveLength(MAX_NAV_ROWS);
    expect(railFor(many)[0].rows).toHaveLength(MAX_NAV_ROWS);
  });

  it("gives no section for no page", () => {
    expect(railFor([], undefined)).toEqual([]);
  });
});

describe("hasRail", () => {
  it("is false for one page or none, true for two", () => {
    expect(hasRail([])).toBe(false);
    expect(hasRail([{ id: "a" }])).toBe(false);
    expect(hasRail([{ id: "a" }, { id: "b" }])).toBe(true);
  });
});

describe("the count of a row (STU-AF3b)", () => {
  const rows = (n: number) => Array.from({ length: n }, (_, i) => ({ id: "p" + i, title: "P" + i }));
  it("carries count on a row, and no key on a row without it", () => {
    const out = railFor(PAGES, [{ title: "W", rows: [{ page: "home", count: true }, { page: "jobs", count: false }, { page: "people" }] }]);
    expect(out[0].rows.map((r) => r.count)).toEqual([true, undefined, undefined]);
    expect("count" in out[0].rows[1]).toBe(false);
  });
  it("keeps the count on the first 8 rows of the rail only", () => {
    const pages = rows(12);
    const nav = [{ title: "A", rows: pages.slice(0, 6).map((p) => ({ page: p.id, count: true })) },
      { title: "B", rows: pages.slice(6).map((p) => ({ page: p.id, count: true })) }];
    const flat = railFor(pages, nav).flatMap((s) => s.rows);
    expect(flat.filter((r) => r.count)).toHaveLength(MAX_NAV_COUNTS);
    expect(flat.slice(0, 8).every((r) => r.count)).toBe(true);
  });
});

describe("visibleRail: who reads a page (C8, rule 5)", () => {
  const WHERE = [{ role: "hr", read: { where: "owner = $me" } }];
  const ALL = [{ role: "hr", read: "all", write: "all" }];
  const OBJECTS = new Map<string, readonly Record<string, unknown>[] | null>([
    ["notes", null], ["empty", []], ["pay", WHERE], ["shared", ALL],
  ]);
  const objectOf = (page: string) => ({ n: "notes", e: "empty", p: "pay", s: "shared", g: "ghost" } as Record<string, string>)[page] ?? null;
  const rail = railFor(
    [{ id: "n" }, { id: "e" }, { id: "p" }, { id: "s" }, { id: "g" }, { id: "d" }],
    [{ title: "Work", rows: [{ page: "n" }, { page: "e" }, { page: "s" }] },
      { title: "Private", rows: [{ page: "p" }, { page: "g" }] }, { title: "Misc", rows: [{ page: "d" }] }]);
  const pages = (out: ReturnType<typeof visibleRail>) => out.flatMap((s) => s.rows.map((r) => r.page));

  it("an owner reads every installed object", () => {
    expect(pages(visibleRail(rail, { owner: true, objects: OBJECTS, objectOf }))).toEqual(["n", "e", "s", "p", "d"]);
  });
  it("a viewer loses an object with access and no read all", () => {
    expect(pages(visibleRail(rail, { owner: false, objects: OBJECTS, objectOf }))).toEqual(["n", "e", "d"]);
  });
  it("only an object with no access stays for a viewer, who holds no role yet", () => {
    expect(objectReadable(null, false)).toBe(true);
    expect(objectReadable(undefined, false)).toBe(true);
    expect(objectReadable([], false)).toBe(true);
    // `read: "all"` belongs to the role `hr`, and the viewer does not hold it.
    expect(objectReadable(ALL, false)).toBe(false);
    expect(objectReadable(ALL, true)).toBe(true);
    expect(objectReadable(WHERE, false)).toBe(false);
    expect(objectReadable(WHERE, true)).toBe(true);
  });
  it("an object that is not installed drops out, and a page with no object stays", () => {
    const out = visibleRail(rail, { owner: true, objects: OBJECTS, objectOf });
    expect(pages(out)).not.toContain("g");
    expect(pages(out)).toContain("d");
  });
  it("a section left empty is dropped", () => {
    const out = visibleRail(rail, { owner: false, objects: OBJECTS, objectOf });
    expect(out.map((s) => s.title)).toEqual(["Work", "Misc"]);
  });
  it("keeps the count flag of a row that stays", () => {
    const counted = railFor([{ id: "n" }], [{ title: "W", rows: [{ page: "n", count: true }] }]);
    expect(visibleRail(counted, { owner: false, objects: OBJECTS, objectOf })[0].rows[0].count).toBe(true);
  });
});

describe("landingPage (task 6781)", () => {
  const NAV = [{ title: "", rows: [{ page: "people" }, { page: "home" }] }];
  it("is the first menu row, also when the page file of another page comes first", () => {
    expect(landingPage(PAGES, NAV, railFor(PAGES, NAV), null)).toBe("people");
  });
  it("lets a known page of the address win, and sends an unknown one to the first row", () => {
    expect(landingPage(PAGES, NAV, railFor(PAGES, NAV), "jobs")).toBe("jobs");
    expect(landingPage(PAGES, NAV, railFor(PAGES, NAV), "gone")).toBe("people");
  });
  it("is null with no menu or with no row left, so the first page opens as before", () => {
    for (const nav of [undefined, null, []]) expect(landingPage(PAGES, nav, railFor(PAGES, nav), null)).toBeNull();
    expect(landingPage(PAGES, NAV, [], null)).toBeNull();
  });
  it("skips a row that the member cannot read, because the rail has dropped it", () => {
    const rail = railFor(PAGES, NAV).map((s) => ({ ...s, rows: s.rows.filter((r) => r.page !== "people") }));
    expect(landingPage(PAGES, NAV, rail, null)).toBe("home");
  });
  it("keeps the page that the member has open when a wider role adds an earlier row", () => {
    expect(landingPage(PAGES, NAV, railFor(PAGES, NAV), null, "home")).toBe("home");
    expect(landingPage(PAGES, NAV, railFor(PAGES, NAV), null, "gone")).toBe("people");
    expect(landingPage(PAGES, NAV, railFor(PAGES, NAV), "jobs", "home")).toBe("jobs");
  });
  // SHARE-1g-2. Mutation: drop `!roles &&` of `landingPage`. The first expectation turns red.
  it("with roles and no menu, opens on the first page that the rail shows, and never on a hidden one", () => {
    const all = railFor(PAGES, null);
    const rest = all.map((s) => ({ ...s, rows: s.rows.slice(1) }));
    expect(landingPage(PAGES, null, rest, null, null, true)).toBe(PAGES[1].id);
    expect(landingPage(PAGES, null, all, null, null, true)).toBe(PAGES[0].id);
    // A wider role does not take the open page away, and the address still wins.
    expect(landingPage(PAGES, null, all, null, PAGES[1].id, true)).toBe(PAGES[1].id);
    expect(landingPage(PAGES, null, rest, PAGES[0].id, null, true)).toBe(PAGES[0].id);
    expect(landingPage(PAGES, null, [], null, null, true)).toBeNull();
  });
});
