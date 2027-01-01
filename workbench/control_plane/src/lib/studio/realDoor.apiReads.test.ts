/**
 * CONN-3 fence (task 7440): a published app reads from an "Add API" connection through the real door.
 * The twin of `realDoor.connectionReads.test.ts`.
 *
 * Mutation: drop `isApiRead` from `isCompanyRead` -> "reads one row" turns red.
 * Mutation: drop `CONNECTION_QUERY` of `connectionRead` -> "reads one row" turns red.
 * Mutation: give `isConnectionRead` the pattern of an API -> "the live preview sends no read of an API" turns red.
 * Mutation: drop `api` from the codes of `connectionRefusal` -> "shows the sentence of the gateway" turns red.
 * Mutation (CONN-3b): take an object or a list only as the answer of an API -> "gives a text, a number or null" turns red.
 * Mutation (CONN-3b): take any `result` of an `mcp:` read -> "a read of a server still gives an object" turns red.
 */
import { describe, expect, it, vi } from "vitest";

import { connectionServer, isApiRead, isCompanyRead, isConnectionRead } from "./doorVet";
import { createLivePreviewDoor, createRealDoor, DoorReadError, NOT_DECLARED_SENTENCE, NOT_OPEN_SENTENCE, manifestDetail, readActions, viewerActions } from "./realDoor";
import { ACTION_FAILED } from "./TypedActionButton";

const PKG = "123e4567-e89b-12d3-a456-426614174000";
const INVOICES = "integration:zoho_books.list_invoices";
const ACTIONS = [
  { id: "read_invoices", uses: INVOICES, apiRead: true as const }, { id: "find", uses: "object:visit.list" }, { id: "add", uses: "object:visit.create" },
];
const TABLE = { invoices: { columns: ["invoice_id"], rows: [["1000"]] } };
const GOOD = { result: TABLE, truncated: false, live_from: { server: "api:zoho_books", fetched_at: "2027-01-01T10:00:00+00:00" } };

function doorOver(body: unknown, status = 200, connectionReads: boolean | null = true) {
  const calls: { url: string; body: string }[] = [];
  const spy = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(url), body: String(init?.body) });
    return new Response(JSON.stringify(body), { status });
  }) as unknown as typeof fetch;
  return { door: createRealDoor({ packageId: PKG, actions: ACTIONS, connectionReads: connectionReads ?? undefined, fetchImpl: spy }), calls, spy };
}
const failOf = async (p: Promise<unknown>): Promise<DoorReadError> => {
  const got = await p.then(() => null, (e: unknown) => e);
  expect(got).toBeInstanceOf(DoorReadError);
  return got as DoorReadError;
};

