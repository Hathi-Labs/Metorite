/**
 * CONN-1 fence (task 7421): a published app reads from a connected server through the real door.
 *
 * Mutation: drop `isConnectionRead` from `isReadSource` -> "reads one row" turns red.
 * Mutation: drop `CONNECTION_QUERY` of `connectionRead` -> "always sends the mark" turns red.
 * Mutation: return [] for a refusal -> "never gives an empty list for a refusal" turns red.
 * Mutation: drop the test of `connectionReads` in `read` -> "sends nothing while the org reads no connection" turns red.
 * Mutation: drop the test of the server -> "refuses the answer of another server" turns red.
 */
import { describe, expect, it, vi } from "vitest";

import { isConnectionRead } from "./doorVet";
import { previewControls } from "./packagePreview";
import {
  CONNECTION_QUERY, DoorReadError, getLivePackage, getPackage, createDoorKeeper, NOT_DECLARED_SENTENCE, NOT_OPEN_SENTENCE, SIGN_IN_SENTENCE,
  createRealDoor, isReadSource, readActions,
} from "./realDoor";
import { ACTION_FAILED } from "./TypedActionButton";
import { isMemberReason } from "./screenMemberWords";

const PKG = "123e4567-e89b-12d3-a456-426614174000";
const MOLDS = "mcp:erp.list_molds";
const ACTIONS = [
  { id: "read_molds", uses: MOLDS },
  { id: "read_set", uses: "mcp:erp.list_sets", set: { open: true } },
  { id: "find", uses: "object:visit.list" }, { id: "add", uses: "object:visit.create" },
];
const RESULT = { content: [{ type: "text", text: "2 molds" }], structured: { rows: [{ id: "M-1" }, { id: "M-2" }] } };
const GOOD = { result: RESULT, truncated: false, live_from: { server: "erp", fetched_at: "2026-12-31T10:00:00+00:00" } };

type Answer = { status?: number; body?: unknown; wait?: string };
function doorOver(answer: Answer, actions = ACTIONS, connectionReads: boolean | undefined = true) {
  const calls: { url: string; body: string }[] = [];
  const spy = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(url), body: String(init?.body) });
    return new Response(JSON.stringify(answer.body ?? {}), {
      status: answer.status ?? 200, headers: answer.wait ? { "Retry-After": answer.wait } : {},
    });
  });
  return { door: createRealDoor({ packageId: PKG, actions, connectionReads, fetchImpl: spy as unknown as typeof fetch }), calls };
}
const failOf = async (p: Promise<unknown>): Promise<DoorReadError> => {
  const got = await p.then(() => null, (e: unknown) => e);
  expect(got).toBeInstanceOf(DoorReadError);
  return got as DoorReadError;
};

