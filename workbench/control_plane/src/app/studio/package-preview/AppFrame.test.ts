/**
 * STU-D23a fence: the floor view of the app frame.
 *
 * The frame draws with `renderToStaticMarkup` from a fixed URL. The heavy children are stand-ins
 * that draw one marker, so the test sees which part the frame mounts and which it drops.
 *
 * Mutation 1: draw the rail in the floor view (`rail={railed ? …}` in `AppFrame.tsx`).
 * "drops the rail, the owner verbs, the end-date bar, the setup card and the list bar" turns red.
 * Mutation 2: pass `floor` to `StudioAppFrame` as `true`. "has no data-floor and no signed-in line" turns red.
 * Mutation 3: pass `opened.full` as `full`. "opens a record as the full page, with no way to the
 * side panel" turns red.
 * Mutation 4 (STU-D23a-2): draw the page picker in the usual view too (`floorView(false)` with
 * `pagePicker: true`). "draws no picker in the usual view" turns red.
 * Mutation 5 (LOOK-4b-3): pass `liveDoor` and not `door` to the cells. "reads through the empty door" turns red.
  * Mutation 6 (LOOK-4b-3): mark the views when the empty pass is off. "marks no view" turns red.
 * Mutation 7 (LOOK-4b-3): make `framedNow` always true. "framedNow is false at the top of the window" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ query: "", pushed: [] as string[] }));
/** The props of each `SelectButton` that the frame drew, in order (STU-D23a-2). */
const picks = vi.hoisted(() => [] as Array<{ label: string; value: string; options: unknown[]; onChange: (v: string) => void }>);

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: (url: string) => { nav.pushed.push(url); }, replace: () => {} }),
  usePathname: () => "/studio/package-preview",
  useSearchParams: () => new URLSearchParams(nav.query),
}));
vi.mock("next-auth/react", () => ({
  useSession: () => ({ data: { user: { name: "Asha Rao", email: "asha@example.com" } }, status: "authenticated" }),
}));
vi.mock("@/components/AppShell", () => ({ useMobileDrawer: () => ({ open: () => {}, close: () => {} }) }));
/** The rows of the rail that the frame asks a count for. */
const counted = vi.hoisted(() => ({ rows: [] as Array<{ page: string; source: unknown }> }));
vi.mock("@/lib/studio/useRailCounts", () => ({ useRailCounts: (_door: unknown, rows: Array<{ page: string; source: unknown }>) => {
  counted.rows = rows;
  return new Map();
} }));
/**
 * The server render always says "not in a frame". This switch stands for the hidden frame of the
 * layout probe (LOOK-4b-3). The real `emptyProbeOn` still reads the key.
 */
const frame = vi.hoisted(() => ({ framed: false }));
vi.mock("@/lib/studio/layoutProbe", async (orig) => {
  const real = await orig<typeof import("@/lib/studio/layoutProbe")>();
  return { ...real, emptyProbeOn: (search: string, framed: boolean) => real.emptyProbeOn(search, framed || frame.framed) };
});

/** A stand-in component that draws one marker attribute. */
const stub = vi.hoisted(() => (marker: string) => async () => {
  const react = await import("react");
  return { default: () => react.createElement("i", { [marker]: "" }) };
});
/** The spec of each genUI node that the frame drew, in order (STU-LY-6). */
const nodes = vi.hoisted(() => [] as Array<{ props: Record<string, unknown> }>);
vi.mock("@/components/GenerativeUINode", async () => {
  const react = await import("react");
  const { GridCurrentRow } = await import("@/components/genUITemplates");
  return {
    // The loading line of a table of core records (BRAIN-8b-2).
    BoundStatus: ({ view }: { view: string }) => react.createElement("i", { "data-stub-status": view }),
    default: ({ spec }: { spec: (typeof nodes)[number] }) => {
      nodes.push(spec);
      // The row that the list marks (STU-LY-6c), from the real context.
      const current = react.useContext(GridCurrentRow);
      return react.createElement("i", { "data-stub-node": "", "data-stub-current": current ?? undefined });
    },
  };
});
vi.mock("@/components/studio/PackageLifetimeBar", stub("data-stub-lifetime"));
vi.mock("@/components/studio/StudioFilterBar", stub("data-stub-filter-bar"));
vi.mock("@/components/studio/DeletePackageButton", stub("data-stub-delete-app"));
vi.mock("@/components/studio/StudioRecord", stub("data-stub-record"));
vi.mock("@/components/studio/StudioNewButton", stub("data-stub-new"));
vi.mock("@/components/studio/StudioForm", stub("data-stub-form"));
/** The props of each code cell that the frame drew (L1b). */
const codeCells = vi.hoisted(() => [] as Array<Record<string, unknown>>);
/** The client flag of the code view, as `CodeScreenCell.CODE_SCREENS_ON` reads it at build time. */
const codeFlag = vi.hoisted(() => ({ on: false }));
vi.mock("@/components/studio/CodeScreenCell", async () => {
  const react = await import("react");
  return {
    // The real module reads `NEXT_PUBLIC_STUDIO_CODE_SCREENS` once (`CodeScreenCell.tsx`).
    get CODE_SCREENS_ON() {
      return codeFlag.on;
    },
    default: (props: Record<string, unknown>) => {
      codeCells.push(props);
      return react.createElement("i", { "data-stub-code": String(props.screen) });
    },
  };
});
vi.mock("@/components/ui/SelectButton", async () => {
  const react = await import("react");
  return {
    default: (props: (typeof picks)[number]) => {
      picks.push(props);
      return react.createElement("i", { "data-stub-select": props.label, "data-value": props.value });
    },
  };
});

