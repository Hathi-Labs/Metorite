/**
 * BRAIN-8b fence: an app screen reads CRM records and project tasks through the real door.
 *
 * Mutation: drop `isCoreRead` from `isReadSource` -> "runs each of the ten reads" turns red.
 * Mutation: return `args` whole in `coreBody` -> "sends nothing for a key of a write" turns red.
 * Mutation: skip the plan of `corePages` -> "puts a page that the byte cap cut together" turns red.
 */
import { describe, expect, it, vi } from "vitest";

import { rowsMeta } from "./dataDoor";
import { CORE_READS, unknownActionMessage } from "./doorVet";
import { previewControls } from "./packagePreview";
import {
  CORE_ARGS_SENTENCE, CORE_DENIED_SENTENCE, CORE_PARTS, GONE_SENTENCE, NOT_DECLARED_SENTENCE, NOT_OPEN_SENTENCE, corePages, createRealDoor,
  isReadSource, refusalOf,
} from "./realDoor";
import { makeSampleDoor } from "./sampleDoor";

const PKG = "123e4567-e89b-12d3-a456-426614174000";
const ACTIONS = [...CORE_READS.map((uses, i) => ({ id: `core_${i}`, uses })), { id: "find", uses: "object:visit.list" }, { id: "add", uses: "object:visit.create" }];
type Body = Record<string, unknown>;

/** A door over `answer(body)`. It records each body and each URL. */
function doorOver(answer: (body: Body, url: string) => { status?: number; body: unknown }, actions = ACTIONS) {
  const calls: { url: string; body: Body }[] = [];
  const spy = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body ?? "{}")) as Body;
    calls.push({ url: String(url), body });
    const got = answer(body, String(url));
    return new Response(JSON.stringify(got.body), { status: got.status ?? 200 });
  });
  return { door: createRealDoor({ packageId: PKG, actions, fetchImpl: spy as unknown as typeof fetch }), calls };
}
const list = (rows: unknown[], more: Body = {}) => ({ body: { result: { rows, total: 70 }, truncated: false, ...more } });

/** The gateway: 70 rows, at most 50 in a page, and at most `cap` rows in one answer. */
function gateway(cap: number) {
  return doorOver((b) => {
    const size = Math.min(50, Number(b.page_size ?? 50));
    const from = (Number(b.page ?? 1) - 1) * size;
    const page = Array.from({ length: 70 }, (_, i) => ({ id: `d${i}` })).slice(from, from + size);
    return page.length > cap ? list(page.slice(0, cap), { truncated: true, page_size_fits: cap }) : list(page);
  });
}
const ids = (rows: readonly Body[]) => rows.map((r) => r.id);
const range = (from: number, to: number) => Array.from({ length: to - from }, (_, i) => `d${from + i}`);

