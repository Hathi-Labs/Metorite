/**
 * The coding trail of a Studio build thread (STU-CHAT, task 5842, owner 2026-12-09).
 *
 * The owner asked for the build chat of AI Studio to read like a coding agent (GitHub Copilot):
 * each step open and live, a terminal block for each command, the libraries added, the diffs with
 * "Open in editor". Decisions D1 to D7 of task 5842 are the spec.
 *
 * ## The gate, in ONE place
 *
 * The trail is a coding trail only when BOTH hold:
 *   1. the code-first fact of the server (`shellPrefs.useStudioCodeFirstOn`), and
 *   2. the chat is a build thread of an app (`sessions.buildThreadPkg`).
 * Each is live, so a gate that arrives late (the shell read answers after the first render) turns
 * the trail into the coding trail. Off, the chat draws main's trail byte for byte
 * (`trailOffArm.test.tsx`).
 *
 * D1 amends the rule of 2026-11-03 (a trail starts closed) for the build thread ONLY. Every other
 * chat keeps a closed trail (`trailLayout.test.ts`).
 *
 * Fence: `codingTrail.test.ts`.
 */

import { createContext, useMemo, useSyncExternalStore, type ReactNode } from "react";

import type { ToolEvent } from "@/components/MarkdownMessage";
import { elapsedSeconds } from "@/lib/computeRun";
import { FIRST_STEP } from "@/lib/runStatus";
import { WRITING_STEP } from "@/lib/runStep";
import { buildThreadPkg, subscribeBuildThreads } from "@/lib/sessions";
import { useStudioCodeFirstOn } from "@/lib/shell/shellPrefs";
import { terminalOf } from "@/lib/studio/terminalView";
import { describeToolStep, startsOpen, type ToolStep } from "@/lib/toolSteps";

/** The build thread that the trail draws in. */
export interface CodingTrailValue {
  /** The package id of the app that the thread builds. "Open in editor" opens its files. */
  pkg: string;
}

/** Null: a chat that is no build thread, or the fact is off. Main's trail draws. */
export const CodingTrailContext = createContext<CodingTrailValue | null>(null);

/** The gate: the code-first fact AND a build thread. The ONE rule. */
export function codingTrailOf(codeFirst: boolean, pkg: string | null): CodingTrailValue | null {
  return codeFirst && pkg ? { pkg } : null;
}

/** Live: the coding trail of a chat, or null. */
export function useCodingTrail(sessionId: string | null | undefined): CodingTrailValue | null {
  const codeFirst = useStudioCodeFirstOn();
  // Off the fact, the build map is not read: a chat of a member with no code-first org parses no storage.
  const pkg = useSyncExternalStore(
    subscribeBuildThreads,
    () => (codeFirst ? buildThreadPkg(sessionId) : null),
    () => null,
  );
  return useMemo(() => codingTrailOf(codeFirst, pkg), [codeFirst, pkg]);
}

// ── Which rows open (D1, D3, D6) ──────────────────────────────────────────

/** A step with a body worth reading at once: a diff, a check, a command. */
export function hasCodingDetail(event: ToolEvent, step: ToolStep = describeToolStep(event)): boolean {
  if (step.files && step.files.length > 0 && step.plain) return true;
  return terminalOf(event, step) !== null;
}

/**
 * Does a row of the coding trail start open? A diff, a check and a command start open, while they
 * run and after they end (D1, D3). Any other step keeps main's rule: open while it runs.
 */
export function codingStepOpens(event: ToolEvent, step: ToolStep = describeToolStep(event)): boolean {
  if (hasCodingDetail(event, step)) return true;
  return startsOpen(event);
}

// ── The model's words between the steps (D2) ─────────────────────────────

/** The id of the head segment that `MessageBubble` hands down in a turn with cards. */
export const FLOW_HEAD_ID = "flow-head";

/**
 * Split the text of a turn for the coding trail. Each segment that came before a step goes into the
 * trail, in its place between the steps, as in Copilot. The segments after the last step are the
 * answer. Main's chat puts every segment in the answer (Phase 3c), because its trail is closed.
 */
export function codingSegments<S extends { id?: string; text: string }>(
  segments: readonly S[],
  toolEvents: ReadonlyArray<Pick<ToolEvent, "segmentCutoff">>,
): { narration: string[]; answer: S[] } {
  // A turn with a card or a receipt: `MessageBubble` lays out the words and the cards itself
  // (`chatPlacement.genUiFlow`), and hands down only the head as ONE segment. Its index is not the
  // index of a step's cutoff, so the split would move the answer above the steps. The words stay
  // where main puts them, and the trail shows the steps only.
  if (segments.some((s) => s.id === FLOW_HEAD_ID)) return { narration: [], answer: [...segments] };
  const cut = answerStart(segments.length, toolEvents);
  return { narration: segments.slice(0, cut).map((s) => s.text), answer: segments.slice(cut) };
}

/** The segment where the answer starts: the count of segments that came before the last step. */
export function answerStart(segmentCount: number, toolEvents: ReadonlyArray<Pick<ToolEvent, "segmentCutoff">>): number {
  let cut = 0;
  for (const e of toolEvents) {
    if (typeof e.segmentCutoff === "number" && e.segmentCutoff > cut) cut = e.segmentCutoff;
  }
  return Math.min(cut, segmentCount);
}