import AppFrame, { framedNow } from "./AppFrame";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import type { PackageDetail } from "@/lib/studio/realDoor";
import { sourceKey, withMeta } from "@/lib/studio/dataDoor";
import { clearAll as clearCache, put as putCache } from "@/lib/dataCache";

const ACTIONS = [
  { id: "find", uses: "object:job.list" },
  { id: "peek", uses: "object:job.get" },
  { id: "add", uses: "object:job.create" },
];

const DETAIL: PackageDetail = {
  id: "p1",
  name: "Shop jobs",
  access: "owner",
  actions: ACTIONS,
  objects: [{
    id: "o1", name: "job", label: "Job", rules: [],
    fields: [
      { key: "title", type: "text", label: "Title", required: true, many: false, options: null, to: null, hot: false },
      { key: "status", type: "select", label: "Status", required: false, many: false, options: ["Open", "Done"], to: null, hot: false },
    ],
  }],
  views: [
    { id: "jobs", block: "table", object: "job", title: "Jobs" },
    { id: "log", block: "form", object: "job", title: "Log a job" },
  ],
  pages: [
    { id: "today", title: "Today", cells: [{ view: "jobs" }, { view: "log" }] },
    { id: "done", title: "Done", cells: [{ view: "jobs" }] },
  ],
  nav: [],
};

const DOOR: StudioDataDoor = {
  scope: "p1:live",
  read: async () => [],
  run: async () => ({ ok: true }),
} as unknown as StudioDataDoor;

function draw(query: string, owner = true, detail: PackageDetail = DETAIL): string {
  nav.query = query;
  return renderToStaticMarkup(createElement(AppFrame, {
    pkg: "p1",
    detail: owner ? detail : { ...detail, access: "viewer" },
    door: DOOR,
    controls: { owner, actions: owner ? ACTIONS : ACTIONS.slice(0, 2) },
    onDeleted: () => {},
    above: createElement("i", { "data-stub-setup": "" }),
  }));
}

beforeEach(() => {
  frame.framed = false;
  codeCells.length = 0;
  nav.query = "";
  nav.pushed.length = 0;
  picks.length = 0;
  nodes.length = 0;
});

describe("the landing page (task 6781)", () => {
  const menu = { ...DETAIL, nav: [{ title: "", rows: [{ page: "done", label: "Done" }, { page: "today", label: "Today" }] }] } as PackageDetail;
  const page = (html: string) => /aria-current="page"[^>]*>(?:<[^>]*>)*([^<]+)/.exec(html)?.[1];
  // Mutation: use `asked` in place of `built` in `AppFrame.tsx`. "opens on the first menu row" turns red.
  it("opens on the first menu row, and not on the first page file", () => {
    expect(page(draw("pkg=p1", true, menu))).toBe("Done");
    expect(page(draw("pkg=p1", false, menu))).toBe("Done");
  });
  it("keeps the page of the address, and opens the first page of an app with no menu", () => {
    expect(page(draw("pkg=p1&page=today", true, menu))).toBe("Today");
    expect(page(draw("pkg=p1"))).toBe("Today");
  });
});

