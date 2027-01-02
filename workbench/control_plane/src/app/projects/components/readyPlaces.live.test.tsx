/**
 * FORGE-READY, READY-1c (task 7330, `metorite_forge.md` §21.6 and §21.7): the
 * picker, the "Ask an agent" dialog and the card after the press. Y10 and Y11.
 *
 * The REAL `AgentRunPanel` and `AskAgentDialog` run on the small DOM of
 * `miniDom.ts`, with a `fetch` that answers as the gateway does. Each test
 * presses the real buttons. The words of a reason are the server's, so the
 * tests give words that no file of the app holds.
 *
 * Mutations, each one red here (run on 2026-12-31):
 * - `pickableRows` gives each row: "offers the ready place only";
 * - `readyMode` is true with no `ready` key: the group "the flag off";
 * - a row under the fold is a button: "no row there is a button";
 * - an answer shows for another task: "never shows for another";
 * - the Ask line drops `onRefused`: "reads the list again";
 * - `failureOf` drops the step: "shows the sentence and the step";
 * - READY-4: `readyOff` is always true: "starts a new session";
 * - READY-4: `readyOff` needs a connection: "with the flag off";
 * - READY-4: `start` takes an empty box of a change: "sends nothing";
 * - READY-4: the row drops the step: "a Resume that no computer can take";
 * - `room` counts in `awayStart`: "a machine that is only full";
 * - the move does not read the list first, or goes on after a release that
 *   failed: "ends nothing when", and "only while no agent took it".
 */
import { miniDocument, MiniEvent, type MiniElement } from "@/lib/testing/miniDom";

import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, describe, it, vi } from "vitest";

vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({ access: { email: "ana@x.test", capabilities: [], organization: { id: "o" } } }),
}));
vi.mock("@/hooks/usePhone", () => ({ usePhone: () => false }));
/** The one shared notice of the app. */
const notices = vi.hoisted(() => [] as { key?: string; variant?: string; title: string; description?: string }[]);
vi.mock("@/components/ui/Toast", () => ({ useToast: () => ({ show: (n: (typeof notices)[number]) => notices.push(n) }) }));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children?: unknown }) => createElement("a", { href, ...rest }, children as never),
}));
vi.mock("@/components/ui/ConfirmDialog", () => ({ default: () => null }));
// The chrome of the dialog needs a browser. Its content is the real one.
vi.mock("@/components/ui/Modal", () => ({
  default: (p: { open: boolean; description?: string; children?: unknown }) =>
    p.open ? createElement("div", { "data-modal": "" }, p.description ?? null, p.children as never) : null,
}));
vi.mock("@/components/ui/SelectButton", () => ({
  default: (p: { value: string; onChange: (v: string) => void; options: { value: string; label: string }[] }) =>
    createElement("div", { "data-select": p.value }, p.options.map((o) =>
      createElement("button", { key: o.value, "data-option": o.value, onClick: () => p.onChange(o.value) }, o.label))),
}));

import { MAX_SCOPE_TASKS, listMyAgents, placeScopeQuery } from "@/app/integrations/lib/agents";

import { BLOCK_COPY } from "../lib/agentBlockCopy";
import { BULK_STARTS, MAX_BULK_ASK, SPLIT_PROJECTS } from "../lib/askAgent";
import { AgentRunPanel } from "./AgentRunPanel";
import { attentionPage } from "../lib/needsAttention";
import { NeedsAttentionList } from "./NeedsAttentionList";
import { AskAgentDialog } from "./AskAgentDialog";
import { forgetPlaces } from "./useAgentPlaces";

type Row = Record<string, unknown>;
const ME = "ana@x.test";
const RUN = "run-1";
const NEXT = "run-2";
const task = (id = "task-1", project = "p-1") => ({ id, title: "Fix pump", task_number: 41, project_id: project, assignees: [] });

const conn = (id: string, name: string, place: Row = {}): Row => ({
  id, client_name: name, created_at: "2026-12-01T08:00:00Z", scopes: ["projects:read", "projects:write"],
  place: { name, detail: "Server", starts: "now", starts_text: "Starts right away", offer: true, order: 0, projects: ["p-1"], ...place },
});
const ready = (id: string, name: string, order = 0): Row => conn(id, name, { ready: true, order });
const notReady = (id: string, name: string, code: string, order = 5, place: Row = {}): Row =>
  conn(id, name, {
    ready: false, order, left: { code, text: `${name} says ${code}.`, step: `Do the ${code} step.` },
    starts_text: `${name} says ${code}.`, ...place,
  });
const EDITOR = notReady("editor", "Claude Code on Ingenuity", "not_a_place", 9, { starts: "when_open" });
const CLOUD = { cloud_place_id: "cp-1", name: "Claude cloud", detail: "Your Claude plan", kind: "claude_cloud", starts_text: "You press send" };

const theRun = (over: Row = {}): Row => ({
  id: RUN, task_id: "task-1", member_email: ME, status: "created", state: "queued", may_end: true,
  client_via: "mcp:claude.ai:claude-code", client_name: "Claude Code", connection_id: "a", created_at: new Date().toISOString(), ...over,
});

const world = {
  /** The connections, by the query of the read. `""` answers each other one. */
  lists: {} as Record<string, Row[] | number>,
  cloud: undefined as Row[] | undefined,
  /** `ready_mode` of the list (READY-4). */
  mode: false,
  /** The agent flag is off: the list answers 404. */
  noList: false,
  runs: [] as Row[],
  next: {} as Row,
  acts: [] as Row[],
  /** The answer of a start: a run, or the refusals in their order. */
  refusals: [] as Row[],
  held: false,
  /** The server has the answer of such a request, and the browser gets it later. */
  held_back: [] as { part: string; until: Promise<void> }[],
  /** The words of a 404 of the list. */
  gone: "No." as string,
  /** The silent machine of the agent, and the refusals of "Start again". */
  silent: [] as Row[],
};
const calls: { method: string; url: string; body: Row }[] = [];
const urls = (part: string, method = "GET") => calls.filter((c) => c.method === method && c.url.includes(part));

const one = (url: string): Row => world.runs.find((r) => url.includes(`/${r.id}`)) ?? world.runs[0];

