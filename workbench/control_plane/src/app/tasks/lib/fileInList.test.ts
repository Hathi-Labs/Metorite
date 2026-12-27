/**
 * The box of My tasks (WS-64 PF-3c, `one_projects_app.md` §9f.6 item 2). The
 * task is in its list at once, and it is never in To sort. The project comes
 * after that, with one Undo.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  apiCapture: vi.fn(), apiMoveTask: vi.fn(), apiOrganize: vi.fn(), apiPatchItem: vi.fn(), fetchAreas: vi.fn(),
}));
vi.mock("@/app/projects/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/app/projects/lib/api")>();
  return { ...actual, projectsApi: { ...actual.projectsApi, previewMove: vi.fn() } };
});

import { projectsApi } from "@/app/projects/lib/api";
import { addForChip } from "@/app/projects/lib/myTasks";
import { dueInstantForDay } from "@/app/projects/lib/quickAdd";

import { apiCapture, apiMoveTask, apiOrganize, apiPatchItem, fetchAreas } from "./api";
import { type CaptureLineState, homeOf } from "./captureLine";
import { PROMOTE_UNDO_MS } from "./promote";
import { useTaskStore } from "./taskStore";
import type { MyTask } from "./types";

const TODAY = "2026-12-27";
const task = (over: Partial<MyTask> = {}): MyTask => ({
  id: "t1", source: "LOCAL", title: "Fix the site", disposition: "NEXT", isMine: true,
  createdAt: "2026-12-27T09:00:00Z", updatedAt: "2026-12-27T09:00:00Z", projectId: "root-1", ...over,
});
const line = (over: Partial<CaptureLineState> = {}): CaptureLineState => ({
  title: "Fix the site", project: null, offers: [], person: null, day: null, waitingPerson: null, filed: "none",
  list: addForChip("today", TODAY)!, ...over,
});
const p1 = { id: "p1", name: "Website redesign", kind: "project" as const };
const store = () => useTaskStore.getState();
const sent = () => vi.mocked(apiCapture).mock.calls[0][3];

beforeEach(() => {
  vi.useFakeTimers();
  vi.mocked(apiCapture).mockReset().mockResolvedValue(task());
  vi.mocked(apiOrganize).mockReset().mockResolvedValue(task({ projectId: "p1" }));
  vi.mocked(apiPatchItem).mockReset().mockResolvedValue(task({ projectId: "p1", disposition: "WAITING" }));
  vi.mocked(apiMoveTask).mockReset().mockResolvedValue({} as never);
  vi.mocked(fetchAreas).mockResolvedValue([]);
  vi.mocked(projectsApi.previewMove).mockReset().mockResolvedValue({ required_missing: [] } as never);
  useTaskStore.setState({ backend: "live", items: [], pendingPromote: null, promoteNotice: null, promoteDialog: null, syncFailure: null });
});
afterEach(() => {
  store().undoPromote();
  vi.useRealTimers();
});

describe("a project that needs a field", () => {
  it("gives the dialog the callback, so the list reloads after the filing", async () => {
    vi.mocked(projectsApi.previewMove).mockResolvedValue({ required_missing: [{ field_key: "bay" }] } as never);
    const filed = vi.fn();
    expect(await store().fileCapture(line({ project: p1 }), { filed })).toBe("kept");
    expect(store().promoteDialog?.filed).toBe(filed);
    expect(filed).not.toHaveBeenCalled();
  });
});

describe("a line with no project", () => {
  it("goes to the list on the screen, with its start", async () => {
    expect(await store().fileCapture(line())).toBe("kept");
    expect(sent()).toEqual({ disposition: "NEXT", startDate: TODAY, filed: "none" });
    expect(apiOrganize).not.toHaveBeenCalled();
  });
  it("a day in the words is the due date, and no start is after it", async () => {
    await store().fileCapture(line({ day: "2026-12-20" }));
    expect(sent()).toMatchObject({ startDate: "2026-12-20", dueAt: dueInstantForDay("2026-12-20") });
  });
  it("a refused add says so and saves nothing", async () => {
    vi.mocked(apiCapture).mockRejectedValue(new Error("No"));
    expect(await store().fileCapture(line())).toBe("failed");
    expect(store().syncFailure?.message).toBe("Couldn't add it: No");
  });
});

describe("a line with a project", () => {
  it("is in the list at once, and in the project after the Undo time", async () => {
    const filed = vi.fn();
    expect(await store().fileCapture(line({ project: p1, filed: "kept" }), { filed })).toBe("filing");
    expect(sent()).toEqual({ disposition: "NEXT", startDate: TODAY });
    expect(apiOrganize).not.toHaveBeenCalled();
    expect(store().pendingPromote?.filing?.waiting.description).toBe("Undo keeps it in My tasks.");
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(apiOrganize).toHaveBeenCalledWith("t1", { kind: "next", next_action: "Fix the site", project_id: "p1", filed: "kept" });
    expect(apiPatchItem).not.toHaveBeenCalled();
    expect(filed).toHaveBeenCalledTimes(1);
  });
  it("Undo keeps it in My tasks, and the toast says that", async () => {
    await store().fileCapture(line({ project: p1 }));
    store().undoPromote();
    expect(store().promoteNotice).toMatchObject({ kept: true, title: "Kept in My tasks" });
    expect(store().items[0].disposition).toBe("NEXT");
  });
  it("a refusal says that it stays in My tasks", async () => {
    vi.mocked(apiOrganize).mockRejectedValue(new Error("No"));
    await store().fileCapture(line({ project: p1 }));
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(store().syncFailure?.message).toBe("Couldn't add it to Website redesign: No. It stays in My tasks.");
  });
  it("keeps the list on the screen: Someday, and Waiting", async () => {
    await store().fileCapture(line({ project: p1, list: addForChip("someday", TODAY)! }));
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(vi.mocked(apiOrganize).mock.calls[0][1].kind).toBe("someday");
    await store().fileCapture(line({ project: p1, list: addForChip("waiting", TODAY)! }));
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(vi.mocked(apiPatchItem).mock.calls).toEqual([["t1", { disposition: "WAITING" }]]);
  });
  it("a hand-over needs no second write", async () => {
    await store().fileCapture(line({ project: p1, person: { email: "ravi@x.test", name: "Ravi" }, list: addForChip("waiting", TODAY)! }));
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(vi.mocked(apiOrganize).mock.calls[0][1].kind).toBe("delegate");
    expect(apiPatchItem).not.toHaveBeenCalled();
  });
  it("an Area takes it with one move and no window", async () => {
    expect(await store().fileCapture(line({ project: { id: "a1", name: "Home", kind: "area" } }))).toBe("filed");
    expect(apiMoveTask).toHaveBeenCalledWith("t1", { projectId: "a1" });
    expect(store().pendingPromote).toBeNull();
  });
});

it("the words name the home of the line", () => {
  expect(homeOf({ list: addForChip("next", TODAY)! })).toBe("My tasks");
  expect(homeOf({})).toBe("To sort");
});

it("My tasks draws the shared line, and loads the store only with the flag on", () => {
  const row = readFileSync(resolve(__dirname, "../../projects/components/MyTasksAdd.tsx"), "utf-8");
  expect(row).toMatch(/<CaptureLine control=\{goes\}/);
  expect(row).toMatch(/plainFlowOn\(\)\.then\(\(yes\) => \(yes \? ensureLive\(\) : undefined\)\)/);
});