describe("a member who does not read an object (SHARE-1g-2)", () => {
  const T = { key: "title", type: "text", label: "Title", required: true, many: false, options: null, to: null, hot: false };
  const count = (object: string) => ({ object, args: { measures: [{ op: "count" }] } });
  const TWO = {
    ...DETAIL, objects: [DETAIL.objects[0], { id: "o2", name: "material", label: "Material", rules: [], fields: [T] }],
    actions: ["job", "material"].flatMap((o) => ["list", "get", "aggregate"].map((v) => ({ id: `${o}_${v}`, uses: `object:${o}.${v}` }))),
    views: [{ id: "jobs", block: "table", object: "job", title: "Jobs" }, { id: "materials", block: "table", object: "material", title: "Materials" },
      { id: "total", block: "stat", title: "Total", source: count("job") }],
    pages: [{ id: "a", title: "Jobs", header: { text: "All of them", count: { object: "job" } }, cells: [{ view: "jobs" }] }, { id: "b", title: "Materials", cells: [{ view: "materials" }] },
      { id: "c", title: "Mixed", cells: [{ view: "materials" }, { view: "jobs" }, { view: "total" }] }],
  } as unknown as PackageDetail;
  const READS = { verbs: ["list", "get"], closed: [], unread: [], noNew: [], changed: null };
  const NOTHING = { verbs: [], closed: [], unread: ["title", "status"], noNew: [], changed: null };
  const MIXED = { job: NOTHING, material: READS };
  const NONE = { job: NOTHING, material: NOTHING };
  /** A read of CRM data, of what another app exports (BRAIN-9b), and of a connected server (CONN-1). None needs a role of this app. */
  const OUTSIDE = ["crm.list_deals", "app:11111111-2222-4333-8444-555555555555.supplier.list", "mcp:erp.list_molds", "integration:zoho_books.list_invoices"];
  /** CONN-3: `manifestDetail` marks the read of an API that the manifest names. */
  const declares = (uses: string) => ({ id: "deals_list", uses, ...(uses.startsWith("integration:") ? { apiRead: true } : {}) });
  const show = (query: string, can: object | undefined, owner = false, detail = TWO) => {
    nav.query = query;
    nodes.length = 0;
    return renderToStaticMarkup(createElement(AppFrame, { pkg: "p1", detail: { connectionReads: true, ...detail, access: owner ? "owner" : "viewer" }, door: DOOR,
      controls: { owner, actions: detail.actions, ...(can ? { can } : {}) } as never, onDeleted: () => {} }));
  };
  const page = (html: string) => /aria-current="page"[^>]*>(?:<[^>]*>)*([^<]+)/.exec(html)?.[1];
  const times = (html: string, words: string) => html.split(words).length - 1;
  const HIDDEN = "You cannot see these records. Ask the owner of the app for a role.";
  const NO_RECORDS = "You cannot see the records of this app yet. Ask its owner for a role.";

  // Mutation: give no `!!controls.can` to `landingPage`. Red.
  it("opens on the first page that the rail shows", () => {
    const html = show("pkg=p1", MIXED);
    expect(page(html)).toBe("Materials");
    expect(html).not.toContain(HIDDEN);
    expect(page(show("pkg=p1", { job: READS, material: READS }))).toBe("Jobs");
  });
  // Mutation: answer false for `nothing`. Red.
  it("a member who reads nothing gets one calm sentence, once, with no list, bar or rail", () => {
    const html = show("pkg=p1", NONE);
    expect(times(html, NO_RECORDS)).toBe(1);
    expect(html).not.toMatch(/data-stub-filter-bar|data-stub-node|aria-label="(Hide|Show) the pages"|data-page|yet\.<\/p><p/);
    expect(nodes).toHaveLength(0);
  });
  // A code screen can show CRM deals and open an approval card for each member, whatever the role is (BRAIN-8c).
  // Mutation 1: ask `pageObject` for a page with a code screen too. "draws" turns red.
  // Mutation 2: answer false for `core`. "no words above it" turns red.
  // Mutation 3: drop the core actions from `core`. "own data only" turns red.
  // Mutation 6: drop `isExportRead` from `usesOutside`. The row of an export (BRAIN-9b) turns red, here and below.
  it.each(OUTSIDE)("a code screen of outside data (%s) draws for a member who reads nothing, with no words above it", (uses) => {
    const board = { id: "deals", block: "code", screen: "deals", title: "Deals" };
    const withCode = (cells: object[], core: boolean) => ({
      ...TWO, views: [...TWO.views, board], pages: [{ id: "a", title: "Deals", cells }],
      actions: [...TWO.actions, ...(core ? [declares(uses)] : [])],
    }) as unknown as PackageDetail;
    const table = { view: "jobs" };
    const screen = { view: "deals" };
    const codeOf = (cells: object[], core: boolean, can: object | null = NONE) => {
      codeCells.length = 0;
      return show("pkg=p1", can ?? undefined, false, withCode(cells, core));
    };
    codeFlag.on = true;
    try {
      const mixed = codeOf([screen, table], true);
      expect(codeCells).toHaveLength(1);
      expect(times(mixed, HIDDEN)).toBe(1);
      expect(mixed).not.toContain(NO_RECORDS);
      const alone = codeOf([screen], true);
      expect(codeCells).toHaveLength(1);
      expect(alone).not.toMatch(/You cannot see|You can read/);
      // own data only: the screen draws, and the bar says why it is empty.
      expect(times(codeOf([screen], false), NO_RECORDS)).toBe(1);
      expect(codeCells).toHaveLength(1);
      // The control case: a table only still gives the calm sentence.
      expect(times(codeOf([table], true), NO_RECORDS)).toBe(1);
      expect(codeCells).toHaveLength(0);
      // The flag of the roles off: the page as before.
      expect(codeOf([screen, table], true, null)).not.toMatch(/You cannot see/);
    } finally {
      codeFlag.on = false;
    }
    // The client flag of the code view off: the code cell shows nothing, so the calm sentence stays.
    expect(times(codeOf([screen, table], true), NO_RECORDS)).toBe(1);
  });
  // BRAIN-8b-2. Mutation: drop `coreListOf` from `drawsOutside`. "a table of CRM deals" turns red.
  it("a table of CRM deals draws for a member who reads nothing here, with no words above it, no edit and no filter bar", () => {
    const deals = { id: "deals", block: "table", title: "Deals", source: { action: "deals_list" }, columns: ["name", "amount"] };
    const app = (cells: object[]) => ({
      ...TWO, views: [...TWO.views, deals], pages: [{ id: "a", title: "Deals", cells }, { id: "b", title: "Materials", cells: [{ view: "materials" }] }],
      nav: [{ title: "", rows: [{ page: "a", label: "Deals" }, { page: "b", label: "Materials" }] }],
      actions: [...TWO.actions, { id: "deals_list", uses: "crm.list_deals" }],
    }) as unknown as PackageDetail;
    const alone = show("pkg=p1", NONE, false, app([{ view: "deals" }]));
    expect(page(alone)).toBe("Deals");
    expect(times(alone, 'data-core-table="crm.list_deals"')).toBe(1);
    expect(alone).not.toMatch(/You cannot see|You can read|data-stub-filter-bar|data-stub-node/);
    const mixed = show("pkg=p1", NONE, false, app([{ view: "deals" }, { view: "jobs" }]));
    expect(times(mixed, 'data-core-table="crm.list_deals"')).toBe(1);
    expect(times(mixed, HIDDEN)).toBe(1);
    // The owner sees the same table, and no edit of an app record.
    const own = show("pkg=p1", undefined, true, app([{ view: "deals" }]));
    expect(times(own, 'data-core-table="crm.list_deals"')).toBe(1);
    expect(own).not.toMatch(/data-stub-filter-bar|data-stub-new/);
  });
  // Mutation 7: drop `readsCompany` from `usesOutside`. The rows of the connected server and of the API turn red, here and below.
  // Mutation 8: drop `connections === true` from `usesOutside`. "counts no read of a connected server" turns red.
  it("counts no read of a connected server while the org reads none", () => {
    const app = { ...TWO, connectionReads: undefined, views: [...TWO.views, { id: "deals", block: "code", screen: "deals", title: "Deals" }],
      pages: [{ id: "a", title: "Deals", cells: [{ view: "deals" }] }],
      actions: [...TWO.actions, { id: "molds", uses: "mcp:erp.list_molds" }] } as unknown as PackageDetail;
    codeFlag.on = true;
    try {
      expect(times(show("pkg=p1", NONE, false, app), NO_RECORDS)).toBe(1);
      expect(times(show("pkg=p1", NONE, false, { ...app, connectionReads: true }), NO_RECORDS)).toBe(0);
      // CONN-3: a tool of a workflow has the shape of an API read and no mark, so it is no read.
      const tool = { ...app, connectionReads: true, actions: [...TWO.actions, { id: "send", uses: "integration:mail.send" }] } as typeof app;
      expect(times(show("pkg=p1", NONE, false, tool), NO_RECORDS)).toBe(1);
    } finally {
      codeFlag.on = false;
    }
  });
  // Mutation 4: drop `usesOutside` from `objectOf`. "opens on the page that the member reads" turns red.
  // Mutation 5: drop `hidesRecords` from `countRows`. "asks no count" turns red.
  it.each(OUTSIDE)("a page with a code screen and a hidden table asks no count, and is first only when the app reads outside data (%s)", (uses) => {
    const app = (core: boolean) => ({
      ...TWO, views: [...TWO.views, { id: "own", block: "code", screen: "own", title: "Own" }],
      pages: [{ id: "p1", title: "Screen", cells: [{ view: "own" }, { view: "jobs" }] }, { id: "p2", title: "Materials", cells: [{ view: "materials" }] }],
      nav: [{ title: "", rows: [{ page: "p1", label: "Screen", count: true }, { page: "p2", label: "Materials", count: true }] }],
      actions: [...TWO.actions, ...(core ? [declares(uses)] : [])],
    }) as unknown as PackageDetail;
    codeFlag.on = true;
    try {
      expect(page(show("pkg=p1", MIXED, false, app(false)))).toBe("Materials");
      expect(counted.rows.map((x) => x.page)).toEqual(["p2"]);
      expect(page(show("pkg=p1", MIXED, false, app(true)))).toBe("Screen");
      expect(counted.rows.map((x) => [x.page, x.source === null])).toEqual([["p1", true], ["p2", false]]);
      // The owner, a reader and the roles off: each row has its count.
      for (const [can, owner] of [[undefined, true], [undefined, false], [{ job: READS, material: READS }, false]] as const) {
        show("pkg=p1", can, owner, app(true));
        expect(counted.rows.map((x) => [x.page, x.source === null])).toEqual([["p1", false], ["p2", false]]);
      }
    } finally {
      codeFlag.on = false;
    }
  });
  it("a member whose app needs an update reads that, once, and a role only when a part of the app did not change", () => {
    const UPDATE = "Ask the owner of the app to update it, then try again.";
    const moved = { ...NOTHING, changed: "read" };
    const all = show("pkg=p1", { job: moved, material: moved });
    expect(times(all, UPDATE)).toBe(1);
    expect(all).not.toContain("role");
    const one = show("pkg=p1&page=a", { job: moved, material: READS });
    expect(times(one, UPDATE)).toBe(1);
    // The bar speaks of the app and names both ways: an update for the jobs, and a role for the materials (SHARE-3a-2a).
    expect(times(one, "for a role")).toBe(1);
    expect(one).toContain("You can read a part of this app. Ask its owner to update the app, or for a role to change more.");
  });
  it("a hidden page by its address says so, with no filter, no count and no read", () => {
    const html = show("pkg=p1&page=a", MIXED);
    expect(times(html, HIDDEN)).toBe(1);
    expect(html).not.toMatch(/data-stub-filter-bar|data-header-count/);
    expect(nodes).toHaveLength(0);
    expect(show("pkg=p1&page=a", NONE)).toContain(NO_RECORDS);
  });
  it("the header of a hidden page draws no count, also with an old answer in the cache", () => {
    putCache(sourceKey(DOOR, { action: "object:job.list", args: { limit: 1 } }), withMeta([], { total: 0 }));
    expect(show("pkg=p1&page=a", { job: READS, material: READS })).toContain("data-header-count");
    expect(show("pkg=p1&page=a", MIXED)).not.toContain("data-header-count");
    clearCache();
  });
  it("a mixed page draws the block that the member reads, and says it of the others", () => {
    const html = show("pkg=p1&page=c", MIXED);
    expect(times(html, HIDDEN)).toBe(2);
    expect(nodes).toHaveLength(1);
  });
  it("the owner and the flag off keep each screen", () => {
    for (const owner of [true, false]) {
      const html = show("pkg=p1", undefined, owner);
      expect(page(html)).toBe("Jobs");
      expect(html).not.toMatch(/You cannot see/);
      expect(html).toContain("data-stub-filter-bar");
      show("pkg=p1&page=c", undefined, owner);
      expect(nodes).toHaveLength(3);
    }
  });
});