function answer(url: string, method: string, body: Row): Response {
  const no = (status: number, detail: unknown = "No.") => Response.json({ detail }, { status });
  if (url.includes("agent-access/connections")) {
    const rows = world.lists[url.split("?")[1] ?? ""] ?? world.lists[""];
    if (world.noList) return no(404, "Not Found");
    if (typeof rows === "number") return no(rows, world.gone);
    return Response.json({ connections: rows, quick_start: true, ...(world.cloud ? { cloud_places: world.cloud } : {}), ...(world.mode ? { ready_mode: true } : {}) });
  }
  if (method === "POST" && /tasks\/[^/]+\/agent-runs$/.test(url)) {
    const refused = world.refusals.shift();
    if (refused) return no(Number(refused.status ?? 409), refused);
    world.next = theRun({ id: NEXT, connection_id: body.connection_id });
    world.runs = [world.next, ...world.runs.filter((r) => r.task_id !== "task-1")];
    return Response.json({ run: world.next, created: true });
  }
  if (method === "POST" && url.endsWith("/release")) {
    const run = one(url);
    if (world.held || run.status !== "created") return no(409, "An agent has this task, so nothing was stopped. To end it, open Details and press Release.");
    const ended = { ...run, status: "released", state: "released" };
    world.runs = world.runs.map((r) => (r.id === run.id ? ended : r));
    return Response.json({ run: ended, released: true });
  }
  if (url.endsWith("/resume")) {
    const refused = world.refusals.shift();
    return refused ? no(Number(refused.status ?? 409), refused) : Response.json({ run: one(url), resumed: true, created: true });
  }
  if (method === "POST" && url.endsWith("/activities")) {
    return Response.json({ run: one(url), activity: { id: "a-9", type: "prompt", seq: 9, content: body }, created: true });
  }
  if (url.includes("/silent-jobs")) return Response.json({ jobs: world.silent });
  if (url.endsWith("/restart-silent")) {
    const refused = world.refusals.shift();
    if (refused) return no(409, refused);
    world.runs = [theRun({ id: NEXT, connection_id: body.connection_id })];
    return Response.json({ run_id: NEXT });
  }
  if (url.includes("/lost-jobs")) return no(403);
  if (/tasks\/[^/]+\/agent-runs$/.test(url)) return Response.json({ rows: world.runs.filter((r) => url.includes(`${r.task_id}/`)) });
  if (url.includes("/agent-runs/")) return Response.json({ run: one(url), activities: world.acts });
  return no(404);
}

let root: Root;
let box: MiniElement;
/** The timers of each interval, so a test lets a minute go by. */
let ticks: { fn: () => void; ms: number }[] = [];
const store = new Map<string, string>();

const settle = async () => {
  for (let i = 0; i < 8; i += 1) await act(async () => { await new Promise((done) => setTimeout(done, 0)); });
};
const minute = async () => {
  await act(async () => ticks.filter((t) => t.ms === 60_000).forEach((t) => t.fn()));
  await settle();
};
/** Hold back each answer to *part*. The function that comes back lets them go. */
const holdBack = (part: string) => {
  let go = () => undefined as void;
  const one = { part, until: new Promise<void>((done) => { go = done; }) };
  world.held_back.push(one);
  return async () => {
    world.held_back = world.held_back.filter((h) => h !== one);
    go();
    await settle();
  };
};
const setHidden = (hidden: boolean) => void Object.assign(document, { hidden });
const text = () => box.textContent;
const all = (selector: string) => box.querySelectorAll(selector);
const button = (label: string | RegExp) =>
  all("button").find((b) => (typeof label === "string" ? b.textContent.trim() === label : label.test(b.textContent)));
const press = async (el: MiniElement | undefined) => {
  if (!el) throw new Error(`no button: ${text()}`);
  await act(async () => el.press());
  await settle();
};
const openPanel = async (of = task()) => {
  await act(async () => root.render(createElement(AgentRunPanel, { task: of as never })));
  await settle();
};
const openDialog = async (ids = ["task-1"], props: Row = {}) => {
  const tasks = ids.map((id) => ({ id, title: `Title ${id}`, projectId: "p-1" }));
  await act(async () => root.render(createElement(AskAgentDialog, { open: true, tasks, email: ME, onClose: () => undefined, ...props })));
  await settle();
};
/** The text of the box. React writes the first value of a textarea as its `defaultValue`. */
const typed = () => {
  const area = all("textarea")[0] as (MiniElement & { defaultValue?: string }) | undefined;
  return area ? area.value || area.defaultValue : null;
};
const type = (words: string) => act(async () => all("textarea")[0].enter(words));

beforeEach(() => {
  forgetPlaces();
  calls.length = 0;
  ticks = [];
  store.clear();
  Object.assign(world, { lists: { "": [] }, cloud: undefined, mode: false, noList: false, runs: [], next: {}, acts: [], refusals: [], held: false, silent: [], held_back: [], gone: "No." });
  notices.length = 0;
  setHidden(false);
  Object.assign(window, {
    localStorage: { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) },
    setInterval: (fn: () => void, ms: number) => { const t = { fn, ms }; ticks.push(t); return t; },
    clearInterval: (t: { fn: () => void; ms: number }) => { ticks = ticks.filter((one) => one !== t); },
  });
  vi.stubGlobal("requestAnimationFrame", (fn: () => void) => setTimeout(fn, 0));
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? (JSON.parse(String(init.body)) as Row) : {};
    calls.push({ method, url: String(url), body });
    const wait = world.held_back.find((h) => `${method} ${url}`.includes(h.part));
    const res = answer(String(url), method, body);
    await wait?.until;
    return res;
  });
  box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
});
afterEach(async () => {
  await act(async () => root.unmount());
  miniDocument.body.removeChild(box);
  vi.unstubAllGlobals();
});

const TWO_NOT = [notReady("out", "studio-box", "signed_out", 2), notReady("off", "old-laptop", "offline", 3, { starts: "offline" })];

