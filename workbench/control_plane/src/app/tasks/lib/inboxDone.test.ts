/**
 * Done on an inbox row (MW-1, `one_projects_app.md` §9d.6, task 3753).
 *
 * - The card and the table draw one control, and it calls the store's DONE path.
 * - The capture leaves the inbox at once. Undo puts it back, on the server too.
 * - A parent with open subtasks asks first (D-PM-38).
 * - A refused Done puts the row back, says so, and offers no Undo.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./api")>();
  return {
    ...actual,
    fetchItems: vi.fn(),
    fetchMyTaskLanes: vi.fn(async () => []),
    apiPatchItem: vi.fn(async () => ({})),
    apiBulkDispose: vi.fn(),
  };
});
vi.mock("./lens", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./lens")>();
  return {
    ...actual,
    lensSetStatusId: vi.fn(async () => undefined),
    lensGetItem: vi.fn(),
  };
});

import { apiBulkDispose, apiPatchItem, fetchItems } from "./api";
import { inboxRows } from "./inbox";
import { lensGetItem, lensSetStatusId } from "./lens";
import { useTaskStore } from "./taskStore";
import type { MyTask } from "./types";

const flush = async () => {
  for (let i = 0; i < 10; i += 1) await new Promise((r) => setTimeout(r, 0));
};

const capture = (over: Partial<MyTask> = {}): MyTask => ({
  id: "a",
  source: "LOCAL",
  title: "Renew the insurance",
  disposition: "INBOX",
  isTwoMinute: false,
  isMine: true,
  createdAt: "2026-12-23T00:00:00Z",
  updatedAt: "2026-12-23T00:00:00Z",
  statusCategory: "todo",
  statusId: "todo",
  projectId: "root",
  ...over,
});

/** The server's status of each task. */
let status: Record<string, string> = {};
const serverRow = (id: string): MyTask =>
  capture({
    id,
    statusId: status[id],
    statusCategory: status[id] === "done" ? "done" : "todo",
    disposition: status[id] === "done" ? "DONE" : "INBOX",
  });

const state = () => useTaskStore.getState();
const inboxIds = () => inboxRows(state().items).map((i) => i.id);

beforeEach(() => {
  vi.clearAllMocks();
  status = { a: "todo", b: "todo" };
  vi.mocked(lensGetItem).mockImplementation(async (id) => serverRow(id));
  vi.mocked(lensSetStatusId).mockImplementation(async (id, sid) => {
    status[id] = sid;
  });
  vi.mocked(apiBulkDispose).mockImplementation(async (ids) => {
    for (const id of ids) status[id] = "done";
    return ids.map(serverRow);
  });
  useTaskStore.setState({
    backend: "live",
    items: [capture(), capture({ id: "b" })],
    undoSnapshot: null,
    subtaskPrompt: null,
    syncFailure: null,
    fromProjectIds: new Set(),
    clarifiedThisSession: new Set(),
    processedThisSession: 0,
  });
});

describe("Done on an inbox row", () => {
  it("closes through the DONE path, and the count drops at once", async () => {
    state().quickDispose("a", "DONE");
    expect(inboxIds()).toEqual(["b"]);
    await flush();
    expect(apiBulkDispose).toHaveBeenCalledWith(["a"], "DONE");
    expect(state().undoSnapshot?.changedIds).toEqual(["a"]);
  });

  it("Undo puts the capture back in the inbox, on the server too", async () => {
    state().quickDispose("a", "DONE");
    await flush();
    state().undoLastChange();
    await flush();
    expect(inboxIds()).toEqual(["a", "b"]);
    expect(lensSetStatusId).toHaveBeenCalledWith("a", "todo", expect.anything());
    expect(apiPatchItem).toHaveBeenCalledWith("a", { disposition: "INBOX" });
  });

  it("an Undo before the write answers still leaves the row on screen", async () => {
    let answer = () => {};
    vi.mocked(apiBulkDispose).mockImplementationOnce(
      (ids) =>
        new Promise((resolve) => {
          answer = () => {
            status.a = "done";
            resolve(ids.map(serverRow));
          };
        }),
    );
    state().quickDispose("a", "DONE");
    await flush();
    state().undoLastChange();
    answer();
    await flush();
    expect(inboxIds()).toEqual(["a", "b"]);
    expect(status.a).toBe("todo");
  });

  it("asks first on a parent with open subtasks, and writes nothing", async () => {
    useTaskStore.setState({ items: [capture({ subtaskCount: 3, subtaskDone: 1 })] });
    state().quickDispose("a", "DONE");
    await flush();
    expect(state().subtaskPrompt).toMatchObject({ kind: "complete", ids: ["a"], count: 2 });
    expect(apiBulkDispose).not.toHaveBeenCalled();
    expect(inboxIds()).toEqual(["a"]);
  });

  it("a refused Done puts the row back, says so and offers no Undo", async () => {
    vi.mocked(apiBulkDispose).mockRejectedValueOnce(new Error("The server said no."));
    vi.mocked(fetchItems).mockResolvedValueOnce([capture(), capture({ id: "b" })]);
    state().quickDispose("a", "DONE");
    await flush();
    expect(inboxIds()).toEqual(["a", "b"]);
    expect(state().syncFailure?.message).toBe("The server said no.");
    expect(state().undoSnapshot).toBeNull();
    expect(state().processedThisSession).toBe(0);
  });

  it("a second Done takes the Undo, and the first task stays closed", async () => {
    state().quickDispose("a", "DONE");
    state().quickDispose("b", "DONE");
    await flush();
    state().undoLastChange();
    await flush();
    expect(inboxIds()).toEqual(["b"]);
    expect(status).toEqual({ a: "done", b: "todo" });
  });
});

describe("the card and the table draw the one control", () => {
  const read = (name: string) =>
    readFileSync(join(fileURLToPath(new URL("../components/", import.meta.url)), name), "utf8");

  it.each(["InboxCard.tsx", "InboxTable.tsx"])("%s", (file) => {
    expect(read(file)).toContain("<InboxDoneButton id={item.id} />");
  });

  it("which calls the store's DONE path and keeps Enter off the row", () => {
    const src = read("InboxDoneButton.tsx");
    expect(src).toContain('quickDispose(id, "DONE")');
    expect(src).toContain('if (e.key === "Enter" || e.key === " ") e.stopPropagation();');
    expect(src).toContain("max-sm:min-h-11");
  });
});
