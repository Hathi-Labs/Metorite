/**
 * STU-CF-R2 fence: an old answer of the draft files changes nothing (verifier finding F3).
 *
 * Mutation 1: drop the `land()` check in `refresh`. "a slow read from before a save" turns red.
 * Mutation 2: drop the second `order.firm()` of `commit`. "a read that started during the save" turns red.
 * Mutation 3: let `quiet` take an older number. "of two quiet reads" turns red.
 * Mutation 4: drop `readingStep` in `read`. "a retry says loading again" turns red.
 * Mutation 5: send `null` as the `based_on` of a save. "the same requests as main" turns red.
 * Mutation 6: drop the read after a 409 in `commit`. "the same requests as main" turns red.
 * Mutation 7: wire the hook to another read or save. "the hook wires the two calls of main" turns red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { loadFiles, saveFiles, type FilesMap, type LoadResult, type SaveFilesResult } from "./draftFiles";
import { createFilesIo, createReadOrder } from "./draftFilesIo";
import {
  FILES_START, addStep, loadFailedStep, loadedStep, savedStep, savingStep, shownFiles, typeStep, type FilesNotice, type FilesState,
} from "./draftFilesState";

const loaded = (text: string, sha: string): LoadResult => ({
  kind: "ok", loaded: { files: { "a.ts": text }, sha, writable: true, refusal: null },
});

/** A call that the test answers by hand, in any order. */
function later<T>() {
  const waiting: ((v: T) => void)[] = [];
  return { call: () => new Promise<T>((done) => { waiting.push(done); }), answer: (i: number, v: T) => { waiting[i](v); } };
}

function rig() {
  const reads = later<LoadResult>();
  const saves = later<SaveFilesResult>();
  let state: FilesState = FILES_START;
  const sent: (string | null)[] = [];
  const own: string[] = [];
  const io = createFilesIo({
    load: reads.call,
    save: (_files, basedOn) => { sent.push(basedOn); return saves.call(); },
    get: () => state,
    put: (next) => { state = next; },
    alive: () => true,
    saved: (_was, now) => { own.push(now["a.ts"]); },
  });
  const first = async () => { const p = io.read(null); reads.answer(0, loaded("old", "h1")); await p; };
  const type = (text: string) => { state = typeStep(state, "a.ts", text); };
  return { io, reads, saves, sent, own, first, type, text: () => shownFiles(state)["a.ts"], state: () => state };
}

const savedAs = (text: string, sha: string): SaveFilesResult => ({ kind: "saved", loaded: { files: { "a.ts": text }, sha, writable: true, refusal: null } });

describe("the order of the reads and the saves", () => {
  it("a slow read from before a save lands after it and changes nothing", async () => {
    const r = rig();
    await r.first();
    const slow = r.io.refresh();
    r.type("new");
    const save = r.io.commit();
    r.saves.answer(0, savedAs("new", "h2"));
    await save;
    r.reads.answer(1, loaded("old", "h1"));
    expect(await slow).toBeNull();
    expect(r.text()).toBe("new");
    expect(r.state().loaded?.sha).toBe("h2");
    expect(r.own).toEqual(["new"]);
    // The next save is based on the saved hash, so the server does not refuse it.
    r.type("newer");
    void r.io.commit();
    expect(r.sent).toEqual(["h1", "h2"]);
  });

  it("a read that started during the save is old too", async () => {
    const r = rig();
    await r.first();
    r.type("new");
    const save = r.io.commit();
    const during = r.io.refresh();
    r.saves.answer(0, savedAs("new", "h2"));
    await save;
    r.reads.answer(1, loaded("old", "h1"));
    expect(await during).toBeNull();
    expect(r.text()).toBe("new");
  });

  it("of two quiet reads, the older one that lands last changes nothing", async () => {
    const r = rig();
    await r.first();
    const one = r.io.refresh();
    const two = r.io.refresh();
    r.reads.answer(2, loaded("two", "h3"));
    await two;
    r.reads.answer(1, loaded("one", "h2"));
    expect(await one).toBeNull();
    expect(r.text()).toBe("two");
  });

  it("a read that the member asked for wins over a quiet read, in each order", async () => {
    const r = rig();
    await r.first();
    r.type("mine");
    const firm = r.io.read(null);
    const quiet = r.io.refresh();
    r.reads.answer(2, loaded("quiet", "h2"));
    await quiet;
    r.reads.answer(1, loaded("stored", "h2"));
    await firm;
    // Reload drops the edit.
    expect(r.text()).toBe("stored");
    expect(r.state().edit).toBeNull();
  });

  it("a retry says loading again until the answer", async () => {
    const r = rig();
    const first = r.io.read(null);
    r.reads.answer(0, { kind: "failed", message: "no" });
    await first;
    expect(r.state().load).toBe("failed");
    const retry = r.io.read(null);
    expect(r.state().load).toBe("loading");
    r.reads.answer(1, loaded("here", "h1"));
    await retry;
    expect(r.state().load).toBe("ok");
  });

  it("a failed quiet read does not make an older good read old", () => {
    const order = createReadOrder();
    const older = order.quiet();
    order.quiet(); // fails, so its answer never lands
    expect(older()).toBe(true);
  });
});

