/**
 * WS-39 EM-3 and EM-4 — the repairs of the review. Each block names its
 * finding. A component runs with the stand-in hooks of `testHooks.ts`, because
 * `vitest.config.ts` runs in `node`, with no DOM.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { beforeEach, describe, expect, it, vi } from "vitest";

import { bindIdentity } from "@/lib/dataCache";
import { milestoneFlagOn, setMilestoneFlag } from "@/lib/planFlag";

import type { PlanRead } from "../lib/api";
import { CARD_PLACE, type RowNode, returnFocus, returnPlace, returnTarget } from "../lib/focusReturn";
import { askPlanFlag } from "../lib/milestoneProbe";
import { type TaskMenuContext, taskMenuItems } from "../lib/taskMenu";
import {
  FLAG_OFF_DETAIL, flagFromTypes, openLooseTasks, probePlan, readPlanFlag, serverField, undoToast,
} from "../lib/planView";
import { MilestoneDialog } from "./MilestoneDialog";
import { useMorePlanPages, useTick, PlanCanvas } from "./PlanCanvas";
import { PutInMilestoneDialog } from "./PutInMilestoneDialog";
import { KEY_LIFE_MS, answeredPlan, heldKey, usePlanUndo } from "./planActions";
import { useProjectLink } from "./useProjectLink";
import { onlyOpen, useRereadOnPlan } from "./useRereadOnPlan";
import { find, mount, settle } from "./testHooks";

const fake = vi.hoisted(() => ({
  toasts: [] as any[], // eslint-disable-line @typescript-eslint/no-explicit-any
  api: {} as Record<string, ReturnType<typeof vi.fn>>,
  resources: {} as Record<string, Record<string, unknown>>,
  plan: {} as Record<string, unknown>,
  reads: {} as Record<string, () => Promise<unknown>>,
}));

vi.mock("react", async (original) => ({
  ...(await original<typeof import("react")>()),
  ...(await import("./testHooks")).standIns,
}));
vi.mock("@/components/ui/Toast", () => ({ useToast: () => ({ show: (t: unknown) => fake.toasts.push(t) }) }));
vi.mock("@/components/UndoProvider", () => ({ useUndo: () => ({ record: () => {}, undoEntry: async () => {} }) }));
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: (key: string | null, fetcher: () => Promise<unknown>) => {
    if (key) fake.reads[key] = fetcher;
    const hit = Object.entries(fake.resources).find(([part]) => key?.includes(part));
    return { data: undefined, error: null, loading: false, refresh: () => {}, ...(hit?.[1] ?? {}) };
  },
}));
vi.mock("./usePlanRead", () => ({ usePlanRead: () => fake.plan }));
vi.mock("../lib/api", async (original) => ({
  ...(await original<typeof import("../lib/api")>()),
  projectsApi: fake.api,
}));

const SRC = fileURLToPath(new URL("../../..", import.meta.url));
const read = (rel: string) => readFileSync(join(SRC, rel), "utf8").replace(/\r\n/g, "\n");
const REPO = join(SRC, "..", "..", "..");
const py = (rel: string) => readFileSync(join(REPO, "apps/services/gateway/gateway/routes/projects", rel), "utf8");

const planRead = (over: Partial<PlanRead> = {}): PlanRead =>
  ({ milestones: [], tasks: [], milestones_hidden: 0, tasks_hidden: 0, next_cursor: null, archived: false, ...over }) as PlanRead;
const loose = (id: string, category = "todo") =>
  ({ id, title: id, project_id: "p", category, due_at: null }) as PlanRead["tasks"][number];
const milestone = { id: "m1", title: "Ship", project_id: "p", category: "open", slices: { done: 0, total: 1 }, hidden: 0, due_at: null, state: null };
const httpError = (status: number, detail: string) => Object.assign(new Error(detail), { status, detail });

beforeEach(() => {
  fake.toasts = [];
  fake.resources = {};
  fake.plan = { data: undefined, error: null, loading: true, refresh: () => {} };
  for (const key of Object.keys(fake.api)) delete fake.api[key];
});

describe("1 — only the flag-off 404 turns the flag off", () => {
  it("keeps a missing project apart from the flag", async () => {
    await expect(probePlan(async () => { throw httpError(404, "Project not found"); })).rejects.toThrow();
    await expect(readPlanFlag(async () => { throw httpError(404, "Project not found"); })).rejects.toThrow();
    expect(await readPlanFlag(async () => { throw httpError(404, "Not Found"); })).toBe(false);
    expect(await readPlanFlag(async () => { throw httpError(422, "cursor"); })).toBe(true);
  });
  it("pins the two texts of the gateway", () => {
    expect(py("plan_apply.py")).toContain(`HTTPException(status_code=404, detail="${FLAG_OFF_DETAIL}")`);
    expect(py("core.py")).toContain('HTTPException(status_code=404, detail="Project not found")');
  });
});

describe("2 — Undo reads the screens again", () => {
  it("calls after when the undo lands", async () => {
    fake.api.undoPlan = vi.fn(async () => ({ left: [], hidden: 0 }));
    const after = vi.fn();
    usePlanUndo(after)("plan-1", "Created");
    fake.toasts[0].action.onClick();
    await settle();
    expect(after).toHaveBeenCalledTimes(1);
  });
  it("wires each dialog, the three lenses and the open card", () => {
    const page = read("app/projects/page.tsx");
    const changed = page.slice(page.indexOf("planChangedRef.current = () =>"), page.indexOf("const planChanged = useCallback"));
    for (const door of ["setMyTasksVersion", "reloadItems", "refreshRef.current", "setPlanNonce"]) {
      expect(changed).toContain(door);
    }
    expect(page.match(/planChanged\(\);/g)).toHaveLength(2);
    expect(page.match(/onUndone=\{planChanged\}/g)).toHaveLength(2);
    expect(page).toContain("reread={planNonce}");
    expect(read("app/projects/components/TaskPanel.tsx")).toContain("reread={reread}");
    expect(read("app/projects/components/TaskBody.tsx")).toContain("useRereadOnPlan(\n    reread,");
  });
});

const putDialog = (over: object = {}) =>
  PutInMilestoneDialog({
    tasks: [{ id: "c", title: "Child", project_id: "p", parent_task_id: "m1", parent: null }],
    phone: false, onClose: () => {}, onDone: () => {}, onUndone: () => {}, onNew: () => {}, ...over,
  });
const words = (tree: unknown) => JSON.stringify(tree, (key, value) => (key === "_owner" ? undefined : value));

describe("3 — a failed plan read judges nothing", () => {
  it("shows the error with a retry, and no refusal", () => {
    const refresh = vi.fn();
    fake.plan = { data: undefined, error: "Gateway timeout", loading: false, refresh };
    const tree = mount(() => putDialog()).now();
    expect(words(tree)).toContain("Could not read the milestones.");
    expect(words(tree)).not.toContain("No open milestone");
    expect(words(tree)).not.toContain("data-left-out");
    find(tree, (el) => el.props.onClick === refresh)[0].props.onClick();
    expect(refresh).toHaveBeenCalled();
  });
});

describe("4 — the tasks and the lanes of a milestone", () => {
  const drawMilestone = async () => {
    const { renderToStaticMarkup } = await vi.importActual<typeof import("react-dom/server")>("react-dom/server");
    fake.plan = { data: { on: true, plan: planRead({ milestones: [milestone] as never }) }, error: null, refresh: () => {} };
    let html = "";
    mount(() => {
      const tree = PlanCanvas({
        projectId: "p", projectName: () => "P", archived: false, onOpenTask: () => {},
        onNewMilestone: () => {}, onPut: () => {},
      });
      // The milestone is its own component, so draw it in the same stand-in.
      const [section] = find(tree, (el) => typeof el.type === "function" && "milestone" in el.props);
      html = renderToStaticMarkup((section.type as (p: unknown) => any)(section.props)); // eslint-disable-line @typescript-eslint/no-explicit-any
      return tree;
    });
    return html;
  };
  const rows = { rows: [{ id: "t", title: "Paint", status_id: "s", due_at: null }], total: 1 };

  it("says that the tasks did not load", async () => {
    fake.resources = { "plan-tasks": { error: "Boom" }, "plan-lanes": { data: { rows: [] } } };
    expect(await drawMilestone()).toContain("Could not read the tasks. Boom");
  });
  it("offers no tick while the lanes are unknown", async () => {
    fake.resources = { "plan-tasks": { data: rows }, "plan-lanes": { error: "No lanes" } };
    const html = await drawMilestone();
    expect(html).toContain("Could not read the statuses");
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*aria-label="Mark Paint done"|<button[^>]*aria-label="Mark Paint done"[^>]*disabled=""/);
  });
  it("shows no row before the lanes answer", async () => {
    fake.resources = { "plan-tasks": { data: rows }, "plan-lanes": { loading: true } };
    expect(await drawMilestone()).not.toContain("Mark Paint done");
  });
  it("says how many more tasks there are", async () => {
    fake.resources = { "plan-tasks": { data: { rows: rows.rows, total: 130 } }, "plan-lanes": { data: { rows: [] } } };
    expect((await drawMilestone()).replace(/<!-- -->/g, "")).toContain("Showing 1 of 130 tasks.");
  });
});

describe("5 — the tasks you already have are the open ones", () => {
  const pages = (list: PlanRead["tasks"][]) =>
    vi.fn(async (cursor: string | null) => {
      const at = cursor ? Number(cursor) : 0;
      return { tasks: list[at] ?? [], next_cursor: at + 1 < list.length ? String(at + 1) : null };
    });
  it("walks past a first page of closed tasks", async () => {
    const got = await openLooseTasks(pages([[loose("a", "done")], [loose("b")]]), "p");
    expect(got.tasks.map((t) => t.id)).toEqual(["b"]);
    expect(got.cut).toBe(false);
  });
  it("stops at the cap and says that the list is cut", async () => {
    const readPage = pages(Array(40).fill([loose("x", "done")]));
    expect((await openLooseTasks(readPage, "p")).cut).toBe(true);
    expect(readPage).toHaveBeenCalledTimes(10);
  });
  it("shows the cut in the dialog", () => {
    fake.resources = { "plan-loose": { data: { tasks: [loose("b")], cut: true } } };
    const tree = mount(() =>
      MilestoneDialog({ projectId: "p", phone: false, initial: [{ id: "i", title: "I" }], onClose: () => {}, onCreated: () => {}, onUndone: () => {} }),
    ).now();
    expect(find(tree, (el) => el.props["data-list-cut"] === "")).toHaveLength(1);
  });
});

describe("6 — the flag belongs to one member", () => {
  it("clears with the cache", () => {
    bindIdentity("a@x.in", "org-a");
    setMilestoneFlag(true);
    bindIdentity("b@x.in", "org-b");
    expect(milestoneFlagOn()).toBe(false);
  });
});

describe("7 — the box of New > Task", () => {
  const page = read("app/projects/page.tsx");
  it("closes with a button, on another view and on an archived project", () => {
    expect(page).toContain('aria-label="Close the new task box"');
    expect(page).toContain("const composeView = `${selected?.id}|${app}|${mode}|${agentsOpen}`;");
    expect(page).toContain("const composeNow = archiveBarNow || composeAt === null ? null");
  });
  it("takes the caret on a second New > Task", () => {
    expect(page).toContain("requestAnimationFrame(() => composerRef.current?.focus());");
  });
});

describe("8 — a save in flight", () => {
  it("keeps the dialog open and reuses the key after a lost answer", async () => {
    const keys: string[] = [];
    let lose: () => void = () => {};
    fake.api.applyPlan = vi.fn((body: { idempotency_key: string }) => {
      keys.push(body.idempotency_key);
      return new Promise((_, reject) => { lose = () => reject(new Error("Failed to fetch")); });
    });
    fake.plan = { data: { on: true, plan: planRead({ milestones: [milestone] as never }) }, error: null, refresh: () => {} };
    const onClose = vi.fn();
    const open = () => mount(() => putDialog({ tasks: [{ id: "t", title: "T", project_id: "p", parent_task_id: null, parent: null }], onClose }));
    const pick = (tree: unknown) => find(tree as never, (el) => el.props["data-pick-milestone"] === "Ship")[0];
    const first = open();
    pick(first.now()).props.onClick();
    find(first.now(), (el) => el.props.open === true)[0].props.onClose();
    expect(onClose).not.toHaveBeenCalled();
    lose();
    await settle();
    // The member closes the dialog, opens it again and saves the same move.
    const second = open();
    pick(second.now()).props.onClick();
    expect(keys[1]).toBe(keys[0]);
    lose();
    await settle();
  });
  it("holds the New milestone dialog too", () => {
    fake.api.applyPlan = vi.fn(() => new Promise(() => {}));
    const onClose = vi.fn();
    const dialog = mount(() => MilestoneDialog({ projectId: "p", phone: false, onClose, onCreated: () => {}, onUndone: () => {} }));
    find(dialog.now(), (el) => el.props.placeholder === "For example: Online booking works")[0].props.onChange({ target: { value: "H" } });
    find(dialog.now(), (el) => el.type === "form")[0].props.onSubmit({ preventDefault: () => {} });
    find(dialog.now(), (el) => el.props.open === true)[0].props.onClose();
    expect(onClose).not.toHaveBeenCalled();
  });
  it("drops every key once the server answers a plan", () => {
    const key = heldKey("move to M");
    expect(heldKey("move to M")).toBe(key);
    answeredPlan();
    expect(heldKey("move to M")).not.toBe(key);
  });
  it("gives a key a short life", () => {
    const key = heldKey("old", 0);
    expect(heldKey("old", KEY_LIFE_MS - 1)).toBe(key);
    expect(heldKey("old", KEY_LIFE_MS)).not.toBe(key);
  });
});

describe("9 — a second tick is kept", () => {
  it("writes both rows, and marks each as busy", async () => {
    fake.api.task = vi.fn(async (id: string) => ({ id, title: id, project_id: "p", status_id: "o", subtasks: null }));
    fake.api.statuses = vi.fn(async () => ({ rows: [{ id: "o", category: "todo" }, { id: "d", category: "done" }] }));
    fake.api.patchTask = vi.fn(async () => ({}));
    fake.api.relations = vi.fn(async () => ({ progress: { done: 0, total: 0 } }));
    const hook = mount(() => useTick(() => {}));
    const a = hook.now().tick("a", false);
    const b = hook.now().tick("b", false);
    expect([...hook.now().busy]).toEqual(["a", "b"]);
    await Promise.all([a, b]);
    expect(fake.api.patchTask.mock.calls.map((call) => call[0])).toEqual(["a", "b"]);
    expect(hook.now().busy.size).toBe(0);
  });
});

describe("P3", () => {
  it("keeps the later pages over a new read of the plan", async () => {
    fake.api.projectPlan = vi.fn(async () => ({ tasks: [loose("b")], next_cursor: null }));
    let plan = planRead({ tasks: [loose("a")], next_cursor: "2" });
    const hook = mount(() => useMorePlanPages("p", plan));
    await hook.now().loadMore();
    expect(hook.now().rows.map((t) => t.id)).toEqual(["a", "b"]);
    plan = planRead({ tasks: [loose("a")], next_cursor: "2" });
    hook.render();
    await settle();
    expect(hook.now().rows.map((t) => t.id)).toEqual(["a", "b"]);
    expect(fake.api.projectPlan).toHaveBeenCalledTimes(2);
  });
  it("asks the flag through the one cache", () => {
    const probe = read("app/projects/lib/milestoneProbe.ts");
    expect(probe).toContain('await read(projectsKey("tree"), () => projectsApi.tree())');
    expect(probe).toContain("useCachedResource(wanted ? FLAG_KEY : null, askPlanFlag)");
  });
  it("does not read a task title as a field", () => {
    expect(serverField("'Fix the date picker' cannot wait for its own milestone.")).toBe("form");
    expect(serverField("These tasks wait for each other in a loop, so none could start: Check the date.")).toBe("tasks");
    expect(serverField("The date is a calendar date, such as 2027-01-31.")).toBe("date");
  });
  it("says what the member cannot see after an undo", () => {
    expect(undoToast({ left: [], hidden: 2 }).title).toBe("Undone. You cannot see 2 tasks of this plan.");
  });
  it("offers no move on an archived project", () => {
    const page = read("app/projects/page.tsx");
    expect(page).toContain("const planActs = planOn && !archiveBarNow;");
    expect(page).not.toMatch(/onPutInMilestone=\{planOn/);
  });
});

const drawTree = (archived: boolean, milestones: unknown[]) => {
  fake.plan = { data: { on: true, plan: planRead({ milestones: milestones as never }) }, error: null, refresh: () => {} };
  return mount(() =>
    PlanCanvas({
      projectId: "p", projectName: () => "P", archived, onOpenTask: () => {},
      onNewMilestone: () => {}, onPut: () => {},
    }),
  ).now();
};
const section = (tree: unknown) =>
  find(tree as never, (el) => typeof el.type === "function" && "milestone" in el.props)[0];
const markup = async (tree: unknown) => {
  const { renderToStaticMarkup } = await vi.importActual<typeof import("react-dom/server")>("react-dom/server");
  const el = section(tree);
  let html = "";
  mount(() => {
    html = renderToStaticMarkup((el.type as (p: unknown) => any)(el.props)); // eslint-disable-line @typescript-eslint/no-explicit-any
  });
  return html;
};

describe("B — an archived project shows the tasks of a milestone", () => {
  const paramsOf = async (archived: boolean) => {
    fake.reads = {};
    fake.api.tasks = vi.fn(async () => ({ rows: [], total: 0 }));
    fake.api.statuses = vi.fn(async () => ({ rows: [] }));
    await markup(drawTree(archived, [milestone]));
    await fake.reads[Object.keys(fake.reads).find((key) => key.includes("plan-tasks"))!]();
    return fake.api.tasks.mock.calls[0][0];
  };
  it("asks for the archived tasks there", async () => {
    expect((await paramsOf(true)).include_archived).toBe(true);
  });
  it("asks for no archived task on a live project", async () => {
    expect((await paramsOf(false)).include_archived).toBeUndefined();
  });
});

describe("C — a tick with open subtasks asks first", () => {
  it("reads the count from the relations and writes nothing before the answer", async () => {
    fake.api.task = vi.fn(async () => ({ id: "a", title: "A", project_id: "p", status_id: "o" }));
    fake.api.statuses = vi.fn(async () => ({ rows: [{ id: "o", category: "todo" }, { id: "d", category: "done" }] }));
    fake.api.relations = vi.fn(async () => ({ progress: { done: 1, total: 3 } }));
    fake.api.patchTask = vi.fn(async () => ({}));
    const hook = mount(() => useTick(() => {}));
    void hook.now().tick("a", false);
    await settle();
    expect((hook.now().dialog as { props: { open: number } }).props.open).toBe(2);
    expect(fake.api.patchTask).not.toHaveBeenCalled();
  });
});

describe("E — a child with subtasks says so", () => {
  it("draws the count chip of a board card", async () => {
    fake.resources = {
      "plan-tasks": { data: { rows: [{ id: "t", title: "Paint", status_id: "s", due_at: null, subtasks: { done: 1, total: 3 } }], total: 1 } },
      "plan-lanes": { data: { rows: [] } },
    };
    const html = await markup(drawTree(false, [milestone]));
    expect(html).toContain("1/3");
    expect(html).toContain("No date");
    expect(html).toContain('data-task-row="t"');
  });
});

/** A small stand-in for the rows of a list. */
function rows(ids: string[]) {
  const page = { focused: null as null | object };
  const list = {
    isConnected: true,
    ids,
    querySelectorAll: () => list.ids.map(row),
    querySelector: (selector: string) => {
      const id = /="(.*)"/.exec(selector)?.[1] ?? "";
      return list.ids.includes(id) ? row(id) : null;
    },
  };
  const made = new Map<string, RowNode & { id: string }>();
  function row(id: string): RowNode & { id: string } {
    if (!made.has(id)) {
      made.set(id, {
        id, isConnected: true, tagName: "LI", parentElement: list,
        getAttribute: () => id, matches: () => true, setAttribute: () => {},
        querySelector: () => null, querySelectorAll: () => [],
        focus() { page.focused = this; },
      } as unknown as RowNode & { id: string });
    }
    return made.get(id)!;
  }
  const root = { querySelector: list.querySelector };
  return { list, root, page, row };
}

