/**
 * BRAIN-8b-2 fence: the columns, the cells and the pages of a table of a core list, and the view that `mapView` makes.
 * `tests/unit/test_studio_core_reads.py` holds the columns equal to the server.
 *
 * Mutation: give every column when a view names none (`coreColumnsOf`) -> "never shows every key" turns red.
 * Mutation: read `amount` as minor units in `coreCell` -> "an amount shows with its own currency" turns red.
 * Mutation: drop the `object` test in `mapView` -> "a view that also names an object" turns red.
 */
import { describe, expect, it } from "vitest";

import { CORE_COLUMNS, CORE_LIST_WORDS, CORE_TABLE_PAGE, coreCell, coreColumnsOf, coreListOf, corePageFacts, type CoreColumn } from "./coreColumns";
import { CORE_READS } from "./doorVet";
import { checkDraft } from "./draftProblems";
import { countView, countSourceFor } from "./railCounts";
import type { ViewDef } from "./manifest";
import type { PageModel } from "./pageModel";
import { removeCellGuarded } from "./tabEdit";
import { CORE_VIEW_SENTENCE, mapView, type ViewMapContext } from "./viewBlocks";

const ACTIONS = [{ id: "deals", uses: "crm.list_deals" }, { id: "deal", uses: "crm.get_deal" }, { id: "jobs", uses: "object:job.list" }];
const JOB = { id: "o1", name: "job", label: "Job", rules: [], fields: [{ key: "title", type: "text", label: "Title" }] };
const ctx = (over: object = {}) => ({ objects: [JOB], actions: ACTIONS, owner: true, ...over }) as unknown as ViewMapContext;
const view = (over: object = {}) => ({ id: "deals", block: "table", title: "Open deals", source: { action: "deals" }, columns: ["amount", "name"], ...over }) as unknown as ViewDef;
const col = (uses: string, key: string) => CORE_COLUMNS[uses].find((c) => c[0] === key) as CoreColumn;
const plain = (s: unknown) => String(s).replace(/\u00a0/g, " ");

describe("the columns of a core list", () => {
  it("names each list and no get, with words for each", () => {
    const lists = CORE_READS.filter((u) => u.includes(".list_")).sort();
    expect(Object.keys(CORE_COLUMNS).sort()).toEqual(lists);
    expect(Object.keys(CORE_LIST_WORDS).sort()).toEqual(lists);
  });
  it("keeps the order of the view, takes each column once, and never shows every key", () => {
    expect(coreColumnsOf("crm.list_deals", ["amount", "name", "amount", "custom", "id"]).map((c) => c[0])).toEqual(["amount", "name"]);
    expect(coreColumnsOf("crm.list_deals", [])).toEqual([]);
    expect(coreColumnsOf("crm.list_deals", undefined)).toEqual([]);
    expect(coreColumnsOf("crm.get_deal", ["name"])).toEqual([]);
  });
  it("finds the list through a declared action only, and never through a name of Object", () => {
    expect(coreListOf(view(), ACTIONS)).toBe("crm.list_deals");
    expect(coreListOf({ source: { action: "crm.list_deals" } }, ACTIONS)).toBeNull();
    expect(coreListOf({ source: { action: "deal" } }, ACTIONS)).toBeNull();
    expect(coreListOf({ source: { action: "x" } }, [{ id: "x", uses: "constructor" }])).toBeNull();
    // The door runs the first action of an id.
    expect(coreListOf(view(), [{ id: "deals", uses: "object:job.list" }, ...ACTIONS])).toBeNull();
  });
});

describe("the cells", () => {
  const amount = col("crm.list_deals", "amount");
  it("an amount shows with its own currency", () => {
    expect(plain(coreCell(amount, { amount: 125000, currency: "INR" }))).toBe("₹1,25,000.00");
    expect(plain(coreCell(amount, { amount: 1250.5, currency: "usd" }))).toMatch(/\$1,250\.50$/);
    expect(plain(coreCell(amount, { amount: 5000, currency: "JPY" }))).toMatch(/5,000$/);
    // The CRM keeps a free text code. Such a code never breaks the table.
    expect(plain(coreCell(amount, { amount: 10, currency: "RUPEES" }))).toBe("RUPEES 10.00");
    expect(coreCell(amount, { amount: null, currency: "INR" })).toBe("");
  });
  it("a probability is a whole percent, and a task number has no grouping", () => {
    expect(coreCell(col("crm.list_deals", "probability"), { probability: 50 })).toBe("50%");
    expect(coreCell(col("projects.list_tasks", "task_number"), { task_number: 12345 })).toBe("12345");
    expect(coreCell(col("projects.list_tasks", "tags"), { tags: ["a", "b"] })).toBe("a, b");
  });
  it("a value of another shape gives an empty cell and never JSON", () => {
    for (const [uses, cols] of Object.entries(CORE_COLUMNS)) {
      for (const c of cols) expect(coreCell(c, { [c[0]]: { a: 1 } }), `${uses} ${c[0]}`).toBe("");
    }
  });
});