describe("the reads of a connected server", () => {
  it("reads one row, the shape of the live preview", async () => {
    const { door, calls } = doorOver({ body: { ...GOOD, truncated: true } });
    expect(await door.read({ action: MOLDS, args: { plant: "Pune", limit: 5 } })).toEqual([{ result: RESULT, truncated: true }]);
    expect(calls).toEqual([{
      url: `/api/studio/apps/${PKG}/actions/read_molds?${CONNECTION_QUERY}`, body: JSON.stringify({ plant: "Pune", limit: 5 }),
    }]);
  });

  it("always sends the mark, so a re-pointed id runs no write", async () => {
    const { door, calls } = doorOver({ body: GOOD });
    await door.read({ action: MOLDS });
    await door.read({ action: MOLDS, args: { id: "r1", data: { title: "x" } } });
    expect(CONNECTION_QUERY).toBe("connection=1");
    expect(calls.map((c) => new URL(c.url, "http://x").search)).toEqual(["?connection=1", "?connection=1"]);
    expect(calls[0].body).toBe("{}");
  });

  it("sends nothing for an action that the app does not declare, or for one with a set", async () => {
    const { door, calls } = doorOver({ body: GOOD });
    for (const action of ["mcp:erp.list_parts", "mcp:crm.list_molds", "mcp:erp.list_sets"]) {
      expect((await failOf(door.read({ action }))).message, action).toBe(NOT_DECLARED_SENTENCE);
    }
    for (const action of ["read_molds", "mcp:erp", "mcp:ERP.list_molds", "mcp:erp.list molds", "mcp:erp.list_molds ", "integration:zoho"]) {
      expect((await failOf(door.read({ action }))).message, action).toBe(NOT_OPEN_SENTENCE);
    }
    expect(calls).toEqual([]);
  });

  it("never gives an empty list for a refusal, and shows the sentence of the gateway", async () => {
    const said = "The connection erp is busy, so try again in 7 seconds.";
    for (const [status, code] of [
      [409, "needs_connection"], [403, "connection_not_open"], [429, "mcp_rate_limited"], [502, "mcp_unreachable"],
      [502, "mcp_tool_error"], [503, "mcp_cache_unavailable"], [503, "mcp_server_not_found"],
    ] as const) {
      const { door, calls } = doorOver({ status, body: { detail: { code, message: said } }, wait: "7" });
      const err = await failOf(door.read({ action: MOLDS }));
      expect([err.message, err.status], code).toEqual([said, status]);
      // The bridge of a code screen asks the code of a 503 (`doorRefusal`).
      expect(err.code, code).toBe(code.startsWith("mcp_") ? code : undefined);
      expect(calls, code).toHaveLength(1);
      expect(isMemberReason(err.message), code).toBe(true);
    }
  });

  it("sends nothing while the org reads no connection, as before CONN-1", async () => {
    const { door, calls } = doorOver({ body: GOOD }, ACTIONS, false);
    const absent = createRealDoor({ packageId: PKG, actions: ACTIONS, fetchImpl: (async () => { throw new Error("sent"); }) as typeof fetch });
    for (const d of [door, absent]) {
      const err = await failOf(d.read({ action: MOLDS }));
      expect([err.message, err.status]).toEqual([NOT_OPEN_SENTENCE, 0]);
    }
    expect(calls).toEqual([]);
    // The other reads do not ask the switch.
    const own = doorOver({ body: { records: [] } }, ACTIONS, false);
    expect(await own.door.read({ action: "object:visit.list" })).toEqual([]);
    expect(own.calls).toHaveLength(1);
  });

  it("reads the switch from the answer of the package, for the owner and for a viewer", async () => {
    const said = async (body: object, live: boolean) => {
      vi.stubGlobal("fetch", async () => Response.json(body));
      try { return (await (live ? getLivePackage(PKG) : getPackage(PKG))).connectionReads; } finally { vi.unstubAllGlobals(); }
    };
    const pkg = { id: PKG, name: "Molds", manifest: { actions: ACTIONS } };
    for (const [one, live] of [
      [{ ...pkg, access: "owner", status: "live", live_version: 1 }, false], [{ ...pkg, access: "owner", live: true, version: 1 }, true],
      [{ ...pkg, access: "viewer", version: 1 }, true],
    ] as const) {
      expect(await said({ package: one, objects: [], connection_reads: true }, live)).toBe(true);
      expect(await said({ package: one, objects: [] }, live)).toBeUndefined();
      expect(await said({ package: one, objects: [], connection_reads: "yes" }, live)).toBeUndefined();
    }
  });

  it("the keeper gives the switch to the door, and a new door when it changes", () => {
    const made: unknown[] = [];
    const keep = createDoorKeeper((o) => { made.push(o.connectionReads); return { scope: "x", read: async () => [], run: async () => ({ ok: true }) }; });
    keep(PKG, ACTIONS); keep(PKG, ACTIONS); keep(PKG, ACTIONS, false, true); keep(PKG, ACTIONS, false, true); keep(PKG, ACTIONS, false, undefined);
    expect(made).toEqual([false, true, false]);
  });

  it("keeps the sentence of before for an answer that the gateway closed, and for a lost session", async () => {
    const off = doorOver({ status: 403, body: { detail: { code: "source_not_open", message: "raw words" } } });
    expect((await failOf(off.door.read({ action: MOLDS }))).message).toBe(NOT_OPEN_SENTENCE);
    const out = doorOver({ status: 401, body: { detail: "raw words" } });
    expect((await failOf(out.door.read({ action: MOLDS }))).message).toBe(SIGN_IN_SENTENCE);
  });

  it("refuses the answer of another server, and an answer with no result", async () => {
    for (const body of [
      { ...GOOD, live_from: { server: "crm" } }, { ...GOOD, live_from: undefined }, { ...GOOD, result: null }, { simulated: {} }, [],
    ]) {
      const { door } = doorOver({ body });
      expect((await failOf(door.read({ action: MOLDS }))).message, JSON.stringify(body)).toBe(ACTION_FAILED);
    }
  });

  it("is a read and never a write", async () => {
    const { door, calls } = doorOver({ body: GOOD });
    expect(isReadSource(MOLDS) && isConnectionRead(MOLDS)).toBe(true);
    expect((await door.run(MOLDS, {})).ok).toBe(false);
    expect(await door.ask!(MOLDS, {})).toMatchObject({ ok: false });
    expect(calls).toEqual([]);
    // A viewer keeps the read, and loses each write of an object.
    expect(readActions(ACTIONS).map((a) => a.id)).toEqual(["read_molds", "read_set", "find"]);
    expect(previewControls("viewer", ACTIONS).actions.map((a) => a.id)).toEqual(["read_molds", "read_set", "find"]);
  });
});