describe("G — the focus goes back to the row", () => {
  it("takes the row, then the next one, then the one before", () => {
    const dom = rows(["a", "b", "c"]);
    const place = returnPlace("b", dom.root);
    expect(place.ids).toEqual(["b", "c", "a"]);
    expect((returnTarget(place, dom.root) as { id: string } | null)?.id).toBe("b");
    dom.list.ids = ["a", "c"];
    expect((returnTarget(place, dom.root) as { id: string } | null)?.id).toBe("c");
  });
  it("gives it again when the row moves away", () => {
    vi.useFakeTimers();
    const dom = rows(["a", "b"]);
    const body = { tagName: "BODY", isConnected: true };
    const doc = {
      body,
      addEventListener: () => {},
      removeEventListener: () => {},
      querySelector: dom.root.querySelector,
      get activeElement() {
        const at = dom.page.focused as { id?: string } | null;
        return at && dom.list.ids.includes(at.id ?? "") ? at : body;
      },
    } as unknown as Document;
    returnFocus(returnPlace("a", dom.root), doc);
    vi.advanceTimersByTime(200);
    expect((dom.page.focused as { id: string }).id).toBe("a");
    dom.list.ids = ["b"];
    vi.advanceTimersByTime(200);
    expect((dom.page.focused as { id: string }).id).toBe("b");
    vi.useRealTimers();
  });
  it("is wired at the dialog, the board, the list and the plan", () => {
    const page = read("app/projects/page.tsx");
    expect(page).toContain("returnFocus(putFrom.current);");
    expect(page).toContain("onPut={openPutting}");
    expect(read("app/projects/components/TaskBoard.tsx")).toContain("data-task-row={task.id}");
    expect(read("app/projects/components/TaskList.tsx")).toContain("data-task-row={task.id}");
  });
});

