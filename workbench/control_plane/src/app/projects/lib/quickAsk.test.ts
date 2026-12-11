/**
 * FORGE-9a (task 5962) — the short "Ask an agent" of one task
 * (`metorite_forge.md` §11.1), dark behind `FORGE_ORGS`.
 *
 * Mutations caught, by test:
 * - an empty text is refused, or sends other words, or sends two requests;
 * - "Change" or a list shows for one machine;
 * - a retry of the same words gets a new key, or other words keep the old one;
 * - two tasks with no text start agents;
 * - a missing `quick_start` reads as on.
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
import type { AgentStartBody, AgentStartResult } from "./agentRuns";
import { ProjectsApiError, agentRunsApi } from "./api";
import { startMany, startPayload } from "./askAgent";
import { type StartAttempt, canSend, isQuickAsk, quickPlace, startQuick } from "./quickAsk";

const place = (over: Partial<BlockPlace> = {}): BlockPlace => ({
  id: "p1",
  name: "metorite-home",
  detail: "Server, Claude Code",
  starts: "now",
  startsText: "Starts right away",
  order: 0,
  ...over,
});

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
      taskId: "t1", placeId: "p1", text: "  ", attempt: null, start: agentRunsApi.start, remember,
    });
    expect(done.ok).toBe(true);
    expect(mock).toHaveBeenCalledTimes(1);
    const [url, init] = mock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/projects/tasks/t1/agent-runs");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({
      connection_id: "p1", body: "Work on this task", idempotency_key: expect.any(String),
    });
    expect(remember.mock.calls).toEqual([["p1"]]);
  });

  it("sends the words of the member when there are some", async () => {
    const start = vi.fn(async () => RESULT);
    await startQuick({ taskId: "t1", placeId: "p1", text: " Fix it ", attempt: null, start, remember: () => undefined });
    expect(start).toHaveBeenCalledWith("t1", expect.objectContaining({ body: "Fix it" }));
  });

  it("needs a machine", () => {
    expect(canSend({ quick: true, place: null, payload: null, overLimit: false })).toBe(false);
  });

  it("opens on the pick, else the last machine, else one that starts now", () => {
    const a = place({ id: "a", starts: "when_open" });
    const b = place({ id: "b", starts: "now" });
    expect(quickPlace([a, b], null, () => null)?.id).toBe("b");
    expect(quickPlace([a, b], null, () => "a")?.id).toBe("a");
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
    const done = await startQuick({ taskId: "t1", placeId, text, attempt, start, remember: () => undefined });
    if (done.ok) throw new Error("the stub refuses each start");
    return done;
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
    const failed = await startQuick({ taskId: "t1", placeId: "p1", text: "", attempt: null, start, remember });
    expect(remember).not.toHaveBeenCalled();
    const done = await startQuick({
      taskId: "t1", placeId: "p1", text: "", attempt: failed.attempt, start: async () => RESULT, remember,
    });
    expect(done.attempt).toBeNull();
    expect(remember).toHaveBeenCalledTimes(1);
  });

  it("shows the server's own text for a 409", async () => {
    const busy = async () => { throw new ProjectsApiError("Another agent works on it.", 409); };
    const done = await startQuick({ taskId: "t1", placeId: "p1", text: "", attempt: null, start: busy, remember: () => undefined });
    expect(done).toMatchObject({ ok: false, error: "Another agent works on it." });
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

  it("starts in the long shape, and asks the gateway for the short one", () => {
    expect(src).toContain("const [quickStart, setQuickStart] = useState(false);");
    expect(src).toContain("setQuickStart(found?.quickStart === true);");
    expect(src).toContain("const quick = isQuickAsk(quickStart, targets.length);");
    expect(src).toContain("const ready = canSend({ quick, place, payload, overLimit });");
    expect(src).toContain("disabled={!ready || busy}");
    expect(src).toContain("if (!ready || busy) return;");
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
