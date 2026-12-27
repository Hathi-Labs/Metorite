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

import { createElement, Fragment } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

/** The props of each button that a test draws. `vitest` runs with no DOM. */
const drawn = vi.hoisted(() => [] as Array<{ onClick: (e: unknown) => void }>);
vi.mock("@/components/ui/Button", () => ({
  default: (props: { onClick: (e: unknown) => void }) => {
    drawn.push(props);
    return null;
  },
}));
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

import { isRepeatPress } from "@/lib/repeatPress";

import { InboxDoneButton } from "../components/InboxDoneButton";
import { installPressGate } from "../components/SubtaskPromptHost";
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

/** A promise that the test answers when it wants to. */
function later<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((ok, no) => {
    resolve = ok;
    reject = no;
  });
  return { promise, resolve, reject };
}

describe("a Done that the server took, when the read after it fails", () => {
  it("keeps Undo, and Undo reopens the task", async () => {
    // `lensBulkDispose` answers no rows then, and it does not throw.
    vi.mocked(apiBulkDispose).mockImplementationOnce(async () => {
      status.a = "done";
      return [];
    });
    state().quickDispose("a", "DONE");
    await flush();
    expect(state().undoSnapshot?.changedIds).toEqual(["a"]);
    state().undoLastChange();
    await flush();
    expect(status.a).toBe("todo");
    expect(inboxIds()).toEqual(["a", "b"]);
  });
});

describe("a list read that is older than the Done", () => {
  const stale = () => [capture(), capture({ id: "b" })];

  it("does not draw the done row again, and a later read wins", async () => {
    const read = later<MyTask[]>();
    vi.mocked(fetchItems).mockReturnValueOnce(read.promise);
    const reload = state().reloadItems();
    state().quickDispose("a", "DONE");
    await flush();
    read.resolve(stale());
    await reload;
    expect(inboxIds()).toEqual(["b"]);

    // Somebody else reopened it since. A read that starts now says so.
    vi.mocked(fetchItems).mockResolvedValueOnce(stale());
    await state().reloadItems();
    expect(inboxIds()).toEqual(["a", "b"]);
  });

  it("does not draw it while the Done is still on its way", async () => {
    const write = later<MyTask[]>();
    vi.mocked(apiBulkDispose).mockReturnValueOnce(write.promise);
    state().quickDispose("a", "DONE");
    await flush();
    vi.mocked(fetchItems).mockResolvedValueOnce(stale());
    await state().reloadItems();
    expect(inboxIds()).toEqual(["b"]);
    status.a = "done";
    write.resolve([serverRow("a")]);
    await flush();
  });

  it("does not hide the row that Undo brought back", async () => {
    state().quickDispose("a", "DONE");
    await flush();
    const read = later<MyTask[]>();
    vi.mocked(fetchItems).mockReturnValueOnce(read.promise);
    const reload = state().reloadItems();
    state().undoLastChange();
    await flush();
    read.resolve([capture({ disposition: "DONE" }), capture({ id: "b" })]);
    await reload;
    expect(inboxIds()).toEqual(["a", "b"]);
  });
});

describe("a late refusal of the first of two Dones", () => {
  it("leaves the count right, and Undo of the second keeps the first", async () => {
    const first = later<MyTask[]>();
    vi.mocked(apiBulkDispose).mockReturnValueOnce(first.promise);
    state().quickDispose("a", "DONE");
    await flush();
    state().quickDispose("b", "DONE");
    await flush();
    vi.mocked(fetchItems).mockResolvedValueOnce([capture(), serverRow("b")]);
    first.reject(new Error("The server said no."));
    await flush();
    expect(state().processedThisSession).toBe(1);
    state().undoLastChange();
    await flush();
    expect(inboxIds()).toEqual(["a", "b"]);
    expect(state().processedThisSession).toBe(0);
  });
});

describe("a second press on the same spot", () => {
  const press = { x: 300, y: 200, at: 1000 };

  it("is ignored at once, and only there", () => {
    expect(isRepeatPress(press, { x: 310, y: 205, at: 1200 })).toBe(true);
    expect(isRepeatPress(press, { x: 300, y: 260, at: 1200 })).toBe(false);
    expect(isRepeatPress(press, { x: 300, y: 200, at: 1600 })).toBe(false);
    expect(isRepeatPress(null, press)).toBe(false);
  });

  it("and a double click by its count", () => {
    const src = readFileSync(
      join(fileURLToPath(new URL("../../../lib/", import.meta.url)), "repeatPress.ts"),
      "utf8",
    );
    expect(src).toContain("e.detail > 1 || isRepeatPress(lastPress, press)");
  });
});

