/**
 * STU-LY-7c fence: "Open the list" keeps the filter of the tile and the period (task 5113, `studio_layouts.md` LY-7).
 *
 * The frame draws with `renderToStaticMarkup`, as in `AppFrame.period.test.ts`. The cache answers each read key from a
 * map, and the node prints its source, so the test reads the filter that reaches the door.
 *
 * Mutation 1: send the period range of the dashboard as all time on the list. "a date field" turns red.
 * Mutation 2: drop the subset check (own conditions outside the tile). "an own condition outside the tile" turns red.
 * Mutation 3: drop the MAX_FILTERS check. "over MAX_FILTERS" turns red.
 * Mutation 4: drop the bar-target check of the list page. "the bar of the list page reads another object" turns red.
 * Mutation 5: drop `more` from the list. "says that it shows the first rows" turns red.
 * Mutation 6: drop the floor-view check of `tileRead`. "the floor view" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ query: "" }));
const cache = vi.hoisted(() => ({ answer: ((): { data?: unknown; error?: string | null } => ({ data: [{ id: "r1" }] })) as (key: string) => { data?: unknown; error?: string | null } }));
const session = vi.hoisted(() => ({ email: "asha@example.com" as string | null }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => {}, replace: () => {} }),
  usePathname: () => "/studio/package-preview",
  useSearchParams: () => new URLSearchParams(nav.query),
}));
vi.mock("next-auth/react", () => ({
  useSession: () => ({ data: session.email ? { user: { email: session.email } } : null, status: session.email ? "authenticated" : "loading" }),
}));
vi.mock("@/components/AppShell", () => ({ useMobileDrawer: () => ({ open: () => {}, close: () => {} }) }));
vi.mock("@/lib/studio/useRailCounts", () => ({ useRailCounts: () => new Map() }));
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: (key: string | null) => {
    const a = cache.answer(key ?? "");
    return { data: a.data, error: a.error ?? null, refresh: () => {} };
  },
}));
vi.mock("@/components/GenerativeUINode", async () => {
  const react = await import("react");
  return {
    default: ({ spec }: { spec: { props: { source?: unknown } } }) =>
      react.createElement("i", { "data-stub-node": JSON.stringify({ source: spec.props.source }) }),
  };
});
vi.mock("@/components/studio/PackageLifetimeBar", async () => ({ default: () => null }));
vi.mock("@/components/studio/StudioNewButton", async () => ({ default: () => null }));
vi.mock("@/components/studio/StudioSavedViews", async () => ({ default: () => null, studioStripKey: () => "k" }));
vi.mock("@/components/ui/SelectButton", async () => {
  const react = await import("react");
  return { OFF_DEFAULT: "", default: (props: { label: string }) => react.createElement("i", { "data-stub-select": props.label }) };
});

import AppFrame from "./AppFrame";
import { type StudioDataDoor, withMeta } from "@/lib/studio/dataDoor";
import type { PackageDetail } from "@/lib/studio/realDoor";
import { MAX_FILTERS } from "@/lib/studio/viewBlocks";

const ACTIONS = [
  { id: "vagg", uses: "object:visit.aggregate" },
  { id: "vlist", uses: "object:visit.list" },
  { id: "nlist", uses: "object:note.list" },
];
const f = (key: string, type: string, label: string, extra: Record<string, unknown> = {}) => ({
  key, type, label, required: false, many: false, options: null, to: null, hot: true, ...extra,
});
const VISIT = {
  id: "o1", name: "visit", label: "Visit", rules: [],
  fields: [f("title", "text", "Title"), f("status", "select", "Status", { options: ["open", "done"] }), f("owner", "person", "Owner"),
    f("visited", "date", "Visit date")],
};
const NOTE = { id: "o2", name: "note", label: "Note", rules: [], fields: [f("body", "text", "Body")] };
const OPEN = { field: "status", op: "eq", value: "open" };
const count = (extra: Record<string, unknown> = {}) => ({ action: "vagg", args: { measures: [{ op: "count" }], ...extra } });

function detail(over: { views?: unknown[]; pages?: unknown[]; objects?: unknown[] } = {}): PackageDetail {
  return {
    id: "p1", name: "Visits", access: "owner", actions: ACTIONS,
    objects: (over.objects ?? [VISIT, NOTE]) as PackageDetail["objects"],
    views: (over.views ?? [
      { id: "open", block: "stat", title: "Open visits", source: count({ filter: [OPEN] }) },
      { id: "work", block: "table", object: "visit", title: "Due visits" },
      { id: "all", block: "table", object: "visit", title: "All visits" },
    ]) as PackageDetail["views"],
    pages: (over.pages ?? [
      { id: "home", title: "Home", layout: "dashboard", regions: { kpis: ["open"], worklist: ["work"] } },
      { id: "list", title: "List", cells: [{ view: "all" }] },
    ]) as PackageDetail["pages"],
    nav: [],
  };
}

const DOOR = { scope: "p1:live", read: async () => [], run: async () => ({ ok: true }) } as unknown as StudioDataDoor;

function draw(query: string, d: PackageDetail = detail()): string {
  nav.query = query;
  return renderToStaticMarkup(createElement(AppFrame, {
    pkg: "p1", detail: d, door: DOOR, controls: { owner: true, actions: ACTIONS }, onDeleted: () => {},
  }));
}

type Cond = { field: string; op: string; value: unknown };
/** The filter of the list read: the source of the stand-in node that reads `object:<name>.list`. */
function listFilter(html: string, object = "visit"): Cond[] | undefined {
  const nodes = [...html.matchAll(/data-stub-node="([^"]*)"/g)]
    .map((m) => JSON.parse(m[1].replace(/&quot;/g, '"').replace(/&amp;/g, "&")) as { source: { action: string; args: { filter?: Cond[] } } });
  const list = nodes.find((n) => n.source.action === `object:${object}.list`);
  return list ? list.source.args.filter ?? [] : undefined;
}
const ops = (c: Cond[] | undefined) => (c ?? []).map((x) => `${x.field}:${x.op}`);