describe("H — the flag costs no failed request", () => {
  const types = (label: string) => ({ rows: [{ name: "Epic", label, is_system: true, is_epic: true }] });
  it("reads the label of the built-in type", () => {
    expect(flagFromTypes(types("Milestone").rows)).toBe(true);
    expect(flagFromTypes(types("Epic").rows)).toBe(false);
    expect(flagFromTypes([{ name: "Task", label: "Task" }])).toBeNull();
  });
  it("asks the types, and never the plan route", async () => {
    bindIdentity("h@x.in", "org-h");
    fake.api.tree = vi.fn(async () => ({ rows: [{ id: "n" }] }));
    fake.api.types = vi.fn(async () => types("Epic"));
    fake.api.projectPlan = vi.fn();
    expect(await askPlanFlag()).toEqual({ on: false });
    expect(fake.api.projectPlan).not.toHaveBeenCalled();
  });
});

describe("I — one primary button on the empty tab", () => {
  it("keeps New milestone secondary", () => {
    const tree = drawTree(false, []);
    const [button] = find(tree, (el) => el.props.children === "New milestone");
    expect(button.props.variant).toBe("secondary");
  });
});

describe("round 3 — a late card read", () => {
  const start = () => {
    let answer: (v: string) => void = () => {};
    const load = vi.fn(() => new Promise<string>((resolve) => { answer = resolve; }));
    const onRead = vi.fn();
    const props = { reread: 0, id: "a" };
    const hook = mount(() => useRereadOnPlan(props.reread, props.id, load, onRead, () => {}));
    props.reread = 1;
    hook.render();
    return { hook, props, onRead, answer: () => answer("fresh a") };
  };
  it("takes the answer while the card stays", async () => {
    const t = start();
    t.answer();
    await settle();
    expect(t.onRead).toHaveBeenCalledWith("fresh a");
  });
  it("drops the read that a newer one replaces", async () => {
    const answers: ((v: string) => void)[] = [];
    const load = () => new Promise<string>((resolve) => { answers.push(resolve); });
    const onRead = vi.fn();
    let reread = 0;
    const hook = mount(() => useRereadOnPlan(reread, "a", load, onRead, () => {}));
    for (reread of [1, 2]) hook.render();
    answers[1]("newer");
    answers[0]("older");
    await settle();
    expect(onRead.mock.calls).toEqual([["newer"]]);
  });
  it("drops it after the card closed", async () => {
    const t = start();
    t.hook.unmount();
    t.answer();
    await settle();
    expect(t.onRead).not.toHaveBeenCalled();
  });
  it("drops it after the card shows another task", async () => {
    const t = start();
    t.props.id = "b";
    t.hook.render();
    t.answer();
    await settle();
    expect(t.onRead).not.toHaveBeenCalled();
  });
  it("never reopens a card or swaps the open one", () => {
    const a = { id: "a" };
    expect(onlyOpen(a)(null)).toBeNull();
    expect(onlyOpen(a)({ id: "b" })).toEqual({ id: "b" });
    expect(onlyOpen(a)({ id: "a" })).toBe(a);
    expect(read("app/projects/page.tsx")).toContain("setOpenTask(onlyOpen(fresh));");
  });
});