describe("the usual view", () => {
  it("draws the rail, the owner verbs, the end-date bar, the setup card and the list bar", () => {
    const html = draw("pkg=p1");
    expect(html).toMatch(/aria-label="(Hide|Show) the pages"/);
    expect(html).toContain("Open in Studio IDE");
    expect(html).toContain("data-stub-delete-app");
    expect(html).toContain("data-stub-lifetime");
    expect(html).toContain("data-stub-setup");
    expect(html).toContain("data-stub-filter-bar");
  });

  it("has no data-floor and no signed-in line", () => {
    const html = draw("pkg=p1");
    expect(html).not.toContain("data-floor");
    expect(html).not.toContain("Signed in as");
  });

  it("opens a record in the side panel, with the way to the full page", () => {
    const html = draw("pkg=p1&ro=job&rec=r1");
    expect(html).toContain('data-record-page="panel"');
    expect(html).toContain('aria-label="Open full page"');
  });
});

describe("the floor view (?floor=1)", () => {
  it("drops the rail, the owner verbs, the end-date bar, the setup card and the list bar", () => {
    const html = draw("pkg=p1&floor=1");
    expect(html).not.toMatch(/aria-label="(Hide|Show) the pages"/);
    expect(html).not.toContain('aria-label="Pages"');
    expect(html).not.toContain("Open in Studio IDE");
    expect(html).not.toContain("data-stub-delete-app");
    expect(html).not.toContain("data-stub-lifetime");
    expect(html).not.toContain("data-stub-setup");
    expect(html).not.toContain("data-stub-filter-bar");
  });

  it("keeps the cells of the page and the New button", () => {
    const html = draw("pkg=p1&floor=1");
    expect(html).toContain("data-stub-node");
    expect(html).toContain("data-stub-form");
    expect(html).toContain("data-stub-new");
  });

  it("puts data-floor on the root of the frame, once", () => {
    const html = draw("pkg=p1&floor=1");
    expect(html.match(/data-floor=""/g)).toHaveLength(1);
    expect(html.indexOf('data-floor=""')).toBeLessThan(html.indexOf('data-app-bar='));
  });

  it("names the member who is signed in, and says nothing of a shared device", () => {
    const html = draw("pkg=p1&floor=1");
    expect(html).toContain("Signed in as Asha Rao");
    expect(html.toLowerCase()).not.toContain("shared device");
  });

  it("drops the read-only line of a viewer from the app bar, with the rest of the owner bar", () => {
    expect(draw("pkg=p1", false)).toContain("data-app-bar-actions");
    expect(draw("pkg=p1&floor=1", false)).not.toContain("data-app-bar-actions");
    expect(draw("pkg=p1&floor=1")).not.toContain("data-app-bar-actions");
  });

  it("opens a record as the full page, with no way to the side panel", () => {
    const html = draw("pkg=p1&floor=1&ro=job&rec=r1");
    expect(html).toContain('data-record-page="full"');
    expect(html).not.toContain('data-record-page="panel"');
    expect(html).not.toContain('aria-label="Show in the side panel"');
    expect(html).not.toContain('aria-label="Open full page"');
    expect(html).toContain("data-stub-record");
    expect(html).toContain("Back to Today");
  });

  it("is off for any value but 1", () => {
    for (const q of ["floor=0", "floor=true", "floor=", "floor=11", "f.floor=1"]) {
      expect(draw(`pkg=p1&${q}`), q).not.toContain("data-floor");
    }
  });
});