describe("the pages", () => {
  it("shows the range and stops at the last page", () => {
    expect(CORE_TABLE_PAGE).toBe(25);
    expect(corePageFacts(1, 25, 61)).toEqual({ words: "Rows 1 to 25 of 61", hasNext: true });
    expect(corePageFacts(3, 11, 61)).toEqual({ words: "Rows 51 to 61 of 61", hasNext: false });
    expect(corePageFacts(2, 25, 50)).toEqual({ words: "Rows 26 to 50 of 50", hasNext: false });
    expect(corePageFacts(4, 0, 61)).toEqual({ words: null, hasNext: false });
  });
  it("with no total, a short page is the last one", () => {
    expect(corePageFacts(1, 25, undefined)).toEqual({ words: "Rows 1 to 25", hasNext: true });
    expect(corePageFacts(2, 3, null)).toEqual({ words: "Rows 26 to 28", hasNext: false });
  });
});

describe("mapView", () => {
  it("makes a read-only core table, for the owner and for a member with no role", () => {
    const want = { kind: "core", title: "Open deals", action: "crm.list_deals", columns: [col("crm.list_deals", "amount"), col("crm.list_deals", "name")] };
    expect(mapView(view(), ctx())).toEqual(want);
    expect(mapView(view(), ctx({ owner: false, can: { job: { verbs: [], closed: [], unread: [], noNew: [], changed: null } } }))).toEqual(want);
  });
  it("a view that also names an object, a view with no known column, another block and a get give the sentence", () => {
    for (const bad of [{ object: "job" }, { source: { action: "deals", object: "job" } }, { columns: [] }, { columns: ["custom"] },
      { block: "board" }, { block: "stat" }, { source: { action: "deal" } }]) {
      expect(mapView(view(bad), ctx()), JSON.stringify(bad)).toEqual({ kind: "problem", reason: CORE_VIEW_SENTENCE });
    }
  });
  it("a table of an object keeps its node", () => {
    expect(mapView(view({ source: { action: "jobs" }, columns: [] }), ctx())?.kind).toBe("node");
  });
});

describe("the rail and the draft", () => {
  const page = { id: "p", title: "P", header: null, cols: 1, tabs: [], sections: [], side: null, layout: null, regions: {}, bulk: [],
    cells: [{ view: "deals", span: 1 }, { view: "jobs", span: 1 }] } as unknown as PageModel;
  const jobs = view({ id: "jobs", object: "job", source: undefined, columns: [] });
  it("a rail count passes over a core table and counts the table of the app", () => {
    expect(countView(page, [view(), jobs], ACTIONS)?.id).toBe("jobs");
    expect(countSourceFor(page, [view(), jobs], [JOB], ACTIONS)?.action).toBe("object:job.list");
    expect(countSourceFor(page, [view()], [JOB], ACTIONS)).toBeNull();
  });
  it("the IDE keeps the last table of the app on a counted page, because a core table gives no count", () => {
    const cells = [{ view: "jobs" }, { view: "deals" }];
    const m = { actions: ACTIONS, views: [view(), jobs], pages: [{ id: "p", title: "P", cells }], nav: [{ rows: [{ page: "p", count: true }] }] };
    expect(removeCellGuarded(m, "p", { tabId: null, index: 0 })).toBe(m);
    expect(removeCellGuarded(m, "p", { tabId: null, index: 1 })).not.toBe(m);
  });
  it("the quick checks name the faults that the server names, at the same paths", () => {
    const draft = (v: object) => ({ studio: 1, id: "a", name: "A", purpose: "B", objects: [JOB], actions: ACTIONS, views: [view(v)] });
    const paths = (v: object) => checkDraft(draft(v)).filter((p) => p.severity === "error").map((p) => p.path);
    expect(paths({})).toEqual([]);
    expect(paths({ columns: [] })).toEqual(["$.views[0].columns"]);
    expect(paths({ columns: ["name", "custom", "name"] })).toEqual(["$.views[0].columns[1]", "$.views[0].columns[2]"]);
    expect(paths({ object: "job" })).toEqual(["$.views[0].object"]);
    expect(paths({ emphasis: "card", sort: "name" })).toEqual(["$.views[0].emphasis", "$.views[0].sort"]);
    expect(paths({ source: { action: "deals", args: { include_archived: true } } })).toEqual(["$.views[0].source.args"]);
    expect(paths({ block: "board" })).toEqual(["$.views[0].source.action"]);
    expect(paths({ source: { action: "deal" } })).toEqual(["$.views[0].source.action"]);
  });
});
