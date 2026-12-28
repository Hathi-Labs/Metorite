/** STU-MCP S2b (task 6521): the publish that moves the data, from the Publish box. */
import { describe, expect, it } from "vitest";

import { parseBackup, type DataBackup } from "./dataBackups";
import { MOVE_AGENT_STALE, moveLines, offerMove, pickBackup, publishWithData, type MoveOffer } from "./publishMove";
import { moveOf } from "./publish";

const row = (id: string, more: object = {}): DataBackup => parseBackup({ backup_id: id, app_version: 2, state: "ready", ...more }) as DataBackup;
const OFFER: MoveOffer = { tables: ["app_old"], fields: [{ table: "app_t", field: "city" }], backup: null };
const wait = async () => {};
type Reply = [number, unknown];

function server(versions: Reply[], backups: Reply = [202, { backup_id: "new", app_version: 2, state: "ready" }]) {
  const calls: { url: string; body: Record<string, unknown> | null }[] = [];
  const impl = (async (url: string, init?: RequestInit) => {
    calls.push({ url, body: init?.body ? JSON.parse(String(init.body)) : null });
    const [status, body] = url.endsWith("/versions") ? versions.shift()! : backups;
    return new Response(JSON.stringify(body), { status });
  }) as unknown as typeof fetch;
  const used = () => calls.filter((c) => c.url.endsWith("/versions")).map((c) => c.body?.backup_id);
  return { impl, calls, used };
}
const send = (s: ReturnType<typeof server>, offer: MoveOffer = OFFER) =>
  publishWithData("p", { notes: " n ", basedOn: "h", filesBasedOn: "f", offer }, { fetchImpl: s.impl, wait });
const no = (code: string, more: object = {}): Reply => [409, { detail: { code, message: "Server words.", ...more } }];

describe("the backup of the press", () => {
  it("takes the one with the records of the agent, and never a used or an old one", () => {
    expect(pickBackup([row("a"), row("b", { staged: 4 })], 2)).toEqual({ id: "b", staged: 4 });
    expect(pickBackup([row("a", { used: true, staged: 4 }), row("c", { app_version: 1 }), row("d", { state: "failed" })], 2)).toBeNull();
    expect(pickBackup([row("a")], null)).toBeNull();
  });
  it("offers nothing while the organization cannot move data", async () => {
    const list = (body: unknown, status = 200) => (async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;
    expect(await offerMove("p", OFFER, list({ backups: [] }))).toBeNull();
    expect(await offerMove("p", OFFER, list(null, 404))).toBeNull();
    expect(await offerMove("p", OFFER, list({ backups: [], can_restore: true, live_version: 2 }))).toEqual(OFFER);
  });
});

describe("the press", () => {
  it("makes a backup first, and sends both hashes and the tables that go", async () => {
    const s = server([[200, { state: "running" }], [201, { version: { version: 3 } }]]);
    expect(await send(s)).toMatchObject({ kind: "published" });
    expect(s.calls[0].url).toBe("/api/studio/packages/p/backups");
    expect(s.calls[1].body).toEqual({ notes: "n", based_on: "h", files_based_on: "f", backup_id: "new", remove_objects: ["app_old"] });
    expect(s.used()).toEqual(["new", "new"]);
  });
  it("publishes nothing when the backup fails", async () => {
    const s = server([], [202, { backup_id: "new", state: "failed" }]);
    expect(await send(s)).toEqual({ kind: "failed", message: expect.stringContaining("nothing was published") });
    expect(s.used()).toEqual([]);
  });
  it("makes one new backup when the records changed, and stops after that", async () => {
    const plain = { ...OFFER, backup: { id: "old", staged: 0 } };
    const s = server([no("data_changed"), [201, { version: { version: 3 } }]]);
    expect(await send(s, plain)).toMatchObject({ kind: "published" });
    expect(s.used()).toEqual(["old", "new"]);
    const twice = server([no("data_changed"), no("data_changed")]);
    expect(await send(twice, plain)).toEqual({ kind: "failed", message: "Server words." });
  });
  it("never drops the records of the agent for a new backup", async () => {
    const s = server([no("data_changed")]);
    expect(await send(s, { ...OFFER, backup: { id: "agent", staged: 2 } })).toEqual({ kind: "failed", message: MOVE_AGENT_STALE });
    expect(s.used()).toEqual(["agent"]);
  });
  it("asks again for a table that the member did not see", async () => {
    const r = await send(server([no("tables_removed", { tables: [{ object: "app_more", records: 3 }] })]));
    expect(r).toMatchObject({ kind: "problems", move: { tables: ["app_old", "app_more"] } });
  });
  it("names the records that do not fit, a draft that changed, and a prepared version", async () => {
    const fit = await send(server([no("records_do_not_fit", { problems: [{ object: "t", field: "a", message: "`a` is empty." }] })]));
    expect(fit).toMatchObject({ kind: "problems", message: expect.stringContaining("a is empty.") });
    expect(await send(server([no("draft_changed")]))).toMatchObject({ kind: "stale" });
    expect(await send(server([[200, { state: "prepared" }]]))).toEqual({ kind: "prepared", backupId: "new" });
    expect(await send(server([[502, null]]))).toMatchObject({ kind: "unknown" });
  });
});

describe("the words", () => {
  it("names what goes, the 30 days and the way back", () => {
    const words = moveLines({ ...OFFER, backup: { id: "a", staged: 1 } }).join("\n");
    for (const part of ["old", "city", "30 days", "1 record", "Restore"]) expect(words).toContain(part);
  });
  it("reads the tables and the fields that go from the refusal", () => {
    expect(moveOf({ detail: { problems: [{ kind: "object_removed", object: "a" }, { kind: "field_removed", object: "b", field: "c" }, { kind: "type_changed", object: "b", field: "d" }] } }))
      .toEqual({ tables: ["a"], fields: [{ table: "b", field: "c" }] });
  });
});
