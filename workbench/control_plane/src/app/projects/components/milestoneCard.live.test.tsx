/**
 * The page of a milestone, RUN in the real task card (WS-39 SP-8b).
 *
 * The other tests of the page read the rules or the source. These run
 * `TaskBody`, the hook and each draft field over a fake server whose answers
 * the test holds. The rule that they hold: the text of a member is never lost,
 * and it never lands on another milestone.
 */
import { miniDocument, MiniElement, MiniEvent } from "@/lib/testing/miniDom";

import { act, createElement, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { projectsApi } from "../lib/api";
import { knownMilestoneType, rememberEpicTypes, rememberMilestoneType } from "../lib/milestonePage";
import { onlyOpen } from "./useRereadOnPlan";
import { useTaskWrites } from "./useTaskWrites";
import { TaskBody } from "./TaskBody";

interface Held {
  id: string;
  body: { epic_contract: Record<string, unknown> };
  version: string;
  answer: () => Promise<void>;
  refuse: (status: number, message?: string) => Promise<void>;
}

const server = vi.hoisted(() => ({
  contracts: new Map<string, { version: string; epic_contract: Record<string, unknown> }>(),
  puts: [] as unknown[],
  entries: [] as unknown[],
  failRead: false,
  failTask: false as boolean | string,
  subtasks: [] as unknown[],
  holdTask: false,
  archived: false as boolean | "held",
  releaseNode: null as null | (() => void),
  types: [] as unknown[],
  holdRead: "",
  releaseRead: null as null | (() => void),
  patches: [] as Record<string, unknown>[],
  toasts: [] as { title: string; description?: string; action?: { onClick: () => void } }[],
  rollup: null as unknown,
}));

vi.mock("@/components/ui/Toast", async (load) => ({
  ...(await load<object>()),
  useToast: () => ({
    show: (spec: { title: string; description?: string }) => void server.toasts.push(spec),
    dismiss: () => {},
    promise: <T,>(work: Promise<T>) => work,
  }),
}));

// The entries that the card records, so a test can run Undo and Redo.
vi.mock("@/components/UndoProvider", async (load) => {
  const actual = await load<typeof import("@/components/UndoProvider")>();
  return {
    ...actual,
    useUndo: () => ({
      ...actual.useUndo(),
      record: (entry: unknown) => void server.entries.push(entry),
    }),
  };
});

vi.mock("../lib/api", async (load) => {
  const never = () => new Promise(() => {});
  const fake = (own: Record<string, unknown>) =>
    new Proxy(own, { get: (t, k) => (k in t ? t[k as string] : never) });
  const actual = await load<Record<string, unknown>>();
  return {
    ...actual,
    attachmentsApi: fake({ list: async () => ({ rows: [] }) }),
    watchersApi: fake({}),
    projectsApi: fake({
      MAX_TIMELINE_PAGE: 100,
      task: async (id: string) => {
        if (server.holdTask) await never();
        if (server.failTask) {
          throw new Error(server.failTask === true ? "The gateway did not answer." : server.failTask);
        }
        return { ...row(id), time_spent_mins: 0, rollup: server.rollup };
      },
      types: async () => ({ rows: server.types }),
      timeline: async () => ({ rows: [], total: 0 }),
      relations: async () => ({ subtasks: server.subtasks, links: [], progress: null }),
      node: () =>
        server.archived === "held"
          ? new Promise((done) => {
              server.releaseNode = () => done({ archived_at: "2026-01-01" });
            })
          : Promise.resolve({ archived_at: server.archived ? "2026-01-01" : null }),
      milestoneContract: async (id: string) => {
        if (server.failRead) throw new Error("The gateway did not answer.");
        if (server.holdRead === id) {
          await new Promise<void>((done) => {
            server.releaseRead = done;
          });
        }
        return structuredClone(server.contracts.get(id));
      },
      patchTask: async (id: string, patch: Record<string, unknown>) => {
        server.patches.push({ id, ...patch });
        return { ...row(id), ...patch };
      },
      saveMilestoneContract: (id: string, body: Held["body"], version: string) =>
        new Promise((resolve, reject) => {
          server.puts.push({
            id,
            body,
            version,
            answer: async () => {
              const next = {
                version: `${version}+`,
                epic_contract: structuredClone(body.epic_contract),
              };
              server.contracts.set(id, next);
              resolve(structuredClone(next));
              await settle();
            },
            refuse: async (status: number, message = "Refused.") => {
              reject(Object.assign(new Error(message), { status }));
              await settle();
            },
          });
        }),
    }),
  };
});

function row(id: string, over: Record<string, unknown> = {}) {
  return {
    id,
    project_id: "p1",
    root_project_id: "p1",
    status_id: "s1",
    title: `Milestone ${id}`,
    updated_at: `${id}-1`,
    type_id: "epic-type",
    assignees: [],
    due_at: null,
    ...over,
  };
}

const contract = (id: string) => ({
  version: `${id}-1`,
  epic_contract: {
    outcome: `Outcome of ${id}`,
    out_of_scope: null,
    acceptance: [
      { id: `${id}-c1`, text: `First check of ${id}`, done: false, evidence: null },
      { id: `${id}-c2`, text: `Second check of ${id}`, done: false, evidence: null },
    ],
    risk_tier: "HIGH",
    appetite_credits: 5,
    appetite_review_hours: null,
    workstream: "WS-1",
    spec_link: null,
  },
});

const settle = () => act(() => new Promise<void>((done) => setTimeout(done, 5)));
const puts = () => server.puts as Held[];

// The host of the card, as `page.tsx` holds it: `setOpenTask(onlyOpen(fresh))`.
let open: { id: string } | null = null;
const changed = vi.fn((fresh: { id: string }) => {
  open = onlyOpen(fresh)(open);
});
let root: Root | null = null;
let box: MiniElement;

async function show(task: ReturnType<typeof row>) {
  open = task;
  await act(async () => {
    root!.render(
      createElement(TaskBody, {
        task,
        statuses: [{ id: "s1", name: "To do", category: "todo" }],
        onChanged: changed,
      } as never),
    );
  });
  await settle();
}

async function close() {
  await act(async () => root!.unmount());
  root = null;
  open = null;
  await settle();
}

const one = (selector: string) => {
  const found = miniDocument.querySelectorAll(selector)[0];
  if (!found) throw new Error(`nothing matches ${selector}`);
  return found;
};
const field = (label: string) => one(`[aria-label="${label}"]`);
const has = (selector: string) => miniDocument.querySelectorAll(selector).length > 0;

async function type(el: MiniElement, text: string) {
  // A browser says "text" for an input with no type, and React asks.
  if (el.localName === "input" && !el.type) el.setAttribute("type", "text");
  await act(async () => {
    el.focus();
    el.enter(text);
  });
}
async function leave(el: MiniElement) {
  await act(async () => {
    el.blur();
    el.dispatchEvent(new MiniEvent("focusout"));
  });
  await settle();
}
async function press(el: MiniElement) {
  await act(async () => el.press());
  await settle();
}

beforeEach(() => {
  server.contracts = new Map([
    ["A", contract("A")],
    ["B", contract("B")],
  ]);
  server.puts = [];
  server.entries = [];
  server.patches = [];
  server.toasts = [];
  server.failRead = false;
  server.failTask = false;
  server.subtasks = [];
  server.holdTask = false;
  server.types = [];
  server.holdRead = "";
  server.archived = false;
  server.rollup = {
    state: { code: "on_track", word: "On track", line: null },
    slices: { done: 0, total: 0 },
    estimate_mins: { done: 0, total: 0 },
    waits: { count: 0, items: [] },
    hidden: 0,
  };
  changed.mockClear();
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  vi.stubGlobal("requestAnimationFrame", (fn: () => void) => setTimeout(fn, 0));
  vi.stubGlobal("cancelAnimationFrame", (id: number) => clearTimeout(id));
  const style = () => ({ getPropertyValue: () => "", animationName: "none", animationDuration: "0s", transitionDuration: "0s" });
  vi.stubGlobal("getComputedStyle", style);
  Object.assign(window, {
    getComputedStyle: style,
    Element: MiniElement,
    Node: Object.getPrototypeOf(MiniElement),
  });
  Object.assign(window, {
    requestAnimationFrame: (fn: () => void) => setTimeout(fn, 0),
    location: new URL("http://localhost/projects"),
    history: { replaceState() {}, pushState() {}, state: null },
  });
  box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
});

afterEach(async () => {
  if (root) await close();
  miniDocument.body.removeChild(box);
  vi.unstubAllGlobals();
});

describe("text typed during a save", () => {
  it("saves the newer text after the first save ends", async () => {
    await show(row("A"));
    await type(field("Outcome"), "one");
    await leave(field("Outcome"));
    await type(field("Outcome"), "one two");
    await leave(field("Outcome"));
    expect(puts()).toHaveLength(1);
    await puts()[0].answer();
    expect(puts()).toHaveLength(2);
    expect(puts()[1].body.epic_contract.outcome).toBe("one two");
    await puts()[1].answer();
    expect(field("Outcome").value).toBe("one two");
  });
});

describe("a switch of task during a save", () => {
  it("never puts the first milestone back on the card", async () => {
    await show(row("A"));
    await press(field("Tick First check of A"));
    await show(row("B"));
    changed.mockClear();
    await puts()[0].answer();
    // The row of A on the board still learns the change.
    expect(changed.mock.calls.map(([t]) => t.id)).toContain("A");
    expect(open?.id).toBe("B");
    expect(field("Outcome").value).toBe("Outcome of B");
  });

  it("sends a queued save to its own milestone, with its own contract", async () => {
    await show(row("A"));
    await press(field("Tick First check of A"));
    await press(field("Tick Second check of A"));
    await show(row("B"));
    await puts()[0].answer();
    expect(puts()).toHaveLength(2);
    const second = puts()[1];
    expect(second.id).toBe("A");
    expect(second.version).toBe("A-1+");
    expect(second.body.epic_contract.outcome).toBe("Outcome of A");
    expect((second.body.epic_contract.acceptance as { done: boolean }[]).map((c) => c.done)).toEqual([
      true,
      true,
    ]);
    await second.answer();
  });

  it("shows a late refusal in a toast that holds the text", async () => {
    await show(row("A"));
    await type(field("Outcome"), "my words");
    await leave(field("Outcome"));
    await show(row("B"));
    await puts()[0].refuse(422, "Too long.");
    const toast = server.toasts.find((t) => t.description?.includes("my words"));
    expect(toast?.title).toContain("Milestone A");
  });
});

describe("a close during a save", () => {
  it("still saves the text typed during the save, and does not open the card again", async () => {
    await show(row("A"));
    await type(field("Outcome"), "one");
    await leave(field("Outcome"));
    await type(field("Outcome"), "one two");
    await close();
    changed.mockClear();
    await puts()[0].answer();
    expect(puts()).toHaveLength(2);
    expect(puts()[1].id).toBe("A");
    expect(puts()[1].body.epic_contract.outcome).toBe("one two");
    await puts()[1].answer();
    expect(changed.mock.calls.map(([t]) => t.id)).toContain("A");
    expect(open).toBeNull();
  });

  it("saves text that no blur sent", async () => {
    await show(row("A"));
    await type(field("Outcome"), "never left the box");
    await close();
    expect(puts()).toHaveLength(1);
    expect(puts()[0].body.epic_contract.outcome).toBe("never left the box");
    await puts()[0].answer();
  });
});

describe("a failed second read", () => {
  it("keeps the form and the typed text", async () => {
    await show(row("A"));
    await type(field("Outcome"), "half a sentence");
    server.failRead = true;
    await show(row("A", { updated_at: "A-2" }));
    expect(field("Outcome").value).toBe("half a sentence");
    expect(miniDocument.body.textContent).toContain("Could not read the outcome");
  });
});

describe("the save waits for a good read", () => {
  it("writes nothing when the version is empty", async () => {
    server.contracts.set("A", { ...contract("A"), version: "" });
    await show(row("A"));
    await press(field("Tick First check of A"));
    expect(puts()).toHaveLength(0);
  });
});

describe("the date", () => {
  it("writes on blur, once, and not on each key", async () => {
    await show(row("A", { due_at: "2027-03-01T12:00:00Z" }));
    const date = field("Date of the milestone");
    await type(date, "0002-03-01");
    await type(date, "2027-03-09");
    expect(server.patches).toHaveLength(0);
    await leave(date);
    expect(server.patches).toHaveLength(1);
  });

  it("does not blame the date when the refresh fails", async () => {
    await show(row("A", { due_at: "2027-03-01T12:00:00Z" }));
    server.failTask = true;
    await type(field("Date of the milestone"), "2027-03-09");
    await leave(field("Date of the milestone"));
    const text = miniDocument.body.textContent;
    expect(text).not.toContain("Could not save the date");
    expect(text).toContain("Could not refresh");
  });
});

describe("an archived project", () => {
  it("shows no editing control before the answer", async () => {
    server.archived = "held";
    await show(row("A"));
    expect(has('[aria-label="Outcome"]')).toBe(false);
    expect(has('[aria-label="Add a check"]')).toBe(false);
    await act(async () => server.releaseNode!());
    await settle();
    expect(has('[aria-label="Add a check"]')).toBe(false);
  });
});

describe("Not included", () => {
  it("shows its refusal while More details is folded", async () => {
    await show(row("A"));
    const more = () =>
      miniDocument.querySelectorAll("button").find((b) => b.textContent.includes("More details"))!;
    await press(more());
    await type(field("Not included"), "the mobile app");
    await leave(field("Not included"));
    await press(more());
    await puts()[0].refuse(422, "Too long.");
    expect(one('[data-testid="out-of-scope"]').hasAttribute("hidden")).toBe(false);
  });
});

describe("the parts of the ordinary card", () => {
  it("keeps the estimate and the count that waits on a person", async () => {
    Object.assign(server.rollup as object, {
      slices: { done: 1, total: 2 },
      estimate_mins: { done: 60, total: 120 },
      waits: { count: 1, items: [] },
    });
    await show(row("A"));
    expect(miniDocument.body.textContent).toContain("1h of 2h");
    expect(miniDocument.body.textContent).toContain("1 waits on a person");
  });
});

describe("a removed check", () => {
  it("goes at once, and Undo puts the same check back", async () => {
    await show(row("A"));
    await press(field("Remove the check First check of A"));
    await puts()[0].answer();
    expect(puts()[0].body.epic_contract.acceptance).toHaveLength(1);
    const toast = server.toasts.find((t) => t.title === "Removed the check");
    await act(async () => toast!.action!.onClick());
    await settle();
    const back = puts()[1].body.epic_contract.acceptance as { id: string }[];
    expect(back.map((c) => c.id)).toEqual(["A-c1", "A-c2"]);
    await puts()[1].answer();
  });
});

describe("Undo of a removed check with typed evidence", () => {
  const CHECK = "First check of A";
  const box = () => field(`Evidence for ${CHECK}`);
  const acceptance = (at: number) =>
    puts()[at].body.epic_contract.acceptance as { id: string; evidence: string | null }[];
  const start = async () => {
    const seeded = contract("A");
    Object.assign(seeded.epic_contract.acceptance[0], { done: true, evidence: "Old" });
    server.contracts.set("A", seeded);
    await show(row("A"));
  };
  /** Answers each save in turn, and presses Undo when the removal is in. */
  const undoAfterRemoval = async () => {
    let at = 0;
    for (; at < puts().length; at += 1) await puts()[at].answer();
    const toast = server.toasts.find((t) => t.title === "Removed the check");
    await act(async () => toast!.action!.onClick());
    await settle();
    for (; at < puts().length; at += 1) await puts()[at].answer();
    return acceptance(puts().length - 1).find((c) => c.id === "A-c1")?.evidence;
  };
  const lost = () => server.toasts.filter((t) => t.title.startsWith("Not saved"));
  const remove = () => press(field(`Remove the check ${CHECK}`));

  it("puts the typed text back after a quick save", async () => {
    await start();
    await type(box(), "New");
    await leave(box());
    await remove();
    expect(await undoAfterRemoval()).toBe("New");
    expect(lost()).toEqual([]);
  });

  it("puts back the text typed during a slow save", async () => {
    await start();
    await type(box(), "New");
    await leave(box());
    await type(box(), "New and more");
    await leave(box());
    await remove();
    expect(await undoAfterRemoval()).toBe("New and more");
    expect(lost()).toEqual([]);
  });

  it("puts the typed text back with no blur before the press", async () => {
    await start();
    await type(box(), "New");
    await remove();
    expect(await undoAfterRemoval()).toBe("New");
    expect(lost()).toEqual([]);
  });

  it("puts the typed text back after the card closed", async () => {
    await start();
    await type(box(), "New");
    await leave(box());
    await type(box(), "New and more");
    await leave(box());
    await remove();
    await close();
    expect(await undoAfterRemoval()).toBe("New and more");
    expect(lost()).toEqual([]);
  });

  it("keeps the check when the save of the text is refused", async () => {
    await start();
    await type(box(), "New");
    await leave(box());
    await remove();
    await puts()[0].refuse(422, "Too long.");
    expect(puts()).toHaveLength(1);
    expect((box() as unknown as { value: string }).value).toBe("New");
  });

  it("removes a check whose text was refused before, and names the text", async () => {
    await start();
    await type(box(), "New");
    await leave(box());
    await puts()[0].refuse(422, "Too long.");
    await remove();
    expect(puts()).toHaveLength(2);
    expect(acceptance(1).map((c) => c.id)).toEqual(["A-c2"]);
    await puts()[1].answer();
    expect(lost().some((t) => t.description?.includes("New"))).toBe(true);
  });
});

describe("Redo of a removed check", () => {
  type Entry = { undo: () => Promise<void>; redo: () => Promise<void> };
  const CHECK = "First check of A";
  const box = () => field(`Evidence for ${CHECK}`);

  /** Runs one act, and answers each save that it sends. */
  let answered = 0;
  const run = async (step: () => unknown) => {
    let done: unknown;
    await act(async () => void (done = step()));
    await settle();
    for (; answered < puts().length; answered += 1) await puts()[answered].answer();
    await act(async () => void (await done));
    await settle();
  };
  const removeThenUndo = async () => {
    answered = 0;
    const seeded = contract("A");
    Object.assign(seeded.epic_contract.acceptance[0], { done: true, evidence: "Old" });
    server.contracts.set("A", seeded);
    await show(row("A"));
    await run(() => field(`Remove the check ${CHECK}`).press());
    const entry = server.entries[0] as Entry;
    await run(() => entry.undo());
    return entry;
  };
  const kept = () =>
    (puts().at(-1)!.body.epic_contract.acceptance as { id: string; evidence: string }[]).find(
      (c) => c.id === "A-c1",
    )?.evidence;

  it.each([
    ["saved", true],
    ["not saved yet", false],
  ])("brings back evidence typed after the first Undo, %s", async (_name, saved) => {
    const entry = await removeThenUndo();
    await type(box(), "New");
    if (saved) await run(() => box().dispatchEvent(new MiniEvent("keydown", { key: "Enter" })));
    await run(() => entry.redo());
    await run(() => entry.undo());
    expect(kept()).toBe("New");
  });
});

describe("a refused add after the member left", () => {
  it("names the text in a toast", async () => {
    await show(row("A"));
    await type(field("Add a check"), "Mail arrives");
    await act(async () => {
      field("Add a check").dispatchEvent(new MiniEvent("keydown", { key: "Enter" }));
    });
    await settle();
    await show(row("B"));
    await puts()[0].refuse(422, "Too long.");
    expect(server.toasts.some((t) => t.description?.includes("Mail arrives"))).toBe(true);
  });
});

describe("the place of the summary", () => {
  it("is kept while the next milestone is read", async () => {
    await show(row("A"));
    server.holdTask = true;
    await show(row("B"));
    expect(miniDocument.body.textContent).not.toContain("Due");
    expect(has('[aria-label="Loading the milestone"]')).toBe(true);
    expect(has('[aria-label="Outcome"]')).toBe(false);
  });
});


// The host of the card, as `page.tsx` holds it: a write raises `reread`.
function Host({ on }: { on: boolean }) {
  const [reread, setReread] = useState(0);
  useTaskWrites(on, () => setReread((n) => n + 1));
  return createElement(TaskBody, {
    task: row("A"),
    statuses: [{ id: "s1", name: "To do", category: "todo" }],
    onChanged: changed,
    reread,
  } as never);
}

describe("a tick on the Plan tab or a move on the Board", () => {
  // The write of the Plan tab or the Board, through the real client.
  const tickElsewhere = async (on: boolean, before: () => void = () => {}) => {
    server.subtasks = [row("t1", { title: "Paint the wall", parent_task_id: "A" })];
    await act(async () => root!.render(createElement(Host, { on })));
    await settle();
    server.subtasks = [row("t1", { title: "Paint the door", parent_task_id: "A" })];
    before();
    Object.assign(server.rollup as object, { slices: { done: 1, total: 1 } });
    server.rollup = structuredClone(server.rollup);
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ id: "t1" })));
    const real = await vi.importActual<{ projectsApi: typeof projectsApi }>("../lib/api");
    await act(async () => {
      await real.projectsApi.patchTask("t1", { status_id: "s2" });
    });
    await settle();
    return miniDocument.body.textContent;
  };

  it("changes the summary and the tasks of the open milestone", async () => {
    const text = await tickElsewhere(true);
    expect(text).toContain("1 of 1 task done");
    expect(text).toContain("Paint the door");
    expect(text).not.toContain("Paint the wall");
  });

  it("keeps the card when the read fails, and says it in plain words", async () => {
    const text = await tickElsewhere(true, () => {
      server.failTask = "Failed to fetch";
    });
    expect(text).not.toContain("Failed to fetch");
    expect(text).toContain("Could not refresh the state and the counts. The connection dropped.");
    expect(field("Outcome")).toBeTruthy();
    server.failTask = false;
    const again = miniDocument
      .querySelectorAll("button")
      .find((b) => b.textContent.includes("Try again"));
    await press(again!);
    expect(miniDocument.body.textContent).not.toContain("Could not refresh");
    expect(miniDocument.body.textContent).toContain("1 of 1 task done");
  });

  it("reads nothing with the plan flag off", async () => {
    expect(await tickElsewhere(false)).not.toContain("1 of 1 task done");
  });
});

