/**
 * The draft files of the Studio IDE (G8c): the map edits, the path rules, the two calls and the
 * words of each refusal.
 *
 * Mutation 1: send no `based_on` in `saveFiles`. "sends the hash that the read gave" turns red.
 * Mutation 2: send `based_on` for a draft with no files. "sends no based_on for a draft with no files" turns red.
 * Mutation 3: map a 409 to "saved". "409 draft_changed" turns red.
 * Mutation 4: drop the `safeSentence` call in the 422 branch. "never shows file text" turns red.
 * Mutation 5: show the branch for a member who may not write and has no files. "the Files branch rule" turns red.
 * Mutation 6 (G16c-2): send the check with another verb or path. "sendScreenCheck PUTs one body" turns red.
 */
import { describe, expect, it, vi } from "vitest";

import { STUDIO_CODE_ERRORS } from "./codeErrors";
import {
  FILES_BIG, FILES_CHANGED, FILE_EXISTS, FILE_MISSING, MODULE_READ_ONLY_LINE, addFile, moduleEntries, deleteFile, filesBranchShown, limitRefusal,
  loadFiles, readOnlyLine, renameFile, safeSentence, saveFiles, sendScreenCheck, setText, sortedPaths, type LoadedFiles,
} from "./draftFiles";
import { MODULE_PATH_TEXT } from "./filePaths";
import { filesBytes } from "./filesSize";

const PKG = "11111111-2222-3333-4444-555555555555";
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const loaded = (over: Partial<LoadedFiles> = {}): LoadedFiles => ({ files: {}, sha: null, writable: true, refusal: null, ...over });

describe("the map edits", () => {
  it("adds an empty file at a good path, and trims the path", () => {
    const r = addFile({}, "  screens/Scan.tsx ");
    expect(r).toEqual({ ok: true, files: { "screens/Scan.tsx": "" } });
  });
  it("refuses a bad path with the sentence of the server", () => {
    expect(addFile({}, "screens/App.js")).toEqual({ ok: false, message: "Each file is a .ts or a .tsx file with a name." });
    expect(addFile({}, "../App.ts")).toEqual({ ok: false, message: "A path holds an empty, a . or a .. part." });
    expect(addFile({}, "")).toEqual({ ok: false, message: "Each path must be text that is not empty." });
  });
  it("refuses a path that is there, and a case twin", () => {
    expect(addFile({ "a.ts": "" }, "a.ts")).toEqual({ ok: false, message: FILE_EXISTS });
    expect(addFile({ "a.ts": "" }, "A.ts")).toEqual({ ok: false, message: "Two paths differ only in case. Rename one of them." });
  });
  it("renames a file with its text, keeps the order, and refuses a clash", () => {
    const files = { "a.ts": "A", "b.ts": "B", "c.ts": "C" };
    const r = renameFile(files, "b.ts", "lib/b2.ts");
    expect(r).toEqual({ ok: true, files: { "a.ts": "A", "lib/b2.ts": "B", "c.ts": "C" } });
    expect(Object.keys((r as { files: object }).files)).toEqual(["a.ts", "lib/b2.ts", "c.ts"]);
    expect(renameFile(files, "b.ts", "c.ts")).toEqual({ ok: false, message: FILE_EXISTS });
    expect(renameFile(files, "zz.ts", "y.ts")).toEqual({ ok: false, message: FILE_MISSING });
    expect(renameFile(files, "b.ts", "b.ts")).toEqual({ ok: true, files });
    expect(renameFile(files, "b.ts", "c.ts/x.ts")).toEqual({ ok: false, message: "A file and a folder have the same name. Rename one of them." });
  });
  it("deletes a file, and says when it is not there", () => {
    expect(deleteFile({ "a.ts": "A", "b.ts": "B" }, "a.ts")).toEqual({ ok: true, files: { "b.ts": "B" } });
    expect(deleteFile({}, "a.ts")).toEqual({ ok: false, message: FILE_MISSING });
  });
  it("sets the text of a file, and never makes a file", () => {
    expect(setText({ "a.ts": "" }, "a.ts", "x")).toEqual({ ok: true, files: { "a.ts": "x" } });
    expect(setText({}, "a.ts", "x")).toEqual({ ok: false, message: FILE_MISSING });
  });
  it("refuses the 2,001st file and a text over 5 MiB, with the limit sentence", () => {
    const most: Record<string, string> = {};
    for (let i = 0; i < 2000; i++) most[`f${i}.ts`] = "";
    expect(addFile(most, "extra.ts")).toEqual({ ok: false, message: STUDIO_CODE_ERRORS.limit_exceeded });
    expect(setText({ "a.ts": "" }, "a.ts", "x".repeat(5242880))).toEqual({ ok: false, message: STUDIO_CODE_ERRORS.limit_exceeded });
    expect(limitRefusal({ "a.ts": "x".repeat(100) })).toBeNull();
  });
  it("counts the bytes as the server counts them", () => {
    // json.dumps({"a.ts": "é"}, ensure_ascii=False) is `{"a.ts": "é"}`: 14 bytes (é takes two).
    expect(filesBytes({ "a.ts": "é" })).toBe(14);
    expect(filesBytes({})).toBe(2);
    // Two pairs: `{"a": "1", "b": "2"}` is 20 bytes.
    expect(filesBytes({ a: "1", b: "2" })).toBe(20);
    // json.dumps escapes the quote, the backslash, the newline and a control character, and not U+2028: 25 bytes.
    expect(filesBytes({ a: 'x\n\u2028"\\\u0001' })).toBe(25);
  });
  it("sorts the paths", () => {
    expect(sortedPaths({ "b.ts": "", "a/z.ts": "", "a.ts": "" })).toEqual(["a.ts", "a/z.ts", "b.ts"]);
  });
});

