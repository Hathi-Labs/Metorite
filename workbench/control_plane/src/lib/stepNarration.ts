/**
 * The step lines of a long chat turn (task 5843, `projects_ai_chat.md`
 * §24.13). Pure: no React, no DOM.
 *
 * With `CHAT_STEP_NARRATION_ORGS` on, the orchestrator writes one short line
 * between the steps of a long request, and the run sends the CUSTOM event
 * `step_narration` (`acb_skills.step_narration`). Both savers keep that event
 * on the row, so the live turn and a reload read the same mark.
 *
 * The rule of a step line (fix round 1). A text segment is a step line only
 * when all four are true:
 *
 * 1. Each step that started right after it is a READ of the one map
 *    (`placementOf` gives `evidence`) or a HAND-OFF. A hand-off is a step
 *    that the trail draws as "Asked <agent>" (`describeToolStep` gives
 *    `delegate`), or one of `isHandoffTool` and `isSpecialistTool` of
 *    `lib/chatStream.ts`. A text before a write, a card, a receipt or a tool
 *    that the map does not name stays answer text. A tool's `segmentCutoff`
 *    is the count of segments when it started.
 * 2. It has the shape of a step line (`stepLineShape`): one short paragraph,
 *    with no list, table, heading or code.
 * 3. A finished turn has two steps or more. With fewer, every text is answer.
 * 4. A finished turn keeps an answer: when every text would be a step line,
 *    the last one is the answer.
 *
 * The split blanks a step line in the body and never removes it, because a
 * card's and a tool's cutoff count the segments. With no mark, the message is
 * returned as it is, so a turn of a flag-off org draws as before.
 *
 * Fence: `src/lib/stepNarration.test.ts`.
 */

import { placementOf } from "@/lib/chatPlacement";
import { isHandoffTool, isSpecialistTool } from "@/lib/chatStream";
import type { ChatMessage, ToolEvent } from "@/lib/chatStore";
import { describeToolStep } from "@/lib/toolSteps";

/** The CUSTOM event of a run with step lines (`acb_skills.step_narration.EVENT`). */
export const STEP_NARRATION_EVENT = "step_narration";

/** The longest text that can be a step line, in characters. */
export const STEP_LINE_MAX = 300;

type Segment = { id: string; text: string };

/**
 * True when the text before *step* may be a step line: the step is a read of
 * the one map (`lib/chatPlacement.ts`) or a hand-off to another agent, by the
 * rule that names the trail row "Asked <agent>" (`lib/toolSteps.ts`). A
 * write, a card, a receipt and a tool that the map does not name are not.
 */
export function narratedStep(
  step: Pick<ToolEvent, "name" | "subAgentName"> & Partial<Pick<ToolEvent, "args" | "status" | "result" | "mcp">>,
): boolean {
  // A tool that the one map names is a read, or not a step of a line at all.
  const kind = placementOf(step.name);
  if (kind) return kind === "evidence";
  if (isHandoffTool(step.name) || isSpecialistTool(step.name, step.subAgentName)) return true;
  return describeToolStep({ status: "done", ...step }).kind === "delegate";
}

/**
 * True when *text* has the shape of a step line: one paragraph of at most
 * `STEP_LINE_MAX` characters, with no list, table, heading or code. A longer
 * or structured text is always answer text.
 */
export function stepLineShape(text: string): boolean {
  const t = text.trim();
  if (!t || t.length > STEP_LINE_MAX) return false;
  if (/\n\s*\n/.test(t)) return false;
  if (/^\s*([-*+]|\d+[.)])\s/m.test(t)) return false;
  if (/^\s*#{1,6}\s/m.test(t)) return false;
  if (/^\s*\|.*\|\s*$/m.test(t)) return false;
  return !t.includes("```");
}

/** True when the turn carries the step-line mark. */
export function stepNarrationOn(customEvents: ChatMessage["customEvents"]): boolean {
  return (customEvents ?? []).some((e) => e.name === STEP_NARRATION_EVENT);
}

export interface StepSplit {
  /** The segments of the answer body. A step line's text is blank, so each
   *  index stays. The same array as the message's when nothing is a step line. */
  body: Segment[] | undefined;
  /** The step lines, in order, each on one line. Empty when there are none. */
  lines: string[];
  /** The trail's narration: a step line's text at its index and "" at every
   *  other index. Empty when there are no step lines. */
  trail: string[];
}

/** True while the turn still works, so a later step can still follow. */
export function turnIsLive(m: Pick<ChatMessage, "streaming" | "isThinkingActive">): boolean {
  return !!m.streaming || !!m.isThinkingActive;
}

/**
 * Split the text segments of one assistant turn into the answer body and its
 * step lines. `live` is true while the run works: the answer can still come,
 * so no segment is kept back as the answer.
 */
export function splitStepLines(
  m: Pick<ChatMessage, "segments" | "toolEvents" | "customEvents">,
  live: boolean,
): StepSplit {
  const segments = m.segments;
  const none: StepSplit = { body: segments, lines: [], trail: [] };
  if (!segments?.length || !stepNarrationOn(m.customEvents)) return none;
  const tools = m.toolEvents ?? [];
  // Rule 3: a finished turn of fewer than 2 steps has no step line.
  if (!live && new Set(tools.map((t) => t.id)).size < 2) return none;
  const cuts = tools
    .map((t) => t.segmentCutoff)
    .filter((c): c is number => typeof c === "number" && Number.isInteger(c) && c > 0);
  if (cuts.length === 0) return none;
  const lastCut = Math.min(Math.max(...cuts), segments.length);
  const steps: number[] = [];
  for (let i = 0; i < lastCut; i++) {
    // Rule 2: the shape of a step line.
    if (!stepLineShape(segments[i].text)) continue;
    // Rule 1: each step that started right after this text is a read or a hand-off.
    const next = Math.min(...cuts.filter((c) => c > i));
    const after = tools.filter((t) => t.segmentCutoff === next);
    if (after.length > 0 && after.every(narratedStep)) steps.push(i);
  }
  // Rule 4: a finished turn keeps an answer. When every text is a step line,
  // the last one is the answer.
  if (!live && segments.every((s, i) => steps.includes(i) || !s.text.trim())) steps.pop();
  if (steps.length === 0) return none;
  const isStep = new Set(steps);
  return {
    body: segments.map((s, i) => (isStep.has(i) ? { ...s, text: "" } : s)),
    lines: steps.map((i) => segments[i].text.replace(/\s+/g, " ").trim()),
    trail: segments.map((s, i) => (isStep.has(i) ? s.text.trim() : "")),
  };
}

/**
 * The tools of a turn for a trail that holds step lines. A tool that started
 * before the first segment carries no `segmentCutoff`, and the trail sorts
 * such a tool after every segment. With step lines it started before them,
 * so it gets `0`. Every other tool is the same object.
 */
export function withStepCutoffs<T extends { segmentCutoff?: number }>(tools: T[]): T[] {
  return tools.map((t) => (typeof t.segmentCutoff === "number" ? t : { ...t, segmentCutoff: 0 }));
}