const task = { id: "t", title: "T", project_id: "p", parent_task_id: null, parent: null };
const move = async (over: object, result: object) => {
  fake.api.applyPlan = vi.fn(async () => ({ plan_id: "x", moved: [{ id: "t", title: "T", moved_from: null }], unchanged: [], hidden: 0, ...result }));
  fake.plan = { data: { on: true, plan: planRead({ milestones: [milestone] as never }) }, error: null, refresh: () => {} };
  const dialog = mount(() => putDialog({ tasks: [task], ...over }));
  find(dialog.now() as never, (el) => el.props["data-pick-milestone"] === "Ship")[0].props.onClick();
  await settle();
};

describe("round 3 — a replay and an undo", () => {
  it("claims no new move when the server replays", async () => {
    await move({}, { replayed: true });
    expect(fake.toasts[0].title).toContain("was saved before");
  });
  it("keeps the selection on an undo", async () => {
    const onDone = vi.fn();
    const onUndone = vi.fn();
    fake.api.undoPlan = vi.fn(async () => ({ left: [], hidden: 0 }));
    await move({ onDone, onUndone }, { replayed: false });
    fake.toasts[0].action.onClick();
    await settle();
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(onUndone).toHaveBeenCalledTimes(1);
  });
});

describe("round 3 — the focus lets go", () => {
  const world = () => {
    const dom = rows(["a", "b"]);
    const listeners: Record<string, () => void> = {};
    const focused: unknown[] = [];
    const body = { tagName: "BODY", isConnected: true };
    const doc = {
      body,
      querySelector: dom.root.querySelector,
      get activeElement() { return body; },
      addEventListener: (name: string, run: () => void) => { listeners[name] = run; },
      removeEventListener: () => {},
    } as unknown as Document;
    const row = dom.row("a");
    row.focus = (options?: unknown) => void focused.push(options);
    return { dom, doc, listeners, focused };
  };
  it("never scrolls, and stops at the first key or pointer", () => {
    vi.useFakeTimers();
    for (const sign of ["pointerdown", "keydown"]) {
      const w = world();
      returnFocus(returnPlace("a", w.dom.root), w.doc);
      vi.advanceTimersByTime(100);
      expect(w.focused).toEqual([{ preventScroll: true }]);
      w.listeners[sign]();
      vi.advanceTimersByTime(1000);
      expect(w.focused).toHaveLength(1);
    }
    vi.useRealTimers();
  });
  it("goes back to the card when the card opened the dialog", () => {
    const button = { id: "menu" };
    const root = { querySelector: (selector: string) => (selector === CARD_PLACE.selector ? button : null) };
    expect(returnTarget(CARD_PLACE, root as never)).toBe(button);
    expect(read("app/projects/page.tsx")).toContain("putInMilestone([openTask.id], CARD_PLACE)");
  });
});

