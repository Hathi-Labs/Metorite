// CRM-UI-3 (task 3707): each saved-view chip shows the count of its records.
//
// A wrong number is worse than no number. So this file holds three groups:
// which request a view sends, which view gets no number, and how the reads
// run. The runner has no DOM, so the reads run through `watchCounts`, and the
// markup renders to a string. A source check holds the wire of the page.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import ViewChips from "@/components/ViewChips";
import { clearAll, invalidate, peek, put } from "@/lib/dataCache";
import {
  COUNT_CONCURRENCY,
  COUNT_FRESH_MS,
  COUNT_SETTLE_MS,
  COUNT_TIMEOUT_MS,
  countMark,
  countsByChip,
  createLimiter,
  dropCounts,
  markCountsStale,
  offerCount,
  takeListTotal,
  watchCounts,
  withinCap,
  type CountTarget,
} from "@/lib/savedViews/counts";

import * as api from "../lib/api";
import type { FieldDef } from "../lib/fields";
import { listQuery } from "../lib/filters";
import { moduleListQuery } from "../lib/modules";
import { applyView, type SavedFilters, type SavedView } from "../lib/savedViews";
import type { DealPipeline } from "../lib/types";
import { DEFAULT_VIEW, parseView, serializeView, type CrmView } from "../lib/urlState";
import {
  VIEW_COUNT_CAP,
  countTargets,
  defaultCountRequest,
  feedListTotals,
  readCount,
  savedCountRequest,
  type CountContext,
} from "../lib/viewCounts";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf8");

const DEF: FieldDef = {
  key: "region",
  label: "Region",
  type: "select",
  options: ["North", "East"],
  position: 0,
  visible: true,
  is_system: false,
} as unknown as FieldDef;

const PIPES = [
  { id: "p1", name: "Sales", is_default: true, position: 0, stages: [] },
  { id: "p2", name: "Renewals", is_default: false, position: 1, stages: [] },
] as DealPipeline[];

const CTX: CountContext = {
  mirror: false,
  defs: [DEF],
  defsLoading: false,
  pipelines: PIPES,
  pipelinesLoading: false,
  remembered: null,
};

const saved = (filters: SavedFilters, over: Partial<SavedView> = {}): SavedView => ({
  id: "v1",
  entity: "leads",
  name: "Mine",
  owner_email: "ann@x.test",
  shared: false,
  mine: true,
  position: 0,
  layout: "list",
  filters,
  sort: null,
  columns: null,
  pipeline_id: null,
  ...over,
});

const deals = (filters: SavedFilters, over: Partial<SavedView> = {}) =>
  saved(filters, { entity: "deals", pipeline_id: "p1", ...over });

const products = (filters: SavedFilters, over: Partial<SavedView> = {}) =>
  saved(filters, { entity: "module:Products", ...over });

/** The query of a core view, or a failure that names the missing request. */
function query(view: SavedView, ctx: CountContext = CTX): Record<string, unknown> {
  const request = savedCountRequest(view, ctx);
  if (!request) throw new Error("no request");
  return request.query as Record<string, unknown>;
}

// ── The request of a countable view ─────────────────────────────────────────

