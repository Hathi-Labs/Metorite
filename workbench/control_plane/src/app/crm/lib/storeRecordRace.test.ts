import { beforeEach, describe, expect, it, vi } from "vitest";

// ── A late answer for record A never replaces record B (task 6070) ─────────
//
// Open A, change its stage, press `j` before the save and the list re-read end.
// B loads, and then the answer for A arrives. Each path below holds the answer
// with a promise that the test resolves by hand, so no clock decides the order.
// Remove `isCurrentRecord` from a path and its test goes red.

vi.mock("./api", () => ({
  CrmError: class CrmError extends Error {},
  getRecord: vi.fn(),
  getTimeline: vi.fn(async () => ({ entries: [] })),
  listDealContacts: vi.fn(async () => ({ rows: [] })),
  listRecords: vi.fn(async () => ({ rows: [], total: 0 })),
  patchRecord: vi.fn(),
  moveDeal: vi.fn(),
  logActivity: vi.fn(async () => ({})),
  completeTask: vi.fn(async () => ({})),
  addDealContact: vi.fn(async () => ({})),
  removeDealContact: vi.fn(async () => ({})),
}));

import * as api from "./api";
import { readFileSync } from "node:fs";

import { recordKey, sameId, useCrmStore } from "./store";

const getRecord = vi.mocked(api.getRecord);
const patchRecord = vi.mocked(api.patchRecord);

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { promise, resolve, reject };
}

/** A is open, then the member moves to B and B has landed. */
async function openAThenB() {
  getRecord.mockReset();
  patchRecord.mockReset();
  useCrmStore.setState({ record: null, recordFailed: false, error: null, refusal: null });
  getRecord.mockResolvedValueOnce({ id: "a", name: "A" });
  await useCrmStore.getState().loadRecord("deals", "a");
  getRecord.mockResolvedValueOnce({ id: "b", name: "B" });
  await useCrmStore.getState().loadRecord("deals", "b");
  expect(useCrmStore.getState().record).toEqual({ id: "b", name: "B" });
  getRecord.mockClear();
}

describe("a late answer for A while B is on screen", () => {
  beforeEach(openAThenB);

  it("stage move: the re-read after the move of A does nothing", async () => {
    await useCrmStore.getState().refreshRecord("deals", "a");
    expect(getRecord).not.toHaveBeenCalled();
    expect(useCrmStore.getState().record).toEqual({ id: "b", name: "B" });
  });

  it("stage move: a re-read already in flight for A is dropped when B lands first", async () => {
    // A is current again for a moment, its re-read is held, and B takes over.
    getRecord.mockResolvedValueOnce({ id: "a", name: "A" });
    await useCrmStore.getState().loadRecord("deals", "a");
    const held = deferred<Record<string, unknown>>();
    getRecord.mockReturnValueOnce(held.promise);
    const refresh = useCrmStore.getState().refreshRecord("deals", "a");
    getRecord.mockResolvedValueOnce({ id: "b", name: "B" });
    await useCrmStore.getState().loadRecord("deals", "b");
    held.resolve({ id: "a", name: "A, moved" });
    await refresh;
    expect(useCrmStore.getState().record).toEqual({ id: "b", name: "B" });
  });

  it("move dialog and field edit: a saved PATCH of A does not replace B", async () => {
    const saved = deferred<Record<string, unknown>>();
    patchRecord.mockReturnValueOnce(saved.promise);
    const write = useCrmStore.getState().patchRecord("deals", "a", { status_id: "s2" });
    saved.resolve({ id: "a", name: "A, saved" });
    expect(await write).toBe(true);
    expect(useCrmStore.getState().record).toEqual({ id: "b", name: "B" });
  });

  it("failed field edit: the refusal of A does not reload A over B", async () => {
    const refused = deferred<Record<string, unknown>>();
    patchRecord.mockReturnValueOnce(refused.promise);
    const write = useCrmStore.getState().patchRecord("deals", "a", { name: "x" });
    refused.reject(new Error("A refused it"));
    expect(await write).toBe(false);
    expect(getRecord).not.toHaveBeenCalled();
    expect(useCrmStore.getState().record).toEqual({ id: "b", name: "B" });
    // The words still reach the member.
    expect(useCrmStore.getState().error).toContain("A refused it");
  });
});

