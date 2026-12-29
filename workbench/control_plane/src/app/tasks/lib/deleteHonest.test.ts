/**
 * Task 6726, point 4 — a delete that the server refuses.
 *
 * The write failed in silence. The toast said "Deleted", and the purge then
 * deleted the task for good, while a reload could still show it.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./api", async (original) => ({
  ...(await original<typeof import("./api")>()),
  apiDeleteItem: vi.fn(),
  apiPurgeItem: vi.fn(),
  apiRestoreItem: vi.fn(),
  apiBulkDispose: vi.fn(async () => []),
  apiPatchItem: vi.fn(async () => ({})),
  fetchItems: vi.fn(async () => []),
}));
vi.mock("./lens", async (original) => ({
  ...(await original<typeof import("./lens")>()),
  lensGetItem: vi.fn(),
}));

import { ProjectsApiError } from "@/app/projects/lib/api";
import { apiBulkDispose, apiDeleteItem, apiPurgeItem, apiPatchItem, apiRestoreItem, fetchItems } from "./api";
import { lensGetItem } from "./lens";
import { SYNC_FAILURE_TEXT, useTaskStore } from "./taskStore";
import type { MyTask } from "./types";

const row = (id: string, extra: Partial<MyTask> = {}) =>
  ({
    id,
    title: `Row ${id}`,
    disposition: "NEXT",
    source: "LOCAL",
    isTriaged: true,
    projectId: "root",
    createdAt: "2026-12-01T00:00:00Z",
    updatedAt: "2026-12-01T00:00:00Z",
    ...extra,
  }) as MyTask;

const flush = () => new Promise((ok) => setTimeout(ok, 0));
const state = () => useTaskStore.getState();
const ids = () => state().items.map((i) => i.id).sort();
const called = (fn: unknown) =>
  vi.mocked(fn as (id: string) => unknown).mock.calls.map((c) => c[0]);

/** The server refuses the delete of these ids, and still holds the rows. */
function refuse(...bad: string[]) {
  vi.mocked(apiDeleteItem).mockImplementation(async (id) => {
    if (bad.includes(id)) throw new Error("refused");
  });
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(apiDeleteItem).mockResolvedValue(undefined);
  vi.mocked(apiBulkDispose).mockResolvedValue([]);
  vi.mocked(apiPurgeItem).mockResolvedValue(undefined as never);
  vi.mocked(apiRestoreItem).mockResolvedValue(row("a"));
  vi.mocked(lensGetItem).mockImplementation(async (id) => row(id));
  vi.mocked(fetchItems).mockResolvedValue([row("a"), row("b")]);
  vi.mocked(apiPatchItem).mockImplementation(async (id) => row(id));
  useTaskStore.setState({
    items: [row("a"), row("b"), row("board", { projectId: "company", rootProjectId: "company" })],
    backend: "live",
    personalRootId: "root",
    areas: [],
    undoSnapshot: null,
    syncFailure: null,
  });
});

