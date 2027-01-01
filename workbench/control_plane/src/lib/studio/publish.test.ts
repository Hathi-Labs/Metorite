import { describe, expect, it } from "vitest";

import {
  codeFilesLine, filesSeenFor, PUBLISH_FILES_UNNAMED, guardedClose, PUBLISH_BUSY, PUBLISH_STALE, PUBLISH_TOOL_REFUSED, PUBLISH_UNKNOWN, getVersionManifest, publishBlock, publishDraft, publishedWords, syncProblems,
} from "./publish";
import { StudioOff } from "./realDoor";

const reply = (status: number, body: unknown): typeof fetch =>
  (async () => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } })) as typeof fetch;
const HASH = "a".repeat(64);

describe("publishDraft", () => {
  it("sends the notes and the hash of the draft that was read", async () => {
    let seen: { url: string; init?: RequestInit } | null = null;
    const f = (async (url: string, init?: RequestInit) => {
      seen = { url, init };
      return new Response(JSON.stringify({ version: { version: 3 }, sync: { objects_created: ["a"], fields_added: [["a", "x"], ["a", "y"]] } }), { status: 201 });
    }) as unknown as typeof fetch;
    const r = await publishDraft("pkg", "  hi  ", HASH, null, f);
    expect(seen!.url).toBe("/api/studio/packages/pkg/versions");
    expect(JSON.parse(String(seen!.init?.body))).toEqual({ notes: "hi", based_on: HASH });
    expect(r).toEqual({ kind: "published", version: 3, created: ["a"], fieldsAdded: 2 });
    expect(publishedWords(r as never)).toBe("Published version 3. Studio added 1 new table and 2 new fields to your organization.");
  });

  // Mutation: count the rows of `fields_edited`, not the fields. This turns red.
  it("counts each field that changed in place one time (S3h)", async () => {
    const sync = { fields_edited: [["a", "x", "label"], ["a", "x", "options"], ["a", "y", "required"], ["bad"]] };
    const r = await publishDraft("p", "", HASH, null, reply(201, { version: { version: 2 }, sync }));
    expect(r).toMatchObject({ fieldsEdited: 2 });
    expect(publishedWords(r as never)).toBe("Published version 2. Studio added no tables or fields. 2 published fields changed in place.");
  });

  it("names what the publish opened, and nothing else has the key (SHARE-2c-2)", async () => {
    const sync = { revealed: [["pay", "hr", "iban"], ["pay", "*", "phone"], ["bad"]], lowered: [["pay", "iban", "restricted", "personal"]] };
    const r = await publishDraft("p", "", HASH, null, reply(201, { version: { version: 2 }, sync }));
    expect(r).toMatchObject({ opened: ["The role «hr» reads the field «iban» in «pay» now.", "Every member who reaches the app reads the field «phone» in «pay» now.", "The field «iban» in «pay» went from restricted to personal."] });
    expect(await publishDraft("p", "", HASH, null, reply(201, { version: { version: 2 }, sync: {} }))).not.toHaveProperty("opened");
    // Task 6900. A plain publish names what other apps can read and copy now. Mutation: no `others` after a publish -> red.
    const gives = { exported: [["pay", "name"], ["pay", "site"], ["odd"]], copied: [["pay", "name"]] };
    expect(await publishDraft("p", "", HASH, null, reply(201, { version: { version: 2 }, sync: gives }))).toMatchObject({ opened: [
      "Other apps can read «name», «site» in «pay», with the access of the person who uses them.",
      "Other apps can keep a copy of «name» in «pay». The owner of such an app can read the copy, and that app can give it to other apps.",
    ] });
    // BRAIN-10g. Mutation: `openedLines` reads no `sent` -> red.
    expect(await publishDraft("p", "", HASH, null, reply(201, { version: { version: 2 }, sync: { sent: [["pay", "name"], ["pay", "site"], ["odd"]] } }))).toMatchObject({ opened: [
      "The text of «name», «site» in each record of «pay» goes to an outside AI service, so that search finds it by meaning."] });
    // Task 6886. Mutation: read no `chat_readers` in `openedLines` -> red.
    const chat = { chat_readers: [["pay", "hr", "iban"], ["pay", "+", "total"], ["bad"]] };
    expect(await publishDraft("p", "", HASH, null, reply(201, { version: { version: 2 }, sync: chat }))).toMatchObject({ opened: [
      "The role «hr» reads the field «iban» in «pay» in the AI chat too now.", "A member with more than one role reads the field «total» in «pay» in the AI chat too now."] });
  });

  it("sends files_based_on with the hash of the files that the member saw (STU-IDE-PUB)", async () => {
    let body: Record<string, unknown> = {};
    const f = (async (_u: string, init?: RequestInit) => {
      body = JSON.parse(String(init?.body));
      return new Response(JSON.stringify({ version: { version: 4 }, sync: {} }), { status: 201 });
    }) as unknown as typeof fetch;
    const FILES = "b".repeat(64);
    await publishDraft("pkg", "", HASH, FILES, f);
    expect(body).toEqual({ notes: "", based_on: HASH, files_based_on: FILES });
    // A draft with no files names none: the store compares with null, and the hash of "{}" would not match.
    await publishDraft("pkg", "", HASH, null, f);
    expect(body).not.toHaveProperty("files_based_on");
  });
  it("says the draft changed on 409 draft_changed", async () => {
    expect(await publishDraft("p", "", HASH, null, reply(409, { detail: { code: "draft_changed", message: "x" } }))).toEqual({ kind: "stale", message: PUBLISH_STALE });
  });
  it("says files_unnamed apart from a moved draft, because a reload cannot help (STU-IDE-PUB)", async () => {
    const r = await publishDraft("p", "", HASH, null, reply(409, { detail: { code: "draft_changed", reason: "files_unnamed" } }));
    expect(r).toEqual({ kind: "failed", message: PUBLISH_FILES_UNNAMED });
    expect(r).not.toEqual({ kind: "stale", message: PUBLISH_STALE });
  });
  it("says a stored tool gets its next version from a build, not a publish", async () => {
    const r = await publishDraft("p", "", HASH, null, reply(409, { detail: { code: "sandbox_tool_publish_refused", message: "x" } }));
    expect(r).toEqual({ kind: "failed", message: PUBLISH_TOOL_REFUSED });
    expect(r).not.toEqual({ kind: "stale", message: PUBLISH_STALE });
    expect(PUBLISH_TOOL_REFUSED).toMatch(/Nothing was published\..*build it again\.$/);
  });
  it("sends an out-of-sync refusal to the Problems", async () => {
    const r = await publishDraft("p", "", HASH, null, reply(409, { detail: { code: "objects_out_of_sync", problems: [{ object: "units", field: "site", message: "Type differs." }] } }));
    expect(r.kind).toBe("problems");
    expect((r as { problems: { path: string }[] }).problems[0].path).toBe("$.objects[units].fields[site]");
  });
  it("sends a 422 to the Problems at its path", async () => {
    const r = await publishDraft("p", "", HASH, null, reply(422, { detail: { message: "bad", errors: [{ path: "$.views[0]", message: "No object." }] } }));
    expect(r).toMatchObject({ kind: "problems", problems: [{ path: "$.views[0]", message: "No object." }] });
    expect((r as { message: string }).message).toMatch(/Nothing was published/);
  });
  it("says busy on 503, and may-have-worked on a network failure", async () => {
    expect(await publishDraft("p", "", HASH, null, reply(503, {}))).toEqual({ kind: "busy", message: PUBLISH_BUSY });
    const down = (async () => { throw new TypeError("x"); }) as unknown as typeof fetch;
    expect(await publishDraft("p", "", HASH, null, down)).toEqual({ kind: "unknown", message: PUBLISH_UNKNOWN });
  });
  it("throws StudioOff on 404", async () => {
    await expect(publishDraft("p", "", HASH, null, reply(404, {}))).rejects.toBeInstanceOf(StudioOff);
  });
  it("reads a 500 as a failure that published nothing", async () => {
    expect((await publishDraft("p", "", HASH, null, reply(500, {}))).kind).toBe("failed");
  });
});

