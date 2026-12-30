/**
 * FORGE-9a (task 5962) — the short "Ask an agent" of one task
 * (`metorite_forge.md` §11.1), dark behind `FORGE_ORGS`.
 *
 * Mutations caught, by test:
 * - an empty text is refused, or sends other words, or sends two requests;
 * - "Change" or a list shows for one machine;
 * - a retry of the same words gets a new key, or other words keep the old one;
 * - two tasks with no text start agents;
 * - a missing `quick_start` reads as on;
 * - a start with no text answers the open question of an agent.
 *
 * The package has no DOM test tool. So the rules are pure functions, the
 * fields draw through `renderToStaticMarkup`, and the last block pins the
 * wiring of the dialog by its source.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { listMyAgents } from "@/app/integrations/lib/agents";

import { QuickAskFields } from "../components/QuickAskFields";
import type { BlockPlace } from "./agentBlock";
import { type AgentRun, type AgentStartBody, type AgentStartResult, OPEN_RUN_STATUSES } from "./agentRuns";
import { ProjectsApiError, agentRunsApi } from "./api";
import { ASK_COPY, startMany, startPayload } from "./askAgent";
import {
  RUNS_PAGE,
  type StartAttempt,
  canSend,
  isQuickAsk,
  keepPlaceOf,
  keepQuickStart,
  knownQuickStart,
  lastPlaceOf,
  mayStartWithNoText,
  opensShort,
  quickPlace,
  startQuick,
} from "./quickAsk";

const place = (over: Partial<BlockPlace> = {}): BlockPlace => ({
  id: "p1",
  name: "metorite-home",
  detail: "Server, Claude Code",
  starts: "now",
  startsText: "Starts right away",
  order: 0,
  ...over,
});

const ME = "me@x.test";
/** A task with no open run of the member. */
const CLEAR = { me: ME, list: async () => [] as AgentRun[], stillOpen: () => true };

const run = (status: string, member = ME): AgentRun =>
  ({ id: "r9", task_id: "t1", member_email: member, status, state: "working" }) as unknown as AgentRun;

const RESULT = { run: { id: "r1" }, created: true } as unknown as AgentStartResult;

afterEach(() => {
  vi.unstubAllGlobals();
});

function stubStart(status = 201) {
  const mock = vi.fn(async () =>
    new Response(JSON.stringify(status < 300 ? RESULT : { detail: "Gone." }), { status }),
  );
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("one task, with the flag on (UX-2)", () => {
  it("is the short dialog for one task only, and only with the flag on", () => {
    expect(isQuickAsk(true, 1)).toBe(true);
    expect(isQuickAsk(true, 2)).toBe(false);
    expect(isQuickAsk(true, 0)).toBe(false);
    expect(isQuickAsk(false, 1)).toBe(false);
  });

  it("starts with no text: one POST, with the standard words", async () => {
    const mock = stubStart();
    expect(canSend({ quick: true, place: place(), payload: null, overLimit: false })).toBe(true);
    const remember = vi.fn();
    const done = await startQuick({
      taskId: "t1", placeId: "p1", text: "  ", attempt: null, start: agentRunsApi.start, remember, ...CLEAR,
    });
    expect(done.ok).toBe(true);
    expect(mock).toHaveBeenCalledTimes(1);
    const [url, init] = mock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/projects/tasks/t1/agent-runs");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({
      connection_id: "p1", body: "Work on this task", idempotency_key: expect.any(String), new_run: true,
    });
    expect(remember.mock.calls).toEqual([["p1"]]);
  });

  it("sends the words of the member when there are some", async () => {
    const start = vi.fn(async () => RESULT);
    await startQuick({ taskId: "t1", placeId: "p1", text: " Fix it ", attempt: null, start, remember: () => undefined, ...CLEAR });
    expect(start).toHaveBeenCalledWith("t1", expect.objectContaining({ body: "Fix it" }));
  });

  it("needs a machine", () => {
    expect(canSend({ quick: true, place: null, payload: null, overLimit: false })).toBe(false);
  });

  it("opens on the pick, else the last machine that starts now, else one that starts now", () => {
    const a = place({ id: "a", starts: "when_open" });
    const b = place({ id: "b", starts: "now" });
    expect(quickPlace([a, b], null, () => null)?.id).toBe("b");
    // Task 7309: an old choice that starts nothing gives way to one that starts now.
    expect(quickPlace([a, b], null, () => "a")?.id).toBe("b");
    expect(quickPlace([a, b], "a", () => "b")?.id).toBe("a");
    expect(quickPlace([a, b], "b", () => "a")?.id).toBe("b");
    expect(quickPlace([], null, () => "a")).toBeNull();
  });
});

