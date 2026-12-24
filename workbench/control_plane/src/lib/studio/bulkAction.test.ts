/**
 * STU-LY-2b fence: the model of the bulk bar (`specs/studio_layouts.md` §4 L2, task 3356).
 *
 * Which actions a bulk bar may offer, where the page and the mapper carry them, and what one
 * run does: it asks first, sends one `run(action, {id})` for each selected record, one at a time,
 * goes on after a failure, and drops the reads once.
 *
 * Mutation 1: let `bulkActionsFor` skip the `owner` test. "a viewer gets none" turns red.
 * Mutation 2: accept an update with no `set`. "refuses each other action" turns red.
 * Mutation 3: run the records with `Promise.all`. "one at a time" turns red.
 * Mutation 4: `break` after a failed record. "a failed record does not stop the others" turns red.
 * Mutation 5: drop `pressOnce` in `confirm`. "a second press sends nothing" turns red.
 * Mutation 6: invalidate inside the loop. "drops the reads once" turns red.
 * Mutation 7: count a 202 as done. "a 202 is waiting, not done" turns red.
 * Mutation 8: make `keep` a no-op. "a new read drops the ids" turns red.
 * Mutation 9: drop the `pages` filter of `dropActions`. "a deleted action leaves no id" turns red.
 * Mutation 10: let `bulkStoreFor` keep each store. "a return after a run starts with no selection" turns red.
 * Mutation 11: drop `inFlight.set` in `confirm`. "takes the store of the run back" turns red.
 * Mutation 12: drop the `inFlight.has` test of `confirm`. "a second store of the table" turns red.
 * Mutation 13: drop `door.scope` from `tableKey`. "a run holds its own app only" turns red.
 * Mutation 14: drop `table` from `tableKey`. "a run holds its own table only" turns red.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const cache = vi.hoisted(() => ({ invalidate: vi.fn() }));
vi.mock("@/lib/dataCache", async (original) => ({
  ...(await original<typeof import("@/lib/dataCache")>()),
  invalidate: cache.invalidate,
}));

import {
  type BulkAction, bulkActionsFor, bulkCopy, bulkCountLine, bulkLeftNote, bulkStoreFor, bulkSummary, createBulkStore,
  parseBulkActions, plainActionName,
} from "@/lib/studio/bulkAction";
import type { ActionResult, StudioDataDoor } from "@/lib/studio/dataDoor";
import { removeObject } from "@/lib/studio/draftEdit";
import { buildPage, readPage } from "@/lib/studio/pageModel";
import { WAITING_SENTENCE, mapAnswer } from "@/lib/studio/realDoor";
import { ACTION_FAILED } from "@/lib/studio/TypedActionButton";
import type { ViewDef } from "@/lib/studio/manifest";
import { mapView, type ViewMapContext } from "@/lib/studio/viewBlocks";

beforeEach(() => cache.invalidate.mockClear());

const ACTIONS = [
  { id: "list_visits", uses: "object:visit.list" },
  { id: "mark_done", uses: "object:visit.update", set: { status: "done" } },
  { id: "close_visit", title: "Close the visit", uses: "object:visit.update", set: { status: "closed" } },
  { id: "remove_visit", uses: "object:visit.delete" },
  { id: "edit_visit", uses: "object:visit.update" },
  { id: "empty_set", uses: "object:visit.update", set: {} },
  { id: "add_visit", uses: "object:visit.create", set: { status: "new" } },
  { id: "other_delete", uses: "object:note.delete" },
  { id: "post", uses: "logic:post_stock" },
  { id: "flow", uses: "workflow:11111111-1111-1111-1111-111111111111" },
  { id: "mail", uses: "integration:zoho" },
  { id: "tool", uses: "mcp:tally.post" },
  { id: "render_visit", uses: "object:visit.render" },
];
const OWNER = { actions: ACTIONS, owner: true };

describe("the eligible actions", () => {
  it("offers an update with a set and the delete of the table's object, with a title or a plain name", () => {
    expect(bulkActionsFor(["mark_done", "close_visit", "remove_visit"], OWNER, "visit")).toEqual([
      { action: "mark_done", label: "Mark done", remove: false },
      { action: "close_visit", label: "Close the visit", remove: false },
      { action: "remove_visit", label: "Remove visit", remove: true },
    ]);
    expect(plainActionName("mark_all__done")).toBe("Mark all done");
  });

  it("refuses each other action", () => {
    for (const id of ["list_visits", "edit_visit", "empty_set", "add_visit", "other_delete", "post", "flow", "mail",
      "tool", "render_visit", "gone"]) {
      expect(bulkActionsFor([id], OWNER, "visit"), id).toEqual([]);
    }
  });

  it("a viewer gets none, and a page with no bulk gets none", () => {
    expect(bulkActionsFor(["mark_done"], { actions: ACTIONS, owner: false }, "visit")).toEqual([]);
    expect(bulkActionsFor(undefined, OWNER, "visit")).toEqual([]);
    expect(bulkActionsFor([], OWNER, "visit")).toEqual([]);
  });

  it("drops a repeated id and each past the third", () => {
    const ids = ["mark_done", "mark_done", "close_visit", "remove_visit"];
    expect(bulkActionsFor(ids, OWNER, "visit").map((a) => a.action)).toEqual(["mark_done", "close_visit", "remove_visit"]);
  });

  it("reads the actions of a node and drops a bad item", () => {
    const good = { action: "mark_done", label: "Mark done", remove: false };
    expect(parseBulkActions([good, { action: "object:x.delete", label: "x", remove: true }, { action: "a", label: " ", remove: false },
      { action: "a", label: "A" }, null, "x"])).toEqual([good]);
    expect(parseBulkActions(undefined)).toEqual([]);
  });
});

const VIEWS: ViewDef[] = [{ id: "all", block: "table", object: "visit" } as ViewDef];
const PAGE = { id: "p", layout: "table_workspace", regions: { main: ["all"] } };

describe("the page model", () => {
  it("keeps the ids of a table workspace, and only there", () => {
    expect(readPage({ ...PAGE, bulk: ["mark_done", "mark_done", 5, "Bad", "a", "b", "c"] })?.bulk).toEqual(["mark_done", "a", "b"]);
    expect(readPage(PAGE)?.bulk).toEqual([]);
    expect(readPage({ id: "q", layout: "board", regions: { main: ["all"] }, bulk: ["a"] })?.bulk).toEqual([]);
    expect(readPage({ id: "g", cells: [{ view: "all" }], bulk: ["a"] })?.bulk).toEqual([]);
    expect(buildPage({ views: VIEWS }).page.bulk).toEqual([]);
  });
});

const OBJECTS = [{ name: "visit", label: "Visit", fields: [{ key: "name", type: "text", label: "Name", required: false,
  many: false, options: null, to: null, hot: true }, { key: "status", type: "select", label: "Status", required: false,
  many: false, options: ["new", "done"], to: null, hot: true }], rules: [] }] as unknown as ViewMapContext["objects"];

const bulkOf = (ctx: Partial<ViewMapContext>, view: ViewDef = VIEWS[0]) => {
  const m = mapView(view, {
    actions: ACTIONS, objects: OBJECTS, owner: true, bulk: { view: "all", ids: ["mark_done", "remove_visit"] }, ...ctx,
  });
  return m?.kind === "node" ? (m.node.props.data as { bulk?: BulkAction[] } | undefined)?.bulk : undefined;
};

describe("the mapper", () => {
  it("gives the main table its actions", () => {
    expect(bulkOf({})?.map((a) => a.action)).toEqual(["mark_done", "remove_visit"]);
  });

  it("gives none to another view, to a viewer, to the board switch and to a page with no bulk", () => {
    expect(bulkOf({}, { ...VIEWS[0], id: "second" })).toBeUndefined();
    expect(bulkOf({ owner: false })).toBeUndefined();
    expect(bulkOf({ lens: { view: "all", layout: "board", group: "status" } })).toBeUndefined();
    expect(bulkOf({ bulk: null })).toBeUndefined();
  });
});

describe("a deleted action", () => {
  it("a deleted action leaves no id in bulk, and an empty bulk goes", () => {
    const m = {
      objects: [{ name: "visit", fields: [] }, { name: "note", fields: [] }],
      actions: [{ id: "keep", uses: "object:visit.delete" }, { id: "drop", uses: "object:note.delete" }],
      views: [{ id: "all", block: "table", object: "visit" }],
      pages: [{ ...PAGE, bulk: ["keep", "drop"] }, { ...PAGE, id: "q", bulk: ["drop"] }],
    };
    const out = removeObject(m, "note") as { pages: { id: string; bulk?: string[] }[] };
    expect(out.pages[0].bulk).toEqual(["keep"]);
    expect("bulk" in out.pages[1]).toBe(false);
    expect(m.pages[0].bulk).toEqual(["keep", "drop"]);
  });
});

type Run = (action: string, args?: Record<string, unknown>) => Promise<ActionResult>;
function fakeDoor(run: Run): StudioDataDoor & { run: ReturnType<typeof vi.fn> } {
  return { scope: "t:bulk", read: async () => [], run: vi.fn(run) };
}
const DONE: BulkAction = { action: "mark_done", label: "Mark done", remove: false };
const ROWS = [{ id: "a", name: "Acme" }, { id: "b", name: "Bolt" }, { id: "c", name: "Core" }, { id: "d", name: "Dune" }];
const tick = () => new Promise((r) => setTimeout(r, 0));
const selectedOf = (s: ReturnType<typeof createBulkStore>) => [...s.getState().selected];

function asked(run: Run, ids: string[] = ["a", "b", "c"]) {
  const door = fakeDoor(run);
  const store = createBulkStore(door);
  ids.forEach((id) => store.toggle(id));
  store.ask(DONE, ROWS);
  return { door, store };
}

describe("a run", () => {
  it("a button press asks and sends nothing, and Cancel sends nothing", () => {
    const { door, store } = asked(async () => ({ ok: true }));
    expect(store.getState().asking?.targets.map((t) => t.id)).toEqual(["a", "b", "c"]);
    store.cancel();
    expect(store.getState().asking).toBeNull();
    expect(door.run).not.toHaveBeenCalled();
    expect(selectedOf(store)).toEqual(["a", "b", "c"]);
  });

  it("with nothing selected there is no question", () => {
    const store = createBulkStore(fakeDoor(async () => ({ ok: true })));
    store.ask(DONE, ROWS);
    expect(store.getState().asking).toBeNull();
  });

  it("sends run(id, {id}) once for each selected record, one at a time, in the order of the read", async () => {
    const open: Array<(r: ActionResult) => void> = [];
    const { door, store } = asked(() => new Promise((r) => open.push(r)), ["c", "a"]);
    const run = store.confirm();
    await tick();
    expect(door.run.mock.calls).toEqual([["mark_done", { id: "a" }]]);
    open[0]({ ok: true });
    await tick();
    expect(door.run.mock.calls).toEqual([["mark_done", { id: "a" }], ["mark_done", { id: "c" }]]);
    expect(cache.invalidate).not.toHaveBeenCalled();
    open[1]({ ok: true });
    await expect(run).resolves.toMatchObject({ total: 2, done: 2, problems: [] });
    expect(door.run).toHaveBeenCalledTimes(2);
  });

  it("a second press sends nothing while the first runs, and a tick or Cancel changes nothing", async () => {
    let release: (r: ActionResult) => void = () => {};
    const { door, store } = asked(() => new Promise((r) => { release = r; }), ["a"]);
    const first = store.confirm();
    await expect(store.confirm()).resolves.toBeNull();
    store.toggle("b");
    store.cancel();
    store.clear();
    store.ask(DONE, ROWS);
    expect(door.run).toHaveBeenCalledTimes(1);
    expect(store.getState()).toMatchObject({ running: true });
    expect(store.getState().asking).not.toBeNull();
    expect(selectedOf(store)).toEqual(["a"]);
    release({ ok: true });
    await first;
    await expect(store.confirm()).resolves.toBeNull();
    expect(door.run).toHaveBeenCalledTimes(1);
  });

  it("a failed record does not stop the others, and each failed row is listed by name with the door's words", async () => {
    const { door, store } = asked(async (_a, args) => {
      if (args?.id === "a") return mapAnswer(404, {});
      if (args?.id === "b") throw new Error("boom");
      if (args?.id === "c") return { ok: false, message: "Visit is locked." };
      return { ok: true };
    }, ["a", "b", "c", "d"]);
    const result = await store.confirm();
    expect(door.run).toHaveBeenCalledTimes(4);
    expect(result).toMatchObject({ label: "Mark done", total: 4, done: 1 });
    expect(result?.problems).toEqual([
      { id: "a", name: "Acme", waiting: false, message: "That record is gone. Reload the list." },
      { id: "b", name: "Bolt", waiting: false, message: ACTION_FAILED },
      { id: "c", name: "Core", waiting: false, message: "Visit is locked." },
    ]);
    expect(selectedOf(store)).toEqual(["a", "b", "c"]);
    expect(bulkSummary(result!)).toBe("Mark done: 1 of 4 records done. 3 failed.");
  });

  it("drops the reads once, after the last record, also when each record fails", async () => {
    await asked(async () => ({ ok: true })).store.confirm();
    expect(cache.invalidate).toHaveBeenCalledTimes(1);
    expect(cache.invalidate).toHaveBeenCalledWith("studio:t:bulk:");
    cache.invalidate.mockClear();
    await asked(async () => ({ ok: false, message: "No." })).store.confirm();
    expect(cache.invalidate).toHaveBeenCalledTimes(1);
  });

  it("a 202 is waiting, not done, and it leaves the selection so a second press cannot ask twice", async () => {
    const { store } = asked(async (_a, args) => (args?.id === "b" ? mapAnswer(202, {}) : { ok: true }), ["a", "b"]);
    const result = await store.confirm();
    expect(result).toMatchObject({ total: 2, done: 1 });
    expect(result?.problems).toEqual([{ id: "b", name: "Bolt", waiting: true, message: WAITING_SENTENCE }]);
    expect(bulkSummary(result!)).toBe("Mark done: 1 of 2 records done. 1 waiting for approval.");
    expect(selectedOf(store)).toEqual([]);
  });

  it("successful rows leave the selection, and the result closes", async () => {
    const { store } = asked(async () => ({ ok: true }));
    await store.confirm();
    expect(selectedOf(store)).toEqual([]);
    expect(store.getState()).toMatchObject({ asking: null, running: false });
    store.dismiss();
    expect(store.getState().result).toBeNull();
  });
});

describe("a new read", () => {
  it("a new read drops the ids that the rows no longer hold", () => {
    const store = createBulkStore(fakeDoor(async () => ({ ok: true })));
    ["a", "b", "c"].forEach((id) => store.toggle(id));
    store.keep(new Set(["a", "c", "z"]));
    expect(selectedOf(store)).toEqual(["a", "c"]);
  });

  it("an open question follows, and closes when no record of it is left", async () => {
    const { door, store } = asked(async () => ({ ok: true }), ["a", "b"]);
    store.keep(new Set(["b"]));
    expect(store.getState().asking?.targets.map((t) => t.id)).toEqual(["b"]);
    store.keep(new Set());
    expect(store.getState().asking).toBeNull();
    await store.confirm();
    expect(door.run).not.toHaveBeenCalled();
  });

  it("a run in flight keeps the records that it was asked for", async () => {
    let release: (r: ActionResult) => void = () => {};
    const { door, store } = asked(() => new Promise((r) => { release = r; }), ["a", "b"]);
    const run = store.confirm();
    await tick();
    store.keep(new Set());
    release({ ok: true });
    await tick();
    release({ ok: true });
    await run;
    expect(door.run.mock.calls.map((c) => c[1])).toEqual([{ id: "a" }, { id: "b" }]);
  });
});

describe("one store for each page and view", () => {
  it("another page or view gets its own store, so no selection moves there", () => {
    const door = fakeDoor(async () => ({ ok: true }));
    const first = bulkStoreFor(door, "p:all");
    first.toggle("a");
    expect(selectedOf(bulkStoreFor(door, "q:all"))).toEqual([]);
    expect(selectedOf(bulkStoreFor(door, "p:open"))).toEqual([]);
  });

  it("a return after a run starts with no selection", async () => {
    const door = fakeDoor(async () => ({ ok: true }));
    const first = bulkStoreFor(door, "p:all");
    first.toggle("a");
    expect(bulkStoreFor(door, "p:all")).not.toBe(first);
    first.ask(DONE, ROWS);
    await first.confirm();
    expect(bulkStoreFor(door, "p:all")).not.toBe(first);
  });

  it("a table that mounts again during a run takes the store of the run back, and starts no second run", async () => {
    let release: (r: ActionResult) => void = () => {};
    const door = fakeDoor(() => new Promise((r) => { release = r; }));
    const first = bulkStoreFor(door, "p:all");
    first.toggle("a");
    first.ask(DONE, ROWS);
    const run = first.confirm();
    await tick();
    // A new door of the same app, as a return to the page may give.
    const again = bulkStoreFor(fakeDoor(async () => ({ ok: true })), "p:all");
    expect(again).toBe(first);
    expect(again.getState().running).toBe(true);
    again.ask(DONE, ROWS);
    await expect(again.confirm()).resolves.toBeNull();
    expect(door.run).toHaveBeenCalledTimes(1);
    release({ ok: true });
    await run;
  });

  it("a second store of the table that was made before the run cannot start one either", async () => {
    let release: (r: ActionResult) => void = () => {};
    const door = fakeDoor(() => new Promise((r) => { release = r; }));
    const early = bulkStoreFor(door, "p:two");
    const other = bulkStoreFor(door, "p:two");
    for (const s of [early, other]) {
      s.toggle("a");
      s.ask(DONE, ROWS);
    }
    const run = early.confirm();
    await expect(other.confirm()).resolves.toBeNull();
    await tick();
    expect(door.run).toHaveBeenCalledTimes(1);
    release({ ok: true });
    await run;
    // The run ended, so the table is free again.
    const next = other.confirm();
    await tick();
    release({ ok: true });
    await next;
    expect(door.run).toHaveBeenCalledTimes(2);
  });

  const running = async (table: string) => {
    let release: (r: ActionResult) => void = () => {};
    const door = fakeDoor(() => new Promise((r) => { release = r; }));
    const store = bulkStoreFor(door, table);
    store.toggle("a");
    store.ask(DONE, ROWS);
    const run = store.confirm();
    await tick();
    // The run must end in each test, because the map of runs is module state.
    const end = async () => { release({ ok: true }); await run; };
    return { door, store, end };
  };

  it("a run holds its own table only", async () => {
    const { door, store, end } = await running("p:all");
    const others = [bulkStoreFor(door, "q:all"), bulkStoreFor(door, "p:open")];
    await end();
    for (const s of others) expect(s).not.toBe(store);
  });

  it("a run holds its own app only", async () => {
    const { door, store, end } = await running("p:all");
    const other = bulkStoreFor({ ...door, scope: "other:live" }, "p:all");
    await end();
    expect(other).not.toBe(store);
  });

  it("knows whether a view listens", () => {
    const store = bulkStoreFor(fakeDoor(async () => ({ ok: true })), "p:all");
    expect(store.watched()).toBe(false);
    const off = store.subscribe(() => {});
    expect(store.watched()).toBe(true);
    off();
    expect(store.watched()).toBe(false);
  });

  it("the mapper names the page and the view", () => {
    const scopeOf = (page: string) => {
      const m = mapView(VIEWS[0], { actions: ACTIONS, objects: OBJECTS, owner: true, bulk: { view: "all", ids: ["mark_done"], page } });
      return m?.kind === "node" ? (m.node.props.data as { bulkScope?: string }).bulkScope : undefined;
    };
    expect(scopeOf("p")).toBe("p:all");
    expect(scopeOf("q")).toBe("q:all");
  });
});

describe("the words", () => {
  it("name each row that a run did not finish", () => {
    expect(bulkLeftNote({ label: "Mark done", total: 4, done: 1, problems: [
      { id: "a", name: "Acme", waiting: false, message: "x" }, { id: "b", name: "Bolt", waiting: true, message: "y" },
      { id: "c", name: "Core", waiting: false, message: "z" },
    ] })).toBe("Failed: Acme, Core. Waiting for approval: Bolt.");
  });

  it("name the action and the count, and a delete says that it stays done", () => {
    expect(bulkCopy(DONE, 3, 0)).toMatchObject({ heading: "Mark done?", confirmLabel: "Mark done", note: null });
    expect(bulkCopy(DONE, 3, 0).body).toContain("3 records");
    const gone = bulkCopy({ action: "x", label: "Remove", remove: true }, 1, 0);
    expect(gone).toMatchObject({ confirmLabel: "Delete 1 record", body: "This deletes 1 record for good. You cannot undo it." });
  });

  it("say how many selected rows the filter box hides", () => {
    expect(bulkCountLine(2, 0)).toBe("2 selected");
    expect(bulkCountLine(3, 1)).toBe("3 selected, 1 hidden by the filter box");
    expect(bulkCopy(DONE, 3, 2).note).toBe("The filter box hides 2 records of this selection. The action runs on them too.");
  });
});
