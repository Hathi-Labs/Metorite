// Task 5843, `projects_ai_chat.md` §24.13: the step lines of a long chat turn.
//
// Fix round 2 (2026-12-10): the model MARKS each step line with `[step]`, and
// text with no mark is ALWAYS answer text. The events of a recorded flag-on
// run go through the real reducers of the chat (`applyStreamEvent`,
// `applySubAgentEvent`, `withCustomEvent`), and `splitStepLines` then says
// what the screen draws. The same rule runs on a saved row.
//
// R7 fences named here:
//   * `step-lines-flag-off`: with no `step_narration` event, the split
//     returns the segments as they are, even when the text holds a mark.
//   * `step-lines-answer-stays`: the verifier's probes A, B, C, D, D2, H1,
//     H2b and H2c. Each keeps every unmarked text in the answer, live and
//     after the turn.
//   * `step-lines-marked`: marked lines show live, fold into the trail by
//     segment index, and the same split comes back from a saved row.
//   * `step-lines-half-mark`: the start of a mark that still streams never
//     shows raw.
//   * `step-lines-keep-an-answer`: a finished turn with only marked lines
//     keeps its last line as the answer.
//   * `step-lines-strip`: the flat content of a marked turn holds the answer.
//   * `step-lines-phase`: the mark sends no run event, so the run row still
//     reads the phase "Asking the model".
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
  isStepLine,
  splitStepLines,
  stepAnswer,
  STEP_LINE_PREFIX,
  STEP_NARRATION_EVENT,
  stepNarrationOn,
  stripStepLines,
  turnIsLive,
  withStepCutoffs,
} from "@/lib/stepNarration";

const here = path.dirname(fileURLToPath(import.meta.url));

const LINE_1 = "Found 4 purchase orders from Lutz for S14446. Now opening the newest one for the price.";
const LINE_2 = "The newest is PO-1182 from 2 Dec. Now checking the price list for it.";
const ANSWER = "The price on PO-1182 is 4,250 for each unit.";

type Ev = Record<string, unknown>;

const tool = (id: string, name: string, args: Ev = {}): Ev[] => [
  { type: "tool_start", id, name, args },
  { type: "tool_end", id, name, success: true, result: "ok" },
];
const text = (id: string, words: string): Ev[] => [
  { type: "message_start", messageId: id },
  { type: "delta", content: words, messageId: id },
  { type: "message_end", messageId: id },
];
const MARK: Ev = { type: "custom", name: STEP_NARRATION_EVENT, value: { on: true } };
const step = (words: string) => `${STEP_LINE_PREFIX}${words}`;

/** A hand-off to the Projects agent, with one step of its sub-run. */
function handOff(id: string): Ev[] {
  return [
    { type: "tool_start", id, name: "projects_assistant", args: { task: "List the open tasks of Lutz" } },
    { type: "sub_agent_tool_start", agentName: "projects-assistant", id: `${id}-s`, name: "list_tasks" },
    { type: "sub_agent_tool_end", id: `${id}-s`, success: true, result: "ok" },
    { type: "tool_end", id, name: "projects_assistant", success: true, result: "ok" },
  ];
}

/** Step, marked line, step, marked line, step: the run before its answer. */
function head(mark = true): Ev[] {
  return [
    ...(mark ? [MARK] : []),
    ...tool("t-1", "find_tasks"),
    ...text("m-1", step(LINE_1)),
    ...tool("t-2", "read_email"),
    ...text("m-2", step(LINE_2)),
    { type: "tool_start", id: "t-3", name: "task_detail", args: {} },
  ];
}
const tail: Ev[] = [
  { type: "tool_end", id: "t-3", name: "task_detail", success: true, result: "ok" },
  ...text("m-3", ANSWER),
  { type: "done" },
];

/** The two loops of the hook: the reducers, and the custom events they keep. */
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
  it("returns the segments as they are, even when the text holds a mark", () => {
    for (const run of [[...head(false), ...tail], [...text("m-1", step(LINE_1)), { type: "done" }]]) {
      const m = play(run);
      expect(stepNarrationOn(m.customEvents)).toBe(false);
      for (const live of [true, false]) {
        const split = splitStepLines(m, live);
        expect(split.body).toBe(m.segments);
        expect(split.lines).toEqual([]);
        expect(split.trail).toEqual([]);
      }
    }
  });
});

