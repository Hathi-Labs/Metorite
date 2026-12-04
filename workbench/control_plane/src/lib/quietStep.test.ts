// SBX-21c (task 3982, `agent_sandbox.md` §12.11 decision 3, done-when 13 to 18): the client half of
// the progress-line contract. The server sends one closed event, `quiet_step`, with the value
// `{"on": bool}`. The run row then shows ONE line of fixed client words (`QUIET_STEP_WORDS`). The
// client never draws a server string, and no loop or save keeps the event. Fence SBX-F28 (vitest half).
//
// R7 fences named here:
//   * `quiet-words` (13): with quiet on, the row shows the fixed words. With quiet off, the step again.
//   * `quiet-only-on` (14): a value with a text key still draws only the fixed words.
//   * `quiet-card` (15): a card shows `WAITING_LABEL`. When it closes, the fixed words come back.
//   * `quiet-replay` (16): the attach starts from no quiet step, and the replay ends in the true state.
//   * `quiet-not-kept` (17): `withCustomEvent` and the BFF route keep no `quiet_step`.
//   * `quiet-labels` (18): the step labels of `build_tool` and `run_tool` name no tool and no sandbox.
//   * `quiet-wired`: both hook loops dispatch the event, and with no event the row is unchanged.
//
// Mutation 1: make `runView` "working" read `s.step || s.quietStep`. `quiet-words` turns red.
// Mutation 2: let `quietStepOf` return true for any object. `quiet-only-on` turns red.
// Mutation 3: clear `quietStep` in `to()` for `waiting_for_you` too. `quiet-card` turns red.
// Mutation 4: drop `quietStep: null` from the "attach" case. `quiet-replay` turns red.
// Mutation 5: drop the `QUIET_STEP_EVENT` line from `withCustomEvent`. `quiet-not-kept` turns red.
// Mutation 6: remove the `build_tool` row of `NAMED`. `quiet-labels` turns red.
// Mutation 7: remove the quiet branch from one hook loop. `quiet-wired` turns red.
// Mutation 8: drop `isActive && quietStep ?` from the header title. `quiet-header` turns red.
// Mutation 9: drop the `quietStep` term from `sameRun`. `quiet-same-run` turns red.
//
//   * `quiet-header` (F1 of the verify, 2026-12-04): while a quiet step runs, the closed trail
//     header shows no step, no reasoning tail and no phase. With no quiet step it is as before.
//   * `quiet-same-run`: a server row that changes only the quiet step is a change.

import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { QUIET_STEP_EVENT, quietStepOf, withCustomEvent } from "@/lib/chatStream";
import type { ChatMessage } from "@/lib/chatStore";
import { FIRST_STEP, IDLE_RUN, WAITING_LABEL, reduceRun, runView, type RunEvent, type RunStatus } from "@/lib/runStatus";
import { QUIET_STEP_WORDS } from "@/lib/runStep";
import { describeToolStep } from "@/lib/toolSteps";
import type { ToolEvent } from "@/components/MarkdownMessage";
import ThinkingContainer, { QUIET_HEADER } from "@/components/ThinkingContainer";

const STEP = "Reading the project tree";

function send(): RunStatus {
  return reduceRun(IDLE_RUN, { type: "send", at: 0, messageId: "a1" } as RunEvent);
}

/** What the hook does with one `quiet_step` value: read only `on`, then dispatch fixed words. */
function quiet(s: RunStatus, value: unknown, at: number): RunStatus {
  const on = quietStepOf(value);
  if (on === null) return s;
  return reduceRun(s, { type: "quiet", at, word: on ? QUIET_STEP_WORDS : null });
}

function label(s: RunStatus, at: number): string | null {
  return runView(s, at)?.label ?? null;
}

