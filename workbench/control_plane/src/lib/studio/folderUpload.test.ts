/**
 * STORE-2 (task 5573): the upload of an app folder. Each refusal of the
 * browser (point 3 of the contract), the desktop files (point 4), the top
 * folder (point 5), each answer of the server (point 6), and the flow: check
 * first, then one create. The zips are made with `fflate`, and each name is
 * synthetic.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ANSWER_WORDS,
  CHECK_WORDS,
  FolderRefusal,
  STORE_FILE_RULE,
  afterSave,
  canSaveFolder,
  checkView,
  MAX_UPLOAD_ENTRIES,
  MAX_UPLOAD_TOTAL_BYTES,
  MAX_UPLOAD_ZIP_BYTES,
  UPLOAD_WORDS,
  checkFolder,
  createFromFolder,
  isDesktopFile,
  onceSave,
  problemLine,
  readAppFolder,
  uploadRefusal,
  type FolderProblem,
} from "./folderUpload";

const APP = JSON.stringify({ id: "stock_room", name: "Stock room" }, null, 2);

async function zipOf(files: Record<string, string | Uint8Array>, level: 0 | 6 = 6): Promise<Uint8Array> {
  const { zipSync, strToU8 } = await import("fflate");
  const tree: Record<string, Uint8Array> = {};
  for (const [name, content] of Object.entries(files)) tree[name] = typeof content === "string" ? strToU8(content) : content;
  return zipSync(tree, { level });
}

/** Replace each run of `from` with `to` (same length) in the bytes: a zip with two entries of one name. */
function rename(zip: Uint8Array, from: string, to: string): Uint8Array {
  const a = new TextEncoder().encode(from);
  const b = new TextEncoder().encode(to);
  const out = zip.slice();
  for (let i = 0; i + a.length <= out.length; i++) {
    if (a.every((byte, k) => out[i + k] === byte)) out.set(b, i);
  }
  return out;
}

/** A zip whose headers declare `fake` bytes for every entry (as Knowledge's test forges one). */
function forgeSize(zip: Uint8Array, fake: number): Uint8Array {
  const out = zip.slice();
  const view = new DataView(out.buffer);
  for (let i = 0; i + 4 < out.length; i++) {
    const sig = view.getUint32(i, true);
    if (sig === 0x02014b50) view.setUint32(i + 24, fake, true);
    if (sig === 0x04034b50) view.setUint32(i + 22, fake, true);
  }
  return out;
}

