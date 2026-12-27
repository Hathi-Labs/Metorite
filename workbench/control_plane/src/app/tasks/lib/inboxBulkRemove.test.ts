/**
 * Task 6712 — "Delete or remove" on a mixed Inbox selection, then Undo.
 *
 * The handler made TWO acts: a soft delete of my own rows, then a TRASH write
 * on the board rows. The second act closed the Undo of the first, and it
 * PURGED my rows. So one press is one act.
 *
 * `vitest` runs with no DOM. So the test draws the real `InboxView` with a
 * selection, keeps the props of the real bulk button, and calls its `onClick`.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const seen = vi.hoisted(() => ({
  picked: new Set<string>(),
  buttons: [] as Array<{ onClick: () => void; text: string }>,
}));

/** Keep each `<button>` that carries the bulk bar's danger colour. */
function keep(type: unknown, props: Record<string, unknown>) {
  if (type !== "button" || !String(props.className).includes("text-destructive")) return;
  const text = [props.children].flat().filter((c) => typeof c === "string").join("");
  seen.buttons.push({ onClick: props.onClick as () => void, text });
}
vi.mock("react/jsx-runtime", async (original) => {
  const real = await original<typeof import("react/jsx-runtime")>();
  const wrap = (fn: typeof real.jsx) => ((...a: Parameters<typeof real.jsx>) => {
    keep(a[0], a[1] as Record<string, unknown>);
    return fn(...a);
  }) as typeof real.jsx;
  return { ...real, jsx: wrap(real.jsx), jsxs: wrap(real.jsxs) };
});
vi.mock("react/jsx-dev-runtime", async (original) => {
  const real = await original<typeof import("react/jsx-dev-runtime")>();
  return {
    ...real,
    jsxDEV: ((...a: Parameters<typeof real.jsxDEV>) => {
      keep(a[0], a[1] as Record<string, unknown>);
      return real.jsxDEV(...a);
    }) as typeof real.jsxDEV,
  };
});
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => {}, replace: () => {} }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/projects",
}));
vi.mock("@/lib/selection", async (original) => ({
  ...(await original<typeof import("@/lib/selection")>()),
  NO_SELECTION: { get selected() { return seen.picked; }, anchor: null },
}));
vi.mock("./api", async (original) => ({
  ...(await original<typeof import("./api")>()),
  apiDeleteItem: vi.fn(async () => {}),
  apiPurgeItem: vi.fn(async () => {}),
  apiRestoreItem: vi.fn(async () => ({})),
  apiPatchItem: vi.fn(async () => ({})),
  apiBulkDispose: vi.fn(async () => []),
  fetchItems: vi.fn(async () => []),
}));

import { InboxView } from "../components/InboxView";
import { apiBulkDispose, apiDeleteItem, apiPatchItem, apiPurgeItem, apiRestoreItem } from "./api";
import { useTaskStore } from "./taskStore";
import type { MyTask } from "./types";

const row = (id: string, projectId: string | undefined, extra: Partial<MyTask> = {}) =>
  ({
    id,
    title: `Row ${id}`,
    disposition: "INBOX",
    source: "LOCAL",
    isTriaged: true,
    projectId,
    createdAt: "2026-12-01T00:00:00Z",
    updatedAt: "2026-12-01T00:00:00Z",
    ...extra,
  }) as MyTask;

const flush = () => new Promise((ok) => setTimeout(ok, 0));
const state = () => useTaskStore.getState();
const ids = () => state().items.map((i) => i.id).sort();
const purged = () => vi.mocked(apiPurgeItem).mock.calls.map((c) => c[0]);

/** Draw the Inbox with `picked` selected, and press its delete button. */
function press(items: MyTask[], picked: string[]): string {
  useTaskStore.setState({
    items,
    backend: "live",
    loading: false,
    personalRootId: "root",
    areas: [{ id: "area" }] as never,
    undoSnapshot: null,
    pendingDeleteIds: null,
    loadFromProjects: async () => {},
  });
  // A server render reads the store's FIRST state, so put the rows there too.
  Object.assign(useTaskStore.getInitialState(), useTaskStore.getState());
  seen.picked = new Set(picked);
  seen.buttons.length = 0;
  renderToStaticMarkup(createElement(InboxView));
  const button = seen.buttons.find((b) => /Delete|Remove/.test(b.text));
  if (!button) throw new Error("the bulk bar drew no delete button");
  button.onClick();
  return button.text;
}

const mine = row("mine", "root");
const inArea = row("in-area", "area");
const board = row("board", "company", { rootProjectId: "space" });
const board2 = row("board-2", "company-2", { rootProjectId: "space" });
/** In a nested or archived project of mine: not the root, and not an Area. */
const nested = row("nested", "nested-under-root", { rootProjectId: "root" });

/** One call, with these arguments. */
function once(fn: unknown, ...args: unknown[]) {
  expect(vi.mocked(fn as (...a: unknown[]) => unknown).mock.calls).toEqual([args]);
}

beforeEach(() => vi.clearAllMocks());