describe("getVersionManifest and syncProblems", () => {
  it("reads the manifest of the version", async () => {
    expect(await getVersionManifest("p", 2, reply(200, { version: { manifest: { id: "a" } } }))).toEqual({ manifest: { id: "a" } });
    const levels = { pay: { iban: "restricted" } };
    expect(await getVersionManifest("p", 2, reply(200, { version: { manifest: { id: "a" } }, levels }))).toEqual({ manifest: { id: "a" }, levels });
  });
  it("fails with words", async () => {
    await expect(getVersionManifest("p", 2, reply(500, {}))).rejects.toThrow(/live version did not load/);
    await expect(getVersionManifest("p", 2, reply(404, {}))).rejects.toBeInstanceOf(StudioOff);
  });
  it("names a record with no field", () => {
    expect(syncProblems({ detail: { problems: [{ object: "u", message: "m" }] } })[0].path).toBe("$.objects[u]");
  });
});

describe("publishBlock", () => {
  const ok = { dirty: false, saving: false, fault: false, errors: 0, undoing: false, hash: HASH };
  it("is open when nothing blocks", () => expect(publishBlock(ok)).toBeNull());
  it("says why it is off", () => {
    expect(publishBlock({ ...ok, dirty: true })).toBe("Save your edits first. Publish sends the saved draft.");
    expect(publishBlock({ ...ok, saving: true })).toMatch(/save is running/);
    expect(publishBlock({ ...ok, undoing: true })).toMatch(/save is running/);
    expect(publishBlock({ ...ok, errors: 2 })).toMatch(/2 errors/);
    expect(publishBlock({ ...ok, fault: true })).toMatch(/does not parse/);
    expect(publishBlock({ ...ok, hash: null })).toMatch(/Reload/);
    expect(publishBlock({ ...ok, filesUnknown: true })).toMatch(/code files/);
  });
});

