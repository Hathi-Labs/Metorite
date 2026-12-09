/**
 * The step lines of a long chat turn (task 5843, `projects_ai_chat.md`
 * §24.13). Pure: no React, no DOM.
 *
 * With `CHAT_STEP_NARRATION_ORGS` on, the orchestrator writes one short line
 * between the steps of a long request, and the run sends the CUSTOM event
 * `step_narration` (`acb_skills.step_narration`). Both savers keep that event
 * on the row, so the live turn and a reload read the same mark.
 *
 * The rule of a step line: a text segment that a step followed. A tool's
 * `segmentCutoff` is the count of segments when it started, so segment `i` is
 * a step line when a tool has a cutoff above `i`. Two texts stay answer text:
 * a text that a card followed (an ask or an answer card, `placementOf`),
 * because the member must read it beside the card, and the last text of a
 * finished turn whose body would be empty (a turn that ended on a step).
 *
 * The split blanks a step line in the body and never removes it, because a
 * card's and a tool's cutoff count the segments. With no mark, the message is
 * returned as it is, so a turn of a flag-off org draws as before.
 *
 * Fence: `src/lib/stepNarration.test.ts`.
 */

import { placementOf } from "@/lib/chatPlacement";
import type { ChatMessage } from "@/lib/chatStore";

/** The CUSTOM event of a run with step lines (`acb_skills.step_narration.EVENT`). */
export const STEP_NARRATION_EVENT = "step_narration";

type Segment = { id: string; text: string };

/** The kinds of a step whose text before it stays answer text: a card that
 *  the member answers or reads (`lib/chatPlacement.ts`). */
const CARD_PLACEMENTS: ReadonlySet<string> = new Set(["ask", "answer"]);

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
  const cuts = (m.toolEvents ?? [])
    .map((t) => t.segmentCutoff)
    .filter((c): c is number => typeof c === "number" && Number.isInteger(c) && c > 0);
  if (cuts.length === 0) return none;
  const lastCut = Math.min(Math.max(...cuts), segments.length);
  const tools = m.toolEvents ?? [];
  const steps: number[] = [];
  for (let i = 0; i < lastCut; i++) {
    if (!segments[i].text.trim()) continue;
    // The steps that started right after this text.
    const next = Math.min(...cuts.filter((c) => c > i));
    const card = tools.some((t) => t.segmentCutoff === next && CARD_PLACEMENTS.has(placementOf(t.name) ?? ""));
    if (!card) steps.push(i);
  }
  // A finished turn keeps an answer: when every text is a step line, the
  // last one is the answer.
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