describe("a refused delete", () => {
  it("comes back, says so, and takes its Undo down", async () => {
    refuse("a");
    state().deleteItem("a");
    expect(ids()).toEqual(["b", "board"]);
    await flush();
    expect(ids()).toEqual(["a", "b", "board"]);
    expect(state().undoSnapshot).toBeNull();
    expect(state().syncFailure?.message).toBe(
      "Could not delete the task. It is still in your list.",
    );
  });

  it("is never purged, also when the window closes before the answer", async () => {
    let fail!: (e: Error) => void;
    vi.mocked(apiDeleteItem).mockReturnValue(new Promise<void>((_, no) => (fail = no)));
    state().deleteItem("a");
    state().dismissUndo();
    await flush();
    expect(called(apiPurgeItem)).toEqual([]);
    fail(new Error("timeout"));
    await flush();
    expect(called(apiPurgeItem)).toEqual([]);
    expect(ids()).toContain("a");
  });

  it("keeps the rows that did go, and counts them right", async () => {
    refuse("a");
    state().deleteItems(["a", "b"]);
    await flush();
    expect(ids()).toEqual(["a", "board"]);
    expect(state().undoSnapshot?.label).toBe("Deleted");
    state().dismissUndo();
    await flush();
    expect(called(apiPurgeItem)).toEqual(["b"]);
  });

  it("keeps the board half of a mixed removal", async () => {
    refuse("a");
    state().deleteItems(["a", "board"]);
    await flush();
    expect(ids()).toEqual(["a", "b"]);
    expect(state().undoSnapshot?.label).toBe("Removed from my lists");
    expect(state().undoSnapshot?.removedIds).toEqual(["board"]);
  });

  it("deletes again with Retry", async () => {
    refuse("a");
    state().deleteItem("a");
    await flush();
    refuse();
    state().syncFailure?.retry?.();
    await flush();
    expect(ids()).toEqual(["b", "board"]);
    state().dismissUndo();
    await flush();
    expect(called(apiPurgeItem)).toEqual(["a"]);
  });

  it("stays on the list when a later act is undone", async () => {
    let fail!: (e: Error) => void;
    vi.mocked(apiDeleteItem).mockReturnValueOnce(new Promise<void>((_, no) => (fail = no)));
    state().deleteItem("a");
    state().deleteItem("b");
    fail(new Error("refused"));
    await flush();
    expect(called(apiPurgeItem)).toEqual([]);
    state().undoLastChange();
    await flush();
    expect(ids()).toEqual(["a", "b", "board"]);
  });

  it("says nothing when Undo was first", async () => {
    let fail!: (e: Error) => void;
    vi.mocked(apiDeleteItem).mockReturnValue(new Promise<void>((_, no) => (fail = no)));
    state().deleteItem("a");
    state().undoLastChange();
    fail(new Error("refused"));
    await flush();
    expect(ids()).toEqual(["a", "b", "board"]);
    expect(state().syncFailure).toBeNull();
  });

  it("says so when a list read put the row back first", async () => {
    let fail!: (e: Error) => void;
    vi.mocked(apiDeleteItem).mockReturnValue(new Promise<void>((_, no) => (fail = no)));
    state().deleteItem("a");
    useTaskStore.setState({ items: [row("a"), row("b")] });
    fail(new Error("refused"));
    await flush();
    expect(state().syncFailure?.message).toContain("Could not delete the task.");
    expect(state().undoSnapshot).toBeNull();
    expect(ids()).toEqual(["a", "b"]);
  });

  it("says so when the board half is refused first", async () => {
    let fail!: (e: Error) => void;
    vi.mocked(apiDeleteItem).mockReturnValue(new Promise<void>((_, no) => (fail = no)));
    vi.mocked(apiBulkDispose).mockRejectedValue(new Error("board refused"));
    state().deleteItems(["a", "board"]);
    await flush();
    expect(state().syncFailure?.message).toBe("board refused");
    fail(new Error("refused"));
    await flush();
    expect(state().syncFailure?.message).toContain("Could not delete the task.");
  });

  it("draws no row for a task that is gone", async () => {
    refuse("a");
    vi.mocked(lensGetItem).mockRejectedValue(new ProjectsApiError("gone", 404));
    state().deleteItem("a");
    await flush();
    expect(ids()).toEqual(["b", "board"]);
    expect(state().syncFailure).toBeNull();
  });

  it("comes back from the screen's copy when the server does not answer", async () => {
    refuse("a");
    vi.mocked(lensGetItem).mockRejectedValue(new Error("offline"));
    state().deleteItem("a");
    await flush();
    expect(ids()).toEqual(["a", "b", "board"]);
  });
});