describe("a choice shows only when there are two (UX-3)", () => {
  const draw = (places: BlockPlace[], picking = false) =>
    renderToStaticMarkup(
      createElement(QuickAskFields, {
        places, place: places[0], text: "", picking, busy: false,
        onText: () => undefined, onPicking: () => undefined, onPick: () => undefined,
      }),
    );

  it("one machine: its name and when it starts, with no list and no Change", () => {
    const html = draw([place()]);
    expect(html).toContain("metorite-home");
    expect(html).toContain("Starts right away");
    expect(html).not.toContain("next session");
    expect(html).not.toContain("data-agent-change-place");
    expect(html).not.toContain("data-agent-places");
    expect(html).not.toContain("<select");
  });

  it("two machines: Change, and the list only after a press on it", () => {
    const two = [place(), place({ id: "p2", name: "My PC", startsText: "Waits until you open it" })];
    expect(draw(two)).toContain("data-agent-change-place");
    expect(draw(two)).not.toContain("data-agent-places");
    expect(draw(two, true)).toContain("data-agent-places");
    expect(draw(two, true)).toContain("My PC");
  });

  it("does not ask for a text, and shows the words that an empty box sends", () => {
    const html = draw([place()]);
    expect(html).not.toMatch(/\srequired/);
    expect(html).toContain('placeholder="Work on this task"');
  });
});

describe("the key of a start", () => {
  const bodies: AgentStartBody[] = [];
  const start = async (_: string, body: AgentStartBody): Promise<AgentStartResult> => {
    bodies.push(body);
    throw new ProjectsApiError("Gone.", 503);
  };
  const once = async (text: string, placeId: string, attempt: StartAttempt | null) => {
    const done = await startQuick({ taskId: "t1", placeId, text, attempt, start, remember: () => undefined, ...CLEAR });
    if (done.ok || done.why !== "failed") throw new Error("the stub refuses each start");
    if (!done.attempt) throw new Error("a 503 may have arrived, so its key stays");
    return { ...done, attempt: done.attempt };
  };

  it("stays for the same words on the same machine after a failure, and changes with either", async () => {
    const first = await once("", "p1", null);
    const again = await once("", "p1", first.attempt);
    const words = await once("Fix it", "p1", first.attempt);
    const machine = await once("", "p2", first.attempt);
    expect(first.error).toMatch(/Try again/);
    expect(bodies[1].idempotency_key).toBe(bodies[0].idempotency_key);
    expect(words.attempt.key).not.toBe(first.attempt.key);
    expect(machine.attempt.key).not.toBe(first.attempt.key);
    expect(again.attempt.key).toBe(first.attempt.key);
  });

  it("goes after a success, and only a success remembers the machine", async () => {
    const remember = vi.fn();
    const failed = await startQuick({ taskId: "t1", placeId: "p1", text: "", attempt: null, start, remember, ...CLEAR });
    expect(remember).not.toHaveBeenCalled();
    const done = await startQuick({
      taskId: "t1", placeId: "p1", text: "", attempt: failed.attempt, start: async () => RESULT, remember, ...CLEAR,
    });
    expect(done.attempt).toBeNull();
    expect(remember).toHaveBeenCalledTimes(1);
  });

  it("shows the server's own text for a 409", async () => {
    const busy = async () => { throw new ProjectsApiError("Another agent works on it.", 409); };
    const done = await startQuick({ taskId: "t1", placeId: "p1", text: "", attempt: null, start: busy, remember: () => undefined, ...CLEAR });
    expect(done).toMatchObject({ ok: false, error: "Another agent works on it." });
  });

  // FORGE-9c: the gateway refuses a start with `new_run` when a run opened after the read.
  it("holds no attempt after a refusal, so the next press says that nothing was sent", async () => {
    for (const status of [409, 422]) {
      const refuse = async () => { throw new ProjectsApiError("No.", status); };
      const ask = { taskId: "t1", placeId: "p1", text: "", start: refuse, remember: () => undefined, ...CLEAR };
      const refused = await startQuick({ ...ask, attempt: null });
      expect(refused).toMatchObject({ ok: false, why: "failed", attempt: null });
      const next = await startQuick({ ...ask, attempt: refused.attempt, list: async () => [run("awaiting")] });
      expect(next).toMatchObject({ why: "needsText", maybeArrived: false });
    }
    const lost = await startQuick({ taskId: "t1", placeId: "p1", text: "", attempt: null, start, remember: () => undefined, ...CLEAR });
    expect(lost.attempt).not.toBeNull();
  });

  it("only the short dialog states a new run: the other starts may prompt the open one", () => {
    const at = (...path: string[]) => readFileSync(join(__dirname, "..", ...path), "utf8");
    expect(at("lib", "askAgent.ts")).not.toContain("new_run");
    expect(at("components", "AskAgentDialog.tsx")).not.toContain("new_run");
  });
});