describe("the page picker of the floor view (STU-D23a-2)", () => {
  const pagePick = () => picks.filter((p) => p.label === "Page").at(-1);

  it("draws in the floor view, with the rows of the rail and the page on screen", () => {
    const html = draw("pkg=p1&floor=1&page=done");
    expect(html).toContain('data-stub-select="Page"');
    expect(pagePick()?.value).toBe("done");
    expect(pagePick()?.options).toEqual([{ value: "today", label: "Today" }, { value: "done", label: "Done" }]);
  });

  it("draws for a viewer too, who reads the same pages", () => {
    expect(draw("pkg=p1&floor=1", false)).toContain('data-stub-select="Page"');
  });

  it("draws no picker in the usual view, where the rail picks", () => {
    expect(draw("pkg=p1")).not.toContain('data-stub-select="Page"');
    expect(picks.some((p) => p.label === "Page")).toBe(false);
  });

  it("draws no picker for an app with one page", () => {
    const one = { ...DETAIL, pages: [DETAIL.pages[0]] };
    expect(draw("pkg=p1&floor=1", true, one)).not.toContain('data-stub-select="Page"');
  });

  it("picks through setPage, as a row of the rail does, and keeps the floor view", () => {
    draw("pkg=p1&floor=1");
    pagePick()?.onChange("done");
    expect(nav.pushed).toHaveLength(1);
    const url = new URL(nav.pushed[0], "http://localhost");
    expect(url.pathname).toBe("/studio/package-preview");
    expect(url.searchParams.get("page")).toBe("done");
    expect(url.searchParams.get("floor")).toBe("1");
    expect(url.searchParams.get("pkg")).toBe("p1");
  });
});

