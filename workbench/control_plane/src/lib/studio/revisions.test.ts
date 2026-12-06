/**
 * ONE-1c fence (task 5294): the list state, the paging and the restore flow of the History list.
 *
 * Mutation 1: drop `based_on` from the restore call. "sends based_on" turns red.
 * Mutation 2: show an error for a 404 of the list. "a 404 is the off state" turns red.
 * Mutation 3: treat 409 draft_changed as a success. "a stale hash" turns red.
 */
import { describe, expect, it } from "vitest";

import type { PackageDraft } from "./packageDraft";
import {
  EMPTY_FILES_SHA, RESTORE_CHANGED, filesBasedOnFor, RESTORE_CODE_OFF, RESTORE_DROPS_LIVE, appendPage, applyRestored, isLatest, listIsStale, listRevisions, parsePage, restoreCopy, restoreRevision,
  revisionLine, whoLine,
} from "./revisions";

const ID = "0f0f0f0f-0f0f-4f0f-8f0f-0f0f0f0f0f0f";
const row = (seq: number, over: Record<string, unknown> = {}) => ({
  seq, manifest_hash: `h${seq}`, message: null, author_kind: "member", author: "mira@x.io", on_behalf_of: null, restores: null,
  created_at: "2026-12-05T10:00:00Z", files_sha256: null, ...over,
});
const prev: PackageDraft = { id: ID, name: "Visits", manifest: { a: 1 }, liveVersion: 2, manifestHash: "cur", objects: [] };

interface Reply { status: number; body?: unknown }
function fakeFetch(replies: Reply[]) {
  const calls: Array<{ url: string; method: string }> = [];
  const impl = (async (url: string, init?: RequestInit) => {
    calls.push({ url, method: init?.method ?? "GET" });
    const r = replies.shift() ?? { status: 500 };
    return new Response(r.body === undefined ? null : JSON.stringify(r.body), { status: r.status });
  }) as unknown as typeof fetch;
  return { impl, calls };
}

describe("the list", () => {
  it("keeps the order of the server and reads the cursor", () => {
    const page = parsePage({ revisions: [row(3), row(2), { nope: 1 }], next_before: 2 });
    expect(page.revisions.map((r) => r.seq)).toEqual([3, 2]);
    expect(page.nextBefore).toBe(2);
    expect(parsePage({ revisions: [row(1)], next_before: null }).nextBefore).toBeNull();
  });
  it("reads the first page with no cursor and the next with before", async () => {
    const f = fakeFetch([{ status: 200, body: { revisions: [row(2)], next_before: 2 } }, { status: 200, body: { revisions: [row(1)], next_before: null } }]);
    await listRevisions(ID, null, f.impl);
    await listRevisions(ID, 2, f.impl);
    expect(f.calls.map((c) => c.url)).toEqual([`/api/studio/packages/${ID}/revisions`, `/api/studio/packages/${ID}/revisions?before=2`]);
  });
  it("adds an older page under the rows and keeps a row once", () => {
    const first = parsePage({ revisions: [row(3), row(2)], next_before: 2 });
    const rows = appendPage(first.revisions, parsePage({ revisions: [row(2), row(1)], next_before: null }));
    expect(rows.map((r) => r.seq)).toEqual([3, 2, 1]);
  });
  it("a 404 is the off state", async () => {
    expect(await listRevisions(ID, null, fakeFetch([{ status: 404 }]).impl)).toEqual({ kind: "off" });
  });
  it("a 500 and a dead network are failed", async () => {
    expect(await listRevisions(ID, null, fakeFetch([{ status: 500 }]).impl)).toEqual({ kind: "failed" });
    expect(await listRevisions(ID, null, (async () => { throw new Error("x"); }) as unknown as typeof fetch)).toEqual({ kind: "failed" });
  });
  it("a row says its note, or what it restores, or its number", () => {
    const p = parsePage({ revisions: [row(4, { message: "Add visit" }), row(3, { restores: 1 }), row(2, { author: null, author_kind: "agent" })] });
    expect(p.revisions.map(revisionLine)).toEqual(["Add visit", "Restored version 1", "Version 2"]);
    expect(whoLine(p.revisions[2])).toBe("Mira");
  });
});