// ── The requests are main's (STU-LAND, task 5554) ──
// NEXT_PUBLIC_STUDIO_FILES is on in production, so `useDraftFiles` is live for each Studio org. Its reads
// and its saves now go through `createFilesIo`. They must send the requests that main's hook sent.

interface IoParts {
  load: () => Promise<LoadResult>;
  save: (files: FilesMap, basedOn: string | null) => Promise<SaveFilesResult>;
  get: () => FilesState;
  put: (next: FilesState) => void;
}

/** The read and the commit of main's `useDraftFiles` (fe25b5aad0), with the React parts taken out. */
function mainIo(p: IoParts) {
  return {
    async read(notice: FilesNotice | null) {
      const r = await p.load();
      if (r.kind === "ok") p.put(loadedStep(p.get(), r.loaded, notice));
      else p.put(loadFailedStep(p.get(), r.kind === "off", r.kind === "failed" ? r.message : ""));
    },
    async commit() {
      const s = p.get();
      if (s.saving || s.edit === null) return;
      const sent = s.edit;
      p.put(savingStep(s));
      const r = await p.save(sent, s.loaded?.sha ?? null);
      if (r.kind === "stale") {
        const again = await p.load();
        p.put(savedStep(p.get(), r, again.kind === "ok" ? again.loaded : null));
        return;
      }
      p.put(savedStep(p.get(), r, null));
    },
  };
}

type Answer = { status: number; json?: unknown };
type Sent = { url: string; method: string; body: string | null; type: string | null };
type Step = { do: "read" } | { do: "add" } | { do: "type"; text: string } | { do: "save" };

const PKG = "pkg 1";
const files = (text: string, sha: string) => ({ files: { "a.ts": text }, draft_files_sha256: sha, writable: true, refusal: null });