describe("quiet step (SBX-21c)", () => {
  it("quiet-words: the words are one fixed sentence, with no tool name and no sandbox", () => {
    expect(QUIET_STEP_WORDS).toBe("Working on your request. This can take a few minutes.");
    expect(QUIET_STEP_WORDS).not.toMatch(/sandbox|build_tool|run_tool|find_tools|pkg:|\btool\b/i);
  });

  it("quiet-words (13): with quiet on the row shows the fixed words, and with quiet off the step again", () => {
    let s = reduceRun(send(), { type: "event", at: 100, step: STEP });
    expect(label(s, 200)).toBe(STEP);
    s = quiet(s, { on: true }, 300);
    expect(s.phase).toBe("working");
    expect(label(s, 400)).toBe(QUIET_STEP_WORDS);
    // A later event, a new step, does not take the line away while quiet is on.
    s = reduceRun(s, { type: "event", at: 2000, step: "Writing the reply" });
    expect(label(s, 2100)).toBe(QUIET_STEP_WORDS);
    s = quiet(s, { on: false }, 3000);
    expect(label(s, 3100)).toBe("Writing the reply");
    // A quiet step before any event shows on the first line too.
    expect(label(quiet(send(), { on: true }, 50), 60)).toBe(QUIET_STEP_WORDS);
  });

  it("quiet-only-on (14): a value with any text key draws only the fixed words", () => {
    const loud = { on: true, text: "build_tool in the sandbox pkg:abc", label: "Using build tool", tool: "run_tool" };
    const s = quiet(reduceRun(send(), { type: "event", at: 100, step: STEP }), loud, 200);
    expect(label(s, 300)).toBe(QUIET_STEP_WORDS);
    expect(JSON.stringify(s)).not.toMatch(/sandbox|build_tool|run_tool|pkg:/);
    // A value with no boolean `on` is ignored: the row is unchanged.
    const base = reduceRun(send(), { type: "event", at: 100, step: STEP });
    for (const v of [{ on: "true" }, { on: 1 }, { text: "hi" }, {}, null, undefined, "on", true, [true]]) {
      expect(quietStepOf(v), JSON.stringify(v)).toBeNull();
      expect(quiet(base, v, 200), JSON.stringify(v)).toBe(base);
    }
    expect(quietStepOf({ on: true })).toBe(true);
    expect(quietStepOf({ on: false, text: "x" })).toBe(false);
  });

  it("quiet-card (15): a card shows WAITING_LABEL, and the fixed words come back when it closes", () => {
    let s = quiet(reduceRun(send(), { type: "event", at: 100, step: STEP }), { on: true }, 200);
    s = reduceRun(s, { type: "card", at: 300, open: true });
    expect(runView(s, 400)).toMatchObject({ tone: "waiting", label: WAITING_LABEL });
    s = reduceRun(s, { type: "card", at: 500, open: false });
    expect(s.phase).toBe("working");
    expect(label(s, 600)).toBe(QUIET_STEP_WORDS);
    // A quiet step that starts while the card is open waits behind it too.
    let w = reduceRun(reduceRun(send(), { type: "event", at: 100, step: STEP }), { type: "card", at: 150, open: true });
    w = quiet(w, { on: true }, 200);
    expect(label(w, 250)).toBe(WAITING_LABEL);
    expect(label(reduceRun(w, { type: "card", at: 300, open: false }), 350)).toBe(QUIET_STEP_WORDS);
  });

  it("quiet-card (15): a terminal event and a Stop clear the line, and an ended run takes none", () => {
    const on = quiet(reduceRun(send(), { type: "event", at: 100, step: STEP }), { on: true }, 200);
    const done = reduceRun(on, { type: "stream_end", at: 300, terminal: true });
    expect(done.quietStep).toBeNull();
    expect(label(done, 400)).toBe("Done");
    const stopped = reduceRun(on, { type: "stop", at: 300 });
    expect(stopped.quietStep).toBeNull();
    expect(reduceRun(on, { type: "failed", at: 300 }).quietStep).toBeNull();
    expect(reduceRun(on, { type: "stream_end", at: 300, terminal: false }).quietStep).toBeNull();
    expect(quiet(done, { on: true }, 500)).toBe(done);
    expect(quiet(stopped, { on: true }, 500)).toBe(stopped);
    expect(quiet(IDLE_RUN, { on: true }, 500)).toBe(IDLE_RUN);
    // A new send starts with no quiet step.
    expect(reduceRun(on, { type: "send", at: 600, messageId: "a2" } as RunEvent).quietStep).toBeNull();
    // The same state again changes nothing, so the store notifies nobody.
    expect(quiet(on, { on: true }, 700)).toBe(on);
  });

  it("quiet-replay (16): the attach starts from none, and the replay ends in the true state", () => {
    const on = quiet(reduceRun(send(), { type: "event", at: 100, step: STEP }), { on: true }, 200);
    const attached = reduceRun(on, { type: "attach", at: 1000, messageId: "a1" });
    expect(attached.quietStep).toBeNull();
    // The replay brings "on", then "off", then "on" again: the step still runs.
    const live = [{ on: true }, { on: false }, { on: true }].reduce((s, v, i) => quiet(s, v, 1100 + i), attached);
    expect(label(live, 1200)).toBe(QUIET_STEP_WORDS);
    // A replay that brings "on" then "off" ends with the step, not the words.
    const over = [{ on: true }, { on: false }].reduce((s, v, i) => quiet(s, v, 1100 + i), reduceRun(attached, { type: "event", at: 1050, step: STEP }));
    expect(label(over, 1200)).toBe(STEP);
    // A server row of a new run holds no quiet step of the old one.
    const fresh = reduceRun(on, { type: "server", at: 5000, run: { state: "running", runId: "r2" }, streamOpen: false });
    const bound = reduceRun(on, { type: "server", at: 4000, run: { state: "running", runId: "r1" }, streamOpen: true });
    expect(bound.quietStep).toBe(QUIET_STEP_WORDS);
    expect(reduceRun(bound, { type: "server", at: 5000, run: { state: "running", runId: "r2" }, streamOpen: false }).quietStep).toBeNull();
    expect(fresh.phase).toBe("working");
  });

  it("quiet-not-kept (17): withCustomEvent keeps no quiet step, and the BFF forwards only the boolean", () => {
    const m: ChatMessage = { id: "a1", role: "assistant", content: "", timestamp: 0, streaming: true, toolEvents: [], progressLines: [] };
    expect(withCustomEvent(m, QUIET_STEP_EVENT, { on: true })).toBe(m);
    expect(withCustomEvent(m, "quiet_step", { on: false, text: "x" })).toBe(m);
    // A custom event of another name is still kept, so the guard is by name.
    expect(withCustomEvent(m, "artifact_created", { path: "a" }).customEvents).toHaveLength(1);
    const route = read("../app/api/agent/chat/route.ts");
    const branch = route.match(/ev\.name === QUIET_STEP_EVENT\) \{([\s\S]*?)\} else if \(t === "CUSTOM"\)/)?.[1] ?? "";
    expect(branch).toContain("quietStepOf(ev.value)");
    expect(branch).toContain('out = { type: "custom", name: QUIET_STEP_EVENT, value: { on } }');
    expect(branch).not.toMatch(/customEvents\.push|progressLines\.push|enqueue\(/);
    // The branch comes BEFORE the general CUSTOM branch, which saves each event.
    expect(route.indexOf("ev.name === QUIET_STEP_EVENT")).toBeLessThan(route.indexOf("customEvents.push({ ...cev"));
  });

  it("quiet-labels (18): the steps of build_tool and run_tool name no tool and no sandbox", () => {
    for (const name of ["build_tool", "run_tool", "user_tools__build_tool", "user_tools__run_tool"]) {
      for (const status of ["running", "done"] as const) {
        const step = describeToolStep({ name, args: { brief: "a sandbox brief", gap_id: "g1" }, status });
        expect(step.label, `${name} ${status}`).not.toMatch(/sandbox|build_tool|run_tool|build tool|run tool|\btool\b/i);
        expect(step.target ?? "", `${name} ${status}`).not.toMatch(/sandbox/i);
      }
    }
    expect(describeToolStep({ name: "build_tool", args: {}, status: "running" }).label).toBe("Building the steps for your request");
    expect(describeToolStep({ name: "run_tool", args: {}, status: "done" }).label).toBe("Ran the steps for your request");
  });

  it("quiet-wired: both hook loops dispatch the event, and with no event the row is as before", () => {
    const hook = read("../hooks/useAgentChat.ts");
    expect(hook.match(/evtName === QUIET_STEP_EVENT\) \{/g)).toHaveLength(2);
    expect(hook.match(/quietStepOf\(evt\.value \?\? evt\.data\)/g)).toHaveLength(2);
    expect(hook.match(/type: "quiet", at: Date\.now\(\), word: on \? QUIET_STEP_WORDS : null/g)).toHaveLength(2);
    // The save maps each field by name, and names no quiet step.
    expect(read("../components/AgentChat.tsx")).not.toContain("quietStep");
    expect(read("./sessions.ts")).not.toContain("quietStep");
    // With no quiet_step event, the row says what it said before.
    const s = send();
    expect(label(s, 10)).toBe(FIRST_STEP);
    expect(label(reduceRun(s, { type: "event", at: 100, step: STEP }), 200)).toBe(STEP);
    expect(label(reduceRun(s, { type: "event", at: 100, step: null }), 200)).toBe("Working");
  });
});