describe("step-lines-answer-stays", () => {
  const H1 = "Lutz quoted 4,250 for each unit on PO-1182. That is 6% under the list price of 4,520. "
    + "The quote holds until 20 Dec, and delivery takes 3 weeks from the day we send the order. "
    + "Neha Kulkarni owns the order, and she can confirm it with Lutz today if you approve the price and the date.";
  const H2B = "**PO-1182**: 4,250\n**PO-1170**: 4,300\n**PO-1166**: 4,410";
  const H2C = "• PO-1182: 4,250 from 2 Dec\n• PO-1170: 4,300 from 28 Nov";
  const LONG_LIST = "Here is what I found:\n\n- PO-1182 from 2 Dec\n- PO-1170 from 28 Nov";

  /** Every text of the run stays in the body, live and after the turn. */
  function keepsEveryText(name: string, events: Ev[], live: Ev[] = events) {
    const done = play(events);
    const split = splitStepLines(done, false);
    expect(split.lines, name).toEqual([]);
    expect(split.body, name).toBe(done.segments);
    const working = play(live.filter((e) => e.type !== "done"));
    const now = splitStepLines(working, true);
    expect(now.lines, `${name}, live`).toEqual([]);
    expect(now.body, `${name}, live`).toBe(working.segments);
  }

  it("probe A: an answer, then a write, then a coda", () => {
    for (const write of ["profile_remember", "save_memory", "create_task"]) {
      keepsEveryText(`A ${write}`, [
        MARK, ...tool("t-1", "find_tasks"), ...text("m-1", ANSWER),
        ...tool("t-2", write), ...text("m-2", "I saved this."), { type: "done" },
      ]);
    }
  });

  it("probe B: a one-step turn with a preamble", () => {
    keepsEveryText("B", [
      MARK, ...text("m-1", "Let me check your tasks."), ...tool("t-1", "list_tasks"),
      ...text("m-2", "You have 3 open tasks."), { type: "done" },
    ]);
  });

  it("probe C: the text before a card that waits on the member", () => {
    const draft = "Here is the draft to Lutz. Approve it to send.";
    keepsEveryText("C", [
      MARK, ...tool("t-1", "find_tasks"), ...text("m-1", draft),
      { type: "tool_start", id: "t-2", name: "request_confirmation", args: {} },
    ]);
    keepsEveryText("C create_task", [
      MARK, ...tool("t-1", "find_tasks"), ...text("m-1", "I will make the task for Lutz now."),
      { type: "tool_start", id: "t-2", name: "create_task", args: { title: "Call Lutz" } },
      { type: "custom", name: "confirmation_requested", value: { request_id: "r1" } },
    ]);
  });

  it("probe D: the text before an answer card", () => {
    keepsEveryText("D", [
      MARK, ...tool("t-1", "find_tasks"), ...text("m-1", "Here are the 4 orders as a table."),
      ...tool("t-2", "emit_generative_ui"), { type: "done" },
    ]);
  });

  it("probe D2: the text before a tool that the map does not name", () => {
    keepsEveryText("D2", [
      MARK, ...tool("t-1", "find_tasks"), ...text("m-1", LINE_1),
      ...tool("t-2", "search_company", { query: "Lutz" }), ...text("m-2", ANSWER), { type: "done" },
    ]);
  });

  it("probe H1: an answer of four sentences and about 280 characters before a read", () => {
    expect(H1.length).toBeGreaterThanOrEqual(280);
    keepsEveryText("H1", [
      MARK, ...tool("t-1", "find_tasks"), ...text("m-1", H1),
      ...tool("t-2", "task_detail"), ...text("m-2", "Done."), { type: "done" },
    ]);
  });

  it("probes H2b and H2c: a list with single newlines or bullets before a hand-off", () => {
    for (const [name, list] of [["H2b", H2B], ["H2c", H2C], ["list", LONG_LIST]] as const) {
      keepsEveryText(name, [
        MARK, ...tool("t-1", "find_tasks"), ...text("m-1", list),
        ...handOff("t-2"), ...text("m-2", "Done. The draft is in your outbox."), { type: "done" },
      ]);
    }
  });
});

describe("step-lines-marked", () => {
  it("draws each marked line live, and the newest unmarked text stays answer", () => {
    const m = play(head());
    expect(turnIsLive(m)).toBe(true);
    const split = splitStepLines(m, true);
    expect(split.lines).toEqual([LINE_1, LINE_2]);
    expect(split.body?.map((s) => s.text)).toEqual(["", ""]);
    const answering = play([...head(), ...tail.slice(0, 1), ...text("m-3", "The price on PO-1182")]);
    expect(splitStepLines(answering, true).body?.map((s) => s.text)).toEqual(["", "", "The price on PO-1182"]);
  });

  it("folds the marked lines into the trail by index after the turn", () => {
    const m = play([...head(), ...tail]);
    expect(turnIsLive(m)).toBe(false);
    const split = splitStepLines(m, false);
    expect(split.body?.map((s) => s.text)).toEqual(["", "", ANSWER]);
    expect(split.trail).toEqual([LINE_1, LINE_2, ""]);
    expect(split.body?.map((s) => s.id)).toEqual(m.segments?.map((s) => s.id));
    expect(withStepCutoffs(m.toolEvents ?? []).map((t) => t.segmentCutoff)).toEqual([0, 1, 2]);
  });

  it("takes a marked line out of a segment that also holds answer text", () => {
    const m = play([MARK, ...tool("t-1", "find_tasks"),
      ...text("m-1", `${step(LINE_1)}\nThe price is 4,250.`), ...handOff("t-2"), { type: "done" }]);
    const split = splitStepLines(m, false);
    expect(split.lines).toEqual([LINE_1]);
    expect(split.body?.map((s) => s.text)).toEqual(["The price is 4,250."]);
  });

  it("reads the mark in any case and after spaces, and nothing else as a mark", () => {
    for (const line of ["[step] a", "[Step] a", "  [STEP] a", "[step]\ta"]) expect(isStepLine(line), line).toBe(true);
    for (const line of ["Step: a", "a [step] b", "[steps] a", "- [step] a", "> [step] a", "[step]a", "[Step](https://x.test)"]) {
      expect(isStepLine(line), line).toBe(false);
    }
  });

  it("reads a saved row the same way (no streaming flag, the mark in customEvents)", () => {
    const live = play([...head(), ...tail]);
    const row: ChatMessage = {
      id: "r1", role: "assistant", timestamp: 0, content: stripStepLines(live.segments!.map((s) => s.text).join("\n\n")),
      segments: live.segments, toolEvents: live.toolEvents, customEvents: live.customEvents,
    };
    expect(splitStepLines(row, turnIsLive(row))).toEqual(splitStepLines(live, false));
  });

  it("a one-step turn that writes no mark has no step line", () => {
    const m = play([MARK, ...tool("t-1", "list_tasks"), ...text("m-1", "You have 3 open tasks."), { type: "done" }]);
    expect(splitStepLines(m, false).lines).toEqual([]);
  });
});

