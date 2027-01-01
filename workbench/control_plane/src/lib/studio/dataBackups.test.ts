/** STU-MCP S3c fence (`ai_studio.md` §6.9 "The page", task 6509): the backups sheet of the Studio IDE. */
import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import {
  DELETE_FAILED, LIST_WAIT_MS, MAX_POLLS, OPENS_FAILED, RESTORE_LONG, RESTORE_MAYBE, RESTORE_REFUSED, RESTORE_UNKNOWN, canRestoreRow, countsLine, deleteBackup, doneLine, expiryLine, freshPrepared,
  listBackups, parseBackup, readRestore, restoreBackup, restoreCopy, restorePress,
} from "./dataBackups";

const RAW = {
  backup_id: "b1", state: "ready", reason: "export", app_version: 3, created_at: "2026-12-20T10:00:00Z",
  expires_at: "2027-01-19T10:00:00Z", counts: { record: 1200, file: 1 }, objects: [{ name: "visit" }],
};
const READ = { backupId: "b1", liveVersion: 4 };
const row = (over: Record<string, unknown> = {}) => parseBackup({ ...RAW, ...over })!;
const answers = (...list: [number, unknown][]) => {
  const f = vi.fn(async () => {
    const [status, body] = list.length > 1 ? list.shift()! : list[0];
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  });
  return f as unknown as typeof fetch & typeof f;
};
const wait = async () => {};

describe("the list", () => {
  it("is off for a 404, so the menu shows no entry", async () => {
    expect(await listBackups("p", answers([404, {}]))).toEqual({ kind: "off" });
    expect(await listBackups("p", answers([500, {}]))).toEqual({ kind: "failed" });
  });
  it("gives each row and the right to restore", async () => {
    const got = await listBackups("p", answers([200, { backups: [RAW, { nope: 1 }], can_restore: true }]));
    expect(got).toMatchObject({ kind: "rows", canRestore: true, liveVersion: null, rows: [{ id: "b1", records: 1200, files: 1, tables: 1 }] });
  });
  it("says the counts, the version and the expiry", () => {
    expect(countsLine(row())).toBe("1,200 records, 1 file, version 3");
    expect(expiryLine(row())).toMatch(/^Goes on .*2027\.$/);
    expect(expiryLine(row({ expires_at: null, reason: "before_restore" }))).toBe("Made before a restore. Stays until you delete it.");
    expect(countsLine(row({ state: "failed" }))).toContain("did not finish");
  });
  it("offers Restore only for a ready backup of a published version", () => {
    expect(canRestoreRow(row())).toBe(true);
    expect(canRestoreRow(row({ app_version: null }))).toBe(false);
    expect(canRestoreRow(row({ state: "running" }))).toBe(false);
  });
});

