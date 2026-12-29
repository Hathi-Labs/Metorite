/**
 * BRAIN-9b fence: an app screen reads an export of another app through the real door.
 *
 * Mutation: drop `isExportRead` from `isReadSource` -> "runs a list and a get" turns red.
 * Mutation: drop `read: true` of `exportBody` -> "sends exactly the id and the marker" turns red.
 * Mutation: return `args` whole in `exportBody` -> "sends nothing for any other key" turns red.
 * Mutation: drop the 404 line of `exportRead` -> "gives one sentence for a miss" turns red.
 * Mutation: drop `isExportRead` of `makeSampleDoor` -> "shows no sample row" turns red.
 */
import { describe, expect, it, vi } from "vitest";

import { recordMeta, rowsMeta } from "./dataDoor";
import { isExportRead, unknownActionMessage } from "./doorVet";
import { previewControls } from "./packagePreview";
import {
  CORE_ARGS_SENTENCE, EXPORT_GONE_SENTENCE, EXPORT_LIST_KEYS, EXPORT_PAGE_SENTENCE, NOT_DECLARED_SENTENCE, NOT_OPEN_SENTENCE,
  createLivePreviewDoor, createRealDoor, exportBody, isReadSource,
} from "./realDoor";
import { makeSampleDoor } from "./sampleDoor";
import { makeDraftDoor, makeRefusingDoor, makeTestDoor } from "./sampleRows";
import { isMemberReason } from "./screenMemberWords";

const PKG = "123e4567-e89b-12d3-a456-426614174000";
const STOCK = "11111111-2222-4333-8444-555555555555";
const LIST = `app:${STOCK}.item.list`;
const GET = `app:${STOCK}.item.get`;
const ACTIONS = [
  { id: "stock", uses: LIST }, { id: "one", uses: GET },
  { id: "find", uses: "object:visit.list" }, { id: "add", uses: "object:visit.create" },
];
/** Each verb of an object that an export does not have, and each id that is not in the grammar. */
const REFUSED = [
  ...["aggregate", "tree", "history", "runs", "render", "create", "update", "delete", ""].map((v) => `app:${STOCK}.item.${v}`),
  "app:stock.item.list", `app:${STOCK}.Item.list`, `app:${STOCK}.item.list `, `app:${STOCK}.item.list\n`, `app:${STOCK}.item.get.list`, `app:${STOCK}.list`,
];
type Body = Record<string, unknown>;
type Answer = { status?: number; body?: unknown; wait?: string };

/** A door over `answer(body, url)`. It records each URL and the exact text of each body. */
function doorOver(answer: (body: Body, url: string) => Answer, actions = ACTIONS) {
  const calls: { url: string; body: string }[] = [];
  const spy = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(url), body: String(init?.body) });
    const got = answer(JSON.parse(String(init?.body)) as Body, String(url));
    return new Response(JSON.stringify(got.body ?? {}), { status: got.status ?? 200, headers: got.wait ? { "Retry-After": got.wait } : {} });
  });
  return { door: createRealDoor({ packageId: PKG, actions, fetchImpl: spy as unknown as typeof fetch }), calls };
}
const url = (id: string) => `/api/studio/apps/${PKG}/actions/${id}`;
const page = (records: unknown[], more: Body = {}): Answer => ({ body: { records, total: 70, total_at_least: null, offset: 0, limit: 25, line: null, ...more } });