describe("step-lines-half-mark", () => {
  it("never shows the start of a mark while it streams, and shows plain text that only looks alike", () => {
    for (const half of ["[", "[s", "[ste", "[step", "[step]"]) {
      const m = play([MARK, ...tool("t-1", "find_tasks"), { type: "message_start", messageId: "m-1" },
        { type: "delta", content: half, messageId: "m-1" }]);
      expect(splitStepLines(m, true).body?.map((s) => s.text), half).toEqual([""]);
    }
    const plain = play([MARK, ...tool("t-1", "find_tasks"), { type: "message_start", messageId: "m-1" },
      { type: "delta", content: "[see the table]", messageId: "m-1" }]);
    expect(splitStepLines(plain, true).body).toBe(plain.segments);
  });
});

describe("step-lines-keep-an-answer", () => {
  it("keeps the last marked line as the answer when the turn wrote no other text", () => {
    const m = play([MARK, ...tool("t-1", "find_tasks"), ...text("m-1", step(LINE_1)),
      ...tool("t-2", "task_detail"), ...text("m-2", step(ANSWER)), { type: "done" }]);
    const split = splitStepLines(m, false);
    expect(split.lines).toEqual([LINE_1]);
    expect(split.body?.map((s) => s.text)).toEqual(["", ANSWER]);
  });
});

describe("step-lines-strip", () => {
  it("takes the marked lines out of the flat content, and keeps an answer", () => {
    expect(stripStepLines(`${step(LINE_1)}\n\n${step(LINE_2)}\n\n${ANSWER}`)).toBe(ANSWER);
    expect(stripStepLines("No mark here.\n")).toBe("No mark here.\n");
    expect(stripStepLines(step(ANSWER))).toBe(ANSWER);
  });

  it("runs each shared case of the server twin (E2, E7, E8, E4, E9 and the rest)", () => {
    const file = path.join(here, "../../../../tests/fixtures/step_line_cases.json");
    const { cases } = JSON.parse(readFileSync(file, "utf8")) as { cases: { name: string; text: string; strip: string }[] };
    expect(cases.length).toBeGreaterThanOrEqual(15);
    for (const c of cases) expect(stripStepLines(c.text), c.name).toBe(c.strip);
  });

  it("keeps a quoted line, a code block and a link of an answer in the body (E2, E7, E8)", () => {
    for (const words of [
      "Write each line like this:\n> [step] Found 4 orders.",
      "```\n[step] Found 4 orders.\n```",
      "[Step](https://example.com/step) one opens the form.",
    ]) {
      const m = play([MARK, ...tool("t-1", "find_tasks"), ...text("m-1", words),
        ...tool("t-2", "task_detail"), ...text("m-2", ANSWER), { type: "done" }]);
      expect(splitStepLines(m, false).body, words).toBe(m.segments);
      expect(splitStepLines(m, true).body, `${words}, live`).toBe(m.segments);
    }
  });

  it("the answer text of a live turn holds no raw mark and no half mark", () => {
    expect(stepAnswer(step(LINE_1), true)).toBe("");
    expect(stepAnswer("[st", true)).toBe("");
    expect(stepAnswer(`${step(LINE_1)}\nThe price`, true)).toBe("The price");
    expect(stepAnswer("No mark here.", true)).toBe("No mark here.");
    // After the turn, a text of marked lines only keeps its last line (rule 5).
    expect(stepAnswer(step(ANSWER), false)).toBe(ANSWER);
    expect(stepAnswer("[st", false)).toBe("[st");
  });

  it("matches the server twin by the same cases", () => {
    const py = readFileSync(path.join(here, "../../../../packages/acb_skills/acb_skills/step_narration.py"), "utf8");
    expect(py).toContain(`STEP_LINE_PREFIX = "${STEP_LINE_PREFIX}"`);
    const voice = readFileSync(path.join(here, "../../../../packages/acb_llm/acb_llm/voice.py"), "utf8");
    expect(voice).toContain(STEP_LINE_PREFIX.trim());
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
