// Task 5843, `projects_ai_chat.md` §24.13: the step lines of a long chat turn.
//
// The events of a recorded flag-on run go through the real reducers of the
// chat (`applyStreamEvent`, `applySubAgentEvent`, `withCustomEvent`), and
// `splitStepLines` then says what the screen draws. The same rule runs on a
// saved row, so a reload draws what the live turn drew.
//
// R7 fences named here:
//   * `step-lines-flag-off`: with no `step_narration` event, the split
//     returns the segments as they are and no step line (the flag-off bytes).
//   * `step-lines-live`: while the turn works, each short text that a read or
//     a hand-off followed is a step line, and the newest text is not.
//   * `step-lines-folded`: after the answer, the step lines are in the trail
//     by index and blank in the body, and the answer is the one body text.
//   * `step-lines-answer-stays` (fix round 1, P1 and P3): a text before a
//     write, a card, a receipt or a tool the map does not name stays answer
//     text, and so does a long or structured text before a hand-off.
//   * `step-lines-end-on-a-step`: a turn that ended on a step keeps its last
//     text as the answer.
//   * `step-lines-one-step` (P5): a finished turn of fewer than 2 steps has
//     no step line, preamble or not.
//   * `step-lines-phase` (P2): the mark sends no run event, so the run row
//     still reads the phase "Asking the model".
//   * `step-lines-label`: the mark is kept on the message, it is a label for
//     the checkpoint, and the generic panel hides it.

import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { checkpointIsEmpty, LABEL_EVENTS } from "@/lib/assistantCheckpoint";
import { segmentsForCache } from "@/lib/chatPlacement";
import { applyStreamEvent, applySubAgentEvent, withCustomEvent, type StreamFold } from "@/lib/chatStream";
import type { ChatMessage } from "@/lib/chatStore";
import { IDLE_RUN, reduceRun, runView, type RunEvent } from "@/lib/runStatus";
import { RUN_PHASE_WORDS } from "@/lib/runStep";
import {
  narratedStep,
  splitStepLines,
  STEP_LINE_MAX,
  STEP_NARRATION_EVENT,
  stepLineShape,
  stepNarrationOn,
  turnIsLive,
  withStepCutoffs,
} from "@/lib/stepNarration";

const here = path.dirname(fileURLToPath(import.meta.url));

const LINE_1 = "Found 4 purchase orders from Lutz for S14446. Now opening the newest one for the price.";
const LINE_2 = "The newest is PO-1182 from 2 Dec. Now checking the price list for it.";
const ANSWER = "The price on PO-1182 is 4,250 for each unit.";

type Ev = Record<string, unknown>;

const tool = (id: string, name: string): Ev[] => [
  { type: "tool_start", id, name, args: {} },
  { type: "tool_end", id, name, success: true, result: "ok" },
];
const text = (id: string, words: string): Ev[] => [
  { type: "message_start", messageId: id },
  { type: "delta", content: words, messageId: id },
  { type: "message_end", messageId: id },
];
const MARK: Ev = { type: "custom", name: STEP_NARRATION_EVENT, value: { on: true } };

/** Step, line, step, line, step: the run before its answer. */
function head(mark = true): Ev[] {
  return [
    ...(mark ? [MARK] : []),
    ...tool("t-1", "find_tasks"),
    ...text("m-1", LINE_1),
    ...tool("t-2", "read_email"),
    ...text("m-2", LINE_2),
    { type: "tool_start", id: "t-3", name: "task_detail", args: {} },
  ];
}
const tail: Ev[] = [
  { type: "tool_end", id: "t-3", name: "task_detail", success: true, result: "ok" },
  ...text("m-3", ANSWER),
  { type: "done" },
];

/** The two loops of the hook: the reducer, and the custom events it keeps. */
function play(events: Ev[], start?: ChatMessage): ChatMessage {
  const fold: StreamFold = { foldedAnswerIdx: -1 };
  let m: ChatMessage = start ?? {
    id: "a1", role: "assistant", content: "", timestamp: 0, isThinkingActive: true,
  };
  for (const e of events) {
    const type = String(e.type);
    m = type === "custom"
      ? withCustomEvent(m, String(e.name), e.value)
      : type.startsWith("sub_agent_")
        ? applySubAgentEvent(m, e)
        : applyStreamEvent(m, e, fold);
  }
  return m;
}

describe("step-lines-flag-off", () => {
  it("returns the segments as they are, with no step line", () => {
    const m = play([...head(false), ...tail]);
    expect(stepNarrationOn(m.customEvents)).toBe(false);
    for (const live of [true, false]) {
      const split = splitStepLines(m, live);
      expect(split.body).toBe(m.segments);
      expect(split.lines).toEqual([]);
      expect(split.trail).toEqual([]);
    }
  });
});