describe("the queue (STU-LY-6)", () => {
  // The list read of the queue: the list view's own source with an empty bar. The pane reads the same key.
  const LIST = { action: "object:job.list", args: { limit: 100 } };
  const ROWS = [{ id: "r1", title: "Fix the press", status: "Open" }, { id: "r2", title: "Oil the belt", status: "Open" }];
  const QUEUE: PackageDetail = {
    ...DETAIL,
    // A hot text field is the search field of the bar (`searchKeyOf`).
    objects: DETAIL.objects.map((o) => ({ ...o, fields: o.fields.map((f) => (f.key === "title" ? { ...f, hot: true } : f)) })),
    views: [...DETAIL.views, { id: "item", block: "detail", object: "job", title: "The job" }],
    pages: [{ id: "q", title: "Queue", layout: "work_queue", regions: { list: ["jobs"], detail: ["item"] }, cells: [] }],
  };
  const drawQueue = (query: string, rows: unknown[] | null, actions = ACTIONS) => {
    if (rows) putCache(sourceKey(DOOR, LIST), rows);
    nav.query = query;
    return renderToStaticMarkup(createElement(AppFrame, {
      pkg: "p1", detail: { ...QUEUE, actions }, door: DOOR, controls: { owner: true, actions },
      onDeleted: () => {}, above: null,
    }));
  };
  beforeEach(() => clearCache());

  it("shows the chosen row in the pane, and opens no record panel", () => {
    const html = drawQueue("pkg=p1&page=q&sel=r2", ROWS);
    expect(html).toContain('data-queue-item="r2"');
    expect(html).toContain("Oil the belt");
    expect(html).not.toContain('data-record-page="panel"');
  });

  it("marks in the list the row that the pane shows (STU-LY-6c)", () => {
    expect(drawQueue("pkg=p1&page=q&sel=r2", ROWS)).toContain('data-stub-current="r2"');
    clearCache();
    // With no choice the pane shows the first row, so the list marks it.
    expect(drawQueue("pkg=p1&page=q", ROWS)).toContain('data-stub-current="r1"');
    clearCache();
    expect(drawQueue("pkg=p1&page=q&sel=gone", ROWS)).not.toContain("data-stub-current");
  });

  it("marks no row when the item view reads another object, so the pane shows no item", () => {
    putCache(sourceKey(DOOR, LIST), ROWS);
    nav.query = "pkg=p1&page=q";
    const views = QUEUE.views.map((v) => (v.id === "item" ? { ...v, object: "part" } : v));
    const objects = [...QUEUE.objects, { ...QUEUE.objects[0], id: "o2", name: "part", label: "Part" }];
    const actions = [...ACTIONS, { id: "parts", uses: "object:part.list" }, { id: "onePart", uses: "object:part.get" }];
    const html = renderToStaticMarkup(createElement(AppFrame, {
      pkg: "p1", detail: { ...QUEUE, views, objects, actions }, door: DOOR, controls: { owner: true, actions },
      onDeleted: () => {}, above: null,
    }));
    expect(html).toContain("The item and the list show different objects.");
    expect(html).toContain("data-stub-node");
    expect(html).not.toContain("data-stub-current");
  });

  it("shows no other record when the choice is not in the list, and says so", () => {
    const html = drawQueue("pkg=p1&page=q&sel=gone", ROWS);
    expect(html).not.toContain("data-queue-item");
    expect(html).toContain("That item is not in this list.");
  });

  it("says when the list holds only the first rows of the store", () => {
    const html = drawQueue("pkg=p1&page=q", withMeta([...ROWS], { total: 240 }));
    expect(html).toContain("Showing the first 2 of 240 records.");
  });

  it("shows no item beside All clear", () => {
    const html = drawQueue("pkg=p1&page=q", []);
    expect(html).toContain("All clear.");
    expect(html).not.toContain("data-queue-item");
  });

  it("links a list row to a choice, not to the record panel, with and without a get", () => {
    for (const actions of [ACTIONS, ACTIONS.filter((a) => a.id !== "peek")]) {
      nodes.length = 0;
      drawQueue("pkg=p1&page=q", ROWS, actions);
      const data = nodes[0]?.props.data as { openBase?: string; filterable?: boolean; sortable?: boolean };
      expect(data.openBase).toBe("?pkg=p1&page=q&sel=");
      expect(data.filterable).toBe(false);
      expect(data.sortable).toBe(false);
    }
  });

  it("reads the pane from the list source, so the bar search reaches both", () => {
    // The cache holds the list with no search. With a search the list reads another key and still loads,
    // so the pane loads too. A pane with its own read would show r1 from the unsearched rows.
    const html = drawQueue("pkg=p1&page=q&q=belt&sel=r1", ROWS);
    expect(html).not.toContain("data-queue-item");
    expect(html).toContain('aria-label="Loading the item"');
    expect(drawQueue("pkg=p1&page=q&sel=r1", null)).toContain('data-queue-item="r1"');
  });
});

