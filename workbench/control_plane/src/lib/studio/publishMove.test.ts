/** STU-MCP S2b (task 6521): the publish that moves the data, from the Publish box. */
import { describe, expect, it } from "vitest";

import { parseBackup, type DataBackup } from "./dataBackups";
import { MOVE_AGENT_NEW, MOVE_AGENT_STALE, MOVE_BUSY, MOVE_LIVE, MOVE_NO_ANSWER, MOVE_SWITCHED_OFF, moveLines, offerMove, pickBackup, publishWithData, type MoveOffer } from "./publishMove";
import { moveOf } from "./publish";

const row = (id: string, more: object = {}): DataBackup => parseBackup({ backup_id: id, app_version: 2, state: "ready", ...more }) as DataBackup;
const OFFER: MoveOffer = { tables: ["app_old"], fields: [{ table: "app_t", field: "city" }], backup: null, ignored: false, liveVersion: 2 };
const wait = async () => {};
type Reply = [number, unknown];

/** `lists` answers each read of the backups in turn, and the last one stays. */
function server(versions: Reply[], opts: { made?: Reply; lists?: object[][]; live?: number; can?: boolean } = {}) {
  const calls: { url: string; method: string; body: Record<string, unknown> | null }[] = [];
  const lists = [...(opts.lists ?? [[]])];
  const impl = (async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : null });
    const [status, body] = url.endsWith("/versions") ? versions.shift()!
      : method === "POST" ? opts.made ?? [202, { backup_id: "new", app_version: 2, state: "ready" }]
      : [200, { can_restore: opts.can ?? true, live_version: opts.live ?? 2, backups: (lists.length > 1 ? lists.shift()! : lists[0]).map((r) => ({ app_version: 2, state: "ready", ...r })) }];
    return new Response(JSON.stringify(body), { status });
  }) as unknown as typeof fetch;
  const used = () => calls.filter((c) => c.url.endsWith("/versions")).map((c) => c.body?.backup_id);
  const made = () => calls.filter((c) => c.method === "POST" && c.url.endsWith("/backups")).length;
  return { impl, calls, used, made };
}
const send = (s: ReturnType<typeof server>, offer: MoveOffer = OFFER) =>
  publishWithData("p", { notes: " n ", basedOn: "h", filesBasedOn: "f", offer }, { fetchImpl: s.impl, wait });
const no = (code: string, more: object = {}): Reply => [409, { detail: { code, message: "Server words.", ...more } }];