// A prompt on an open run ANSWERS its question, so no text must never reach one.
describe("an open run of the member", () => {
  it.each(OPEN_RUN_STATUSES.map((s) => [s]))("a run that is %s needs a text", (status) => {
    expect(mayStartWithNoText([run(status)], ME)).toBe(false);
    expect(mayStartWithNoText([run("completed"), run(status, "ME@X.test")], ME)).toBe(false);
  });

  it("knows the three that the gateway opens a question on or waits in", () => {
    for (const status of ["created", "in_progress", "awaiting"]) expect(OPEN_RUN_STATUSES).toContain(status);
  });

  it("an ended run, or a run of another member, does not", () => {
    expect(mayStartWithNoText([], ME)).toBe(true);
    for (const status of ["completed", "failed", "stopped"]) expect(mayStartWithNoText([run(status)], ME)).toBe(true);
    expect(mayStartWithNoText([run("awaiting", "other@x.test")], ME)).toBe(true);
  });

  it("no proof means a text: no answer, no member, or a full page", () => {
    expect(mayStartWithNoText(null, ME)).toBe(false);
    expect(mayStartWithNoText([], " ")).toBe(false);
    expect(mayStartWithNoText(Array.from({ length: RUNS_PAGE }, () => run("completed")), ME)).toBe(false);
  });

  const opens = (list: () => Promise<AgentRun[] | null>, over: object = {}) =>
    opensShort({ quickStart: true, taskIds: ["t1"], me: ME, list, ...over });

  it("the dialog opens short only after a read that shows none", async () => {
    expect(await opens(async () => [])).toBe(true);
    expect(await opens(async () => [run("awaiting", "other@x.test")])).toBe(true);
    expect(await opens(async () => [run("awaiting")])).toBe(false);
    expect(await opens(async () => null)).toBe(false);
    expect(await opens(async () => { throw new ProjectsApiError("Down.", 503); })).toBe(false);
  });

  it("reads nothing more with the flag off, or for two tasks", async () => {
    const list = vi.fn(async () => [] as AgentRun[]);
    expect(await opens(list, { quickStart: false })).toBe(false);
    expect(await opens(list, { taskIds: ["t1", "t2"] })).toBe(false);
    expect(list).not.toHaveBeenCalled();
    await opens(list);
    expect(list.mock.calls).toEqual([["t1"]]);
  });

  it.each<[string, () => Promise<AgentRun[] | null>]>([
    ["a question opens between the open and the press", async () => [run("awaiting")]],
    ["the read at the press fails", async () => { throw new ProjectsApiError("Down.", 503); }],
    ["the routes went off", async () => null],
  ])("%s: no POST, and a text is needed", async (_, list) => {
    for (const held of [null, { sig: "s", key: "k" }]) {
      const mock = stubStart();
      const remember = vi.fn();
      const done = await startQuick({
        taskId: "t1", placeId: "p1", text: "", attempt: held, me: ME, list, stillOpen: () => true,
        start: agentRunsApi.start, remember,
      });
      // A held attempt went out once, so "nothing is sent yet" can be false.
      expect(done).toEqual({ ok: false, why: "needsText", maybeArrived: held !== null, attempt: held });
      expect(mock).not.toHaveBeenCalled();
      expect(remember).not.toHaveBeenCalled();
    }
  });

  it("sends nothing when the dialog closes while the read runs", async () => {
    const mock = stubStart();
    let open = true;
    const done = await startQuick({
      taskId: "t1", placeId: "p1", text: "", attempt: null, me: ME, remember: () => undefined,
      list: async () => { open = false; return []; },
      stillOpen: () => open,
      start: agentRunsApi.start,
    });
    expect(done).toEqual({ ok: false, why: "closed", attempt: null });
    expect(mock).not.toHaveBeenCalled();
  });

  it("an answer with no list is no proof, and an empty list is", async () => {
    const read = async (body: unknown) => {
      vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body))));
      return opens(() => agentRunsApi.list("t1", true));
    };
    expect(await read({ rows: [] })).toBe(true);
    for (const body of [{}, null, { rows: null }, { detail: "x" }]) expect(await read(body)).toBe(false);
  });

  it("a full page is the page of the gateway", () => {
    const py = readFileSync(
      join(__dirname, "../../../../../../apps/services/gateway/gateway/routes/projects/agent_runs.py"), "utf8",
    );
    const route = py.match(/async def list_task_agent_runs\([\s\S]*?\.fetchall\(\)/)?.[0] ?? "";
    expect([...route.matchAll(/LIMIT (\d+)/g)].map((m) => Number(m[1]))).toEqual([RUNS_PAGE]);
  });

  it("reads before it posts", async () => {
    const seen: string[] = [];
    await startQuick({
      taskId: "t1", placeId: "p1", text: "", attempt: null, me: ME, remember: () => undefined,
      stillOpen: () => true,
      list: async (id) => { seen.push(`read ${id}`); return []; },
      start: async (id) => { seen.push(`post ${id}`); return RESULT; },
    });
    expect(seen).toEqual(["read t1", "post t1"]);
  });
});