describe("a new time on the task", () => {
  it("reads the roll-up again, and the summary changes", async () => {
    await show(row("A"));
    server.rollup = {
      ...(server.rollup as object),
      slices: { done: 2, total: 3 },
      state: { code: "late", word: "Late", line: "The date passed." },
    };
    await show(row("A", { updated_at: "A-2" }));
    expect(miniDocument.body.textContent).toContain("2 of 3 tasks done");
    expect(miniDocument.body.textContent).toContain("The date passed.");
  });
});

describe("a refused save while another milestone still reads", () => {
  it("does not drop that read, so the other card shows its form", async () => {
    await show(row("A"));
    await press(field("Tick First check of A"));
    server.holdRead = "B";
    await show(row("B"));
    await puts()[0].refuse(422, "Too long.");
    server.holdRead = "";
    await act(async () => server.releaseRead!());
    await settle();
    // A new textarea holds its first value as `defaultValue` in this DOM.
    expect((field("Outcome") as unknown as { defaultValue: string }).defaultValue).toBe("Outcome of B");
    expect(miniDocument.body.textContent).toContain("First check of B");
  });
});

describe("a queued change of a check that another person reworded", () => {
  const reworded = () => {
    const next = contract("A");
    next.version = "A-9";
    next.epic_contract.acceptance[1].text = "Another check now";
    return next;
  };

  it.each([
    ["tick", "Tick Second check of A"],
    ["removal", "Remove the check Second check of A"],
  ])("sends no %s", async (_name, label) => {
    await show(row("A"));
    await press(field("Tick First check of A"));
    await press(field(label));
    // The first save meets a newer version, reads again and sends once more.
    server.contracts.set("A", reworded());
    await puts()[0].refuse(412);
    await puts()[1].answer();
    expect(puts()).toHaveLength(2);
    expect(miniDocument.body.textContent).toContain("Somebody else changed this check");
  });
});