describe("the count request of a saved view", () => {
  it("asks the list for one row, with every filter of the view", () => {
    const view = saved(
      {
        q: "acme",
        status: "s1",
        owner: "me",
        source: "email",
        converted: true,
        created_from: "2026-10-01",
        updated_to: "2026-10-31",
        custom: { region: ["North", "East"] },
      },
      { sort: { key: "email", dir: "asc" } },
    );
    expect(savedCountRequest(view, CTX)).toEqual({
      kind: "list",
      entity: "leads",
      query: {
        page: 1,
        page_size: 1,
        q: "acme",
        status_id: "s1",
        owner: "me",
        source: "email",
        include_converted: true,
        created_from: "2026-10-01",
        updated_to: "2026-10-31",
        "custom.region.in": "North,East",
      },
    });
  });

  it("counts an empty view as the whole list", () => {
    expect(query(saved({}))).toEqual({ page: 1, page_size: 1 });
  });

  it("sends the deal pipeline of the view, and the close dates", () => {
    expect(query(deals({ close_from: "2026-10-01" }, { pipeline_id: "p2" }))).toEqual({
      page: 1,
      page_size: 1,
      pipeline_id: "p2",
      close_from: "2026-10-01",
    });
  });

  it("gives a view with no pipeline the one that opening it shows", () => {
    expect(query(deals({}, { pipeline_id: null })).pipeline_id).toBe("p1");
    expect(query(deals({}, { pipeline_id: null }), { ...CTX, remembered: "p2" }).pipeline_id).toBe("p2");
  });

  it("sends no pipeline when the organization has one pipeline", () => {
    const one = { ...CTX, pipelines: [PIPES[0]] };
    expect(query(deals({}), one).pipeline_id).toBeUndefined();
  });

  it("counts a board view by the same set as its lanes", () => {
    const view = deals({ q: "acme", owner: "me" }, { layout: "board" });
    expect(query(view)).toEqual({ page: 1, page_size: 1, q: "acme", owner: "me", pipeline_id: "p1" });
    const leads = saved({ converted: true }, { layout: "board" });
    expect(query(leads).include_converted).toBe(true);
  });

  it("asks the module route for a module view with a search", () => {
    expect(savedCountRequest(products({ q: "pump" }), CTX)).toEqual({
      kind: "module",
      module: "Products",
      query: { page: 1, page_size: 1, q: "pump" },
    });
  });

  it("matches what opening the view sends, filter by filter", () => {
    const view = saved({ q: "a", owner: "me", custom: { region: ["East"] } });
    const opened = parseView(serializeView(applyView(view)));
    expect(query(view).q).toBe(opened.q);
    expect(query(view).owner).toBe(opened.owner);
    expect(query(view)["custom.region.in"]).toBe(opened.custom.region.join(","));
  });

  it("counts the default chip with no filter, under the pipeline on screen", () => {
    const screen: CrmView = { ...DEFAULT_VIEW, q: "acme", owner: "me", pipelineId: "p2", viewId: "v1" };
    expect(defaultCountRequest(screen, CTX)).toEqual({
      kind: "list",
      entity: "deals",
      query: { page: 1, page_size: 1, pipeline_id: "p2" },
    });
  });
});

// ── The view that gets no number ────────────────────────────────────────────

describe("a view that a request cannot count in full gets no number", () => {
  const none = (view: SavedView, ctx: CountContext = CTX) =>
    expect(savedCountRequest(view, ctx)).toBeNull();

  it("the gateway left a filter out of the read", () => {
    none(saved({ owner: "me" }, { skipped_filters: ["tier"] }));
  });

  it("the view holds a filter word, which the screen does not send", () => {
    none(saved({ custom_words: { "notes.has": "x" } } as unknown as SavedFilters));
  });

  it("the view holds a filter that this client does not know", () => {
    none(saved({ territory: "north" } as unknown as SavedFilters));
  });

  it("a value with a comma or outer space, which the address changes", () => {
    none(saved({ custom: { region: ["North, West"] } }));
    none(saved({ custom: { region: [" North"] } }));
  });

  it("a filter that the list of this entity ignores", () => {
    none(saved({ status: "s1" }, { entity: "contacts" }));
    none(saved({ close_to: "2026-10-31" }));
    none(deals({ converted: true }));
  });

  it("a stage on a board, because the board does not apply it", () => {
    none(deals({ status: "s1" }, { layout: "board" }));
    none(saved({ status: "s1" }, { layout: "board" }));
  });

  it("a custom field that is gone, unread or unchecked", () => {
    none(saved({ custom: { gone: ["x"] } }));
    none(saved({ custom: { region: ["East"] } }), { ...CTX, defs: null, defsLoading: true });
    none(saved({ custom: { region: ["East"] } }), { ...CTX, defs: null });
  });

  it("a Created range in Mirror mode, which the screen drops", () => {
    none(saved({ created_from: "2026-10-01" }), { ...CTX, mirror: true });
  });

  it("a pipeline that is gone, or pipelines not read yet", () => {
    none(deals({}, { pipeline_id: "deleted" }));
    none(deals({}), { ...CTX, pipelines: null });
    none(deals({}), { ...CTX, pipelinesLoading: true });
    expect(defaultCountRequest(DEFAULT_VIEW, { ...CTX, pipelinesLoading: true })).toBeNull();
  });

  it("a module view that holds more than a search, because opening it drops the rest", () => {
    none(products({ owner: "me" }));
    none(products({ updated_from: "2026-10-01" }));
    none(products({ custom: { region: ["East"] } }));
    none(products({ source: "email" }));
  });
});

// ── The targets, the cap and the keys ───────────────────────────────────────

