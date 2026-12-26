/**
 * STU-LY-7b fence: the strict period of a dashboard in the app frame (task 3353, rules 1 to 6).
 *
 * The frame draws with `renderToStaticMarkup`. The cache is a stand-in that answers each read key from a map, so
 * the test sees each source that the frame sends. The node is a stand-in that prints its source and its data.
 *
 * Mutation 1: show the control when one tile has the field (`some` for `every`). "a mixed-field dashboard" turns red.
 * Mutation 2: cut the tiles by `state.period` with no control. "filters nothing" turns red.
 * Mutation 3: draw the link of a failed tile. "a refused or failed tile has no link" turns red.
 * Mutation 4: drop `period={periodText}` from the worklist. "an empty worklist names the period" turns red.
 * Mutation 5: read the object of a tile from `viewObjectName`. "a stat that declares another object" turns red.
 * Mutation 6: let the link take a list view that `mapView` cannot draw. "the target cannot draw the list" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ query: "" }));
/** Each read key that the frame asked for, and the answer of the stand-in cache. */
const cache = vi.hoisted(() => ({ keys: [] as string[], answer: ((): { data?: unknown; error?: string | null } => ({ data: [{ id: "r1" }] })) as (key: string) => { data?: unknown; error?: string | null } }));
const picks = vi.hoisted(() => [] as Array<{ label: string; value: string }>);

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => {}, replace: () => {} }),
  usePathname: () => "/studio/package-preview",
  useSearchParams: () => new URLSearchParams(nav.query),
}));
vi.mock("next-auth/react", () => ({ useSession: () => ({ data: { user: { email: "asha@example.com" } }, status: "authenticated" }) }));
vi.mock("@/components/AppShell", () => ({ useMobileDrawer: () => ({ open: () => {}, close: () => {} }) }));
vi.mock("@/lib/studio/useRailCounts", () => ({ useRailCounts: () => new Map() }));
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: (key: string | null) => {
    if (key) cache.keys.push(key);
    const a = cache.answer(key ?? "");
    return { data: a.data, error: a.error ?? null, refresh: () => {} };
  },
}));
vi.mock("@/components/GenerativeUINode", async () => {
  const react = await import("react");
  return {
    default: ({ spec }: { spec: { props: { source?: unknown; data?: unknown } } }) =>
      react.createElement("i", { "data-stub-node": JSON.stringify({ source: spec.props.source, data: spec.props.data }) }),
  };
});
vi.mock("@/components/studio/PackageLifetimeBar", async () => ({ default: () => null }));
vi.mock("@/components/studio/StudioNewButton", async () => ({ default: () => null }));
vi.mock("@/components/ui/SelectButton", async () => {
  const react = await import("react");
  return {
    default: (props: { label: string; value: string }) => {
      picks.push(props);
      return react.createElement("i", { "data-stub-select": props.label, "data-value": props.value });
    },
  };
});

import AppFrame from "./AppFrame";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import type { PackageDetail } from "@/lib/studio/realDoor";
import { MAX_FILTERS } from "@/lib/studio/viewBlocks";

const ACTIONS = [
  { id: "vagg", uses: "object:visit.aggregate" },
  { id: "vlist", uses: "object:visit.list" },
  { id: "nagg", uses: "object:note.aggregate" },
  { id: "nlist", uses: "object:note.list" },
];
const f = (key: string, type: string, label: string, hot = true) => ({ key, type, label, required: false, many: false, options: null, to: null, hot });
const OBJECTS = [
  { id: "o1", name: "visit", label: "Visit", rules: [], fields: [f("title", "text", "Title"), f("visited", "date", "Visit date"), f("created", "datetime", "Created")] },
  { id: "o2", name: "note", label: "Note", rules: [], fields: [f("body", "text", "Body"), f("created", "datetime", "Created")] },
  { id: "o3", name: "plain", label: "Plain", rules: [], fields: [f("body", "text", "Body")] },
];
const count = (action: string, extra: Record<string, unknown> = {}) => ({ action, args: { measures: [{ op: "count" }], ...extra } });