describe("a failed first read of a milestone", () => {
  const types = (label: string) => [
    { id: "epic-type", name: "Epic", label, is_epic: true, is_system: true },
  ];
  const retry = () =>
    miniDocument.querySelectorAll("button").find((b) => b.textContent.includes("Try again"));

  it("says so, and Try again draws the page", async () => {
    server.types = types("Milestone");
    server.failTask = true;
    await show(row("A"));
    expect(miniDocument.body.textContent).toContain("Could not read this milestone");
    server.failTask = false;
    await press(retry()!);
    expect(has('[data-testid="milestone-summary"]')).toBe(true);
    expect(miniDocument.body.textContent).not.toContain("Could not read this milestone");
  });

  it("words a lost connection, and never shows the raw text", async () => {
    server.types = types("Milestone");
    server.failTask = "Failed to fetch";
    await show(row("A"));
    expect(miniDocument.body.textContent).toContain("The connection dropped.");
    expect(miniDocument.body.textContent).not.toContain("Failed to fetch");
  });

  it("says nothing with the plan flag off", async () => {
    server.types = types("Epic");
    server.failTask = true;
    await show(row("A"));
    expect(miniDocument.body.textContent).not.toContain("Could not read this milestone");
  });
});

const WAIT_WORDS = "You can add a task when this milestone has loaded.";