describe("what the page remembers", () => {
  it("the last word on the short dialog, off at first", () => {
    expect(knownQuickStart()).toBe(false);
    keepQuickStart(true);
    expect(knownQuickStart()).toBe(true);
    keepQuickStart(false);
    expect(knownQuickStart()).toBe(false);
  });

  it("the last machine of a project, and never one with no project", () => {
    const mem = new Map<string, string>();
    vi.stubGlobal("window", {
      localStorage: { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v) },
    });
    keepPlaceOf(ME, "", "p9");
    expect(mem.size).toBe(0);
    keepPlaceOf(ME, "proj", "p1");
    expect(lastPlaceOf(ME, "proj")).toBe("p1");
    mem.set(`metorite.agent-ask:${ME}:`, "p9");
    expect(lastPlaceOf(ME, "")).toBeNull();
  });
});

describe("two tasks, or the flag off", () => {
  it("two tasks with no text send nothing", async () => {
    const mock = stubStart();
    const quick = isQuickAsk(true, 2);
    const payload = startPayload("c1", "  ");
    expect(canSend({ quick, place: null, payload, overLimit: false })).toBe(false);
    await startMany([{ id: "t1" }, { id: "t2" }], "c1", "  ", agentRunsApi.start);
    expect(mock).not.toHaveBeenCalled();
  });

  it("off: one task needs a text, as before", () => {
    const quick = isQuickAsk(false, 1);
    expect(canSend({ quick, place: null, payload: startPayload("c1", ""), overLimit: false })).toBe(false);
    expect(canSend({ quick, place: null, payload: startPayload("c1", "Go"), overLimit: false })).toBe(true);
    expect(canSend({ quick, place: null, payload: startPayload("c1", "Go"), overLimit: true })).toBe(false);
  });

  it("only `quick_start: true` from the gateway is on", async () => {
    const read = async (body: unknown) => {
      vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body))));
      return (await listMyAgents())?.quickStart;
    };
    expect(await read({ connections: [], quick_start: true })).toBe(true);
    expect(await read({ connections: [], quick_start: false })).toBe(false);
    expect(await read({ connections: [] })).toBe(false);
    expect(await read({ connections: [], quick_start: "yes" })).toBe(false);
  });
});