describe("step-lines-live", () => {
  it("draws each text that a step followed as a step line", () => {
    const m = play(head());
    expect(turnIsLive(m)).toBe(true);
    expect(stepNarrationOn(m.customEvents)).toBe(true);
    const split = splitStepLines(m, true);
    expect(split.lines).toEqual([LINE_1, LINE_2]);
    expect(split.body?.map((s) => s.text)).toEqual(["", ""]);
  });

  it("keeps the newest text as body until a step follows it", () => {
    const m = play([...head(), ...tail.slice(0, 1), ...text("m-3", "The price on PO-1182")]);
    const split = splitStepLines(m, true);
    expect(split.lines).toEqual([LINE_1, LINE_2]);
    expect(split.body?.map((s) => s.text)).toEqual(["", "", "The price on PO-1182"]);
  });

  it("joins a step line that wraps into one line", () => {
    const m = play([MARK, ...tool("t-1", "find_tasks"), ...text("m-1", "Found 4.\nNow  opening one."),
      { type: "tool_start", id: "t-2", name: "task_detail", args: {} }]);
    expect(splitStepLines(m, true).lines).toEqual(["Found 4. Now opening one."]);
  });
});

describe("step-lines-folded", () => {
  it("moves the step lines into the trail, and the answer is the one body text", () => {
    const m = play([...head(), ...tail]);
    expect(turnIsLive(m)).toBe(false);
    const split = splitStepLines(m, false);
    expect(split.body?.map((s) => s.text)).toEqual(["", "", ANSWER]);
    expect(split.trail).toEqual([LINE_1, LINE_2, ""]);
    expect(split.lines).toEqual([LINE_1, LINE_2]);
    // The ids and the count stay, so every cutoff still points at its place.
    expect(split.body?.map((s) => s.id)).toEqual(m.segments?.map((s) => s.id));
  });

  it("gives the trail the order of the run: step, line, step, line, step", () => {
    const m = play([...head(), ...tail]);
    const tools = withStepCutoffs(m.toolEvents ?? []);
    expect(tools.map((t) => t.segmentCutoff)).toEqual([0, 1, 2]);
    // A tool that has its cutoff is the same object.
    expect(tools[1]).toBe(m.toolEvents?.[1]);
  });

  it("reads a saved row the same way (no streaming flag, the mark in customEvents)", () => {
    const live = play([...head(), ...tail]);
    const row: ChatMessage = {
      id: "r1", role: "assistant", timestamp: 0,
      content: live.segments!.map((s) => s.text).join("\n\n"),
      segments: live.segments, toolEvents: live.toolEvents, customEvents: live.customEvents,
    };
    expect(splitStepLines(row, turnIsLive(row))).toEqual(splitStepLines(live, false));
  });
});

/** A hand-off to the Projects agent, as the orchestrator names it, with one
 *  step of its sub-run (that is how the chat knows the tool is a hand-off). */
function handOff(id: string): Ev[] {
  return [
    { type: "tool_start", id, name: "projects_assistant", args: { task: "List the open tasks of Lutz" } },
    { type: "sub_agent_tool_start", agentName: "projects-assistant", id: `${id}-s`, name: "list_tasks" },
    { type: "sub_agent_tool_end", id: `${id}-s`, success: true, result: "ok" },
    { type: "tool_end", id, name: "projects_assistant", success: true, result: "ok" },
  ];
}