describe("the count targets of one list", () => {
  const input = (views: SavedView[], over: Partial<Parameters<typeof countTargets>[0]> = {}) =>
    countTargets({
      scope: "leads",
      memberScope: "ann@x.test|org-a",
      views,
      activeId: null,
      view: { ...DEFAULT_VIEW, tab: "leads", layout: "list" },
      me: "ann@x.test",
      ctx: CTX,
      ...over,
    });
  const many = (n: number) =>
    Array.from({ length: n }, (_, i) => saved({ q: `q${i}` }, { id: `v${i}`, position: i }));

  it("is the default chip and one target for each countable view", () => {
    const targets = input([saved({ q: "a" }), saved({ status: "s" }, { id: "v2", skipped_filters: ["x"] })]);
    expect(targets.map((t) => t.id)).toEqual([null, "v1"]);
  });

  it(`counts at most ${VIEW_COUNT_CAP} saved views, in chip order`, () => {
    const targets = input(many(20));
    expect(targets).toHaveLength(VIEW_COUNT_CAP + 1);
    expect(targets[1].id).toBe("v0");
    expect(targets.at(-1)!.id).toBe(`v${VIEW_COUNT_CAP - 1}`);
  });

  it("always counts the view in effect, inside the same cap", () => {
    const targets = input(many(20), { activeId: "v19" });
    expect(targets).toHaveLength(VIEW_COUNT_CAP + 1);
    expect(targets.map((t) => t.id)).toContain("v19");
  });

  it("gives nothing with no list, no member, or a view of another list", () => {
    expect(input(many(2), { scope: null })).toEqual([]);
    expect(input(many(2), { memberScope: null })).toEqual([]);
    expect(input([deals({})]).map((t) => t.id)).toEqual([null]);
  });

  it("keys a count by the member, the organization, the module and the filters", () => {
    const [a] = input([]);
    const [b] = input([], { memberScope: "ann@x.test|org-b" });
    expect(a.key.startsWith(api.VIEW_COUNT_PREFIX)).toBe(true);
    expect(a.key).toContain("ann@x.test|org-a");
    expect(b.key).not.toBe(a.key);
    const moduleKey = (name: string) =>
      input([], {
        scope: `module:${name}`,
        view: { ...DEFAULT_VIEW, tab: "module", module: name, layout: "list" },
      })[0].key;
    expect(moduleKey("Products")).not.toBe(moduleKey("Quotes"));
    const [, one, two] = input([saved({ q: "a" }), saved({ q: "b" }, { id: "v2" })]);
    expect(one.key).not.toBe(two.key);
  });

  it("two chips with one filter share one key, so they cost one request", () => {
    const [all, empty] = input([saved({})]);
    expect(empty.key).toBe(all.key);
  });

  it("does not change the keys when a record opens or the screen is filtered", () => {
    const views = [saved({ q: "a" })];
    const keys = (view: Partial<CrmView>) =>
      input(views, { view: { ...DEFAULT_VIEW, tab: "leads", layout: "list", ...view } }).map((t) => t.key);
    expect(keys({ q: "typed", owner: "me", sort: "email" })).toEqual(keys({}));
    expect(keys({ record: { param: "lead", entity: "leads", id: "l1" } })).toEqual(keys({}));
  });

  it("withinCap keeps the order and swaps the last for the one in effect", () => {
    expect(withinCap([1, 2, 3, 4], (n) => n === 4, 2)).toEqual([1, 4]);
    expect(withinCap([1, 2, 3, 4], (n) => n === 1, 2)).toEqual([1, 2]);
    expect(withinCap([1], () => false, 2)).toEqual([1]);
  });
});

// ── The reads ───────────────────────────────────────────────────────────────

type Deferred = { resolve: (n: number) => void; reject: (e: Error) => void };

/** A target whose reads the test answers by hand. */
function manual(id: string, key = `crm:count:t:${id}`) {
  const calls: Deferred[] = [];
  const target: CountTarget = {
    id,
    key,
    read: () =>
      new Promise<number>((resolve, reject) => {
        calls.push({ resolve, reject });
      }),
  };
  return { target, calls };
}