beforeEach(() => {
  nav.query = "";
  session.email = "asha@example.com";
  cache.answer = () => ({ data: [{ id: "r1" }] });
});

describe("the list keeps the tile filter and the period", () => {
  it("a date field: the tile filter, then a day `gte` and a day `lte`, and a 'From' chip with Clear", () => {
    const html = draw("page=list&tile=open&tpage=home&tperiod=7d");
    const filter = listFilter(html);
    expect(ops(filter)).toEqual(["status:eq", "visited:gte", "visited:lte"]);
    expect(filter![0]).toEqual(OPEN);
    expect(String(filter![1].value)).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(html).toContain("From Open visits");
    expect(html).toContain('data-tile-from="open"');
    expect(html).toContain('aria-label="Clear the filter from Open visits"');
  });
  it("the period off: the tile filter only", () => {
    expect(listFilter(draw("page=list&tile=open&tpage=home"))).toEqual([OPEN]);
  });
  it("a datetime field: two instants, `gte` and `lt`, in UTC", () => {
    const objects = [{ ...VISIT, fields: [...VISIT.fields.filter((x) => x.key !== "visited"), f("created", "datetime", "Created")] }, NOTE];
    const html = draw("page=list&tile=open&tpage=home&tperiod=30d", detail({ objects }));
    const filter = listFilter(html);
    expect(ops(filter)).toEqual(["status:eq", "created:gte", "created:lt"]);
    expect(String(filter![1].value)).toMatch(/Z$/);
    expect(String(filter![2].value)).toMatch(/Z$/);
    expect(listFilter(draw("page=list&tile=open&tpage=home", detail({ objects })))).toEqual([OPEN]);
  });
  // What this covers: only the LIST side. A tile filter with `me` reaches the list as the email. The tile's own
  // aggregate read still sends a literal `me` (older behaviour), and the server refuses it. So on a live app a
  // "my" tile does not load, and a tile that does not load draws no link. This test stubs that read as a success.
  it("the list side only: a `me` in the tile filter reaches the list as the email", () => {
    const views = [
      { id: "open", block: "stat", title: "My visits", source: count({ filter: [{ field: "owner", op: "eq", value: "me" }] }) },
      { id: "all", block: "table", object: "visit", title: "All visits" },
    ];
    const d = detail({ views, pages: [{ id: "home", layout: "dashboard", regions: { kpis: ["open"] } }, { id: "list", cells: [{ view: "all" }] }] });
    expect(listFilter(draw("page=list&tile=open&tpage=home", d))).toEqual([{ field: "owner", op: "eq", value: "asha@example.com" }]);
    // No email yet: the tile gives no link, and the list keeps no tile filter.
    session.email = null;
    expect(draw("page=home", d)).not.toContain("Open the list");
    expect(draw("page=list&tile=open&tpage=home", d)).not.toContain("data-tile-from");
  });
  it("a list without the tile keys keeps its own read, and a bar chip joins after the tile", () => {
    expect(listFilter(draw("page=list"))).toEqual([]);
    expect(ops(listFilter(draw("page=list&tile=open&tpage=home&f.status=done")))).toEqual(["status:eq", "status:eq"]);
  });
});

describe("the list view's own filter", () => {
  const withOwn = (own: Cond[]) => detail({ views: [
    { id: "open", block: "stat", title: "Open visits", source: count({ filter: [OPEN] }) },
    { id: "work", block: "table", object: "visit", title: "Due visits" },
    { id: "all", block: "table", title: "Open list", source: { action: "vlist", args: { filter: own } } },
  ] });
  it("an own condition that is in the tile filter is sent once", () => {
    const d = withOwn([OPEN]);
    expect(draw("page=home", d)).toContain("Open the list: Open visits");
    expect(ops(listFilter(draw("page=list&tile=open&tpage=home&tperiod=7d", d)))).toEqual(["status:eq", "visited:gte", "visited:lte"]);
  });
  it("an own condition outside the tile gives no link, and the keys add nothing", () => {
    const d = withOwn([{ field: "status", op: "eq", value: "done" }]);
    expect(draw("page=home", d)).not.toContain("Open the list");
    const html = draw("page=list&tile=open&tpage=home&tperiod=7d", d);
    expect(listFilter(html)).toEqual([{ field: "status", op: "eq", value: "done" }]);
    expect(html).not.toContain("data-tile-from");
  });
});