describe("step-lines-answer-stays", () => {
  const ANSWER_LONG = "Lutz quoted 4,250 for each unit on PO-1182, 6% under the list price. "
    + "The quote is valid until 20 Dec, and delivery takes 3 weeks.";

  it("probe A: an answer, then a write, then a coda: the answer stays in the body", () => {
    for (const write of ["profile_remember", "save_memory", "create_task"]) {
      const m = play([
        MARK, ...tool("t-1", "find_tasks"), ...text("m-1", ANSWER_LONG),
        ...tool("t-2", write), ...text("m-2", "I saved this."), { type: "done" },
      ]);
      const split = splitStepLines(m, false);
      expect(split.lines, write).toEqual([]);
      expect(split.body, write).toBe(m.segments);
      expect(splitStepLines(m, true).lines, `${write}, live`).toEqual([]);
    }
  });

  it("P3: the text before a write that raises its own approval card stays, live and after", () => {
    const ask = "I will make the task for Lutz now. Approve it below.";
    const m = play([
      MARK, ...tool("t-1", "find_tasks"), ...text("m-1", ask),
      { type: "tool_start", id: "t-2", name: "create_task", args: { title: "Call Lutz" } },
      { type: "custom", name: "confirmation_requested", value: { request_id: "r1", title: "Create a task" } },
    ]);
    const split = splitStepLines(m, true);
    expect(split.lines).toEqual([]);
    expect(split.body?.map((s) => s.text)).toEqual([ask]);
  });

  it("keeps the text before an ask card or an answer card", () => {
    const draft = "Here is the draft to Lutz. Approve it to send.";
    for (const card of ["request_confirmation", "ask_questions", "emit_generative_ui"]) {
      const m = play([
        MARK, ...tool("t-1", "find_tasks"), ...text("m-1", LINE_1),
        ...tool("t-2", "read_email"), ...text("m-2", draft),
        { type: "tool_start", id: "t-3", name: card, args: {} },
      ]);
      const split = splitStepLines(m, true);
      expect(split.lines, card).toEqual([LINE_1]);
      expect(split.body?.map((s) => s.text), card).toEqual(["", draft]);
    }
  });

  it("keeps the text before a tool that the map does not name", () => {
    const m = play([
      MARK, ...tool("t-1", "find_tasks"), ...text("m-1", LINE_1),
      ...tool("t-2", "search_company"), ...text("m-2", ANSWER), { type: "done" },
    ]);
    expect(narratedStep({ name: "search_company" })).toBe(false);
    expect(splitStepLines(m, false).lines).toEqual([]);
  });

  it("draws a short text before a hand-off as a step line", () => {
    const m = play([
      MARK, ...tool("t-1", "find_tasks"), ...text("m-1", LINE_1),
      ...handOff("t-2"), ...text("m-2", ANSWER), { type: "done" },
    ]);
    expect(narratedStep(m.toolEvents![1])).toBe(true);
    expect(narratedStep({ name: "call_agent" })).toBe(true);
    const split = splitStepLines(m, false);
    expect(split.lines).toEqual([LINE_1]);
    expect(split.body?.map((s) => s.text)).toEqual(["", ANSWER]);
  });

  it("draws a text before a hand-off whose sub-run sent no step, by the trail's own rule", () => {
    // A saved row of a real run: the second hand-off had no sub-run step, so
    // it has no `subAgentName`. The trail still draws it "Asked Projects
    // assistant" from its one `task` argument.
    const m = play([
      MARK, ...handOff("t-1"), ...text("m-1", LINE_1),
      ...tool("t-2", "projects_assistant").map((e) => ({ ...e, args: { task: "Check the calendar of tomorrow" } })),
      ...text("m-2", ANSWER), { type: "done" },
    ]);
    expect(m.toolEvents![1].subAgentName).toBeUndefined();
    expect(narratedStep(m.toolEvents![1])).toBe(true);
    expect(splitStepLines(m, false).lines).toEqual([LINE_1]);
    // A tool with other arguments is no hand-off by that rule.
    expect(narratedStep({ name: "search_company", args: { query: "Lutz orders" } })).toBe(false);
  });

  it("keeps a long or structured text before a hand-off as answer text", () => {
    const list = "Here is what I found:\n\n- PO-1182 from 2 Dec\n- PO-1170 from 28 Nov";
    const table = "| PO | Date |\n|---|---|\n| PO-1182 | 2 Dec |";
    const heading = "## Orders\nPO-1182 is the newest.";
    const long = `${"Lutz sent four orders this quarter. ".repeat(9)}Now asking Projects.`;
    expect(long.length).toBeGreaterThan(STEP_LINE_MAX);
    for (const words of [list, table, heading, long, ANSWER_LONG + "\n\nNow asking Projects."]) {
      expect(stepLineShape(words), words).toBe(false);
      const m = play([
        MARK, ...tool("t-1", "find_tasks"), ...text("m-1", words),
        ...handOff("t-2"), ...text("m-2", "Done."), { type: "done" },
      ]);
      expect(splitStepLines(m, false).lines, words).toEqual([]);
      expect(splitStepLines(m, true).lines, `${words}, live`).toEqual([]);
    }
    expect(stepLineShape(LINE_1)).toBe(true);
  });
});

describe("step-lines-end-on-a-step", () => {
  it("keeps the last text as the answer when every text would be a step line", () => {
    const m = play([
      MARK, ...tool("t-1", "find_tasks"), ...text("m-1", LINE_1),
      ...tool("t-2", "read_email"), ...text("m-2", ANSWER),
      ...tool("t-3", "task_detail"), { type: "done" },
    ]);
    const split = splitStepLines(m, false);
    expect(split.lines).toEqual([LINE_1]);
    expect(split.body?.map((s) => s.text)).toEqual(["", ANSWER]);
  });
});