// ── The cards of a turn in the timeline (follow-up 1 of task 5842) ───────
//
// In a build thread the coding trail owns the whole turn: the steps, the words between them, and
// each card in its place. `MessageBubble` already knows where each card goes in the words (its
// segment cutoff, `chatPlacement.genUiFlow`). The trail takes that position, and adds one thing: an
// approval line goes right after the step that asked for it.

/** Where a card of the turn sits in the coding trail. */
export type TrailPlace =
  /** Right after this step. */
  | { kind: "step"; id: string }
  /** Where the turn held `at` segments of words: after the words and the steps that came before. */
  | { kind: "segment"; at: number }
  /** A card that waits on the member: at the foot of the trail, open or closed, so it stays in view. */
  | { kind: "wait" };

/** One card of the turn, for the coding trail. */
export interface TrailInsert {
  /** Stable across renders, so a card that moves never remounts. */
  key: string;
  node: ReactNode;
  place: TrailPlace;
}

/**
 * The step that an approval answered. The approval came while its step ran, and no words came
 * between, so the step holds the same segment cutoff as the approval. Among the steps with that
 * cutoff, the time picks the one that ran at the answer. Null when no step fits.
 *
 * ⚠️ The data holds no step id for an approval. After a reload, the step times come from the clock
 * of the BFF and the answer time from the browser. A skew can then pick a neighbour among steps
 * with no words between them. With no time that fits, the last step of the cutoff is the pick.
 */
export function stepOfAnswer(
  toolEvents: ReadonlyArray<Pick<ToolEvent, "id" | "segmentCutoff" | "startedAt" | "endedAt">>,
  cutoff: number | undefined,
  at: number | undefined,
): string | null {
  const window = toolEvents.filter((e) => (cutoff === undefined ? true : e.segmentCutoff === cutoff));
  if (window.length === 0) return null;
  if (at !== undefined) {
    const ran = (e: (typeof window)[number]) => e.startedAt !== undefined && e.startedAt <= at;
    const holds = window.filter((e) => ran(e) && (e.endedAt === undefined || e.endedAt >= at));
    if (holds.length > 0) return holds[holds.length - 1].id;
    const before = window.filter(ran);
    if (before.length > 0) return before[before.length - 1].id;
  }
  return cutoff === undefined ? null : window[window.length - 1].id;
}

/**
 * Does the coding trail of the last turn hold the approval cards that wait? Only in a build thread,
 * and only when the last turn is a reply with steps: the card's step is its last row. Off the gate it
 * is false, and AgentChat draws the cards after the turn, as on main.
 */
export function confirmInTrail(
  coding: CodingTrailValue | null,
  waiting: boolean,
  last: { role: string; redacted?: boolean; toolEvents?: readonly unknown[] } | null,
): boolean {
  return !!coding && waiting && !!last && last.role === "assistant" && !last.redacted && (last.toolEvents?.length ?? 0) > 0;
}

/** One item of the trail's timeline, as the placement reads it. */
export type TimelineSlot =
  | { kind: "reasoning"; blockIndex: number }
  | { kind: "narration"; blockIndex: number }
  | { kind: "tool"; event: Pick<ToolEvent, "id" | "segmentCutoff"> };

/** The key of a timeline item. The trail keys its rows by it. */
export function slotKey(item: TimelineSlot): string {
  return item.kind === "tool" ? `t:${item.event.id}` : `${item.kind === "reasoning" ? "r" : "n"}:${item.blockIndex}`;
}

/**
 * The timeline item that an insert follows: its key, or "start" before the first item. A step that
 * is not in the timeline puts the insert at the end.
 */
export function anchorOf(items: readonly TimelineSlot[], place: Exclude<TrailPlace, { kind: "wait" }>): string {
  if (place.kind === "step") {
    const hit = items.find((it) => it.kind === "tool" && it.event.id === place.id);
    return hit ? slotKey(hit) : items.length > 0 ? slotKey(items[items.length - 1]) : "start";
  }
  let last = -1;
  items.forEach((it, i) => {
    if (it.kind === "narration" && it.blockIndex < place.at) last = i;
    if (it.kind === "tool" && (it.event.segmentCutoff ?? Number.POSITIVE_INFINITY) <= place.at) last = i;
  });
  return last < 0 ? "start" : slotKey(items[last]);
}

// ── The Now line (D5) ──────────────────────────────────────────────────────

export interface NowLine {
  /** "Checking the screens". */
  label: string;
  /** The seconds on this step, or null when the start is not known. */
  seconds: number | null;
}

/**
 * The one live line at the foot of a working trail: the current step and the time on it. With no
 * step running, the words of the phase, timed from the end of the last step.
 */
export function nowLineOf(
  events: ReadonlyArray<ToolEvent>,
  opts: { answerStarted?: boolean; phaseWord?: string; firstLine?: boolean },
  now: number,
): NowLine {
  const running = [...events].reverse().find((e) => e.status === "running");
  if (running) {
    return { label: describeToolStep(running).label, seconds: running.startedAt ? elapsedSeconds(running.startedAt, now) : null };
  }
  const lastEnd = events.reduce((n, e) => Math.max(n, e.endedAt ?? 0), 0);
  const seconds = lastEnd > 0 ? elapsedSeconds(lastEnd, now) : null;
  if (opts.answerStarted) return { label: WRITING_STEP, seconds };
  return { label: opts.phaseWord ?? (opts.firstLine && events.length === 0 ? FIRST_STEP : "Thinking"), seconds };
}

/** "Checking the screens · 4 s". */
export function nowText(line: NowLine): string {
  return line.seconds === null ? line.label : `${line.label} · ${line.seconds} s`;
}