describe("Previous and Next of the queue item (STU-LY-6b)", () => {
  const LIST = { action: "object:job.list", args: { limit: 100 } };
  const ROWS = [
    { id: "r1", title: "Fix the press" }, { id: "r2", title: "Oil the belt" }, { id: "r3", title: "Sweep the bay" },
  ];
  const QUEUE: PackageDetail = {
    ...DETAIL,
    objects: DETAIL.objects.map((o) => ({ ...o, fields: o.fields.map((f) => (f.key === "title" ? { ...f, hot: true } : f)) })),
    views: [...DETAIL.views, { id: "item", block: "detail", object: "job", title: "The job" }],
    pages: [{ id: "q", title: "Queue", layout: "work_queue", regions: { list: ["jobs"], detail: ["item"] }, cells: [] }],
  };
  const drawQueue = (query: string, rows: unknown[] | null) => {
    if (rows) putCache(sourceKey(DOOR, LIST), rows);
    nav.query = query;
    return renderToStaticMarkup(createElement(AppFrame, {
      pkg: "p1", detail: { ...QUEUE, actions: ACTIONS }, door: DOOR, controls: { owner: true, actions: ACTIONS },
      onDeleted: () => {}, above: null,
    }));
  };
  const button = (html: string, label: RegExp) => html.match(new RegExp(`<button[^>]*${label.source}[^>]*>`))?.[0] ?? "";
  // The open tag of the Next button: the word comes first, and the arrow after it.
  const nextTag = (html: string) => html.match(/(<button[^>]*>)Next<svg[^>]*lucide-chevron-right/)?.[1] ?? "";
  beforeEach(() => clearCache());

  it("says the place of the open item, and offers both steps in the middle", () => {
    const html = drawQueue("pkg=p1&page=q&sel=r2", ROWS);
    expect(html).toMatch(/data-queue-position="">2 of 3</);
    expect(button(html, /aria-label="Previous item"/)).not.toContain('disabled=""');
    expect(nextTag(html)).toMatch(/^<button/);
    expect(nextTag(html)).not.toContain('disabled=""');
  });

  it("stops at the ends: no Previous on the first item, no Next on the last", () => {
    expect(button(drawQueue("pkg=p1&page=q", ROWS), /aria-label="Previous item"/)).toContain('disabled=""');
    expect(drawQueue("pkg=p1&page=q", ROWS)).toMatch(/data-queue-position="">1 of 3</);
    const last = drawQueue("pkg=p1&page=q&sel=r3", ROWS);
    expect(last).toMatch(/data-queue-position="">3 of 3</);
    expect(nextTag(last)).toContain('disabled=""');
    expect(button(last, /aria-label="Previous item"/)).not.toContain('disabled=""');
  });

  it("says of the first N when the list holds only the first rows of the store", () => {
    const html = drawQueue("pkg=p1&page=q&sel=r2", withMeta([...ROWS], { total: 240 }));
    expect(html).toMatch(/data-queue-position="">2 of the first 3</);
  });

  it("draws no step when the item is not in the list, while the list loads, or beside All clear", () => {
    expect(drawQueue("pkg=p1&page=q&sel=gone", ROWS)).not.toContain("data-queue-position");
    // With a search the list reads another key, which is not in the cache, so the list and the item load.
    expect(drawQueue("pkg=p1&page=q&q=belt", ROWS)).not.toContain("data-queue-position");
    expect(drawQueue("pkg=p1&page=q", [])).not.toContain("data-queue-position");
  });
});


