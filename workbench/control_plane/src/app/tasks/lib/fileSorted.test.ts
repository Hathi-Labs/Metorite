/**
 * The sort card files a task that is saved already (WS-64 PF-4,
 * `one_projects_app.md` §9f.7 items 10 and 11). A date that the member changed
 * goes after the filing, so an Undo or a refusal never loses the old one.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  apiMoveTask: vi.fn(), apiOrganize: vi.fn(), apiPatchItem: vi.fn(), fetchItems: vi.fn(), fetchAreas: vi.fn(),
}));
vi.mock("./lens", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./lens")>()),
  lensGetItem: vi.fn(),
}));
vi.mock("@/app/projects/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/app/projects/lib/api")>();
  return { ...actual, projectsApi: { ...actual.projectsApi, previewMove: vi.fn() } };
});

import { projectsApi } from "@/app/projects/lib/api";
import { dueInstantForDay } from "@/app/projects/lib/quickAdd";

import { apiMoveTask, apiOrganize, apiPatchItem, fetchAreas, fetchItems } from "./api";
import type { CaptureLineState } from "./captureLine";
import { lensGetItem } from "./lens";
import { PROMOTE_UNDO_MS } from "./promote";
import { useTaskStore } from "./taskStore";
import type { MyTask } from "./types";

const OLD = "2027-01-04T12:00:00.000Z";
const task = (over: Partial<MyTask> = {}): MyTask => ({
  id: "t1", source: "LOCAL", title: "Fix the site", disposition: "INBOX", isMine: true, dueAt: OLD,
  createdAt: "2026-12-27T09:00:00Z", updatedAt: "2026-12-27T09:00:00Z", projectId: "root-1", ...over,
});
const line = (over: Partial<CaptureLineState> = {}): CaptureLineState => ({
  title: "Fix the site", project: { id: "p1", name: "Website redesign", kind: "project" }, offers: [],
  person: null, day: null, waitingPerson: null, filed: "changed", ...over,
});
const store = () => useTaskStore.getState();
const settle = () => vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);

beforeEach(() => {
  vi.useFakeTimers();
  vi.mocked(apiOrganize).mockReset().mockImplementation(async (id) => task({ id, disposition: "NEXT" }));
  vi.mocked(apiPatchItem).mockReset().mockImplementation(async (id) => task({ id, disposition: "NEXT", dueAt: undefined }));
  vi.mocked(apiMoveTask).mockReset().mockResolvedValue({} as never);
  vi.mocked(lensGetItem).mockReset().mockResolvedValue(task());
  vi.mocked(fetchItems).mockResolvedValue([task()]);
  vi.mocked(fetchAreas).mockResolvedValue([]);
  vi.mocked(projectsApi.previewMove).mockReset().mockResolvedValue({ required_missing: [] } as never);
  useTaskStore.setState({
    backend: "live", items: [task()], areas: [], personalRootId: "root-1", pendingPromote: null, promoteNotice: null,
    promoteDialog: null, syncFailure: null, undoSnapshot: null, processedThisSession: 0,
  });
});

describe("a date that the member took away", () => {
  it("is cleared after the project took the task, and not before", async () => {
    await store().fileSorted("t1", line());
    expect(apiPatchItem).not.toHaveBeenCalled();
    await settle();
    expect(apiOrganize).toHaveBeenCalledTimes(1);
    expect(vi.mocked(apiPatchItem).mock.calls).toEqual([["t1", { due_at: "" }]]);
    expect(store().processedThisSession).toBe(1);
  });

  it("stays when the member presses Undo", async () => {
    await store().fileSorted("t1", line());
    store().undoPromote();
    await settle();
    expect(apiOrganize).not.toHaveBeenCalled();
    expect(apiPatchItem).not.toHaveBeenCalled();
    expect(store().items[0]).toMatchObject({ disposition: "INBOX", dueAt: OLD });
  });

  it("stays when the project refuses the task", async () => {
    vi.mocked(apiOrganize).mockRejectedValue(new Error("No"));
    await store().fileSorted("t1", line());
    await settle();
    expect(apiPatchItem).not.toHaveBeenCalled();
    expect(store().processedThisSession).toBe(0);
  });

  it("goes with the line to the dialog of a project that asks for a field", async () => {
    vi.mocked(projectsApi.previewMove).mockResolvedValue({ required_missing: [{}] } as never);
    await store().fileSorted("t1", line());
    expect(store().promoteDialog?.filing?.dueAfter).toBe("");
    expect(apiPatchItem).not.toHaveBeenCalled();
  });

  it("a refused date says so, and the task stays filed", async () => {
    vi.mocked(apiPatchItem).mockRejectedValue(new Error("No"));
    await store().fileSorted("t1", line());
    await settle();
    expect(store().items[0].disposition).toBe("NEXT");
    expect(store().syncFailure?.message).toMatch(/its date did not change/);
  });
});

it("a new day with another person is written after the hand-over, which keeps the old date", async () => {
  await store().fileSorted("t1", line({ day: "2027-02-01", person: { email: "ravi@x.test", name: "Ravi" } }));
  await settle();
  expect(vi.mocked(apiPatchItem).mock.calls).toEqual([["t1", { due_at: dueInstantForDay("2027-02-01") }]]);
});

it("a date that did not change sends no second write", async () => {
  await store().fileSorted("t1", line({ day: "2027-01-04", dueAt: OLD }));
  await settle();
  expect(apiPatchItem).not.toHaveBeenCalled();
});

describe("Undo of a task that stays with the member", () => {
  it("puts the date back too", async () => {
    await store().fileSorted("t1", line({ project: null }));
    await settle();
    store().undoLastChange();
    await settle();
    expect(vi.mocked(apiPatchItem).mock.calls).toEqual([
      ["t1", { due_at: "" }],
      ["t1", { disposition: "INBOX" }],
      ["t1", { due_at: OLD }],
    ]);
    expect(store().items[0]).toMatchObject({ disposition: "INBOX", dueAt: OLD });
  });

  it("puts the place back too", async () => {
    await store().fileSorted("t1", line({ project: { id: "a1", name: "Home", kind: "area" }, day: "2027-01-04", dueAt: OLD }));
    await settle();
    store().undoLastChange();
    await settle();
    expect(apiMoveTask).toHaveBeenCalledWith("t1", { projectId: "root-1" });
    expect(vi.mocked(apiPatchItem).mock.calls).toEqual([["t1", { disposition: "INBOX" }]]);
  });

  it("an Undo before the answer waits for it, and clears no date", async () => {
    let answer = (_: MyTask) => {};
    vi.mocked(apiOrganize).mockReturnValue(new Promise((r) => { answer = r; }));
    await store().fileSorted("t1", line({ project: null }));
    store().undoLastChange();
    await settle();
    expect(apiPatchItem).not.toHaveBeenCalled();
    answer(task({ disposition: "NEXT" }));
    await settle();
    expect(vi.mocked(apiPatchItem).mock.calls[0]).toEqual(["t1", { disposition: "INBOX" }]);
    expect(vi.mocked(apiPatchItem).mock.calls).not.toContainEqual(["t1", { due_at: "" }]);
    expect(store().items[0].disposition).toBe("INBOX");
  });
});