describe("the backup of the press", () => {
  it("takes the one with the records of the agent, and never a used or an old one", () => {
    expect(pickBackup([row("a"), row("b", { staged: 4 })], 2)).toEqual({ id: "b", staged: 4, removed: 0 });
    expect(pickBackup([row("a", { used: true, staged: 4 }), row("c", { app_version: 1 }), row("d", { state: "failed" })], 2)).toBeNull();
    expect(pickBackup([row("a")], null)).toBeNull();
  });
  it("offers nothing while the organization cannot move data", async () => {
    const list = (body: unknown, status = 200) => (async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;
    expect(await offerMove("p", OFFER, list({ backups: [] }))).toBe("off");
    expect(await offerMove("p", OFFER, list(null, 404))).toBe("off");
    expect(await offerMove("p", OFFER, list({ backups: [], can_restore: true, live_version: 2 }))).toEqual(OFFER);
  });
});

const AGENT = { id: "agent", staged: 2, removed: 0 };
const PLAIN = { id: "old", staged: 0, removed: 0 };

describe("the press", () => {
  it("makes a backup first, and sends both hashes and the tables that go", async () => {
    const s = server([[200, { state: "running" }], [201, { version: { version: 3 } }]]);
    expect(await send(s)).toMatchObject({ kind: "published" });
    expect(s.calls.map((c) => `${c.method} ${c.url.split("/").at(-1)}`)).toEqual(["GET backups", "POST backups", "POST versions", "POST versions"]);
    expect(s.calls[2].body).toEqual({ notes: "n", based_on: "h", files_based_on: "f", backup_id: "new", remove_objects: ["app_old"],
      seen: { live_version: 2, staged: 0, staged_removed: 0 } });
  });
  it("publishes nothing when the backup fails", async () => {
    const s = server([], { made: [202, { backup_id: "new", state: "failed" }] });
    expect(await send(s)).toEqual({ kind: "failed", message: expect.stringContaining("nothing was published") });
    expect(s.used()).toEqual([]);
  });
  it("makes one new backup when the records changed, and stops after that", async () => {
    const lists = [[{ backup_id: "old" }]];
    const s = server([no("data_changed"), [201, { version: { version: 3 } }]], { lists });
    expect(await send(s, { ...OFFER, backup: PLAIN })).toMatchObject({ kind: "published" });
    expect(s.used()).toEqual(["old", "new"]);
    const twice = server([no("data_changed"), no("data_changed")], { lists });
    expect(await send(twice, { ...OFFER, backup: PLAIN })).toEqual({ kind: "failed", message: MOVE_BUSY });
  });
  it("publishes nothing when an agent sent records after the box named the backup", async () => {
    const lists = [[{ backup_id: "agent", staged: 2 }]];
    const s = server([], { lists });
    expect(await send(s)).toMatchObject({ kind: "problems", message: MOVE_AGENT_NEW, move: { tables: ["app_old"] } });
    expect([s.used(), s.made()]).toEqual([[], 0]);
    // The same count of records, and one of them is now a removal.
    const gone = server([], { lists: [[{ backup_id: "agent", staged: 2, staged_removed: 1 }]] });
    expect(await send(gone, { ...OFFER, backup: AGENT })).toMatchObject({ message: MOVE_AGENT_NEW });
  });
  it("reads the records of the agent again before a retry with a new backup", async () => {
    const s = server([no("data_changed")], { lists: [[{ backup_id: "old" }], [{ backup_id: "old", staged: 1 }]] });
    expect(await send(s, { ...OFFER, backup: PLAIN })).toMatchObject({ message: MOVE_AGENT_NEW });
    expect([s.used(), s.made()]).toEqual([["old"], 0]);
  });
  it("never drops the records of the agent for a new backup, and names the way out", async () => {
    const s = server([no("data_changed")], { lists: [[{ backup_id: "agent", staged: 2 }]] });
    expect(await send(s, { ...OFFER, backup: AGENT })).toEqual({ kind: "failed", message: MOVE_AGENT_STALE });
    expect(MOVE_AGENT_STALE).toContain("delete that backup");
    expect([s.used(), s.made()]).toEqual([["agent"], 0]);
  });
  it("reads the job of a press with no answer, and starts no second one", async () => {
    const lost = await send(server([[502, null]]));
    expect(lost).toMatchObject({ kind: "unknown", backupId: "new" });
    // The press before worked, so its backup is used, and the live version moved.
    const s = server([[201, { version: { version: 3 } }]], { lists: [[{ backup_id: "new", used: true }]], live: 3 });
    expect(await send(s, { ...OFFER, resume: "new" })).toMatchObject({ kind: "published" });
    expect([s.used(), s.made()]).toEqual([["new"], 0]);
  });
  it("after a press with no answer that did not publish, checks the records of the agent again", async () => {
    const other = server([], { lists: [[{ backup_id: "agent", staged: 40 }, { backup_id: "new" }]] });
    expect(await send(other, { ...OFFER, resume: "new" })).toMatchObject({ message: MOVE_AGENT_NEW });
    const same = server([], { lists: [[{ backup_id: "new", staged: 200, staged_removed: 200 }]] });
    expect(await send(same, { ...OFFER, resume: "new" })).toMatchObject({ message: MOVE_AGENT_NEW });
    expect([other.used(), same.used()]).toEqual([[], []]);
    // The box named the records of the other backup, so the press uses that one.
    const named = server([[201, { version: { version: 3 } }]], { lists: [[{ backup_id: "agent", staged: 2 }, { backup_id: "new" }]] });
    expect(await send(named, { ...OFFER, backup: AGENT, resume: "new" })).toMatchObject({ kind: "published" });
    expect(named.used()).toEqual(["agent"]);
  });
  it("reads a 503 with a code as an answer, and keeps no press to read again", async () => {
    const r = await send(server([[503, { detail: { code: "store_busy", message: "The migration stopped, and nothing was published. Try again." } }]]));
    expect(r).toEqual({ kind: "failed", message: "The migration stopped, and nothing was published. Try again." });
  });
  it("sends what the box named, and shows the list again when the server finds other records", async () => {
    const lists = [[{ backup_id: "agent", staged: 2, staged_removed: 1 }]];
    const s = server([no("staged_changed")], { lists });
    expect(await send(s, { ...OFFER, backup: { ...AGENT, removed: 1 } })).toMatchObject({ kind: "problems", message: MOVE_AGENT_NEW, move: { liveVersion: 2 } });
    expect(s.calls.at(-1)!.body?.seen).toEqual({ live_version: 2, staged: 2, staged_removed: 1 });
  });
  it("never says that nothing was published while the job may still run", async () => {
    for (const status of [401, 404, 429]) {
      const r = await send(server([[200, { state: "running" }], [status, { detail: "no" }]]));
      expect(r).toEqual({ kind: "unknown", message: MOVE_NO_ANSWER, backupId: "new" });
    }
    // Before any job runs, the same answer is a refusal.
    expect(await send(server([[404, { detail: "no" }]]))).toMatchObject({ kind: "failed" });
  });
  it("reads the list one time for the press before and for this press", async () => {
    const s = server([[200, { state: "running" }], [201, { version: { version: 3 } }]], { lists: [[{ backup_id: "new" }]] });
    expect(await send(s, { ...OFFER, resume: "new" })).toMatchObject({ kind: "published" });
    expect(s.calls.filter((c) => c.method === "GET")).toHaveLength(1);
    expect([s.used(), s.made()]).toEqual([["new", "new"], 0]);
  });
  it("has its own words when the organization cannot move data any more", async () => {
    expect(await send(server([], { can: false }))).toEqual({ kind: "failed", message: MOVE_SWITCHED_OFF });
  });
  it("publishes nothing when the live version is not the one that the list was made for", async () => {
    const s = server([], { live: 3 });
    expect(await send(s)).toEqual({ kind: "failed", message: MOVE_LIVE });
    expect([s.used(), s.made()]).toEqual([[], 0]);
    expect(await send(server([no("live_changed")]))).toEqual({ kind: "failed", message: MOVE_LIVE });
  });
  it("asks again for a table that the member did not see", async () => {
    const r = await send(server([no("tables_removed", { tables: [{ object: "app_more", records: 3 }] })]));
    expect(r).toMatchObject({ kind: "problems", move: { tables: ["app_old", "app_more"] } });
  });
  it("names the records that do not fit, a file that does not compile, a draft that changed, and a prepared version", async () => {
    const fit = await send(server([no("records_do_not_fit", { problems: [{ object: "t", field: "a", message: "`a` is empty." }] })]));
    expect(fit).toMatchObject({ kind: "problems", message: expect.stringContaining("a is empty.") });
    const bad = await send(server([[422, { detail: { message: "The folder is not valid.", errors: [{ path: "screens/a/index.tsx", message: "Line 3 does not compile." }] } }]]));
    expect(bad).toMatchObject({ kind: "problems", message: expect.stringContaining("Line 3 does not compile.") });
    expect((bad as { problems: unknown[] }).problems).toHaveLength(1);
    expect(await send(server([no("draft_changed")]))).toMatchObject({ kind: "stale" });
    expect(await send(server([[200, { state: "prepared" }]]))).toEqual({ kind: "prepared", backupId: "new" });
  });
});

describe("the words", () => {
  it("names what goes, the 30 days and the way back", () => {
    const words = moveLines({ ...OFFER, backup: { id: "a", staged: 1, removed: 0 } }, new Map([["app_t", "Tickets"]])).join("\n");
    for (const part of ["app_old", "city", "Tickets", "30 days", "sent 1 record", "Restore"]) expect(words).toContain(part);
    expect(words).not.toContain("remove");
  });
  it("says that the agent asks to remove records, and that older records are not used", () => {
    const words = moveLines({ ...OFFER, backup: { id: "a", staged: 40, removed: 40 }, ignored: true }).join("\n");
    expect(words).toContain("asks to remove 40 records");
    expect(words).not.toContain("sent 40");
    expect(words).toContain("older version");
  });
  it("reads the whole move of the refusal, and offers none that no migration carries", () => {
    const fields = Array.from({ length: 30 }, (_, i) => ["t", `f${i}`]);
    const of = (move: unknown) => moveOf({ detail: { problems: [{ kind: "field_removed" }], move } });
    expect(of({ possible: true, live_version: 2, tables: ["a"], fields })?.fields).toHaveLength(30);
    expect(of({ possible: false, tables: [], fields })).toBeNull();
    expect(of({ possible: true, live_version: 2, tables: [], fields: [["t"]] })).toBeNull();
    expect(of({ possible: true, tables: ["a"], fields })).toBeNull();
    expect(of(undefined)).toBeNull();
  });
});