describe("the restore", () => {
  it("reads a running job with the same key until it is done", async () => {
    const f = answers([200, { state: "running" }], [200, {
      state: "done", version: { version: 5 }, before_backup_id: "b2", removed_records: 1, stale_views: [{ object: "visit", name: "Mine" }],
      kept_objects: ["log"], kept_labels: ["Log"], unindexed: [{ object: "visit", field: "site", label: "Site of Visit" }],
    }]);
    const end = await restoreBackup("p", READ, "key-12345", { fetchImpl: f, wait });
    expect(end).toEqual({ kind: "done", done: { version: 5, beforeBackupId: "b2", removedRecords: 1, staleViews: ["Mine"], keptTables: ["Log"], unindexed: ["Site of Visit"], change: { opens: [], closes: [] } } });
    const calls = f.mock.calls as unknown as [string, RequestInit][];
    expect(calls.map((c) => c[1].body)).toEqual(Array(2).fill('{"key":"key-12345","live_version":4}'));
    expect(calls[0][0]).toBe("/api/studio/packages/p/backups/b1/restore");
  });
  it("never says that nothing changed when the server gave no answer", async () => {
    const lost = (async () => { throw new Error("net"); }) as unknown as typeof fetch;
    expect(await restoreBackup("p", READ, "k", { fetchImpl: lost, wait })).toEqual({ kind: "unknown", message: RESTORE_UNKNOWN });
    expect(await restoreBackup("p", READ, "k", { fetchImpl: answers([502, {}]), wait })).toEqual({ kind: "unknown", message: RESTORE_UNKNOWN });
    const slow = answers([200, { state: "running" }]);
    expect(await restoreBackup("p", READ, "k", { fetchImpl: slow, wait })).toEqual({ kind: "unknown", message: RESTORE_LONG });
    expect(slow).toHaveBeenCalledTimes(MAX_POLLS);
  });
  it.each([[401, {}], [403, { detail: "No." }], [404, { detail: { code: "no_backup", message: "Gone." } }], [429, {}], [409, { detail: { code: "key_used" } }]])(
    "after one running answer, a %s of the read says that the restore may have worked", async (status, body) => {
      const run = answers([200, { state: "running" }], [status, body]);
      expect(await restoreBackup("p", READ, "k", { fetchImpl: run, wait })).toEqual({ kind: "unknown", message: RESTORE_MAYBE });
      // The next press sends the same key, so it still knows that the job may have run.
      expect(await restoreBackup("p", READ, "k", { fetchImpl: answers([status, body]), wait, ran: true })).toEqual({ kind: "unknown", message: RESTORE_MAYBE });
      // Without one, no job of this key started, and the refusal stands.
      expect(await restoreBackup("p", READ, "k", { fetchImpl: answers([status, body]), wait })).toMatchObject({ kind: "refused" });
    });
  it("keeps the words of a job that ended with a refusal", async () => {
    for (const [status, code] of [[403, "no_right"], [409, "restore_stopped"], [422, "bad"]] as const) {
      const f = answers([200, { state: "running" }], [status, { detail: { code, message: "Nothing changed." } }]);
      expect(await restoreBackup("p", READ, "k", { fetchImpl: f, wait })).toMatchObject({ kind: "refused", message: "Nothing changed." });
    }
  });
  it("shows the words of a refusal and its problems", async () => {
    const f = answers([409, { detail: { code: "append_only", message: "No.", problems: [{ message: "led" }] } }]);
    expect(await restoreBackup("p", READ, "k", { fetchImpl: f, wait })).toEqual({ kind: "refused", message: "No.", problems: ["led"] });
    expect(await restoreBackup("p", READ, "k", { fetchImpl: answers([409, {}]), wait })).toMatchObject({ message: RESTORE_REFUSED });
  });
  it("tells the member what goes, and how to undo it", () => {
    expect(restoreCopy(row(), false).body).toContain("so you can undo this");
    expect(restoreCopy(row(), false).body).toContain("changed records get their old values back");
    expect(restoreCopy(row(), false).note).toBeNull();
    expect(restoreCopy(row(), true).note).toContain("not saved");
    const none = { version: 5, beforeBackupId: "b2", removedRecords: 0, staleViews: [], keptTables: [], unindexed: [], change: { opens: [], closes: [] } };
    expect(doneLine({ ...none, keptTables: ["Log"] })).toContain("kept their records of now: Log.");
    expect(doneLine({ ...none, unindexed: ["Site of Visit"] })).toContain("Site of Visit");
    expect(doneLine({ ...none, removedRecords: 2, staleViews: ["Mine"] })).toBe(
      "The backup is back, as version 5. 2 newer records went from the app, and the backup made before this restore holds them. Check these saved views: Mine.");
  });
});

it("a delete of a backup that is gone is done, and a refusal keeps its words", async () => {
  expect(await deleteBackup("p", "b1", answers([204, null]))).toBeNull();
  expect(await deleteBackup("p", "b1", answers([404, {}]))).toBeNull();
  expect(await deleteBackup("p", "b1", answers([409, { detail: { message: "In use." } }]))).toBe("In use.");
  expect(await deleteBackup("p", "b1", answers([500, {}]))).toBe(DELETE_FAILED);
});