describe("the Files branch rule", () => {
  it("shows only when the draft has files, or the member may write", () => {
    expect(filesBranchShown(null)).toBe(false);
    expect(filesBranchShown(loaded({ files: {}, writable: false, refusal: "code_off" }))).toBe(false);
    expect(filesBranchShown(loaded({ files: { "a.ts": "" }, writable: false, refusal: "code_off" }))).toBe(true);
    expect(filesBranchShown(loaded({ files: {}, writable: true }))).toBe(true);
    // writable alone is not enough: the refusal decides too.
    expect(filesBranchShown(loaded({ files: {}, writable: true, refusal: "code_paused" }))).toBe(false);
  });
  it("says the refusal in one plain sentence", () => {
    expect(readOnlyLine("code_off")).toBe(STUDIO_CODE_ERRORS.code_off);
    expect(readOnlyLine("code_paused")).toBe(STUDIO_CODE_ERRORS.code_paused);
    expect(readOnlyLine(null)).toBeNull();
  });
});

describe("loadFiles", () => {
  it("reads the files, the hash, writable and the refusal", async () => {
    const fetchImpl = vi.fn(async () => json(200, { files: { "a.ts": "x", "b.ts": 5 }, draft_files_sha256: "h1", writable: false, refusal: "code_paused" }));
    const r = await loadFiles(PKG, fetchImpl as unknown as typeof fetch);
    expect(fetchImpl).toHaveBeenCalledWith(`/api/studio/packages/${PKG}/files`);
    expect(r).toEqual({ kind: "ok", loaded: { files: { "a.ts": "x" }, sha: "h1", writable: false, refusal: "code_paused" } });
  });
  it("answers off for a 404, and failed for a 500 or a lost network", async () => {
    expect(await loadFiles(PKG, (async () => json(404, {})) as unknown as typeof fetch)).toEqual({ kind: "off" });
    expect((await loadFiles(PKG, (async () => json(500, {})) as unknown as typeof fetch)).kind).toBe("failed");
    expect((await loadFiles(PKG, (async () => { throw new Error("net"); }) as unknown as typeof fetch)).kind).toBe("failed");
  });
});