describe("the picker of the task card (Y10)", () => {
  it("offers the ready place only, and starts there", async () => {
    world.lists[""] = [...TWO_NOT, ready("a", "metorite-home", 4), EDITOR];
    await openPanel();
    expect(button(/^Start$/)).toBeDefined();
    expect(text()).toContain("metorite-home");
    expect(button("Change")).toBeUndefined();
    expect(text()).not.toMatch(/Ingenuity|Send request|Nothing starts by itself|Waits until/);
    await press(button("Start"));
    expect(urls("agent-runs", "POST").map((c) => c.body.connection_id)).toEqual(["a"]);
  });

  it("folds the others into one line, with the server's words, and no row there is a button", async () => {
    world.lists[""] = [ready("a", "metorite-home"), ready("b", "aroh-dev-1", 1), ...TWO_NOT, EDITOR];
    world.cloud = [CLOUD];
    await openPanel();
    // With two ready places the line waits for the list.
    expect(text()).not.toContain("not ready");
    await press(button("Change"));
    const list = all("[data-agent-places]")[0].querySelectorAll("button").map((b) => b.textContent);
    expect(list).toHaveLength(3);
    expect(list.join()).toMatch(/metorite-home.*aroh-dev-1.*Claude cloud/);
    const fold = button("2 computers are not ready")!;
    expect(fold.getAttribute("aria-expanded")).toBe("false");
    expect(text()).not.toContain("studio-box");
    await press(fold);
    for (const words of ["studio-box says signed_out.", "Do the signed_out step.", "old-laptop says offline.", "Do the offline step."]) {
      expect(text()).toContain(words);
    }
    expect(all("[data-agent-not-ready]")[0].querySelectorAll("button, a")).toHaveLength(0);
    expect(text()).not.toContain("Ingenuity");
  });

  it("says 1 computer, and leaves out a row that the server does not offer", async () => {
    world.lists[""] = [ready("a", "metorite-home"), TWO_NOT[0], notReady("twin", "metorite-home", "offline", 8, { offer: false })];
    await openPanel();
    expect(button("1 computer is not ready")).toBeDefined();
  });

  it("with no ready place: the reason of each computer, no Start and no order", async () => {
    world.lists[""] = [...TWO_NOT, EDITOR];
    await openPanel();
    expect(text()).toContain("No computer can take this now");
    expect(text()).toContain("studio-box says signed_out.Do the signed_out step.");
    expect(text()).toContain("old-laptop says offline.");
    expect(all("button")).toHaveLength(0);
    expect(text()).not.toContain("Ingenuity");
    // A person can act on it: the page that connects a computer, or repairs one.
    expect(all("[data-agent-connect]").map((a) => a.getAttribute("href"))).toEqual(["/integrations?view=agents"]);
    // A computer that comes back shows with no press.
    world.lists[""] = [ready("off", "old-laptop"), TWO_NOT[0]];
    await minute();
    expect(button("Start")).toBeDefined();
    expect(urls("agent-runs", "POST")).toEqual([]);
  });

  it("with an editor sign-in only, no computer is known: the link that connects one", async () => {
    world.lists[""] = [EDITOR];
    await openPanel();
    expect(text()).toBe("Connect a machine");
  });

  it("counts the last choice of the member only when it is ready", async () => {
    store.set(`metorite.agent-ask:${ME}:p-1`, "out");
    world.lists[""] = [ready("a", "metorite-home"), ready("b", "aroh-dev-1", 1), TWO_NOT[0]];
    await openPanel();
    await press(button("Start"));
    expect(urls("agent-runs", "POST")[0].body.connection_id).toBe("a");
  });

  it("asks for the task, and the answer of one task never shows for another", async () => {
    world.lists = { "task_id=task-1": [ready("a", "metorite-home")], "task_id=task-2": [notReady("a", "metorite-home", "no_folder")] };
    await openPanel();
    expect(button("Start")).toBeDefined();
    const answered = holdBack("connections");
    await openPanel(task("task-2", "p-2"));
    // The read of the second task waits, so nobody can press, and no name shows.
    expect(button("Start")!.disabled).toBe(true);
    expect(text()).not.toContain("metorite-home");
    await answered();
    expect(text()).toContain("metorite-home says no_folder.");
    expect(button("Start")).toBeUndefined();
    // The kept answer of the first task still stands for that task.
    await openPanel();
    expect(button("Start")).toBeDefined();
    expect(urls("connections").map((c) => c.url.split("?")[1])).toEqual(["task_id=task-1", "task_id=task-2"]);
  });

  // Task 7427. Mutation: drop `!read.failed` from `stands`.
  it("a failed read of one task says nothing about the next task", async () => {
    world.lists = { "task_id=task-1": 503, "task_id=task-2": [ready("a", "metorite-home")] };
    await openPanel();
    const failed = text();
    const answered = holdBack("connections");
    await openPanel(task("task-2", "p-2"));
    expect(text()).not.toBe(failed);
    await answered();
    expect(button("Start")!.disabled).toBe(false);
  });

  // Task 7427. Mutation: drop the reset of `readFor` at the draw.
  it("a task that comes back is settled by its new read only", async () => {
    world.lists[""] = [ready("a", "metorite-home")];
    const settled: string[] = [];
    const show = async (id: string) => {
      await act(async () => root.render(createElement(AgentRunPanel, { task: task(id) as never, onSettled: (of: string) => settled.push(of) })));
      await settle();
    };
    await show("task-1");
    const answered = holdBack("agent-runs");
    await show("task-2");
    await show("task-1");
    expect(settled).toEqual(["task-1"]);
    await answered();
    expect(settled).toEqual(["task-1", "task-1"]);
  });

  it("a refusal shows the sentence and the step, reads the list again and keeps the words", async () => {
    world.lists[""] = [ready("a", "metorite-home"), ready("b", "aroh-dev-1", 1)];
    world.refusals = [{ error: "room", message: "metorite-home is packed.", step: "Come back later." }];
    await openPanel();
    await press(button(/Ask an agent to do/));
    await type("Fix the seal");
    world.lists[""] = [notReady("a", "metorite-home", "room"), ready("b", "aroh-dev-1", 1)];
    await press(button("Start on metorite-home"));
    expect(all('[role="alert"]')[0].textContent).toBe("metorite-home is packed. Come back later.");
    expect(typed()).toBe("Fix the seal");
    expect(urls("connections")).toHaveLength(2);
    expect(button("Start on aroh-dev-1")).toBeDefined();
    expect(button("1 computer is not ready")).toBeDefined();
  });

  it("a refusal that leaves no place keeps the words, and says the sentence one time", async () => {
    world.lists[""] = [ready("a", "metorite-home")];
    world.refusals = [{ error: "offline", message: "metorite-home says offline.", step: "Do the offline step." }];
    await openPanel();
    await press(button(/Ask an agent to do/));
    await type("Fix the seal");
    world.lists[""] = [notReady("a", "metorite-home", "offline")];
    await press(button("Start on metorite-home"));
    expect(typed()).toBe("Fix the seal");
    expect(text().split("metorite-home says offline.")).toHaveLength(2);
    expect(all("button")).toHaveLength(0);
  });
});

describe("the list of an open card", () => {
  it("shows a computer that a person repaired, and reads nothing in a hidden tab or after a close", async () => {
    world.lists[""] = [ready("a", "metorite-home"), TWO_NOT[0]];
    await openPanel();
    expect(button("Change")).toBeUndefined();
    setHidden(true);
    await minute();
    expect(urls("connections")).toHaveLength(1);
    setHidden(false);
    world.lists[""] = [ready("a", "metorite-home"), ready("out", "studio-box", 2)];
    await minute();
    expect(button("Change")).toBeDefined();
    // Each computer is ready now, so the card reads nothing more.
    await minute();
    expect(urls("connections")).toHaveLength(2);
  });

  it("stops the read when the card closes", async () => {
    world.lists[""] = [ready("a", "metorite-home"), TWO_NOT[0]];
    await openPanel();
    expect(ticks.filter((t) => t.ms === 60_000)).toHaveLength(1);
    await act(async () => root.render(null));
    expect(ticks.filter((t) => t.ms === 60_000)).toHaveLength(0);
  });

  it("keeps the box when the first ready place arrives while the person types", async () => {
    world.lists[""] = [ready("a", "metorite-home"), TWO_NOT[0]];
    await openPanel();
    await press(button(/Ask an agent to do/));
    await type("Fix the seal");
    const area = all("textarea")[0];
    world.lists[""] = [notReady("a", "metorite-home", "offline"), TWO_NOT[0]];
    await minute();
    expect(text()).toContain("No computer can take this now");
    // The same element is still there, so the browser keeps the focus and the caret.
    expect(all("textarea")[0]).toBe(area);
    world.lists[""] = [ready("a", "metorite-home"), TWO_NOT[0]];
    await minute();
    expect(button("Start on metorite-home")).toBeDefined();
    expect(all("textarea")[0]).toBe(area);
    expect(typed()).toBe("Fix the seal");
  });

  it("a late old answer replaces no newer one, on the screen or in the kept answer", async () => {
    world.lists[""] = [ready("a", "metorite-home"), TWO_NOT[0]];
    await openPanel();
    const old = holdBack("connections");
    await minute();
    world.held_back = [];
    world.lists[""] = [notReady("a", "metorite-home", "offline"), TWO_NOT[0]];
    await minute();
    expect(button("Start")).toBeUndefined();
    await old();
    expect(button("Start")).toBeUndefined();
    // The next card uses the kept answer: the newer one, with no read.
    await act(async () => root.render(null));
    await openPanel();
    expect(urls("connections")).toHaveLength(3);
    expect(button("Start")).toBeUndefined();
  });

  it("an answer of the last task never shows on the next one", async () => {
    world.lists = { "task_id=task-1": [notReady("a", "metorite-home", "no_folder")], "task_id=task-2": [ready("a", "metorite-home")] };
    const first = holdBack("task_id=task-1");
    await openPanel();
    await openPanel(task("task-2"));
    expect(button("Start")!.disabled).toBeFalsy();
    await first();
    expect(button("Start")!.disabled).toBeFalsy();
    expect(text()).toContain("metorite-home");
  });

  it("a ready place starts right away, whatever its old key says", async () => {
    world.lists[""] = [conn("a", "metorite-home", { ready: true, starts: "offline" })];
    await openPanel();
    expect(text()).not.toMatch(/is off now|comes back/);
    expect(button("Start")).toBeDefined();
  });
});

