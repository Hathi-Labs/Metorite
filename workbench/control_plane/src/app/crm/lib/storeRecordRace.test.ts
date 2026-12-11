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
}));

import * as api from "./api";
import { useCrmStore } from "./store";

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
    // The card refusal belongs to the record on screen, so B shows none.
    expect(useCrmStore.getState().refusal).toBeNull();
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
    expect(state.error).toContain("Name is taken");
    expect(state.record).toEqual({ id: "b", name: "B, as stored" });
    expect(seen).not.toContain(null);
  });
});
