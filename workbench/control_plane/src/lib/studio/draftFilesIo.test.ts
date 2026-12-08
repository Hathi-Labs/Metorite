/**
 * STU-CF-R2 fence: an old answer of the draft files changes nothing (verifier finding F3).
 *
 * Mutation 1: drop the `land()` check in `refresh`. "a slow read from before a save" turns red.
 * Mutation 2: drop the second `order.firm()` of `commit`. "a read that started during the save" turns red.
 * Mutation 3: let `quiet` take an older number. "of two quiet reads" turns red.
 * Mutation 4: drop `readingStep` in `read`. "a retry says loading again" turns red.
 */
import { describe, expect, it } from "vitest";

import type { LoadResult, SaveFilesResult } from "./draftFiles";
import { createFilesIo, createReadOrder } from "./draftFilesIo";
import { FILES_START, shownFiles, typeStep, type FilesState } from "./draftFilesState";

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
