/**
 * Tasks 6228 and 6226 — a stopped or parked reply never stays an empty
 * bubble, and the cancel names its source.
 *
 * R7 fences named here:
 *   * `chat-stop-line`: `stoppedLine` gives the words of the server's
 *     `orchestrator/run_end_line.stopped_line` for the same steps. The cases
 *     are the cases of `tests/unit/test_chat_stopped_line.py`. The line only
 *     counts steps: no second step vocabulary beside `lib/toolSteps.ts`.
 *   * `chat-stop-line-fill`: after a Stop that stopped a run
 *     (`cancelled: true`), an empty last reply gets the line. A reply with
 *     text, and a cancel that found no run, stay as they are.
 *   * `chat-park-line`: a parked `done` of a reply with no answer text shows
 *     `WAITING_LINE` (equal to the server's), and `run_resumed` takes it away.
 *   * `chat-cancel-source`: the cancel body carries `source`, and the cancel
 *     route passes only a value of the closed list to the gateway.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import {
  cancelRun,
  cancelSourceOf,
  stoppedLine,
  WAITING_LINE,
  withoutWaitingLine,
  withStoppedLine,
  withWaitingLine,
} from "./chatStop";

const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf-8");
const steps = (n: number) => Array.from({ length: n }, (_, i) => ({ id: `c${i}`, name: `tool_${i}`, status: "done" }));

describe("chat-stop-line", () => {
  it.each([
    [0, "Stopped."],
    [1, "Stopped after 1 step."],
    [4, "Stopped after 4 steps."],
  ])("%i steps give the server's words", (n, line) => {
    expect(stoppedLine(steps(n))).toBe(line);
  });

  it("says only Stopped. with no steps", () => {
    expect(stoppedLine(undefined)).toBe("Stopped.");
  });

  it("counts a step once by its id, and never a step that still runs", () => {
    const one = { id: "c1", status: "done" };
    expect(stoppedLine([one, one])).toBe("Stopped after 1 step.");
    expect(stoppedLine([{ id: "c2", status: "running" }])).toBe("Stopped.");
  });

  it("names no kind of step: the step header owns that", () => {
    const src = read("./chatStop.ts");
    expect(src).not.toMatch(/toolKind|web_search|fetch_page|emails?\b.*read/);
  });
});

describe("chat-stop-line-fill", () => {
  const user = { id: "u", role: "user", content: "Check my mail" };

  it("fills an empty last reply", () => {
    const reply = { id: "a", role: "assistant", content: "", toolEvents: steps(3) };
    const out = withStoppedLine([user, reply]);
    expect(out[1].content).toBe("Stopped after 3 steps.");
    expect(out[0]).toBe(user);
  });

  it("keeps a reply with text, or with segment text, and a chat that ends on a user turn", () => {
    const withText = [user, { id: "a", role: "assistant", content: "Half an answer" }];
    expect(withStoppedLine(withText)).toBe(withText);
    const withSeg = [user, { id: "a", role: "assistant", content: "", segments: [{ text: "Hi" }] }];
    expect(withStoppedLine(withSeg)).toBe(withSeg);
    const onUser = [user];
    expect(withStoppedLine(onUser)).toBe(onUser);
  });

  it("reads the gateway's cancelled answer", async () => {
    const answer = (body: string) =>
      (async () => new Response(body, { status: 200 })) as unknown as typeof fetch;
    expect(await cancelRun("t", answer('{"ok":true,"cancelled":true}'))).toEqual({ ok: true, cancelled: true });
    expect(await cancelRun("t", answer('{"ok":true,"cancelled":false}'))).toEqual({ ok: true, cancelled: false });
    expect(await cancelRun("t", answer("not json"))).toEqual({ ok: true, cancelled: false });
  });

  it("the hook fills the reply only after a Stop that stopped a run", () => {
    const hook = read("../hooks/useAgentChat.ts");
    const body = hook.slice(hook.indexOf("const stopGeneration = useCallback"));
    const gate = body.indexOf("if (out.cancelled) {");
    expect(gate).toBeGreaterThan(body.indexOf("stopConfirmed"));
    expect(body.indexOf("withStoppedLine(prev.messages)")).toBeGreaterThan(gate);
  });

  it("the cancel route passes the gateway's answer through", () => {
    const route = read("../app/api/agent/cancel/route.ts");
    expect(route).toMatch(/const text = await res\.text\(\);\s*return new Response\(text,/);
  });
});

describe("chat-park-line", () => {
  it("equals the server's WAITING_LINE", () => {
    const py = readFileSync(
      fileURLToPath(new URL("../../../../apps/services/orchestrator/orchestrator/run_end_line.py", import.meta.url)),
      "utf-8",
    );
    expect(py).toContain(`WAITING_LINE = "${WAITING_LINE}"`);
    expect(WAITING_LINE).toBe("Waiting for your OK on the card above.");
  });

  it("shows the line at a park of a reply with no text, and the resume takes it away", () => {
    const parked = withWaitingLine({ content: "", segments: [] as { text: string }[] });
    expect(parked.content).toBe(WAITING_LINE);
    const resumed = withoutWaitingLine(parked);
    expect(resumed.content).toBe("");
    // The resumed answer then streams into an empty reply.
    expect(`${resumed.content}Done: moved it.`).toBe("Done: moved it.");
  });

  it("never touches a reply with answer text", () => {
    const m = { content: "I read it." };
    expect(withWaitingLine(m)).toBe(m);
    expect(withoutWaitingLine(m)).toBe(m);
    const seg = { content: "", segments: [{ text: "Hi" }] };
    expect(withWaitingLine(seg)).toBe(seg);
  });

  it("the hook shows it at each parked done and drops it at run_resumed", () => {
    const hook = read("../hooks/useAgentChat.ts");
    expect(hook).toMatch(/if \(evt\.parked === true\) \{\s*sawPark = true;[\s\S]{0,200}upd\(withWaitingLine\);/);
    expect(hook).toContain("if (end.parked) updLast(withWaitingLine);");
    const resumed = hook.slice(hook.indexOf("case RUN_RESUMED_FRAME:"));
    const drop = resumed.indexOf("updLast(withoutWaitingLine);");
    expect(drop).toBeGreaterThan(0);
    expect(drop).toBeLessThan(resumed.indexOf("streaming: true"));
  });
});

describe("chat-cancel-source", () => {
  it("sends the source in the cancel body", async () => {
    const bodies: unknown[] = [];
    const fetchFn = (async (_url: string, init?: RequestInit) => {
      bodies.push(JSON.parse(String(init?.body)));
      return new Response("{}", { status: 200 });
    }) as unknown as typeof fetch;
    await cancelRun("t1", fetchFn, "esc");
    await cancelRun("t1", fetchFn);
    expect(bodies).toEqual([{ threadId: "t1", source: "esc" }, { threadId: "t1" }]);
  });

  it("knows only the closed list", () => {
    expect(cancelSourceOf("stop_button")).toBe("stop_button");
    expect(cancelSourceOf("edit")).toBe("edit");
    expect(cancelSourceOf("other")).toBeNull();
    expect(cancelSourceOf({ source: "esc" })).toBeNull();
  });

  it("each caller names its source, and the route passes only a listed one", () => {
    const chat = read("../components/AgentChat.tsx");
    expect(chat).toContain('stopGeneration(cancelSourceOf(source) ?? "stop_button")');
    expect(chat).toContain('handleStop("esc")');
    expect(chat).toContain('stop: () => stopGeneration("edit")');
    const route = read("../app/api/agent/cancel/route.ts");
    expect(route).toContain("source = cancelSourceOf(body.source)");
    expect(route).toMatch(/\/cancel\$\{source \? `\?source=\$\{source\}` : ""\}/);
  });
});