describe("the count reads", () => {
  let values: Record<string, number | null>;
  const stops: Array<() => void> = [];
  const watch = (targets: CountTarget[]) => {
    const stop = watchCounts(targets, (key, value) => {
      values[key] = value;
    });
    stops.push(stop);
    return stop;
  };
  const flush = () => vi.advanceTimersByTimeAsync(0);

  beforeEach(() => {
    vi.useFakeTimers();
    values = {};
  });
  afterEach(async () => {
    for (const stop of stops.splice(0)) stop();
    clearAll();
    await vi.advanceTimersByTimeAsync(COUNT_SETTLE_MS * 2);
    vi.useRealTimers();
  });

  /** Answer every open read, so no slot of the limiter stays taken. */
  async function drain(list: ReturnType<typeof manual>[]) {
    for (let round = 0; round < list.length + 1; round += 1) {
      for (const m of list) for (const call of m.calls) call.resolve(0);
      await flush();
    }
  }

  it(`runs at most ${COUNT_CONCURRENCY} at once`, async () => {
    expect(COUNT_CONCURRENCY).toBe(2);
    const list = ["a", "b", "c", "d"].map((id) => manual(id));
    watch(list.map((m) => m.target));
    await flush();
    const open = () => list.filter((m) => m.calls.length > 0).length;
    expect(open()).toBe(2);
    list[0].calls[0].resolve(3);
    await flush();
    expect(open()).toBe(3);
    await drain(list);
  });

  it("shows no number while pending, then the number, and 0 as a number", async () => {
    const a = manual("a");
    watch([a.target]);
    await flush();
    expect(values[a.target.key]).toBeNull();
    a.calls[0].resolve(0);
    await flush();
    expect(values[a.target.key]).toBe(0);
  });

  it("shows no number after a failure, or after an answer that is not a count", async () => {
    const a = manual("a");
    const b = manual("b");
    watch([a.target, b.target]);
    await flush();
    a.calls[0].reject(new Error("503"));
    b.calls[0].resolve(Number.NaN);
    await flush();
    expect(values[a.target.key]).toBeNull();
    expect(values[b.target.key]).toBeNull();
  });

  it("asks again for a failed count only when the list is watched again", async () => {
    const a = manual("a");
    const stop = watch([a.target]);
    await flush();
    a.calls[0].reject(new Error("503"));
    await vi.advanceTimersByTimeAsync(120_000);
    expect(a.calls).toHaveLength(1);
    stop();
    watch([a.target]);
    await flush();
    expect(a.calls).toHaveLength(2);
    await drain([a]);
  });

  it("does not ask again for a fresh count", async () => {
    const a = manual("a");
    const stop = watch([a.target]);
    await flush();
    a.calls[0].resolve(4);
    await flush();
    stop();
    values = {};
    watch([a.target]);
    await flush();
    expect(values[a.target.key]).toBe(4);
    expect(a.calls).toHaveLength(1);
  });

  it("keeps a late answer on its own key, so it paints no other chip", async () => {
    const old = manual("v1", "crm:count:t:old");
    const next = manual("v1", "crm:count:t:new");
    const stop = watch([old.target]);
    await flush();
    stop();
    watch([next.target]);
    await flush();
    next.calls[0].resolve(2);
    await flush();
    old.calls[0].resolve(99);
    await flush();
    expect(countsByChip([next.target], values).get("v1")).toBe(2);
    expect(values[old.target.key]).toBeNull();
  });

  it("drops the queued reads of a list that left the screen", async () => {
    const list = ["a", "b", "c"].map((id) => manual(id));
    const stop = watch(list.map((m) => m.target));
    await flush();
    stop();
    await drain(list);
    expect(list[2].calls).toHaveLength(0);
  });

  it("hides the number after a write, and reads once after a burst of writes", async () => {
    const a = manual("a");
    watch([a.target]);
    await flush();
    a.calls[0].resolve(4);
    await flush();
    invalidate(api.VIEW_COUNT_PREFIX);
    await flush();
    expect(values[a.target.key]).toBeNull();
    invalidate("crm:");
    invalidate(api.VIEW_COUNT_PREFIX);
    await vi.advanceTimersByTimeAsync(COUNT_SETTLE_MS);
    expect(a.calls).toHaveLength(2);
    a.calls[1].resolve(5);
    await flush();
    expect(values[a.target.key]).toBe(5);
  });

  it("never stores the answer of a read that a write overtook", async () => {
    const a = manual("a");
    watch([a.target]);
    await flush();
    invalidate("crm:");
    a.calls[0].resolve(4);
    await flush();
    expect(values[a.target.key]).toBeNull();
    a.calls[1].resolve(5);
    await flush();
    expect(values[a.target.key]).toBe(5);
  });

  it("a limiter frees its slot after a job that throws", async () => {
    const run = createLimiter(1);
    const done: string[] = [];
    run(async () => {
      throw new Error("boom");
    });
    run(async () => {
      done.push("second");
    });
    await flush();
    expect(done).toEqual(["second"]);
  });

  it("maps each target to its chip, with null for a count it has not got", () => {
    const targets = [manual("a").target, manual("b").target, { ...manual("c").target, id: null }];
    const map = countsByChip(targets, { [targets[0].key]: 0, [targets[1].key]: null, [targets[2].key]: 7 });
    expect([...map.entries()]).toEqual([
      ["a", 0],
      ["b", null],
      [null, 7],
    ]);
    expect(countsByChip(targets, {}).get("a")).toBeNull();
  });
});