function detail(over: { views?: unknown[]; pages?: unknown[]; objects?: unknown[] } = {}): PackageDetail {
  return {
    id: "p1", name: "Visits", access: "owner", actions: ACTIONS,
    objects: (over.objects ?? OBJECTS) as PackageDetail["objects"],
    views: (over.views ?? [
      { id: "open", block: "stat", title: "Open visits", target: 50, source: count("vagg") },
      { id: "byday", block: "chart", title: "By day", source: count("vagg", { kind: "bar", group_by: { field: "visited", bucket: "day" } }) },
      { id: "work", block: "table", object: "visit", title: "Due visits" },
      { id: "all", block: "table", object: "visit", title: "All visits" },
    ]) as PackageDetail["views"],
    pages: (over.pages ?? [
      { id: "home", title: "Home", layout: "dashboard", regions: { kpis: ["open"], charts: ["byday"], worklist: ["work"] } },
      { id: "list", title: "List", cells: [{ view: "all" }] },
    ]) as PackageDetail["pages"],
    nav: [],
  };
}

const DOOR = { scope: "p1:live", read: async () => [], run: async () => ({ ok: true }) } as unknown as StudioDataDoor;

function draw(query: string, d: PackageDetail = detail(), actions = ACTIONS): string {
  nav.query = query;
  return renderToStaticMarkup(createElement(AppFrame, {
    pkg: "p1", detail: { ...d, actions }, door: DOOR, controls: { owner: true, actions }, onDeleted: () => {},
  }));
}

/** The sources of the stand-in nodes, by the action they read. */
const sources = (html: string) => [...html.matchAll(/data-stub-node="([^"]*)"/g)]
  .map((m) => JSON.parse(m[1].replace(/&quot;/g, '"').replace(/&amp;/g, "&")) as { source: { action: string; args: { filter?: unknown[] } }; data: Record<string, unknown> });
const periodPick = () => picks.find((p) => p.label.startsWith("Period of the dashboard"));

beforeEach(() => {
  nav.query = "";
  cache.keys.length = 0;
  cache.answer = () => ({ data: [{ id: "r1" }] });
  picks.length = 0;
});

describe("rule 1: one date field for every tile", () => {
  it("shows the control with the name of the shared field, when every tile and the worklist have it", () => {
    const html = draw("page=home");
    expect(html).toContain("data-dashboard-period");
    expect(html).toContain('data-period-field="visited"');
    expect(html).toContain("By Visit date");
    expect(periodPick()?.label).toBe("Period of the dashboard, by Visit date");
  });
  // SHARE-1g-2. Mutation: drop the `hidesRecords` of `periodOf`. Red.
  it("a tile that the member does not see does not take the period from the others", () => {
    nav.query = "page=home";
    const views = [{ id: "open", block: "stat", title: "Open visits", source: count("vagg") }, { id: "plain", block: "table", object: "plain", title: "Plain" }];
    const d = detail({ views, pages: [{ id: "home", layout: "dashboard", regions: { kpis: ["open"], worklist: ["plain"] } }] });
    const reads = (unread: string[]) => ({ verbs: ["list"], closed: [], unread, noNew: [] });
    const show = (plain: string[]) => renderToStaticMarkup(createElement(AppFrame, { pkg: "p1", detail: { ...d, access: "viewer" }, door: DOOR, onDeleted: () => {},
      controls: { owner: false, actions: ACTIONS, can: { visit: reads([]), plain: { ...reads(plain), verbs: plain.length ? [] : ["list"] } } } }));
    expect(show(["body"])).toContain("data-dashboard-period");
    expect(show([])).not.toContain("data-dashboard-period");
  });
  it("a mixed-field dashboard has no control, and ?period= filters nothing", () => {
    const views = [
      { id: "open", block: "stat", title: "Open visits", source: count("vagg") },
      { id: "notes", block: "stat", title: "Notes", source: count("nagg") },
      { id: "work", block: "table", object: "visit", title: "Due visits" },
    ];
    const objects = [OBJECTS[0], { ...OBJECTS[1], fields: [f("body", "text", "Body"), f("written", "date", "Written")] }];
    const d = detail({ views, objects, pages: [{ id: "home", layout: "dashboard", regions: { kpis: ["open", "notes"], worklist: ["work"] } }] });
    const html = draw("page=home&period=7d", d);
    expect(html).not.toContain("data-dashboard-period");
    expect(periodPick()).toBeUndefined();
    for (const s of sources(html)) expect(JSON.stringify(s.source.args.filter ?? [])).not.toContain("gte");
  });
  it("a shared key on two objects shows the control: both read `created`", () => {
    const views = [
      { id: "open", block: "stat", title: "Open visits", source: count("vagg") },
      { id: "notes", block: "stat", title: "Notes", source: count("nagg") },
    ];
    const html = draw("page=home&period=7d", detail({ views, pages: [{ id: "home", layout: "dashboard", regions: { kpis: ["open", "notes"] } }] }));
    expect(html).toContain('data-period-field="created"');
    const s = sources(html);
    expect(s).toHaveLength(2);
    for (const x of s) expect(x.source.args.filter).toHaveLength(2);
  });
  it("a worklist on an object with no date field takes the control away", () => {
    const views = [
      { id: "open", block: "stat", title: "Open visits", source: count("vagg") },
      { id: "work", block: "table", object: "plain", title: "Plain rows" },
    ];
    const html = draw("page=home&period=7d", detail({ views, pages: [{ id: "home", layout: "dashboard", regions: { kpis: ["open"], worklist: ["work"] } }] }));
    expect(html).not.toContain("data-dashboard-period");
  });
});