describe("sendScreenCheck (G16c-2)", () => {
  it("sendScreenCheck PUTs one body to /files/check, and names each answer", async () => {
    const fetchImpl = vi.fn(async (..._a: unknown[]) => json(200, { ok: true }));
    const body = { based_on: "a".repeat(64), entry: "screens/A.tsx", compiler: "c1", runtime: null, ok: true, errors: [] };
    expect(await sendScreenCheck(PKG, body, fetchImpl as unknown as typeof fetch)).toBe("stored");
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    const [url, init] = fetchImpl.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`/api/studio/packages/${PKG}/files/check`);
    expect(init.method).toBe("PUT");
    expect(JSON.parse(String(init.body))).toEqual(body);
    const answer = async (status: number) => sendScreenCheck(PKG, body, (async () => json(status, {})) as unknown as typeof fetch);
    expect(await answer(403)).toBe("refused");
    expect(await answer(409)).toBe("stale");
    expect(await answer(422)).toBe("invalid");
    expect(await answer(404)).toBe("off");
    expect(await answer(503)).toBe("failed");
    expect(await sendScreenCheck(PKG, body, (async () => { throw new Error("net"); }) as unknown as typeof fetch)).toBe("failed");
  });
});

describe("saveFiles", () => {
  const call = (res: Response) => {
    const fetchImpl = vi.fn(async (..._a: unknown[]) => res);
    return { fetchImpl, run: (files: Record<string, string>, basedOn: string | null) => saveFiles(PKG, files, basedOn, fetchImpl as unknown as typeof fetch) };
  };
  it("sends the hash that the read gave, and the whole map, in one PUT", async () => {
    const c = call(json(200, { files: { "a.ts": "x" }, draft_files_sha256: "h2", writable: true, refusal: null }));
    const r = await c.run({ "a.ts": "x" }, "h1 /&");
    expect(c.fetchImpl).toHaveBeenCalledTimes(1);
    const [url, init] = c.fetchImpl.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`/api/studio/packages/${PKG}/files?based_on=${encodeURIComponent("h1 /&")}`);
    expect(init.method).toBe("PUT");
    expect(init.body).toBe(JSON.stringify({ "a.ts": "x" }));
    expect(r).toEqual({ kind: "saved", loaded: { files: { "a.ts": "x" }, sha: "h2", writable: true, refusal: null } });
  });
  it("sends no based_on for a draft with no files", async () => {
    const c = call(json(200, { files: { "a.ts": "" }, draft_files_sha256: "h", writable: true, refusal: null }));
    await c.run({ "a.ts": "" }, null);
    expect((c.fetchImpl.mock.calls[0] as [string])[0]).toBe(`/api/studio/packages/${PKG}/files`);
  });
  it("sends an empty map for a clear", async () => {
    const c = call(json(200, { files: {}, draft_files_sha256: null, writable: false, refusal: "code_off" }));
    const r = await c.run({}, "h1");
    expect((c.fetchImpl.mock.calls[0] as [string, RequestInit])[1].body).toBe("{}");
    expect(r).toMatchObject({ kind: "saved", loaded: { files: {}, sha: null } });
  });
  it("403 code_off and code_paused say the sentence of the code", async () => {
    expect(await call(json(403, { detail: { code: "code_off", message: "x" } })).run({ "a.ts": "" }, null))
      .toEqual({ kind: "refused", code: "code_off", message: STUDIO_CODE_ERRORS.code_off });
    expect(await call(json(403, { detail: { code: "code_paused" } })).run({ "a.ts": "" }, null))
      .toEqual({ kind: "refused", code: "code_paused", message: STUDIO_CODE_ERRORS.code_paused });
  });
  it("409 draft_changed is stale, with the plain sentence", async () => {
    expect(await call(json(409, { detail: { code: "draft_changed", message: "x" } })).run({ "a.ts": "" }, "h"))
      .toEqual({ kind: "stale", message: FILES_CHANGED });
    expect(FILES_CHANGED).toContain("your edit was not saved");
  });
  it("422 shows the server sentence", async () => {
    const sentence = "Each file is a .ts or a .tsx file with a name.";
    const r = await call(json(422, { detail: { message: "The files are not valid.", errors: [{ path: "$.files", message: sentence }] } })).run({ "a.ts": "" }, null);
    expect(r).toEqual({ kind: "invalid", message: sentence });
    const limit = await call(json(422, { detail: { code: "limit_exceeded", message: STUDIO_CODE_ERRORS.limit_exceeded, errors: [] } })).run({ "a.ts": "" }, null);
    expect(limit).toEqual({ kind: "invalid", message: STUDIO_CODE_ERRORS.limit_exceeded });
  });
  it("422 never shows file text, a key shape or a path", async () => {
    const secret = ["sk", "live", "abcdefghijklmnop0123456789"].join("-");
    const files = { "lib/very-long-name.ts": `const k = "${secret}";` };
    const echo = await call(json(422, { detail: { errors: [{ path: "$.files", message: `Found ${secret} in lib/very-long-name.ts` }] } })).run(files, null);
    expect(echo.kind).toBe("invalid");
    const said = (echo as { message: string }).message;
    expect(said).not.toContain(secret);
    expect(said).not.toContain("very-long-name");
    // The real sentence of the server holds neither, and it passes through.
    const real = "A file or its path holds text with the shape of a key or a token. Remove it, and keep the secret in a connection.";
    expect(await call(json(422, { detail: { errors: [{ path: "$.files", message: real }] } })).run(files, null)).toEqual({ kind: "invalid", message: real });
  });
  it("413, 503, a 500 and a lost network keep the edit and say so", async () => {
    expect(await call(json(413, {})).run({ "a.ts": "" }, null)).toEqual({ kind: "failed", message: FILES_BIG });
    expect((await call(json(503, {})).run({ "a.ts": "" }, null)).kind).toBe("failed");
    expect((await call(json(500, {})).run({ "a.ts": "" }, null)).kind).toBe("failed");
    const lost = await saveFiles(PKG, { "a.ts": "" }, null, (async () => { throw new Error("net"); }) as unknown as typeof fetch);
    expect(lost.kind).toBe("failed");
  });
  it("404 is off", async () => {
    expect(await call(json(404, {})).run({ "a.ts": "" }, null)).toEqual({ kind: "off" });
  });
});