// ── The client ──────────────────────────────────────────────────────────────

describe("the read of one count", () => {
  const original = globalThis.fetch;
  const urls: string[] = [];
  const answer = (body: unknown, status = 200) => {
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      urls.push(String(input));
      return {
        ok: status < 300,
        status,
        json: async () => body,
        text: async () => JSON.stringify(body),
      } as Response;
    }) as typeof fetch;
  };
  beforeEach(() => {
    urls.length = 0;
  });
  afterEach(() => {
    globalThis.fetch = original;
    clearAll();
  });

  it("reads the total of one row of the list", async () => {
    answer({ rows: [{}], total: 41 });
    await expect(readCount(savedCountRequest(saved({ q: "a" }), CTX)!)).resolves.toBe(41);
    expect(urls).toEqual(["/api/crm/leads?page=1&page_size=1&q=a"]);
  });

  it("gives no count for near spellings of a module search", async () => {
    answer({ rows: [{}], total: 3, near: ["Pump"] });
    await expect(readCount(savedCountRequest(products({ q: "pmup" }), CTX)!)).resolves.toBeNull();
    expect(urls).toEqual(["/api/crm/modules/Products/records?page=1&page_size=1&q=pmup"]);
  });

  it("a refusal is a failed read", async () => {
    answer({ detail: "no" }, 422);
    await expect(readCount(savedCountRequest(saved({}), CTX)!)).rejects.toThrow();
  });

  it("a write of the client drops each count, and a read does not", async () => {
    const dataCache = await import("@/lib/dataCache");
    dataCache.put(`${api.VIEW_COUNT_PREFIX}x`, 1);
    answer({ rows: [], total: 0 });
    await api.listRecords("leads");
    expect(dataCache.peek(`${api.VIEW_COUNT_PREFIX}x`)).toBeDefined();
    answer({ id: "v1" });
    await api.patchView("v1", { name: "New name" });
    expect(dataCache.peek(`${api.VIEW_COUNT_PREFIX}x`)).toBeDefined();
    answer({ detail: "no" }, 409);
    await expect(api.patchRecord("leads", "l1", {})).rejects.toThrow();
    expect(dataCache.peek(`${api.VIEW_COUNT_PREFIX}x`)).toBeUndefined();
  });
});

// ── The chip and the wire ───────────────────────────────────────────────────

describe("the chip", () => {
  const noop = () => undefined;
  const draw = (counts?: ReadonlyMap<string | null, number>) =>
    renderToStaticMarkup(
      createElement(ViewChips as never, {
        allLabel: "All leads",
        views: [saved({}, { id: "a", name: "Hot" }), saved({}, { id: "b", name: "Cold" })],
        activeId: null,
        dirty: "blank",
        isAdmin: false,
        counts,
        onSelect: noop,
        onSave: async () => undefined,
        onUpdate: async () => undefined,
        onReset: noop,
        onRename: async () => undefined,
        onShare: async () => undefined,
        onDelete: async () => undefined,
        deleteCopy: () => ({ title: "t", body: "b" }),
      }),
    );
  const numbers = (html: string) =>
    [...html.matchAll(/data-testid="view-count"[^>]*>([^<]*)</g)].map((m) => m[1]);

  it("draws the count of each chip that has one, grouped, and 0 as 0", () => {
    const html = draw(new Map<string | null, number>([[null, 3993], ["a", 0]]));
    expect(numbers(html)).toEqual(["3,993", "0"]);
  });

  it("draws no number for a caller that passes none, as before", () => {
    expect(draw()).not.toContain("view-count");
    expect(draw(new Map())).not.toContain("view-count");
  });

  it("the page counts both surfaces, and Refresh reads the counts again", () => {
    const page = read("../page.tsx");
    expect(page).toContain("useCrmViewCounts({");
    expect(page.match(/counts=\{viewCounts\}/g)).toHaveLength(2);
    expect(page).toContain("dropCounts(api.VIEW_COUNT_PREFIX)");
    expect(read("./CrmViewBar.tsx")).toContain("counts={counts}");
    expect(read("./ModuleList.tsx")).toContain("counts={counts}");
  });
});