describe("the card after the press (Y11)", () => {
  const away = async (rows: Row[], over: Row = {}) => {
    world.lists[""] = rows;
    world.runs = [theRun(over)];
    world.acts = [{ id: "a1", seq: 1, type: "prompt", content: { body: "Fix the seal" } }];
    await openPanel();
  };

  it("offers the first other ready place, and one press starts the same words there", async () => {
    await away([ready("a", "metorite-home"), ready("b", "aroh-dev-1", 1), ready("c", "third-box", 2)]);
    expect(text()).toContain("Starting on metorite-home");
    // The machine goes away while the card is open.
    world.lists[""] = [notReady("a", "metorite-home", "offline"), ready("b", "aroh-dev-1", 1), ready("c", "third-box", 2)];
    await minute();
    expect(text()).toContain("metorite-home says offline.Do the offline step.");
    expect(text()).not.toMatch(/Starting on|third-box/);
    calls.length = 0;
    await press(button("Start on aroh-dev-1"));
    // In this order: the list again, the release, the start.
    const acts = calls.filter((c) => c.method === "POST" || c.url.includes("connections")).map((c) => [c.method, c.url.split("/").at(-1)]);
    expect(acts).toEqual([["GET", "connections?task_id=task-1"], ["POST", "release"], ["POST", "agent-runs"]]);
    expect(urls("release", "POST")[0].body).toEqual({ expected_status: "created" });
    const start = urls("tasks/task-1/agent-runs", "POST")[0].body;
    expect(start).toMatchObject({ connection_id: "b", body: "Fix the seal", new_run: true });
    expect(text()).toContain("Starting on aroh-dev-1");
  });

  it("with no other ready place, only Cancel", async () => {
    await away([notReady("a", "metorite-home", "signed_out"), notReady("b", "aroh-dev-1", "room")]);
    expect(text()).toContain("metorite-home says signed_out.");
    expect(all("button").map((b) => b.textContent.trim())).toEqual(["Details", "Cancel"].filter((l) => button(l)));
    expect(button("Cancel")).toBeDefined();
    expect(button(/^Start|^Try|^Change/)).toBeUndefined();
    await press(button("Cancel"));
    expect(world.runs[0].status).toBe("released");
    expect(text()).toContain("No computer can take this now");
  });

  it("a refusal of the second step shows the Ask line with the words, and starts nothing more", async () => {
    await away([notReady("a", "metorite-home", "offline"), ready("b", "aroh-dev-1", 1), ready("c", "third-box", 2)]);
    world.refusals = [{ error: "room", message: "aroh-dev-1 is packed.", step: "Come back later." }];
    await press(button("Start on aroh-dev-1"));
    expect(all('[data-agent-block="ask"]')).toHaveLength(1);
    expect(typed()).toBe("Fix the seal");
    expect(all('[role="alert"]')[0].textContent).toBe("aroh-dev-1 is packed. Come back later.");
    expect(urls("tasks/task-1/agent-runs", "POST")).toHaveLength(1);
    // One press is one start: a later Ask line does not press again.
    await openPanel(task("task-2"));
    await openPanel();
    expect(urls("/agent-runs", "POST").filter((c) => c.url.includes("tasks/"))).toHaveLength(1);
  });

  it("ends the start only while no agent took it", async () => {
    await away([notReady("a", "metorite-home", "offline"), ready("b", "aroh-dev-1", 1)]);
    world.held = true;
    await press(button("Start on aroh-dev-1"));
    expect(urls("tasks/task-1/agent-runs", "POST")).toEqual([]);
    expect(all('[role="alert"]')[0].textContent).toContain("An agent has this task, so nothing was stopped. To end it, open Details and press Release.");
    expect(world.runs[0].status).toBe("created");
    // The member then ends it. The press that failed starts nothing later.
    world.held = false;
    await press(button("Cancel"));
    expect(all('[data-agent-block="ask"]')).toHaveLength(1);
    expect(urls("tasks/task-1/agent-runs", "POST")).toEqual([]);
  });

  it("ends nothing when the other place is not ready any more, or the list cannot be read", async () => {
    await away([notReady("a", "metorite-home", "offline"), ready("b", "aroh-dev-1", 1), ready("c", "third-box", 2)]);
    world.lists[""] = 500;
    await press(button("Start on aroh-dev-1"));
    expect(text()).toContain("Could not load your machines. Try again.");
    world.lists[""] = [notReady("a", "metorite-home", "offline"), notReady("b", "aroh-dev-1", "room"), ready("c", "third-box", 2)];
    await press(button("Start on aroh-dev-1"));
    expect(text()).toContain("aroh-dev-1 says room.");
    expect(button("Start on third-box")).toBeDefined();
    expect(calls.filter((c) => c.method === "POST")).toEqual([]);
  });

  const ASIDE = [notReady("a", "metorite-home", "offline"), ready("b", "aroh-dev-1", 1), ready("c", "third-box", 2)];
  const starts = (id: string) => urls(`tasks/${id}/agent-runs`, "POST");

  it("a close of the card in the middle still makes the start", async () => {
    await away(ASIDE);
    const go = holdBack("/release");
    await press(button("Start on aroh-dev-1"));
    expect(starts("task-1")).toEqual([]);
    await act(async () => root.render(null));
    await go();
    expect(starts("task-1").map((c) => [c.body.connection_id, c.body.body])).toEqual([["b", "Fix the seal"]]);
    expect(notices).toEqual([]);
  });

  it("another task in the middle gets no start, no error and no lock", async () => {
    await away(ASIDE);
    const go = holdBack("/release");
    await press(button("Start on aroh-dev-1"));
    world.runs = [];
    await openPanel(task("task-2"));
    world.refusals = [{ error: "room", message: "aroh-dev-1 is packed.", step: "Come back later." }];
    await go();
    expect(starts("task-1")).toHaveLength(1);
    expect(starts("task-2")).toEqual([]);
    expect(all('[data-agent-block="ask"]')).toHaveLength(1);
    expect(all('[role="alert"]')).toHaveLength(0);
    expect(button("Start")!.disabled).toBeFalsy();
    expect(notices.map((n) => [n.variant, n.title, n.description])).toEqual([
      ["error", 'No new start is confirmed on "Fix pump"', "aroh-dev-1 is packed. Come back later."],
    ]);
  });

  it("leaves the agent of another task alone, also when the member goes there at once", async () => {
    await away(ASIDE);
    world.runs.push(theRun({ id: "run-7", task_id: "task-2", status: "in_progress", state: "working", connection_id: "c" }));
    const go = holdBack("connections");
    await press(button("Start on aroh-dev-1"));
    const told: Row[] = [];
    await act(async () => root.render(createElement(AgentRunPanel, {
      task: task("task-2") as never, onTaskChanged: (t) => told.push(t as unknown as Row),
    })));
    await go();
    expect(starts("task-1")).toHaveLength(1);
    expect(starts("task-2")).toEqual([]);
    expect(text()).toContain("works on it");
    expect(new Set(told.map((t) => t.agent_state))).toEqual(new Set(["working"]));
  });

  it("a late read of the minute does not put a machine back that the press found gone", async () => {
    await away(ASIDE);
    const old = holdBack("connections");
    await minute();
    world.held_back = [];
    world.lists[""] = [ASIDE[0], notReady("b", "aroh-dev-1", "room", 1), ASIDE[2]];
    await press(button("Start on aroh-dev-1"));
    expect(button("Start on third-box")).toBeDefined();
    await old();
    expect(button("Start on third-box")).toBeDefined();
  });

  it("a refusal after a close shows as a notice", async () => {
    await away(ASIDE);
    world.refusals = [{ error: "room", message: "aroh-dev-1 is packed.", step: "Come back later." }];
    const go = holdBack("POST /api/projects/tasks/");
    await press(button("Start on aroh-dev-1"));
    // The first start is over, and the block offers no second Start.
    expect(text()).toContain("Starting on aroh-dev-1");
    expect(all("button")).toHaveLength(0);
    await act(async () => root.render(null));
    await go();
    expect(notices.map((n) => n.description)).toEqual(["aroh-dev-1 is packed. Come back later."]);
  });

  it("a double press gives one release and one start", async () => {
    await away(ASIDE);
    const one = button("Start on aroh-dev-1")!;
    await act(async () => { one.press(); one.press(); });
    await settle();
    expect(urls("release", "POST")).toHaveLength(1);
    expect(starts("task-1")).toHaveLength(1);
  });

  it("a retry of the same words is the same start", async () => {
    await away(ASIDE);
    world.refusals = [{ status: 500 }];
    await press(button("Start on aroh-dev-1"));
    expect(typed()).toBe("Fix the seal");
    await press(button("Start on aroh-dev-1"));
    const keys = starts("task-1").map((c) => c.body.idempotency_key);
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
    expect(text()).toContain("Starting on aroh-dev-1");
  });

  it("with another open agent of the member on the task, offers no other computer", async () => {
    world.lists[""] = ASIDE;
    world.runs = [theRun(), theRun({ id: "run-9", status: "in_progress", state: "working", connection_id: "c" })];
    await openPanel();
    expect(text()).toContain("metorite-home says offline.");
    expect(button(/Start on/)).toBeUndefined();
    expect(button("Cancel")).toBeDefined();
  });

  it("offers no move for a start that an agent took", async () => {
    await away([notReady("a", "metorite-home", "offline"), ready("b", "aroh-dev-1", 1)], { agent_has_it: true });
    expect(text()).toContain("An agent has this task.");
    expect(all("[data-agent-away]")).toHaveLength(0);
    expect(all("[data-agent-start-other]")).toHaveLength(0);
  });

  it.each([
    ["offline", 0, true],
    ["foreman_old", 0, true],
    ["no_foreman", 0, false],
    ["signed_out", 0, false],
    ["no_folder", 0, false],
    ["agent_missing", 0, false],
    ["account", 0, false],
    ["offline", 25, false],
  ])("says if the start still waits there: %s, %i hours old", async (code, hours, still) => {
    await away([notReady("a", "metorite-home", code)], { created_at: new Date(Date.now() - hours * 3_600_000).toISOString() });
    expect(text()).toContain(`metorite-home says ${code}.`);
    expect(text().includes("The agent can still start there, if the computer is ready within 24 hours")).toBe(still);
  });

  it("a computer that refused the start and then went offline promises nothing (task 7417)", async () => {
    await away([notReady("a", "metorite-home", "offline")], { start_refused: true });
    expect(text()).toContain("metorite-home says offline.");
    expect(text()).not.toContain("The agent can still start there");
  });

  it("says one time that an agent took the start, and tells the pill (task 7417)", async () => {
    world.lists[""] = [notReady("a", "metorite-home", "offline"), ready("b", "aroh-dev-1", 1)];
    world.runs = [theRun()];
    world.held = true;
    const told: unknown[] = [];
    await act(async () => root.render(createElement(AgentRunPanel, { task: task() as never, onRunTaken: (_id: string, t: boolean) => told.push(t) })));
    await settle();
    expect(told).toEqual([]);
    // The agent takes the start between the last read and the press.
    world.runs = [theRun({ agent_has_it: true })];
    await press(button("Cancel"));
    await settle();
    expect(text().match(/An agent has this task/g)).toHaveLength(1);
    expect(told.at(-1)).toBe(true);
  });

  describe("Try again of a start that nobody took", () => {
    const old = { created_at: new Date(Date.now() - 120_000).toISOString() };

    it("with no ready place, keeps the start and says why", async () => {
      await away([ready("a", "metorite-home"), TWO_NOT[0]], old);
      world.lists[""] = [notReady("a", "metorite-home", "room"), TWO_NOT[0]];
      await press(button("Try again"));
      expect(urls("release", "POST")).toEqual([]);
      expect(world.runs[0].status).toBe("created");
      expect(all('[role="alert"]')[0].textContent).toBe("metorite-home says room. Do the room step.");
      // Inside the block, before its buttons.
      expect(all("[data-agent-block]")[0].textContent).toMatch(/Do the room step\..*Try again/);
    });

    it("when the list cannot be read, keeps the start", async () => {
      await away([ready("a", "metorite-home")], old);
      world.lists[""] = 500;
      await press(button("Try again"));
      expect(urls("release", "POST")).toEqual([]);
      expect(text()).toContain("Could not load your machines. Try again.");
    });

    it("with a ready place, opens the Ask line with the words", async () => {
      await away([ready("a", "metorite-home")], old);
      await press(button("Try again"));
      expect(urls("release", "POST")).toHaveLength(1);
      expect(typed()).toBe("Fix the seal");
      expect(button("Start on metorite-home")).toBeDefined();
    });
  });

  // The agent of this very start can fill the machine before it claims the run.
  it.each(["room", "not_checked"])("a machine that is only full does not trigger it: %s", async (code) => {
    await away([notReady("a", "metorite-home", code), ready("b", "aroh-dev-1", 1)]);
    expect(text()).toContain("Starting on metorite-home");
    expect(button(/Start on/)).toBeUndefined();
  });

  it("an agent at work never shows it", async () => {
    await away([notReady("a", "metorite-home", "offline"), ready("b", "aroh-dev-1", 1)], { status: "in_progress", state: "working" });
    expect(text()).toContain("works on it");
    expect(button(/Start on/)).toBeUndefined();
  });

  it("a request on an old sign-in shows no words of a place that waits", async () => {
    await away([EDITOR, ready("b", "aroh-dev-1", 1)], { connection_id: "editor" });
    expect(text()).toContain("Claude Code on Ingenuity says not_a_place.");
    expect(text()).not.toMatch(/Not started yet|Copy the prompt/);
    expect(button("Start on aroh-dev-1")).toBeDefined();
  });

  it("a person who may not end the start gets no button", async () => {
    await away([notReady("a", "metorite-home", "offline"), ready("b", "aroh-dev-1", 1)], { may_end: false });
    expect(text()).toContain("metorite-home says offline.");
    expect(button(/Start on|Cancel/)).toBeUndefined();
  });
});

