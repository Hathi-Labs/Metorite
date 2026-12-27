/**
 * The filing of a capture line (WS-64 PF-3, `one_projects_app.md` §9f.6 items
 * 6 to 8): the capture saves at once, the filing waits, Undo sends nothing,
 * and a refusal leaves the task in To sort.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  apiCapture: vi.fn(), apiCaptureLines: vi.fn(), apiMoveTask: vi.fn(), apiOrganize: vi.fn(), fetchProjects: vi.fn(), fetchMyRoot: vi.fn(), fetchAreas: vi.fn(),
}));
vi.mock("@/app/projects/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/app/projects/lib/api")>();
  return { ...actual, projectsApi: { ...actual.projectsApi, previewMove: vi.fn() } };
});

import { projectsApi } from "@/app/projects/lib/api";
import { dueInstantForDay } from "@/app/projects/lib/quickAdd";

import { apiCapture, apiCaptureLines, apiMoveTask, apiOrganize, fetchAreas, fetchMyRoot } from "./api";
import type { CaptureLineState } from "./captureLine";
import { PROMOTE_UNDO_MS } from "./promote";
import { useTaskStore } from "./taskStore";
import type { MyTask } from "./types";

const read = (rel: string) => readFileSync(resolve(__dirname, "../../..", rel), "utf-8");
const task = (over: Partial<MyTask> = {}): MyTask => ({
  id: "t1", source: "LOCAL", title: "Fix the site", disposition: "INBOX", isMine: true,
  createdAt: "2026-12-27T09:00:00Z", updatedAt: "2026-12-27T09:00:00Z", projectId: "root-1", ...over,
});
const line = (over: Partial<CaptureLineState> = {}): CaptureLineState => ({
  title: "Fix the site", project: { id: "p1", name: "Website redesign", kind: "project" }, offers: [],
  person: null, day: null, waitingPerson: null, filed: "kept", ...over,
});
const store = () => useTaskStore.getState();
const ids = () => store().items.map((i) => i.id);

beforeEach(() => {
  vi.useFakeTimers();
  vi.mocked(apiCapture).mockReset().mockResolvedValue(task());
  vi.mocked(apiOrganize).mockReset().mockResolvedValue(task({ projectId: "p1", disposition: "NEXT" }));
  vi.mocked(apiMoveTask).mockReset();
  vi.mocked(fetchMyRoot).mockResolvedValue(null as never);
  vi.mocked(fetchAreas).mockResolvedValue([]);
  vi.mocked(projectsApi.previewMove).mockReset().mockResolvedValue({ required_missing: [] } as never);
  useTaskStore.setState({ backend: "live", items: [], pendingPromote: null, promoteNotice: null, promoteDialog: null, syncFailure: null, lastCaptureIds: [] });
});
afterEach(() => {
  store().undoPromote();
  vi.useRealTimers();
});

describe("fileCapture", () => {
  it("saves at once, waits, then sends ONE organize request and no move", async () => {
    expect(await store().fileCapture(line({ day: "2027-01-04" }))).toBe("filing");
    expect(apiCapture).toHaveBeenCalledTimes(1);
    expect(apiCapture).toHaveBeenCalledWith("Fix the site", undefined, undefined, { dueAt: dueInstantForDay("2027-01-04"), isHardDate: true });
    expect(apiOrganize).not.toHaveBeenCalled();
    expect(store().pendingPromote?.filing?.waiting.title).toBe("Goes to Website redesign");
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(apiOrganize).toHaveBeenCalledTimes(1);
    expect(apiOrganize).toHaveBeenCalledWith("t1", {
      kind: "next", next_action: "Fix the site", project_id: "p1", filed: "kept", due_at: dueInstantForDay("2027-01-04"),
    });
    expect(apiMoveTask).not.toHaveBeenCalled();
    expect(store().items[0].disposition).toBe("NEXT");
    expect(store().promoteNotice).toMatchObject({ title: "Added to Website redesign", taskId: "t1" });
  });

  it("Undo sends nothing, and the task stays in To sort and says so", async () => {
    await store().fileCapture(line({ person: { email: "ravi@x.test", name: "Ravi" } }));
    expect(store().undoPromote()).toBe(true);
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS * 2);
    expect(apiOrganize).not.toHaveBeenCalled();
    expect(store().items[0]).toMatchObject({ id: "t1", disposition: "INBOX" });
    expect(store().promoteNotice).toMatchObject({ kept: true });
  });

  it("a refused filing leaves the task in To sort and names the project", async () => {
    vi.mocked(apiOrganize).mockRejectedValue(new Error("Only a project admin can add people"));
    await store().fileCapture(line());
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(store().items[0].disposition).toBe("INBOX");
    expect(store().syncFailure?.message).toBe("Couldn't add it to Website redesign: Only a project admin can add people. It stays in To sort.");
  });

  it("a project that needs a field opens the one dialog with the line in it", async () => {
    vi.mocked(projectsApi.previewMove).mockResolvedValue({ required_missing: [{ field_key: "cost" }] } as never);
    const want = line({ day: "2027-01-04" });
    expect(await store().fileCapture(want)).toBe("kept");
    expect(store().promoteDialog).toEqual({ id: "t1", destination: "p1", filing: want });
    expect(store().pendingPromote).toBeNull();
    expect(ids()).toEqual(["t1"]);
  });

  it("a failed check of the project leaves the task in To sort", async () => {
    vi.mocked(projectsApi.previewMove).mockRejectedValue(new Error("Not found"));
    expect(await store().fileCapture(line())).toBe("kept");
    expect(ids()).toEqual(["t1"]);
    expect(store().syncFailure?.message).toContain("It stays in To sort.");
    expect(store().pendingPromote).toBeNull();
  });

  it("no project is a plain capture with its date, and an Area is a move in my tree", async () => {
    expect(await store().fileCapture(line({ project: null, day: "2027-01-04", filed: "changed" }))).toBe("kept");
    await vi.advanceTimersByTimeAsync(0);
    expect(apiCapture).toHaveBeenCalledTimes(1);
    expect(vi.mocked(apiCapture).mock.calls[0]).toContainEqual({ dueAt: dueInstantForDay("2027-01-04"), isHardDate: true, filed: "changed" });
    expect(projectsApi.previewMove).not.toHaveBeenCalled();
    vi.mocked(apiMoveTask).mockResolvedValue(undefined as never);
    expect(await store().fileCapture(line({ project: { id: "a1", name: "Home", kind: "area" } }))).toBe("filed");
    expect(apiMoveTask).toHaveBeenCalledWith("t1", { projectId: "a1" });
    expect(apiOrganize).not.toHaveBeenCalled();
  });

  it("an Area answers what happened, so no Undo reaches an earlier capture", async () => {
    const home = line({ project: { id: "a1", name: "Home", kind: "area" } });
    vi.mocked(apiMoveTask).mockRejectedValue(new Error("offline"));
    expect(await store().fileCapture(home)).toBe("kept");
    expect(store().syncFailure?.message).toContain("It stays in To sort.");
    vi.mocked(apiCapture).mockRejectedValue(new Error("offline"));
    expect(await store().fileCapture(home)).toBe("failed");
  });

  it("a capture that failed says so, and files nothing", async () => {
    vi.mocked(apiCapture).mockRejectedValue(new Error("offline"));
    expect(await store().fileCapture(line())).toBe("failed");
    expect(store().syncFailure?.message).toBe("Couldn't capture it: offline");
    expect(projectsApi.previewMove).not.toHaveBeenCalled();
  });

  it("Undo in the toast of an older capture does not cancel the newer one", async () => {
    await store().fileCapture(line());
    const older = store().pendingPromote!.key;
    vi.mocked(apiCapture).mockResolvedValue(task({ id: "t2" }));
    await store().fileCapture(line());
    expect(store().undoPromote(older)).toBe(false);
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(vi.mocked(apiOrganize).mock.calls.map((c) => c[0])).toEqual(["t1", "t2"]);
  });

  it("the note of a reminder goes in the toast", async () => {
    await store().fileCapture(line(), { note: Promise.resolve("A reminder is set for 3 pm today.") });
    expect(store().pendingPromote?.filing?.waiting.description).toBe("A reminder is set for 3 pm today. Undo keeps it in To sort.");
  });
});

describe("one line and one set of hosts", () => {
  it("the field dialog of a line asks for no assignee, so it cannot drop one", () => {
    const src = read("app/tasks/components/PromoteDialog.tsx");
    expect(src).toContain("showAssignees: !filing");
    expect(read("app/projects/components/MoveTasksDialog.tsx")).toContain("showAssignees={promote.showAssignees ?? true}");
  });

  it("each capture box draws the shared line, and no box writes its own request", () => {
    for (const f of ["app/tasks/components/InboxView.tsx", "app/tasks/components/QuickCapture.tsx", "lib/shell/MyDayCapture.tsx"]) {
      expect(read(f), f).toMatch(/<CaptureLine\s/);
      expect(read(f), f).toMatch(/goes\.file\(/);
      expect(read(f), f).not.toMatch(/guessProject|apiOrganize/);
    }
  });

  it("the shell mounts the promote hosts once, and no page mounts them again", () => {
    for (const host of ["PromoteToast", "PromoteHost", "SyncFailureToast"]) {
      expect(read("components/AppShell.tsx").match(new RegExp(`<${host} />`, "g")), host).toHaveLength(1);
      for (const f of ["app/tasks/page.tsx", "app/projects/components/MyWorkHost.tsx", "app/calendar/page.tsx"]) {
        expect(read(f), `${f} ${host}`).not.toContain(`<${host} />`);
      }
    }
  });
});

describe("fileMany (item 9)", () => {
  const OPS = { id: "p2", name: "Ops", kind: "project" as const };
  const rows = (n: number) => Array.from({ length: n }, (_, i) => task({ id: `b${i + 1}`, title: `Line ${i + 1}` }));
  beforeEach(() => {
    vi.mocked(apiCaptureLines).mockReset().mockImplementation(async (lines) => rows(lines.length));
    vi.mocked(apiOrganize).mockImplementation(async (id) => task({ id, projectId: "p1", disposition: "NEXT" }));
  });

  it("saves in one request, files after the wait, and has one Undo for all", async () => {
    const three = [line({ title: "Line 1", day: "2027-01-04" }), line({ title: "Line 2", project: OPS }), line({ title: "Line 3", project: null, filed: "none" })];
    expect(await store().fileMany(three)).toBe("filing");
    expect(apiCaptureLines).toHaveBeenCalledTimes(1);
    expect(apiCaptureLines).toHaveBeenCalledWith([
      { title: "Line 1", dueAt: dueInstantForDay("2027-01-04") }, { title: "Line 2" }, { title: "Line 3", filed: "none" },
    ]);
    expect(store().pendingPromote?.ids).toEqual(["b1", "b2"]);
    expect(store().lastCaptureIds).toEqual([]);
    expect(store().pendingPromote?.filing?.waiting).toEqual({
      title: "2 tasks go to 2 projects", description: "Undo keeps them in To sort. 1 more stays in To sort.",
    });
    expect(apiOrganize).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(vi.mocked(apiOrganize).mock.calls.map(([id, b]) => [id, b.project_id])).toEqual([["b1", "p1"], ["b2", "p2"]]);
    expect(store().promoteNotice).toMatchObject({ title: "Added 2 tasks to 2 projects" });
    expect(store().promoteNotice).not.toHaveProperty("taskId");
  });

  it("Undo sends nothing, and each task stays in To sort", async () => {
    await store().fileMany([line(), line()]);
    expect(store().undoPromote()).toBe(true);
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS * 2);
    expect(apiOrganize).not.toHaveBeenCalled();
    expect(store().items.map((i) => [i.id, i.disposition])).toEqual([["b1", "INBOX"], ["b2", "INBOX"]]);
  });

  it("a task that is deleted while the batch waits is never filed, and the others are", async () => {
    await store().fileMany([line(), line(), line()]);
    expect(store().cancelPromoteFor(["b1"])).toBe(true);
    useTaskStore.setState((s) => ({ items: s.items.filter((i) => i.id !== "b2") }));
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(vi.mocked(apiOrganize).mock.calls.map(([id]) => id)).toEqual(["b3"]);
  });

  it("the waiting toast counts only what still waits, and a delete during the send stops that one", async () => {
    await store().fileMany([line(), line(), line()]);
    store().cancelPromoteFor(["b1"]);
    expect(store().pendingPromote?.filing?.waiting.title).toBe("2 tasks go to Website redesign");
    vi.mocked(apiOrganize).mockImplementation(async (id) => {
      useTaskStore.setState((s) => ({ items: s.items.filter((i) => i.id !== "b3") }));
      return task({ id, projectId: "p1", disposition: "NEXT" });
    });
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(vi.mocked(apiOrganize).mock.calls.map(([id]) => id)).toEqual(["b2"]);
    expect(store().syncFailure).toBeNull();
  });

  it("says why, when every line stays because its project needs a field", async () => {
    vi.mocked(projectsApi.previewMove).mockResolvedValue({ required_missing: [{}] } as never);
    expect(await store().fileMany([line({ project: OPS }), line({ project: OPS })])).toBe("kept");
    expect(store().promoteNotice).toMatchObject({ title: "2 tasks stay in To sort", description: "Ops needs a field first." });
  });

  it("a move of one task takes it out of the batch, and the rest is sent", async () => {
    await store().fileMany([line(), line()]);
    const commit = vi.fn().mockResolvedValue({ left: false, item: task({ id: "b1" }) });
    store().schedulePromote({ id: "b1", projectName: "Ops", commit });
    await vi.advanceTimersByTimeAsync(0);
    expect(vi.mocked(apiOrganize).mock.calls.map(([id]) => id)).toEqual(["b2"]);
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(commit).toHaveBeenCalledWith(["b1"]);
  });

  it("counts only what went in, and says what did not", async () => {
    vi.mocked(apiOrganize).mockImplementation(async (id) => {
      if (id === "b2") throw new Error("Only a project admin can add people");
      return task({ id, projectId: "p1", disposition: "NEXT" });
    });
    await store().fileMany([line(), line(), line()]);
    await vi.advanceTimersByTimeAsync(PROMOTE_UNDO_MS);
    expect(store().promoteNotice).toMatchObject({ title: "Added 2 tasks to Website redesign" });
    expect(store().syncFailure?.message).toBe("Couldn't add 1 of 3 tasks to the project: Only a project admin can add people. It stays in To sort.");
    expect(store().items.find((i) => i.id === "b2")?.disposition).toBe("INBOX");
  });

  it("a project that needs a field keeps its tasks in To sort, and the toast names it", async () => {
    vi.mocked(projectsApi.previewMove).mockImplementation(async (b) =>
      ({ required_missing: b.destination_project_id === "p2" ? [{}] : [] }) as never);
    await store().fileMany([line(), line({ project: OPS }), line({ project: OPS })]);
    expect(projectsApi.previewMove).toHaveBeenCalledTimes(2);
    expect(store().pendingPromote?.ids).toEqual(["b1"]);
    expect(store().pendingPromote?.filing?.waiting.description).toBe("2 more stay in To sort. Ops needs a field first. Undo keeps it in To sort.");
  });

  it("a failed save keeps nothing and says so, and lines with no project ask nothing", async () => {
    vi.mocked(apiCaptureLines).mockRejectedValueOnce(new Error("offline"));
    expect(await store().fileMany([line()])).toBe("failed");
    expect(store().syncFailure?.message).toBe("Couldn't add them: offline");
    expect(await store().fileMany([line({ project: null }), line({ project: null })])).toBe("kept");
    expect(store().lastCaptureIds).toEqual(["b1", "b2"]);
    expect(projectsApi.previewMove).not.toHaveBeenCalled();
    expect(store().pendingPromote).toBeNull();
  });

  it("an Area moves at once, with no window", async () => {
    vi.mocked(apiMoveTask).mockResolvedValue(undefined as never);
    expect(await store().fileMany([line({ project: { id: "a1", name: "Home", kind: "area" } })])).toBe("kept");
    expect(apiMoveTask).toHaveBeenCalledWith("b1", { projectId: "a1" });
  });
});