describe("a milestone card draws its late parts together", () => {
  const body = () => miniDocument.querySelectorAll("[data-card-body]")[0]!;
  const hidden = () => body().hasAttribute("hidden");
  // The agent routes are off, so the agent block answers at once.
  const agentOff = () => vi.stubGlobal("fetch", async () => new Response("{}", { status: 404 }));
  beforeEach(() => rememberMilestoneType("epic-type", true));

  it("waits for the contract, then draws once", async () => {
    agentOff();
    server.holdRead = "A";
    await show(row("A"));
    expect(hidden()).toBe(true);
    expect(has('[aria-label="Loading the milestone"]')).toBe(true);
    await act(async () => server.releaseRead!());
    await settle();
    expect(hidden()).toBe(false);
    expect(has('[aria-label="Loading the milestone"]')).toBe(false);
  });

  it("waits for the agent block", async () => {
    await show(row("A"));
    expect(hidden()).toBe(true);
  });

  it("does not hide again for a later read", async () => {
    agentOff();
    await show(row("A"));
    server.holdRead = "A";
    await show(row("A", { updated_at: "A-2" }));
    expect(hidden()).toBe(false);
  });

  it("draws a type that it does not know, and never hides it", async () => {
    agentOff();
    server.holdRead = "A";
    await show(row("A", { type_id: "cold-type" }));
    expect(hidden()).toBe(false);
  });

  it("never hides an open task whose type becomes a milestone", async () => {
    agentOff();
    server.rollup = { slices: { done: 0, total: 0 } };
    await show(row("A", { type_id: "plain-type" }));
    server.rollup = structuredClone({ ...(server.rollup as object), state: null });
    server.holdRead = "A";
    await show(row("A", { updated_at: "A-2" }));
    expect(hidden()).toBe(false);
  });

  it("shows the card when the read of the task fails, and keeps it shown", async () => {
    server.types = [{ id: "epic-type", name: "Epic", label: "Milestone", is_system: true, is_epic: true }];
    // The agent block never answers here, so only the failed read can draw.
    server.failTask = true;
    await show(row("A"));
    expect(hidden()).toBe(false);
    server.failTask = false;
    server.holdRead = "A";
    const again = miniDocument.querySelectorAll("button").filter((b) => b.textContent === "Try again");
    await press(again[0]!);
    expect(hidden()).toBe(false);
  });

  it("never waits longer than 15 seconds", async () => {
    vi.useFakeTimers();
    try {
      server.holdTask = true;
      await act(async () => {
        root!.render(
          createElement(TaskBody, {
            task: row("A"),
            statuses: [{ id: "s1", name: "To do", category: "todo" }],
            onChanged: changed,
          } as never),
        );
      });
      await act(() => vi.advanceTimersByTimeAsync(14_000));
      expect(hidden()).toBe(true);
      expect(miniDocument.body.textContent).not.toContain(WAIT_WORDS);
      await act(() => vi.advanceTimersByTimeAsync(1_500));
      expect(hidden()).toBe(false);
      // The Task button is off, and the card says why.
      expect(miniDocument.body.textContent).toContain(WAIT_WORDS);
    } finally {
      vi.useRealTimers();
    }
  });

  it("never hides a task with the flag off", async () => {
    server.rollup = { slices: { done: 0, total: 0 } };
    await show(row("P", { type_id: "plain-type" }));
    expect(hidden()).toBe(false);
  });
});

describe("the types of a project", () => {
  const types = (label: string) => [
    { id: "t-epic", name: "Epic", label, is_system: true, is_epic: true },
  ];

  it("name a milestone type only where the flag is on", () => {
    rememberEpicTypes(types("Epic"));
    expect(knownMilestoneType("t-epic")).toBe(false);
    rememberEpicTypes(types("Milestone"));
    expect(knownMilestoneType("t-epic")).toBe(true);
    rememberMilestoneType("t-epic", false);
  });
});
