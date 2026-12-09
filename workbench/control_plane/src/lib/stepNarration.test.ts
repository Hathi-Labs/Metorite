// Task 5843, `projects_ai_chat.md` §24.13: the step lines of a long chat turn.
//
// The events of a recorded flag-on run go through the real reducers of the
// chat (`applyStreamEvent`, `withCustomEvent`), and `splitStepLines` then
// says what the screen draws. The same rule runs on a saved row, so a reload
// draws what the live turn drew.
//
// R7 fences named here:
//   * `step-lines-flag-off`: with no `step_narration` event, the split
//     returns the segments as they are and no step line (the flag-off bytes).
//   * `step-lines-live`: while the turn works, each text that a step followed
//     is a step line, and the newest text is not.
//   * `step-lines-folded`: after the answer, the step lines are in the trail
//     by index and blank in the body, and the answer is the one body text.
//   * `step-lines-end-on-a-step`: a turn that ended on a step keeps its last
//     text as the answer.
//   * `step-lines-one-step`: a one-step turn has no step line.
//   * `step-lines-label`: the mark is kept on the message, it is a label for
//     the checkpoint, and the generic panel hides it.

import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { checkpointIsEmpty, LABEL_EVENTS } from "@/lib/assistantCheckpoint";
import { segmentsForCache } from "@/lib/chatPlacement";
import { applyStreamEvent, withCustomEvent, type StreamFold } from "@/lib/chatStream";
import type { ChatMessage } from "@/lib/chatStore";
import {
  splitStepLines,
  STEP_NARRATION_EVENT,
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
    ...tool("t-1", "search_company"),
    ...text("m-1", LINE_1),
    ...tool("t-2", "read_email"),
    ...text("m-2", LINE_2),
    { type: "tool_start", id: "t-3", name: "search_company", args: {} },
  ];
}
const tail: Ev[] = [
  { type: "tool_end", id: "t-3", name: "search_company", success: true, result: "ok" },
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
    m = e.type === "custom"
      ? withCustomEvent(m, String(e.name), e.value)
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
    const m = play([MARK, ...tool("t-1", "a"), ...text("m-1", "Found 4.\n\nNow  opening one."),
      { type: "tool_start", id: "t-2", name: "b", args: {} }]);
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

describe("step-lines-end-on-a-step", () => {
  it("keeps the last text as the answer when the turn ended on a step", () => {
    const m = play([
      MARK, ...tool("t-1", "search_company"), ...text("m-1", LINE_1),
      ...tool("t-2", "read_email"), ...text("m-2", ANSWER),
      ...tool("t-3", "save_memory"), { type: "done" },
    ]);
    const split = splitStepLines(m, false);
    expect(split.lines).toEqual([LINE_1]);
    expect(split.body?.map((s) => s.text)).toEqual(["", ANSWER]);
  });
});

describe("step-lines-before-a-card", () => {
  it("keeps the text before a card that waits on the member as answer text", () => {
    const draft = "Here is the draft to Lutz. Approve it to send.";
    const m = play([
      MARK, ...tool("t-1", "search_company"), ...text("m-1", LINE_1),
      ...tool("t-2", "read_email"), ...text("m-2", draft),
      { type: "tool_start", id: "t-3", name: "request_confirmation", args: {} },
    ]);
    for (const live of [true, false]) {
      const split = splitStepLines(m, live);
      expect(split.lines).toEqual([LINE_1]);
      expect(split.body?.map((s) => s.text)).toEqual(["", draft]);
    }
  });

  it("keeps the text before an answer card as answer text", () => {
    const intro = "Here are the 4 orders as a table.";
    const m = play([
      MARK, ...tool("t-1", "search_company"), ...text("m-1", LINE_1),
      ...tool("t-2", "read_email"), ...text("m-2", intro),
      ...tool("t-3", "emit_generative_ui"), { type: "done" },
    ]);
    const split = splitStepLines(m, false);
    expect(split.lines).toEqual([LINE_1]);
    expect(split.body?.map((s) => s.text)).toEqual(["", intro]);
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

  it("draws no step line for a turn with no step", () => {
    const m = play([MARK, ...text("m-1", "Hello."), { type: "done" }]);
    expect(splitStepLines(m, false).lines).toEqual([]);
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
