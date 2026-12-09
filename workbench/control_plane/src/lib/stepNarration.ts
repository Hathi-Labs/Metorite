/**
 * The step lines of a long chat turn (task 5843, `projects_ai_chat.md`
 * §24.13). Pure: no React, no DOM.
 *
 * With `CHAT_STEP_NARRATION_ORGS` on, the orchestrator writes one short line
 * between the steps of a long request, and the run sends the CUSTOM event
 * `step_narration` (`acb_skills.step_narration`). Both savers keep that event
 * on the row, so the live turn and a reload read the same mark.
 *
 * The rule of a step line (fix round 2, 2026-12-10). The model MARKS each
 * step line: a line of its text that starts with `[step]`. Model text with no
 * mark is ALWAYS answer text. The chat never guesses a step line from the
 * shape of a text or from the step after it, because two reviews found
 * answers that such a guess hid in the trail. So the worst case is a missing
 * step line, never a hidden answer.
 *
 * 1. Only a turn with the `step_narration` label reads the marks. Any other
 *    turn draws as before, byte for byte.
 * 2. A mark is `[step]` at the very start of a line (after spaces only),
 *    then a space or a tab, in any case, outside a fenced code block. So a
 *    quoted line (`> [step]`), a list item, a line in a code block and a
 *    link (`[Step](…)`) are answer text (fix round 3).
 * 3. Each marked line leaves the body. The rest of its segment stays.
 * 4. While the turn works, a last line that is still the start of the mark
 *    ("[", "[st", "[step") does not show, so a half mark never draws raw.
 * 5. A finished turn keeps an answer: when the turn has no text but marked
 *    lines, its last marked line is the answer, with no mark.
 *
 * `stepAnswer` is the same rule for the flat `content` of a turn: the
 * fallback text of the body and the text that Copy takes.
 *
 * The split keeps each segment, and its index, because a card's and a tool's
 * cutoff count the segments.
 *
 * Fence: `src/lib/stepNarration.test.ts`.
 */

import type { ChatMessage } from "@/lib/chatStore";

/** The CUSTOM event of a run with step lines (`acb_skills.step_narration.EVENT`). */
export const STEP_NARRATION_EVENT = "step_narration";

/** The mark that starts a step line (`acb_skills.step_narration.STEP_LINE_PREFIX`). */
export const STEP_LINE_PREFIX = "[step] ";

/** A marked line: the mark at the very start, after spaces only, then a
 *  space or a tab, in any case (rule 2). `[step](` is a link, not a mark. */
const MARKED = /^[ \t]*\[step\][ \t]+/i;
/** The line that opens or closes a fenced code block. */
const FENCE = /^[ \t]{0,3}(```|~~~)/;

type Segment = { id: string; text: string };

/** True when the turn carries the step-line mark. */
export function stepNarrationOn(customEvents: ChatMessage["customEvents"]): boolean {
  return (customEvents ?? []).some((e) => e.name === STEP_NARRATION_EVENT);
}

/** True when *line*, outside a code block, is a marked line. */
export function isStepLine(line: string): boolean {
  return MARKED.test(line);
}

/** The marked rows of *rows*, outside a fenced code block, and whether a
 *  code block is still open after the last row. */
function markedRows(rows: readonly string[]): { marks: Set<number>; openFence: boolean } {
  const marks = new Set<number>();
  let inFence = false;
  rows.forEach((row, j) => {
    if (FENCE.test(row)) inFence = !inFence;
    else if (!inFence && MARKED.test(row)) marks.add(j);
  });
  return { marks, openFence: inFence };
}

/** True when *line* is only the start of the mark, so far ("[", "[st", "[step"). */
function isHalfMark(line: string): boolean {
  const t = line.trimStart().toLowerCase();
  return t.length > 0 && t.length < STEP_LINE_PREFIX.length && STEP_LINE_PREFIX.startsWith(t);
}

export interface StepSplit {
  /** The segments of the answer body, with the marked lines taken out. Each
   *  index stays. The same array as the message's when nothing changes. */
  body: Segment[] | undefined;
  /** The step lines, in order, each on one line. Empty when there are none. */
  lines: string[];
  /** The trail's narration: the step lines of each segment at its index, and
   *  "" at every other index. Empty when there are no step lines. */
  trail: string[];
}

/** True while the turn still works, so a later step can still follow. */
export function turnIsLive(m: Pick<ChatMessage, "streaming" | "isThinkingActive">): boolean {
  return !!m.streaming || !!m.isThinkingActive;
}

/**
 * Split the text segments of one assistant turn into the answer body and its
 * marked step lines. `live` is true while the run works.
 */
export function splitStepLines(
  m: Pick<ChatMessage, "segments" | "customEvents">,
  live: boolean,
): StepSplit {
  const segments = m.segments;
  const none: StepSplit = { body: segments, lines: [], trail: [] };
  if (!segments?.length || !stepNarrationOn(m.customEvents)) return none;
  let changed = false;
  const lines: string[] = [];
  const perSegment: string[][] = [];
  const body = segments.map((s, i) => {
    const own: string[] = [];
    const rows = s.text.split("\n");
    const { marks, openFence } = markedRows(rows);
    const kept = rows.filter((row, j) => {
      if (marks.has(j)) {
        const words = row.replace(MARKED, "").replace(/\s+/g, " ").trim();
        if (words) own.push(words);
        return false;
      }
      // Rule 4: the start of a mark that still streams never shows.
      return !(live && !openFence && i === segments.length - 1 && j === rows.length - 1 && isHalfMark(row));
    });
    perSegment.push(own);
    lines.push(...own);
    if (kept.length === rows.length) return s;
    changed = true;
    const text = kept.join("\n");
    return { ...s, text: text.trim() ? text : "" };
  });
  if (!changed) return none;
  // Rule 5: a finished turn keeps an answer.
  if (!live && lines.length > 0 && body.every((s) => !s.text.trim())) {
    let at = perSegment.length - 1;
    while (at > 0 && perSegment[at].length === 0) at--;
    const answer = perSegment[at].pop() ?? "";
    lines.pop();
    body[at] = { ...body[at], text: answer };
  }
  return {
    body,
    lines,
    trail: lines.length > 0 ? perSegment.map((own) => own.join("\n\n")) : [],
  };
}

/**
 * The answer text of a flat *text* of a labelled turn: the marked lines go
 * (rule 2). While the turn works (`live`), a last line that is the start of
 * a mark goes too, and a text of marked lines only is "", so no raw or half
 * mark ever draws. After the turn, when every line is marked, the last one,
 * with no mark, is the answer (rule 5). With no mark, *text* comes back as it
 * is. `MessageBubble` draws and copies this text (fix round 3).
 */
export function stepAnswer(text: string, live: boolean): string {
  const rows = text.split("\n");
  const { marks, openFence } = markedRows(rows);
  const last = rows.length - 1;
  const half = live && !openFence && !marks.has(last) && isHalfMark(rows[last]);
  if (marks.size === 0 && !half) return text;
  const answer = rows.filter((_, j) => !marks.has(j) && !(half && j === last)).join("\n").trim();
  if (answer || live || marks.size === 0) return answer;
  return rows[Math.max(...marks)].replace(MARKED, "").trim();
}

/**
 * *text* with each marked line taken out: the flat `content` of a turn with
 * the label (`route.ts`), after the turn. The twin of `strip_step_lines` in
 * `acb_skills/step_narration.py`, over the cases of
 * `tests/fixtures/step_line_cases.json`.
 */
export function stripStepLines(text: string): string {
  return stepAnswer(text, false);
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