describe("the core reads of the real door", () => {
  it("runs each of the ten reads, and the vet knows each one", async () => {
    expect(CORE_READS).toHaveLength(10);
    for (const action of CORE_READS) {
      const get = action.includes(".get_");
      const { door, calls } = doorOver(() => (get ? { body: { result: { id: "a", name: "One" }, truncated: false } } : list([{ id: "a", name: "One" }])));
      expect(await door.read({ action, args: get ? { record_id: "a" } : { q: "x" } }), action).toEqual([{ id: "a", name: "One" }]);
      expect(calls).toEqual([{ url: `/api/studio/apps/${PKG}/actions/core_${CORE_READS.indexOf(action)}`, body: get ? { record_id: "a" } : { q: "x" } }]);
      expect(door.vet?.(action)).toBeNull();
      expect(unknownActionMessage(action)).toBeNull();
    }
  });

  it("sends nothing for any other action of the CRM, of Projects or of another source", async () => {
    const others = ["crm.list_owners", "crm.update_deal", "projects.create_task", "knowledge.get_page", "crm.list_deals ", "integration:x.y", "mcp:a.b"];
    const { door, calls } = doorOver(() => list([]), others.map((uses, i) => ({ id: `o${i}`, uses })));
    for (const action of others) {
      expect(isReadSource(action), action).toBe(false);
      await expect(door.read({ action }), action).rejects.toThrow(NOT_OPEN_SENTENCE);
    }
    expect(calls).toEqual([]);
    await expect(doorOver(() => list([]), []).door.read({ action: "crm.list_deals" })).rejects.toThrow(NOT_DECLARED_SENTENCE);
  });

  it("sends nothing for a key of a write, so a re-pointed id cannot change a record", async () => {
    const { door, calls } = doorOver(() => list([]));
    for (const args of [{ id: "a" }, { data: {} }, { id: null }, { page: 1, data: undefined }]) {
      await expect(door.read({ action: "crm.list_deals", args })).rejects.toThrow(CORE_ARGS_SENTENCE);
    }
    expect(calls).toEqual([]);
  });

  it("never runs or asks for a core read as a write", async () => {
    const { door, calls } = doorOver(() => list([]));
    expect(await door.run("crm.list_deals", {})).toMatchObject({ ok: false });
    expect(await door.ask?.("crm.list_deals", {})).toMatchObject({ ok: false });
    expect(calls).toEqual([]);
  });

  it("gives the count of all rows, and drops a row with no id", async () => {
    const { door } = doorOver(() => list([{ id: "a" }, { name: "no id" }, null]));
    const rows = await door.read({ action: "crm.list_deals" });
    expect(rows).toEqual([{ id: "a" }]);
    expect(rowsMeta(rows)).toMatchObject({ total: 70, truncated: false });
  });

  it("puts a page that the byte cap cut together, with the paging of the screen", async () => {
    const { door, calls } = gateway(30);
    const one = await door.read({ action: "projects.list_tasks" });
    expect(ids(one)).toEqual(range(0, 50));
    expect(rowsMeta(one)).toMatchObject({ total: 70, truncated: false });
    expect(calls.map((c) => [c.body.page, c.body.page_size])).toEqual([[undefined, undefined], [1, 25], [2, 25]]);
    // The second page of the screen holds the next rows: no row is lost and no row comes twice.
    expect(ids(await gateway(15).door.read({ action: "projects.list_tasks", args: { page: 2, page_size: 50, q: "x" } }))).toEqual(range(50, 70));
    expect(ids(await gateway(12).door.read({ action: "projects.list_tasks", args: { page: 2, page_size: 20 } }))).toEqual(range(20, 40));
  });

  it("says that rows are missing when too many reads are necessary", async () => {
    const { door, calls } = gateway(3);
    const rows = await door.read({ action: "crm.list_deals" });
    expect(ids(rows)).toEqual(range(0, 3));
    expect(rowsMeta(rows)).toMatchObject({ truncated: true });
    expect(calls).toHaveLength(1);
  });

  it("plans the parts of a page", () => {
    expect(corePages(1, 50, 25)).toEqual({ size: 25, pages: [1, 2] });
    expect(corePages(3, 50, 24)).toEqual({ size: 10, pages: [11, 12, 13, 14, 15] });
    expect(corePages(1, 50, 9)).toBeNull();
    expect(corePages(1, 7, 6)).toBeNull();
    for (const bad of [0, -1, Number.NaN, 50, 60]) expect(corePages(1, 50, bad)).toBeNull();
    expect(CORE_PARTS).toBe(5);
  });

  it("gives one plain sentence for a member with no access, and the other cells read on", async () => {
    const { door } = doorOver((_b, url) => (url.endsWith("/find") ? { body: { records: [{ id: "v", data: {} }], total: 1 } }
      : { status: 403, body: { detail: "Feature crm is not open to raw@secret.test" } }));
    await expect(door.read({ action: "crm.list_deals" })).rejects.toThrow(CORE_DENIED_SENTENCE);
    expect(refusalOf(CORE_DENIED_SENTENCE)).toBe("forbidden");
    expect(ids(await door.read({ action: "object:visit.list" }))).toEqual(["v"]);
  });

  it("keeps the sentence of the door for its own refusals", async () => {
    const off = doorOver(() => ({ status: 403, body: { detail: { code: "not_in_catalog" } } }));
    await expect(off.door.read({ action: "crm.list_deals" })).rejects.toThrow(NOT_OPEN_SENTENCE);
    const gone = doorOver(() => ({ status: 404, body: { detail: "Not found" } }));
    await expect(gone.door.read({ action: "crm.get_deal", args: { record_id: "a" } })).rejects.toThrow(GONE_SENTENCE);
    for (const body of [{}, { result: null }, { result: { rows: 3 } }]) {
      const odd = doorOver(() => ({ body }));
      await expect(odd.door.read({ action: "crm.list_deals" })).rejects.toThrow();
      await expect(odd.door.read({ action: "crm.get_deal" })).rejects.toThrow();
    }
  });

  it("gives a viewer the declared core reads, and no write", () => {
    const viewer = previewControls("viewer", ACTIONS).actions.map((a) => a.uses);
    expect(viewer).toEqual([...CORE_READS, "object:visit.list"]);
  });

  it("shows no sample visit as a CRM record or a task in a preview", async () => {
    const door = makeSampleDoor(undefined, undefined, 0);
    for (const action of CORE_READS) expect(await door.read({ action }), action).toEqual([]);
    expect((await door.read({ action: "object:visit.list" })).length).toBeGreaterThan(0);
  });
});