describe("Start again of a silent machine", () => {
  const seen = new Date().toISOString();
  beforeEach(() => {
    world.runs = [theRun({ status: "in_progress", state: "answered" })];
    world.silent = [{ run_id: RUN, task_id: "task-1", title: "Fix pump", task_number: 41, seat_connection_id: "a", last_seen_at: seen }];
  });
  const SILENT = notReady("a", "metorite-home", "offline", 6, { starts: "offline" });

  it("lists the ready machines only, and not the silent one", async () => {
    world.lists[""] = [SILENT, ready("b", "aroh-dev-1", 1), ready("c", "third-box", 2), TWO_NOT[0]];
    await openPanel();
    await press(button("Change"));
    expect(all("[data-agent-places]")[0].querySelectorAll("button")).toHaveLength(2);
    expect(button("2 computers are not ready")).toBeDefined();
    world.lists[""] = [SILENT, notReady("b", "aroh-dev-1", "room", 1), ready("c", "third-box", 2)];
    world.refusals = [{ error: "room", message: "aroh-dev-1 is packed.", step: "Come back later." }];
    await press(button("Start again"));
    expect(all("[data-silent-error]")[0].textContent).toBe("aroh-dev-1 is packed. Come back later.");
    await press(button("Start again"));
    expect(urls("restart-silent", "POST").map((c) => c.body.connection_id)).toEqual(["b", "c"]);
  });

  it("with no ready machine: the reasons, and no Start again", async () => {
    world.lists[""] = [SILENT, TWO_NOT[0]];
    await openPanel();
    expect(text()).toContain("No computer can take this now");
    expect(text()).toContain("metorite-home says offline.");
    expect(button("Start again")).toBeUndefined();
    expect(all("[data-agent-connect]")).toHaveLength(1);
  });

  it("with the flag off it still offers the silent machine", async () => {
    world.lists[""] = [conn("a", "metorite-home", { starts: "offline" })];
    await openPanel();
    expect(button("Start again")).toBeDefined();
    expect(text()).toContain("The agent starts when metorite-home comes back.");
  });
});