async function refusal(p: Promise<unknown>): Promise<string> {
  try {
    await p;
  } catch (err) {
    expect(err).toBeInstanceOf(FolderRefusal);
    return (err as Error).message;
  }
  throw new Error("the read did not refuse");
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("readAppFolder: the refusals of the browser (point 3)", () => {
  it("refuses two entries with one name, and names the file", async () => {
    const zip = rename(await zipOf({ "app.json": APP, "bpp.json": APP }), "bpp.json", "app.json");
    expect(await refusal(readAppFolder(zip))).toMatch(/"app\.json" two times/);
  });

  it(`refuses more than ${MAX_UPLOAD_ENTRIES} entries`, async () => {
    const files: Record<string, string> = { "app.json": APP };
    for (let i = 0; i < MAX_UPLOAD_ENTRIES; i++) files[`data/t${i}.json`] = "{}";
    expect(await refusal(readAppFolder(await zipOf(files)))).toBe(UPLOAD_WORDS.tooMany);
  });

  it("takes exactly the most entries", async () => {
    const files: Record<string, string> = { "app.json": APP };
    for (let i = 0; i < MAX_UPLOAD_ENTRIES - 1; i++) files[`data/t${i}.json`] = "{}";
    const out = await readAppFolder(await zipOf(files));
    expect(Object.keys(out.files)).toHaveLength(MAX_UPLOAD_ENTRIES);
  });

  it("refuses a zip over 7 MiB compressed, before it reads an entry", async () => {
    const noise = new Uint8Array(MAX_UPLOAD_ZIP_BYTES + 10);
    for (let i = 0; i < noise.length; i++) noise[i] = (i * 2654435761) >>> 24;
    const zip = await zipOf({ "app.json": APP, "blob.txt": noise }, 0);
    expect(zip.length).toBeGreaterThan(MAX_UPLOAD_ZIP_BYTES);
    expect(await refusal(readAppFolder(zip))).toBe(UPLOAD_WORDS.tooBig);
  });

  it("refuses files over 7 MiB in total once read, from a small zip", async () => {
    const half = MAX_UPLOAD_TOTAL_BYTES / 2;
    const zip = await zipOf({ "app.json": APP, "a.md": "a".repeat(half), "b.md": "b".repeat(half) });
    expect(zip.length).toBeLessThan(1024 * 1024);
    expect(await refusal(readAppFolder(zip))).toBe(UPLOAD_WORDS.totalOver);
  });

  it("refuses an entry whose real size is not its declared size, and names it", async () => {
    const zip = forgeSize(await zipOf({ "app.json": APP }), 10);
    expect(await refusal(readAppFolder(zip))).toMatch(/"app\.json" declares 10 bytes and holds \d+/);
  });

  it("refuses text that is not UTF-8, and names the file", async () => {
    const zip = await zipOf({ "app.json": APP, "pages/Home/index.tsx": new Uint8Array([0x66, 0xff, 0xfe, 0x6f]) });
    expect(await refusal(readAppFolder(zip))).toMatch(/"pages\/Home\/index\.tsx" is not UTF-8 text/);
  });

  it("refuses a zip with no app.json at its root or under one top folder", async () => {
    expect(await refusal(readAppFolder(await zipOf({ "data/stock.json": "{}" })))).toBe(UPLOAD_WORDS.noApp);
    // app.json under a top folder, beside a second top folder: no one common folder.
    expect(await refusal(readAppFolder(await zipOf({ "stock/app.json": APP, "other/x.md": "x" })))).toBe(UPLOAD_WORDS.noApp);
    // app.json one level too deep.
    expect(await refusal(readAppFolder(await zipOf({ "a/b/app.json": APP })))).toBe(UPLOAD_WORDS.noApp);
  });

  it("refuses bytes that are not a zip, and an entry that leaves its folder", async () => {
    expect(await refusal(readAppFolder(new Uint8Array([1, 2, 3, 4])))).toBe(UPLOAD_WORDS.notZip);
    expect(await refusal(readAppFolder(await zipOf({ "app.json": APP, "../evil.md": "x" })))).toMatch(/leaves its folder/);
  });

  // Review F2: a local header that names another entry than the central list. The zip of the verifier,
  // with synthetic names: app.json, data/part.json and notes.txt.
  it("refuses a zip whose local headers do not agree with its own list, and names the file", async () => {
    const bad = Uint8Array.from(Buffer.from(
      "UEsDBBQAAAAIAC5GiF3QAiX7EwAAABUAAAAIAAAAYXBwLmpzb26rVspMUbJSKlDSUcpLzE0FM2sBWFhYWBQAAAAIAC5GiF1Dv6ajBAAAAAIAAAAOAAAAZGF0YS9wYXJ0Lmpzb26rrgUAUEsDBBQAAAAIAC5GiF2GphA2BwAAAAUAAAAJAAAAbm90ZXMudHh0y0jNyckHAFBLAQIUAxQAAAAIAC5GiF3QAiX7EwAAABUAAAAIAAAAAAAAAAAAAACAAQAAAABhcHAuanNvblBLAQIUAxQAAAAIAC5GiF1Dv6ajBAAAAAIAAAAOAAAAAAAAAAAAAACAATkAAABkYXRhL3BhcnQuanNvblBLAQIUAxQAAAAIAC5GiF2GphA2BwAAAAUAAAAJAAAAAAAAAAAAAACAAWkAAABub3Rlcy50eHRQSwUGAAAAAAMAAwCpAAAAlwAAAAAA",
      "base64",
    ));
    const message = await refusal(readAppFolder(bad, "badlocal.zip"));
    expect(message).toContain("does not agree with its own list");
    expect(message).toContain('"data/part.json"');
    expect(message).toContain("Nothing was sent.");
  });

  it("sends nothing to the server when it refuses", async () => {
    const spy = vi.fn();
    vi.stubGlobal("fetch", spy);
    await refusal(readAppFolder(await zipOf({ "data/stock.json": "{}" })));
    expect(spy).not.toHaveBeenCalled();
  });
});

describe("readAppFolder: desktop files and the top folder (points 4 and 5)", () => {
  it("drops the desktop files, lists each one, and drops nothing else", async () => {
    const zip = await zipOf({
      "app.json": APP,
      "__MACOSX/._app.json": "mac",
      ".DS_Store": "ds",
      "pages/Thumbs.db": "thumbs",
      "data/desktop.ini": "ini",
      "notes/._draft.md": "kept",
      "AGENTS.md": "# Rules",
    });
    const out = await readAppFolder(zip);
    expect(out.dropped.sort()).toEqual([".DS_Store", "__MACOSX/._app.json", "data/desktop.ini", "pages/Thumbs.db"]);
    expect(Object.keys(out.files).sort()).toEqual(["AGENTS.md", "app.json", "notes/._draft.md"]);
    expect(out.stripped).toBeNull();
  });

  it("takes away one common top folder that holds app.json", async () => {
    const zip = await zipOf({
      "stock-room/app.json": APP,
      "stock-room/pages/Home/index.tsx": "export default 1;",
      "__MACOSX/stock-room/._app.json": "mac",
    });
    const out = await readAppFolder(zip, "stock-room.zip");
    expect(out.stripped).toBe("stock-room");
    expect(Object.keys(out.files).sort()).toEqual(["app.json", "pages/Home/index.tsx"]);
    expect(out.dropped).toEqual(["__MACOSX/stock-room/._app.json"]);
    expect(out.suggestedName).toBe("Stock room");
  });

  it("keeps the paths when app.json is at the root, and reads the name of the app", async () => {
    const out = await readAppFolder(await zipOf({ "app.json": APP, "data/stock.json": "{}" }));
    expect(out.files["data/stock.json"]).toBe("{}");
    expect(out.suggestedName).toBe("Stock room");
  });

  it("names the app after the file when app.json has no name", async () => {
    const out = await readAppFolder(await zipOf({ "app.json": "{}" }), "parts-list.zip");
    expect(out.suggestedName).toBe("parts-list");
  });

  it("knows the desktop files by name", () => {
    expect(isDesktopFile("a/__MACOSX/x")).toBe(true);
    expect(isDesktopFile("a/desktop.ini")).toBe(true);
    expect(isDesktopFile("a/._x")).toBe(false);
  });
});

describe("the answers of the server (point 6)", () => {
  it("gives each status and code its own words", () => {
    expect(uploadRefusal(404, { detail: "Not Found" })).toEqual({ kind: "off", message: ANSWER_WORDS.off });
    expect(uploadRefusal(413, { detail: { code: "body_too_large" } }).kind).toBe("too-large");
    const placed = uploadRefusal(422, { detail: { message: "x", errors: [{ file: "app.json", line: 3, path: "$.id", message: "id is bad" }] } });
    expect(placed.kind).toBe("problems");
    expect(placed.kind === "problems" && placed.problems.map(problemLine)).toEqual(["app.json, line 3: id is bad"]);
    const limit = uploadRefusal(422, { detail: { code: "files_limit", message: "Too many files.", errors: [] } });
    expect(limit.kind === "problems" && limit.problems.map(problemLine)).toEqual(["Too many files."]);
    const clash = uploadRefusal(409, { detail: { code: "path_collision", path: "screens/x.tsx", message: "m" } });
    expect(clash).toMatchObject({ kind: "path-collision", path: "screens/x.tsx" });
    expect(clash.message).toMatch(/"screens\/x\.tsx" has no place/);
    expect(uploadRefusal(409, { detail: { code: "module_read_only" } }).message).toMatch(/logic\//);
    expect(uploadRefusal(409, { detail: { code: "package_exists", package_id: "p-1" } })).toMatchObject({
      kind: "package-exists", packageId: "p-1",
    });
    expect(uploadRefusal(409, { detail: { code: "package_limit" } }).kind).toBe("package-limit");
    expect(uploadRefusal(403, { detail: { code: "code_off" } }).message).toBe(ANSWER_WORDS.codeOff);
    expect(uploadRefusal(403, { detail: { code: "code_paused" } }).message).toBe(ANSWER_WORDS.codePaused);
    expect(uploadRefusal(500, null).kind).toBe("failed");
  });

  it("each kind has words of its own", () => {
    const words = [ANSWER_WORDS.off, ANSWER_WORDS.tooLarge, ANSWER_WORDS.problems, ANSWER_WORDS.moduleReadOnly,
      ANSWER_WORDS.packageExists, ANSWER_WORDS.packageLimit, ANSWER_WORDS.codeOff, ANSWER_WORDS.codePaused,
      ANSWER_WORDS.network, ANSWER_WORDS.failed, ANSWER_WORDS.pathCollision("x")];
    expect(new Set(words).size).toBe(words.length);
  });

  it("says when the network fails, for the check and for the save", async () => {
    const down = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    }) as unknown as typeof fetch;
    expect(await checkFolder({ "app.json": APP }, down)).toEqual({ ok: false, refusal: { kind: "network", message: ANSWER_WORDS.network } });
    expect(await createFromFolder("Stock room", { "app.json": APP }, down)).toMatchObject({ ok: false, refusal: { kind: "network" } });
  });
});