// A source pin. The package has no DOM tool, so nothing here presses a button.
describe("the wiring of the dialog", () => {
  const src = readFileSync(join(__dirname, "..", "components", "AskAgentDialog.tsx"), "utf8");

  const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf8");

  it("starts in the last known shape, and asks the gateway and the runs for the short one", () => {
    expect(src).toContain("const [quickStart, setQuickStart] = useState(knownQuickStart);");
    expect(src).toContain("keepQuickStart(on);");
    expect(src).toMatch(/await opensShort\(\{[\s\S]{0,200}list: \(id\) => agentRunsApi\.list\(id, true\),[\s\S]{0,60}if \(!live\) return;/);
    expect(src).toContain("setQuickStart(short);");
    expect(src).toMatch(/setRows\(\[\]\);\s+setQuickStart\(false\);\s+setListFailed\(true\);/);
    // No list yet means no place, so the button stays disabled.
    expect(src).toContain("const places = quick ? pickerPlaces(rows, cloud) : [];");
    expect(src).toContain("const quick = isQuickAsk(quickStart, targets.length);");
    expect(src).toContain("const ready = canSend({ quick, place, payload, overLimit });");
    expect(src).toContain("disabled={!ready || busy}");
    expect(src).toContain("if (!ready || busy) return;");
  });

  it("turns into the long shape when the member may have an open run, and keeps the text", () => {
    const turn = src.match(/done\.why === "needsText"\) \{([\s\S]*?)return;/)?.[1] ?? "";
    expect(turn).toContain("setQuickStart(false);");
    expect(turn).toContain("setConnectionId(place.id);");
    expect(turn).toContain("setNotice(done.maybeArrived ? ASK_COPY.maybeArrived : ASK_COPY.maybeWorking);");
    expect(turn).toContain("if (done.maybeArrived) onFinished?.([]);");
    expect(ASK_COPY.maybeWorking).toMatch(/^Nothing is sent yet/);
    expect(ASK_COPY.maybeArrived).not.toMatch(/nothing is sent/i);
    expect(turn).not.toContain("setText");
    expect(src).toMatch(/me: email,\s+list: \(id\) => agentRunsApi\.list\(id, true\),\s+stillOpen: \(\) => shown\.current,\s+start: agentRunsApi\.start,/);
  });

  it("knows that it closed, also when the page takes it away", () => {
    expect(src).toMatch(/shown\.current = open;\s+return \(\) => \{\s+shown\.current = false;/);
    expect(src).toContain('if (!done.ok && done.why === "closed") return;');
  });

  it("holds the project from the open, and uses it for the last machine", () => {
    expect(page).toContain("return { id, title: row?.title, number: row?.task_number, projectId: row?.project_id };");
    expect(page).toMatch(/<AskAgentDialog[\s\S]{0,500}email=\{me\}/);
    expect(src).toContain('const [projectId] = useState(() => targets[0]?.projectId ?? "");');
    expect(src).toContain("() => lastPlaceOf(email, projectId)");
    expect(src).toContain("remember: (id) => keepPlaceOf(email, projectId, id),");
  });

  it("empties the box after a success", () => {
    expect(src).toMatch(/setError\(done\.error\);\s+return;\s+\}\s+setText\(""\);/);
  });

  it("keeps the key of a failure, and drops it after a success", () => {
    expect(src).toContain("attempt: attempt.current,");
    expect(src).toContain("attempt.current = done.attempt;");
  });

  it("keeps the long shape word for word", () => {
    expect(src).toContain("description={quick ? undefined : tasks ? bulkDescription(targets.length) : ASK_COPY.description}");
    expect(src).toContain("await startMany(tasks, connectionId, text, agentRunsApi.start)");
    expect(src).toContain("label: placeLine(placeOf(row)),");
    expect(src).toContain("ASK_COPY.send}");
  });
});