// ── Repair round 1 (VERIFY FAIL at 6b41bba4d) ───────────────────────────────

/** A fetch that answers each URL with `answer(url)`, and keeps the URLs. */
function stubFetch(answer: (url: string) => unknown) {
  const urls: string[] = [];
  const original = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    urls.push(`${init?.method ?? "GET"} ${url}`);
    const body = answer(url);
    return {
      ok: true,
      status: 200,
      json: async () => body,
      text: async () => JSON.stringify(body),
    } as Response;
  }) as typeof fetch;
  return { urls, restore: () => (globalThis.fetch = original) };
}

describe("F1: a chip agrees with the list that it opened", () => {
  const SCOPE = "ann@x.test|org-a";
  const mine = saved({ owner: "me" }, { id: "mine", entity: "contacts", name: "Mine" });
  const onScreen: CrmView = { ...DEFAULT_VIEW, tab: "contacts", layout: "list" };
  let values: Record<string, number | null>;
  const stops: Array<() => void> = [];
  let total = 8;
  let stub: ReturnType<typeof stubFetch>;

  /** Watch the chips of Contacts as the hook does, with the list reads as the feed. */
  function mount() {
    const targets = countTargets({
      scope: "contacts",
      memberScope: SCOPE,
      views: [mine],
      activeId: null,
      view: onScreen,
      me: "ann@x.test",
      ctx: CTX,
    });
    const watch = watchCounts(targets, (key, value) => {
      values[key] = value;
    });
    const off = feedListTotals(SCOPE, "contacts", (key, t, mark) =>
      takeListTotal(watch, targets, key, t, mark),
    );
    stops.push(watch, off);
    const chip = (id: string | null) => values[targets.find((t) => t.id === id)!.key];
    return { targets, watch, chip };
  }
  const counted = () => stub.urls.filter((u) => u.includes("page_size=1")).length;
  /** The list read that a click on the chip of `saved` sends. */
  const openList = (view: SavedView | null) =>
    api.listRecords(
      "contacts",
      listQuery("contacts", view ? parseView(serializeView(applyView(view))) : onScreen, 1, 50),
    );

  beforeEach(() => {
    vi.useFakeTimers();
    values = {};
    total = 8;
    stub = stubFetch(() => ({ rows: [], total }));
  });
  afterEach(async () => {
    for (const stop of stops.splice(0)) stop();
    stub.restore();
    clearAll();
    await vi.advanceTimersByTimeAsync(COUNT_SETTLE_MS * 2);
    vi.useRealTimers();
  });

  it("the verifier's case: a contact lands, 33 s pass, a click on Mine shows 9 on both", async () => {
    const { chip } = mount();
    await vi.advanceTimersByTimeAsync(0);
    expect([chip(null), chip("mine")]).toEqual([8, 8]);
    expect(counted()).toBe(2);
    total = 9; // another member adds a contact that Ann owns
    await vi.advanceTimersByTimeAsync(33_000);
    const page = await openList(mine);
    await vi.advanceTimersByTimeAsync(0);
    expect(page.total).toBe(9);
    // Mine takes the list's own total. All is older than the fresh window, so it reads again.
    expect(chip("mine")).toBe(9);
    expect(chip(null)).toBe(9);
    expect(counted()).toBe(3);
  });

  it("a list read inside the fresh window gives its chip the total, and reads nothing", async () => {
    const { chip } = mount();
    await vi.advanceTimersByTimeAsync(0);
    total = 9;
    await vi.advanceTimersByTimeAsync(5_000);
    await openList(mine);
    await vi.advanceTimersByTimeAsync(0);
    expect(chip("mine")).toBe(9);
    expect(chip(null)).toBe(8);
    expect(counted()).toBe(2);
  });

  it("an hour with no list read costs no request: no timer polls", async () => {
    mount();
    await vi.advanceTimersByTimeAsync(3_600_000);
    expect(counted()).toBe(2);
  });

  it("a search being typed, or a sort, feeds the chip only when the request is the same", async () => {
    const { chip } = mount();
    await vi.advanceTimersByTimeAsync(0);
    total = 3;
    await api.listRecords("contacts", listQuery("contacts", { ...onScreen, owner: "me", q: "ac" }));
    await vi.advanceTimersByTimeAsync(0);
    expect(chip("mine")).toBe(8);
    total = 9;
    await api.listRecords(
      "contacts",
      listQuery("contacts", { ...onScreen, owner: "me", sort: "email", dir: "desc" }, 3, 50),
    );
    await vi.advanceTimersByTimeAsync(0);
    expect(chip("mine")).toBe(9);
  });

  it("a list read of another list, and a count read, feed no chip", async () => {
    const { chip } = mount();
    await vi.advanceTimersByTimeAsync(0);
    total = 40;
    await api.listRecords("leads", { page: 1, page_size: 50 });
    await readCount({ kind: "list", entity: "contacts", query: { page: 1, page_size: 1 } });
    await vi.advanceTimersByTimeAsync(0);
    expect(chip(null)).toBe(8);
  });

  it("a module answer of near spellings feeds no chip", async () => {
    const heard: Array<string | null> = [];
    stops.push(feedListTotals(SCOPE, "module:Products", (key) => heard.push(key)));
    stub.restore();
    stub = stubFetch(() => ({ rows: [{}], total: 3, near: ["Pump"] }));
    await api.listModuleRecords("Products", moduleListQuery({ q: "pmup", sort: null, dir: "asc" }));
    expect(heard).toEqual([]);
    stub.restore();
    stub = stubFetch(() => ({ rows: [{}], total: 3 }));
    await api.listModuleRecords("Products", moduleListQuery({ q: "pump", sort: null, dir: "asc" }));
    expect(heard).toHaveLength(1);
  });

  it("an offer is refused after a drop, and under a newer count", async () => {
    const key = `${api.VIEW_COUNT_PREFIX}t:offer`;
    const before = countMark();
    dropCounts(api.VIEW_COUNT_PREFIX);
    expect(offerCount(key, 5, before)).toBe(false);
    expect(peek(key)).toBeUndefined();
    const mark = countMark();
    await vi.advanceTimersByTimeAsync(10);
    put(key, 6);
    expect(offerCount(key, 5, mark)).toBe(false);
    expect(peek(key)?.data).toBe(6);
    expect(offerCount(key, Number.NaN, countMark())).toBe(false);
    expect(offerCount(key, 7, countMark())).toBe(true);
  });

  it("the end of a sync keeps the numbers, and the next list read reads each again", async () => {
    const { chip, watch } = mount();
    await vi.advanceTimersByTimeAsync(0);
    total = 12;
    await vi.advanceTimersByTimeAsync(1_000);
    markCountsStale(api.VIEW_COUNT_PREFIX);
    watch.refresh();
    await vi.advanceTimersByTimeAsync(0);
    // A refresh before the mark is still fresh, after the mark it is not.
    expect(counted()).toBe(4);
    expect([chip(null), chip("mine")]).toEqual([12, 12]);
  });

  it("the page wires the feed and marks the end of a sync", () => {
    expect(read("../lib/useCrmViewCounts.ts")).toContain("feedListTotals(memberScope, scope, onTotal)");
    const page = read("../page.tsx");
    expect(page).toContain("markCountsStale(api.VIEW_COUNT_PREFIX)");
    expect(page).toContain("dropCounts(api.VIEW_COUNT_PREFIX)");
  });
});

