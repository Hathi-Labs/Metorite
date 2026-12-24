/**
 * STU-LY-7c-2 fence: a click on a group of a chart tile opens the list of that group (task 5113, `studio_layouts.md` LY-7).
 *
 * The frame draws with `renderToStaticMarkup`, as in `AppFrame.tileLink.test.ts`. The stand-in node prints its source,
 * and the bucket that the chart pick of the frame gives for a few group keys.
 *
 * Mutation 1: drop the bucket conditions from the list read. "the list of one group" turns red.
 * Mutation 2: give a stat tile a chart pick. "a stat tile" turns red.
 * Mutation 3: drop the MAX_FILTERS check for a group. "a group that does not fit" turns red.
 * Mutation 4: keep the tile filter when the bucket builds nothing. "a bucket that builds nothing" turns red.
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
const SAMPLE = vi.hoisted(() => ["open", "done", "gone", null, "2026-11", "2026-11-03", true, false]);
vi.mock("@/components/GenerativeUINode", async () => {
  const react = await import("react");
  const { ChartPickContext } = await import("@/lib/studio/chartPickContext");
  return {
    default: function Stub({ spec }: { spec: { props: { source?: unknown } } }) {
      const pick = react.useContext(ChartPickContext);
      const buckets = pick ? SAMPLE.map((key) => pick.bucketOf({ key, count: 1, values: [1] })) : null;
      return react.createElement("i", {
        "data-stub-node": JSON.stringify({ source: spec.props.source }),
        ...(buckets ? { "data-stub-pick": JSON.stringify(buckets) } : {}),
      });
    },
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

const PAID = f("paid", "checkbox", "Paid");
const chart = (id: string, kind: string, groupBy: Record<string, unknown>, filter: Cond[] = []) => ({
  id, block: "chart", title: id === "byst" ? "Visits by status" : id,
  source: count({ kind, group_by: groupBy, ...(filter.length ? { filter } : {}) }),
});
function dash(tiles: unknown[]): PackageDetail {
  return detail({
    objects: [{ ...VISIT, fields: [...VISIT.fields, PAID] }, NOTE],
    views: [...tiles, { id: "all", block: "table", object: "visit", title: "All visits" }],
    pages: [
      { id: "home", layout: "dashboard", regions: { kpis: (tiles as { id: string }[]).map((t) => t.id) } },
      { id: "list", title: "List", cells: [{ view: "all" }] },
    ],
  });
}
/** The buckets that the pick of the first chart gives for `SAMPLE`, or `null` with no pick. */
function picks(html: string): (string | null)[] | null {
  const m = /data-stub-pick="([^"]*)"/.exec(html);
  return m ? (JSON.parse(m[1].replace(/&quot;/g, '"')) as (string | null)[]) : null;
}

describe("the chart pick of a dashboard tile", () => {
  it("a select group: a bucket for an option and for no value, none for a value that is no option", () => {
    const b = picks(draw("page=home", dash([chart("byst", "bar", { field: "status" })])));
    expect(b).toEqual(["v.open", "v.done", null, "e", null, null, null, null]);
  });
  it("a date group by month and a checkbox group", () => {
    expect(picks(draw("page=home", dash([chart("bym", "line", { field: "visited", bucket: "month" })]))))
      .toEqual([null, null, null, "e", "v.2026-11", null, null, null]);
    expect(picks(draw("page=home", dash([chart("bypaid", "donut", { field: "paid" })]))))
      .toEqual([null, null, null, null, null, null, "v.true", "v.false"]);
  });
  it("a stat tile, a scatter chart, and a chart with no group take no pick", () => {
    const stat = { id: "open", block: "stat", title: "Open visits", source: count({ filter: [OPEN] }) };
    expect(picks(draw("page=home", dash([stat])))).toBeNull();
    expect(picks(draw("page=home", dash([chart("sc", "scatter", { field: "status" })])))).toBeNull();
    expect(picks(draw("page=home", dash([{ id: "ng", block: "chart", title: "All", source: count({ kind: "bar" }) }])))).toEqual(
      [null, null, null, null, null, null, null, null]);
  });
  it("a tile with no list link takes no pick", () => {
    const d = dash([chart("byst", "bar", { field: "status" })]);
    expect(picks(draw("page=home&floor=1", d))).toBeNull();
  });
  it("a group that does not fit MAX_FILTERS takes no bucket, and the tile keeps its own link", () => {
    const many = Array.from({ length: MAX_FILTERS - 1 }, (_, i) => ({ field: "title", op: "ne", value: `x${i}` }));
    const html = draw("page=home", dash([chart("bym", "bar", { field: "visited", bucket: "month" }, many)]));
    expect(html).toContain("Open the list: bym");
    // A month takes two conditions, and no value takes one.
    expect(picks(html)).toEqual([null, null, null, "e", null, null, null, null]);
  });
});

describe("the list of one group", () => {
  const d = dash([chart("byst", "bar", { field: "status" }, [{ field: "title", op: "ne", value: "x" }])]);
  it("keeps the tile filter, then the conditions of the group, with a chip that names the group", () => {
    const html = draw("page=list&tile=byst&tpage=home&bucket=v.done", d);
    expect(listFilter(html)).toEqual([{ field: "title", op: "ne", value: "x" }, { field: "status", op: "eq", value: "done" }]);
    expect(html).toContain("From Visits by status: Status: done");
    expect(html).toContain('aria-label="Clear the filter from Visits by status"');
  });
  it("the group with no value is is_empty, and a period comes before the group", () => {
    const filter = listFilter(draw("page=list&tile=byst&tpage=home&tperiod=7d&bucket=e", d));
    expect(ops(filter)).toEqual(["title:ne", "visited:gte", "visited:lte", "status:is_empty"]);
  });
  it("a month of a date is a gte and a lte", () => {
    const m = dash([chart("bym", "bar", { field: "visited", bucket: "month" })]);
    expect(listFilter(draw("page=list&tile=bym&tpage=home&bucket=v.2026-02", m))).toEqual([
      { field: "visited", op: "gte", value: "2026-02-01" }, { field: "visited", op: "lte", value: "2026-02-28" }]);
  });
  it("a bucket that builds nothing keeps no tile filter and no chip", () => {
    for (const q of ["bucket=v.gone", "bucket=v.2026-02"]) {
      const html = draw(`page=list&tile=byst&tpage=home&${q}`, d);
      expect(listFilter(html)).toEqual([]);
      expect(html).not.toContain("data-tile-from");
    }
    const stat = dash([{ id: "open", block: "stat", title: "Open visits", source: count({ filter: [OPEN] }) }]);
    expect(listFilter(draw("page=list&tile=open&tpage=home&bucket=v.open", stat))).toEqual([]);
  });
  it("a list over 100 rows says that it shows the first rows", () => {
    cache.answer = (key) => (key.includes(".list")
      ? { data: withMeta(Array.from({ length: 100 }, (_, i) => ({ id: `r${i}` })), { total: 340 }) } : { data: [{ id: "r1" }] });
    expect(draw("page=list&tile=byst&tpage=home&bucket=v.done", d)).toContain("Showing the first 100 of 340 records.");
  });
});