describe("a refused save on the record on screen", () => {
  beforeEach(openAThenB);

  it("keeps the words after the re-read, with no blank record between", async () => {
    getRecord.mockResolvedValueOnce({ id: "b", name: "B, as stored" });
    patchRecord.mockRejectedValueOnce(new Error("Name is taken"));
    const seen: Array<Record<string, unknown> | null> = [];
    const stop = useCrmStore.subscribe((s) => seen.push(s.record));
    expect(await useCrmStore.getState().patchRecord("deals", "b", { name: "x" })).toBe(false);
    stop();
    const state = useCrmStore.getState();
    expect(state.recordRefusal?.text).toContain("Name is taken");
    expect(state.record).toEqual({ id: "b", name: "B, as stored" });
    expect(seen).not.toContain(null);
  });
});

const getTimeline = vi.mocked(api.getTimeline);
const listDealContacts = vi.mocked(api.listDealContacts);

describe("the five writers that re-read the timeline or the contacts of A", () => {
  beforeEach(openAThenB);

  const late = async <T,>(mock: ReturnType<typeof vi.fn>, value: T) => {
    const held = deferred<T>();
    mock.mockReturnValueOnce(held.promise);
    return held.resolve.bind(null, value);
  };

  it("logging a note on A does not put the timeline of A under B", async () => {
    const release = await late(getTimeline as never, { entries: [{ id: "note-a" }] });
    const done = useCrmStore.getState().logActivity("deals", "a", { type: "note", body: "x" } as never);
    release();
    await done;
    expect(useCrmStore.getState().timeline).toEqual([]);
  });

  it("completing a task of A does not put the timeline of A under B", async () => {
    const release = await late(getTimeline as never, { entries: [{ id: "task-a" }] });
    const done = useCrmStore.getState().toggleTask("t1", true, "deals", "a");
    release();
    await done;
    expect(useCrmStore.getState().timeline).toEqual([]);
  });

  it.each([
    ["starring a contact", (id: string) => useCrmStore.getState().setPrimaryContact(id, "c1")],
    ["attaching a contact", (id: string) => useCrmStore.getState().attachContact(id, "c1")],
    ["removing a contact", (id: string) => useCrmStore.getState().detachContact(id, "c1")],
  ])("%s on deal A does not put the contacts of A under B", async (_name, run) => {
    listDealContacts.mockResolvedValue({ rows: [{ contact: { id: "c-of-a" } }] } as never);
    await run("a");
    expect(useCrmStore.getState().dealContacts).toEqual([]);
    listDealContacts.mockResolvedValue({ rows: [] } as never);
  });

  it("still updates the record that is on screen", async () => {
    getTimeline.mockResolvedValueOnce({ entries: [{ id: "note-b" }] } as never);
    await useCrmStore.getState().logActivity("deals", "b", { type: "note", body: "x" } as never);
    expect(useCrmStore.getState().timeline).toEqual([{ id: "note-b" }]);
  });
});

describe("one form of an id", () => {
  it("an address in capitals still names the record that loaded", async () => {
    getRecord.mockReset();
    getRecord.mockResolvedValue({ id: "0a1b22", name: "X" });
    await useCrmStore.getState().loadRecord("deals", "0A1B-22");
    getRecord.mockClear();
    await useCrmStore.getState().refreshRecord("deals", "0a1b22");
    expect(getRecord).toHaveBeenCalledTimes(1);
  });

  it("reads capitals and a missing dash as the same record", () => {
    expect(sameId("0A1B-22", "0a1b22")).toBe(true);
    expect(sameId("a", "b")).toBe(false);
    expect(sameId("", "")).toBe(false);
  });
});