function answer(status: number, body: unknown) {
  return { status, json: async () => body } as Response;
}

describe("check first, then one create", () => {
  it("checks the whole folder and reads its problems, other paths and record actions", async () => {
    const calls: Array<{ url: string; body: unknown }> = [];
    const f = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, body: JSON.parse(String(init?.body)) });
      return answer(200, {
        ok: false,
        problems: [{ file: "pages/Home/home.page.json", line: 4, path: "$.pages[0]", message: "a block has no type" }],
        other_paths: ["notes.txt"],
        record_actions: { added: ["stock.create"], skipped: [] },
      });
    }) as unknown as typeof fetch;
    const files = { "app.json": APP, "notes.txt": "n" };
    const out = await checkFolder(files, f);
    expect(calls).toEqual([{ url: "/api/studio/folder/check", body: { files } }]);
    expect(out.ok && out.check).toEqual({
      ok: false,
      problems: [{ file: "pages/Home/home.page.json", line: 4, path: "$.pages[0]", message: "a block has no type", code: undefined }],
      otherPaths: ["notes.txt"],
      recordActions: { added: ["stock.create"], skipped: [] },
    });
    expect(out.ok && out.check.problems.map(problemLine)).toEqual(["pages/Home/home.page.json, line 4: a block has no type"]);
  });

  it("a 404 of the check is the off answer, so the dialog hides the upload", async () => {
    const f = vi.fn(async () => answer(404, { detail: "Not Found" })) as unknown as typeof fetch;
    expect(await checkFolder({ "app.json": APP }, f)).toEqual({ ok: false, refusal: { kind: "off", message: ANSWER_WORDS.off } });
  });

  it("creates with the name and the whole folder, and answers the new id", async () => {
    const f = vi.fn(async (_url: string, _init?: RequestInit) => answer(201, { package_id: "pkg-9", tree_sha: "t", record_actions: {} }));
    const files = { "app.json": APP };
    expect(await createFromFolder("Stock room", files, f as unknown as typeof fetch)).toEqual({ ok: true, packageId: "pkg-9" });
    expect(f.mock.calls[0][0]).toBe("/api/studio/packages/tree");
    expect(JSON.parse(String(f.mock.calls[0][1]?.body))).toEqual({ name: "Stock room", files });
  });

  it("a double save sends one create (M3)", async () => {
    let release: (v: Response) => void = () => {};
    const f = vi.fn(() => new Promise<Response>((r) => { release = r; }));
    const save = onceSave((name: string) => createFromFolder(name, { "app.json": APP }, f as unknown as typeof fetch));
    const a = save("Stock room");
    const b = save("Stock room");
    release(answer(201, { package_id: "pkg-1" }));
    expect(await a).toEqual({ ok: true, packageId: "pkg-1" });
    expect(await b).toEqual({ ok: true, packageId: "pkg-1" });
    expect(await save("Stock room")).toEqual({ ok: true, packageId: "pkg-1" });
    expect(f).toHaveBeenCalledTimes(1);
  });

  it("a refused save may go again", async () => {
    const f = vi.fn(async () => answer(409, { detail: { code: "package_limit" } }));
    const save = onceSave((name: string) => createFromFolder(name, { "app.json": APP }, f as unknown as typeof fetch));
    expect((await save("A")).ok).toBe(false);
    expect((await save("A")).ok).toBe(false);
    expect(f).toHaveBeenCalledTimes(2);
  });

  it("reads a real zip, then checks the same files that it read (no partial map)", async () => {
    const zip = await zipOf({ "stock-room/app.json": APP, "stock-room/data/stock.json": "{}", ".DS_Store": "x" });
    // .DS_Store at the root is a desktop file, so the top folder still holds every file.
    const folder = await readAppFolder(zip);
    const f = vi.fn(async (_url: string, _init?: RequestInit) => answer(200, { ok: true, problems: [], other_paths: [], record_actions: { added: [], skipped: [] } }));
    const out = await checkFolder(folder.files, f as unknown as typeof fetch);
    expect(out.ok && out.check.ok).toBe(true);
    expect(JSON.parse(String(f.mock.calls[0][1]?.body))).toEqual({ files: { "app.json": APP, "data/stock.json": "{}" } });
  });
});