describe("the restore", () => {
  const saved = { status: 200, body: { package: { name: "Visits", manifest: { a: 0 }, manifest_hash: "new", live_version: 2 }, revision: row(5, { restores: 1 }) } };
  it("sends based_on and takes the draft of the answer", async () => {
    const f = fakeFetch([saved]);
    const r = await restoreRevision(ID, 1, "cur", prev, f.impl);
    expect(f.calls).toEqual([{ url: `/api/studio/packages/${ID}/revisions/1/revert?based_on=cur`, method: "POST" }]);
    expect(r).toMatchObject({ kind: "restored", draft: { manifest: { a: 0 }, manifestHash: "new" } });
  });
  it("sends files_based_on with a real files hash, encoded", async () => {
    const f = fakeFetch([saved]);
    await restoreRevision(ID, 1, "cur", prev, f.impl, "ab+/=");
    expect(f.calls[0].url).toBe(`/api/studio/packages/${ID}/revisions/1/revert?based_on=cur&files_based_on=ab%2B%2F%3D`);
  });
  it("sends EMPTY_FILES_SHA for a draft read with no files", async () => {
    expect(EMPTY_FILES_SHA).toBe("44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a");
    expect(filesBasedOnFor({ sha: null })).toBe(EMPTY_FILES_SHA);
    expect(filesBasedOnFor({ sha: "abc" })).toBe("abc");
    const f = fakeFetch([saved]);
    await restoreRevision(ID, 1, "cur", prev, f.impl, filesBasedOnFor({ sha: null }));
    expect(f.calls[0].url).toBe(`/api/studio/packages/${ID}/revisions/1/revert?based_on=cur&files_based_on=${EMPTY_FILES_SHA}`);
  });
  it("omits files_based_on when no files read is known", async () => {
    expect(filesBasedOnFor(null)).toBeNull();
    const f = fakeFetch([saved]);
    await restoreRevision(ID, 1, "cur", prev, f.impl, filesBasedOnFor(null));
    expect(f.calls[0].url).toBe(`/api/studio/packages/${ID}/revisions/1/revert?based_on=cur`);
  });
  it("a files_based_on mismatch (409 draft_changed) says the draft changed", async () => {
    const r = await restoreRevision(ID, 1, "cur", prev, fakeFetch([{ status: 409, body: { detail: { code: "draft_changed" } } }]).impl, "old");
    expect(r).toEqual({ kind: "changed", message: RESTORE_CHANGED });
  });
  it("sends nothing with no hash", async () => {
    const f = fakeFetch([]);
    expect(await restoreRevision(ID, 1, null, prev, f.impl)).toMatchObject({ kind: "refused" });
    expect(f.calls).toEqual([]);
  });
  it("a stale hash says the draft changed", async () => {
    const r = await restoreRevision(ID, 1, "old", prev, fakeFetch([{ status: 409, body: { detail: { code: "draft_changed", message: "x" } } }]).impl);
    expect(r).toEqual({ kind: "changed", message: RESTORE_CHANGED });
  });
  it("revert_drops_live shows the problems", async () => {
    const body = { detail: { code: "revert_drops_live", message: "x", problems: [{ message: "Record type visit has records." }] } };
    const r = await restoreRevision(ID, 1, "cur", prev, fakeFetch([{ status: 409, body }]).impl);
    expect(r).toEqual({ kind: "refused", message: RESTORE_DROPS_LIVE, problems: ["Record type visit has records."] });
  });
  it("code_off says the member needs the code right", async () => {
    const r = await restoreRevision(ID, 1, "cur", prev, fakeFetch([{ status: 403, body: { detail: { code: "code_off" } } }]).impl);
    expect(r).toMatchObject({ kind: "refused", message: RESTORE_CODE_OFF });
  });
  it("a 422 for the same state shows the server words", async () => {
    const r = await restoreRevision(ID, 1, "cur", prev, fakeFetch([{ status: 422, body: { detail: { message: "The draft already matches." } } }]).impl);
    expect(r).toMatchObject({ kind: "refused", message: "The draft already matches." });
  });
  it("a 404 is the off state", async () => {
    expect(await restoreRevision(ID, 1, "cur", prev, fakeFetch([{ status: 404 }]).impl)).toEqual({ kind: "off" });
  });
  it("the confirm words warn about an unsaved edit only when one exists", () => {
    const r = parsePage({ revisions: [row(2, { message: "Add visit" })] }).revisions[0];
    expect(restoreCopy(r, false).note).toBeNull();
    expect(restoreCopy(r, true).note).toContain("not saved");
    expect(restoreCopy(r, false).body).toContain("Add visit");
  });
});

describe("the page wiring of a restore", () => {
  it("adopts the new draft first, then reloads the editor and the files", () => {
    const log: string[] = [];
    applyRestored({ ...prev, manifestHash: "new" }, {
      adopt: (d) => log.push(`adopt:${d.manifestHash}`), reloadEditor: () => log.push("editor"), reloadFiles: () => log.push("files"),
    });
    expect(log).toEqual(["adopt:new", "editor", "files"]);
  });
  it("the list reads again only when the hash moved and no restore runs", () => {
    expect(listIsStale(undefined, "a", false)).toBe(false);
    expect(listIsStale("a", "a", false)).toBe(false);
    expect(listIsStale("a", "b", false)).toBe(true);
    expect(listIsStale("a", "b", true)).toBe(false);
  });
});

describe("the order of reads", () => {
  it("only the newest read is latest", () => {
    expect(isLatest(2, 2)).toBe(true);
    expect(isLatest(1, 2)).toBe(false);
  });
  it("a hash that moved while busy still reads when busy ends", () => {
    // The effect leaves `seen` at "a" while busy. The render after busy ends compares "a" with "b".
    expect(listIsStale("a", "b", true)).toBe(false);
    expect(listIsStale("a", "b", false)).toBe(true);
  });
});