describe("the reads of an API connection", () => {
  it("names a read of two parts only, and never as a read of a server", () => {
    expect([INVOICES, "integration:zoho", "integration:a.b.c", "integration:A.b", `${INVOICES} `, "mcp:erp.x", 7].map(isApiRead))
      .toEqual([true, false, false, false, false, false, false]);
    expect(isConnectionRead(INVOICES)).toBe(false);
    expect(isCompanyRead(INVOICES) && isCompanyRead("mcp:erp.x")).toBe(true);
    expect([connectionServer(INVOICES), connectionServer("mcp:erp.x"), connectionServer("object:a.list")]).toEqual(["api:zoho_books", "erp", ""]);
  });

  it("reads one row with the mark, and takes a list too", async () => {
    const { door, calls } = doorOver(GOOD);
    expect(await door.read({ action: INVOICES, args: { page: "2" } })).toEqual([{ result: TABLE, truncated: false }]);
    expect(calls).toEqual([{ url: `/api/studio/apps/${PKG}/actions/read_invoices?connection=1`, body: '{"page":"2"}' }]);
    const list = doorOver({ ...GOOD, result: [{ id: 1 }] });
    expect(await list.door.read({ action: INVOICES })).toEqual([{ result: [{ id: 1 }], truncated: false }]);
  });

  it("sends nothing while the org reads no connection, or for an action that the app does not declare", async () => {
    for (const on of [false, null]) {
      const { door, calls } = doorOver(GOOD, 200, on);
      expect((await failOf(door.read({ action: INVOICES }))).message).toBe(NOT_OPEN_SENTENCE);
      expect(calls).toEqual([]);
    }
    const { door, calls } = doorOver(GOOD);
    expect((await failOf(door.read({ action: "integration:zoho_books.list_bills" }))).message).toBe(NOT_DECLARED_SENTENCE);
    expect((await failOf(door.read({ action: "integration:zoho_books" }))).message).toBe(NOT_OPEN_SENTENCE);
    expect(calls).toEqual([]);
  });

  it("never gives an empty list for a refusal, and shows the sentence of the gateway", async () => {
    const said = "The connection Zoho Books is busy, so try again in 7 seconds.";
    for (const [status, code] of [
      [409, "needs_connection"], [403, "connection_not_open"], [409, "api_needs_reconnect"], [429, "api_rate_limited"],
      [429, "api_daily_limit"], [502, "api_failed"], [503, "api_unavailable"],
    ] as const) {
      const err = await failOf(doorOver({ detail: { code, message: said } }, status).door.read({ action: INVOICES }));
      expect([err.message, err.status], code).toEqual([said, status]);
    }
    const off = doorOver({ detail: { code: "source_not_open", message: "raw words" } }, 403);
    expect((await failOf(off.door.read({ action: INVOICES }))).message).toBe(NOT_OPEN_SENTENCE);
  });

  it("gives a text, a number or null as the result, and not as a failure (CONN-3b)", async () => {
    for (const result of ["OK", "", 42, 0, false, null, []]) {
      expect(await doorOver({ ...GOOD, result }).door.read({ action: INVOICES }), JSON.stringify(result))
        .toEqual([{ result, truncated: false }]);
    }
  });

  it("a read of a server still gives an object (CONN-3b)", async () => {
    const spy = vi.fn(async () => new Response(JSON.stringify({ result: null, live_from: { server: "erp" } }))) as unknown as typeof fetch;
    const door = createRealDoor({ packageId: PKG, actions: [{ id: "peek", uses: "mcp:erp.x" }], connectionReads: true, fetchImpl: spy });
    expect((await failOf(door.read({ action: "mcp:erp.x" }))).message).toBe(ACTION_FAILED);
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it("refuses the answer of another connection, and an answer with no result", async () => {
    const { result: _gone, ...none } = GOOD;
    for (const body of [
      { ...GOOD, live_from: { server: "api:salesforce" } }, { ...GOOD, live_from: { server: "zoho_books" } },
      none, { ...GOOD, result: null, live_from: undefined }, [],
    ]) {
      expect((await failOf(doorOver(body).door.read({ action: INVOICES }))).message, JSON.stringify(body)).toBe(ACTION_FAILED);
    }
  });

  it("is a read and never a write", async () => {
    const { door, calls } = doorOver(GOOD);
    expect((await door.run(INVOICES, {})).ok).toBe(false);
    expect(await door.ask!(INVOICES, {})).toMatchObject({ ok: false });
    expect(calls).toEqual([]);
    expect(readActions(ACTIONS).map((a) => a.id)).toEqual(["read_invoices", "find"]);
  });

  it("takes a tool of a workflow for no read, so the door of a viewer does not hold it", async () => {
    const tool = { id: "send", uses: "integration:mail.send" };
    expect(readActions([tool])).toEqual([]);
    expect(viewerActions([tool])).toEqual([]);
    for (const connectionReads of [true, undefined]) {
      const spy = vi.fn(async () => new Response("{}")) as unknown as typeof fetch;
      const door = createRealDoor({ packageId: PKG, actions: [tool], connectionReads, fetchImpl: spy });
      expect((await failOf(door.read({ action: tool.uses }))).message).toBe(NOT_OPEN_SENTENCE);
      expect(spy).not.toHaveBeenCalled();
    }
  });

  it("marks the read of an API only when the manifest names its connection", () => {
    const of = (connections: unknown) => manifestDetail(PKG, "x", "viewer", {
      connections, actions: [{ id: "a", uses: INVOICES }, { id: "send", uses: "integration:mail.send" }] }, []).actions;
    for (const named of [["api:zoho_books"], [{ name: "api:zoho_books", as: "org" }]]) {
      expect(of(named)).toEqual([{ id: "a", uses: INVOICES, apiRead: true }, { id: "send", uses: "integration:mail.send" }]);
    }
    for (const other of [undefined, [], ["zoho_books"], ["api:other"], "api:zoho_books"]) {
      expect(of(other).some((a) => a.apiRead), JSON.stringify(other)).toBe(false);
    }
  });

  it("the live preview sends no read of an API, so a draft reads its samples", async () => {
    const { spy, calls } = doorOver(GOOD);
    const base = { scope: "s", sample: true, read: vi.fn(async () => [{ id: "s1" }]), run: vi.fn(async () => ({ ok: false, message: "x" })) };
    const door = createLivePreviewDoor({ packageId: PKG, actions: ACTIONS, base, onLive: vi.fn(), onNotLive: vi.fn(), fetchImpl: spy });
    expect(await door.read({ action: INVOICES })).toEqual([{ id: "s1" }]);
    expect(calls).toEqual([]);
  });
});
