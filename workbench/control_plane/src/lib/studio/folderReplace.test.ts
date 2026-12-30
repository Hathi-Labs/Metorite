/** STU-MCP S2b (task 6521): the rules of "Replace an app" in the upload panel. */
import { strFromU8, unzipSync } from "fflate";
import { describe, expect, it } from "vitest";

import { parseBackup, type DataBackup } from "./dataBackups";
import {
  REPLACE_WORDS, backsUpFirst, backupLines, backupZip, checkReplace, editedLines, makeBackup, newName, newPartLines, readDataRight,
  readReplaceApps, replaceDraft, sameFolder, zipFileName, zipName, type ReplaceChanges,
} from "./folderReplace";

const NONE: ReplaceChanges = { added: [], changed: [], removed: [], kept: [], newParts: [], edited: [], shape: [], refused: [] };
const SHAPE: ReplaceChanges = { ...NONE, changed: ["data/a.json"], shape: [{ object: "a_x", field: "city", message: "gone" }] };
const RAW = { backup_id: "b1", app_version: 3, state: "ready", expires_at: "2027-01-27T00:00:00Z", created_at: "2026-12-28T00:00:00Z" };
const BACKUP = parseBackup(RAW) as DataBackup;

type Reply = { status?: number; body?: unknown; bytes?: Uint8Array };
function server(answer: (url: string, init?: RequestInit) => Reply) {
  const calls: { url: string; method: string; body: unknown }[] = [];
  const impl = (async (url: string, init?: RequestInit) => {
    calls.push({ url, method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : null });
    const { status = 200, body = null, bytes } = answer(url, init);
    return new Response(bytes ? (bytes as Uint8Array<ArrayBuffer>) : JSON.stringify(body), { status });
  }) as unknown as typeof fetch;
  return { impl, calls };
}
const wait = async () => {};

describe("the apps to replace", () => {
  it("gives the apps only while the server says can_replace", async () => {
    const packages = [{ id: "p1", name: "Visits", live_version: 2 }, { id: "p2", name: "Draft", live_version: null }];
    expect(await readReplaceApps(server(() => ({ body: { packages, can_replace: true } })).impl)).toEqual([
      { id: "p1", name: "Visits", live: true }, { id: "p2", name: "Draft", live: false },
    ]);
    expect(await readReplaceApps(server(() => ({ body: { packages } })).impl)).toEqual([]);
    expect(await readReplaceApps(server(() => ({ status: 500 })).impl)).toEqual([]);
  });
});

describe("the check and the overwrite", () => {
  const ok = { ok: true, problems: [], other_paths: [], record_actions: { added: [], skipped: [] }, base: "sha",
    changes: { files: { added: ["x"], changed: [], removed: ["y"], kept: ["functions/f.py"] },
      data: { added: [{ object: "t", field: null }], shape: [{ kind: "field_removed", object: "t", field: "c", message: "Field `c` of `t` is not in the manifest. A published field cannot go yet." }], refused: [], labels: { t: "Tickets" } } } };

  it("reads the changes and the base", async () => {
    const s = server(() => ({ body: ok }));
    const answer = await checkReplace("p1", { "app.json": "{}" }, s.impl);
    expect(s.calls[0]).toEqual({ url: "/api/studio/packages/p1/tree/check", method: "POST", body: { files: { "app.json": "{}" }, replace: true } });
    expect(answer).toMatchObject({ ok: true, found: { base: "sha", changes: { added: ["x"], removed: ["y"], kept: ["functions/f.py"],
      shape: [{ object: "Tickets", field: "c", message: "Tickets loses the field c, with its values." }], newParts: [{ object: "Tickets", field: null }] } } });
  });
  it("gives the problems of a folder with no changes, and refuses an ok answer that names none", async () => {
    const bad = await checkReplace("p1", {}, server(() => ({ body: { ...ok, ok: false, changes: null } })).impl);
    expect(bad).toMatchObject({ ok: true, found: { ok: false } });
    expect(await checkReplace("p1", {}, server(() => ({ body: { ...ok, changes: undefined } })).impl)).toMatchObject({ ok: false });
  });
  it("says that a 404 is about the app, and never that the upload is off", async () => {
    const answer = await checkReplace("p1", {}, server(() => ({ status: 404 })).impl);
    expect(answer).toEqual({ ok: false, refusal: { kind: "failed", message: REPLACE_WORDS.notApp } });
  });
  it("sends the base, and names a draft that changed", async () => {
    const s = server(() => ({ status: 409, body: { detail: { code: "draft_changed", message: "m" } } }));
    expect(await replaceDraft("p1", "sha", { a: "b" }, s.impl)).toEqual({ kind: "stale" });
    expect(s.calls[0]).toEqual({ url: "/api/studio/packages/p1/tree", method: "PUT", body: { base: "sha", files: { a: "b" }, replace: true } });
  });
});