describe("a fence for every writer of a record-scoped value", () => {
  // The keys that belong to ONE open record. A `set` of one of them must sit under
  // a guard in the same few lines, or the answer of an old record lands on a new one.
  const KEYS = ["record", "timeline", "dealContacts", "related"];
  const source = readFileSync(new URL("./store.ts", import.meta.url), "utf-8").split(/\r?\n/);

  it("guards each set of a record-scoped key", () => {
    const loose: string[] = [];
    source.forEach((line, i) => {
      const m = line.match(/\bset\(\{(.*)\}\)/);
      if (!m) return;
      const body = m[1];
      const writes = KEYS.some((k) => new RegExp(`(^|[\\s,{])${k}\\s*([:,}]|$)`).test(body));
      if (!writes) return;
      // The first read of a new open record resets the keys, and that is the ask itself.
      if (/record: null/.test(body)) return;
      const near = source.slice(Math.max(0, i - 1), i + 1).join("\n");
      if (!/isCurrentRecord\(|latestRecord !== asked|latestRelated === asked/.test(near)) loose.push(`${i + 1}: ${line.trim()}`);
    });
    expect(loose).toEqual([]);
  });
});

describe("the words of a refused save belong to their record", () => {
  beforeEach(openAThenB);

  it("a refusal of the open record is kept with its key, and the page banner is not used", async () => {
    getRecord.mockResolvedValueOnce({ id: "b", name: "B" });
    patchRecord.mockRejectedValueOnce(new Error("Name is taken"));
    await useCrmStore.getState().patchRecord("deals", "b", { name: "x" });
    const s = useCrmStore.getState();
    expect(s.recordRefusal).toEqual({ key: recordKey("deals", "b"), text: expect.stringContaining("Name is taken") });
    expect(s.error).toBeNull();
  });

  it("a refusal of A after the member moved to B does not show on the card of B", async () => {
    useCrmStore.setState({ rows: [{ id: "a", name: "Kite renewal" }] });
    patchRecord.mockRejectedValueOnce(new Error("A refused it"));
    await useCrmStore.getState().patchRecord("deals", "a", { name: "x" });
    const s = useCrmStore.getState();
    expect(s.recordRefusal).toBeNull();
    // The page banner says it, with the name of the record.
    expect(s.error).toContain("Kite renewal: ");
    expect(s.error).toContain("A refused it");
  });

  it("the next good save of that record clears the words, and a dismiss clears them too", async () => {
    getRecord.mockResolvedValue({ id: "b", name: "B" });
    patchRecord.mockRejectedValueOnce(new Error("no"));
    await useCrmStore.getState().patchRecord("deals", "b", { name: "x" });
    expect(useCrmStore.getState().recordRefusal).not.toBeNull();
    patchRecord.mockResolvedValueOnce({ id: "b", name: "x" });
    await useCrmStore.getState().patchRecord("deals", "b", { name: "x" });
    expect(useCrmStore.getState().recordRefusal).toBeNull();
    patchRecord.mockRejectedValueOnce(new Error("no"));
    await useCrmStore.getState().patchRecord("deals", "b", { name: "y" });
    useCrmStore.getState().dismissRecordRefusal();
    expect(useCrmStore.getState().recordRefusal).toBeNull();
  });

  it("opening another record drops the words of the old one", async () => {
    patchRecord.mockRejectedValueOnce(new Error("no"));
    getRecord.mockResolvedValue({ id: "b", name: "B" });
    await useCrmStore.getState().patchRecord("deals", "b", { name: "x" });
    getRecord.mockResolvedValueOnce({ id: "c", name: "C" });
    await useCrmStore.getState().loadRecord("deals", "c");
    expect(useCrmStore.getState().recordRefusal).toBeNull();
  });

  it("the page error of a good save (a failed list re-read) is not the card's words", async () => {
    getRecord.mockResolvedValue({ id: "b", name: "B" });
    patchRecord.mockResolvedValueOnce({ id: "b", name: "x" });
    useCrmStore.setState({ error: "That did not work. Try again." });
    await useCrmStore.getState().patchRecord("deals", "b", { name: "x" });
    expect(useCrmStore.getState().recordRefusal).toBeNull();
  });
});

describe("an old re-read never lands after a newer save", () => {
  beforeEach(openAThenB);

  it("drops a re-read that began before the newest save of the record", async () => {
    const old = deferred<Record<string, unknown>>();
    getRecord.mockReturnValueOnce(old.promise);
    const reread = useCrmStore.getState().refreshRecord("deals", "b");
    // A newer save begins and lands, with the new value on screen.
    patchRecord.mockResolvedValueOnce({ id: "b", name: "New value" });
    await useCrmStore.getState().patchRecord("deals", "b", { name: "New value" });
    expect(useCrmStore.getState().record).toEqual({ id: "b", name: "New value" });
    old.resolve({ id: "b", name: "Old value" });
    await reread;
    expect(useCrmStore.getState().record).toEqual({ id: "b", name: "New value" });
  });

  it("still lands a re-read that began after the newest save", async () => {
    patchRecord.mockResolvedValueOnce({ id: "b", name: "Saved" });
    await useCrmStore.getState().patchRecord("deals", "b", { name: "Saved" });
    getRecord.mockResolvedValueOnce({ id: "b", name: "Read after" });
    await useCrmStore.getState().refreshRecord("deals", "b");
    expect(useCrmStore.getState().record).toEqual({ id: "b", name: "Read after" });
  });
});
