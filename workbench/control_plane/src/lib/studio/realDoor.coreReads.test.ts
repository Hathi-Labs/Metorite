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
  CORE_ARGS_SENTENCE, CORE_BIG_SENTENCE, CORE_DENIED_SENTENCE, CORE_PAGE_SENTENCE, CORE_PARTS, GONE_SENTENCE, NOT_DECLARED_SENTENCE, NOT_OPEN_SENTENCE, corePages, createRealDoor,
  isReadSource, refusalOf,
} from "./realDoor";
import { makeSampleDoor } from "./sampleDoor";
import { isMemberReason } from "./screenMemberWords";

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

  // BRAIN-9a: a code screen reads no export of another app yet. BRAIN-9b opens it.
  it("sends nothing for an export of another app, and refuses it with the sentence of today", async () => {
    const uses = [`app:${PKG}.items.list`, `app:${PKG}.items.get`];
    const { door, calls } = doorOver(() => list([]), uses.map((u, i) => ({ id: `e${i}`, uses: u })));
    for (const action of uses) {
      expect(isReadSource(action), action).toBe(false);
      expect(unknownActionMessage(action), action).toContain("Unknown action");
      await expect(door.read({ action }), action).rejects.toThrow(NOT_OPEN_SENTENCE);
    }
    expect(calls).toEqual([]);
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
    expect(rowsMeta(rows)).toEqual({ total: 70 });
  });

  it("puts a page that the byte cap cut together, with the paging of the screen", async () => {
    const { door, calls } = gateway(30);
    const one = await door.read({ action: "projects.list_tasks" });
    expect(ids(one)).toEqual(range(0, 50));
    expect(rowsMeta(one)).toEqual({ total: 70 });
    expect(calls.map((c) => [c.body.page, c.body.page_size])).toEqual([[undefined, undefined], [1, 25], [2, 25]]);
    // The second page of the screen holds the next rows: no row is lost and no row comes twice.
    expect(ids(await gateway(15).door.read({ action: "projects.list_tasks", args: { page: 2, page_size: 50, q: "x" } }))).toEqual(range(50, 70));
    expect(ids(await gateway(12).door.read({ action: "projects.list_tasks", args: { page: 2, page_size: 20 } }))).toEqual(range(20, 40));
  });

  it("never gives a page with rows missing: it fails with a sentence for the member", async () => {
    // 50 rows in parts of 3 need more than 5 reads.
    const many = gateway(3);
    await expect(many.door.read({ action: "crm.list_deals" })).rejects.toThrow(CORE_BIG_SENTENCE);
    expect(many.calls).toHaveLength(1);
    // One record alone is over the cap: its part has no row, `truncated`, and no `page_size_fits`.
    const one = doorOver((b) => (b.page_size === 1
      ? (b.page === 3 ? list([], { truncated: true }) : list([{ id: `d${b.page}` }]))
      : list([{ id: "d1" }, { id: "d2" }], { truncated: true, page_size_fits: 2 })));
    await expect(one.door.read({ action: "crm.list_deals", args: { page_size: 5 } })).rejects.toThrow(CORE_BIG_SENTENCE);
    expect(one.calls).toHaveLength(4);
    // The near pass answers page 1 only, so its parts lose rows.
    const near = doorOver(() => list([{ id: "a" }], { truncated: true, page_size_fits: 25 }));
    await expect(near.door.read({ action: "crm.list_deals", args: { q: "x", near: true } })).rejects.toThrow(CORE_BIG_SENTENCE);
    expect(near.calls).toHaveLength(1);
    // `near: false` runs no near pass, so its parts hold each row.
    const off = gateway(30);
    expect(ids(await off.door.read({ action: "crm.list_deals", args: { near: false } }))).toEqual(range(0, 50));
    // A near pass adds rows to a full page. The row cap takes only those.
    const full = doorOver(() => list(range(0, 50).map((id) => ({ id })), { truncated: true }));
    expect(ids(await full.door.read({ action: "crm.list_deals", args: { q: "x", near: "also" } }))).toEqual(range(0, 50));
    await expect(full.door.read({ action: "crm.list_deals" })).rejects.toThrow(CORE_BIG_SENTENCE);
    for (const said of [CORE_BIG_SENTENCE, CORE_PAGE_SENTENCE, CORE_DENIED_SENTENCE]) expect(isMemberReason(said), said).toBe(true);
  });

  it("refuses a page of more than 50 rows, because the door lowers it with no word to the screen", async () => {
    const { door, calls } = doorOver(() => list([]));
    for (const page_size of [51, "100"]) {
      await expect(door.read({ action: "crm.list_deals", args: { page_size } })).rejects.toThrow(CORE_PAGE_SENTENCE);
    }
    expect(calls).toEqual([]);
  });

  it("gives a record one time when it moves between two parts", async () => {
    const { door } = doorOver((b) => (b.page_size === 2
      ? list(b.page === 1 ? [{ id: "a" }, { id: "b" }] : [{ id: "b" }, { id: "c" }])
      : list([{ id: "a" }], { truncated: true, page_size_fits: 3 })));
    expect(ids(await door.read({ action: "crm.list_deals", args: { page_size: 4 } }))).toEqual(["a", "b", "c"]);
  });

  it("marks a cut record with a plain key, because the bridge to a screen drops a hidden one", async () => {
    const { door } = doorOver(() => ({ body: { result: { id: "a", notes: [1] }, truncated: true } }));
    expect(structuredClone(await door.read({ action: "crm.get_deal", args: { record_id: "a" } }))).toEqual([{ id: "a", notes: [1], truncated: true }]);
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