describe("round 3 — the rows of an archived project", () => {
  it("leaves out a task that a person archived by itself", async () => {
    fake.resources = {
      "plan-tasks": { data: { total: 2, rows: [
        { id: "t", title: "Paint", status_id: "s", due_at: null, archived_at: null },
        { id: "u", title: "Shelved", status_id: "s", due_at: null, archived_at: "2026-01-01" },
      ] } },
      "plan-lanes": { data: { rows: [] } },
    };
    const html = await markup(drawTree(true, [milestone]));
    expect(html).toContain("Paint");
    expect(html).not.toContain("Shelved");
    expect(html).not.toContain("data-more-tasks");
  });
});

describe("round 4 — a cut list in an archived project", () => {
  const paint = { id: "t", title: "Paint", status_id: "s", due_at: null, archived_at: null };
  const shelved = { ...paint, id: "u", title: "Shelved", archived_at: "2026-01-01" };
  const cut = async (archived: boolean, rows: object[]) => {
    fake.resources = { "plan-tasks": { data: { total: 130, rows } }, "plan-lanes": { data: { rows: [] } } };
    return (await markup(drawTree(archived, [milestone]))).replace(/<!-- -->/g, "");
  };
  it("claims no total, because the next pages can hold archived tasks", async () => {
    const html = await cut(true, [paint, shelved]);
    expect(html).toContain("There can be more tasks. Open the milestone to see them.");
    expect(html).not.toContain(" of 129");
  });
  it("does not say No tasks when a full page is archived", async () => {
    const html = await cut(true, [shelved]);
    expect(html).not.toContain("No tasks.");
    expect(html).toContain("data-more-tasks");
  });
  it("keeps the total on a live project", async () => {
    expect(await cut(false, [paint])).toContain("Showing 1 of 130 tasks.");
  });
});