// L1b (task 4877): the code view. Mutations, each turns a named case red:
//   - drop `if (!CODE_SCREENS_ON) return null` -> "with the client flag off, the code cell is the not built card".
//   - pass `access="owner"` to the cell -> "passes the access of the package answer".
//   - draw `CustomScreen` or a frame in AppFrame -> "draws through CodeScreenCell, with no second compile".
describe("the code view (L1b)", () => {
  const CODE: PackageDetail = {
    ...DETAIL,
    views: [...DETAIL.views, { id: "kiosk", block: "code", screen: "kiosk", title: "Kiosk" }],
    pages: [{ id: "today", title: "Today", cells: [{ view: "jobs" }, { view: "kiosk" }] }],
  };

  function drawFlagged(owner: boolean): string {
    codeFlag.on = true;
    try {
      return draw("", owner, CODE);
    } finally {
      codeFlag.on = false;
    }
  }

  it("with the client flag off, the code cell is the not built card, and the other cells draw", () => {
    const html = draw("", true, CODE);
    expect(codeCells).toEqual([]);
    expect(html).toContain("This block is not built yet");
    expect(html).toContain("data-stub-node");
  });

  it("passes the access of the package answer, the screen, the package and the door of the app", () => {
    const owned = drawFlagged(true);
    expect(owned).toContain('data-stub-code="kiosk"');
    expect(owned).not.toContain("This block is not built yet");
    expect(codeCells).toHaveLength(1);
    expect(codeCells[0]).toMatchObject({ pkg: "p1", access: "owner", screen: "kiosk" });
    expect(codeCells[0].door).toBe(DOOR);
    codeCells.length = 0;
    drawFlagged(false);
    expect(codeCells).toHaveLength(1);
    expect(codeCells[0]).toMatchObject({ pkg: "p1", access: "viewer", screen: "kiosk" });
  });

  // The owner's report of 2026-12-10: after a publish, an open app page kept the old screen. Mutation: pass
  // `version={draft ? filesKey : null}` again -> red.
  it("keys the screen of a live app by the published version, so a publish reads it again", () => {
    const versionOf = (liveVersion: number | undefined, draftHash: string) => {
      codeCells.length = 0;
      codeFlag.on = true;
      try {
        draw("", true, { ...CODE, liveVersion, draftHash });
      } finally {
        codeFlag.on = false;
      }
      return codeCells[0].version;
    };
    expect(versionOf(2, "a")).not.toBeNull();
    expect(versionOf(3, "a")).not.toBe(versionOf(2, "a"));
    // A save of the draft moves the hash of the draft and no version, so the screen does not restart.
    expect(versionOf(2, "b")).toBe(versionOf(2, "a"));
    expect(versionOf(undefined, "a")).toBeNull();
  });

  it("draws through CodeScreenCell, with no second compile, bridge, door or frame", async () => {
    const { readFileSync } = await import("node:fs");
    const path = await import("node:path");
    const src = (rel: string) => readFileSync(path.resolve(__dirname, "../../..", rel), "utf8");
    const frame = src("app/studio/package-preview/AppFrame.tsx");
    const cell = src("components/studio/CodeScreenCell.tsx");
    expect(frame).toMatch(/case "code":[\s\S]*<CodeScreenCell pkg=\{pkg\} access=\{detail\.access\} from=\{draft \|\| detail\.draft \? "draft" : "live"\} screen=\{model\.screen\} door=\{door\} version=\{draft \? filesKey : liveScreenVersion\(detail\.liveVersion\)\}\s+stay=\{inside\} rights=\{screenRights\} pickWords=\{pickWordsOf\(detail\.name, detail\.objects\)\} \/>/);
    // STU-RUN-2: inside the editor, in Draft and in Live, a link of a screen does not leave. Else it loses unsaved code.
    expect(frame).toContain("const inside = draft || embedded;");
    for (const text of [frame, cell]) {
      expect(text).not.toMatch(/SandboxedHtml|<iframe|srcDoc|useCcBridge|screenDispatcher|screenCompile"|esbuild|createRealDoor|createDoorKeeper/);
    }
    expect(cell).toMatch(/<ScreenCellBoundary>[\s\S]*<ScreenRead/);
    expect(cell).toMatch(/<CustomScreen screenId=/);
    expect(cell).toContain('export const CODE_SCREENS_ON = process.env.NEXT_PUBLIC_STUDIO_CODE_SCREENS === "1";');
    expect(frame).toContain("if (!CODE_SCREENS_ON) return null;");
    expect(frame).not.toMatch(/<CustomScreen\b/);
  });
});

describe("the empty pass of the layout probe (LOOK-4b-3)", () => {
  const CODE: PackageDetail = {
    ...DETAIL,
    views: [...DETAIL.views, { id: "kiosk", block: "code", screen: "kiosk", title: "Kiosk" }],
    pages: [{ id: "today", title: "Today", cells: [{ view: "jobs" }, { view: "log" }, { view: "kiosk" }] }],
  };
  function drawCode(query: string): string {
    codeFlag.on = true;
    try {
      return draw(query, true, CODE);
    } finally {
      codeFlag.on = false;
    }
  }

  it("in the probe frame, marks each view and reads through the empty door", async () => {
    frame.framed = true;
    const html = drawCode("pkg=p1&layout_probe=empty");
    for (const id of ["jobs", "log", "kiosk"]) expect(html).toContain(`data-probe-view="${id}"`);
    expect(codeCells).toHaveLength(1);
    const door = codeCells[0].door as StudioDataDoor;
    expect(door).not.toBe(DOOR);
    expect(door.scope).not.toBe(DOOR.scope);
    expect(await door.read({ action: "object:job.list" })).toEqual([]);
  });

  it("marks no view and keeps the real door without the key, even in a frame", () => {
    frame.framed = true;
    const html = drawCode("pkg=p1");
    expect(html).not.toContain("data-probe-view");
    expect(codeCells[0].door).toBe(DOOR);
  });

  it("a page at the top of the window ignores the key", () => {
    const html = drawCode("pkg=p1&layout_probe=empty");
    expect(html).not.toContain("data-probe-view");
    expect(codeCells[0].door).toBe(DOOR);
  });
});

describe("framedNow (LOOK-4b-3)", () => {
  it("framedNow is false at the top of the window and true inside a frame", () => {
    const top: { top?: unknown } = {};
    top.top = top;
    vi.stubGlobal("window", top);
    try {
      expect(framedNow()).toBe(false);
      vi.stubGlobal("window", { top: {} });
      expect(framedNow()).toBe(true);
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