describe("rule 2: the range that reaches the store", () => {
  it("each tile and the worklist get a lower and an upper bound on the one field", () => {
    const html = draw("page=home&period=7d");
    const s = sources(html);
    expect(s.length).toBe(3);
    for (const x of s) {
      const conds = (x.source.args.filter ?? []) as Array<{ field: string; op: string; value: string }>;
      expect(conds.map((c) => `${c.field}:${c.op}`)).toEqual(["visited:gte", "visited:lte"]);
      expect(conds[0].value).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    }
    // The read keys that the cache got hold the same filter, so the request carries it.
    expect(cache.keys.some((k) => k.includes('"op":"lte"'))).toBe(true);
  });
  it("all time sends no period condition", () => {
    for (const x of sources(draw("page=home"))) expect(x.source.args.filter ?? []).toEqual([]);
  });
});

describe("rule 3: a cut stat has no trend and no target", () => {
  it("marks the stat node under a period, and not under all time", () => {
    const cut = sources(draw("page=home&period=30d")).find((x) => x.source.action === "object:visit.aggregate" && x.data?.measure !== undefined);
    expect(cut?.data.period).toBe(true);
    const all = sources(draw("page=home")).find((x) => x.data?.measure !== undefined);
    expect(all?.data.period).toBeUndefined();
    expect(all?.data.target).toBe(50);
  });
});

describe("rule 4: the link of a tile", () => {
  it("opens the list page, with its own name, and draws no note: the list keeps the period (STU-LY-7c)", () => {
    const html = draw("page=home&period=7d");
    expect(html).toContain('aria-label="Open the list: Open visits"');
    expect(html).toContain('aria-label="Open the list: By day"');
    expect(html).not.toContain("does not keep this period");
    expect(html).not.toContain("data-period-note");
  });
  it("under all time it says nothing of the period", () => {
    const html = draw("page=home");
    expect(html).toContain("Open the list: Open visits");
    expect(html).not.toContain("data-period-note");
  });
  it("a list only in a later tab or a side panel gives no link", () => {
    const pages = [
      { id: "home", layout: "dashboard", regions: { kpis: ["open"], charts: ["byday"], worklist: ["work"] } },
      { id: "tabs", title: "Tabs", tabs: [{ id: "a", title: "A", cells: [{ view: "open" }] }, { id: "b", title: "B", cells: [{ view: "all" }] }] },
    ];
    expect(draw("page=home", detail({ pages }))).not.toContain("Open the list");
  });
  it("a refused or failed tile has no link", () => {
    cache.answer = (key) => (key.includes("aggregate") ? { data: undefined, error: "You cannot open this app." } : { data: [{ id: "r1" }] });
    expect(draw("page=home")).not.toContain("Open the list");
    cache.answer = (key) => (key.includes("aggregate") ? { data: undefined, error: "Failed to fetch" } : { data: [{ id: "r1" }] });
    expect(draw("page=home")).not.toContain("Open the list");
  });
});