describe("the reads of an export of another app", () => {
  it("runs a list and a get, with flat rows and the counts", async () => {
    const { door, calls } = doorOver((_b, at) => (at.endsWith("/one")
      ? { body: { record: { id: "r1", data: { title: "Saw", id: "spoof" } } } }
      : page([{ id: "r1", data: { title: "Saw", qty: 3 } }, { data: { title: "no id" } }])));
    const args = { filter: [{ field: "qty", op: "gt", value: 1 }], sort: { field: "title", dir: "asc" }, limit: 100, offset: 200 };
    const rows = await door.read({ action: LIST, args });
    expect(rows).toEqual([{ id: "r1", title: "Saw", qty: 3 }]);
    expect(rowsMeta(rows)).toEqual({ total: 70 });
    // The answer names no writer, so the row holds none.
    expect(recordMeta(rows[0])).toEqual({ updated_by: null, updated_at: null });
    expect(await door.read({ action: GET, args: { id: "r1" } })).toEqual([{ id: "r1", title: "Saw" }]);
    expect(await door.read({ action: LIST })).toHaveLength(1);
    expect(calls.map((c) => [c.url, JSON.parse(c.body)])).toEqual([
      [url("stock"), args], [url("one"), { id: "r1", read: true }], [url("stock"), {}],
    ]);
    for (const action of [LIST, GET]) {
      expect(door.vet?.(action)).toBeNull();
      expect(unknownActionMessage(action, { objects: ["visit"], actions: [] })).toBeNull();
    }
  });

  it("gives the least count when the door stops the count", async () => {
    const { door } = doorOver(() => page([{ id: "r1", data: {} }], { total: null, total_at_least: 1000 }));
    expect(rowsMeta(await door.read({ action: LIST }))).toEqual({ atLeast: 1000 });
  });

  it("sends nothing for any other id of another app, and for an export that the app does not declare", async () => {
    const { door, calls } = doorOver(() => page([]), REFUSED.map((uses, i) => ({ id: `o${i}`, uses })));
    for (const action of REFUSED) {
      expect(isExportRead(action), action).toBe(false);
      expect(isReadSource(action), action).toBe(false);
      expect(unknownActionMessage(action), action).toContain("Unknown action");
      await expect(door.read({ action }), action).rejects.toThrow(NOT_OPEN_SENTENCE);
    }
    await expect(door.read({ action: LIST })).rejects.toThrow(NOT_DECLARED_SENTENCE);
    expect(calls).toEqual([]);
  });

  // ⚠️ `{id}` alone is the body of a delete. An old tab can hold an action id that a later publish gave to a delete.
  it("sends exactly the id and the marker for a get", async () => {
    const { door, calls } = doorOver(() => ({ body: { record: { id: "r1", data: {} } } }));
    await door.read({ action: GET, args: { id: "r1" } });
    expect(calls).toEqual([{ url: url("one"), body: '{"id":"r1","read":true}' }]);
    expect(exportBody(GET, { id: "r1" })).toEqual({ id: "r1", read: true });
  });

  it("sends nothing for any other key", async () => {
    const { door, calls } = doorOver(() => page([]));
    const lists: Body[] = [{ id: "r1" }, { data: {} }, { id: undefined }, { limit: 5, data: null }, { q: "saw" }, { read: true }];
    const gets: Body[] = [{ id: "r1", data: {} }, { id: "r1", data: undefined }, { id: "r1", read: true }, { id: "r1", read: false }, { record_id: "r1" }, { id: 7 }, { id: null }, {}];
    for (const args of lists) await expect(door.read({ action: LIST, args }), JSON.stringify(args)).rejects.toThrow(CORE_ARGS_SENTENCE);
    for (const args of gets) await expect(door.read({ action: GET, args }), JSON.stringify(args)).rejects.toThrow(CORE_ARGS_SENTENCE);
    await expect(door.read({ action: GET })).rejects.toThrow(CORE_ARGS_SENTENCE);
    // The door lowers a larger page with no word, so a screen that adds its own size to `offset` would skip rows.
    await expect(door.read({ action: LIST, args: { limit: 101 } })).rejects.toThrow(EXPORT_PAGE_SENTENCE);
    expect(calls).toEqual([]);
    expect(EXPORT_LIST_KEYS).toHaveLength(4);
  });

  it("never runs or asks for an export as a write", async () => {
    const { door, calls } = doorOver(() => page([]));
    for (const action of [LIST, GET, `app:${STOCK}.item.delete`]) {
      expect(await door.run(action, { id: "r1" })).toMatchObject({ ok: false });
      expect(await door.ask?.(action, { id: "r1" })).toMatchObject({ ok: false });
    }
    expect(calls).toEqual([]);
  });

  it("gives one sentence for a miss, and the other cells read on", async () => {
    const { door } = doorOver((_b, at) => (at.endsWith("/find") ? page([{ id: "v", data: {} }])
      : { status: 404, body: { detail: { code: "not_found", message: "raw words" } } }));
    expect(EXPORT_GONE_SENTENCE).toBe("You cannot open these records. They are gone, or you do not have access to them.");
    await expect(door.read({ action: LIST })).rejects.toMatchObject({ message: EXPORT_GONE_SENTENCE, status: 404 });
    await expect(door.read({ action: GET, args: { id: "r1" } })).rejects.toMatchObject({ message: EXPORT_GONE_SENTENCE, status: 404 });
    expect((await door.read({ action: "object:visit.list" })).map((r) => r.id)).toEqual(["v"]);
    for (const said of [EXPORT_GONE_SENTENCE, EXPORT_PAGE_SENTENCE, CORE_ARGS_SENTENCE]) expect(isMemberReason(said), said).toBe(true);
  });

  it("gives the busy sentence with the wait, and sends one call only", async () => {
    const busy = "This app is busy now. Try again in 2 seconds.";
    for (const source of [{ action: LIST }, { action: GET, args: { id: "r1" } }]) {
      const { door, calls } = doorOver(() => ({ status: 503, wait: "2", body: { detail: { code: "store_busy" } } }));
      await expect(door.read(source)).rejects.toMatchObject({ message: busy, status: 503 });
      expect(calls).toHaveLength(1);
    }
    expect(isMemberReason(busy)).toBe(true);
  });

  it("fails on an answer that is no list and no record", async () => {
    for (const body of [{}, { records: 3 }, { record: null }, { result: { rows: [] } }]) {
      const { door } = doorOver(() => ({ body }));
      await expect(door.read({ action: LIST })).rejects.toMatchObject({ status: 502 });
      await expect(door.read({ action: GET, args: { id: "r1" } })).rejects.toMatchObject({ status: 502 });
    }
  });

  it("gives a viewer the declared exports, and no write", () => {
    expect(previewControls("viewer", ACTIONS).actions.map((a) => a.uses)).toEqual([LIST, GET, "object:visit.list"]);
  });

  it("shows no sample row for an export, and a preview sends no call", async () => {
    // The object `item` of the draft has the name of the object of the other app.
    const objects = { item: [{ key: "title", type: "text", label: "Title" }], visit: [{ key: "title", type: "text", label: "Title" }] } as const;
    const fetchImpl = vi.fn();
    const base = makeRefusingDoor("t", objects);
    const live = createLivePreviewDoor({ packageId: PKG, actions: ACTIONS, base, onLive: vi.fn(), fetchImpl: fetchImpl as unknown as typeof fetch });
    const doors = [makeSampleDoor(undefined, undefined, 0), makeDraftDoor("t", objects), makeTestDoor("t", objects), base, live];
    for (const door of doors) {
      expect(await door.read({ action: LIST }), door.scope).toEqual([]);
      for (const id of ["s1", "v1"]) expect(await door.read({ action: GET, args: { id } }), door.scope).toEqual([]);
      expect((await door.read({ action: "object:visit.list" })).length, door.scope).toBeGreaterThan(0);
    }
    expect(fetchImpl).not.toHaveBeenCalled();
  });
});