describe("F3 to F5: failed, hung and overtaken reads", () => {
  let values: Record<string, number | null>;
  const stops: Array<() => void> = [];
  const watch = (targets: CountTarget[]) => {
    const stop = watchCounts(targets, (key, value) => {
      values[key] = value;
    });
    stops.push(stop);
    return stop;
  };
  const flush = () => vi.advanceTimersByTimeAsync(0);
  beforeEach(() => {
    vi.useFakeTimers();
    values = {};
  });
  afterEach(async () => {
    for (const stop of stops.splice(0)) stop();
    clearAll();
    await vi.advanceTimersByTimeAsync(COUNT_SETTLE_MS * 2);
    vi.useRealTimers();
  });

  it("F3: a CRM write reads a failed count again", async () => {
    const a = manual("a");
    watch([a.target]);
    await flush();
    a.calls[0].reject(new Error("503"));
    await flush();
    const stub = stubFetch(() => ({ id: "l1" }));
    try {
      await api.patchRecord("leads", "l1", { name: "x" });
    } finally {
      stub.restore();
    }
    await vi.advanceTimersByTimeAsync(COUNT_SETTLE_MS);
    expect(a.calls).toHaveLength(2);
    a.calls[1].resolve(3);
    await flush();
    expect(values[a.target.key]).toBe(3);
  });

  it("F3: a list read does not ask a count that failed a short time ago", async () => {
    const a = manual("a");
    const w = watchCounts([a.target], () => undefined);
    stops.push(w);
    await flush();
    a.calls[0].reject(new Error("503"));
    await flush();
    w.refresh();
    await flush();
    expect(a.calls).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(COUNT_FRESH_MS);
    w.refresh();
    await flush();
    expect(a.calls).toHaveLength(2);
    a.calls[1].resolve(1);
    await flush();
  });

  it("F4: two hung reads free their slots after the time limit, and their fetch is aborted", async () => {
    expect(COUNT_TIMEOUT_MS).toBe(15_000);
    const signals: AbortSignal[] = [];
    const hung = (id: string): CountTarget => ({
      id,
      key: `crm:count:t:${id}`,
      read: (signal) => {
        signals.push(signal);
        return new Promise<number>(() => undefined);
      },
    });
    const c = manual("c");
    watch([hung("a"), hung("b"), c.target]);
    await flush();
    expect(c.calls).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(15_000);
    expect(c.calls).toHaveLength(1);
    expect(signals.map((sig) => sig.aborted)).toEqual([true, true]);
    expect(values["crm:count:t:a"]).toBeNull();
    c.calls[0].resolve(2);
    await flush();
    expect(values[c.target.key]).toBe(2);
  });

  it("F4: the count read gives the signal to the fetch", async () => {
    let seen: AbortSignal | null | undefined;
    const original = globalThis.fetch;
    globalThis.fetch = (async (_: RequestInfo | URL, init?: RequestInit) => {
      seen = init?.signal;
      const body = { rows: [], total: 1 };
      return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) } as Response;
    }) as typeof fetch;
    try {
      const abort = new AbortController();
      await readCount({ kind: "list", entity: "leads", query: { page: 1, page_size: 1 } }, abort.signal);
      expect(seen).toBe(abort.signal);
    } finally {
      globalThis.fetch = original;
    }
  });

  it("F5: a read that writes overtake each time shows no number, though it answered", async () => {
    const a = manual("a");
    watch([a.target]);
    await flush();
    // `read` asks again after each write, 3 times, and then answers with no entry.
    for (let i = 0; i < 4; i += 1) {
      invalidate(a.target.key);
      a.calls[i].resolve(7);
      await flush();
    }
    expect(a.calls).toHaveLength(4);
    expect(peek(a.target.key)).toBeUndefined();
    expect(values[a.target.key]).toBeNull();
  });
});