describe("round 4 — the focus after New milestone from these", () => {
  it("returns to the row when the second dialog closes", () => {
    const page = read("app/projects/page.tsx");
    expect(page).toContain("setNewMilestone({ projectId, initial, from: putFrom.current });");
    expect(page).toContain("if (newMilestone.from) returnFocus(newMilestone.from);");
  });
});

describe("round 5 — Delete stays last in the menu of the task card", () => {
  const ctx = {
    task: { id: "t", status_id: "s", archived_at: null }, statuses: [], canSelect: false,
    selected: false, isOpen: true, canMoveToProject: true, canPutInMilestone: true,
    canDelete: true,
  } as unknown as TaskMenuContext;
  const drawn = (at: TaskMenuContext) => taskMenuItems(at).map((e) => (e.kind === "item" ? e.id : e.kind));

  it("draws Put in a milestone with Move, above Delete", () => {
    expect(drawn(ctx)).toEqual([
      "task.copyLink", "sep", "task.moveToProject", "task.putInMilestone", "sep", "task.delete",
    ]);
  });
  it("keeps it above Delete on the board menu too", () => {
    const all = drawn({ ...ctx, canArchive: true, canAskAgent: true } as TaskMenuContext);
    expect(all.indexOf("task.putInMilestone")).toBeLessThan(all.indexOf("task.delete"));
    expect(all.indexOf("task.askAgent")).toBeGreaterThan(all.indexOf("task.delete"));
  });
});