describe("step-lines-one-step", () => {
  it("draws no step line for a one-step turn", () => {
    const m = play([MARK, ...tool("t-1", "list_tasks"), ...text("m-1", "You have 3 open tasks."), { type: "done" }]);
    for (const live of [true, false]) {
      const split = splitStepLines(m, live);
      expect(split.lines).toEqual([]);
      expect(split.body).toBe(m.segments);
    }
  });

  it("probe B: a one-step turn with a preamble ends with the preamble in the answer", () => {
    const pre = "Let me check your tasks.";
    const working = play([MARK, ...text("m-1", pre), { type: "tool_start", id: "t-1", name: "list_tasks", args: {} }]);
    // Live, the line may show for a moment.
    expect(splitStepLines(working, true).lines).toEqual([pre]);
    const m = play([MARK, ...text("m-1", pre), ...tool("t-1", "list_tasks"),
      ...text("m-2", "You have 3 open tasks."), { type: "done" }]);
    const split = splitStepLines(m, false);
    expect(split.lines).toEqual([]);
    expect(split.body).toBe(m.segments);
  });

  it("draws no step line for a turn with no step", () => {
    const m = play([MARK, ...text("m-1", "Hello."), { type: "done" }]);
    expect(splitStepLines(m, false).lines).toEqual([]);
  });
});

describe("step-lines-phase", () => {
  /** The hook's order of calls for the run row, as `runPhaseWords.test.ts` has
   *  it: a phase goes to `reduceRun`, the mark goes nowhere (it `continue`s). */
  function row(markMovesTheRun: boolean): string | null {
    let run = reduceRun(IDLE_RUN, { type: "send", at: 0, messageId: "a1" } as RunEvent);
    run = reduceRun(run, { type: "phase", at: 100, word: RUN_PHASE_WORDS.gathering });
    if (markMovesTheRun) run = reduceRun(run, { type: "event", at: 150, step: null } as RunEvent);
    run = reduceRun(run, { type: "phase", at: 1500, word: RUN_PHASE_WORDS.asking });
    return runView(run, 2000)?.label ?? null;
  }

  it("P2: with the mark, the run row still reads Asking the model", () => {
    expect(row(false)).toBe(RUN_PHASE_WORDS.asking);
    // The defect of before: a run event for the mark made the row refuse the phase.
    expect(row(true)).not.toBe(RUN_PHASE_WORDS.asking);
  });

  it("P2: both loops of the hook keep the mark and send no run event for it", () => {
    const hook = readFileSync(path.join(here, "../hooks/useAgentChat.ts"), "utf8");
    const blocks = hook.split("if (evtName === STEP_NARRATION_EVENT) {").slice(1);
    expect(blocks).toHaveLength(2);
    for (const b of blocks) {
      const body = b.slice(0, b.indexOf("}"));
      expect(body).toMatch(/withCustomEvent\(m, evtName/);
      expect(body).toContain("continue;");
      expect(body).not.toContain("dispatchRun");
    }
  });
});

describe("step-lines-label", () => {
  it("keeps the mark on the message, as a label of the checkpoint", () => {
    const m = play([MARK]);
    expect(m.customEvents?.map((e) => e.name)).toEqual([STEP_NARRATION_EVENT]);
    expect(LABEL_EVENTS.has(STEP_NARRATION_EVENT)).toBe(true);
    expect(checkpointIsEmpty({ threadId: "t", content: "", customEvents: m.customEvents })).toBe(true);
  });

  it("keeps the segments of a marked turn in the local cache, and only of a marked turn", () => {
    const m = play([...head(), ...tail]);
    expect(segmentsForCache(m.segments, m.customEvents)).toEqual(m.segments);
    const plain = play([...head(false), ...tail]);
    expect(segmentsForCache(plain.segments, plain.customEvents)).toBeUndefined();
  });

  it("names the server's event, and the generic panel hides it", () => {
    const py = readFileSync(path.join(here, "../../../../packages/acb_skills/acb_skills/step_narration.py"), "utf8");
    expect(py).toContain(`EVENT = "${STEP_NARRATION_EVENT}"`);
    const panel = readFileSync(path.join(here, "../components/GenerativeUIPanel.tsx"), "utf8");
    const hidden = panel.split("const PANEL_HIDDEN_EVENTS")[1].split("]);")[0];
    expect(hidden).toContain(`"${STEP_NARRATION_EVENT}"`);
  });
});