describe("the Ask an agent dialog (Y10)", () => {
  it("one task: the ready place, the folded line, and Start", async () => {
    world.lists[""] = [ready("a", "metorite-home"), ...TWO_NOT, EDITOR];
    await openDialog();
    expect(button("2 computers are not ready")).toBeDefined();
    expect(text()).not.toMatch(/Ingenuity|Send request/);
    await press(button("Start"));
    expect(urls("tasks/task-1/agent-runs", "POST")[0].body.connection_id).toBe("a");
  });

  it("with no ready place: no Start. With no known computer: the link", async () => {
    world.lists[""] = [...TWO_NOT, EDITOR];
    await openDialog();
    expect(text()).toContain("No computer can take this now");
    expect(all("button").map((b) => b.textContent)).toEqual(["Cancel"]);
    await act(async () => root.render(null));
    world.lists[""] = [EDITOR];
    await openDialog();
    expect(text()).toContain("Connect an agent");
    expect(all("button").map((b) => b.textContent)).toEqual(["Cancel"]);
  });

  it("a refusal shows the step, reads the list again and keeps the words", async () => {
    world.lists[""] = [ready("a", "metorite-home")];
    world.refusals = [{ error: "offline", message: "metorite-home went dark.", step: "Turn it on." }];
    await openDialog();
    await type("Fix the seal");
    world.lists[""] = [TWO_NOT[0]];
    await press(button("Start"));
    expect(all('[role="alert"]')[0].textContent).toBe("metorite-home went dark. Turn it on.");
    expect(typed()).toBe("Fix the seal");
    expect(text()).toContain("studio-box says signed_out.");
    expect(button("Start")).toBeUndefined();
    expect(urls("connections")).toHaveLength(2);
  });

  it("a bulk ask names its tasks, lists the ready places only, and says that each press starts one", async () => {
    const ids = Array.from({ length: 3 }, (_, i) => `task-${i}`);
    world.lists[""] = [TWO_NOT[0], ready("a", "metorite-home", 4), EDITOR];
    world.cloud = [CLOUD];
    await openDialog(ids);
    expect(urls("connections")[0].url.split("?")[1]).toBe(ids.map((id) => `task_id=${id}`).join("&"));
    expect(all("[data-option]").map((o) => o.getAttribute("data-option"))).toEqual(["a"]);
    expect(all("[data-select]")[0].getAttribute("data-select")).toBe("a");
    expect(text()).toContain("Each task gets an agent when the computer has room.");
    expect(text()).not.toContain("at the start of its next session");
    expect(button("1 computer is not ready")).toBeDefined();
    world.refusals = [{ error: "room", message: "metorite-home is packed.", step: "Come back later." }];
    await type("Fix the seal");
    await press(button("Start"));
    expect(text()).toContain("metorite-home is packed. Come back later.");
    expect(typed()).toBe("Fix the seal");
  });

  it("with no ready place, has the link, and shows a repaired computer in a minute", async () => {
    world.lists[""] = [...TWO_NOT];
    await openDialog();
    expect(all("[data-agent-connect]").map((a) => a.textContent)).toEqual(["Connect a machine"]);
    world.lists[""] = [ready("out", "studio-box"), TWO_NOT[1]];
    await minute();
    expect(button("Start")).toBeDefined();
    await act(async () => root.render(null));
    expect(ticks.filter((t) => t.ms === 60_000)).toHaveLength(0);
  });

  it("keeps the words and the box when the last ready place goes away and comes back", async () => {
    world.lists[""] = [ready("a", "metorite-home"), TWO_NOT[0]];
    await openDialog();
    await type("Fix the seal");
    const area = all("textarea")[0];
    world.lists[""] = [...TWO_NOT];
    await minute();
    expect(button("Start")).toBeUndefined();
    expect(all("textarea")[0]).toBe(area);
    world.lists[""] = [ready("out", "studio-box")];
    await minute();
    expect(button("Start")).toBeDefined();
    expect(all("textarea")[0]).toBe(area);
  });

  it("the long dialog keeps its box when the last ready place goes away and comes back", async () => {
    world.lists[""] = [ready("a", "metorite-home"), TWO_NOT[0]];
    await openDialog(["task-1", "task-2"], { tasks: [{ id: "task-1" }, { id: "task-2" }] });
    await type("Fix the seal");
    const area = all("textarea")[0];
    world.lists[""] = [...TWO_NOT];
    await minute();
    expect(text()).toContain("No computer can take this now");
    expect(all("textarea")[0]).toBe(area);
    world.lists[""] = [ready("a", "metorite-home")];
    await minute();
    expect(text()).not.toContain("No computer can take this now");
    expect(all("textarea")[0]).toBe(area);
    expect(typed()).toBe("Fix the seal");
  });

  it("a late old read of the dialog replaces no newer one", async () => {
    world.lists[""] = [ready("a", "metorite-home"), TWO_NOT[0]];
    await openDialog();
    const old = holdBack("connections");
    await minute();
    world.held_back = [];
    world.lists[""] = [...TWO_NOT];
    await minute();
    expect(button("Start")).toBeUndefined();
    await old();
    expect(button("Start")).toBeUndefined();
    expect(text()).toContain("No computer can take this now");
  });

  it("one task with an agent at work: the press writes to it, so the button says no Start (task 7417)", async () => {
    world.lists[""] = [ready("a", "metorite-home")];
    world.runs = [theRun({ status: "in_progress", state: "working" })];
    await openDialog();
    expect(button("Send to agent")).toBeDefined();
    expect(button("Start")).toBeUndefined();
  });

  it("after a refused bulk ask, the list goes and the typed words stay", async () => {
    world.lists[""] = [ready("a", "metorite-home"), TWO_NOT[0]];
    await openDialog(["task-1", "task-2"], { tasks: [{ id: "task-1" }, { id: "task-2" }] });
    await type("Fix the seal");
    world.refusals = [1, 2].map(() => ({ error: "offline", message: "metorite-home is off.", step: "Turn it on." }));
    await press(button("Start"));
    expect(all('[data-ask-agent-result="refused"]')).toHaveLength(2);
    expect(all("[data-select]")).toHaveLength(0);
    expect(text()).not.toMatch(/Starts right away|not ready/);
    expect(typed()).toBe("Fix the seal");
    expect(button("Done")).toBeDefined();
  });

  it("after a bulk ask with no refusal, only the results stay", async () => {
    world.lists[""] = [ready("a", "metorite-home"), TWO_NOT[0]];
    await openDialog(["task-1", "task-2"], { tasks: [{ id: "task-1" }, { id: "task-2" }] });
    await type("Fix the seal");
    await press(button("Start"));
    expect(all('[data-ask-agent-result="sent"]')).toHaveLength(2);
    expect(all("textarea")).toHaveLength(0);
  });

  describe("tasks of two projects", () => {
    const two = [{ id: "task-1", projectId: "p-1" }, { id: "task-2", projectId: "p-2" }];
    const folder = (projects: string[]) => [notReady("a", "metorite-home", "no_folder", 0, { projects }), TWO_NOT[0]];

    it.each([
      ["a computer has the folder of one of them", folder(["p-1"]), two, true],
      ["no computer has a folder of them", folder(["p-9"]), two, false],
      ["the computer misses something else", TWO_NOT.map((r) => ({ ...r, place: { ...(r.place as Row), projects: ["p-1"] } })), two, false],
      ["one project only", folder(["p-1"]), two.map((t) => ({ ...t, projectId: "p-1" })), false],
    ])("says to ask for each project when that is the cause: %s", async (_what, rows, tasks, says) => {
      world.lists[""] = rows;
      await openDialog(["task-1", "task-2"], { tasks });
      expect(text()).toContain("No computer can take this now");
      expect(text().includes("These tasks are in different projects. Ask for each project separately.")).toBe(says);
    });
  });

  it("sends 20 task ids at most", async () => {
    world.lists[""] = [ready("a", "metorite-home")];
    await openDialog(Array.from({ length: 25 }, (_, i) => `task-${i}`));
    expect(urls("connections")[0].url.match(/task_id=/g)).toHaveLength(20);
  });

  it("says that the list did not load when a task is gone, and never that no agent is connected", async () => {
    world.lists = { "": [ready("a", "metorite-home")], "task_id=task-1": 404 };
    await openDialog();
    expect(text()).toContain("Could not load your agents.");
    expect(text()).not.toContain("You have no connected agent");
    expect(urls("connections")).toHaveLength(1);
  });
});