// Review F1: a good folder with README.md. The store refuses each other path that is not a .ts or a
// .tsx file, with one sentence and no file. So the words name the files, and never say Studio keeps them.
describe("the words of a check (review F1)", () => {
  const failed = (otherPaths: string[], problems: FolderProblem[] = [{ file: null, line: null, path: "$.files", message: STORE_FILE_RULE }]) => ({
    ok: false, problems, otherPaths, recordActions: { added: [], skipped: [] },
  });

  it("names each file that an app folder cannot hold, and drops the sentence that names none", () => {
    const view = checkView(failed(["README.md", "lib/util.ts", "notes.txt"]));
    expect(view.notApp).toEqual(["README.md", "notes.txt"]);
    expect(view.problems).toEqual([]);
    expect(view.kept).toEqual([]);
    expect(view.wholeKit).toBe(false);
  });

  it("never says Studio keeps a file when the check failed", () => {
    expect(checkView(failed(["lib/util.ts"], [{ file: "app.json", line: 2, path: "$", message: "bad" }])).kept).toEqual([]);
  });

  it("keeps each other problem, and the sentence when it names no file of the list", () => {
    const other = { file: "data/part.json", line: 3, path: "$.fields", message: "fields is a list." };
    const view = checkView(failed(["notes.txt"], [other, { file: null, line: null, path: "$.files", message: STORE_FILE_RULE }]));
    expect(view.problems).toEqual(["data/part.json, line 3: fields is a list."]);
    expect(checkView(failed([])).problems).toEqual([STORE_FILE_RULE]);
  });

  it("names the files that Studio keeps only after a passed check", () => {
    const view = checkView({ ok: true, problems: [], otherPaths: ["lib/util.ts"], recordActions: { added: [], skipped: [] } });
    expect(view.kept).toEqual(["lib/util.ts"]);
    expect(view.notApp).toEqual([]);
  });

  it("tells a member who zipped the whole kit folder what to zip", () => {
    const view = checkView(failed(["CLAUDE.md", "SHA256SUMS", "package.json", "schemas/app.schema.json", "types/cc.d.ts"]));
    expect(view.wholeKit).toBe(true);
    expect(view.notApp).toEqual(["CLAUDE.md", "SHA256SUMS", "package.json", "schemas/app.schema.json"]);
    expect(CHECK_WORDS.wholeKit).toContain("app.json");
  });

  it("the step text says what to put in the zip and what to leave out", () => {
    for (const w of ["app.json", "data/", "pages/", "workflows/", "README.md", "package.json", "kit"]) expect(UPLOAD_WORDS.step).toContain(w);
  });
});