describe("round 6 — a link opens the Plan view", () => {
  const roots = [{ id: "p", children: [] }] as unknown as Parameters<typeof useProjectLink>[2];
  const visit = (view: string | null, flag: object) => {
    fake.resources = { "milestone-flag": flag as Record<string, unknown> };
    const link = { projectId: "p" as string | null, view };
    const onOpen = vi.fn();
    const onConsume = vi.fn(() => { link.projectId = null; link.view = null; });
    const hook = mount(() => useProjectLink(link.projectId, link.view, [...roots], onOpen, onConsume));
    return { hook, onOpen, onConsume };
  };
  const canvas = (t: ReturnType<typeof visit>) => t.onOpen.mock.calls.map((c) => c[1]);

  it("opens the Plan view where the flag is on, one time only", () => {
    const t = visit("plan", { data: { on: true } });
    t.hook.render();
    t.hook.render();
    expect(canvas(t)).toEqual(["plan"]);
    expect(t.onConsume).toHaveBeenCalledTimes(1);
  });
  it("waits for the flag, and then opens it", () => {
    const t = visit("plan", {});
    expect(t.onOpen).not.toHaveBeenCalled();
    fake.resources = { "milestone-flag": { data: { on: true } } };
    t.hook.render();
    expect(canvas(t)).toEqual(["plan"]);
  });
  it("opens the project alone with the flag off, a failed read or another value", () => {
    expect(canvas(visit("plan", { data: { on: false } }))).toEqual([null]);
    expect(canvas(visit("plan", { error: "Boom" }))).toEqual([null]);
    expect(canvas(visit("board", { data: { on: true } }))).toEqual([null]);
    expect(canvas(visit(null, {}))).toEqual([null]);
  });
  it("is wired at the page, which takes both keys out of the address", () => {
    const page = read("app/projects/page.tsx");
    expect(page).toContain("useProjectLink(");
    expect(page).toContain('searchParams.get("view")');
    expect(page).toContain('rest.delete("view");');
    expect(page).toContain("setChosenMode(canvas);");
  });
});