describe("Ask for a change on a finished session (READY-4, Y18)", () => {
  const card = "[data-agent-ask-change]";
  const finished = async (rows: Row[] | number, mode = true) => {
    world.mode = mode;
    world.runs = [theRun({ status: "completed", state: "completed", ended_at: new Date().toISOString() })];
    world.lists[""] = rows;
    await openPanel();
  };
  const change = () => press(all(card)[0]);
  /** What a press sent: a start, or a prompt on the old session. */
  const sent = () => calls.filter((c) => c.method === "POST").map((c) => c.url);

  it("starts a new session with the words, and writes nothing on the old one", async () => {
    await finished([ready("a", "metorite-home")]);
    await change();
    expect(text()).toContain("finished");
    expect(all(card)).toHaveLength(0);
    expect(all("textarea")[0].getAttribute("aria-label")).toBe(BLOCK_COPY.changeBoxLabel);
    expect(all("[data-agent-starter]")).toHaveLength(0);
    await type("Make it blue");
    await press(button("Start on metorite-home"));
    expect(sent()).toHaveLength(1);
    expect(urls("tasks/task-1/agent-runs", "POST")[0].body).toMatchObject({ connection_id: "a", body: "Make it blue", new_run: true });
    expect(all("textarea")).toHaveLength(0);
  });

  it("sends nothing with an empty box, and Go back keeps the words", async () => {
    await finished([ready("a", "metorite-home")]);
    await change();
    expect(button("Start on metorite-home")!.disabled).toBe(true);
    // Enter takes another way than the button.
    await act(async () => void all("textarea")[0].dispatchEvent(Object.assign(new MiniEvent("keydown"), { key: "Enter" })));
    await settle();
    expect(sent()).toEqual([]);
    await type("Make it blue");
    await press(button("Go back"));
    expect(all("textarea")).toHaveLength(0);
    await change();
    expect(typed()).toBe("Make it blue");
    expect(sent()).toEqual([]);
  });

  it("with no ready place: why, no Start, and a repaired computer shows in a minute", async () => {
    await finished(TWO_NOT);
    await change();
    expect(text()).toContain("studio-box says signed_out.Do the signed_out step.");
    expect(button(/^Start/)).toBeUndefined();
    await type("Make it blue");
    world.lists[""] = [ready("out", "studio-box")];
    await minute();
    expect(typed()).toBe("Make it blue");
    expect(button("Start on studio-box")).toBeDefined();
    expect(sent()).toEqual([]);
  });

  it("waits while the list loads, and says when it fails", async () => {
    const answered = holdBack("connections");
    await finished(500);
    await change();
    expect(all("textarea")).toHaveLength(0);
    await answered();
    expect(text()).toContain(BLOCK_COPY.listFailed);
    world.lists[""] = [ready("a", "metorite-home")];
    await press(button(BLOCK_COPY.tryAgain));
    expect(all("textarea")).toHaveLength(1);
    expect(sent()).toEqual([]);
  });

  it("with the flag off, a list that failed and then answers opens the old box", async () => {
    await finished(500, false);
    await change();
    world.lists[""] = [conn("a", "metorite-home")];
    await press(button(BLOCK_COPY.tryAgain));
    expect(button(/^Start/)).toBeUndefined();
    expect(all("textarea")).toHaveLength(1);
    await type("Make it blue");
    await press(button("Send"));
    expect(sent()).toHaveLength(1);
    expect(sent()[0]).toMatch(/agent-runs\/run-1\/activities$/);
  });

  it("with no connection: the link that connects one", async () => {
    await finished([]);
    await change();
    expect(all("[data-agent-connect]")).toHaveLength(1);
    expect(all("textarea")).toHaveLength(0);
    expect(sent()).toEqual([]);
  });

  it.each([
    ["one connection", [conn("a", "metorite-home")], false],
    ["no connection", [], false],
    ["no list at all", [], true],
  ] as [string, Row[], boolean][])("with the flag off: the reply on the old session, as before (%s)", async (_name, rows, noList) => {
    world.noList = noList;
    await finished(rows, false);
    await change();
    await type("Make it blue");
    await press(button("Send"));
    expect(sent()).toHaveLength(1);
    expect(sent()[0]).toMatch(/agent-runs\/run-1\/activities$/);
  });
});