// Review F4 and F5: the answer of a save.
describe("the answer of a save (review F4 and F5)", () => {
  const folder = { files: { "app.json": APP }, dropped: [], stripped: null, suggestedName: "Stock room" };
  const checked = { at: "checked" as const, file: "s.zip", folder, check: { ok: true, problems: [], otherPaths: [], recordActions: { added: [], skipped: [] } } };

  it("opens no page when the panel is gone or a newer zip was chosen", () => {
    expect(afterSave({ ok: true, packageId: "pkg-1" }, false)).toEqual({ open: null, error: null });
    expect(afterSave({ ok: false, refusal: { kind: "network", message: ANSWER_WORDS.network } }, false)).toEqual({ open: null, error: null });
    expect(afterSave({ ok: true, packageId: "pkg-1" }, true)).toEqual({ open: "pkg-1", error: null });
  });

  it("a failed save is an error beside the checked folder, so Save may run again", async () => {
    const refusalAnswer = { kind: "network" as const, message: ANSWER_WORDS.network };
    expect(afterSave({ ok: false, refusal: refusalAnswer }, true)).toEqual({ open: null, error: refusalAnswer });
    // The state stays checked, so the name field stays and Save is on once the save ends.
    expect(canSaveFolder(checked, "Stock room", false)).toBe(true);
    expect(canSaveFolder(checked, "Stock room", true)).toBe(false);
    expect(canSaveFolder(checked, "  ", false)).toBe(false);
    // The network drops once, then the server answers: the second press sends a second request.
    let n = 0;
    const f = vi.fn(async () => {
      if (++n === 1) throw new TypeError("network");
      return answer(201, { package_id: "pkg-2" });
    });
    const save = onceSave((name: string) => createFromFolder(name, { "app.json": APP }, f as unknown as typeof fetch));
    expect(await save("Stock room")).toEqual({ ok: false, refusal: refusalAnswer });
    expect(await save("Stock room")).toEqual({ ok: true, packageId: "pkg-2" });
    expect(f).toHaveBeenCalledTimes(2);
  });

  it("a retry after the server made the draft leads to that draft, not a second one", async () => {
    const f = vi.fn(async () => answer(409, { detail: { code: "package_exists", package_id: "pkg-1" } }));
    const made = await createFromFolder("Stock room", { "app.json": APP }, f as unknown as typeof fetch);
    const next = afterSave(made, true);
    expect(next.open).toBeNull();
    expect(next.error).toEqual({ kind: "package-exists", message: ANSWER_WORDS.packageExists, packageId: "pkg-1" });
  });
});