describe("the backup before the replace", () => {
  it("runs only for a change of the shape, in an organization that can make one", () => {
    expect(backsUpFirst(NONE, "migrate")).toBe(false);
    expect(backsUpFirst(SHAPE, "none")).toBe(false);
    expect(backsUpFirst(SHAPE, "failed")).toBe(false);
    expect(backsUpFirst(SHAPE, "backup")).toBe(true);
    expect(backsUpFirst(SHAPE, "migrate")).toBe(true);
  });
  it("names the 30 days, and says when Publish will refuse", () => {
    expect(backupLines(NONE, "migrate")).toEqual([]);
    expect(backupLines(SHAPE, "migrate")).toEqual([REPLACE_WORDS.backupFirst]);
    expect(REPLACE_WORDS.backupFirst).toContain("30 days");
    expect(backupLines(SHAPE, "backup")).toEqual([REPLACE_WORDS.backupFirst, REPLACE_WORDS.noMigrate]);
    expect(backupLines(SHAPE, "none")).toEqual([REPLACE_WORDS.noBackup]);
    expect(backupLines(SHAPE, "failed")).toEqual([REPLACE_WORDS.rightUnknown]);
  });
  it("reads the right from the backups list", async () => {
    expect(await readDataRight("p", server(() => ({ body: { backups: [], can_restore: true } })).impl)).toBe("migrate");
    expect(await readDataRight("p", server(() => ({ body: { backups: [] } })).impl)).toBe("backup");
    expect(await readDataRight("p", server(() => ({ status: 404 })).impl)).toBe("none");
    expect(await readDataRight("p", server(() => ({ status: 500 })).impl)).toBe("failed");
  });
  it("waits until the copy is ready", async () => {
    let n = 0;
    const s = server(() => ({ body: { ...RAW, state: ++n < 3 ? "running" : "ready" } }));
    expect(await makeBackup("p", { fetchImpl: s.impl, wait })).toMatchObject({ id: "b1", state: "ready" });
    expect(s.calls.map((c) => c.method)).toEqual(["POST", "GET", "GET"]);
  });
  it("gives words, and no backup, when the copy fails", async () => {
    const failed = (body: unknown, status = 200) => makeBackup("p", { fetchImpl: server(() => ({ body, status })).impl, wait });
    expect(await failed({ ...RAW, state: "failed" })).toBe(REPLACE_WORDS.backupFailed);
    expect(await failed({ ...RAW, state: "failed", failure: "too_large" })).toBe(REPLACE_WORDS.backupTooLarge);
    expect(await failed(null, 503)).toBe(REPLACE_WORDS.backupFailed);
  });
});