describe("B1: a group by the period field that the period cuts", () => {
  const objects = [{ ...OBJECTS[0], fields: [f("title", "text", "Title"), f("created", "datetime", "Created")] }];
  const page = [{ id: "home", layout: "dashboard", regions: { kpis: ["open"], charts: ["byday"] } }];
  const views = (group: unknown) => [
    { id: "open", block: "stat", title: "Open visits", source: count("vagg") },
    { id: "byday", block: "chart", title: "By day", source: count("vagg", { kind: "bar", group_by: group }) },
  ];
  it("a chart grouped by the datetime period field, by day or by month, has no control, and ?period= filters nothing", () => {
    for (const group of [{ field: "created", bucket: "day" }, { field: "created", bucket: "month" }, { field: "created" }]) {
      const html = draw("page=home&period=7d", detail({ views: views(group), objects, pages: page }));
      expect(html, JSON.stringify(group)).not.toContain("data-dashboard-period");
      for (const x of sources(html)) expect(x.source.args.filter ?? []).toEqual([]);
    }
  });
  it("a chart grouped by the date period field by day keeps the control", () => {
    expect(draw("page=home&period=7d")).toContain('data-period-field="visited"');
  });
});

describe("B2: the object that a tile reads", () => {
  it("a stat that declares another object than its action reads has no control and no link", () => {
    const views = [
      { id: "open", block: "stat", object: "note", title: "Open visits", source: count("vagg") },
      { id: "work", block: "table", object: "visit", title: "Due visits" },
      { id: "all", block: "table", object: "visit", title: "All visits" },
    ];
    const html = draw("page=home&period=7d", detail({ views, pages: [
      { id: "home", layout: "dashboard", regions: { kpis: ["open"], worklist: ["work"] } }, { id: "list", cells: [{ view: "all" }] },
    ] }));
    expect(html).not.toContain("data-dashboard-period");
    expect(html).not.toContain("Open the list");
  });
  it("a stat that names no object takes the period and the link from the object of its action", () => {
    const html = draw("page=home&period=7d");
    expect(html).toContain('data-period-field="visited"');
    expect(html).toContain("Open the list: Open visits");
  });
});

describe("B3: the link shows only when the target draws the list", () => {
  const pages = (target: unknown) => [{ id: "home", layout: "dashboard", regions: { kpis: ["open"], charts: ["byday"], worklist: ["work"] } }, target];
  it("no link when the app does not declare the list action of the object", () => {
    const actions = ACTIONS.filter((a) => a.id !== "vlist");
    expect(draw("page=home", detail(), actions)).not.toContain("Open the list");
  });
  it("no link to a board with no lane field", () => {
    const views = [...(detail().views as unknown[]).filter((v) => (v as { id: string }).id !== "all"), { id: "all", block: "board", object: "visit", title: "Board" }];
    expect(draw("page=home", detail({ views, pages: pages({ id: "list", cells: [{ view: "all" }] }) }))).not.toContain("Open the list");
  });
  it("no link to a list view that names no object", () => {
    const views = [...(detail().views as unknown[]).filter((v) => (v as { id: string }).id !== "all"), { id: "all", block: "table", title: "Nothing" }];
    expect(draw("page=home", detail({ views, pages: pages({ id: "list", cells: [{ view: "all" }] }) }))).not.toContain("Open the list");
  });
});

describe("rule 5: an empty worklist names the period", () => {
  it("says that nothing is in this period, not 'No ... yet'", () => {
    cache.answer = (key) => (key.includes(".list") ? { data: [] } : { data: [{ id: "r1" }] });
    const html = draw("page=home&period=7d");
    expect(html).toContain("No due visits in the last 7 days.");
    expect(html).not.toContain("No due visits yet.");
    expect(draw("page=home")).toContain("No due visits yet.");
  });
});

describe("rule 6: a view with MAX_FILTERS filters", () => {
  it("has no control and no error tile under a period", () => {
    const full = Array.from({ length: MAX_FILTERS }, (_, i) => ({ field: "title", op: "ne", value: `x${i}` }));
    const views = [
      { id: "open", block: "stat", title: "Open visits", source: count("vagg", { filter: full }) },
      { id: "work", block: "table", object: "visit", title: "Due visits" },
    ];
    const html = draw("page=home&period=7d", detail({ views, pages: [{ id: "home", layout: "dashboard", regions: { kpis: ["open"], worklist: ["work"] } }, { id: "list", cells: [{ view: "work" }] }] }));
    expect(html).not.toContain("data-dashboard-period");
    const stat = sources(html).find((x) => x.source.action === "object:visit.aggregate");
    expect(stat?.source.args.filter).toHaveLength(MAX_FILTERS);
    expect(html).not.toContain('role="alert"');
  });
});