describe("over MAX_FILTERS conditions", () => {
  const many = (n: number) => Array.from({ length: n }, (_, i) => ({ field: "title", op: "ne", value: `x${i}` }));
  const tile = (filter: Cond[]) => detail({ views: [
    { id: "open", block: "stat", title: "Open visits", source: count({ filter }) },
    { id: "all", block: "table", object: "visit", title: "All visits" },
  ], pages: [{ id: "home", layout: "dashboard", regions: { kpis: ["open"] } }, { id: "list", cells: [{ view: "all" }] }] });
  it("a join of MAX_FILTERS keeps the link, and one more takes it away", () => {
    expect(draw("page=home", tile(many(MAX_FILTERS)))).toContain("Open the list");
    expect(listFilter(draw("page=list&tile=open&tpage=home", tile(many(MAX_FILTERS))))).toHaveLength(MAX_FILTERS);
    expect(draw("page=home", tile(many(MAX_FILTERS + 1)))).not.toContain("Open the list");
    expect(listFilter(draw("page=list&tile=open&tpage=home", tile(many(MAX_FILTERS + 1))))).toEqual([]);
  });
});

describe("the bar of the list page reads the object of the tile", () => {
  it("no link when the first table of the page reads another object, though a later one lists the tile's", () => {
    const views = [...(detail().views as unknown[]), { id: "notes", block: "table", object: "note", title: "Notes" }];
    const d = detail({ views, pages: [
      { id: "home", layout: "dashboard", regions: { kpis: ["open"], worklist: ["work"] } },
      { id: "list", cells: [{ view: "notes" }, { view: "all" }] },
    ] });
    expect(draw("page=home", d)).not.toContain("Open the list");
    const html = draw("page=list&tile=open&tpage=home", d);
    expect(listFilter(html)).toEqual([]);
    expect(listFilter(html, "note")).toEqual([]);
  });
  it("a tile key on a page that the tile does not open, or a tile of another page, does nothing", () => {
    expect(listFilter(draw("page=list&tile=open&tpage=list"))).toEqual([]);
    expect(listFilter(draw("page=list&tile=all&tpage=home"))).toEqual([]);
    expect(draw("page=list&tile=nope&tpage=home")).not.toContain("data-tile-from");
  });
});

describe("a loading, refused or failed tile has no link", () => {
  it("draws no link while the tile loads, is refused or fails", () => {
    cache.answer = (key) => (key.includes("aggregate") ? { data: undefined, error: null } : { data: [{ id: "r1" }] });
    expect(draw("page=home")).not.toContain("Open the list");
    cache.answer = (key) => (key.includes("aggregate") ? { data: undefined, error: "You cannot open this app." } : { data: [{ id: "r1" }] });
    expect(draw("page=home")).not.toContain("Open the list");
    cache.answer = (key) => (key.includes("aggregate") ? { data: undefined, error: "Failed to fetch" } : { data: [{ id: "r1" }] });
    expect(draw("page=home")).not.toContain("Open the list");
  });
});

describe("a list over 100 rows says that it shows the first rows", () => {
  const big = () => ({ data: withMeta(Array.from({ length: 100 }, (_, i) => ({ id: `r${i}` })), { total: 340 }) });
  it("a grid page opened from a tile says so", () => {
    cache.answer = (key) => (key.includes(".list") ? big() : { data: [{ id: "r1" }] });
    expect(draw("page=list&tile=open&tpage=home")).toContain("Showing the first 100 of 340 records.");
  });
  it("a table workspace opened from a tile says so in its count line", () => {
    cache.answer = (key) => (key.includes(".list") ? big() : { data: [{ id: "r1" }] });
    const d = detail({ pages: [
      { id: "home", layout: "dashboard", regions: { kpis: ["open"], worklist: ["work"] } },
      { id: "ws", title: "Visits", layout: "table_workspace", regions: { main: ["all"] } },
    ] });
    const html = draw("page=ws&tile=open&tpage=home", d);
    expect(html).toContain("100 visits match the filters");
    expect(html).toContain("Showing the first 100 of 340 records.");
    // The same list with no tile keeps its count line only, as before.
    expect(draw("page=ws", d)).not.toContain("Showing the first");
  });
});

describe("the floor view", () => {
  it("draws the tile with no link, because the floor list has no bar, and the list ignores the tile keys", () => {
    const home = draw("page=home&floor=1");
    expect(home).toContain("object:visit.aggregate");
    expect(home).not.toContain("Open the list");
    const list = draw("page=list&floor=1&tile=open&tpage=home&tperiod=7d");
    expect(list).not.toContain("data-tile-from");
    expect(listFilter(list)).toEqual([]);
  });
});