describe("the sheet", () => {
  const src = readFileSync(new URL("../../components/studio/BackupsPanel.tsx", import.meta.url), "utf-8");
  const page = readFileSync(new URL("../../app/studio/build/page.tsx", import.meta.url), "utf-8");
  it("asks in the shared dialog with the focus on Cancel, and draws no raw control", () => {
    expect(src).toContain('from "@/components/ui/ConfirmDialog"');
    expect(src).toContain('defaultFocus="cancel"');
    expect(src).not.toMatch(/<button|window\.confirm/);
  });
  it("shows the menu entry only when the server gives the list, in each menu of the page", () => {
    expect(page).toContain("backups.shown ? [{ label: \"Backups\"");
    expect(page.match(/\.\.\.backupItems,/g)).toHaveLength(2);
    expect(page.match(/\{backupsSheet\}/g)).toHaveLength(3);
  });
});

describe("the prepared version at the press of Publish (S3d)", () => {
  const rows = (prepared: number | null) => ({ kind: "rows" as const, canRestore: true, liveVersion: null, rows: [row({ prepared_version: prepared })] });
  const never = () => new Promise<void>(() => {});
  it("reads the list again, so it finds one that came after the page opened", async () => {
    expect(await freshPrepared(rows(null), async () => rows(5), never)).toBe("b1");
    expect(await freshPrepared(rows(5), async () => rows(null), never)).toBeNull();
  });
  it("does not wait for a slow list, and asks nothing with no backups", async () => {
    const wait = vi.fn(async () => {});
    expect(await freshPrepared(rows(5), () => new Promise(() => {}), wait)).toBe("b1");
    expect(wait).toHaveBeenCalledWith(LIST_WAIT_MS);
    expect(await freshPrepared(rows(5), async () => ({ kind: "failed" }), never)).toBe("b1");
    const load = vi.fn(async () => rows(5));
    expect(await freshPrepared({ kind: "off" }, load, never)).toBeNull();
    expect(load).not.toHaveBeenCalled();
  });
});