describe("the change list", () => {
  // Mutation: read `data.edit` in `changesOf`. This turns red.
  it("names each live field that changes in place", async () => {
    const data = { added: [], shape: [], refused: [], labels: { t: "Tickets" },
      edited: [{ object: "t", field: "a", part: "label" }, { object: "t", field: "a", part: "options" }, { object: "t", field: "b", part: "required" }] };
    const answer = await checkReplace("p1", {}, server(() => ({ body: { ok: true, problems: [], other_paths: [], record_actions: { added: [], skipped: [] },
      base: "sha", changes: { files: { added: [], changed: [], removed: [], kept: [] }, data } } })).impl);
    const found = (answer as unknown as { found: { changes: ReplaceChanges } }).found;
    expect(editedLines(found.changes)).toEqual([
      "The field a in Tickets gets a new label.", "The field a in Tickets gets a new option list.",
      "The field b in Tickets is optional after the publish."]);
    expect(editedLines(NONE)).toEqual([]);
  });
  it("names the new tables and fields once for each table", () => {
    expect(newPartLines({ ...NONE, newParts: [{ object: "t", field: "a" }, { object: "t", field: "b" }, { object: "u", field: null }] }))
      .toEqual(["New fields in t: a, b.", "New table u."]);
  });
  it("knows a folder that changes nothing, and a new name", () => {
    expect(sameFolder(NONE)).toBe(true);
    expect(sameFolder(SHAPE)).toBe(false);
    expect(newName({ "app.json": '{"name":"New"}' }, "Old")).toBe("New");
    expect(newName({ "app.json": '{"name":"Old"}' }, "Old")).toBeNull();
    expect(newName({ "app.json": "{" }, "Old")).toBeNull();
  });
});

describe("Download the data", () => {
  const files = [
    { id: "f1", record_id: "r1", field: "scan", name: "../a.pdf", mime: "application/pdf", size_bytes: 3, withheld: false },
    { id: "f2", record_id: "r1", field: "doc", name: null, mime: "application/pdf", size_bytes: 3, withheld: true },
    { id: "f3", record_id: "r2", field: "scan", name: "big.bin", mime: "x/y", size_bytes: 99, withheld: false },
    { id: "f4", record_id: "r2", field: "scan", name: "lost.bin", mime: "x/y", size_bytes: 1, withheld: false },
  ];
  const s = server((url) => {
    if (url.includes("/records?")) return { body: url.includes("cursor=r1")
      ? { records: [{ id: "r2", data: { a: 2 } }], withheld: ["salary"], next_cursor: null }
      : { records: [{ id: "r1", data: { a: 1 } }], withheld: ["salary"], next_cursor: "r1" } };
    if (url.includes("/files?")) return { body: { files, next_cursor: null } };
    if (url.endsWith("/files/f1")) return { bytes: new Uint8Array([1, 2, 3]) };
    if (url.endsWith("/files/f4")) return { status: 410 };
    return { body: { objects: [{ name: "app_t" }] } };
  });

  it("holds each page of records, the files, and the steps for the agent", async () => {
    const zip = await backupZip("p1", "My app", BACKUP, s.impl, 50);
    const out = unzipSync(zip.bytes);
    expect(Object.keys(out).sort()).toEqual(["README.md", "backup.json", "files.json", "files/app_t/f1-__a.pdf", "records/app_t.json"].sort());
    expect(JSON.parse(strFromU8(out["records/app_t.json"])).records.map((r: { id: string }) => r.id)).toEqual(["r1", "r2"]);
    expect([...out["files/app_t/f1-__a.pdf"]]).toEqual([1, 2, 3]);
    const readme = strFromU8(out["README.md"]);
    for (const part of ["p1", "b1", "salary", "studio_import_data", "studio_publish", "studio_restore_data"]) expect(readme).toContain(part);
  });
  it("names each file that it leaves out, and never asks for one that is withheld", async () => {
    const zip = await backupZip("p1", "My app", BACKUP, s.impl, 50);
    expect(zip.left).toHaveLength(3);
    expect(zip.left.join("\n")).toMatch(/f2: It prints a sensitive value[\s\S]*big\.bin: The zip is full[\s\S]*lost\.bin: Metorite lost its bytes/);
    expect(s.calls.some((c) => c.url.endsWith("/files/f2") || c.url.endsWith("/files/f3"))).toBe(false);
  });
  it("throws when a read of the records fails, so no short zip looks whole", async () => {
    const bad = server((url) => (url.includes("/records?") ? { status: 500 } : { body: { objects: [{ name: "t" }] } }));
    await expect(backupZip("p1", "x", BACKUP, bad.impl)).rejects.toThrow();
  });
  it("makes safe names", () => {
    expect(zipName("a/b:c?.txt")).toBe("a_b_c_.txt");
    expect(zipName("..")).toBe("_");
    expect(zipName("")).toBe("file");
    expect(zipFileName("Site visits!")).toBe("site-visits-data.zip");
    expect(zipFileName("काम")).toBe("app-data.zip");
  });
});