/** Runs the steps on one io, with a fetch that answers in order and writes down each request. */
async function requestsOf(make: (p: IoParts) => { read: (n: FilesNotice | null) => Promise<void>; commit: () => Promise<void> },
  answers: Answer[], steps: Step[]): Promise<{ sent: Sent[]; text: string | undefined }> {
  const sent: Sent[] = [];
  const queue = [...answers];
  const fetchImpl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const headers = new Headers(init?.headers);
    sent.push({ url: String(input), method: init?.method ?? "GET", body: typeof init?.body === "string" ? init.body : null, type: headers.get("Content-Type") });
    const a = queue.shift();
    if (!a) throw new Error("no answer left");
    return new Response(JSON.stringify(a.json ?? {}), { status: a.status, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
  let state: FilesState = FILES_START;
  // The same two calls as `useDraftFiles` wires, with the test fetch.
  const io = make({
    load: () => loadFiles(PKG, fetchImpl),
    save: (map, basedOn) => saveFiles(PKG, map, basedOn, fetchImpl),
    get: () => state,
    put: (next) => { state = next; },
  });
  for (const step of steps) {
    if (step.do === "read") await io.read(null);
    else if (step.do === "add") state = addStep(state, "a.ts");
    else if (step.do === "type") state = typeStep(state, "a.ts", step.text);
    else await io.commit();
  }
  expect(queue).toEqual([]);
  return { sent, text: shownFiles(state)["a.ts"] };
}

const tipIo = (p: IoParts) => createFilesIo({ ...p, alive: () => true, saved: () => {} });

describe("the requests of the draft files are main's", () => {
  const cases: { name: string; answers: Answer[]; steps: Step[] }[] = [
    {
      name: "a read, then two saves, each on the hash of the one before",
      answers: [{ status: 200, json: files("a", "h1") }, { status: 200, json: files("b", "h2") }, { status: 200, json: files("c", "h3") }],
      steps: [{ do: "read" }, { do: "type", text: "b" }, { do: "save" }, { do: "type", text: "c" }, { do: "save" }],
    },
    {
      name: "a save that meets newer files reads them, and the next save is on their hash",
      answers: [
        { status: 200, json: files("a", "h1") }, { status: 409, json: { detail: { code: "draft_changed" } } },
        { status: 200, json: files("hers", "h9") }, { status: 200, json: files("mine", "h10") },
      ],
      steps: [{ do: "read" }, { do: "type", text: "b" }, { do: "save" }, { do: "type", text: "mine" }, { do: "save" }],
    },
    {
      name: "a failed read, then Retry",
      answers: [{ status: 500 }, { status: 200, json: files("a", "h1") }],
      steps: [{ do: "read" }, { do: "read" }],
    },
    {
      name: "a draft with no files saves with no based_on",
      answers: [{ status: 200, json: { files: {}, draft_files_sha256: null, writable: true, refusal: null } }, { status: 200, json: files("new", "h1") }],
      steps: [{ do: "read" }, { do: "add" }, { do: "type", text: "new" }, { do: "save" }],
    },
    {
      name: "a save with nothing to save sends nothing",
      answers: [{ status: 200, json: files("a", "h1") }],
      steps: [{ do: "read" }, { do: "save" }],
    },
  ];

  for (const c of cases) {
    it(`the same requests as main: ${c.name}`, async () => {
      const main = await requestsOf(mainIo, c.answers, c.steps);
      const tip = await requestsOf(tipIo, c.answers, c.steps);
      expect(tip.sent).toEqual(main.sent);
      expect(tip.text).toBe(main.text);
    });
  }

  it("a new file reaches the server", async () => {
    const { sent } = await requestsOf(tipIo, cases[3].answers, cases[3].steps);
    expect(sent.map((r) => `${r.method} ${r.url}`)).toEqual(["GET /api/studio/packages/pkg%201/files", "PUT /api/studio/packages/pkg%201/files"]);
    expect(JSON.parse(sent[1].body ?? "{}")).toEqual({ "a.ts": "new" });
  });

  it("pins the requests of main, so both sides cannot move together", async () => {
    const { sent } = await requestsOf(tipIo, cases[1].answers, cases[1].steps);
    const url = "/api/studio/packages/pkg%201/files";
    expect(sent.map((r) => `${r.method} ${r.url}`)).toEqual([
      `GET ${url}`, `PUT ${url}?based_on=h1`, `GET ${url}`, `PUT ${url}?based_on=h9`,
    ]);
    expect(sent[1].type).toBe("application/json");
    expect(JSON.parse(sent[1].body ?? "{}")).toEqual({ "a.ts": "b" });
    expect(JSON.parse(sent[3].body ?? "{}")).toEqual({ "a.ts": "mine" });
  });

  it("the hook wires the two calls of main", () => {
    const hook = readFileSync(fileURLToPath(new URL("./useDraftFiles.ts", import.meta.url)), "utf8");
    expect(hook).toContain("load: () => loadFiles(pkg),");
    expect(hook).toContain("save: (files, basedOn) => saveFiles(pkg, files, basedOn),");
    expect(hook).toContain("useEffect(() => { if (enabled) void read(null); }, [enabled, read]);");
    expect(hook).toContain("reload: () => { void read(null); },");
  });
});