describe("a mixed selection is one act", () => {
  it("purges nothing before the Undo window closes", async () => {
    expect(press([mine, inArea, board], ["mine", "in-area", "board"])).toBe("Delete or remove");
    await flush();
    expect(purged()).toEqual([]);
    expect(state().pendingDeleteIds).toBeNull();
    expect(state().undoSnapshot?.label).toBe("Removed 3 items");
    expect(vi.mocked(apiDeleteItem).mock.calls.map((c) => c[0]).sort()).toEqual(["in-area", "mine"]);
    once(apiBulkDispose, ["board"], "TRASH");
    expect(ids()).toEqual([]);
  });

  it("brings back each row with Undo, on the screen and on the server", async () => {
    press([mine, board], ["mine", "board"]);
    await flush();
    state().undoLastChange();
    await flush();
    expect(ids()).toEqual(["board", "mine"]);
    once(apiRestoreItem, "mine", "INBOX");
    once(apiPatchItem, "board", { disposition: "INBOX" });
    expect(purged()).toEqual([]);
  });

  it("counts the board rows as processed, and Undo takes the count back", async () => {
    useTaskStore.setState({ processedThisSession: 4 });
    press([mine, board], ["mine", "board"]);
    expect(state().processedThisSession).toBe(5);
    state().undoLastChange();
    expect(state().processedThisSession).toBe(4);
    await flush();
    // The bulk path of board rows only counts the same.
    press([board], ["board"]);
    expect(state().processedThisSession).toBe(5);
    useTaskStore.setState({ processedThisSession: 0 });
  });

  it("purges my rows only, when the window closes", async () => {
    press([mine, board], ["mine", "board"]);
    state().dismissUndo();
    await flush();
    expect(purged()).toEqual(["mine"]);
  });

  it("still undoes both when the overlay write is refused", async () => {
    vi.mocked(apiBulkDispose).mockRejectedValueOnce(new Error("refused"));
    press([mine, board], ["mine", "board"]);
    await flush();
    expect(state().syncFailure?.message).toBe("refused");
    state().undoLastChange();
    await flush();
    expect(ids()).toEqual(["board", "mine"]);
    expect(apiRestoreItem).toHaveBeenCalledWith("mine", "INBOX");
    expect(apiPatchItem).toHaveBeenCalledWith("board", { disposition: "INBOX" });
    expect(purged()).toEqual([]);
  });

  it("removes a row in a nested project of mine, and never purges it", async () => {
    press([mine, nested], ["mine", "nested"]);
    await flush();
    once(apiDeleteItem, "mine");
    once(apiBulkDispose, ["nested"], "TRASH");
    expect(purged()).toEqual([]);
    state().dismissUndo();
    await flush();
    expect(purged()).toEqual(["mine"]);
  });

  it("asks first when a row needs it, and acts once on the answer", async () => {
    press([mine, row("synced", "company", { source: "CLICKUP" as MyTask["source"] })], ["mine", "synced"]);
    await flush();
    expect(state().pendingDeleteIds?.sort()).toEqual(["mine", "synced"]);
    expect(apiDeleteItem).not.toHaveBeenCalled();
    expect(apiBulkDispose).not.toHaveBeenCalled();
    state().confirmPendingDelete();
    await flush();
    state().undoLastChange();
    await flush();
    expect(ids()).toEqual(["mine", "synced"]);
    expect(purged()).toEqual([]);
  });
});

describe("the toast says only what the code knows (§9f.4 item 7)", () => {
  it.each([
    [["mine"], "Deleted"],
    [["mine", "in-area"], "Deleted 2 items"],
    [["board"], "Removed from my lists"],
    [["board", "board-2"], "Removed 2 items from my lists"],
    [["mine", "board"], "Removed 2 items"],
    [["mine", "nested"], "Removed 2 items"],
    [["board", "nested"], "Removed 2 items"],
    [["nested"], "Removed"],
  ])("the button on %j says %s", async (picked, words) => {
    // One row stays, so the count is of the rows that left.
    press([mine, inArea, board, board2, nested, row("stays", "root")], picked);
    await flush();
    expect(state().undoSnapshot?.label).toBe(words);
    // The inbox holds no TRASH row, and the picked rows left it.
    expect(state().items.filter((i) => i.disposition === "INBOX")).toHaveLength(6 - picked.length);
  });
});

describe("a selection of one kind behaves as before", () => {
  it("board rows only: the TRASH write and its words", async () => {
    expect(press([board, board2], ["board", "board-2"])).toBe("Remove from my lists");
    await flush();
    expect(state().undoSnapshot?.label).toBe("Removed 2 items from my lists");
    once(apiBulkDispose, ["board", "board-2"], "TRASH");
    expect(apiDeleteItem).not.toHaveBeenCalled();
    expect(state().pendingDeleteIds).toBeNull();
  });

  it("my rows only: the soft delete and its words", async () => {
    expect(press([mine, inArea], ["mine", "in-area"])).toBe("Delete");
    await flush();
    expect(state().undoSnapshot?.label).toBe("Deleted 2 items");
    expect(apiBulkDispose).not.toHaveBeenCalled();
    expect(purged()).toEqual([]);
    state().undoLastChange();
    await flush();
    expect(ids()).toEqual(["in-area", "mine"]);
  });
});