describe("round 3 — Load more and the walk take turns", () => {
  it("never runs two reads at once, and keeps both pages", async () => {
    const asked: { cursor: string | null; answer: (v: unknown) => void }[] = [];
    fake.api.projectPlan = vi.fn((_id: string, cursor: string | null) =>
      new Promise((answer) => { asked.push({ cursor, answer }); }));
    let plan = planRead({ tasks: [loose("a")], next_cursor: "2" });
    const hook = mount(() => useMorePlanPages("p", plan));
    const more = hook.now().loadMore();
    await settle();
    plan = planRead({ tasks: [loose("a")], next_cursor: "2" });
    hook.render();
    await settle();
    expect(asked).toHaveLength(1);
    asked[0].answer({ tasks: [loose("b")], next_cursor: null });
    await more;
    await settle();
    expect(asked).toHaveLength(2);
    asked[1].answer({ tasks: [loose("c")], next_cursor: null });
    await settle();
    expect(hook.now().rows.map((t) => t.id)).toEqual(["a", "c"]);
  });
});

describe("round 3 — a chosen task stays", () => {
  it("shows it after a new read drops it", () => {
    fake.resources = { "plan-loose": { data: { tasks: [loose("b")], cut: false } } };
    const dialog = mount(() =>
      MilestoneDialog({ projectId: "p", phone: false, onClose: () => {}, onCreated: () => {}, onUndone: () => {} }),
    );
    find(dialog.now(), (el) => el.props["data-milestone-more"] === "")[0].props.onClick();
    const boxes = () => find(dialog.now(), (el) => "checked" in el.props);
    boxes()[0].props.onChange();
    fake.resources = { "plan-loose": { data: { tasks: [], cut: false } } };
    expect(boxes()).toHaveLength(1);
    expect(boxes()[0].props.checked).toBe(true);
    expect(words(dialog.now())).toContain('"b"');
  });
});

describe("round 3 — a refusal with an unquoted title", () => {
  it("goes to the tasks, by the code of the server", () => {
    expect(serverField("Launch date is archived. Restore it first.", "task_refused")).toBe("tasks");
    expect(py("plan_apply.py")).toContain('TASK_REFUSED = "task_refused"');
    expect(read("app/projects/components/MilestoneDialog.tsx")).toContain("serverField(message, code)");
  });
});