describe("safeSentence", () => {
  it("keeps a plain sentence and replaces an echo", () => {
    expect(safeSentence("A path is relative.", { "a.ts": "hello world" })).toBe("A path is relative.");
    expect(safeSentence("It has hello world in it", { "a.ts": "hello world" })).not.toContain("hello world");
    expect(safeSentence(null, {})).toContain("Studio refused");
  });
});

describe("a module is read only (CE-3a)", () => {
  const MOD = { "modules/count/main.py": "print(1)\n", "modules/count/tool.json": "{}" };
  const files = { "a.ts": "A", ...MOD };
  it("refuses an edit, a delete, a rename and an add of a module file", () => {
    expect(setText(files, "modules/count/main.py", "x")).toEqual({ ok: false, message: MODULE_READ_ONLY_LINE });
    expect(deleteFile(files, "modules/count/main.py")).toEqual({ ok: false, message: MODULE_READ_ONLY_LINE });
    expect(renameFile(files, "modules/count/main.py", "lib/main.ts")).toEqual({ ok: false, message: MODULE_READ_ONLY_LINE });
    expect(renameFile(files, "a.ts", "modules/count/smoke.json")).toEqual({ ok: false, message: MODULE_READ_ONLY_LINE });
    expect(addFile(files, "modules/other/main.py")).toEqual({ ok: false, message: MODULE_READ_ONLY_LINE });
  });
  it("refuses a TS file under modules/ with the module sentence", () => {
    expect(addFile(files, "modules/count/helper.ts")).toEqual({ ok: false, message: MODULE_PATH_TEXT });
  });
  it("keeps an edit of a TS file beside a module", () => {
    expect(setText(files, "a.ts", "AA")).toEqual({ ok: true, files: { ...files, "a.ts": "AA" } });
    expect(moduleEntries(files)).toEqual(MOD);
  });
  it("a 409 module_read_only is its own result with the server sentence, not stale", async () => {
    const said = "A save must keep each file under modules/<name>/ as it is. Nothing was saved.";
    const fetchImpl = vi.fn(async () => json(409, { detail: { code: "module_read_only", message: said } }));
    const r = await saveFiles(PKG, { "a.ts": "AA" }, "h1", fetchImpl as unknown as typeof fetch);
    expect(r).toEqual({ kind: "module_read_only", message: said });
    const stale = vi.fn(async () => json(409, { detail: { code: "draft_changed", message: "x" } }));
    expect(await saveFiles(PKG, { "a.ts": "AA" }, "h1", stale as unknown as typeof fetch)).toEqual({ kind: "stale", message: FILES_CHANGED });
  });
});