describe("two presses on the real button", () => {
  const press = (at: number, x = 300) => ({
    detail: 1,
    clientX: x,
    clientY: 200,
    timeStamp: at,
    stopPropagation: () => {},
  });
  const rows = () => {
    drawn.length = 0;
    renderToStaticMarkup(
      createElement(
        Fragment,
        null,
        createElement(InboxDoneButton, { id: "a", title: "A" }),
        createElement(InboxDoneButton, { id: "b", title: "B" }),
      ),
    );
    return drawn.slice(-2);
  };

  it("write once when the second lands on the same spot at once", async () => {
    const [a, b] = rows();
    a.onClick(press(10_000));
    b.onClick(press(10_200));
    await flush();
    expect(apiBulkDispose).toHaveBeenCalledTimes(1);
    expect(inboxIds()).toEqual(["b"]);
  });

  it("write twice when they are two presses", async () => {
    const [a, b] = rows();
    a.onClick(press(20_000));
    b.onClick(press(21_000));
    await flush();
    expect(apiBulkDispose).toHaveBeenCalledTimes(2);
  });
});

describe("the subtask question and the second press", () => {
  /** A window and a dialog behind the gate. `got` is what the dialog hears. */
  function setup() {
    const target = new EventTarget();
    let asking = false;
    const remove = installPressGate(target, () => asking);
    const got: string[] = [];
    for (const type of ["pointerdown", "touchstart", "touchend", "click"]) target.addEventListener(type, (e) => got.push(e.type));
    const send = (type: string, at: number, x = 300, detail = 1) => {
      const e = new Event(type, { cancelable: true });
      Object.defineProperties(e, {
        clientX: { value: x },
        clientY: { value: 200 },
        detail: { value: detail },
        timeStamp: { value: at },
      });
      target.dispatchEvent(e);
    };
    const open = () => {
      send("pointerdown", 1000);
      send("click", 1000);
      asking = true;
      got.length = 0;
    };
    return { send, open, got, remove };
  }

  it("does not reach the dialog", () => {
    const { send, open, got } = setup();
    open();
    // A double tap: the dialog reads an outside press from the touch events too.
    for (const type of ["pointerdown", "touchstart", "touchend", "click"]) send(type, 1150);
    expect(got).toEqual([]);
  });

  it("is the only press that is held: elsewhere, later and the keyboard pass", () => {
    for (const [at, x, detail] of [[1150, 600, 1], [1700, 300, 1]]) {
      const { send, open, got } = setup();
      open();
      send("pointerdown", at, x, detail);
      send("click", at, x, detail);
      expect(got).toEqual(["pointerdown", "click"]);
    }
    const { send, open, got } = setup();
    open();
    send("pointerdown", 1150);
    send("click", 1160, 0, 0);
    expect(got).toEqual(["click"]);
  });

  it("is not held with no question open, and not after the gate is removed", () => {
    const { send, got, remove, open } = setup();
    send("pointerdown", 1000);
    send("pointerdown", 1100);
    expect(got).toHaveLength(2);
    open();
    remove();
    send("pointerdown", 1150);
    expect(got).toEqual(["pointerdown"]);
  });

  it("is installed by the one host", () => {
    const src = readFileSync(
      join(fileURLToPath(new URL("../components/", import.meta.url)), "SubtaskPromptHost.tsx"),
      "utf8",
    );
    expect(src).toContain("installPressGate(window,");
  });
});

describe("the card and the table draw the one control", () => {
  const read = (name: string) =>
    readFileSync(join(fileURLToPath(new URL("../components/", import.meta.url)), name), "utf8");

  it.each(["InboxCard.tsx", "InboxTable.tsx"])("%s", (file) => {
    expect(read(file)).toContain("<InboxDoneButton id={item.id} title={item.title} />");
  });

  it("which calls the store's DONE path and keeps Enter off the row", () => {
    const src = read("InboxDoneButton.tsx");
    expect(src).toContain('quickDispose(id, "DONE")');
    expect(src).toContain('if (e.key === "Enter" || e.key === " ") e.stopPropagation();');
    expect(src).toContain("max-sm:min-h-11");
  });
});