describe("F2: a chip keeps room for its number", () => {
  const noop = () => undefined;
  const draw = (counts?: ReadonlyMap<string | null, number | null>) =>
    renderToStaticMarkup(
      createElement(ViewChips as never, {
        allLabel: "All leads",
        views: [saved({}, { id: "a", name: "Hot" }), saved({}, { id: "b", name: "Cold" })],
        activeId: null,
        dirty: "blank",
        isAdmin: false,
        counts,
        onSelect: noop,
        onSave: async () => undefined,
        onUpdate: async () => undefined,
        onReset: noop,
        onRename: async () => undefined,
        onShare: async () => undefined,
        onDelete: async () => undefined,
        deleteCopy: () => ({ title: "t", body: "b" }),
      }),
    );
  const slots = (html: string) =>
    [...html.matchAll(/<span class="([^"]*)" data-testid="view-count">([^<]*)</g)].map((m) => ({
      cls: m[1],
      text: m[2],
    }));

  it("a pending or failed count keeps an empty room of the same width as a number", () => {
    const pending = slots(draw(new Map<string | null, number | null>([[null, null], ["a", 12]])));
    expect(pending.map((s) => s.text)).toEqual(["", "12"]);
    expect(pending[0].cls).toBe(pending[1].cls);
    expect(pending[0].cls).toContain("tabular-nums");
    expect(pending[0].cls).toMatch(/\bmin-w-\[\d+ch\]/);
  });

  it("a chip that cannot have a count keeps no room", () => {
    expect(slots(draw(new Map<string | null, number | null>([["a", null]])))).toHaveLength(1);
  });

  it("the same markup as before the counts, with no counts", () => {
    const html = draw();
    expect(html).not.toContain("view-count");
    expect(html).not.toContain("tabular-nums");
  });
});