describe("who sees what after a restore (S3f, task 6864)", () => {
  const RESTORE = {
    sync: { revealed: [["case", "hr", "pay"], ["case", "*", "iban"]], lowered: [], chat_readers: [["case", "hr", "note"]],
      exported: [["case", "qty"]], copied: [["case", "qty"], ["case", "site"]] }, closed_objects: ["staff"],
    labels: { case: "Case", staff: "Staff" }, live_version: 4, more_roles: [["case", "total"]], ends_prepared: [5, 6],
  };
  it("names each role and field before the press", async () => {
    const f = answers([200, { ...RAW, restore: RESTORE }]);
    expect(await readRestore("p", "b1", f)).toEqual({
      opens: ["The role «hr» will read the field «pay» in «Case».", "Every member who reaches the app will read the field «iban» in «Case».",
        "The role «hr» will read the field «note» in «Case» in the AI chat too.",
        // Task 6900.
        "Other apps can read «qty» in «Case», with the access of the person who uses them.",
        "Other apps can keep a copy of «qty», «site» in «Case». The owner of such an app can read the copy, and that app can give it to other apps.",
        "A member with more than one role will read the field «total» in «Case»."],
      backupId: "b1", liveVersion: 4,
      ends: [5, 6].map((n) => `Version ${n} waits for your Publish. It cannot go live after this restore, and the undo does not bring it back.`),
      closes: ["«Staff» closes: a person with no role for it no longer sees its records."],
    });
    expect((f.mock.calls as unknown as [string][])[0][0]).toBe("/api/studio/packages/p/backups/b1");
  });
  // BRAIN-9f. Mutation: `opensAndCloses` leaves out `exported` or `copied` after the restore -> red.
  it("names what other apps can read and copy again, before the press and after it", async () => {
    const back = { ...RESTORE, more_roles: [], closed_objects: [],
      sync: { revealed: [], lowered: [], exported: [["case", "pay"], ["case", "qty"]], copied: [["case", "qty"]] } };
    const how = "The owner of such an app can read the copy, and that app can give it to other apps.";
    expect(await readRestore("p", "b1", answers([200, { ...RAW, restore: back }]))).toMatchObject({
      opens: ["Other apps can read «pay», «qty» in «Case», with the access of the person who uses them.", `Other apps can keep a copy of «qty» in «Case». ${how}`] });
    const end = await restoreBackup("p", READ, "k", { fetchImpl: answers([200, { state: "done", version: { version: 5 }, ...back }]), wait });
    expect(end.kind === "done" && doneLine(end.done)).toBe("The backup is back, as version 5."
      + ` Other apps can read «pay», «qty» in «Case», with the access of the person who uses them. Other apps can keep a copy of «qty» in «Case». ${how}`);
  });
  // BRAIN-10g. Mutation: `opensAndCloses` leaves out `sent` after the restore -> red.
  it("names the text that goes out again, before the press and after it", async () => {
    const back = { ...RESTORE, more_roles: [], closed_objects: [], sync: { revealed: [], lowered: [], sent: [["case", "qty"]] } };
    const line = "The text of «qty» in each record of «Case» goes to an outside AI service, so that search finds it by meaning.";
    expect(await readRestore("p", "b1", answers([200, { ...RAW, restore: back }]))).toMatchObject({ opens: [line] });
    const end = await restoreBackup("p", READ, "k", { fetchImpl: answers([200, { state: "done", version: { version: 5 }, ...back }]), wait });
    expect(end.kind === "done" && doneLine(end.done)).toBe(`The backup is back, as version 5. ${line}`);
  });
  it("restores only from a read of the same backup, and never while a read runs", () => {
    const read = { ...READ, opens: [], closes: [], ends: [] };
    expect(restorePress(read, "b1", false)).toBe(read);
    expect(restorePress(read, "b2", false)).toBe("read");
    expect(restorePress(null, "b1", false)).toBe("read");
    expect(restorePress(read, "b1", true)).toBe("wait");
  });
  it("gives words, and never an empty list, when the server did not say it", async () => {
    expect(await readRestore("p", "b1", answers([200, RAW]))).toBe(OPENS_FAILED);
    for (const bad of [undefined, null, ["5"], { 0: 5 }]) {
      expect(await readRestore("p", "b1", answers([200, { ...RAW, restore: { ...RESTORE, ends_prepared: bad } }]))).toBe(OPENS_FAILED);
    }
    expect(await readRestore("p", "b1", answers([200, { ...RAW, restore: { ...RESTORE, ends_prepared: [] } }]))).toMatchObject({ ends: [] });
    expect(await readRestore("p", "b1", answers([503, { detail: "x" }]))).toBe(OPENS_FAILED);
    expect(await readRestore("p", "b1", (async () => { throw new Error("net"); }) as unknown as typeof fetch)).toBe(OPENS_FAILED);
    expect(await readRestore("p", "b1", answers([404, { detail: { code: "no_backup", message: "The backup has expired." } }]))).toBe("The backup has expired.");
  });
  it("says it again after the restore", async () => {
    const end = await restoreBackup("p", READ, "k", { fetchImpl: answers([200, { state: "done", version: { version: 5 }, ...RESTORE }]), wait });
    expect(end.kind === "done" && doneLine(end.done)).toBe(
      "The backup is back, as version 5. The role «hr» reads the field «pay» in «Case» now."
      + " Every member who reaches the app reads the field «iban» in «Case» now."
      + " The role «hr» reads the field «note» in «Case» in the AI chat too now."
      + " Other apps can read «qty» in «Case», with the access of the person who uses them."
      + " Other apps can keep a copy of «qty», «site» in «Case». The owner of such an app can read the copy, and that app can give it to other apps."
      + " A member with more than one role reads the field «total» in «Case» now."
      + " «Staff» closed: a person with no role for it no longer sees its records.");
  });
  it("restores nothing before the owner can read it", () => {
    const panel = readFileSync("src/components/studio/BackupsPanel.tsx", "utf8");
    expect(panel).toContain('asked.act === "restore" ? restorePress(change, asked.row.id, busy || checking) : null;');
    expect(panel).toContain('if (press === "read") { await check(asked.row); return; }');
    expect(panel).toContain("confirmDisabled={checking}");
    // Task 6887: the box draws each version that ends, and the next press knows that the job may have run.
    expect(panel).toContain("{change.ends.map((line) =>");
    expect(panel).toContain("setAsked({ ...asked, ran: true });");
    expect(panel).toContain("ran: asked.ran });");
    // No job of a new key ran yet, so the mark never goes on to it.
    expect(panel).toContain("setAsked({ ...asked, key: crypto.randomUUID(), ran: false });");
  });
});
