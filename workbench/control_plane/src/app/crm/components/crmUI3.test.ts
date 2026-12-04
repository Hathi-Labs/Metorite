// CRM-UI-3 (task 3707): each saved-view chip shows the count of its records.
//
// A wrong number is worse than no number. So this file holds four groups:
// which request a view sends, which view gets no number, how the reads run,
// and which read of the screen reads the counts again. The runner has no DOM,
// so the reads run through `watchCounts` and the store, and the markup
// renders to a string. A source check holds the wire of the hooks.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import ViewChips, { COUNT_SLOT } from "@/components/ViewChips";
import { clearAll } from "@/lib/dataCache";
import {
  COUNT_CONCURRENCY,
  COUNT_RETRY_MS,
  COUNT_SETTLE_MS,
  COUNT_TIMEOUT_MS,
  countsByChip,
  createLimiter,
  dropCounts,
  recountAfterListRead,
  watchCounts,
  withinCap,
  type ChipCount,
  type CountTarget,
} from "@/lib/savedViews/counts";

import * as api from "../lib/api";
import type { FieldDef } from "../lib/fields";
import { useCrmStore } from "../lib/store";
import { applyView, type SavedFilters, type SavedView } from "../lib/savedViews";
import type { DealPipeline } from "../lib/types";
import { DEFAULT_VIEW, parseView, serializeView, type CrmView } from "../lib/urlState";
import {
  VIEW_COUNT_CAP,
  countTargets,
  defaultCountRequest,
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

  it("gives no number on a related list: no chip is the list on screen", () => {
    const linkedView = {
      ...DEFAULT_VIEW,
      tab: "leads" as const,
      layout: "list" as const,
      linked: { company_id: "7" },
    };
    expect(input(many(2), { view: linkedView })).toEqual([]);
    // The same list with no relation still counts.
    expect(input(many(2)).map((t) => t.id)).toEqual([null, "v0", "v1"]);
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
//
// Round 2 (owner, 2026-12-01): each read of the list or board on screen
// reads the counts of its chips again. A number that can be older than that
// read shows none.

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

const PREFIX = api.VIEW_COUNT_PREFIX;
const settle = () => vi.advanceTimersByTimeAsync(COUNT_SETTLE_MS);
const flush = () => vi.advanceTimersByTimeAsync(0);

/** One watch for each test, as the hook keeps it. */
function watcher() {
  let values: Record<string, number | null> = {};
  const stops: Array<() => void> = [];
  return {
    get values() {
      return values;
    },
    watch(targets: CountTarget[]) {
      const stop = watchCounts(targets, (key, value) => {
        values = { ...values, [key]: value };
      });
      stops.push(stop);
      return stop;
    },
    async reset() {
      for (const stop of stops.splice(0)) stop();
      values = {};
      clearAll();
      await vi.advanceTimersByTimeAsync(COUNT_TIMEOUT_MS);
    },
  };
}

/** Answer every open read, so no slot of the limiter stays taken. */
async function drain(list: ReturnType<typeof manual>[], value = 0) {
  for (let round = 0; round < 6; round += 1) {
    for (const m of list) for (const call of m.calls) call.resolve(value);
    await settle();
  }
}

describe("the count reads", () => {
  const w = watcher();
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(async () => {
    await w.reset();
    vi.useRealTimers();
  });

  it(`runs at most ${COUNT_CONCURRENCY} at once, after a short settle`, async () => {
    expect(COUNT_CONCURRENCY).toBe(2);
    const list = ["a", "b", "c", "d"].map((id) => manual(id));
    w.watch(list.map((m) => m.target));
    await flush();
    const open = () => list.filter((m) => m.calls.length > 0).length;
    expect(open()).toBe(0);
    await settle();
    expect(open()).toBe(2);
    list[0].calls[0].resolve(3);
    await flush();
    expect(open()).toBe(3);
    await drain(list);
  });

  it("shows no number while pending, then the number, and 0 as a number", async () => {
    const a = manual("a");
    w.watch([a.target]);
    await settle();
    expect(w.values[a.target.key]).toBeNull();
    a.calls[0].resolve(0);
    await flush();
    expect(w.values[a.target.key]).toBe(0);
  });

  it("shows no number after a failure, or after an answer that is not a count", async () => {
    const a = manual("a");
    const b = manual("b");
    w.watch([a.target, b.target]);
    await settle();
    a.calls[0].reject(new Error("503"));
    b.calls[0].resolve(Number.NaN);
    await flush();
    expect(w.values[a.target.key]).toBeNull();
    expect(w.values[b.target.key]).toBeNull();
  });

  it("a list read hides each number at once, and reads each count again", async () => {
    const a = manual("a");
    w.watch([a.target]);
    await settle();
    a.calls[0].resolve(4);
    await flush();
    expect(w.values[a.target.key]).toBe(4);
    recountAfterListRead(PREFIX);
    expect(w.values[a.target.key]).toBeNull();
    await settle();
    expect(a.calls).toHaveLength(2);
    a.calls[1].resolve(5);
    await flush();
    expect(w.values[a.target.key]).toBe(5);
  });

  it("N2: an answer to a read that started before the latest list read never paints", async () => {
    const a = manual("a");
    w.watch([a.target]);
    await settle();
    recountAfterListRead(PREFIX);
    a.calls[0].resolve(99);
    await flush();
    expect(w.values[a.target.key]).toBeNull();
    await settle();
    expect(a.calls).toHaveLength(2);
    a.calls[1].resolve(5);
    await flush();
    expect(w.values[a.target.key]).toBe(5);
  });

  it("N3: a burst of list reads costs one round", async () => {
    const list = ["a", "b"].map((id) => manual(id));
    w.watch(list.map((m) => m.target));
    await settle();
    await drain(list, 1);
    const before = list.map((m) => m.calls.length);
    for (let i = 0; i < 6; i += 1) {
      recountAfterListRead(PREFIX);
      await vi.advanceTimersByTimeAsync(COUNT_SETTLE_MS / 2);
    }
    await settle();
    expect(list.map((m) => m.calls.length)).toEqual(before.map((n) => n + 1));
    await drain(list);
  });

  it("N3: one round in flight and one queued, whatever the number of triggers", async () => {
    const list = ["a", "b", "c", "d"].map((id) => manual(id));
    w.watch(list.map((m) => m.target));
    await settle();
    // a and b are in flight. Ten list reads come, each after the settle.
    for (let i = 0; i < 10; i += 1) {
      recountAfterListRead(PREFIX);
      await settle();
    }
    expect(list.map((m) => m.calls.length)).toEqual([1, 1, 0, 0]);
    list[0].calls[0].resolve(1);
    list[1].calls[0].resolve(1);
    await flush();
    // The reads of the old round that had not started send nothing. The one
    // queued round reads each count once.
    await drain(list, 2);
    expect(list.map((m) => m.calls.length)).toEqual([2, 2, 1, 1]);
    expect(list.map((m) => w.values[m.target.key])).toEqual([2, 2, 2, 2]);
  });

  it("N3: a list read does not read a count that failed a short time ago", async () => {
    expect(COUNT_RETRY_MS).toBe(30_000);
    const a = manual("a");
    w.watch([a.target]);
    await settle();
    a.calls[0].reject(new Error("503"));
    await flush();
    for (let i = 0; i < 5; i += 1) {
      recountAfterListRead(PREFIX);
      await settle();
    }
    expect(a.calls).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(COUNT_RETRY_MS);
    recountAfterListRead(PREFIX);
    await settle();
    expect(a.calls).toHaveLength(2);
    a.calls[1].resolve(1);
    await flush();
  });

  it("a write or a Refresh reads a failed count again at once", async () => {
    const a = manual("a");
    w.watch([a.target]);
    await settle();
    a.calls[0].reject(new Error("503"));
    await flush();
    dropCounts(PREFIX);
    await settle();
    expect(a.calls).toHaveLength(2);
    a.calls[1].resolve(3);
    await flush();
    expect(w.values[a.target.key]).toBe(3);
  });

  it("a burst of writes and list reads costs one round", async () => {
    const a = manual("a");
    w.watch([a.target]);
    await settle();
    a.calls[0].resolve(4);
    await flush();
    dropCounts(PREFIX);
    recountAfterListRead(PREFIX);
    dropCounts("crm:");
    recountAfterListRead(PREFIX);
    expect(w.values[a.target.key]).toBeNull();
    await settle();
    expect(a.calls).toHaveLength(2);
  });

  it("a trigger of another prefix reads nothing", async () => {
    const a = manual("a");
    w.watch([a.target]);
    await settle();
    a.calls[0].resolve(4);
    await flush();
    recountAfterListRead("pm:count:");
    dropCounts("pm:count:");
    await settle();
    expect(a.calls).toHaveLength(1);
    expect(w.values[a.target.key]).toBe(4);
  });

  it("an hour with no list read and no write costs no request: no timer polls", async () => {
    const a = manual("a");
    w.watch([a.target]);
    await settle();
    a.calls[0].resolve(4);
    await vi.advanceTimersByTimeAsync(3_600_000);
    expect(a.calls).toHaveLength(1);
    expect(w.values[a.target.key]).toBe(4);
  });

  it("refuses an answer from before a clearAll", async () => {
    const a = manual("a");
    w.watch([a.target]);
    await settle();
    clearAll();
    a.calls[0].resolve(7);
    await flush();
    expect(w.values[a.target.key]).toBeNull();
  });

  it("drops the queued reads of a list that left the screen", async () => {
    const list = ["a", "b", "c"].map((id) => manual(id));
    const stop = w.watch(list.map((m) => m.target));
    await settle();
    stop();
    await drain(list);
    expect(list[2].calls).toHaveLength(0);
  });

  it("two hung reads free their slots after the time limit, and their fetch is aborted", async () => {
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
    w.watch([hung("a"), hung("b"), c.target]);
    await settle();
    expect(c.calls).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(COUNT_TIMEOUT_MS);
    expect(c.calls).toHaveLength(1);
    expect(signals.map((sig) => sig.aborted)).toEqual([true, true]);
    expect(w.values["crm:count:t:a"]).toBeNull();
    c.calls[0].resolve(2);
    await flush();
    expect(w.values[c.target.key]).toBe(2);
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

  it("maps each target to its chip, with the room of the last number", () => {
    const targets = [manual("a").target, manual("b").target, { ...manual("c").target, id: null }];
    const map = countsByChip(
      targets,
      { [targets[0].key]: 0, [targets[1].key]: null, [targets[2].key]: 7 },
      { [targets[1].key]: 1234 },
    );
    expect([...map.entries()]).toEqual([
      ["a", { value: 0, room: 0 }],
      ["b", { value: null, room: 1234 }],
      [null, { value: 7, room: 7 }],
    ]);
    expect(countsByChip(targets, {}, {}).get("a")).toEqual({ value: null, room: 0 });
  });
});

// ── The client ──────────────────────────────────────────────────────────────

/** A fetch that answers each URL with `answer(url)`, and keeps the URLs. */
function stubFetch(answer: (url: string, method: string) => unknown, status = 200) {
  const urls: string[] = [];
  const original = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    urls.push(`${method} ${url}`);
    const body = answer(url, method);
    return {
      ok: status < 300,
      status,
      json: async () => body,
      text: async () => JSON.stringify(body),
    } as Response;
  }) as typeof fetch;
  return { urls, restore: () => (globalThis.fetch = original) };
}

describe("the read of one count", () => {
  let stub: ReturnType<typeof stubFetch> | null = null;
  afterEach(() => {
    stub?.restore();
    stub = null;
    clearAll();
  });

  it("reads the total of one row of the list", async () => {
    stub = stubFetch(() => ({ rows: [{}], total: 41 }));
    await expect(readCount(savedCountRequest(saved({ q: "a" }), CTX)!)).resolves.toBe(41);
    expect(stub.urls).toEqual(["GET /api/crm/leads?page=1&page_size=1&q=a"]);
  });

  it("gives no count for near spellings of a module search", async () => {
    stub = stubFetch(() => ({ rows: [{}], total: 3, near: ["Pump"] }));
    await expect(readCount(savedCountRequest(products({ q: "pmup" }), CTX)!)).resolves.toBeNull();
    expect(stub.urls).toEqual(["GET /api/crm/modules/Products/records?page=1&page_size=1&q=pmup"]);
  });

  it("a refusal is a failed read", async () => {
    stub = stubFetch(() => ({ detail: "no" }), 422);
    await expect(readCount(savedCountRequest(saved({}), CTX)!)).rejects.toThrow();
  });

  it("the count read gives the signal to the fetch", async () => {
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
});

// ── The read paths of the screen (N1, N5) ───────────────────────────────────
//
// Each read of the list or board on screen reads the counts again, a failed
// read too. A count read, a lookup and a write of a saved view do not.

describe("each read of the list or board on screen reads the counts again", () => {
  const w = watcher();
  let stub: ReturnType<typeof stubFetch>;
  let total = 9;
  const store = () => useCrmStore.getState();
  const lanes = () => ({
    lanes: [{ status: { id: "s1", name: "New", position: 0 }, rows: [], count: total, amount: 0 }],
  });

  beforeEach(() => {
    vi.useFakeTimers();
    total = 9;
    stub = stubFetch((url) =>
      url.includes("/pipeline")
        ? lanes()
        : url.includes("/statuses")
          ? [{ id: "s1", name: "New", position: 0 }]
          : { rows: [], total },
    );
  });
  afterEach(async () => {
    stub.restore();
    await w.reset();
    vi.useRealTimers();
  });

  /** One counted chip with 9, read and painted. */
  async function painted() {
    const a = manual("a");
    w.watch([a.target]);
    await settle();
    a.calls[0].resolve(9);
    await flush();
    expect(w.values[a.target.key]).toBe(9);
    return a;
  }

  /** The read hid the number and asked the count again. */
  async function readAgain(a: ReturnType<typeof manual>) {
    expect(w.values[a.target.key]).toBeNull();
    await settle();
    expect(a.calls).toHaveLength(2);
    a.calls[1].resolve(10);
    await flush();
    expect(w.values[a.target.key]).toBe(10);
  }

  const contacts: CrmView = { ...DEFAULT_VIEW, tab: "contacts", layout: "list" };
  const board: CrmView = { ...DEFAULT_VIEW, tab: "deals", layout: "board" };
  const leadBoard: CrmView = { ...DEFAULT_VIEW, tab: "leads", layout: "board" };

  it("the list (loadList)", async () => {
    const a = await painted();
    await store().loadList("contacts", contacts);
    await readAgain(a);
  });

  it("a failed read of the list", async () => {
    const a = await painted();
    stub.restore();
    stub = stubFetch(() => ({ detail: "down" }), 503);
    await store().loadList("contacts", contacts);
    await readAgain(a);
  });

  it("Load more, because it shows the total of its own read", async () => {
    useCrmStore.setState({ lastView: contacts, page: 1, hasMore: true, loadingMore: false });
    const a = await painted();
    await store().loadMore();
    await readAgain(a);
  });

  it("N1: the deals board (loadBoard)", async () => {
    const a = await painted();
    await store().loadBoard(board);
    await readAgain(a);
  });

  it("N1: the leads board reads each lane, and costs one round", async () => {
    const a = await painted();
    await store().loadLeadBoard(leadBoard);
    await readAgain(a);
  });

  it("the page of one lane keeps the counts, because no total changes", async () => {
    const a = await painted();
    await store().loadBoard(board);
    await readAgain(a);
    total = 30;
    await store().loadLaneMore("s1");
    await settle();
    expect(a.calls).toHaveLength(2);
    expect(w.values[a.target.key]).toBe(10);
  });

  it("a count read, a lookup and a write of a saved view do not", async () => {
    const a = await painted();
    await readCount({ kind: "list", entity: "contacts", query: { page: 1, page_size: 1 } });
    await api.listRecords("contacts", { q: "an" });
    await api.patchView("v1", { name: "New name" });
    await settle();
    expect(a.calls).toHaveLength(1);
    expect(w.values[a.target.key]).toBe(9);
  });

  it("a record write drops each count, also when it is refused", async () => {
    const a = await painted();
    stub.restore();
    stub = stubFetch(() => ({ detail: "no" }), 409);
    await expect(api.patchRecord("leads", "l1", {})).rejects.toThrow();
    await readAgain(a);
  });

  it("the module list reads the counts again after page 1, a failure and Load more", () => {
    const src = read("./ModuleList.tsx");
    expect(src.match(/recountAfterListRead\(VIEW_COUNT_PREFIX\)/g)).toHaveLength(2);
    // Page 1 calls it in `finally`, so an answer, a near-spelling answer and a failure all do.
    expect(src).toMatch(/\.finally\(\(\) => \{\s*if \(asked === latest\.current\) recountAfterListRead/);
  });

  it("the store calls it in each read path of the screen", () => {
    const src = read("../lib/store.ts");
    expect(src.match(/recountAfterListRead\(VIEW_COUNT_PREFIX\)/g)).toHaveLength(4);
  });

  it("the hooks watch the targets of the list on screen", () => {
    const hook = read("../../../lib/savedViews/useViewCounts.ts");
    expect(hook).toMatch(/useEffect\(\s*\(\) =>\s*watchCounts\(latest\.current,/);
    expect(hook).toMatch(/watchCounts\(latest\.current[\s\S]*?\[signature\],\s*\);/);
    const crm = read("../lib/useCrmViewCounts.ts");
    expect(crm).toContain("useViewCounts(countTargets(input))");
    const page = read("../page.tsx");
    expect(page).toContain("useCrmViewCounts({");
    expect(page.match(/counts=\{viewCounts\}/g)).toHaveLength(2);
    expect(page).toContain("dropCounts(api.VIEW_COUNT_PREFIX)");
    expect(read("./CrmViewBar.tsx")).toContain("counts={counts}");
    expect(read("./ModuleList.tsx")).toContain("counts={counts}");
  });
});

// ── The verifier's two cases, end to end in the client ──────────────────────

describe("a chip equals the list or board that the member just read", () => {
  const SCOPE = "ann@x.test|org-a";
  const w = watcher();
  let stub: ReturnType<typeof stubFetch>;
  let total = 9;
  const counted = () => stub.urls.filter((u) => u.includes("page_size=1")).length;

  beforeEach(() => {
    vi.useFakeTimers();
    total = 9;
    stub = stubFetch((url) =>
      url.includes("/pipeline")
        ? {
            lanes: [
              { status: { id: "s1", name: "New", position: 0 }, rows: [], count: total - 1, amount: 0 },
              { status: { id: "s2", name: "Won", position: 1 }, rows: [], count: 1, amount: 0 },
            ],
          }
        : { rows: [], total },
    );
  });
  afterEach(async () => {
    stub.restore();
    await w.reset();
    vi.useRealTimers();
  });

  function mount(entity: "contacts" | "deals", view: CrmView, mine: SavedView) {
    const targets = countTargets({
      scope: entity,
      memberScope: SCOPE,
      views: [mine],
      activeId: null,
      view,
      me: "ann@x.test",
      ctx: CTX,
    });
    w.watch(targets);
    return (id: string | null) => w.values[targets.find((t) => t.id === id)!.key];
  }

  it("(a) Deals board, Mine: a deal lands, 33 s pass, a click on Mine: the chip equals the board", async () => {
    const view: CrmView = { ...DEFAULT_VIEW, tab: "deals", layout: "board", pipelineId: "p1" };
    const mine = deals({ owner: "me" }, { id: "mine", layout: "board" });
    const chip = mount("deals", view, mine);
    await settle();
    expect(chip("mine")).toBe(9);
    total = 10; // another actor adds a deal that Ann owns
    await vi.advanceTimersByTimeAsync(33_000);
    await useCrmStore.getState().loadBoard({ ...parseView(serializeView(applyView(mine))) });
    const onBoard = useCrmStore.getState().lanes.reduce((n, lane) => n + lane.count, 0);
    expect(onBoard).toBe(10);
    // Never the old 9 beside the new board.
    expect(chip("mine")).toBeNull();
    await settle();
    expect(chip("mine")).toBe(onBoard);
    expect(chip(null)).toBe(onBoard);
  });

  it("(b) Contacts list, Mine: a contact lands, 33 s pass, a click on Mine: the chip equals the list", async () => {
    const view: CrmView = { ...DEFAULT_VIEW, tab: "contacts", layout: "list" };
    const mine = saved({ owner: "me" }, { id: "mine", entity: "contacts" });
    const chip = mount("contacts", view, mine);
    await settle();
    expect([chip(null), chip("mine")]).toEqual([9, 9]);
    expect(counted()).toBe(2);
    total = 10;
    await vi.advanceTimersByTimeAsync(33_000);
    await useCrmStore.getState().loadList("contacts", parseView(serializeView(applyView(mine))));
    expect(useCrmStore.getState().total).toBe(10);
    expect(chip("mine")).toBeNull();
    await settle();
    expect([chip(null), chip("mine")]).toEqual([10, 10]);
    // The cost of one list read: one count request for each chip.
    expect(counted()).toBe(4);
  });
});

// ── The chip ────────────────────────────────────────────────────────────────

describe("the chip and the room of its number", () => {
  const noop = () => undefined;
  const draw = (counts?: ReadonlyMap<string | null, ChipCount>) =>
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
    [...html.matchAll(/<span class="([^"]*)" data-testid="view-count">(.*?)<\/span><\/button>/g)].map(
      (m) => ({ cls: m[1], inner: m[2] }),
    );
  const shown = (inner: string) => (inner.includes("aria-hidden") ? "" : inner);

  it("draws the count of each chip that has one, grouped, and 0 as 0", () => {
    const html = draw(
      new Map<string | null, ChipCount>([
        [null, { value: 3993, room: 3993 }],
        ["a", { value: 0, room: 0 }],
      ]),
    );
    expect(slots(html).map((s) => shown(s.inner))).toEqual(["3,993", "0"]);
  });

  it("a pending or failed count shows no number, and keeps the width of its last number hidden", () => {
    const html = draw(
      new Map<string | null, ChipCount>([
        [null, { value: null, room: 0 }],
        ["a", { value: null, room: 1234 }],
      ]),
    );
    const [first, second] = slots(html);
    expect(shown(first.inner)).toBe("");
    expect(first.inner).toContain(">0<");
    expect(second.inner).toContain(">1,234<");
    expect(second.inner).toMatch(/class="invisible" aria-hidden="true"/);
    expect(first.cls).toBe(COUNT_SLOT);
    expect(COUNT_SLOT).toContain("tabular-nums");
  });

  it("N6: the slot reserves no fixed width, so a pill has its normal gaps", () => {
    expect(COUNT_SLOT).not.toMatch(/min-w|text-left/);
  });

  it("a chip that cannot have a count keeps no room", () => {
    expect(slots(draw(new Map([["a", { value: null, room: 0 }]])))).toHaveLength(1);
  });

  it("the same markup as before the counts, with no counts", () => {
    const html = draw();
    expect(html).not.toContain("view-count");
    expect(html).not.toContain("tabular-nums");
    expect(draw(new Map())).not.toContain("view-count");
  });
});

describe("CRM-UI-3 the list behind a module card reads again after a save", () => {
  it("the card says that a save was kept, only after the write answers", () => {
    const sheet = read("./ModuleRecordSheet.tsx");
    expect(sheet).toMatch(
      /await api\.patchModuleRecord\(module, id, body\);[\s\S]{0,200}?onSaved\(\);[\s\S]{0,60}?return true;/,
    );
  });

  it("the page reads the module list again on that signal", () => {
    const page = read("../page.tsx");
    expect(page).toMatch(/onSaved=\{\(\) => setModuleReload\(\(n\) => n \+ 1\)\}/);
    expect(page).toMatch(/reloadToken=\{moduleReload\}/);
  });

  it("a landing that is not resolved yet reads no count", () => {
    expect(read("../page.tsx")).toMatch(/scope: landingPending \? null : viewScope,/);
  });
});