describe("a Resume of the Needs attention list (READY-4, Y19)", () => {
  const changed = vi.fn();
  const openList = async () => {
    changed.mockClear();
    const page = attentionPage({
      total: 1, counts: { stalled: 1 },
      rows: [{ kind: "stalled", task_id: "task-1", run_id: RUN, task_title: "Fix pump", title: "Fix pump", can_act: true, can_resume: true, actions: ["resume", "close_run"], since: new Date().toISOString() }],
    });
    await act(async () => root.render(createElement(NeedsAttentionList, {
      page, error: null, onOpenTask: () => undefined, onBack: () => undefined, onChanged: changed,
    })));
    await settle();
  };

  it("a Resume that no computer can take: the sentence, the step and the way out", async () => {
    world.refusals = [{ error: "signed_out", message: "studio-box is signed out.", step: "Sign in there." }];
    await openList();
    await press(button("Resume"));
    expect(all('[role="alert"]')[0].textContent).toBe(
      "studio-box is signed out. Sign in there. Close the run to start on another computer.");
    expect(button("Close the run")).toBeDefined();
    expect(changed).not.toHaveBeenCalled();
  });

  it("another person reads who can, with no Try again", async () => {
    world.refusals = [{ status: 403, error: "not_your_run", message: "Only the person of this agent starts it again." }];
    await openList();
    await press(button("Resume"));
    expect(all('[role="alert"]')[0].textContent).toBe("Only the person of this agent starts it again.");
  });

  it("a Resume that worked reads the list again", async () => {
    world.runs = [theRun()];
    await openList();
    await press(button("Resume"));
    expect(all('[role="alert"]')).toHaveLength(0);
    expect(changed).toHaveBeenCalledTimes(1);
  });
});

describe("the flag off: no `ready` key", () => {
  const OFF = [
    conn("a", "metorite-home"),
    conn("off", "old-laptop", { starts: "offline", starts_text: "Not connected since 8 Dec", order: 2 }),
    conn("editor", "Claude Code on Ingenuity", { starts: "when_open", starts_text: "Waits until you open it", order: 1 }),
  ];

  it("the card lists each place, with the words of before and no folded line", async () => {
    world.lists[""] = OFF;
    await openPanel();
    await press(button("Change"));
    const list = all("[data-agent-places]")[0].querySelectorAll("button");
    expect(list.map((b) => b.textContent)).toHaveLength(3);
    await press(list.find((b) => b.textContent.includes("Ingenuity")));
    expect(button("Send request")).toBeDefined();
    expect(text()).toContain("Nothing starts by itself here.");
    expect(text()).not.toContain("not ready");
  });

  it("each card uses the one kept answer, as before", async () => {
    world.lists[""] = OFF;
    await openPanel();
    await openPanel(task("task-2"));
    expect(button("Start")).toBeDefined();
    expect(urls("connections")).toHaveLength(1);
  });

  it("a start on a machine that is off waits, and nothing offers another machine", async () => {
    world.lists[""] = OFF;
    world.runs = [theRun({ connection_id: "off" })];
    await openPanel();
    expect(text()).toContain("The agent starts when old-laptop comes back.");
    expect(button(/Start on/)).toBeUndefined();
    expect(button("Change")).toBeDefined();
  });

  it("with agent connections off, the list is one request, as before", async () => {
    world.lists[""] = 404;
    world.gone = "Not Found";
    expect(await listMyAgents({ taskIds: ["task-1"] })).toBeNull();
    expect(urls("connections")).toHaveLength(1);
    await openPanel();
    expect(text()).toBe("");
    expect(urls("connections")).toHaveLength(2);
  });

  it("an open card or dialog reads the list one time only", async () => {
    world.lists[""] = OFF;
    await openPanel();
    await minute();
    expect(urls("connections")).toHaveLength(1);
  });

  it("after a refused bulk ask, the list and the box stay, as before", async () => {
    world.lists[""] = OFF;
    await openDialog(["task-1", "task-2"]);
    await type("Fix the seal");
    world.refusals = [{ status: 500 }];
    await press(button("Send to agent"));
    expect(all('[data-ask-agent-result="refused"]')).toHaveLength(1);
    expect(all("[data-select]")).toHaveLength(1);
    expect(typed()).toBe("Fix the seal");
  });

  it("the dialog of two tasks keeps its words", async () => {
    world.lists[""] = OFF;
    await openDialog(["task-1", "task-2"]);
    expect(text()).toContain("Your agent finds these 2 requests at the start of its next session");
    expect(all("[data-option]")).toHaveLength(3);
    expect(text()).not.toContain("not ready");
  });
});

describe("the words", () => {
  it("UX-5: no new line holds a word of the machinery", () => {
    for (const line of [BLOCK_COPY.notReady(1), BLOCK_COPY.notReady(3), BLOCK_COPY.noneReady, BLOCK_COPY.startsIfReady, BLOCK_COPY.lookAt("x"), BULK_STARTS, SPLIT_PROJECTS]) {
      expect(line).not.toMatch(/forge|foreman|lane|seat|\brun\b|job|runner|order/i);
    }
  });

  it("the read holds the cap of a bulk ask", () => {
    expect(MAX_SCOPE_TASKS).toBe(MAX_BULK_ASK);
  });

  it("names the project of a task that does not exist yet", () => {
    expect(placeScopeQuery({ projectId: "p-1" })).toBe("?project_id=p-1");
    expect(placeScopeQuery()).toBe("");
  });
});