/** The text of the closed trail header, as the member sees it without a click. */
function header(props: { quietStep?: boolean; isActive?: boolean; phaseWord?: string }): { text: string; body: boolean } {
  const tools = [
    { id: "t1", name: "projects_tree", args: {}, status: "done", result: "ok" },
    { id: "t2", name: "build_tool", args: { brief: "the sandbox brief", gap_id: "g1" }, status: "running" },
  ] as unknown as ToolEvent[];
  const html = renderToStaticMarkup(
    createElement(ThinkingContainer, {
      toolEvents: tools, progressLines: ["build_tool"], isActive: props.isActive ?? true,
      reasoningBlocks: ["I will call build_tool with the gap_id g1 in the sandbox now"],
      phaseWord: props.phaseWord, quietStep: props.quietStep, answerStarted: false,
    }),
  );
  const head = (html.match(/<button[^>]*>([\s\S]*?)<\/button>/)?.[1] ?? html).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  return { text: head, body: /data-trail-body/.test(html) };
}

describe("quiet step, the trail header (SBX-21c, F1)", () => {
  it("quiet-header: a quiet step shows only the header's idle word, and no tool, tail or phase", () => {
    const quiet = header({ quietStep: true, phaseWord: "Asking the model" });
    expect(quiet.text).toBe(QUIET_HEADER);
    expect(quiet.text).not.toMatch(/sandbox|build_tool|gap_id|steps for your request|Read the project tree|Asking the model/i);
    // The trail starts closed: the member sees no body without a click.
    expect(quiet.body).toBe(false);
    // The header word is not a second copy of the row's sentence.
    expect(QUIET_HEADER).not.toBe(QUIET_STEP_WORDS);
  });

  it("quiet-header: with no quiet step, the header is as before", () => {
    const loud = header({});
    expect(loud.text).toContain("Building the steps for your request");
    expect(header({ quietStep: false }).text).toBe(loud.text);
    // A trail that has ended shows its summary, as before.
    expect(header({ quietStep: true, isActive: false }).text).toBe(header({ isActive: false }).text);
  });

  it("quiet-header: the bubble passes the flag through, and both loops set it", () => {
    const hook = read("../hooks/useAgentChat.ts");
    expect(hook).toMatch(/\bupd\(\(m\) => \(!!m\.quietStep === on \? m : \{ \.\.\.m, quietStep: on \}\)\)/);
    expect(hook).toMatch(/updLast\(\(m\) => \(!!m\.quietStep === on \? m : \{ \.\.\.m, quietStep: on \}\)\)/);
    expect(hook).toContain("quietStep: undefined,");
    expect(read("../components/MessageBubble.tsx")).toContain("quietStep={message.quietStep}");
    expect(read("../components/MarkdownMessage.tsx")).toContain("quietStep={quietStep}");
  });
});

describe("quiet step, sameRun (SBX-21c)", () => {
  it("quiet-same-run: a server row that clears only the quiet step is a change", () => {
    // The run goes on after its park (RESUME-3b, case A), and the stream reads it. The row clears
    // the quiet step, and each field that sameRun compares stays the same.
    const startedAt = "2026-12-04T10:00:00.000Z";
    const s: RunStatus = {
      ...IDLE_RUN, phase: "working", runKey: "id:r1", parkedRunKey: "id:r1", afterPark: true,
      startedAt: Date.parse(startedAt), serverSeenAt: 9_000, changedAt: 1, quietStep: QUIET_STEP_WORDS,
    };
    const next = reduceRun(s, { type: "server", at: 5_000, run: { state: "running", runId: "r1", startedAt }, streamOpen: true });
    expect(next).not.toBe(s);
    expect(next.quietStep).toBeNull();
  });
});

function read(rel: string): string {
  const here = path.dirname(fileURLToPath(import.meta.url));
  return readFileSync(path.join(here, rel), "utf8").replace(/\r\n/g, "\n");
}