describe("a delete that landed", () => {
  it("stays deleted when only the answer was lost", async () => {
    refuse("a");
    vi.mocked(lensGetItem).mockImplementation(async (id) => row(id, { disposition: "TRASH" }));
    state().deleteItem("a");
    await flush();
    expect(ids()).toEqual(["b", "board"]);
    expect(state().syncFailure).toBeNull();
    state().dismissUndo();
    await flush();
    expect(called(apiPurgeItem)).toEqual(["a"]);
  });

  it("is restored only after the delete, so the order holds", async () => {
    let land!: () => void;
    vi.mocked(apiDeleteItem).mockReturnValue(new Promise<void>((ok) => (land = ok)));
    state().deleteItem("a");
    state().undoLastChange();
    await flush();
    expect(apiRestoreItem).not.toHaveBeenCalled();
    land();
    await flush();
    expect(vi.mocked(apiRestoreItem).mock.calls).toEqual([["a", "NEXT"]]);
  });

  it("says so when the Undo is refused, and Retry restores it", async () => {
    vi.mocked(apiRestoreItem).mockRejectedValueOnce(new Error("refused"));
    state().deleteItem("a");
    await flush();
    state().undoLastChange();
    await flush();
    expect(state().syncFailure?.message).toBe(
      "Could not bring back the task. Retry before you leave this page.",
    );
    state().syncFailure?.retry?.();
    await flush();
    expect(vi.mocked(apiRestoreItem).mock.calls).toEqual([["a", "NEXT"], ["a", "NEXT"]]);
  });
});

describe("a Retry of an Undo", () => {
  it("does not make a newer delete silent", async () => {
    vi.mocked(apiRestoreItem).mockRejectedValueOnce(new Error("refused"));
    state().deleteItem("a");
    await flush();
    state().undoLastChange();
    await flush();
    const retry = state().syncFailure?.retry;
    let fail!: (e: Error) => void;
    vi.mocked(apiDeleteItem).mockReturnValueOnce(new Promise<void>((_, no) => (fail = no)));
    state().deleteItem("a");
    state().clearSyncFailure();
    retry?.();
    fail(new Error("refused"));
    await flush();
    expect(ids()).toContain("a");
    expect(state().syncFailure?.message).toContain("Could not delete the task.");
  });
});

describe("the undo of a capture of two rows", () => {
  it("reads the list only when both deletes have answered", async () => {
    let land!: () => void;
    vi.mocked(apiDeleteItem).mockImplementation((id) =>
      id === "a" ? Promise.reject(new Error("refused")) : new Promise<void>((ok) => (land = ok)),
    );
    useTaskStore.setState({
      items: [row("a", { disposition: "INBOX" }), row("b", { disposition: "INBOX" })],
      lastCaptureIds: ["a", "b"],
    });
    state().undoLastCapture();
    await flush();
    expect(fetchItems).not.toHaveBeenCalled();
    vi.mocked(fetchItems).mockResolvedValue([row("a")]);
    land();
    await flush();
    expect(ids()).toEqual(["a"]);
    expect(state().syncFailure?.message).toBe(SYNC_FAILURE_TEXT);
  });
});

describe("a refused removal of a capture", () => {
  const notice = { title: "Row a", itemId: "a", matchTitle: "Row b", matchId: "b" };
  it.each([
    ["undo of the capture", () => {
      useTaskStore.setState({ items: [row("a", { disposition: "INBOX" })], lastCaptureIds: ["a"] });
      state().undoLastCapture();
    }],
    ["the same task", () => {
      useTaskStore.setState({ dupNotice: { verdict: "similar", ...notice } as never });
      state().resolveDupNotice("same");
    }],
    ["rename from the notice", () => {
      useTaskStore.setState({ dupNotice: { verdict: "similar", ...notice } as never });
      state().resolveDupNotice("rename", "Clear");
    }],
    ["rename from Clarify", () => state().renameExistingFromCapture("a", "b", "Clear")],
  ])("%s: the row comes back and the member reads it", async (_name, act) => {
    refuse("a");
    await act();
    expect(ids()).not.toContain("a");
    await flush();
    expect(ids()).toContain("a");
    expect(state().syncFailure?.message).toBe(SYNC_FAILURE_TEXT);
  });
});