describe("guardedClose", () => {
  it("ignores Escape and an outside press while a publish runs", () => {
    let closed = 0;
    guardedClose(true, () => { closed++; });
    expect(closed).toBe(0);
    guardedClose(false, () => { closed++; });
    expect(closed).toBe(1);
  });
});

describe("filesSeenFor and codeFilesLine (STU-IDE-PUB)", () => {
  const loaded = { sha: "c".repeat(64), files: { "screens/b.tsx": "x", "listing.json": "{}", "screens/a.tsx": "y" } };
  it("names the hash and the code paths of the read, with no listing.json", () => {
    expect(filesSeenFor(true, "ok", loaded)).toEqual({ known: true, sha: "c".repeat(64), paths: ["screens/a.tsx", "screens/b.tsx"] });
  });
  it("sends no hash for a draft with no files, and never the hash of an empty map", () => {
    expect(filesSeenFor(true, "ok", { sha: null, files: {} })).toEqual({ known: true, sha: null, paths: [] });
  });
  it("is unknown while the read loads or after it failed, and known-empty when the branch is off", () => {
    expect(filesSeenFor(true, "loading", null).known).toBe(false);
    expect(filesSeenFor(true, "failed", null).known).toBe(false);
    expect(filesSeenFor(false, "loading", null)).toEqual({ known: true, sha: null, paths: [] });
    expect(filesSeenFor(true, "off", null)).toEqual({ known: true, sha: null, paths: [] });
  });
  it("names the files in plain words", () => {
    expect(codeFilesLine([])).toBeNull();
    expect(codeFilesLine(["screens/a.tsx"])).toBe("This code file goes live too: screens/a.tsx.");
    expect(codeFilesLine(Array.from({ length: 8 }, (_, i) => `f${i}.ts`))).toMatch(/These 8 code files go live too: f0.ts, .*f5.ts and 2 more\.$/);
    expect(codeFilesLine(["a.ts"])).not.toMatch(/hash|files_based_on/i);
  });
});
